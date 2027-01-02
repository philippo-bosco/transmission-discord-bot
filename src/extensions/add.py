from time import sleep

from interactions import CommandType, Embed, Extension, OptionType, listen, slash_option

from utils.bot import PrivateContext
from utils.destinations import MAX_DESTINATION_LENGTH, normalize_destination
from utils.logging import logger
from utils.magnet import MAX_URL_LENGTH, normalize_magnet
from utils.rpc import (
    HASH,
    RPC_ERRORS,
    AddRejected,
    AddResult,
    PrivateClient,
)
from utils.torrent_utils import add_torrent_field, run_rpc, torrent_command, warning

STATUS_RETRIES = 2
DESTINATION_DESCRIPTION = (
    "Absolute path inside Transmission. Leave empty to use its default download folder."
)


def valid_options(options: list[dict[str, object]]) -> bool:
    if len(options) != 2:
        return False
    url, destination = options
    return (
        url.get("name") == "url"
        and url.get("type") == OptionType.STRING
        and url.get("required") is True
        and url.get("max_length") == MAX_URL_LENGTH
        and destination.get("name") == "destination"
        and destination.get("description") == DESTINATION_DESCRIPTION
        and destination.get("type") == OptionType.STRING
        and not destination.get("required")
        and destination.get("max_length") == MAX_DESTINATION_LENGTH
        and not destination.get("choices")
        and not destination.get("autocomplete")
    )


def destination_notice(requested: str | None, reported: object) -> str:
    if requested is None:
        return "Invalid path format. Requested Transmission's default destination."
    # downloadDir reports the setting only. The daemon controls write access.
    if (
        not isinstance(reported, str)
        or not reported.startswith("/")
        or not reported.isprintable()
    ):
        return "Destination sent. Transmission did not confirm the selected directory."
    if reported.rstrip("/") == requested:
        return "Transmission reports the requested destination."
    return "Transmission reports a different destination."


def added_embed(
    client: PrivateClient, result: AddResult, *, destination_supplied: bool
) -> Embed:
    embed = Embed(title="Torrent added", color=0x2ECC71)
    reported_dir = None
    # This runs in run_rpc's worker thread. Retry only the read while the
    # daemon discovers the magnet's metadata, never the mutation.
    try:
        for attempt in range(STATUS_RETRIES + 1):
            if attempt:
                sleep(1)
            torrent = client.get_added_torrent()
            if torrent is None:
                continue
            pending = (
                torrent.get("metadataPercentComplete", 1) < 1
                or not torrent.name.strip()
                or HASH.fullmatch(torrent.name) is not None
            )
            if pending and attempt < STATUS_RETRIES:
                continue
            add_torrent_field(embed, torrent)
            reported_dir = torrent.get("downloadDir")
            if pending:
                embed.set_footer(text="Metadata pending. Refresh with /torrents list.")
            break
    except RPC_ERRORS as exc:
        logger.warning("Added torrent status unavailable (%s)", type(exc).__name__)

    if not embed.fields:
        embed.description = (
            f"Torrent ID {result.torrent_id}. Status unavailable. Check /torrents list."
        )
    if destination_supplied:
        embed.add_field(
            name="Destination",
            value=destination_notice(result.requested_dir, reported_dir),
            inline=False,
        )
    return embed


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
            valid_options(sub.get("options", []))
            for command in commands
            if command.get("type") == CommandType.CHAT_INPUT
            and command.get("name") == "torrents"
            for sub in command.get("options", [])
            if sub.get("type") == OptionType.SUB_COMMAND and sub.get("name") == "add"
        )
        if verified:
            logger.info(
                "Discord confirmed /torrents add url max_length=%d and optional destination",
                MAX_URL_LENGTH,
            )
        else:
            logger.error("Discord /torrents add definition missing or out of date")

    @torrent_command(
        "add", "Add a public magnet or v1 info hash with an optional destination."
    )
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
    @slash_option(
        name="destination",
        description=DESTINATION_DESCRIPTION,
        opt_type=OptionType.STRING,
        required=False,
        max_length=MAX_DESTINATION_LENGTH,
    )
    async def add(self, ctx: PrivateContext, url: str, destination: str | None = None):
        magnet = normalize_magnet(url)
        if magnet is None:
            return warning(
                "Use 40 hex digits or a magnet with one v1 btih (40 hex or 32 Base32 characters). "
                f"Maximum {MAX_URL_LENGTH} characters."
            )

        download_dir = normalize_destination(destination)

        def add_torrent(client: PrivateClient):
            try:
                result = client.add_magnet(magnet, download_dir)
            except AddRejected:
                return Embed(title="Transmission rejected the torrent", color=0xE74C3C)
            if result.duplicate:
                return Embed(
                    title=f"Torrent {result.torrent_id} already present",
                    description="No new torrent was added.",
                    color=0xF1C40F,
                )
            return added_embed(
                client, result, destination_supplied=destination is not None
            )

        return await run_rpc(ctx, add_torrent)
