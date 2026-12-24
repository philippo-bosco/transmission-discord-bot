import argparse
from pathlib import Path

from utils.bot import TorrentBot
from utils.env import ROOT, Settings, configuration, read_secret
from utils.logging import setup_logging
from utils.rpc import RPC_ERRORS, connect


def main():
    parser = argparse.ArgumentParser(description="Transmission Discord Bot")
    checks = parser.add_mutually_exclusive_group()
    checks.add_argument("--check", action="store_true", help="Load commands offline")
    checks.add_argument(
        "--check-config",
        action="store_true",
        help="Validate local access settings and secret files offline",
    )
    checks.add_argument(
        "--check-transmission",
        action="store_true",
        help="Test authenticated RPC without Discord",
    )
    args = parser.parse_args()
    if args.check:
        bot = TorrentBot(
            Settings(1, 2, 3, frozenset(), frozenset(), "localhost", 9091, "", "")
        )
        print("Loaded commands:", ", ".join(sorted(bot.interactions_by_scope[1])))
        return

    setup_logging()
    try:
        env = configuration()
        directory = Path(env["BOT_SECRETS_DIR"] or ROOT / "secrets")
        settings = Settings.from_env(env, directory)
    except (ValueError, OSError):
        parser.error(
            "Invalid configuration or unreadable secrets. Check the deployment guide."
        )

    if args.check_transmission:
        try:
            with connect(settings) as client:
                client.get_torrents(arguments=["id"])
        except RPC_ERRORS:
            raise SystemExit(
                "RPC check failed. Verify private DNS, protocol, port, credentials and any TLS certificate."
            ) from None
        print("Transmission RPC OK")
        return

    try:
        token = read_secret(directory, "discord_token")
    except ValueError:
        parser.error("Missing or unreadable Discord token file.")
    if args.check_config:
        print("Local configuration OK")
        return

    try:
        TorrentBot(settings).start(token=token)
    except Exception as exc:  # noqa: BLE001 - final boundary for dependency failures
        # Never include exception text or an HTTP traceback in container logs.
        raise SystemExit(
            f"Bot startup or connection failed ({type(exc).__name__})"
        ) from None


if __name__ == "__main__":
    main()
