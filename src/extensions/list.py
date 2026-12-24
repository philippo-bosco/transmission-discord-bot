from interactions import Embed, Extension, OptionType, slash_option
from transmission_rpc import Client, Status

from utils.bot import PrivateContext
from utils.rpc import PAGE_SIZE
from utils.torrent_utils import run_rpc, safe_name, torrent_command

ICONS = {
    Status.DOWNLOADING: "⬇️",
    Status.SEEDING: "⬆️",
    Status.STOPPED: "⏸️",
    Status.CHECKING: "🔍",
    Status.DOWNLOAD_PENDING: "⏳",
    Status.SEED_PENDING: "⏳",
    Status.CHECK_PENDING: "⏳",
}


def torrent_page(client: Client, page: int) -> Embed:
    # Transmission has no offset parameter. Fetch names only for the selected IDs.
    ids = sorted(t.id for t in client.get_torrents(arguments=["id"]))
    if not ids:
        return Embed(title="No torrents found", color=0xF1C40F)
    pages = (len(ids) + PAGE_SIZE - 1) // PAGE_SIZE
    if not 1 <= page <= pages:
        return Embed(title=f"Choose a page between 1 and {pages}", color=0xF1C40F)
    start = (page - 1) * PAGE_SIZE
    selected = ids[start : start + PAGE_SIZE]
    torrents = client.get_torrents(
        ids=list(selected), arguments=["name", "status", "percentDone"]
    )
    if sorted(t.id for t in torrents) != selected:
        return Embed(title="List changed. Please refresh.", color=0xF1C40F)
    embed = Embed(title=f"Torrents • {len(ids)} total", color=0x3498DB)
    for torrent in sorted(torrents, key=lambda t: t.id):
        status = torrent.status
        name = safe_name(torrent.name)
        embed.add_field(
            name=f"{ICONS[status]} ID: {int(torrent.id)}",
            value=f"**Name:** {name}\n**Status:** {status.value}\n**Progress:** {torrent.progress:.1f}%",
            inline=False,
        )
    embed.set_footer(text=f"Page {page}/{pages} • /torrents list page:<number>")
    return embed


class List(Extension):
    @torrent_command("list", "Show torrents and their progress.")
    @slash_option(
        name="page", description="Page number", opt_type=OptionType.INTEGER, min_value=1
    )
    async def list(self, ctx: PrivateContext, page: int = 1):
        return await run_rpc(ctx, lambda client: torrent_page(client, page))
