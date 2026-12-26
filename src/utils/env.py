import os
import re
import stat
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from dotenv import dotenv_values

from utils.destinations import NO_DESTINATIONS, Destinations

ROOT = Path(__file__).resolve().parents[2]
MAX_USERS = 128
HOST = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?")
DEFAULTS = {"TRANSMISSION_HOST": "transmission", "TRANSMISSION_PROTOCOL": "http"}


class ConfigurationError(ValueError):
    """Display only known setting names and fixed advice, never input values."""


def configuration(*, include_token: bool = True) -> dict[str, str]:
    # Read only the project file. Never export arbitrary .env keys to this process.
    path = ROOT / ".env"
    defaults = dotenv_values(path, interpolate=False) if path.is_file() else {}
    keys = (
        "SERVER_ID",
        "ALLOWED_CHANNEL_ID",
        "ALLOWED_ROLE_ID",
        "ALLOWED_USER_IDS",
        "OPERATOR_USER_IDS",
        "ALLOWED_DOWNLOAD_DIRS",
        "DEFAULT_DOWNLOAD_DIR",
        "TRANSMISSION_HOST",
        "TRANSMISSION_PROTOCOL",
        "TRANSMISSION_PORT",
        "BOT_SECRETS_DIR",
        "TRANSMISSION_CA_FILE",
    )
    env = {
        key: os.getenv(key, defaults.get(key) or DEFAULTS.get(key, "")).strip()
        for key in keys
    }
    if not env["BOT_SECRETS_DIR"]:
        # Preserve whitespace in passwords. File-only deployments ignore these keys.
        credentials = ["TRANSMISSION_USERNAME", "TRANSMISSION_PASSWORD"]
        if include_token:
            credentials.append("DISCORD_TOKEN")
        for key in credentials:
            value = os.getenv(key, defaults.get(key))
            if value is not None:
                env[key] = value
    return env


def read_secret(
    directory: Path, name: str, env: Mapping[str, str] | None = None
) -> str:
    """Prefer a regular owner-only file. An explicit secrets directory requires files."""
    path = directory / name
    try:
        try:
            info = path.lstat()
        except FileNotFoundError:
            if env is None or env.get("BOT_SECRETS_DIR"):
                raise
            value = env.get(name.upper(), "")
            if len(value.encode("utf-8")) > 4096:
                raise ValueError
        else:
            if not stat.S_ISREG(info.st_mode):
                raise ValueError
            with path.open("rb") as secret:
                opened = os.fstat(secret.fileno())
                if not os.path.samestat(info, opened):
                    raise ValueError
                if os.name == "posix" and (
                    opened.st_uid != os.geteuid() or opened.st_mode & 0o077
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
        raise ConfigurationError(
            f"Missing or invalid {name.upper()}. Check the value or secret file."
        ) from None


def number(key: str, raw: str, maximum: int = 2**64 - 1) -> int:
    if not re.fullmatch(r"[1-9][0-9]{0,19}", raw) or int(raw) > maximum:
        raise ConfigurationError(f"Invalid or missing {key}")
    return int(raw)


def user_ids(key: str, value: str) -> frozenset[int]:
    parts = value.split(",")
    if len(parts) > MAX_USERS:
        raise ConfigurationError(f"{key} exceeds {MAX_USERS} users")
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
    destinations: Destinations = NO_DESTINATIONS

    @classmethod
    def from_env(cls, env: Mapping[str, str], directory: Path):
        server = number("SERVER_ID", env["SERVER_ID"])
        channel = number("ALLOWED_CHANNEL_ID", env["ALLOWED_CHANNEL_ID"])
        role = number("ALLOWED_ROLE_ID", env["ALLOWED_ROLE_ID"])
        if len({server, channel, role}) != 3:
            raise ConfigurationError(
                "Use a dedicated channel and a role other than @everyone"
            )
        users = user_ids("ALLOWED_USER_IDS", env["ALLOWED_USER_IDS"])
        operator_ids = env.get("OPERATOR_USER_IDS", "").strip()
        if not operator_ids:
            operators = users
        elif operator_ids.lower() == "none":
            operators = frozenset()
        else:
            operators = user_ids("OPERATOR_USER_IDS", operator_ids)
        if not operators <= users:
            raise ConfigurationError(
                "OPERATOR_USER_IDS must be a subset of ALLOWED_USER_IDS"
            )
        host = env.get("TRANSMISSION_HOST", DEFAULTS["TRANSMISSION_HOST"])
        if len(host) > 253 or not all(HOST.fullmatch(part) for part in host.split(".")):
            raise ConfigurationError(
                "TRANSMISSION_HOST must be a private hostname or IPv4 address"
            )
        protocol = env.get(
            "TRANSMISSION_PROTOCOL", DEFAULTS["TRANSMISSION_PROTOCOL"]
        ).lower()
        if protocol not in ("http", "https"):
            raise ConfigurationError("TRANSMISSION_PROTOCOL must be http or https")
        ca_file = env.get("TRANSMISSION_CA_FILE") or None
        if protocol == "http" and ca_file:
            raise ConfigurationError("TRANSMISSION_CA_FILE requires https")
        default_port = "443" if protocol == "https" else "9091"
        port = number(
            "TRANSMISSION_PORT", env.get("TRANSMISSION_PORT") or default_port, 65535
        )
        username = read_secret(directory, "transmission_username", env)
        if ":" in username:
            raise ConfigurationError("Invalid TRANSMISSION_USERNAME.")
        try:
            destinations = Destinations.from_env(env)
        except ValueError:
            raise ConfigurationError(
                "Check ALLOWED_DOWNLOAD_DIRS and DEFAULT_DOWNLOAD_DIR."
            ) from None
        return cls(
            server,
            channel,
            role,
            users,
            operators,
            host,
            port,
            username,
            read_secret(directory, "transmission_password", env),
            ca_file,
            protocol,
            destinations,
        )
