import asyncio
import time
from collections import deque
from dataclasses import dataclass

from utils.env import Settings
from utils.logging import logger

READ = frozenset({"help", "list"})
WRITE = frozenset({"add", "pause", "resume", "remove"})
COMMANDS = READ | WRITE


@dataclass(frozen=True)
class Confirmation:
    torrent_id: int
    info_hash: str
    code: str
    expires: float


class Access:
    """One event loop, no waiting queue. State is bounded by the user allowlist."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.last = {}
        self.recent = deque()
        self.active = {}
        self.pending: dict[int, Confirmation] = {}
        self.tasks = set()
        self.rejections = deque()
        self.replying = 0

    def authorize(self, ctx, command: str) -> bool:
        s = self.settings
        return (
            ctx.guild_id == s.server_id
            and ctx.channel_id == s.channel_id
            and getattr(ctx, "verified_member", False) is True
            and ctx.author_id in s.users
            and ctx.invoke_target == f"torrents {command}"
            and (command in READ or (command in WRITE and ctx.author_id in s.operators))
        )

    def acquire(self, actor: int, command: str) -> bool:
        now = time.monotonic()
        while self.recent and self.recent[0] <= now - 60:
            self.recent.popleft()
        if (
            actor in self.active
            or now - self.last.get(actor, -5) < 5
            or len(self.recent) >= 20
            or len(self.active) >= 2
            or (self.active and command in WRITE)
            or any(name in WRITE for name in self.active.values())
        ):
            return False
        self.last[actor] = now
        self.recent.append(now)
        self.active[actor] = command
        return True

    async def reject(self, ctx, message):
        # Do not let a burst of denials build an unbounded queue of Discord calls.
        now = time.monotonic()
        while self.rejections and self.rejections[0] <= now - 10:
            self.rejections.popleft()
        if self.replying >= 2 or len(self.rejections) >= 10:
            return
        self.rejections.append(now)
        self.replying += 1
        try:
            logger.warning("Command rejected")
            await ctx.send(message, ephemeral=True)
        finally:
            self.replying -= 1

    async def dispatch(self, ctx, name, operation):
        if not self.authorize(ctx, name):
            await self.reject(ctx, "Access denied.")
            return
        actor = ctx.author_id
        if not self.acquire(actor, name):
            await self.reject(ctx, "Busy or rate limited. Try again later.")
            return

        # Fail closed if Discord cannot acknowledge the private reply.
        acknowledged = False
        try:
            await ctx.defer(ephemeral=True)
            acknowledged = True
        finally:
            if not acknowledged:
                self.active.pop(actor, None)

        async def run():
            try:
                result = await operation()
                await ctx.send(
                    embeds=result, ephemeral=True, allowed_mentions={"parse": []}
                )
            finally:
                self.active.pop(actor, None)

        # Cancelling the caller cannot stop an RPC already running in a thread.
        # Keep its slot until the operation really finishes.
        task = asyncio.create_task(run())
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        await asyncio.shield(task)
