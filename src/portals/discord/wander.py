"""The synths' walks, relayed into Discord, with a way for people to join a meeting.

The landscape writes each arrival, line and reflection to the database as a scene. This relay
follows that log and speaks each line in its own channel under the synth's name and face;
narration comes from the bot in italics. It also goes the other way: whatever a person types in
the channel is stored as visitor words, which a meeting in progress hears on its next line.
Like the other relays it only reads and writes the database, so the incubator never waits on
Discord and a restart picks up exactly where it stopped.
"""

import asyncio
import logging

import discord
from src.landscapes.undergrowth.config import LANDSCAPE_NAME
from src.landscapes.undergrowth.store import Store
from src.landscapes.undergrowth.visits import Visits

log = logging.getLogger(__name__)

CHANNEL_NAME = f"{LANDSCAPE_NAME}_wander"
TOPIC = "Where the synths walk. Say something during a meeting and they will hear you."
POLL_SECONDS = 4.0
GAP_SECONDS = 1.2
BATCH = 15
NARRATION = {"arrive", "narrate"}


def render(scene: dict) -> str:
    """The text of one line: narration is italic, speech is plain, a reflection is marked."""
    text = scene["content"].strip()
    if scene["kind"] in NARRATION:
        return f"*{text}*"
    if scene["kind"] == "reflect":
        return f"{text}\n-# ↳ taking it home"
    return text


async def ensure_channel(guild: discord.Guild) -> discord.TextChannel | None:
    """Find this server's wander channel, creating it on first use."""
    existing = discord.utils.get(guild.text_channels, name=CHANNEL_NAME)
    if existing:
        return existing
    try:
        return await guild.create_text_channel(
            CHANNEL_NAME, topic=TOPIC, reason="synth walks relay"
        )
    except discord.Forbidden:
        log.warning(
            "cannot create #%s in %s - grant Manage Channels or make it", CHANNEL_NAME, guild.name
        )
        return None


class WanderRelay:
    """Relays the scene log into one channel per server, and takes people's words back."""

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

    def _with_visits(self, fn):
        store = self._store()
        try:
            return fn(Visits(store.conn))
        finally:
            store.close()

    def hear(self, name: str, text: str) -> None:
        """A person spoke in the channel; the next line of a meeting will hear it."""
        self._with_visits(lambda v: v.add_words(name, text))

    async def _speak(self, scene: dict) -> None:
        for channel in self.channels:
            if scene["kind"] in NARRATION or not scene["agent_name"]:
                await channel.send(render(scene))
            else:
                await self.voices.speak(scene["agent_name"].lower(), render(scene), channel)

    async def pump(self) -> int:
        """Post what is waiting. Stops at the first failure, to retry from there."""
        sent = 0
        waiting = await asyncio.to_thread(self._with_visits, lambda v: v.unposted(BATCH))
        for scene in waiting:
            try:
                await self._speak(scene)
            except Exception as e:  # discord hiccup: leave it queued, try again next poll
                log.warning("wander relay paused: %s", e)
                break
            await asyncio.to_thread(self._with_visits, lambda v, i=scene["id"]: v.mark_posted(i))
            sent += 1
            await asyncio.sleep(GAP_SECONDS)
        return sent

    async def run(self) -> None:
        while True:
            try:
                await self.pump()
            except Exception as e:  # never let the relay take the bot down
                log.warning("wander relay error: %s", e)
            await asyncio.sleep(POLL_SECONDS)
