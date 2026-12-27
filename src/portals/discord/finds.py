"""What the synths find, relayed into Discord.

While exploring, a synth can share a discovery. The incubator only queues it in the
database; this relay follows the queue and speaks each find in its own channel under the
synth's name and face. The incubator never waits on Discord, an outage costs a delay, and a
restart picks up exactly where it stopped.
"""

import asyncio
import logging

import discord
from src.landscapes.undergrowth.config import LANDSCAPE_NAME
from src.landscapes.undergrowth.store import Store

log = logging.getLogger(__name__)

CHANNEL_NAME = f"{LANDSCAPE_NAME}_finds"
TOPIC = "What the synths turn up while exploring, in their own words."
POLL_SECONDS = 15.0
GAP_SECONDS = 1.2
BATCH = 10


async def ensure_channel(guild: discord.Guild) -> discord.TextChannel | None:
    """Find this server's finds channel, creating it on first use."""
    existing = discord.utils.get(guild.text_channels, name=CHANNEL_NAME)
    if existing:
        return existing
    try:
        return await guild.create_text_channel(
            CHANNEL_NAME, topic=TOPIC, reason="synth finds relay"
        )
    except discord.Forbidden:
        log.warning(
            "cannot create #%s in %s - grant Manage Channels or make it", CHANNEL_NAME, guild.name
        )
        return None


class FindsRelay:
    """Relays queued finds into one channel per server."""

    def __init__(self, voices, store_factory=Store):
        self.voices = voices
        self._store = store_factory
        self.channels: list[discord.TextChannel] = []

    @property
    def channel_ids(self) -> set[int]:
        return {c.id for c in self.channels}

    async def start(self, guilds) -> None:
        for guild in guilds:
            channel = await ensure_channel(guild)
            if channel:
                self.channels.append(channel)

    def _next(self) -> list[dict]:
        store = self._store()
        try:
            return store.unposted_finds(BATCH)
        finally:
            store.close()

    def _done(self, find: dict) -> None:
        store = self._store()
        try:
            store.mark_find_posted(find["id"])
        finally:
            store.close()

    async def pump(self) -> int:
        """Post what is waiting. Stops at the first failure, to retry from there."""
        sent = 0
        for find in await asyncio.to_thread(self._next):
            try:
                for channel in self.channels:
                    await self.voices.speak(find["agent_name"].lower(), find["content"], channel)
            except Exception as e:  # discord hiccup: leave it queued, try again next poll
                log.warning("finds relay paused: %s", e)
                break
            await asyncio.to_thread(self._done, find)
            sent += 1
            await asyncio.sleep(GAP_SECONDS)
        return sent

    async def run(self) -> None:
        while True:
            try:
                await self.pump()
            except Exception as e:  # never let the relay take the bot down
                log.warning("finds relay error: %s", e)
            await asyncio.sleep(POLL_SECONDS)
