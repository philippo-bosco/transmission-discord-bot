from interactions import Embed, Extension

from utils.bot import PrivateContext
from utils.torrent_utils import find_torrent, run_rpc, torrent_command, torrent_id


class Resume(Extension):
    @torrent_command("resume", "Resume a torrent by ID.")
    @torrent_id()
    async def resume(self, ctx: PrivateContext, id: int):
        def resume_torrent(client):
            torrent = find_torrent(client, id)
            if not torrent:
                return Embed(title="Torrent not found", color=0xF1C40F)
            if not torrent.status.stopped:
                return Embed(
                    title=f"Torrent {id} is already {torrent.status.value}",
                    color=0x3498DB,
                )
            client.start_torrent(torrent.hash_string)
            return Embed(title=f"Torrent {id} resumed", color=0x2ECC71)

        return await run_rpc(ctx, resume_torrent)
