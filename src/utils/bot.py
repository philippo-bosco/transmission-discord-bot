from interactions import (
    Client,
    Intents,
    InteractionType,
    OptionType,
    SlashContext,
    listen,
)

from utils.access import COMMANDS, Access
from utils.env import Settings
from utils.logging import library_logger, logger


class PrivateContext(SlashContext["TorrentBot"]):
    """Use the member in this interaction, not a possibly older cached Member."""

    verified_member: bool = False

    @classmethod
    def from_dict(cls, client: "TorrentBot", payload):
        member = payload.get("member") or {}
        user = member.get("user") or {}
        roles = member.get("roles")
        verified = (
            payload.get("type") == InteractionType.APPLICATION_COMMAND
            and payload.get("application_id") == str(client.app.id)
            and not user.get("bot")
            and not user.get("system")
            and not member.get("pending")
            and isinstance(roles, list)
            and str(client.settings.role_id) in roles
        )
        user_id = user.get("id")
        # Discord can omit the options array on a parameterless subcommand.
        for option in payload.get("data", {}).get("options", []):
            if option.get("type") == OptionType.SUB_COMMAND:
                option.setdefault("options", [])
        ctx = super().from_dict(client, payload)
        ctx.verified_member = verified and str(ctx.author_id) == user_id
        return ctx

    async def defer(self, **kwargs):
        kwargs["ephemeral"] = True
        await super().defer(**kwargs)

    async def send(self, *args, **kwargs):
        kwargs.update(ephemeral=True, allowed_mentions={"parse": []})
        return await super().send(*args, **kwargs)

    respond = send


class TorrentBot(Client):
    def __init__(self, settings: Settings):
        super().__init__(
            intents=Intents.GUILDS,
            debug_scope=settings.server_id,
            slash_context=PrivateContext,
            sync_interactions=True,
            send_command_tracebacks=False,
            logger=library_logger,
        )
        self.settings = settings
        self.access = Access(settings)
        for name in sorted(COMMANDS):
            self.load_extension(f"extensions.{name}")
        registered = self.interactions_by_scope
        if set(registered) != {settings.server_id} or set(
            registered[settings.server_id]
        ) != {f"torrents {name}" for name in COMMANDS}:
            raise RuntimeError("Unexpected command registration")

    async def sync_scope(self, cmd_scope, delete_cmds, local_cmds_json):
        if cmd_scope != self.settings.server_id:
            return
        # interactions.py 6.0 serializes zero as null when grouping subcommands.
        for command in local_cmds_json[cmd_scope]:
            command["default_member_permissions"] = "0"
        await super().sync_scope(cmd_scope, delete_cmds, local_cmds_json)

    @listen()
    async def on_ready(self):
        logger.info("Bot ready")

    @listen()
    async def on_command_completion(self, event):
        # The default listener logs all options, including private magnet links.
        pass

    @listen()
    async def on_command_error(self, event):
        logger.error("Discord command failed")

    @listen()
    async def on_error(self, event):
        logger.error("Discord event failed")
