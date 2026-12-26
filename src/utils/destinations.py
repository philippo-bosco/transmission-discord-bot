import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TextIO

MAX_DESTINATION_LENGTH = 255
MAX_MOUNT_INPUT = 64 * 1024
COMPONENT = re.compile(r"[\w-](?:[\w. -]*[\w-])?")


@dataclass(frozen=True, repr=False)
class Destinations:
    """Exact mount targets inside Transmission. Never resolve them on the bot."""

    allowed: frozenset[str] = frozenset()
    default: str | None = None

    @classmethod
    def from_env(cls, env: Mapping[str, str]):
        raw = env.get("ALLOWED_DOWNLOAD_DIRS", "")
        paths = [value.strip(" ") for value in raw.split(",")] if raw else []
        if len(paths) > 64 or len(set(paths)) != len(paths):
            raise ValueError("Invalid ALLOWED_DOWNLOAD_DIRS")
        for path in paths:
            if (
                not path.startswith("/")
                or len(path) > MAX_DESTINATION_LENGTH
                or not all(COMPONENT.fullmatch(part) for part in path[1:].split("/"))
            ):
                raise ValueError("Invalid ALLOWED_DOWNLOAD_DIRS")
        default = env.get("DEFAULT_DOWNLOAD_DIR") or None
        if default is not None and default not in paths:
            raise ValueError("DEFAULT_DOWNLOAD_DIR must be allowed")
        return cls(frozenset(paths), default)

    def accepts(self, value: object) -> bool:
        # No trimming, decoding, path normalization or prefix matching on user input.
        return (
            isinstance(value, str)
            and len(value) <= MAX_DESTINATION_LENGTH
            and value in self.allowed
        )

    def check_mounts(self, stream: TextIO) -> None:
        """Check a filtered docker inspect snapshot supplied by the deployer."""
        snapshot = stream.read(MAX_MOUNT_INPUT + 1)
        if not self.allowed or len(snapshot) > MAX_MOUNT_INPUT:
            raise ValueError("Missing destinations or oversized mount data")
        writable = set()
        for line in snapshot.splitlines():
            if not line:
                continue
            kind, rw, target = line.split(" ", 2)
            path = json.loads(target)
            if rw not in {"true", "false"} or not isinstance(path, str):
                raise ValueError("Invalid mount data")
            if kind in {"bind", "volume"} and rw == "true":
                writable.add(path)
        if not self.allowed <= writable:
            raise ValueError("Missing writable mount")


NO_DESTINATIONS = Destinations()
