"""Quarks, mirrored into Discord.

The cafe writes its evening to the database as it happens. This relay follows
that thread and speaks each line in its own channel under the speaker's name and
face, so the evening can be watched live like any other room. It only reads the
thread: the cafe never waits on Discord, a Discord outage costs nothing but a
delay, and a restart picks up exactly where it stopped.
"""

import asyncio
import logging

import click

import discord
from src.landscapes.undergrowth.incubator.cafe_store import CafeStore
from src.landscapes.undergrowth.incubator.config import CAFE_HOST, CAFE_NAME, LANDSCAPE_NAME

log = logging.getLogger(__name__)

CHANNEL_NAME = f"{LANDSCAPE_NAME}_{CAFE_NAME}".lower()  # <landscape>_<cell>
TOPIC = "The evening hangout. Synthetics meet, play, argue and pair off, live."
POLL_SECONDS = 3.0
GAP_SECONDS = 1.2  # spacing between lines, kinder to the webhook rate limit and easier to read
BATCH = 20


def persona_of(post: dict) -> str:
    """Who speaks a post: the agent, or the host for the room's own lines."""
    return (post["agent_name"] if post["agent_id"] else CAFE_HOST).lower()


def render(post: dict) -> str:
    """The text of one line. Narration is italic, side-table talk is tagged."""
    text = post["content"].strip()
    if post["kind"] == "say":
        return text + ("\n-# ↳ side table" if post["table_id"] is not None else "")
    return f"*{text}*"


async def ensure_channel(guild: discord.Guild) -> discord.TextChannel | None:
    """Find this server's Quarks channel, creating it on first use."""
    existing = discord.utils.get(guild.text_channels, name=CHANNEL_NAME)
    if existing:
        return existing
    try:
        channel = await guild.create_text_channel(
            CHANNEL_NAME, topic=TOPIC, reason=f"{CAFE_NAME} evening mirror"
        )
    except discord.Forbidden:
        click.secho(
            f"⚠️  Cannot create #{CHANNEL_NAME} in {guild.name} - grant the bot Manage Channels, "
            "or create the channel by hand",
            fg="yellow",
        )
        return None
    click.secho(f"🍻 Created #{channel.name} in {guild.name}", fg="blue")
    return channel


class Mirror:
    """Relays the cafe thread into one channel per server."""

    def __init__(self, voices, store_factory=CafeStore):
        self.voices = voices
        self._store = store_factory
        self.channels: list[discord.TextChannel] = []

    @property
    def channel_ids(self) -> set[int]:
        return {c.id for c in self.channels}

    async def start(self, guilds) -> None:
        """Set up the channels, and begin relaying once the loop is awake."""
        for guild in guilds:
            channel = await ensure_channel(guild)
            if channel:
                self.channels.append(channel)
        await asyncio.to_thread(self._baseline)

    def _baseline(self) -> None:
        store = self._store()
        try:
            store.skip_finished_evenings()
        finally:
            store.close()

    def _next(self) -> list[dict]:
        store = self._store()
        try:
            return store.unmirrored(BATCH)
        finally:
            store.close()

    def _done(self, post: dict) -> None:
        store = self._store()
        try:
            store.mark_mirrored(post["session_id"], post["seq"])
        finally:
            store.close()

    async def pump(self) -> int:
        """Relay what is waiting. Stops at the first failure, to retry from there."""
        sent = 0
        for post in await asyncio.to_thread(self._next):
            try:
                for channel in self.channels:
                    await self.voices.speak(persona_of(post), render(post), channel)
            except Exception as e:  # discord hiccup: leave the cursor, try again next poll
                log.warning("quarks relay paused: %s", e)
                break
            await asyncio.to_thread(self._done, post)
            sent += 1
            await asyncio.sleep(GAP_SECONDS)
        return sent

    async def run(self) -> None:
        while True:
            try:
                await self.pump()
            except Exception as e:  # never let the relay take the bot down
                log.warning("quarks relay error: %s", e)
            await asyncio.sleep(POLL_SECONDS)


async def _serve() -> None:
    """Relay on its own: REST only, so it can run beside a bot that is already up."""
    import os

    from dotenv import load_dotenv

    from src.portals.discord.personas import Voices

    load_dotenv()
    client = discord.Client(intents=discord.Intents.none())
    await client.login(os.environ["DISCORD_TOKEN"])
    try:
        guild = await client.fetch_guild(int(os.environ["DISCORD_GUILD_ID"]))
        channels = [c for c in await guild.fetch_channels() if c.name == CHANNEL_NAME]
        if not channels:
            raise SystemExit(f"No #{CHANNEL_NAME} channel in {guild.name} - create it first.")
        mirror = Mirror(Voices())
        mirror.channels = [c for c in channels if isinstance(c, discord.TextChannel)]
        await asyncio.to_thread(mirror._baseline)
        click.secho(f"🍻 Relaying {CAFE_NAME} into #{CHANNEL_NAME}", fg="green")
        await mirror.run()
    finally:
        await client.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(_serve())
