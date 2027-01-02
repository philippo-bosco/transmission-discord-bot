import asyncio
import json
import os
import ssl
import sys
import tempfile
import threading
import unittest
from copy import deepcopy
from dataclasses import replace
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar, TypedDict
from unittest.mock import AsyncMock, Mock, patch

from interactions import SlashCommand, Snowflake
from interactions.api.events import RawGatewayEvent
from interactions.models.internal.application_commands import (
    application_commands_to_dict,
)
from transmission_rpc import TransmissionConnectError, TransmissionError
from urllib3 import HTTPConnectionPool, HTTPSConnectionPool
from urllib3.exceptions import ReadTimeoutError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from main import main
from utils.access import Access
from utils.bot import PrivateContext, TorrentBot
from utils.destinations import normalize_destination
from utils.env import ConfigurationError, Settings, configuration, read_secret
from utils.rpc import (
    ADD_STATUS_FIELDS,
    MAX_RESPONSE,
    SESSION,
    connect,
    permitted,
    resolve_private,
)

GUILD = 123456789012345678
HASH = "a" * 40
SETTINGS = Settings(
    GUILD,
    2,
    3,
    frozenset({4, 5, 6}),
    frozenset({4, 6}),
    "127.0.0.1",
    443,
    "user",
    "private-password",
    protocol="https",
)


class SecretTests(unittest.TestCase):
    env: ClassVar[dict[str, str]] = {
        "SERVER_ID": str(GUILD),
        "ALLOWED_CHANNEL_ID": "2",
        "ALLOWED_ROLE_ID": "3",
        "ALLOWED_USER_IDS": "4",
        "DISCORD_TOKEN": "dummy-token",
        "TRANSMISSION_USERNAME": "dummy-user",
        "TRANSMISSION_PASSWORD": " dummy$pass #42 ",
    }

    def isolated_config(self) -> Path:
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("utils.env.ROOT", root))
        self.enterContext(patch("main.ROOT", root))
        self.enterContext(patch("main.setup_logging"))
        return root

    def test_minimal_environment_starts_bot_without_files(self):
        self.isolated_config()
        with (
            patch.dict(
                os.environ, self.env | {"UNRELATED_KEY": "unrelated"}, clear=True
            ),
            patch.object(sys, "argv", ["main.py"]),
            patch("main.TorrentBot") as bot,
            patch("main.connect") as connection,
        ):
            self.assertNotIn("UNRELATED_KEY", configuration())
            main()
            connection.assert_not_called()
            bot.return_value.start.assert_called_once_with(token="dummy-token")
            (settings,) = bot.call_args.args
            self.assertEqual(
                (settings.host, settings.protocol, settings.port),
                ("transmission", "http", 9091),
            )
            self.assertEqual(settings.username, "dummy-user")
            self.assertEqual(settings.password, self.env["TRANSMISSION_PASSWORD"])
            self.assertEqual(settings.users, settings.operators)
            self.assertNotIn("dummy", repr(settings))

    def test_source_dotenv_literals_and_environment_precedence(self):
        root = self.isolated_config()
        (root / ".env").write_text(
            "\n".join(f"{key}='{value}'" for key, value in self.env.items()),
            encoding="utf-8",
        )
        with patch.dict(os.environ, {"TRANSMISSION_USERNAME": "override"}, clear=True):
            values = configuration()
            settings = Settings.from_env(values, root / "secrets")
            self.assertEqual(settings.username, "override")
            self.assertEqual(settings.password, self.env["TRANSMISSION_PASSWORD"])
            self.assertEqual(values["DISCORD_TOKEN"], "dummy-token")
            self.assertNotIn("DISCORD_TOKEN", configuration(include_token=False))

    def test_missing_and_invalid_credentials_fail_without_logging_values(self):
        root = self.isolated_config()
        for key in ("DISCORD_TOKEN", "TRANSMISSION_USERNAME", "TRANSMISSION_PASSWORD"):
            for value in (None, "", "   ", "dummy\nprivate", "x" * 4097, "é" * 2049):
                env = self.env.copy()
                if value is None:
                    del env[key]
                else:
                    env[key] = value
                with (
                    self.subTest(key=key, missing=value is None),
                    patch.dict(os.environ, env, clear=True),
                    patch.object(sys, "argv", ["main.py", "--check-config"]),
                    patch.object(sys, "stderr", StringIO()) as errors,
                    patch("main.TorrentBot") as bot,
                    self.assertRaises(SystemExit) as failure,
                ):
                    main()
                self.assertEqual(failure.exception.code, 2)
                bot.assert_not_called()
                self.assertIn(key, errors.getvalue())
                self.assertNotIn("dummy", errors.getvalue())
                self.assertNotIn("private", errors.getvalue())
        with self.assertRaises(ConfigurationError):
            Settings.from_env(self.env | {"TRANSMISSION_USERNAME": "a:b"}, root)

    def test_setup_errors_identify_the_setting_without_its_value(self):
        self.isolated_config()
        for key in (
            "SERVER_ID",
            "ALLOWED_USER_IDS",
            "TRANSMISSION_HOST",
        ):
            with (
                self.subTest(key=key),
                patch.dict(os.environ, self.env | {key: "private/value"}, clear=True),
                patch.object(sys, "argv", ["main.py", "--check-config"]),
                patch.object(sys, "stderr", StringIO()) as errors,
                self.assertRaises(SystemExit),
            ):
                main()
            self.assertIn(key, errors.getvalue())
            self.assertNotIn("private/value", errors.getvalue())
            self.assertNotIn("dummy", errors.getvalue())

    def test_file_credentials_cannot_silently_downgrade(self):
        root = self.isolated_config()
        env = self.env | {"BOT_SECRETS_DIR": str(root)}
        with patch.dict(os.environ, env, clear=True):
            self.assertNotIn("DISCORD_TOKEN", configuration())
            self.assertNotIn("TRANSMISSION_PASSWORD", configuration())
        for key in ("DISCORD_TOKEN", "TRANSMISSION_USERNAME", "TRANSMISSION_PASSWORD"):
            name = key.lower()
            path = root / name
            with self.assertRaises(ConfigurationError):
                read_secret(root, name, env)
            path.touch(mode=0o600)
            with self.assertRaises(ConfigurationError):
                read_secret(root, name, self.env)
            path.write_bytes(b"file-only\n")
            self.assertEqual(read_secret(root, name, self.env), "file-only")
        with (
            patch.dict(os.environ, env, clear=True),
            patch.object(sys, "argv", ["main.py"]),
            patch("main.TorrentBot") as bot,
        ):
            main()
            bot.return_value.start.assert_called_once_with(token="file-only")
            (settings,) = bot.call_args.args
            self.assertEqual(
                (settings.username, settings.password), ("file-only", "file-only")
            )

    def test_offline_checks_require_only_their_own_credentials(self):
        self.isolated_config()
        env = self.env.copy()
        del env["DISCORD_TOKEN"]
        with (
            patch.dict(os.environ, env, clear=True),
            patch.object(sys, "argv", ["main.py", "--check-transmission"]),
            patch("main.connect") as connection,
            patch("builtins.print") as output,
        ):
            main()
            connection.assert_called_once()
            output.assert_called_once_with("Transmission RPC OK")
        with (
            patch.dict(os.environ, self.env, clear=True),
            patch.object(sys, "argv", ["main.py", "--check-config"]),
            patch("main.connect") as connection,
            patch("main.TorrentBot") as bot,
            patch("builtins.print") as output,
        ):
            main()
            connection.assert_not_called()
            bot.assert_not_called()
            output.assert_called_once_with("Local configuration OK")

    def test_secret_file_contents(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            path = directory / "discord_token"
            path.touch(mode=0o600)
            path.write_bytes(b"example-token\r\n")
            self.assertEqual(read_secret(directory, path.name), "example-token")
            for value in (b"", b"   ", b"one\ntwo", b"key\x00", b"x" * 4097, b"\xff"):
                with self.subTest(length=len(value)), self.assertRaises(ValueError):
                    path.write_bytes(value)
                    read_secret(directory, path.name, self.env)

    @unittest.skipUnless(os.name == "posix", "Linux container file permissions")
    def test_owner_only_regular_files(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            path = directory / "discord_token"
            path.write_text("example-token", encoding="utf-8")
            for mode in (0o440, 0o404, 0o644):
                path.chmod(mode)
                with self.subTest(mode=mode), self.assertRaises(ValueError):
                    read_secret(directory, path.name, self.env)
            path.chmod(0o400)
            self.assertEqual(read_secret(directory, path.name), "example-token")
            with patch("os.geteuid", return_value=-1), self.assertRaises(ValueError):
                read_secret(directory, path.name)
            (directory / "link").symlink_to(path)
            with self.assertRaises(ValueError):
                read_secret(directory, "link")


class ConfigTests(unittest.TestCase):
    def __init__(self, methodName="runTest"):
        super().__init__(methodName)
        self.env = {
            "SERVER_ID": str(GUILD),
            "ALLOWED_CHANNEL_ID": "2",
            "ALLOWED_ROLE_ID": "3",
            "ALLOWED_USER_IDS": "4,5,6",
            "OPERATOR_USER_IDS": "4,6",
            "TRANSMISSION_HOST": "127.0.0.1",
            "TRANSMISSION_PROTOCOL": "https",
            "TRANSMISSION_PORT": "443",
            "TRANSMISSION_CA_FILE": "",
            "BOT_SECRETS_DIR": "",
        }

    def setUp(self):
        self.enterContext(
            patch(
                "utils.env.read_secret",
                side_effect=lambda _, name, env: (
                    "user" if name.endswith("username") else "private-password"
                ),
            )
        )

    def test_config(self):
        settings = Settings.from_env(self.env, Path("secrets"))
        self.assertEqual(settings, SETTINGS)
        self.assertNotIn("private-password", repr(settings))

    def test_operator_default_and_explicit_restrictions(self):
        del self.env["OPERATOR_USER_IDS"]
        for value, expected in (
            (None, {4, 5, 6}),
            ("", {4, 5, 6}),
            ("  ", {4, 5, 6}),
            ("4, 6", {4, 6}),
            ("none", set()),
        ):
            with self.subTest(value=value):
                env = self.env.copy()
                if value is not None:
                    env["OPERATOR_USER_IDS"] = value
                settings = Settings.from_env(env, Path("secrets"))
                self.assertEqual(settings.operators, expected)
                access = Access(settings)
                for actor in (4, 5, 6, 7):
                    for command in ("help", "list", "add", "pause", "resume", "remove"):
                        ctx = SimpleNamespace(
                            guild_id=GUILD,
                            channel_id=2,
                            verified_member=True,
                            author_id=actor,
                            invoke_target=f"torrents {command}",
                        )
                        allowed = actor in (
                            settings.users if command in {"help", "list"} else expected
                        )
                        self.assertEqual(access.authorize(ctx, command), allowed)

    def test_configuration_with_operator_variable_omitted(self):
        del self.env["OPERATOR_USER_IDS"]
        with (
            patch.dict(os.environ, self.env, clear=True),
            patch.object(Path, "is_file", return_value=False),
        ):
            settings = Settings.from_env(configuration(), Path("secrets"))
        self.assertEqual(settings.operators, settings.users)

    def test_legacy_download_settings_are_ignored(self):
        env = self.env | {
            "ALLOWED_DOWNLOAD_DIRS": "/old",
            "DEFAULT_DOWNLOAD_DIR": "/other",
        }
        with (
            patch.dict(os.environ, env, clear=True),
            patch.object(Path, "is_file", return_value=False),
        ):
            values = configuration()
        self.assertNotIn("ALLOWED_DOWNLOAD_DIRS", values)
        self.assertNotIn("DEFAULT_DOWNLOAD_DIR", values)
        self.assertEqual(Settings.from_env(values, Path("secrets")), SETTINGS)

    def test_protocol_defaults(self):
        env = self.env | {"TRANSMISSION_PORT": ""}
        self.assertEqual(Settings.from_env(env, Path("secrets")).port, 443)
        del env["TRANSMISSION_PROTOCOL"]
        settings = Settings.from_env(env, Path("secrets"))
        self.assertEqual((settings.protocol, settings.port), ("http", 9091))
        with self.assertRaises(ValueError):
            Settings.from_env(env | {"TRANSMISSION_CA_FILE": "ca.crt"}, Path("secrets"))

    def test_invalid_settings(self):
        for key, value in [
            ("SERVER_ID", ""),
            ("ALLOWED_CHANNEL_ID", ""),
            ("ALLOWED_ROLE_ID", str(GUILD)),
            ("ALLOWED_USER_IDS", ""),
            ("ALLOWED_USER_IDS", "4,,5"),
            ("OPERATOR_USER_IDS", "7"),
            ("OPERATOR_USER_IDS", "4,7"),
            ("OPERATOR_USER_IDS", "4,,6"),
            ("OPERATOR_USER_IDS", "none,4"),
            ("TRANSMISSION_PORT", "65536"),
            ("TRANSMISSION_PROTOCOL", "ftp"),
            ("TRANSMISSION_PROTOCOL", ""),
            ("TRANSMISSION_HOST", "https://invalid/"),
            ("TRANSMISSION_HOST", "name@host"),
            ("TRANSMISSION_HOST", "x:80"),
        ]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                Settings.from_env(self.env | {key: value}, Path("secrets"))

    def test_probe_does_not_read_discord_token_or_print_torrents(self):
        with (
            patch("main.configuration", return_value=self.env),
            patch.object(sys, "argv", ["main.py", "--check-transmission"]),
            patch("main.setup_logging"),
            patch("main.read_secret") as secret,
            patch("main.TorrentBot") as bot,
            patch("main.connect") as connection,
            patch("builtins.print") as output,
        ):
            main()
            bot.assert_not_called()
            secret.assert_not_called()
            connection.return_value.__enter__.return_value.get_torrents.assert_called_once_with(
                arguments=["id"]
            )
            output.assert_called_once_with("Transmission RPC OK")

    def test_startup_error_is_sanitized(self):
        with (
            patch("main.configuration", return_value=self.env),
            patch.object(sys, "argv", ["main.py"]),
            patch("main.setup_logging"),
            patch("main.read_secret", return_value="very-private"),
            patch("main.TorrentBot", side_effect=RuntimeError("very-private")),
            self.assertRaises(SystemExit) as failure,
        ):
            main()
        self.assertNotIn("very-private", str(failure.exception))


def reply(status, data=b"", headers=None):
    response = Mock(status=status, headers=headers or {})
    response.read1.side_effect = [data, b""]
    return response


class DestinationTests(unittest.TestCase):
    def test_normalizes_logical_paths_without_filesystem_access(self):
        with patch(
            "os.stat", side_effect=AssertionError("Unexpected filesystem probe")
        ):
            for value, expected in (
                ("/custom", "/custom"),
                (" /movies/ ", "/movies"),
                ("/Media/TV Series/S01.2026", "/Media/TV Series/S01.2026"),
                ("/Città/Film-HD_2", "/Città/Film-HD_2"),
                ("/" + "x" * 254, "/" + "x" * 254),
            ):
                with self.subTest(value=value):
                    self.assertEqual(normalize_destination(value), expected)
                    self.assertEqual(normalize_destination(expected), expected)

    def test_malformed_paths_never_reach_the_rpc_payload(self):
        for value in (
            None,
            1,
            True,
            ["/custom"],
            "",
            "  ",
            "/",
            "//",
            "relative/path",
            "//server/share",
            "/movies//tv",
            "/movies//",
            "/./movies",
            "/movies/.",
            "/movies/../etc",
            "/.hidden",
            "/movies%2Fetc",
            "/movies/%2e%2e",
            "/a?b",
            "/a#b",
            "/movies,/shows",
            "/srv:/movies",
            "/file*",
            "/movies\x00",
            "/movies\n",
            "\t/movies",
            "/movies\u202e",
            r"/movies\dir",
            r"C:\movies",
            "https://example.invalid",
            "file:///movies",
            "/" + "x" * 255,
        ):
            with self.subTest(value=value):
                self.assertIsNone(normalize_destination(value))
                self.assertFalse(
                    permitted(
                        "add",
                        "torrent-add",
                        {
                            "filename": f"magnet:?xt=urn:btih:{HASH}",
                            "download-dir": value,
                        },
                    )
                )


class TransportTests(unittest.TestCase):
    def test_http_private_service(self):
        answers = [(None, None, None, None, ("172.18.0.2", 9091))]
        ok = reply(
            200,
            b'{"result":"success","arguments":{"version":"4.0.6","rpc-version":17}}',
        )
        settings = replace(SETTINGS, protocol="http", host="transmission", port=9091)
        with (
            patch("socket.getaddrinfo", return_value=answers),
            patch.object(HTTPConnectionPool, "request", return_value=ok) as post,
            connect(settings) as client,
        ):
            self.assertEqual(client.pool.scheme, "http")
            self.assertEqual(client.pool.host, "172.18.0.2")
            self.assertEqual(
                post.call_args.kwargs["headers"]["Host"], "transmission:9091"
            )
            self.assertFalse(post.call_args.kwargs["redirect"])

    def test_no_http_downgrade(self):
        with (
            patch.object(
                HTTPSConnectionPool,
                "request",
                side_effect=ReadTimeoutError(Mock(), None, "timeout"),
            ),
            patch.object(HTTPConnectionPool, "request") as http,
            self.assertRaises(TransmissionConnectError),
            connect(SETTINGS),
        ):
            self.fail("TLS error should abort")
        http.assert_not_called()

    def test_denies_unsafe_outbound_operations(self):
        for command, method, args in [
            ("help", "session-get", {}),
            ("probe", "torrent-get", {"fields": ["name"]}),
            ("list", "torrent-stop", {"ids": [HASH]}),
            ("pause", "torrent-stop", {}),
            ("pause", "torrent-stop", {"ids": [HASH, HASH]}),
            ("remove", "torrent-remove", {"ids": [HASH], "delete-local-data": True}),
            ("remove", "torrent-remove", {"ids": [12], "delete-local-data": False}),
            ("add", "torrent-add", {"filename": "https://example.org"}),
            ("add", "torrent-add", {"filename": "magnet:?xt=urn:btih:" + "VK" * 16}),
            (
                "add",
                "torrent-add",
                {"filename": f"magnet:?xt=urn:btih:{HASH}&tr=https://tracker.invalid"},
            ),
            (
                "add",
                "torrent-add",
                {"filename": "magnet:?xt=urn:btih:" + HASH, "download-dir": "/../tmp"},
            ),
            ("resume", "session-set", {}),
        ]:
            with self.subTest(command=command, method=method):
                self.assertFalse(permitted(command, method, args))

    def test_probe_client_rejects_mutation_before_network(self):
        response = reply(
            200,
            b'{"result":"success","arguments":{"version":"4.0.6","rpc-version":17}}',
        )
        with (
            patch.object(HTTPSConnectionPool, "request", return_value=response) as post,
            connect(SETTINGS) as client,
        ):
            with self.assertRaises(TransmissionError):
                client.remove_torrent(HASH, delete_data=True)
            post.assert_called_once()

    def test_rpc_rechecks_destinations_before_any_write(self):
        magnet = "magnet:?xt=urn:btih:" + HASH
        args = {"filename": magnet, "download-dir": "/movies/new"}
        self.assertTrue(permitted("add", "torrent-add", args))
        self.assertTrue(permitted("add", "torrent-add", {"filename": magnet}))
        self.assertFalse(permitted("list", "torrent-add", args))
        session = reply(
            200,
            b'{"result":"success","arguments":{"version":"4.0.6","rpc-version":17}}',
        )
        with (
            patch.object(HTTPSConnectionPool, "request", return_value=session) as post,
            connect(SETTINGS, "add") as client,
        ):
            for extra in (
                {"download-dir": "/movies/../sub"},
                {"download-dir": "/movies/"},
                {"download-dir": " /movies"},
                {"download-dir": None},
                {"download-dir": ["/movies"]},
                {"download_dir": "/movies"},
                {"download-dir": "/movies", "cookies": "x"},
                {
                    "download-dir": "/movies",
                    "filename": magnet + "&tr=udp://example.invalid",
                },
            ):
                with self.subTest(extra=extra), self.assertRaises(TransmissionError):
                    client._http_query(
                        {
                            "method": "torrent-add",
                            "arguments": {"filename": magnet, **extra},
                        }
                    )
            post.assert_called_once()

    def test_add_only_reads_the_confirmed_torrent(self):
        session = reply(
            200,
            b'{"result":"success","arguments":{"version":"4.0.6","rpc-version":17}}',
        )
        added = reply(
            200,
            json.dumps(
                {
                    "result": "success",
                    "arguments": {"torrent-added": {"id": 12, "hashString": HASH}},
                }
            ).encode(),
        )
        magnet = f"magnet:?xt=urn:btih:{HASH}"
        with (
            patch.object(
                HTTPSConnectionPool, "request", side_effect=[session, added]
            ) as post,
            connect(SETTINGS, "add") as client,
        ):
            with self.assertRaises(TransmissionError):
                client.get_torrents(ids=[12], arguments=ADD_STATUS_FIELDS)
            client.add_magnet(magnet)
            with self.assertRaises(TransmissionError):
                client.add_magnet(magnet)
            invalid_selections: list[list[int | str] | None] = [None, [13], [12, 13]]
            for ids in invalid_selections:
                with self.assertRaises(TransmissionError):
                    client.get_torrents(ids=ids, arguments=ADD_STATUS_FIELDS)
            with self.assertRaises(TransmissionError):
                client.get_torrents(
                    ids=[12], arguments=ADD_STATUS_FIELDS | {"downloadDir"}
                )
            self.assertEqual(post.call_count, 2)

    def test_public_mixed_and_metadata_addresses_blocked(self):
        for ips in [
            [],
            ["8.8.8.8"],
            ["169.254.169.254"],
            ["0.0.0.0"],
            ["192.168.1.1", "8.8.8.8"],
        ]:
            answers = [(None, None, None, None, (ip, 443)) for ip in ips]
            with (
                patch("socket.getaddrinfo", return_value=answers),
                self.assertRaises(TransmissionConnectError),
            ):
                resolve_private("rpc.internal", 443)

    def test_pinned_tls_and_session_challenge(self):
        answers = [(None, None, None, None, ("10.0.0.2", 443))]
        challenge = reply(409, headers={SESSION: "session123"})
        ok = reply(
            200,
            b'{"result":"success","arguments":{"version":"4.0.6","rpc-version":17}}',
        )
        with (
            patch("socket.getaddrinfo", return_value=answers),
            patch.object(
                HTTPSConnectionPool, "request", side_effect=[challenge, ok]
            ) as request,
            connect(replace(SETTINGS, host="rpc.internal")) as client,
        ):
            self.assertEqual(client.pool.host, "10.0.0.2")
            assert isinstance(client.pool, HTTPSConnectionPool)
            self.assertEqual(client.pool.assert_hostname, "rpc.internal")
            self.assertEqual(client.pool.conn_kw["server_hostname"], "rpc.internal")
            self.assertEqual(
                client.pool.conn_kw["ssl_context"].verify_mode, ssl.CERT_REQUIRED
            )
            self.assertEqual(request.call_args.kwargs["headers"][SESSION], "session123")
            self.assertEqual(
                request.call_args.kwargs["headers"]["Host"], "rpc.internal:443"
            )
            self.assertFalse(request.call_args.kwargs["redirect"])
            self.assertFalse(request.call_args.kwargs["retries"])
        challenge.close.assert_called_once()

    def test_reject_redirect_auth_compression_and_oversize(self):
        for response in (
            reply(302, headers={"Location": "https://example.org"}),
            reply(401),
            reply(200, headers={"Content-Encoding": "gzip"}),
            reply(200, b"x" * (MAX_RESPONSE + 1)),
        ):
            with (
                patch.object(
                    HTTPSConnectionPool, "request", return_value=response
                ) as post,
                self.assertRaises(TransmissionError),
                connect(SETTINGS),
            ):
                self.fail("connection should have been rejected")
            post.assert_called_once()
            response.close.assert_called_once()


class InvalidContext(TypedDict, total=False):
    actor: int
    roles: list[str]
    bot: bool
    guild: int | None
    channel: int


class CommandSyncTests(unittest.IsolatedAsyncioTestCase):
    async def test_startup_upgrades_an_existing_guild_command_and_reads_it_back(self):
        await self.check_sync("missing_destination")

    async def test_startup_upgrades_the_url_limit_independently(self):
        await self.check_sync("url_limit")

    async def test_startup_updates_the_old_destination_description_alone(self):
        await self.check_sync("destination_description")

    async def check_sync(self, change: str):
        bot = TorrentBot(SETTINGS)
        bot._gather_callbacks()
        (remote,) = application_commands_to_dict(bot.interactions_by_scope, bot)[GUILD]
        remote = deepcopy(remote)
        remote.update(
            id="111", type=1, guild_id=str(GUILD), default_member_permissions="0"
        )
        # Isolate each option change so a new description cannot mask a sync bug.
        add = next(sub for sub in remote["options"] if sub["name"] == "add")
        if change == "missing_destination":
            add["options"].pop()
        elif change == "url_limit":
            add["options"][0]["max_length"] = 60
        else:
            add["options"][1]["description"] = (
                "Unknown paths use the default destination."
            )
        read_back = asyncio.Event()
        writes = []

        async def discord(route, **kwargs):
            self.assertEqual(
                route.resolved_path, f"/applications/9/guilds/{GUILD}/commands"
            )
            if route.method == "PUT":
                (command,) = kwargs["payload"]
                writes.append(command)
                remote.update(command)
            else:
                self.assertEqual(route.method, "GET")
                if writes:
                    read_back.set()
            return [deepcopy(remote)]

        with (
            patch.object(bot, "_app", SimpleNamespace(id=9)),
            patch.object(bot, "_user", Mock(guilds=[SimpleNamespace(id=GUILD)])),
            patch.object(bot.http, "request", side_effect=discord),
            self.assertLogs("transmission-discord-bot", level="INFO") as logs,
        ):
            (ready,) = bot.listeners["websocket_ready"]
            await ready(RawGatewayEvent(data={"guilds": [{"id": str(GUILD)}]}))
            await asyncio.wait_for(read_back.wait(), timeout=2)

        (updated,) = writes
        self.assertEqual(updated["default_member_permissions"], "0")
        add = next(sub for sub in updated["options"] if sub["name"] == "add")
        url, destination = add["options"]
        self.assertEqual(url["name"], "url")
        self.assertEqual(url["type"], 3)
        self.assertTrue(url["required"])
        self.assertEqual(url["max_length"], 6000)
        self.assertIn("magnet", add["description"])
        self.assertIn("Base32", url["description"])
        self.assertEqual(destination["name"], "destination")
        self.assertIn("Absolute path", destination["description"])
        self.assertEqual(destination["type"], 3)
        self.assertEqual(destination["max_length"], 255)
        self.assertFalse(destination.get("required"))
        self.assertFalse(destination.get("choices"))
        self.assertFalse(destination.get("autocomplete"))
        self.assertIn(
            "Discord confirmed /torrents add url max_length=6000 and optional destination",
            str(logs.output),
        )

    async def test_startup_rejects_exposed_or_incorrect_destinations(self):
        bot = TorrentBot(SETTINGS)
        (startup,) = bot.listeners["startup"]
        (remote,) = application_commands_to_dict(bot.interactions_by_scope, bot)[GUILD]
        remote["type"] = 1
        add = next(sub for sub in remote["options"] if sub["name"] == "add")
        for change in (
            {"choices": [{"name": "/private", "value": "/private"}]},
            {"description": "Unknown paths use the default destination."},
            {"autocomplete": True},
            {"required": True},
            {"max_length": 6000},
            {"name": "another"},
            {"type": 4},
        ):
            with (
                self.subTest(change=change),
                patch.dict(add["options"][1], change),
                patch.object(bot, "get_remote_commands", return_value=[remote]),
                self.assertLogs("transmission-discord-bot", level="ERROR") as logs,
            ):
                await startup()
            self.assertIn("out of date", str(logs.output))
            self.assertNotIn("/private", str(logs.output))

    async def test_startup_does_not_confirm_stale_or_unavailable_metadata(self):
        bot = TorrentBot(SETTINGS)
        (startup,) = bot.listeners["startup"]
        (old,) = application_commands_to_dict(bot.interactions_by_scope, bot)[GUILD]
        old = deepcopy(old)
        old["type"] = 1
        add = next(sub for sub in old["options"] if sub["name"] == "add")
        add["options"][0]["max_length"] = 60
        with (
            patch.object(
                bot, "get_remote_commands", side_effect=[[old], OSError("private")]
            ),
            self.assertLogs("transmission-discord-bot", level="INFO") as logs,
        ):
            await startup()
            await startup()
        self.assertIn("out of date", str(logs.output))
        self.assertIn("Could not verify", str(logs.output))
        self.assertNotIn("confirmed", str(logs.output))
        self.assertNotIn("private", str(logs.output))


class CommandTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.bot = TorrentBot(SETTINGS)
        cls.enterClassContext(patch.object(cls.bot, "_app", SimpleNamespace(id=9)))

    def __init__(self, methodName="runTest"):
        super().__init__(methodName)
        self.torrent = {
            "hashString": HASH,
            "id": 12,
            "status": 4,
            "name": "Test.iso",
            "percentDone": 0.652,
        }
        self.torrents = [self.torrent]
        self.add_response: dict[str, object] = {
            "result": "success",
            "arguments": {
                "torrent-added": {"id": 12, "hashString": HASH, "name": HASH}
            },
        }
        self.calls = []
        self.post = Mock(side_effect=self.rpc)

    def setUp(self):
        self.bot.access = Access(SETTINGS)
        self.enterContext(patch.object(HTTPSConnectionPool, "request", self.post))

    def rpc(self, method, path, **kwargs):
        self.assertNotEqual(threading.current_thread(), threading.main_thread())
        self.assertEqual((method, path), ("POST", "/transmission/rpc"))
        query = json.loads(kwargs["body"])
        action = query["method"]
        self.calls.append((action, query["arguments"]))
        if action == "torrent-add":
            return reply(200, json.dumps(self.add_response).encode())
        selected = query["arguments"].get("ids")
        torrents = [t for t in self.torrents if selected is None or t["id"] in selected]
        result = {
            "session-get": {"version": "4.0.6", "rpc-version": 17},
            "torrent-get": {"torrents": torrents},
        }.get(action, {})
        return reply(
            200, json.dumps({"result": "success", "arguments": result}).encode()
        )

    def context(self, name, actor=4, roles=None, bot=False, **options):
        subcommand = {"name": name, "type": 1}
        if options:
            subcommand["options"] = [
                {
                    "name": key,
                    "type": 3 if isinstance(value, str) else 4,
                    "value": value,
                }
                for key, value in options.items()
            ]
        payload = {
            "application_id": "9",
            "id": "111111111111111111",
            "type": 2,
            "token": "dummy",
            "locale": "en-US",
            "guild_id": str(GUILD),
            "channel_id": "2",
            "data": {
                "name": "torrents",
                "id": "888888888888888888",
                "options": [subcommand],
            },
            "member": {
                "user": {
                    "id": str(actor),
                    "username": "test",
                    "discriminator": "0",
                    "avatar": None,
                    "bot": bot,
                },
                "roles": ["3"] if roles is None else roles,
                "permissions": "0",
            },
        }
        return PrivateContext.from_dict(self.bot, payload)

    async def invoke(
        self,
        name,
        *,
        actor=4,
        roles=None,
        bot=False,
        guild: int | None = GUILD,
        channel=2,
        **options,
    ):
        ctx = self.context(name, actor, roles, bot, **options)
        ctx.guild_id = Snowflake(guild) if guild is not None else None
        ctx.channel_id = Snowflake(channel)
        ctx.send, ctx.defer = AsyncMock(), AsyncMock()
        # Simulate the passage of the per-user cooldown between separate commands.
        self.bot.access.last.clear()
        self.bot.access.rejections.clear()
        cmd = self.bot.interactions_by_scope[GUILD][ctx.invoke_target]
        assert isinstance(cmd, SlashCommand)
        await self.bot._run_slash_command(cmd, ctx)
        ctx.send.assert_awaited_once()
        self.assertTrue(ctx.send.call_args.kwargs["ephemeral"])
        if ctx.send.call_args.args:
            ctx.defer.assert_not_awaited()
            return ctx.send.call_args.args[0]
        ctx.defer.assert_awaited_once_with(ephemeral=True)
        return ctx.send.call_args.kwargs["embeds"].to_dict()

    async def test_registration_is_restricted(self):
        payload = application_commands_to_dict(self.bot.interactions_by_scope, self.bot)
        with (
            patch.object(self.bot, "get_remote_commands", return_value=[]),
            patch.object(self.bot, "_sync_commands_with_discord") as sync,
        ):
            await self.bot.sync_scope(GUILD, False, payload)
            await self.bot.sync_scope(0, False, payload)
            sync.assert_awaited_once()
        assert sync.await_args is not None
        (command,) = sync.await_args.args[0]
        self.assertEqual(command["default_member_permissions"], "0")
        self.assertEqual(command["contexts"], [0])
        self.assertCountEqual(
            [opt["name"] for opt in command["options"]],
            ["list", "add", "help", "remove", "pause", "resume"],
        )

    async def test_actual_discord_payload_is_private(self):
        ctx = self.context("help")
        with (
            patch.object(self.bot.http, "post_initial_response") as initial,
            patch.object(
                self.bot.http, "edit_interaction_message", return_value=None
            ) as edit,
            patch.object(self.bot.http, "get_interaction_message", return_value=None),
        ):
            await ctx.defer(ephemeral=False)
            await ctx.send(
                "private", ephemeral=False, allowed_mentions={"parse": ["everyone"]}
            )
            assert initial.await_args is not None and edit.await_args is not None
            self.assertEqual(initial.await_args.args[0]["data"]["flags"], 64)
            self.assertEqual(edit.await_args.args[0]["flags"], 64)
            self.assertEqual(edit.await_args.args[0]["allowed_mentions"], {"parse": []})

    async def test_every_command_denies_outsiders_before_validation(self):
        with self.assertLogs("transmission-discord-bot", level="WARNING") as logs:
            cases: list[InvalidContext] = [
                {"guild": None},
                {"guild": 100},
                {"channel": 100},
                {"actor": 10},
                {"roles": []},
                {"bot": True},
            ]
            for name in ("help", "list", "pause", "resume", "remove", "add"):
                for invalid in cases:
                    self.assertEqual(
                        await self.invoke(name, **invalid), "Access denied."
                    )
        self.assertEqual(len(logs.output), 36)
        self.post.assert_not_called()

    async def test_read_only(self):
        self.assertEqual(len((await self.invoke("help", actor=5))["fields"]), 2)
        with self.assertLogs("transmission-discord-bot", level="WARNING"):
            for name in ("add", "pause", "resume", "remove"):
                self.assertEqual(await self.invoke(name, actor=5), "Access denied.")
        self.post.assert_not_called()
        self.assertIn("fields", await self.invoke("list", actor=5))

    async def test_add_only_canonical_magnet(self):
        magnet = f"magnet:?xt=urn:btih:{HASH}"
        full = (
            "magnet:?dn=test-value&tr=udp://tracker.invalid:80/announce"
            f"&xt=urn%3Abtih%3A{'vk' * 16}"
            "&tr=https%3A%2F%2Ftracker.invalid%2Fprivate-key&x.pe=10.0.0.1:80"
            "&ws=http://127.0.0.1/&as=file:///tmp/test&xs=http://192.168.1.1"
            "&download-dir=/tmp&other=ignored"
        )
        answers = [(None, None, None, None, (SETTINGS.host, SETTINGS.port))]
        for url in (HASH, HASH.upper(), magnet, full):
            self.calls.clear()
            with (
                self.subTest(url=url),
                self.assertNoLogs("transmission-discord-bot"),
                patch("socket.getaddrinfo", return_value=answers) as lookup,
            ):
                result = await self.invoke("add", url=url)
                self.assertEqual(
                    [call.args[0] for call in lookup.call_args_list], [SETTINGS.host]
                )
                self.assertEqual(
                    self.calls[:2],
                    [("session-get", {}), ("torrent-add", {"filename": magnet})],
                )
                (read,) = self.calls[2:]
                self.assertEqual(read[0], "torrent-get")
                self.assertEqual(read[1]["ids"], [12])
                self.assertCountEqual(
                    read[1]["fields"],
                    [
                        "id",
                        "hashString",
                        "name",
                        "status",
                        "percentDone",
                        "metadataPercentComplete",
                    ],
                )
                self.assertEqual(result["title"], "Torrent added")
                self.assertNotIn("private-key", str(result))
                self.assertNotIn("test-value", str(result))
                self.assertNotIn(HASH, str(result))

    async def test_add_length_limit_is_enforced_before_rpc(self):
        magnet = f"magnet:?xt=urn:btih:{HASH}"
        link = (magnet + "&tr=udp://tracker.invalid:80/announce" * 150 + "&dn=").ljust(
            6000, "x"
        )
        self.assertEqual(len(link), 6000)
        await self.invoke("add", url=link)
        self.assertEqual(self.calls[1], ("torrent-add", {"filename": magnet}))
        self.post.reset_mock()
        result = await self.invoke("add", url=link + "x")
        self.assertIn("6000", result["title"])
        self.post.assert_not_called()

    async def test_custom_destination_needs_no_setup_and_never_comes_from_a_magnet(
        self,
    ):
        magnet = "magnet:?xt=urn:btih:" + HASH
        url = (
            magnet
            + "&download-dir=/downloads&destination=/movies&tr=https://example.invalid"
        )
        with self.assertNoLogs("transmission-discord-bot"):
            help_embed = await self.invoke("help")
            commands = application_commands_to_dict(
                self.bot.interactions_by_scope, self.bot
            )
            for path, target in (
                ("/custom", "/custom"),
                (" /movies/ ", "/movies"),
                ("/media/TV Series", "/media/TV Series"),
                ("/Custom/unlisted", "/Custom/unlisted"),
            ):
                self.calls.clear()
                self.torrent["downloadDir"] = target + "/"
                result = await self.invoke("add", url=url, destination=path)
                self.assertEqual(
                    self.calls[1],
                    ("torrent-add", {"filename": magnet, "download-dir": target}),
                )
                self.assertEqual(
                    [m for m, _ in self.calls],
                    ["session-get", "torrent-add", "torrent-get"],
                )
                self.assertEqual(self.calls[2][1]["ids"], [12])
                self.assertCountEqual(
                    self.calls[2][1]["fields"], ADD_STATUS_FIELDS | {"downloadDir"}
                )
                self.assertIn("65.2%", result["fields"][0]["value"])
                self.assertIn("requested destination", result["fields"][1]["value"])
                for hidden in (target, "/movies", "/downloads"):
                    self.assertNotIn(hidden, str((result, commands, help_embed)))

    async def test_invalid_destination_defers_to_transmission_default(self):
        magnet = "magnet:?xt=urn:btih:" + HASH
        for path in (
            "movies",
            "/movies/../downloads",
            "/movies/.",
            "//movies",
            "/movies%2F..",
            r"\movies",
            "/movies\x00",
            "/movies\n",
            "https://example.invalid",
            "/movie*",
            "/movies,/downloads",
            "/" + "a" * 255,
        ):
            self.calls.clear()
            with self.subTest(path=path), self.assertNoLogs("transmission-discord-bot"):
                result = await self.invoke(
                    "add", url=magnet + "&download-dir=/movies", destination=path
                )
                self.assertEqual(self.calls[1], ("torrent-add", {"filename": magnet}))
                self.assertEqual(
                    [m for m, _ in self.calls],
                    ["session-get", "torrent-add", "torrent-get"],
                )
                self.assertNotIn("downloadDir", self.calls[2][1]["fields"])
                self.assertEqual(result["title"], "Torrent added")
                self.assertIn("Invalid path format", result["fields"][1]["value"])
                self.assertIn("default destination", result["fields"][1]["value"])
                self.assertNotIn(path, str(result))
                self.assertNotIn("/downloads", str(result))

    async def test_different_destination_is_reported_without_assuming_fallback(self):
        self.torrent["downloadDir"] = "/Different/private"
        with self.assertNoLogs("transmission-discord-bot"):
            result = await self.invoke("add", url=HASH, destination="/custom")
        self.assertIn("different destination", result["fields"][1]["value"])
        self.assertNotIn("default", str(result))
        self.assertNotIn("/Different", str(result))
        self.assertNotIn("/custom", str(result))
        self.assertEqual(
            [m for m, _ in self.calls], ["session-get", "torrent-add", "torrent-get"]
        )

    async def test_missing_or_unusable_download_dir_is_inconclusive(self):
        for extra in (
            {},
            {"downloadDir": None},
            {"downloadDir": 1},
            {"downloadDir": "relative"},
            {"downloadDir": "/private\n"},
        ):
            self.calls.clear()
            self.torrents = [{**self.torrent, **extra}]
            with (
                self.subTest(extra=extra),
                self.assertNoLogs("transmission-discord-bot"),
            ):
                result = await self.invoke("add", url=HASH, destination="/custom")
                self.assertIn("65.2%", result["fields"][0]["value"])
                self.assertIn("did not confirm", result["fields"][1]["value"])
                self.assertNotIn("/private", str(result))
                self.assertNotIn("/custom", str(result))
                self.assertEqual(len(self.calls), 3)

    async def test_destination_status_is_bound_to_the_new_torrent(self):
        self.torrents = [dict(self.torrent, hashString="b" * 40, downloadDir="/custom")]
        with self.assertLogs("transmission-discord-bot", level="WARNING") as logs:
            result = await self.invoke("add", url=HASH, destination="/custom")
        self.assertIn("Status unavailable", result["description"])
        self.assertIn("did not confirm", result["fields"][0]["value"])
        self.assertNotIn("/custom", str((result, logs.output)))
        self.assertEqual([m for m, _ in self.calls].count("torrent-add"), 1)

    async def test_destination_checks_do_not_disclose_matches_without_a_new_add(self):
        for path in ("/movies", "/guess"):
            with self.assertLogs("transmission-discord-bot", level="WARNING") as logs:
                for actor in (5, 999):
                    self.assertEqual(
                        await self.invoke(
                            "add", url=HASH, destination=path, actor=actor
                        ),
                        "Access denied.",
                    )
            invalid = await self.invoke("add", url="invalid", destination=path)
            self.assertNotIn(path, str((invalid, logs.output)))
            self.assertNotIn("destination", str(invalid).lower())
        self.post.assert_not_called()
        for outcome in (
            {"result": "success", "arguments": {"torrent-duplicate": self.torrent}},
            {"result": "no permission for /movies or /guess", "arguments": {}},
        ):
            self.calls.clear()
            self.add_response.update(outcome)
            known = await self.invoke("add", url=HASH, destination="/movies")
            unknown = await self.invoke("add", url=HASH, destination="/guess")
            self.assertEqual(
                [m for m, _ in self.calls], ["session-get", "torrent-add"] * 2
            )
            self.assertEqual(known, unknown)
            self.assertNotIn("destination", str(known).lower())
            self.assertNotIn("/movies", str(known))
            self.assertNotIn("/guess", str(unknown))

    async def test_status_failure_keeps_private_destination_notice(self):
        self.torrents = []
        with patch("extensions.add.sleep"):
            result = await self.invoke("add", url=HASH, destination="/movies")
        self.assertIn("Status unavailable", result["description"])
        self.assertIn("did not confirm", result["fields"][0]["value"])
        self.assertNotIn("/movies", str(result))
        self.assertEqual([m for m, _ in self.calls].count("torrent-add"), 1)

    async def test_add_does_not_echo_input_on_failure(self):
        self.post.side_effect = ReadTimeoutError(Mock(), None, "private-key /movies")
        with self.assertLogs("transmission-discord-bot", level="ERROR") as logs:
            response = await self.invoke(
                "add",
                url=f"magnet:?xt=urn:btih:{HASH}&tr=https://tracker.invalid/private-key",
                destination="/movies",
            )
        self.assertIn("timed out", response["title"])
        self.assertNotIn("private-key", str(logs.output) + str(response))
        self.assertNotIn("/movies", str(logs.output) + str(response))
        self.assertNotIn("destination", str(response).lower())
        self.assertNotIn(HASH, str(logs.output) + str(response))

    async def test_add_includes_only_its_own_list_field(self):
        self.torrent["name"] = "Example.iso @everyone [link](https://test.invalid)"
        self.torrents.append(dict(self.torrent, id=22, name="Unrelated"))
        result = await self.invoke("add", url=HASH)
        listing = await self.invoke("list")
        self.assertEqual(result["fields"], listing["fields"][:1])
        (field,) = result["fields"]
        self.assertIn("ID: 12", field["name"])
        self.assertIn("downloading", field["value"])
        self.assertIn("65.2%", field["value"])
        for excluded in ("@", "https://", "Unrelated", HASH):
            self.assertNotIn(excluded, str(result))

    async def test_add_duplicate_does_not_fetch_or_retry(self):
        self.add_response["arguments"] = {"torrent-duplicate": self.torrent}
        result = await self.invoke("add", url=HASH)
        self.assertEqual(result["title"], "Torrent 12 already present")
        self.assertEqual(
            [method for method, _ in self.calls], ["session-get", "torrent-add"]
        )

    async def test_add_rejected_and_unconfirmed_are_distinct(self):
        self.add_response = {"result": "failure private-key", "arguments": {}}
        result = await self.invoke("add", url=HASH)
        self.assertEqual(result["title"], "Transmission rejected the torrent")
        self.assertNotIn("private-key", str(result))
        with self.assertLogs("transmission-discord-bot", level="ERROR") as logs:
            for arguments in (
                {},
                {"torrent-added": None},
                {"torrent-added": self.torrent, "torrent-duplicate": self.torrent},
                {"torrent-added": dict(self.torrent, id=True)},
                {"torrent-added": dict(self.torrent, id=-1)},
                {"torrent-added": dict(self.torrent, hashString="b" * 40)},
            ):
                self.add_response = {"result": "success", "arguments": arguments}
                result = await self.invoke("add", url=HASH)
                self.assertIn("Could not confirm", result["title"])
                self.assertNotIn(HASH, str(result))
        self.assertNotIn(HASH, str(logs.output))
        self.assertNotIn("torrent-get", [method for method, _ in self.calls])

    async def test_add_waits_for_metadata_without_repeating_the_add(self):
        self.torrent.update(name=HASH, metadataPercentComplete=0)

        def metadata_ready(seconds):
            self.assertNotEqual(threading.current_thread(), threading.main_thread())
            self.torrent.update(name="Ready.iso", metadataPercentComplete=1)

        with patch("extensions.add.sleep", side_effect=metadata_ready) as wait:
            result = await self.invoke("add", url=HASH)
        wait.assert_called_once_with(1)
        self.assertIn("Ready", result["fields"][0]["value"])
        self.assertNotIn(HASH, str(result))
        self.assertEqual(
            [method for method, _ in self.calls],
            ["session-get", "torrent-add", "torrent-get", "torrent-get"],
        )

    async def test_add_pending_metadata_has_a_bounded_wait(self):
        self.torrent.update(name=HASH, metadataPercentComplete=0, percentDone=0)
        with patch("extensions.add.sleep") as wait:
            result = await self.invoke("add", url=HASH)
        self.assertEqual(wait.call_count, 2)
        self.assertEqual(result["title"], "Torrent added")
        self.assertIn("Metadata pending", result["footer"]["text"])
        self.assertIn("0.0%", result["fields"][0]["value"])
        self.assertNotIn(HASH, str(result))
        self.assertEqual([method for method, _ in self.calls].count("torrent-add"), 1)

    async def test_add_status_failure_keeps_confirmation_and_hides_other_torrents(self):
        for torrents in (
            [],
            [dict(self.torrent, hashString="b" * 40, name="Unrelated")],
            [dict(self.torrent, status=99)],
            [dict(self.torrent, percentDone=4)],
        ):
            self.calls.clear()
            self.torrents = torrents
            with patch("extensions.add.sleep"), patch("extensions.add.logger"):
                result = await self.invoke("add", url=HASH)
            self.assertEqual(result["title"], "Torrent added")
            self.assertIn("ID 12", result["description"])
            self.assertIn("Status unavailable", result["description"])
            self.assertNotIn("Unrelated", str(result))
            self.assertFalse(result.get("fields"))
            self.assertEqual(
                [method for method, _ in self.calls].count("torrent-add"), 1
            )

    async def test_add_status_timeout_never_retries_the_write(self):
        def timeout(method, path, **kwargs):
            response = self.rpc(method, path, **kwargs)
            if self.calls[-1][0] == "torrent-get":
                raise ReadTimeoutError(Mock(), None, "private-key")
            return response

        self.post.side_effect = timeout
        with self.assertLogs("transmission-discord-bot", level="WARNING") as logs:
            result = await self.invoke("add", url=HASH)
        self.assertEqual(result["title"], "Torrent added")
        self.assertIn("Status unavailable", result["description"])
        self.assertNotIn("private-key", str(result) + str(logs.output))
        self.assertEqual(
            [method for method, _ in self.calls],
            ["session-get", "torrent-add", "torrent-get"],
        )

    async def test_invalid_options(self):
        for url in (
            "file:///test",
            "/tmp/example.torrent",
            r"C:\test.torrent",
            "http://example.org",
            "https://example.org",
            HASH + "&tr=abc",
            "x" * 40,
            HASH + "\n",
            "magnet:?dn=name&tr=https://tracker.invalid",
            f"magnet:?xt=urn:btih:{HASH}&xt=urn:btih:{'b' * 40}",
            f"magnet:?xt=urn:btih:{HASH}&dn=%00",
        ):
            result = await self.invoke("add", url=url)
            self.assertIn("Use 40 hex digits", result["title"])
            self.assertNotIn(url, str(result))
        await self.invoke("add", url=HASH, download_dir="/tmp")
        await self.invoke("remove", id=12, delete_data=True, confirm="DELETE")
        for value in (True, 0, -1, "all", 2**31):
            await self.invoke("pause", id=value)
        self.post.assert_not_called()

    async def test_list_sanitization_and_progress(self):
        self.torrents = [
            dict(
                self.torrent,
                id=i,
                name="@everyone [site](https://test.com)\n\u202e" + "z" * 900,
                status=6,
            )
            for i in range(11, 0, -1)
        ]
        embed = await self.invoke("list", page=2)
        self.assertNotIn("name", self.calls[-2][1]["fields"])
        self.assertEqual(self.calls[-1][1]["ids"], [11])
        (field,) = embed["fields"]
        self.assertIn("11", field["name"])
        for expected in ("65.2%", "seeding"):
            self.assertIn(expected, field["value"])
        for blocked in ("@", "https://", "\u202e", "[site]"):
            self.assertNotIn(blocked, field["value"])
        self.assertLess(len(field["value"]), 512)
        self.assertIn("2/2", embed["footer"]["text"])

    async def test_missing_and_empty(self):
        self.assertIn("Choose", (await self.invoke("list", page=2))["title"])
        self.torrents.clear()
        self.assertIn("No torrents", (await self.invoke("list"))["title"])
        self.assertIn("not found", (await self.invoke("remove", id=99))["title"])
        self.assertEqual(self.calls[-1][0], "torrent-get")

    async def test_pause_resume_and_state_checks(self):
        await self.invoke("pause", id=12)
        self.assertEqual(self.calls[-1], ("torrent-stop", {"ids": [HASH]}))
        self.torrent["status"] = 0
        await self.invoke("resume", id=12)
        self.assertEqual(self.calls[-1], ("torrent-start", {"ids": [HASH]}))
        for status, command in [
            (0, "pause"),
            (4, "resume"),
            (6, "resume"),
            (3, "resume"),
        ]:
            self.torrent["status"] = status
            self.assertIn("already", (await self.invoke(command, id=12))["title"])
            self.assertEqual(self.calls[-1][0], "torrent-get")

    async def confirmation(self):
        message = await self.invoke("remove", id=12)
        self.assertEqual(self.calls[-1][0], "torrent-get")
        return message["description"].split("confirm:")[1]

    async def test_remove_single_use_and_identity(self):
        code = await self.confirmation()
        await self.invoke("remove", actor=6, id=12, confirm=code)
        self.assertEqual(self.calls[-1][0], "torrent-get")
        await self.invoke("remove", id=12, confirm=code)
        self.assertEqual(
            self.calls[-1],
            ("torrent-remove", {"ids": [HASH], "delete-local-data": False}),
        )
        count = len(self.calls)
        await self.invoke("remove", id=12, confirm=code)
        self.assertEqual(count, len(self.calls))

    async def test_confirmation_expired_or_torrent_changed(self):
        code = await self.confirmation()
        pending = self.bot.access.pending
        pending[4] = replace(pending[4], expires=0)
        await self.invoke("remove", id=12, confirm=code)
        code = await self.confirmation()
        self.torrent["hashString"] = "b" * 40
        await self.invoke("remove", id=12, confirm=code)
        self.assertNotIn("torrent-remove", [call[0] for call in self.calls])

    async def test_timeout_redaction(self):
        self.post.side_effect = ReadTimeoutError(Mock(), None, "private-password")
        with self.assertLogs("transmission-discord-bot", level="ERROR") as logs:
            response = await self.invoke("list")
        self.assertIn("timed out", response["title"])
        self.assertNotIn("private-password", str(logs.output) + str(response))

    async def test_ack_failure_stops_writes(self):
        ctx = self.context("pause", id=12)
        ctx.defer = AsyncMock(side_effect=RuntimeError)
        with self.assertRaises(RuntimeError):
            await self.bot.interactions_by_scope[GUILD][ctx.invoke_target](ctx)
        self.post.assert_not_called()
        self.assertFalse(self.bot.access.active)

    async def test_denial_flood_is_bounded(self):
        ctx = self.context("list", actor=999)
        ctx.send = AsyncMock()
        operation = AsyncMock()
        with self.assertLogs("transmission-discord-bot", level="WARNING"):
            for _ in range(25):
                await self.bot.access.dispatch(ctx, "list", operation)
        self.assertEqual(ctx.send.await_count, 10)
        operation.assert_not_awaited()
        self.assertFalse(self.bot.access.last)

    def test_global_limit_and_cooldown(self):
        access = self.bot.access
        self.assertTrue(access.acquire(4, "list"))
        self.assertFalse(access.acquire(6, "remove"))
        self.assertTrue(access.acquire(5, "list"))
        self.assertFalse(access.acquire(6, "list"))
        access.active.clear()
        self.assertFalse(access.acquire(4, "list"))
        for _ in range(18):
            access.last.clear()
            self.assertTrue(access.acquire(4, "help"))
            access.active.clear()
        self.assertFalse(access.acquire(6, "list"))

    async def test_cancel_does_not_free_running_slot(self):
        ctx = self.context("pause", id=12)
        ctx.defer, ctx.send = AsyncMock(), AsyncMock()
        started, finish = asyncio.Event(), asyncio.Event()

        async def hold():
            started.set()
            await finish.wait()

        access = self.bot.access
        task = asyncio.create_task(access.dispatch(ctx, "pause", hold))
        await asyncio.wait_for(started.wait(), timeout=2)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertFalse(access.acquire(5, "list"))
        finish.set()
        await asyncio.gather(*access.tasks)
        self.assertFalse(access.active)
