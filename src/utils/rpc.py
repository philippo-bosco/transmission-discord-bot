import json
import re
import socket
import ssl
import time
from base64 import b64encode
from collections.abc import Mapping
from contextlib import contextmanager
from ipaddress import IPv4Address, IPv4Network

from transmission_rpc import (
    Client,
    TransmissionAuthError,
    TransmissionConnectError,
    TransmissionError,
    TransmissionTimeoutError,
)
from urllib3 import HTTPConnectionPool, HTTPSConnectionPool, Timeout
from urllib3.exceptions import HTTPError
from urllib3.exceptions import TimeoutError as HTTPTimeout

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


def permitted(command: str, method: str, args: Mapping[str, object]) -> bool:
    """Constrain the actual outgoing payload, even if an extension changes."""
    if command not in {"probe", "list", "add", *MUTATIONS}:
        return False
    if method == "session-get":
        return not args
    if method == "torrent-get" and command in {"probe", "list", *MUTATIONS}:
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
        return (
            command != "probe"
            and set(args) == {"fields", "ids"}
            and fields <= {"id", "hashString", "status", "name", "percentDone"}
            and isinstance(ids, list)
            and 1 <= len(ids) <= (PAGE_SIZE if command == "list" else 1)
            and all(type(item) is int and 0 < item <= 2**31 - 1 for item in ids)
        )
    if command == "add" and method == "torrent-add":
        value = args.get("filename")
        return (
            set(args) == {"filename"}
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

    def _http_query(self, query, timeout=None) -> str:
        if not permitted(self.command, query["method"], query["arguments"]):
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
