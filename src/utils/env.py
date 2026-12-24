import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]
MAX_USERS = 128
HOST = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?")


def configuration() -> dict[str, str]:
    # Read only the project file. Never export arbitrary .env keys to this process.
    path = ROOT / ".env"
    defaults = dotenv_values(path, interpolate=False) if path.is_file() else {}
    keys = (
        "SERVER_ID",
        "ALLOWED_CHANNEL_ID",
        "ALLOWED_ROLE_ID",
        "ALLOWED_USER_IDS",
        "OPERATOR_USER_IDS",
        "TRANSMISSION_HOST",
        "TRANSMISSION_PROTOCOL",
        "TRANSMISSION_PORT",
        "BOT_SECRETS_DIR",
        "TRANSMISSION_CA_FILE",
    )
    return {
        key: os.getenv(
            key, defaults.get(key) or ("http" if key == "TRANSMISSION_PROTOCOL" else "")
        ).strip()
        for key in keys
    }


def read_secret(directory: Path, name: str) -> str:
    path = directory / name
    try:
        if path.is_symlink() or not path.is_file():
            raise ValueError
        with path.open("rb") as secret:
            info = os.fstat(secret.fileno())
            if os.name == "posix" and (
                info.st_uid != os.geteuid() or info.st_mode & 0o077
            ):
                raise ValueError
            data = secret.read(4097)
        if len(data) > 4096:
            raise ValueError
        value = data.decode("utf-8").removesuffix("\n").removesuffix("\r")
        if not value.strip() or not value.isprintable():
            raise ValueError
        return value
    except (OSError, ValueError):
        raise ValueError(
            f"Missing, unreadable or invalid secret file: {name}"
        ) from None


def number(key: str, raw: str, maximum: int = 2**64 - 1) -> int:
    if not re.fullmatch(r"[1-9][0-9]{0,19}", raw) or int(raw) > maximum:
        raise ValueError(f"Invalid or missing {key}")
    return int(raw)


def user_ids(key: str, value: str) -> frozenset[int]:
    parts = value.split(",")
    if len(parts) > MAX_USERS:
        raise ValueError(f"{key} exceeds {MAX_USERS} users")
    return frozenset(number(key, item.strip()) for item in parts)


@dataclass(frozen=True, repr=False)
class Settings:
    server_id: int
    channel_id: int
    role_id: int
    users: frozenset[int]
    operators: frozenset[int]
    host: str
    port: int
    username: str = field(repr=False)
    password: str = field(repr=False)
    ca_file: str | None = None
    protocol: Literal["http", "https"] = "http"

    @classmethod
    def from_env(cls, env: Mapping[str, str], directory: Path):
        server = number("SERVER_ID", env["SERVER_ID"])
        channel = number("ALLOWED_CHANNEL_ID", env["ALLOWED_CHANNEL_ID"])
        role = number("ALLOWED_ROLE_ID", env["ALLOWED_ROLE_ID"])
        if len({server, channel, role}) != 3:
            raise ValueError("Use a dedicated channel and a role other than @everyone")
        users = user_ids("ALLOWED_USER_IDS", env["ALLOWED_USER_IDS"])
        operators = (
            user_ids("OPERATOR_USER_IDS", env["OPERATOR_USER_IDS"])
            if env["OPERATOR_USER_IDS"]
            else frozenset()
        )
        if not operators <= users:
            raise ValueError("OPERATOR_USER_IDS must be a subset of ALLOWED_USER_IDS")
        host = env["TRANSMISSION_HOST"]
        if len(host) > 253 or not all(HOST.fullmatch(part) for part in host.split(".")):
            raise ValueError(
                "TRANSMISSION_HOST must be a private hostname or IPv4 address"
            )
        protocol = env.get("TRANSMISSION_PROTOCOL", "http").lower()
        if protocol not in ("http", "https"):
            raise ValueError("TRANSMISSION_PROTOCOL must be http or https")
        if protocol == "http" and env["TRANSMISSION_CA_FILE"]:
            raise ValueError("TRANSMISSION_CA_FILE requires https")
        default_port = "443" if protocol == "https" else "9091"
        port = number(
            "TRANSMISSION_PORT", env["TRANSMISSION_PORT"] or default_port, 65535
        )
        username = read_secret(directory, "transmission_username")
        if ":" in username:
            raise ValueError("Invalid Transmission username")
        return cls(
            server,
            channel,
            role,
            users,
            operators,
            host,
            port,
            username,
            read_secret(directory, "transmission_password"),
            env["TRANSMISSION_CA_FILE"] or None,
            protocol,
        )
