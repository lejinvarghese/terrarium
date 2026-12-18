"""Two-way voice conversation: listen, think with a Terrarium agent, speak, repeat."""

import asyncio
import difflib
import random
import time
from collections.abc import Awaitable, Callable

import click

GREETING = "Hi, I'm here and listening. Go ahead whenever you're ready."
FILLERS = (
    "Let me think about that.",
    "One moment.",
    "Hmm, let me check.",
    "Good question, give me a second.",
)
NUDGE = "I'm still here if you want to talk."
FILLER_AFTER_SECONDS = 4.0  # speak a short filler if the agent hasn't answered by then
NUDGE_AFTER_SILENT_ROUNDS = 4  # roughly half a minute of quiet

STOP_PHRASES = ("stop listening", "goodbye", "good bye", "that's all", "go to sleep")
RETRY_SECONDS = 3.0
STALE_SECONDS = 10.0  # unaddressed recordings older than this are skipped when backlogged

FOLLOW_UP_SECONDS = 45.0  # after an answer, no wake word is needed for this long
WAKE_ACK = "Yes?"
WAKE_PREFIXES = ("hey", "hi", "hello", "okay", "ok", "yo", "oh")
WAKE_WINDOW_WORDS = 4  # the name must be among the first few words spoken
WAKE_MATCH_RATIO = 0.72  # tolerance for how Whisper might spell a name

VOICE_NOTE = (
    "[Voice conversation through Reachy. Your reply is spoken aloud automatically: answer in one "
    "to three short, plain sentences with no lists, links or markdown, and do not use reachy_say "
    "or send messages elsewhere. You can see through the robot's camera with reachy_look; use it "
    "when asked what you see or when sight would help, and never claim to see without it.]"
)
# The reply is spoken for us, so the agent must not also speak or message on its own.
BLOCKED_TOOLS = [
    # Speech from the room is not an authenticated request, so no machine-level tools.
    "Bash",
    "Edit",
    "Write",
    "NotebookEdit",
    "Agent",
    "Read",  # the working directory holds credentials; nothing said in the room may read them
    "Glob",
    "Grep",
    "Skill",
    "mcp__terrarium__reachy_say",
    "mcp__terrarium__reachy_emote",
    "mcp__terrarium__send_telegram_message",
    "mcp__terrarium__send_discord_message",
]


def is_stop_phrase(text: str) -> bool:
    """True if the speaker asked to end the conversation."""
    lowered = text.lower().strip(" .!?")
    return any(lowered == phrase or lowered.endswith(phrase) for phrase in STOP_PHRASES)


def strip_wake_word(text: str, word: str) -> str | None:
    """The request that follows the wake word, or None if the name was not said.

    The name must be among the first few words, spelled close enough to forgive
    a speech model's guess ("Cassia" heard as "Kasia").
    """
    words = text.split()
    for index, raw in enumerate(words[:WAKE_WINDOW_WORDS]):
        token = raw.strip(".,!?;:'\"").lower()
        if token in WAKE_PREFIXES:
            continue
        if difflib.SequenceMatcher(None, token, word.lower()).ratio() >= WAKE_MATCH_RATIO:
            return " ".join(words[index + 1 :]).strip(" ,.!?")
    return None


TURN_NOTE = "[Spoken reply: one to three short sentences, no markdown.]"
FIRST_TURN_NOTE = (
    "[New conversation: before your first reply, call get_profile so you know who you are "
    "talking to, and use search_memory when earlier context would help.]"
)


def voice_prompt(text: str, first_turn: bool = False) -> str:
    notes = f"{FIRST_TURN_NOTE}\n" if first_turn else ""
    return f"{VOICE_NOTE}\n{notes}\n{text}"


class Brain:
    """A Terrarium agent held in one long-lived Claude process for the whole conversation."""

    def __init__(self, persona: str, agent=None) -> None:
        from src.portals.reachy.agent import PersistentAgent

        self.persona = persona
        self.agent = agent or PersistentAgent(persona, blocked_tools=BLOCKED_TOOLS)
        self._warm: asyncio.Future | None = None

    def start(self) -> None:
        """Begin loading the agent now (tools, profile) so the first answer is not slow."""
        self._warm = asyncio.ensure_future(self._warm_up())

    async def _warm_up(self) -> None:
        try:
            await self.agent.send(voice_prompt("Reply with only the word: ready.", first_turn=True))
        except Exception as e:
            click.secho(f"⚠️  agent warm-up failed: {e}", fg="yellow")

    async def ask(self, text: str) -> str:
        if self._warm is not None:
            await self._warm  # never fails: _warm_up reports its own errors
            self._warm = None
        return await self.agent.send(f"{TURN_NOTE}\n{text}")

    async def close(self) -> None:
        if self._warm is not None:
            self._warm.cancel()
        await self.agent.close()


class Conversation:
    """The listen -> understand -> answer -> speak loop, with every dependency injected."""

    def __init__(
        self,
        listen: Callable[[], Awaitable[dict]],
        transcribe: Callable[[bytes, int], str],
        ask: Callable[[str], Awaitable[str]],
        say: Callable[[str], Awaitable[object]],
        think: Callable[[], Awaitable[object]],
        pause: Callable[[float], Awaitable[object]] = asyncio.sleep,
        greeting: str | None = GREETING,
        filler_after: float = FILLER_AFTER_SECONDS,
        wake_word: str | None = None,
        follow_up: float = FOLLOW_UP_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.listen = listen
        self.transcribe = transcribe
        self.ask = ask
        self.say = say
        self.think = think
        self.pause = pause
        self.greeting = greeting
        self.filler_after = filler_after
        self.wake_word = wake_word
        self.follow_up = follow_up
        self.clock = clock
        self.awake_until = 0.0
        self.heard_at = 0.0

    async def _capture(self, inbox: asyncio.Queue) -> None:
        """Keep the microphone open: queue each utterance the moment it ends.

        Capturing never waits for transcription or for the agent, so speech that
        arrives meanwhile (including the wake word) is not lost.
        """
        while True:
            try:
                heard = await self.listen()
            except Exception as e:
                click.secho(f"⚠️  Can't reach Reachy ({e}); retrying", fg="yellow")
                await self.pause(RETRY_SECONDS)
                await asyncio.sleep(0)
                continue
            if heard["heard"]:
                inbox.put_nowait((heard, self.clock()))
            elif not heard.get("interrupted"):
                inbox.put_nowait(None)  # a quiet round
            await asyncio.sleep(0)

    def _is_stale(self, spoke_at: float, inbox: asyncio.Queue) -> bool:
        """Sleeping, backlogged and old: not worth transcribing."""
        asleep = bool(self.wake_word) and spoke_at >= self.awake_until
        return asleep and not inbox.empty() and self.clock() - spoke_at > STALE_SECONDS

    async def _transcribe(self, heard: dict) -> str:
        started = time.monotonic()
        loop = asyncio.get_running_loop()
        text = await loop.run_in_executor(None, self.transcribe, heard["pcm"], heard["sample_rate"])
        took = time.monotonic() - started
        click.secho(f"   ({heard['seconds']}s of audio, transcribed in {took:.1f}s)", dim=True)
        return text

    async def _answer(self, text: str) -> str:
        """Ask the agent; if it is slow, say a short filler so there is no dead air."""
        pending = asyncio.ensure_future(self.ask(text))
        done, _ = await asyncio.wait({pending}, timeout=self.filler_after)
        if not done:
            await self.say(random.choice(FILLERS))
        return await pending

    async def respond(self, text: str) -> None:
        """Think about what was said and speak the answer; failures are spoken, not fatal."""
        try:
            await self.think()
            reply = await self._answer(text)
        except Exception as e:
            click.secho(f"🔥 Agent error: {e}", fg="red")
            reply = "Sorry, I had trouble thinking about that."
        if reply:
            click.echo(f"🤖 {reply}")
            await self.say(reply)

    def _request_from(self, text: str) -> str | None:
        """What to act on: everything while awake, else only what follows the wake word."""
        if not self.wake_word:
            return text
        if self.heard_at < self.awake_until:
            return text
        request = strip_wake_word(text, self.wake_word)
        if request is None:
            click.secho(f'💤 ignored (no "{self.wake_word}"): {text}', dim=True)
        return request

    async def _handle(self, text: str) -> bool:
        """Act on one heard utterance; False means the conversation is over."""
        request = self._request_from(text)
        if request is None:
            return True  # not addressed to us
        if request == "" or is_stop_phrase(request):
            if request:
                await self.say("Okay, I'll stop listening. Goodbye.")
                return False
            click.secho(f"🔔 woke up; listening for {self.follow_up:.0f}s", fg="green")
            await self.say(WAKE_ACK)
            self.awake_until = self.clock() + self.follow_up
            return True
        click.secho(f"🧠 asking: {request}", dim=True)
        self.awake_until = self.clock() + self.follow_up  # covers what you say while it thinks
        await self.respond(request)
        self.awake_until = self.clock() + self.follow_up
        return True

    async def run(self) -> None:
        """Converse until a stop phrase is heard; Ctrl+C also ends it."""
        if self.greeting and not self.wake_word:
            await self.say(self.greeting)
        inbox: asyncio.Queue = asyncio.Queue()
        capture = asyncio.ensure_future(self._capture(inbox))
        try:
            await self._converse(inbox)
        finally:
            capture.cancel()

    async def _next_text(self, inbox: asyncio.Queue) -> str | None:
        """The next utterance as text: "" for a quiet round, None if it was skipped as stale."""
        item = await inbox.get()
        if item is None:
            return ""
        heard, spoke_at = item
        if self._is_stale(spoke_at, inbox):
            click.secho("⏭  skipped an old, unaddressed recording", dim=True)
            return None
        self.heard_at = spoke_at
        return await self._transcribe(heard)

    async def _nudge_if_quiet(self, quiet_rounds: int) -> None:
        if quiet_rounds == NUDGE_AFTER_SILENT_ROUNDS and not self.wake_word:
            await self.say(NUDGE)

    async def _converse(self, inbox: asyncio.Queue) -> None:
        quiet_rounds = 0
        while True:
            text = await self._next_text(inbox)
            if text is None:
                continue
            quiet_rounds = 0 if text else quiet_rounds + 1
            if not text:
                await self._nudge_if_quiet(quiet_rounds)
                continue
            click.echo(f"🎤 you: {text}")
            if not await self._handle(text):
                return
