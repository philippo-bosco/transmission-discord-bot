from interactions import Embed, Extension, OptionType, slash_option

from utils.bot import PrivateContext
from utils.rpc import HASH, MAGNET_PREFIX
from utils.torrent_utils import run_rpc, torrent_command, warning


class Add(Extension):
    @torrent_command("add", "Add a torrent by its public v1 info hash.")
    @slash_option(
        name="url",
        description="40 hex digits or a magnet containing only xt=urn:btih:<hash>",
        opt_type=OptionType.STRING,
        required=True,
        max_length=60,
    )
    async def add(self, ctx: PrivateContext, url: str):
        info_hash = url.removeprefix(MAGNET_PREFIX) if isinstance(url, str) else ""
        if not HASH.fullmatch(info_hash):
            return warning(
                "Use a 40-digit hex info hash without URLs, trackers or parameters."
            )
        magnet = MAGNET_PREFIX + info_hash.lower()

        def add_torrent(client):
            torrent = client.add_torrent(magnet)
            return Embed(
                title=f"Torrent {int(torrent.id)} added or already present",
                color=0x2ECC71,
            )

        return await run_rpc(ctx, add_torrent)
