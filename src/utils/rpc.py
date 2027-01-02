import json
import re
import socket
import ssl
import time
from base64 import b64encode
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv4Network

from transmission_rpc import (
    Client,
    Torrent,
    TransmissionAuthError,
    TransmissionConnectError,
    TransmissionError,
    TransmissionTimeoutError,
)
from urllib3 import HTTPConnectionPool, HTTPSConnectionPool, Timeout
from urllib3.exceptions import HTTPError
from urllib3.exceptions import TimeoutError as HTTPTimeout

from utils.destinations import normalize_destination
from utils.env import Settings
from utils.logging import library_logger

PRIVATE = tuple(
    IPv4Network(net)
    for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8")
)
MAX_RESPONSE = 4 * 1024 * 1024
PAGE_SIZE = 10
SESSION = "X-Transmission-Session-Id"
MAGNET_PREFIX = "magnet:?xt=urn:btih:"
HASH = re.compile(r"[0-9a-fA-F]{40}")
ADD_STATUS_FIELDS = frozenset(
    {"id", "hashString", "name", "status", "percentDone", "metadataPercentComplete"}
)
MUTATIONS = {
    "pause": "torrent-stop",
    "resume": "torrent-start",
    "remove": "torrent-remove",
}
RPC_ERRORS = (
    TransmissionError,
    HTTPError,
    OSError,
    ValueError,
    KeyError,
    TypeError,
    RecursionError,
)


class AddRejected(TransmissionError):
    """Transmission explicitly declined the add request."""


@dataclass(frozen=True, repr=False)
class AddResult:
    torrent_id: int
    info_hash: str
    duplicate: bool
    requested_dir: str | None = None

    @property
    def status_fields(self) -> frozenset[str]:
        if self.requested_dir is not None:
            return ADD_STATUS_FIELDS | {"downloadDir"}
        return ADD_STATUS_FIELDS


def permitted(
    command: str,
    method: str,
    args: Mapping[str, object],
    *,
    addition: AddResult | None = None,
) -> bool:
    """Constrain the actual outgoing payload, even if an extension changes."""
    if command not in {"probe", "list", "add", *MUTATIONS}:
        return False
    if method == "session-get":
        return not args
    if method == "torrent-get" and command in {"probe", "list", "add", *MUTATIONS}:
        requested = args.get("fields")
        if (
            not isinstance(requested, list)
            or not requested
            or not all(isinstance(item, str) for item in requested)
        ):
            return False
        fields = set(requested)
        if fields <= {"id", "hashString"} and set(args) == {"fields"}:
            return command in {"list", "probe"}
        ids = args.get("ids")
        if (
            set(args) != {"fields", "ids"}
            or not isinstance(ids, list)
            or not 1 <= len(ids) <= (PAGE_SIZE if command == "list" else 1)
            or not all(type(item) is int and 0 < item <= 2**31 - 1 for item in ids)
        ):
            return False
        if command == "add":
            return (
                addition is not None
                and not addition.duplicate
                and fields == addition.status_fields
                and ids == [addition.torrent_id]
            )
        return command != "probe" and fields <= {
            "id",
            "hashString",
            "status",
            "name",
            "percentDone",
        }
    if command == "add" and method == "torrent-add":
        value = args.get("filename")
        if "download-dir" in args:
            path = args["download-dir"]
            if not isinstance(path, str) or normalize_destination(path) != path:
                return False
        return (
            addition is None
            and set(args) <= {"filename", "download-dir"}
            and isinstance(value, str)
            and value.startswith(MAGNET_PREFIX)
            and HASH.fullmatch(value[len(MAGNET_PREFIX) :]) is not None
        )
    if command not in MUTATIONS or method != MUTATIONS[command]:
        return False
    ids = args.get("ids")
    if (
        not isinstance(ids, list)
        or len(ids) != 1
        or not isinstance(ids[0], str)
        or not HASH.fullmatch(ids[0])
    ):
        return False
    if command == "remove":
        return (
            set(args) == {"ids", "delete-local-data"}
            and args["delete-local-data"] is False
        )
    return set(args) == {"ids"}


def resolve_private(host: str, port: int) -> str:
    results = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)
    addresses = [IPv4Address(item[4][0]) for item in results]
    if not addresses or any(not any(ip in net for net in PRIVATE) for ip in addresses):
        raise TransmissionConnectError("Private IPv4 address required")
    # Use this exact address for the connection, with the original name for TLS.
    return str(addresses[0])


class PrivateClient(Client):
    """Keep transmission-rpc's serialization and models, restrict its HTTP transport."""

    def __init__(self, settings: Settings, pool: HTTPConnectionPool, command: str):
        self.command = command
        self._addition: AddResult | None = None
        self.pool = pool
        self.deadline = time.monotonic() + 25
        auth = b64encode(f"{settings.username}:{settings.password}".encode()).decode(
            "ascii"
        )
        self.headers = {
            "Host": f"{settings.host}:{settings.port}",
            "Authorization": f"Basic {auth}",
            "Accept-Encoding": "identity",
            "Content-Type": "application/json",
        }
        # The superclass calls get_session during construction. Do not pass credentials
        # to its URL builder. All requests, including that first one, use the pool.
        super().__init__(
            host=pool.host,
            protocol=settings.protocol,
            port=settings.port,
            logger=library_logger,
        )

    def add_magnet(self, magnet: str, download_dir: str | None = None) -> AddResult:
        # Client.add_torrent merges torrent-added and torrent-duplicate. Read
        # the original response through the same guarded transport instead.
        arguments = {"filename": magnet}
        if download_dir is not None:
            arguments["download-dir"] = download_dir
        raw = self._http_query({"method": "torrent-add", "arguments": arguments})
        response = json.loads(raw)
        if not isinstance(response, dict) or not isinstance(
            response.get("result"), str
        ):
            raise TransmissionError("Invalid add response")
        if response["result"] != "success":
            raise AddRejected()
        args = response.get("arguments")
        if (
            not isinstance(args, dict)
            or len({"torrent-added", "torrent-duplicate"} & args.keys()) != 1
        ):
            raise TransmissionError("Ambiguous add response")
        duplicate = "torrent-duplicate" in args
        item = args["torrent-duplicate" if duplicate else "torrent-added"]
        if not isinstance(item, dict):
            raise TransmissionError("Invalid torrent")
        torrent_id = item.get("id")
        info_hash = item.get("hashString")
        if (
            type(torrent_id) is not int
            or not 1 <= torrent_id <= 2**31 - 1
            or not isinstance(info_hash, str)
            or not HASH.fullmatch(info_hash)
            or MAGNET_PREFIX + info_hash.lower() != magnet.lower()
        ):
            raise TransmissionError("Invalid torrent identity")
        self._addition = AddResult(
            torrent_id, info_hash.lower(), duplicate, download_dir
        )
        return self._addition

    def get_added_torrent(self) -> Torrent | None:
        """Only report the confirmed addition, even if its ID was reused."""
        result = self._addition
        if result is None or result.duplicate:
            raise TransmissionError("No new torrent")
        torrents = self.get_torrents(
            ids=[result.torrent_id], arguments=result.status_fields
        )
        if not torrents:
            return None
        torrent = torrents[0]
        if (
            len(torrents) != 1
            or type(torrent.id) is not int
            or torrent.id != result.torrent_id
            or not isinstance(torrent.hash_string, str)
            or torrent.hash_string.lower() != result.info_hash
            or not isinstance(torrent.name, str)
            or type(torrent.get("status")) is not int
        ):
            raise TransmissionError("Invalid status response")
        for value in (
            torrent.get("percentDone"),
            torrent.get("metadataPercentComplete", 1),
        ):
            if type(value) not in (int, float) or not 0 <= value <= 1:
                raise TransmissionError("Invalid progress")
        return torrent

    def _http_query(self, query, timeout=None) -> str:
        if not permitted(
            self.command,
            query["method"],
            query["arguments"],
            addition=self._addition,
        ):
            raise TransmissionError("Disallowed RPC operation")
        # transmission-rpc 7.0.13 transport hook. Only retry a session challenge.
        for attempt in range(2):
            if time.monotonic() >= self.deadline:
                raise TransmissionTimeoutError()
            try:
                response = self.pool.request(
                    "POST",
                    "/transmission/rpc",
                    body=json.dumps(query).encode(),
                    headers=self.headers.copy(),
                    redirect=False,
                    retries=False,
                    preload_content=False,
                    decode_content=False,
                )
                try:
                    if response.status == 409 and attempt == 0:
                        session = response.headers.get(SESSION, "")
                        if (
                            not session
                            or not session.isascii()
                            or not session.isalnum()
                            or len(session) > 256
                        ):
                            raise TransmissionError("Invalid session challenge")
                        self.headers[SESSION] = session
                        continue
                    if response.status in (401, 403):
                        raise TransmissionAuthError()
                    if (
                        response.status != 200
                        or response.headers.get("Content-Encoding", "identity")
                        != "identity"
                    ):
                        raise TransmissionError("Invalid RPC response")
                    data = bytearray()
                    while True:
                        chunk = response.read1(65536, decode_content=False)
                        if time.monotonic() >= self.deadline:
                            raise TransmissionTimeoutError()
                        if not chunk:
                            break
                        data.extend(chunk)
                        if len(data) > MAX_RESPONSE:
                            raise TransmissionError("RPC response too large")
                    return data.decode("utf-8")
                finally:
                    response.close()
                    response.release_conn()
            except HTTPTimeout as exc:
                raise TransmissionTimeoutError() from exc
            except HTTPError as exc:
                raise TransmissionConnectError() from exc
        raise TransmissionError("Session challenge failed")


def rpc_pool(settings: Settings) -> HTTPConnectionPool:
    address = resolve_private(settings.host, settings.port)
    timeout = Timeout(connect=3, read=8)
    if settings.protocol == "http" and not settings.ca_file:
        return HTTPConnectionPool(
            address, settings.port, timeout=timeout, retries=False
        )
    if settings.protocol != "https":
        raise ValueError("Invalid RPC protocol or CA settings")
    context = ssl.create_default_context(cafile=settings.ca_file)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return HTTPSConnectionPool(
        address,
        settings.port,
        ssl_context=context,
        server_hostname=settings.host,
        assert_hostname=settings.host,
        timeout=timeout,
        retries=False,
    )


@contextmanager
def connect(settings: Settings, command: str = "probe"):
    with rpc_pool(settings) as pool, PrivateClient(settings, pool, command) as client:
        yield client
