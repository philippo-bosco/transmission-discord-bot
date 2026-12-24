import secrets
import time

from interactions import Embed, Extension, OptionType, slash_option

from utils.access import Confirmation
from utils.bot import PrivateContext
from utils.torrent_utils import (
    find_torrent,
    run_rpc,
    safe_name,
    torrent_command,
    torrent_id,
    warning,
)


class Remove(Extension):
    @torrent_command("remove", "Request or confirm removal. Files are kept.")
    @torrent_id()
    @slash_option(
        name="confirm",
        description="Private one-time confirmation code",
        opt_type=OptionType.STRING,
        max_length=12,
    )
    async def remove(self, ctx: PrivateContext, id: int, confirm: str = ""):
        actor = ctx.author_id
        pending = ctx.client.access.pending
        previous = pending.pop(actor, None)
        if confirm and (
            not previous
            or previous.torrent_id != id
            or previous.expires <= time.monotonic()
            or not isinstance(confirm, str)
            or not confirm.isascii()
            or not secrets.compare_digest(previous.code, confirm)
        ):
            return warning("Confirmation expired or invalid. Nothing removed.")

        def remove_torrent(client):
            torrent = find_torrent(client, id)
            if not torrent:
                return warning("Torrent not found")
            if not confirm:
                code = secrets.token_hex(6)
                pending[actor] = Confirmation(
                    id, torrent.hash_string, code, time.monotonic() + 60
                )
                return Embed(
                    title=f"Remove torrent {id} and keep files?",
                    description=f"{safe_name(torrent.name)}\nWithin 60 seconds use /torrents remove id:{id} confirm:{code}",
                    color=0xF1C40F,
                )
            if (
                previous is None
                or previous.info_hash != torrent.hash_string
                or previous.expires <= time.monotonic()
            ):
                return warning(
                    "Torrent changed or confirmation expired. Nothing removed."
                )
            client.remove_torrent(torrent.hash_string, delete_data=False)
            return Embed(title=f"Torrent {id} removed. Files kept.", color=0x9B59B6)

        return await run_rpc(ctx, remove_torrent)
