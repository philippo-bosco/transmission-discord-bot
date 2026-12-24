from interactions import CommandType, Embed, Extension, OptionType, listen, slash_option

from utils.bot import PrivateContext
from utils.logging import logger
from utils.magnet import MAX_URL_LENGTH, normalize_magnet
from utils.torrent_utils import run_rpc, torrent_command, warning


class Add(Extension):
    @listen()
    async def on_startup(self):
        # Startup runs once after interactions.py syncs the configured guild.
        # Read back Discord's definition even when it skipped the update.
        scope = self.bot.debug_scope
        if not scope:
            return
        try:
            commands = await self.bot.get_remote_commands(scope)
        except Exception:  # noqa: BLE001 - never log Discord response details
            logger.warning("Could not verify /torrents add registration on Discord")
            return
        verified = any(
            option.get("name") == "url"
            and option.get("type") == OptionType.STRING
            and option.get("required") is True
            and option.get("max_length") == MAX_URL_LENGTH
            for command in commands
            if command.get("type") == CommandType.CHAT_INPUT
            and command.get("name") == "torrents"
            for sub in command.get("options", [])
            if sub.get("type") == OptionType.SUB_COMMAND and sub.get("name") == "add"
            for option in sub.get("options", [])
        )
        if verified:
            logger.info(
                "Discord confirmed /torrents add url max_length=%d", MAX_URL_LENGTH
            )
        else:
            logger.error("Discord /torrents add definition missing or out of date")

    @torrent_command("add", "Add a public torrent from a magnet link or v1 info hash.")
    @slash_option(
        name="url",
        description=(
            f"Public magnet (v1 hex/Base32, max {MAX_URL_LENGTH}) or 40 hex digits. "
            "Trackers ignored. Never paste passkeys."
        ),
        opt_type=OptionType.STRING,
        required=True,
        max_length=MAX_URL_LENGTH,
    )
    async def add(self, ctx: PrivateContext, url: str):
        magnet = normalize_magnet(url)
        if magnet is None:
            return warning(
                "Use 40 hex digits or a magnet with one v1 btih (40 hex or 32 Base32 characters). "
                f"Maximum {MAX_URL_LENGTH} characters."
            )

        def add_torrent(client):
            torrent = client.add_torrent(magnet)
            return Embed(
                title=f"Torrent {int(torrent.id)} added or already present",
                color=0x2ECC71,
            )

        return await run_rpc(ctx, add_torrent)
