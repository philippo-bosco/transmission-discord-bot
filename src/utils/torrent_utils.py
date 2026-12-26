import asyncio
from collections.abc import Callable
from functools import wraps
from inspect import signature

from interactions import (
    ContextType,
    Embed,
    OptionType,
    Permissions,
    slash_command,
    slash_option,
)
from transmission_rpc import (
    Client,
    Status,
    Torrent,
    TransmissionError,
    TransmissionTimeoutError,
)

from utils.bot import PrivateContext
from utils.logging import logger
from utils.rpc import HASH, RPC_ERRORS, PrivateClient, connect

ICONS = {
    Status.DOWNLOADING: "⬇️",
    Status.SEEDING: "⬆️",
    Status.STOPPED: "⏸️",
    Status.CHECKING: "🔍",
    Status.DOWNLOAD_PENDING: "⏳",
    Status.SEED_PENDING: "⏳",
    Status.CHECK_PENDING: "⏳",
}


def warning(message: str) -> Embed:
    return Embed(title=message, color=0xF1C40F)


def torrent_command(name: str, description: str):
    def decorate(callback):
        params = signature(callback)

        @wraps(callback)
        async def guarded(self, ctx, **options):
            async def operation():
                try:
                    params.bind(self, ctx, **options)
                except TypeError:
                    return warning("Invalid options. Refresh Discord and try again.")
                for key in ("id", "page"):
                    if key in options:
                        value = options[key]
                        if type(value) is not int or not 1 <= value <= 2**31 - 1:
                            return warning("Invalid number.")
                return await callback(self, ctx, **options)

            await ctx.client.access.dispatch(ctx, name, operation)

        return slash_command(
            name="torrents",
            description="Manage Transmission",
            sub_cmd_name=name,
            sub_cmd_description=description,
            default_member_permissions=Permissions(0),
            contexts=[ContextType.GUILD],
        )(guarded)

    return decorate


def torrent_id():
    return slash_option(
        name="id",
        description="Torrent ID from /torrents list",
        opt_type=OptionType.INTEGER,
        required=True,
        min_value=1,
        max_value=2**31 - 1,
    )


def safe_name(name: str) -> str:
    # Keep letters and numbers, suppress Markdown, links, mentions and bidi controls.
    text = "".join(c if c.isalnum() or c in " -+()" else " " for c in name[:160])
    return " ".join(text.split()) or "Unnamed"


def add_torrent_field(embed: Embed, torrent: Torrent) -> None:
    status = torrent.status
    name = safe_name(torrent.name)
    if not torrent.name.strip() or HASH.fullmatch(torrent.name):
        name = "Waiting for metadata"
    embed.add_field(
        name=f"{ICONS[status]} ID: {int(torrent.id)}",
        value=f"**Name:** {name}\n**Status:** {status.value}\n**Progress:** {torrent.progress:.1f}%",
        inline=False,
    )


def find_torrent(client: Client, torrent_id: int) -> Torrent | None:
    torrents = client.get_torrents(ids=[torrent_id], arguments=["name", "status"])
    if len(torrents) != 1 or torrents[0].id != torrent_id:
        return None
    torrent = torrents[0]
    if not HASH.fullmatch(torrent.hash_string):
        raise TransmissionError("Invalid torrent hash")
    return torrent


async def run_rpc(
    ctx: PrivateContext, operation: Callable[[PrivateClient], Embed]
) -> Embed:
    settings = ctx.client.settings
    access = ctx.client.access
    command = access.active.get(ctx.author_id)
    if not command or not access.authorize(ctx, command):
        return warning("Access denied.")

    def execute():
        with connect(settings, command) as client:
            return operation(client)

    try:
        return await asyncio.to_thread(execute)
    except RPC_ERRORS as exc:
        logger.error("RPC operation failed (%s)", type(exc).__name__)
        if command == "add":
            message = (
                "Add request timed out."
                if isinstance(exc, TransmissionTimeoutError)
                else "Could not confirm the addition."
            )
            return warning(f"{message} Check /torrents list before retrying.")
        if isinstance(exc, TransmissionTimeoutError):
            return warning(
                "Request timed out. Check the torrent state before retrying."
            )
        return warning("Request failed. Check the torrent state before retrying.")
