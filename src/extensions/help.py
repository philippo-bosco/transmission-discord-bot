from interactions import Embed, Extension

from utils.bot import PrivateContext
from utils.torrent_utils import torrent_command


class Help(Extension):
    @torrent_command("help", "Show available commands.")
    async def help(self, ctx: PrivateContext):
        commands = {
            "list": "Show torrent IDs, state and progress. Optionally select a page.",
            "help": "Show this guide.",
        }
        if ctx.author_id in ctx.client.settings.operators:
            commands.update(
                add=(
                    "Paste a public magnet (v1 hex or Base32) or 40 hex digits in url. "
                    "Never paste private tracker links. Set destination to an absolute "
                    "path inside Transmission or omit it to use its default folder."
                ),
                pause="Stop one torrent by ID.",
                resume="Resume one stopped torrent by ID.",
                remove="Request a private confirmation code. Files are always kept.",
            )
        embed = Embed(title="Transmission • Commands", color=0x11806A)
        for command, description in commands.items():
            embed.add_field(
                name=f"/torrents {command}", value=description, inline=False
            )
        return embed
