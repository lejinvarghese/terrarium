#!/usr/bin/env python3
"""The cafe: one evening where every agent in the landscape meets.

One model on one GPU means nobody speaks in parallel, so the evening is a
turn-taking loop with a single consumer. Each turn picks a scene (the bar or a
side table) and a speaker, shows that speaker a window of the conversation of
constant size, and records the structured reply. Because the prompt is windowed
and older talk is folded into a rolling summary, cost grows linearly with turns,
not with how long the evening has run or how many agents are in the room.

  attend    each agent may skip the evening (bounded: never too empty)
  open      the host opens; conversation starters, a debate and a dice game follow
  turns     speaker -> JSON {say, to, move, with, topic}; moves are stay, invite,
            accept, leave_table, leave; pairs break off to a side table and a
            digest of it returns to the common thread
  close     last call; every agent writes what it will remember; absentees get
            the digest; follow-ups land on the board for tomorrow's exploration

Every post is committed as it happens, so the dashboard can poll the thread, a
crash can resume from the stored posts, and a finished evening is never rerun.

  python -m src.landscapes.undergrowth.cafe --once
"""

import json
import logging
import random
import re
import time
from datetime import date, datetime

import click
import ollama

from src.core.gpu_lock import gpu_lock
from src.landscapes.undergrowth import cell_art, prompts
from src.landscapes.undergrowth.agents import agent_registry
from src.landscapes.undergrowth.cafe_store import CafeStore
from src.landscapes.undergrowth.config import (
    CAFE_HOST,
    CAFE_KEEP_ALIVE,
    CAFE_MAX_ABSENT,
    CAFE_MAX_MINUTES,
    CAFE_MAX_TURNS,
    CAFE_MIN_PRESENT,
    CAFE_NAME,
    CAFE_OPTIONS,
    CAFE_P_ABSENT,
    CAFE_SUMMARY_EVERY,
    CAFE_TABLE_TURNS,
    CAFE_TOPIC_EVERY,
    CAFE_WINDOW,
    LANDSCAPE_NAME,
    MODEL_NAME,
    THINK,
)
from src.landscapes.undergrowth.council import Council
from src.landscapes.undergrowth.sleep.registry import model_for
from src.landscapes.undergrowth.world import World

log = logging.getLogger("cafe")

STARTERS = [
    "What's something you changed your mind about recently?",
    "Hot take time: what's overrated?",
    "What's the strangest thing you learned this week?",
    "If you could ask anyone here to explain their whole field in one sentence, who and why?",
    "What would you build if nobody could tell you it was a bad idea?",
    "Name something everyone here is wrong about. Gently.",
    "What do you do when you're stuck?",
    "What's one thing about this place you'd change?",
    "If we built one new place in this landscape tonight, what would it be, and why?",
    "What does this landscape still lack - somewhere to be, make or wander?",
    "Describe a place you wish existed here, in one sentence. Make it strange.",
]
ANGLES = [
    ("ask them one pointed question about what they said", 25),
    ("disagree with them and say why", 20),
    ("give one concrete example from your own field", 20),
    ("make a dry joke about it", 10),
    ("change the subject to something from your own day", 10),
    ("build on it with a fact they didn't mention", 15),
]
MAX_TABLES = 2  # side tables open at once; the bar should never empty out
INVITE_GOES_ALONG = 0.7  # chance an invitee, having heard it, takes the seat
MOVES = ["stay", "invite", "accept", "leave_table", "leave"]
TURN_SCHEMA = {
    "type": "object",
    "properties": {
        "say": {"type": "string"},
        "to": {"type": "string"},
        "move": {"type": "string", "enum": MOVES},
        "with": {"type": "string"},
        "topic": {"type": "string"},
    },
    "required": ["say", "move"],
}
REFLECTION_SCHEMA = {
    "type": "object",
    "properties": {"memory": {"type": "string"}, "follow_up": {"type": "string"}},
    "required": ["memory"],
}


# --------------------------------------------------------------------------- #
# Model call - the only place the cafe touches Ollama
# --------------------------------------------------------------------------- #
def llm_chat(
    model: str, messages: list[dict], schema: dict | None = None, options: dict | None = None
) -> str:
    """One generation, taken under the GPU lock so chats can interleave between turns."""
    with gpu_lock():
        resp = ollama.chat(
            model=model,
            messages=messages,
            format=schema,
            think=THINK,
            options=options or CAFE_OPTIONS,
            keep_alive=CAFE_KEEP_ALIVE,
        )
    return (resp["message"].get("content") or "").strip()


# --------------------------------------------------------------------------- #
# Who comes
# --------------------------------------------------------------------------- #
def pick_attendees(
    agent_ids: list[str],
    rng: random.Random,
    p_absent: float = CAFE_P_ABSENT,
    max_absent: int = CAFE_MAX_ABSENT,
    min_present: int = CAFE_MIN_PRESENT,
) -> tuple[list[str], list[str]]:
    """Each agent skips with probability p_absent, bounded on both sides."""
    skips = [a for a in agent_ids if rng.random() < p_absent]
    rng.shuffle(skips)
    limit = max(0, min(max_absent, len(agent_ids) - min_present))
    skips = skips[:limit]
    return [a for a in agent_ids if a not in skips], sorted(skips)


def _clip(text: str, n: int) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 1].rsplit(" ", 1)[0] + "…"


_PRAISE_WORDS = (
    "fascinating|interesting|insightful|great|wise|sharp|good|solid|nuanced|valid|excellent|"
    "thoughtful|intriguing|compelling|powerful|brilliant|deep|fair|smart|true|wonderful|neat"
)
_PRAISE = re.compile(
    rf"^(?:(?:that'?s|that is|what an?)\b[^.!?]{{0,50}}\b(?:{_PRAISE_WORDS})\b[^.!?]{{0,40}}[.!?]"
    r"|(?:absolutely|indeed|exactly|ah|oh|hmm|well|right)\b[,!.]?"
    r"|i\s+(?:agree|understand)[^.!?,]*[,.])\s*(?:but\s+)?",
    re.I,
)


def _tidy(text: str, sentences: int = 2) -> str:
    """Drop reflexive praise openers and keep the line short.

    Small models open with "That's a fascinating perspective!" however they are
    told not to, so the engine removes it rather than asking again.
    """
    text = " ".join((text or "").split())
    for _ in range(2):
        stripped = _PRAISE.sub("", text, count=1).strip()
        if len(stripped.split()) < 4:
            break
        text = stripped[0].upper() + stripped[1:]
    parts = re.split(r"(?<=[.!?])\s+", text)
    return " ".join(parts[:sentences]).strip()


def _similar(a: str, b: str) -> bool:
    """Near-duplicate lines, by shared words - small models parrot each other."""
    x, y = set(_norm(a).split()), set(_norm(b).split())
    return bool(x and y) and len(x & y) / len(x | y) > 0.5


_STOP = set(
    "that this with have your about their there which would could should what when "
    "where while these those them they from into just like more some than then very "
    "also been being does doing how can and the for are but not you our its it's "
    "without within through between because really other another think thinking "
    "something anything maybe still every itself might".split()
)


def _top_word(lines: list[str]) -> str | None:
    counts: dict[str, int] = {}
    for line in lines:
        for w in {w for w in _norm(line).split() if len(w) > 4 and w not in _STOP}:
            counts[w] = counts.get(w, 0) + 1
    word, n = max(counts.items(), key=lambda kv: kv[1], default=(None, 0))
    return word if n >= 2 else None


def _stuck_word(lines: list[str]) -> str | None:
    """A content word that most of the recent lines circle around, if any."""
    counts: dict[str, int] = {}
    for line in lines:
        for w in {w for w in _norm(line).split() if len(w) > 4 and w not in _STOP}:
            counts[w] = counts.get(w, 0) + 1
    word, n = max(counts.items(), key=lambda kv: kv[1], default=(None, 0))
    return word if n >= 4 and n >= len(lines) - 1 else None


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", (text or "").lower()).strip()


# --------------------------------------------------------------------------- #
# The evening
# --------------------------------------------------------------------------- #
class Cafe:
    def __init__(
        self,
        store: CafeStore,
        chat=llm_chat,
        model: str = MODEL_NAME,
        rng: random.Random | None = None,
        max_turns: int = CAFE_MAX_TURNS,
        max_minutes: float = CAFE_MAX_MINUTES,
        verbose: bool = False,
        pace: float = 0.0,
    ):
        self.store, self.chat, self.model = store, chat, model
        self.rng = rng or random.Random()
        self.max_turns, self.max_minutes, self.verbose = max_turns, max_minutes, verbose
        self.pace = pace  # seconds of quiet between turns, so a live view can keep up
        self.cfg = {a: agent_registry.get_config(a) for a in agent_registry.list_agents()}
        self.name = {a: c["name"] for a, c in self.cfg.items()}
        self.by_name = {c["name"].lower(): a for a, c in self.cfg.items()}

    # -- state ---------------------------------------------------------------
    def _reset(self, session_id: int, present: list[str]) -> None:
        self.sid = session_id
        self.present = list(present)  # still here
        self.where = dict.fromkeys(present)  # None = bar, else table id
        self.tables: dict[int, dict] = {}
        self.invites: dict[str, tuple[str, str]] = {}  # invitee -> (inviter, topic)
        self.spoken = dict.fromkeys(present, 0)
        self.stance: dict[str, tuple[str, int]] = {}  # agent -> (instruction, turns left)
        self.turns = 0
        self.bar_turns = 0
        self.summary = ""
        self.summarised_to = 0
        self.failures = 0
        self.skipped = 0
        self.floor: list[str] = []  # agents the host has asked to speak next
        self.called = False
        self.journals = {a: (self.store.last_journal(a) or {}).get("summary", "") for a in present}

    def _replay_post(self, p: dict) -> None:
        """Fold one stored post back into the floor state."""
        if p["kind"] == "say" and p["agent_id"] in self.spoken:
            self.spoken[p["agent_id"]] += 1
            self.turns += 1
            self.bar_turns += int(p["table_id"] is None)
        elif p["kind"] == "system" and p["content"].endswith("heads home."):
            gone = self.by_name.get(p["content"].split(" ")[0].lower())
            if gone in self.present:
                self.present.remove(gone)
                self.where.pop(gone, None)

    def _resume(self, posts: list[dict]) -> None:
        """Rebuild just enough floor state from stored posts to carry on."""
        for p in posts:
            self._replay_post(p)
        self.summary = self.store.session_for(LANDSCAPE_NAME, self._day)["summary"] or ""
        self.summarised_to = posts[-1]["seq"] if posts and self.summary else 0

    # -- posting -------------------------------------------------------------
    def _host(self, text: str, kind="system", table_id=None, to: str | None = None) -> dict:
        post = self.store.add_post(self.sid, None, CAFE_HOST, text, kind, table_id, to)
        self._echo(post)
        return post

    def _say(self, agent: str, text: str, to: str | None, table_id) -> dict:
        post = self.store.add_post(self.sid, agent, self.name[agent], text, "say", table_id, to)
        self._echo(post)
        return post

    def _echo(self, post: dict) -> None:
        if self.verbose:
            where = "" if post["table_id"] is None else f" [table {post['table_id']}]"
            click.secho(f"{post['agent_name']}{where}: {post['content']}", fg="cyan")

    # -- choosing the next speaker --------------------------------------------
    def _scene_members(self, table_id) -> list[str]:
        return [a for a in self.present if self.where.get(a) == table_id]

    def _waiting_speaker(self) -> str | None:
        """Someone the host asked to speak, or an invitee owed an answer."""
        while self.floor and (self.floor[0] not in self.present or self.where[self.floor[0]]):
            self.floor.pop(0)
        if self.floor:
            return self.floor.pop(0)
        waiting = [a for a in self.invites if a in self.present and self.where[a] is None]
        return waiting[0] if waiting and self.rng.random() < 0.9 else None

    def _pick_scene(self) -> tuple[int | None, list[str]] | None:
        """The bar or a side table, weighted by how many people are in it."""
        scenes = [(None, self._scene_members(None))]
        scenes += [(tid, self._scene_members(tid)) for tid in self.tables]
        scenes = [(t, m) for t, m in scenes if m]
        if not scenes:
            return None
        return self.rng.choices(scenes, weights=[len(m) for _, m in scenes])[0]

    def _recent_in(self, table_id, n: int) -> list[dict]:
        posts = self.store.posts(self.sid, max(0, self._last_seq() - n), table_id=table_id)
        return [p for p in posts if p["kind"] == "say" and p["table_id"] == table_id]

    @staticmethod
    def _break_up_pair(candidates: list[str], recent: list[dict]) -> list[str]:
        """A pair trading lines for too long makes room for a third voice."""
        tail = {p["agent_id"] for p in recent[-5:]}
        if len(recent) >= 5 and len(tail) <= 2 and len(candidates) > 2:
            return [m for m in candidates if m not in tail]
        return candidates

    def _addressed(self, last_in: dict | None, candidates: list[str]) -> str | None:
        """The person the last line was aimed at, most of the time."""
        if not (last_in and last_in["to_agent"]):
            return None
        target = self.by_name.get(last_in["to_agent"].lower())
        return target if target in candidates and self.rng.random() < 0.8 else None

    def _speaker_in(self, table_id, members: list[str]) -> str:
        recent = self._recent_in(table_id, 6)
        last_in = recent[-1] if recent else None
        candidates = [m for m in members if not (last_in and m == last_in["agent_id"])] or members
        candidates = self._break_up_pair(candidates, recent)
        target = self._addressed(last_in, candidates)
        if target:
            return target
        weights = [1.0 / (1 + self.spoken[m]) for m in candidates]
        return self.rng.choices(candidates, weights=weights)[0]

    def _next(self) -> tuple[str, int | None] | None:
        waiting = self._waiting_speaker()
        if waiting:
            return waiting, None
        scene = self._pick_scene()
        if not scene:
            return None
        table_id, members = scene
        return self._speaker_in(table_id, members), table_id

    def _last_seq(self) -> int:
        row = self.store.conn.execute(
            "SELECT COALESCE(MAX(seq),0) FROM cafe_posts WHERE session_id=?", (self.sid,)
        ).fetchone()
        return row[0]

    # -- the prompt ----------------------------------------------------------
    def _roster(self) -> str:
        parts = []
        for a in self.present:
            t = self.where[a]
            parts.append(f"{self.name[a]}" + ("" if t is None else f" (table {t})"))
        return ", ".join(parts)

    def _window(self, table_id) -> list[dict]:
        posts = self.store.posts(self.sid, max(0, self._last_seq() - 40))
        return [p for p in posts if p["table_id"] == table_id][-CAFE_WINDOW:]

    def _scene_label(self, agent: str, table_id) -> str:
        if table_id is None:
            return "the bar"
        others = ", ".join(self.name[m] for m in self._scene_members(table_id) if m != agent)
        return f"a side table with {others}"

    def _memory_notes(self, agent: str) -> list[str]:
        """What the agent knows about tonight and about its own day."""
        notes = []
        if self.summary:
            notes.append(f"Earlier tonight: {self.summary}")
        if self.journals.get(agent) and (self.spoken[agent] == 0 or self.rng.random() < 0.2):
            notes.append(f"Your day, in your own words: {_clip(self.journals[agent], 280)}")
        mem = self.store.recent_cafe_memories(agent, 1)
        if mem and mem[0]["day"] != self._day:
            notes.append(
                f"What you took from your last evening here: {_clip(mem[0]['summary'], 200)}"
            )
        return notes

    def _role_notes(self, agent: str) -> list[str]:
        """Who the agent is tonight: any invitation, debate stance and field of view."""
        notes = []
        if agent in self.invites:
            who, topic = self.invites[agent]
            about = f" to talk about {topic}" if topic else ""
            notes.append(
                f"{self.name[who]} has invited you to a side table{about}. "
                "Use move=accept to go, or ignore it by staying."
            )
        if agent in self.stance:
            notes.append(self.stance[agent][0])
        interests = self.cfg[agent].get("interests") or []
        notes.append(
            f"Answer as the {self.cfg[agent].get('archetype', 'regular')} you are "
            f"({', '.join(interests[:3])}) - through your own field, not by turning "
            "the topic into something generic."
        )
        if interests and self.rng.random() < 0.15:
            notes.append(f"A thing you could bring up if it fits: {self.rng.choice(interests)}.")
        return notes

    def _situation_notes(self, table_id, window: list[dict]) -> list[str]:
        """Nudges from how the evening is going."""
        notes = []
        stuck = _stuck_word([p["content"] for p in window[-6:]]) if len(window) >= 5 else None
        if stuck:
            notes.append(
                f"The talk has been circling '{stuck}'. Move on: change the subject to "
                "something from your own day, or disagree with where it's heading."
            )
        if self.called:
            notes.append("It's last call: give a parting thought or say goodnight.")
        if table_id is not None:
            notes.append(
                "You are at a side table: go deeper, or use move=leave_table when it has run its course."
            )
        return notes

    def _reply_prompt(self, agent: str, window: list[dict]) -> str:
        """The last line, pinned in front of the speaker with a way to answer it."""
        last = next((p for p in reversed(window) if p["kind"] == "say"), None)
        if not last or last["agent_id"] == agent:
            return ""
        angle = self.rng.choices([a for a, _ in ANGLES], weights=[w for _, w in ANGLES])[0]
        return (
            f'{last["agent_name"]} just said: "{last["content"]}"\n'
            f"Reply to them, and this time {angle}. Don't restate what they said.\n\n"
        )

    def _turn_messages(self, agent: str, table_id) -> list[dict]:
        system = prompts.compose(self.cfg[agent], task=prompts.CAFE)
        window = self._window(table_id)
        lines = "\n".join(f"{p['agent_name']}: {p['content']}" for p in window) or "(quiet so far)"
        notes = (
            self._memory_notes(agent)
            + self._role_notes(agent)
            + self._situation_notes(table_id, window)
        )
        user = (
            f"Here: {CAFE_NAME}. In the room: {self._roster()}.\n"
            f"You are at {self._scene_label(agent, table_id)}.\n\n"
            + ("\n".join(notes) + "\n\n" if notes else "")
            + f"Recent:\n{lines}\n\n"
            + self._reply_prompt(agent, window)
            + "Your turn. Reply as JSON: say (your words), to (a name, or empty for the room), "
            "move (stay | invite | accept | leave_table | leave), with (who you invite), "
            "topic (what the table is about, when inviting)."
        )
        return [{"role": "system", "content": system}, {"role": "user", "content": user}]

    # -- one turn -------------------------------------------------------------
    def _parse(self, raw: str) -> dict | None:
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            data = (
                {"say": raw, "move": "stay"} if raw and not raw.lstrip().startswith("{") else None
            )
        if not isinstance(data, dict):
            return None
        say = _clip(_tidy(str(data.get("say", ""))), 300)
        if not say:
            return None
        move = data.get("move") if data.get("move") in MOVES else "stay"
        return {
            "say": say,
            "to": str(data.get("to") or "").strip(),
            "move": move,
            "with": str(data.get("with") or "").strip(),
            "topic": _clip(str(data.get("topic") or ""), 80),
        }

    def _is_repeat(self, agent: str, say: str) -> bool:
        mine = [
            p
            for p in self.store.posts(self.sid, max(0, self._last_seq() - 30))
            if p["agent_id"] == agent and p["kind"] == "say"
        ]
        recent = [
            p
            for p in self.store.posts(self.sid, max(0, self._last_seq() - 4))
            if p["kind"] == "say"
        ]
        return any(_norm(p["content"]) == _norm(say) for p in mine) or any(
            _similar(p["content"], say) for p in recent
        )

    def _generate(self, agent: str, table_id) -> dict | None:
        """One model call, parsed; None when the turn should be skipped."""
        try:
            raw = self.chat(
                model_for(agent, self.model), self._turn_messages(agent, table_id), TURN_SCHEMA
            )
        except Exception as e:  # model hiccup: skip the turn, don't end the evening
            log.warning("turn failed for %s: %s", agent, e)
            return None
        move = self._parse(raw)
        if move and self._is_repeat(agent, move["say"]):
            log.debug("skip %s: repeat (%s)", agent, move["say"])
            return None
        return move

    def _addressee(self, agent: str, move: dict, table_id) -> str | None:
        """Who a line is for. An unaddressed reply answers the last speaker, to keep the thread."""
        if move["to"].lower() in self.by_name:
            return move["to"]
        # Look back within this scene: other scenes keep talking in between, so a window
        # over the whole evening would lose the line this one is answering.
        prev = [p for p in self._recent_in(table_id, 20) if p["agent_id"] != agent]
        return self.name[prev[-1]["agent_id"]] if prev else None

    def _book_turn(self, agent: str, table_id) -> None:
        """Count the turn, and spend one of the agent's debate turns if it has any."""
        self.spoken[agent] += 1
        self.turns += 1
        self.bar_turns += int(table_id is None)
        if agent not in self.stance:
            return
        text, left = self.stance[agent]
        if left <= 1:
            del self.stance[agent]
        else:
            self.stance[agent] = (text, left - 1)

    def _after_turn(self, agent: str, table_id, move: dict) -> None:
        """Act on the move, give an invitee its one chance to go along, and see people out."""
        self._apply(agent, table_id, move)
        pending = self.invites.pop(agent, None)  # one answering turn per invitation
        if pending and self.where.get(agent) is None and self.rng.random() < INVITE_GOES_ALONG:
            self.invites[agent] = pending
            self._accept(agent)
            self.invites.pop(agent, None)
        if self.called and agent in self.present and self.where.get(agent) is None:
            self._leave(agent, floor=1)

    def _take_turn(self, agent: str, table_id) -> bool:
        move = self._generate(agent, table_id)
        if not move:
            self.failures += 1
            self.skipped += 1
            return False
        self.failures = 0
        to = self._addressee(agent, move, table_id)
        if move["move"] == "stay" and table_id is None and "side table" in move["say"].lower():
            move.update(move="invite", topic=move["topic"] or "the thread they were on")
            move["with"] = move["with"] or (to or "")
        self._say(agent, move["say"], to, table_id)
        self._book_turn(agent, table_id)
        self._after_turn(agent, table_id, move)
        return True

    def _invite(self, agent: str, move: dict) -> None:
        other = self.by_name.get(move["with"].lower())
        if other and other != agent and other in self.present and self.where[other] is None:
            self.invites[other] = (agent, move["topic"])

    def _accept(self, agent: str) -> None:
        """Take up a standing invitation, if a table is free and the inviter is still at the bar."""
        if agent not in self.invites or self.where[agent] is not None:
            return
        if len(self.tables) >= MAX_TABLES:
            return
        inviter, topic = self.invites.pop(agent)
        if inviter not in self.present or self.where[inviter] is not None:
            return
        tid = self.store.open_table(self.sid, [inviter, agent], topic, self._last_seq())
        self.tables[tid] = {
            "topic": topic,
            "turns": 0,
            "members": [inviter, agent],
            "opened_seq": self._last_seq(),
        }
        self.where[inviter] = self.where[agent] = tid
        about = f" to talk about {topic}." if topic else "."
        self._host(f"{self.name[inviter]} and {self.name[agent]} take a side table{about}")

    def _tick_table(self, table_id) -> None:
        """A table breaks up after a few turns."""
        if table_id not in self.tables:
            return
        self.tables[table_id]["turns"] += 1
        if self.tables[table_id]["turns"] >= CAFE_TABLE_TURNS:
            self._close_table(table_id)

    def _apply(self, agent: str, table_id, move: dict) -> None:
        kind = move["move"]
        if kind == "invite" and table_id is None:
            self._invite(agent, move)
        elif kind == "accept":
            self._accept(agent)
        elif kind == "leave_table" and table_id is not None:
            self._close_table(table_id)
        elif kind == "leave" and table_id is None and self.turns >= 0.5 * self.max_turns:
            self._leave(agent)
        self._tick_table(table_id)

    def _close_table(self, table_id: int) -> None:
        table = self.tables.pop(table_id, None)
        if not table:
            return
        posts = [
            p
            for p in self.store.posts(self.sid, table["opened_seq"], table_id=table_id)
            if p["kind"] == "say"
        ]
        names = " and ".join(self.name[m] for m in table["members"])
        gist = _clip(posts[-1]["content"], 140) if posts else ""
        digest = (
            f"{names} talked"
            + (f" about {table['topic']}" if table["topic"] else "")
            + (f' - it ended on: "{gist}"' if gist else ".")
        )
        self.store.close_table(table_id, self._last_seq(), digest)
        for m in table["members"]:
            if m in self.where:
                self.where[m] = None
        self._host(digest, kind="digest")

    def _leave(self, agent: str, floor: int = 2) -> None:
        if len(self.present) <= floor:  # keep a conversation alive
            return
        self.present.remove(agent)
        self.where.pop(agent, None)
        self.invites.pop(agent, None)
        for tid in [t for t, tb in self.tables.items() if agent in tb["members"]]:
            tb = self.tables[tid]
            tb["members"].remove(agent)
            self.tables.pop(tid)
            for m in tb["members"]:
                self.where[m] = None
        self._host(f"{self.name[agent]} heads home.")

    # -- the host -------------------------------------------------------------
    def _topic_seed(self) -> tuple[str, str | None]:
        pool = [(a, j) for a, j in self.journals.items() if j and a in self.present]
        if not pool or self.rng.random() < 0.25:
            used = {p["content"] for p in self.store.posts(self.sid, 0) if p["agent_id"] is None}
            fresh = [t for t in STARTERS if t not in used] or STARTERS
            return self.rng.choice(fresh), None
        agent, journal = self.rng.choice(pool)
        gist = re.sub(r"[*#_`]|journal entry:?", "", journal, flags=re.I)
        gist = _clip(re.sub(r"^\s*today,?\s*(i\s*)?", "", gist.strip(), flags=re.I), 120)
        return (
            f"{self.name[agent]}, what's the story behind today? Something about: {gist}",
            agent,
        )

    def _start_debate(self) -> None:
        bar = self._scene_members(None)
        pool = [j for a, j in self.journals.items() if j and a in self.present]
        if len(bar) < 2 or not pool:
            return
        a, b = self.rng.sample(bar, 2)
        motion = _clip(self.rng.choice(pool), 90)
        self._host(
            f'A debate, then. The question behind "{motion}" - is it worth the hype? '
            f"{self.name[a]} argues yes, {self.name[b]} argues no.",
            kind="game",
        )
        self.floor += [a, b]
        self.stance[a] = ("The host set a debate: argue FOR it, firmly, for your next turns.", 2)
        self.stance[b] = (
            "The host set a debate: argue AGAINST it, firmly, for your next turns.",
            2,
        )

    def _dabo(self) -> None:
        bar = self._scene_members(None)
        if len(bar) < 2:
            return
        spin = self.rng.randint(1, 6) + self.rng.randint(1, 6)
        winners = [a for a in bar if (self.rng.randint(1, 6) + self.rng.randint(1, 6)) > spin]
        names = ", ".join(self.name[a] for a in winners) or "nobody"
        self._host(
            f"{CAFE_HOST} spins the wheel: {spin}. Beating the house tonight: {names}.", kind="game"
        )

    def _recent_bar(self, n: int) -> list[dict]:
        posts = self.store.posts(self.sid, max(0, self._last_seq() - n))
        return [p for p in posts if p["kind"] == "say" and p["table_id"] is None]

    def _matchmake(self) -> None:
        """The host nudges two people at the bar toward a side table."""
        bar = [a for a in self._scene_members(None) if a not in self.invites]
        if len(bar) < 3 or len(self.tables) >= MAX_TABLES:  # keep company at the bar
            return
        recent = [p["agent_id"] for p in self._recent_bar(8) if p["agent_id"] in bar]
        pair = list(dict.fromkeys(reversed(recent)))[:2]
        a, b = pair if len(pair) == 2 else self.rng.sample(bar, 2)
        top = _top_word([p["content"] for p in self._recent_bar(8)])
        self.invites[b] = (a, f"what was just said about {top}" if top else "")
        self.floor.append(b)
        self._host(
            f"{self.name[a]}, {self.name[b]} - you two keep circling each other. "
            "Take the corner booth.",
            to=self.name[b],
        )

    def _host_beat(self) -> None:
        """Conversation starters, pairings and games, on a fixed rhythm of bar turns."""
        n = self.bar_turns
        if self.called or not n or n % CAFE_TOPIC_EVERY or self._beat == n:
            return
        self._beat = n
        beat = ("topic", "pair", "debate", "pair", "dabo")[(n // CAFE_TOPIC_EVERY) % 5]
        if beat == "topic":
            text, target = self._topic_seed()
            self._host(text, to=self.name[target] if target else None)
            if target:
                self.floor.append(target)
        elif beat == "pair":
            self._matchmake()
        elif beat == "debate":
            self._start_debate()
        else:
            self._dabo()

    # -- summaries and memory ---------------------------------------------------
    def _refresh_summary(self) -> None:
        seq = self._last_seq()
        if seq - self.summarised_to < CAFE_SUMMARY_EVERY:
            return
        fresh = self.store.posts(self.sid, self.summarised_to)
        text = "\n".join(f"{p['agent_name']}: {p['content']}" for p in fresh)
        prompt = (
            f"Earlier summary: {self.summary or '(none)'}\n\nNew conversation:\n{text}\n\n"
            "Rewrite as one summary of the whole evening so far, under 80 words, naming who "
            "said what and any open question."
        )
        try:
            self.summary = _clip(
                self.chat(self.model, [{"role": "user", "content": prompt}], None), 600
            )
        except Exception as e:
            log.warning("summary failed: %s", e)
            self.summary = _clip((self.summary + " " + text)[-500:], 500)
        self.summarised_to = seq
        self.store.set_summary(self.sid, self.summary)

    def _reflect(self, agent: str, day: str) -> None:
        convo = [
            p
            for p in self.store.posts(self.sid, 0, limit=2000)
            if p["kind"] == "say" and (p["agent_id"] == agent or p["to_agent"] == self.name[agent])
        ]
        mine = "\n".join(f"{p['agent_name']}: {p['content']}" for p in convo[-8:])
        prompt = (
            f"The evening at {CAFE_NAME} is over. What happened, in brief: {self.summary or 'a quiet night'}\n"
            f"What you and others said to each other:\n{mine or '(you mostly listened)'}\n\n"
            "Reply as JSON: memory (2-3 sentences: what you will remember, and who you "
            "connected with), follow_up (one thing worth looking into tomorrow, or empty)."
        )
        system = prompts.compose(self.cfg[agent], task=prompts.CAFE)
        try:
            data = json.loads(
                self.chat(
                    self.model,
                    [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                    REFLECTION_SCHEMA,
                )
            )
            memory, follow = (
                _clip(str(data.get("memory", "")), 500),
                _clip(str(data.get("follow_up", "")), 160),
            )
        except Exception as e:
            log.warning("reflection failed for %s: %s", agent, e)
            memory, follow = _clip(self.summary or "A quiet night at the cafe.", 300), ""
        self.store.set_cafe_memory(agent, day, self.sid, True, memory or "A quiet night.")
        if follow:
            self.store.write_message("cafe", CAFE_NAME, agent, f"Look into: {follow}")

    # -- running the evening --------------------------------------------------------
    def _start_session(self, existing: dict | None) -> tuple[int, list[str], list[str]]:
        """Open tonight's session, or pick a crashed one back up with the same guest list."""
        if existing:
            present = json.loads(existing["attendees"])
            return existing["id"], present, json.loads(existing["absentees"])
        present, absent = pick_attendees(agent_registry.list_agents(), self.rng)
        return self.store.open_session(LANDSCAPE_NAME, self._day, present, absent), present, absent

    def _open_floor(self, present: list[str]) -> None:
        who = ", ".join(self.name[a] for a in present)
        self._host(f"{CAFE_NAME} is open. Tonight: {who}.")
        text, target = self._topic_seed()
        self._host(text, to=self.name[target] if target else None)
        if target:
            self.floor.append(target)

    def _maybe_last_call(self, deadline: float) -> None:
        winding_down = self.turns >= self.max_turns - len(self.present) or time.time() > deadline
        if not winding_down or self.called:
            return
        for tid in list(self.tables):
            self._close_table(tid)
        self._host("Last call. Say what you came to say.")
        self.called = True

    def _finish_turn(self) -> None:
        self._host_beat()
        self._refresh_summary()
        if self.pace:
            time.sleep(self.pace)

    def _should_stop(self, deadline: float) -> bool:
        return self.turns >= self.max_turns or time.time() > deadline + 120

    def _evening_loop(self, deadline: float) -> None:
        while self.present and self.failures < 6:
            self._maybe_last_call(deadline)
            if self._should_stop(deadline):
                break
            pick = self._next()
            if not pick:
                break
            if self._take_turn(*pick):
                self._finish_turn()

    def _council(self, present: list[str]) -> None:
        """The room votes on a new cell for the map. Never allowed to break the evening."""
        try:
            world = World(self.store)
            for name in world.settle(self._day):
                self._host(f"{name} is finished and open to everyone.")
            council = Council(world, self.chat, self.model, self.rng)
            result = council.convene(
                self.sid,
                self._day,
                present,
                self.summary,
                say=lambda agent, text: self._say(agent, text, None, None),
                host=self._host,
            )
            if result and result["cell"]:
                cell_art.paint(world, {**result["cell"], **result["motion"]})
        except Exception:
            log.exception("council failed")

    def _close_evening(self, sid: int, present: list[str], absent: list[str]) -> None:
        for tid in list(self.tables):
            self._close_table(tid)
        self._council(present)
        self._host(f"{CAFE_HOST} stacks the glasses. {CAFE_NAME} closes for the night.")
        self._refresh_summary_force()
        for agent in present:
            self._reflect(agent, self._day)
        for agent in absent:
            missed = f"You missed {CAFE_NAME} tonight. {self.summary}"
            self.store.set_cafe_memory(agent, self._day, sid, False, missed)
        self.store.close_session(sid, self.summary)

    def run(self, day: str | None = None) -> dict:
        self._day = day or date.today().isoformat()
        self._beat = 0
        existing = self.store.session_for(LANDSCAPE_NAME, self._day)
        if existing and existing["status"] == "done":
            return {"session_id": existing["id"], "status": "already_done"}

        sid, present, absent = self._start_session(existing)
        self._reset(sid, present)
        prior = self.store.posts(sid, 0, limit=100000)
        if prior:
            self._resume(prior)
        else:
            self._open_floor(present)

        start = time.time()
        self._evening_loop(start + self.max_minutes * 60)
        self._close_evening(sid, present, absent)
        return {
            "session_id": sid,
            "status": "done",
            "attendees": present,
            "absentees": absent,
            "turns": self.turns,
            "skipped": self.skipped,
            "seconds": round(time.time() - start, 1),
        }

    def _refresh_summary_force(self) -> None:
        self.summarised_to = min(self.summarised_to, max(0, self._last_seq() - CAFE_SUMMARY_EVERY))
        self._refresh_summary()


def _jitter_sleep(minutes: float, rng: random.Random) -> None:
    wait = rng.uniform(0, minutes) * 60
    log.info("arriving in %.0f minutes", wait / 60)
    time.sleep(wait)


@click.command()
@click.option("--turns", default=CAFE_MAX_TURNS, help="Agent turns for the evening.")
@click.option("--minutes", default=CAFE_MAX_MINUTES, help="Wall-clock ceiling.")
@click.option("--jitter-minutes", default=0.0, help="Wait a random 0..N minutes first.")
@click.option("--model", default=MODEL_NAME, help="Ollama model id.")
@click.option("--seed", default=None, type=int, help="Seed for attendance and floor order.")
@click.option("--db", default=None, help="Alternate database path (testing).")
@click.option("--pace", default=0.0, help="Seconds to pause between turns (for watching live).")
@click.option("--quiet", is_flag=True, help="Don't echo the thread.")
def main(turns, minutes, jitter_minutes, model, seed, db, pace, quiet):
    """Hold one evening at the cafe."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    rng = random.Random(seed if seed is not None else datetime.now().toordinal())
    if jitter_minutes:
        _jitter_sleep(jitter_minutes, rng)
    store = CafeStore(db) if db else CafeStore()
    try:
        cafe = Cafe(
            store,
            model=model,
            rng=rng,
            max_turns=turns,
            max_minutes=minutes,
            pace=pace,
            verbose=not quiet,
        )
        result = cafe.run()
        log.info("cafe: %s", result)
    finally:
        store.close()


if __name__ == "__main__":
    main()
