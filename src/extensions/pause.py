from interactions import Embed, Extension

from utils.bot import PrivateContext
from utils.torrent_utils import find_torrent, run_rpc, torrent_command, torrent_id


class Pause(Extension):
    @torrent_command("pause", "Pause a torrent by ID.")
    @torrent_id()
    async def pause(self, ctx: PrivateContext, id: int):
        def pause_torrent(client):
            torrent = find_torrent(client, id)
            if not torrent:
                return Embed(title="Torrent not found", color=0xF1C40F)
            if torrent.status.stopped:
                return Embed(
                    title=f"Torrent {id} is already {torrent.status.value}",
                    color=0x3498DB,
                )
            client.stop_torrent(torrent.hash_string)
            return Embed(title=f"Torrent {id} paused", color=0xF1C40F)

        return await run_rpc(ctx, pause_torrent)
