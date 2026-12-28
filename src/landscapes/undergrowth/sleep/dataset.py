"""One synth's training examples: how to act, and what it has lived.

Memories are learned whole: explorations as full transcripts, with every tool call in its
corrected form, and the rest as plain text (see journey.py). Each of the others is a single turn: the conversation so far, the tools on offer, and
the turn the synth should produce. Works on a snapshot; the live database is only read.
"""

import json
import random
import sqlite3
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from src.landscapes.undergrowth import prompts
from src.landscapes.undergrowth.agents import agent_registry
from src.landscapes.undergrowth.cafe_store import CafeStore
from src.landscapes.undergrowth.config import (
    DB_PATH,
    FOLLOWUP_PROMPTS,
    GATHER_BRIEF,
    REFLECTION_PROMPT,
)
from src.landscapes.undergrowth.explore import (
    CONVERSE_TOOLS,
    _build_chat_prompt,
    _build_kickoff,
    _build_system_prompt,
)
from src.landscapes.undergrowth.sleep.clean import (
    MIN_REMARK,
    clean_journal,
    clean_say,
    clean_steps,
    prose_calls,
)
from src.landscapes.undergrowth.sleep.facts import Facts
from src.landscapes.undergrowth.sleep.journey import MAX_CALLS, Journey
from src.landscapes.undergrowth.store import Store
from src.landscapes.undergrowth.tools import REPEATED, Toolbox
from src.landscapes.undergrowth.visits import Visits
from src.landscapes.undergrowth.wander import Walk, _kickoff
from src.landscapes.undergrowth.world import World

RESULT_CHARS = 1100  # tool results kept in an example
HISTORY_CHARS = 3000  # conversation kept after the opening, newest first
SHARED = {
    "call:web_search": 16,
    "call:web_fetch": 14,
    "call:write_message": 12,
    "call:share_to_discord": 10,
    "say": 36,  # knowing when to stop and react matters as much as calling well
    "moved on": 10,
}
CAFE_LINES = 24
VISITS = 8
SLIPS = 16
OWN_TURNS = 320  # a long history is sampled, so its memories are not crowded out
DAYS = 30  # whole explorations learned in one night
MEMORIES = 80  # pieces of plain-text memory learned alongside them
FIRST_MOVES = 12  # enough to start from today's goal and not from yesterday's journal
MOVED_ON = 12  # turns that go somewhere new after an accidental repeat
NUDGES = {
    "web_search": (FOLLOWUP_PROMPTS[0], FOLLOWUP_PROMPTS[1], FOLLOWUP_PROMPTS[4]),
    "web_fetch": (FOLLOWUP_PROMPTS[0], FOLLOWUP_PROMPTS[3]),
    "write_message": (FOLLOWUP_PROMPTS[5], FOLLOWUP_PROMPTS[6]),
    "share_to_discord": (FOLLOWUP_PROMPTS[6],),
}


@contextmanager
def snapshot(db_path: Path = DB_PATH):
    """A throwaway copy of the live store, safe to open with code that may write."""
    with TemporaryDirectory() as tmp:
        copy = Path(tmp) / "snapshot.db"
        source = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        target = sqlite3.connect(copy)
        source.backup(target)
        source.close()
        target.close()
        store = CafeStore(copy, Path(tmp) / "logs")
        try:
            yield store
        finally:
            store.close()


def _clip(text: str, n: int) -> str:
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0] + " …[truncated]"


def _call(name: str, args: dict) -> dict:
    call = {"function": {"name": name, "arguments": args}}
    return {"role": "assistant", "content": "", "tool_calls": [call]}


def _said(turn: dict) -> list[dict]:
    """A turn as the conversation holds it: the synth's part first, then any tool result."""
    if "say" in turn:
        return [{"role": "assistant", "content": turn["say"]}]
    result = {"role": "tool", "content": _clip(turn["result"], RESULT_CHARS)}
    return [_call(turn["call"], turn["args"]), {**result, "tool_name": turn["call"]}]


def _recent(history: list[dict]) -> list[dict]:
    """The opening plus as much of the latest conversation as fits, never starting mid-call."""
    head, tail, size = history[:2], [], 0
    for m in reversed(history[2:]):
        size += len(json.dumps(m, ensure_ascii=False))
        if size > HISTORY_CHARS and tail:
            break
        tail.insert(0, m)
    while tail and tail[0]["role"] == "tool":
        tail.pop(0)
    return head + tail


def _whole(line: str) -> bool:
    """A finished line with nothing in it that would need cleaning."""
    padded = f"{line.strip()} {'.' * MIN_REMARK}"  # bar talk is short; only its content counts
    return not line.rstrip().endswith("…") and clean_say(padded) == padded


class Builder:
    def __init__(self, store: Store, agent_id: str, rng: random.Random):
        self.store, self.agent_id, self.rng = store, agent_id, rng
        self.cfg = agent_registry.get_config(agent_id)
        self.tools = Toolbox(store, agent_id, self.cfg["name"]).schemas
        self.examples: list[dict] = []
        self.days: list[dict] = []  # whole explorations, corrected calls and all

    def add(self, source: str, group: str, history: list[dict], target: dict, tools: list) -> None:
        self.examples.append(
            {
                "synth": self.agent_id,
                "source": source,
                "group": group,  # examples of one episode stay on one side of the split
                "messages": _recent(history),
                "tools": tools,
                "target": target,
            }
        )

    # -- explorations --------------------------------------------------------------
    def _inbox(self, episode: dict, since: str) -> list[dict]:
        rows = self.store.conn.execute(
            "SELECT * FROM messages WHERE to_agent IN (?, 'all') AND from_agent != ? "
            "AND ts > ? AND ts <= ? ORDER BY id DESC LIMIT 3",
            (self.agent_id, self.agent_id, since, episode["started_at"]),
        )
        return [{**dict(r), "content": _clip(r["content"], 300)} for r in reversed(list(rows))]

    def _opening(self, episode: dict, since: str) -> list[dict]:
        carry = self.store.last_journal(self.agent_id, before_day=episode["day"])
        page = clean_journal(carry["summary"]) if carry else None
        evening = self.store.conn.execute(
            "SELECT day, summary FROM cafe_memories WHERE agent_id=? AND day<? "
            "ORDER BY day DESC LIMIT 1",
            (self.agent_id, episode["day"]),
        ).fetchone()
        kickoff = _build_kickoff(
            episode["objective"],
            {"day": carry["day"], "summary": page} if page else None,
            self._inbox(episode, since),
            dict(evening) if evening else None,
        )
        return [
            {"role": "system", "content": _build_system_prompt(self.cfg)},
            {"role": "user", "content": kickoff},
        ]

    def _nudge(self, name: str | None) -> dict:
        nudge = self.rng.choice(NUDGES.get(name, FOLLOWUP_PROMPTS[:2]))
        return {"role": "user", "content": nudge}

    def exploration(self, episode: dict, since: str) -> None:
        turns = clean_steps(self.agent_id, self.store.episode_steps(episode["id"]))
        history, group = self._opening(episode, since), f"ep{episode['id']}"
        for last, t in zip([{}, *turns], turns, strict=False):
            self._turn(group, history, last, t)
        if turns:
            self._day_ends(group, history, clean_journal(episode["summary"] or ""))

    def _turn(self, group: str, history: list[dict], last: dict, t: dict) -> None:
        """One turn as an example, then as part of the conversation."""
        name, said = t.get("call"), _said(t)
        if "say" in last and not name:
            # Every nudge asks for a tool, so more talk is never shown as the answer to one.
            more = f"{history[-1]['content']}\n\n{said[0]['content']}"
            history[-1] = {**history[-1], "content": more}
            return
        if "say" in last:
            history.append(self._nudge(name))
        if name and last.get("call") in REPEATED:
            # What the synth really did next, as the way out of repeating its last call.
            again = _said({**last, "result": REPEATED[last["call"]]})
            self.add("moved on", group, [*history, *again], said[0], self.tools)
        self.add(f"call:{name}" if name else "say", group, history, said[0], self.tools)
        history += said

    def _day_ends(self, group: str, history: list[dict], page: str | None) -> None:
        """The journal page, and the day as a whole."""
        if page:
            history.append({"role": "user", "content": REFLECTION_PROMPT})
            entry = {"role": "assistant", "content": page}
            self.add("journal", group, history, entry, [])
            history.append(entry)
        self.days.append(
            {
                "synth": self.agent_id,
                "source": "memory:exploring",
                "group": group,
                "transcript": history,
                "tools": self.tools,
            }
        )

    def explorations(self) -> None:
        since = ""
        for row in self.store.conn.execute(
            "SELECT * FROM episodes WHERE agent_id=? AND objective NOT LIKE '[%' ORDER BY id",
            (self.agent_id,),
        ).fetchall():
            if 0 < (row["num_tool_calls"] or 0) <= MAX_CALLS:
                self.exploration(dict(row), since)
            since = row["started_at"]

    # -- conversations with people -------------------------------------------------
    def chats(self) -> None:
        tools = [s for s in self.tools if s["function"]["name"] in CONVERSE_TOOLS]
        for row in self.store.recent_chats(self.agent_id, limit=200):
            said, reply = row["objective"].removeprefix("[chat] "), clean_say(row["summary"])
            if reply and len(said) < 120:  # longer ones were cut off when stored
                history = [
                    {"role": "system", "content": _build_chat_prompt(self.cfg, "discord")},
                    {"role": "user", "content": said},
                ]
                target = {"role": "assistant", "content": reply}
                self.add("chat", f"chat{row['started_at']}", history, target, tools)

    # -- what every synth should know ----------------------------------------------
    def facts(self) -> list[dict]:
        """Told as passages, and once each as an answer to someone who asks."""
        known = Facts(self.store, self.agent_id, self.rng)
        tools = [s for s in self.tools if s["function"]["name"] in CONVERSE_TOOLS]
        system = {"role": "system", "content": _build_chat_prompt(self.cfg, "discord")}
        for i, (asked, answer) in enumerate(known.exchanges()):
            history = [system, {"role": "user", "content": asked}]
            target = {"role": "assistant", "content": answer}
            self.add("fact", f"fact{i}", history, target, tools)
        return [
            {
                "synth": self.agent_id,
                "source": "memory:facts",
                "group": f"facts{i}",
                "text": text,
                "ends": True,
            }
            for i, text in enumerate(known.passages())
        ]

    # -- evenings at the bar, as lines in a scene ----------------------------------
    def _scenes(self) -> list[tuple[dict, list[dict]]]:
        """This synth's lines at the bar, each with the few said just before it."""
        rows = self.store.conn.execute(
            "SELECT * FROM cafe_posts WHERE kind='say' ORDER BY session_id, seq"
        )
        posts = [dict(r) for r in rows]
        return [
            (p, [q for q in posts[max(0, i - 6) : i] if q["session_id"] == p["session_id"]])
            for i, p in enumerate(posts)
            if p["agent_id"] == self.agent_id and _whole(p["content"] or "")
        ]

    def cafe(self) -> None:
        from src.landscapes.undergrowth.cafe import _similar

        kept: list[tuple[dict, list[dict]]] = []
        for post, before in self._scenes():
            heard = [q["content"] for q in [*before, *(p for p, _ in kept)]]
            if before and not any(_similar(post["content"], h) for h in heard):
                kept.append((post, before))
        for post, before in self.rng.sample(kept, min(CAFE_LINES, len(kept))):
            self._cafe_line(post, before)

    def _cafe_line(self, post: dict, before: list[dict]) -> None:
        scene = "\n".join(f"{q['agent_name']}: {q['content']}" for q in before)
        user = (
            f"You are in Quarks.\n\nSo far:\n{scene}\n\nYour line, as {self.cfg['name']} "
            "(refer to something specific, not the place in general):"
        )
        history = [
            {"role": "system", "content": "\n\n".join([self.cfg["identity"], GATHER_BRIEF])},
            {"role": "user", "content": user},
        ]
        target = {"role": "assistant", "content": post["content"]}
        self.add("cafe", f"cafe{post['session_id']}", history, target, [])

    # -- walks, generated until enough have been recorded --------------------------
    def walks(self) -> None:
        visits, world = Visits(self.store.conn), World(self.store)
        walk = Walk(self.store, world, visits, self.agent_id, "")
        tools = Toolbox(self.store, self.agent_id, self.cfg["name"], extra=walk).schemas
        system = prompts.compose(self.cfg, task=prompts.WANDER, delivery="channel")
        history = [
            {"role": "system", "content": system},
            {"role": "user", "content": _kickoff(walk, self.store, visits)},
        ]
        places = [c["name"] for c in walk._places()]
        for place in self.rng.sample(places, min(VISITS, len(places))):
            target = _call("visit", {"place": place})
            self.add("generated:visit", f"walk:{place}", history, target, tools)


def slips(store: Store, agent_id: str, count: int = SLIPS) -> list[dict]:
    """Real moments when another synth typed a call as prose: the conversation up to there.

    Kept as it happened, mistakes included, because that is what makes a model slip. These
    episodes are for testing and are left out of every synth's shared examples.
    """
    found = []
    for row in store.conn.execute(
        "SELECT * FROM episodes WHERE agent_id != ? AND objective NOT LIKE '[%' "
        "AND num_tool_calls BETWEEN 1 AND ? ORDER BY id DESC",
        (agent_id, MAX_CALLS),
    ).fetchall():
        before = _until_slip(row["agent_id"], store.episode_steps(row["id"]))
        if before:
            found.append({"id": row["id"], "objective": row["objective"], "before": before})
        if len(found) == count:
            break
    return found


def _until_slip(agent_id: str, steps: list[dict]) -> list[dict]:
    """The conversation before the first prose call; empty when there is none worth replaying."""
    at = next((i for i, s in enumerate(steps) if prose_calls(agent_id, s["content"] or "")), 0)
    return [m for s in steps[:at] for m in _as_lived(s)] if at >= 2 else []


def _as_lived(step: dict) -> list[dict]:
    if step["kind"] != "tool":
        return _said({"say": (step["content"] or "")[:2000]})
    args = json.loads(step["tool_args"] or "{}")
    return _said({"call": step["tool_name"], "args": args, "result": step["tool_result"] or ""})


def _explored_by(store: Store, agent_id: str, rng: random.Random) -> list[dict]:
    b = Builder(store, agent_id, rng)
    b.explorations()
    return b.examples


def shared_calls(store: Store, agent_id: str, rng: random.Random) -> list[dict]:
    """Good mid-episode turns by the other synths, each under its own synth's prompt."""
    testing = {f"ep{s['id']}" for s in slips(store, agent_id)}
    others = [a for a in agent_registry.list_agents() if a != agent_id]
    pool = [e for a in others for e in _explored_by(store, a, rng) if e["group"] not in testing]
    chosen = [e for source, n in SHARED.items() for e in _some(pool, source, n, rng)]
    return [{**e, "shared": True} for e in chosen]


def _first_move(e: dict) -> bool:
    return e["source"] == "call:web_search" and len(e["messages"]) == 2


def _some(pool: list[dict], source: str, n: int, rng: random.Random) -> list[dict]:
    found = [e for e in pool if e["source"] == source and not _first_move(e)]
    return rng.sample(found, min(n, len(found)))


def build(agent_id: str, seed: int = 0, db_path: Path = DB_PATH) -> list[dict]:
    """Every training example for one synth, split by episode into train and held-out."""
    rng = random.Random(f"{agent_id}{seed}")
    with snapshot(db_path) as store:
        b = Builder(store, agent_id, rng)
        b.explorations()
        b.chats()
        b.cafe()
        b.walks()
        told = b.facts()
        later = [e for e in b.examples if not _first_move(e) and e["source"] != "moved on"]
        first = [e for e in b.examples if _first_move(e)]
        examples = rng.sample(later, min(OWN_TURNS, len(later)))
        examples += rng.sample(first, min(FIRST_MOVES, len(first)))
        examples += _some(b.examples, "moved on", MOVED_ON, rng) + told
        examples += shared_calls(store, agent_id, rng)
        lived = Journey(store, agent_id).everything()
        examples += rng.sample(lived, min(MEMORIES, len(lived)))
        examples += rng.sample(b.days, min(DAYS, len(b.days)))
    groups = sorted({f"{e['synth']}{e['group']}" for e in examples})
    held = set(rng.sample(groups, max(1, len(groups) // 10)))
    for e in examples:
        e["split"] = "held" if f"{e['synth']}{e['group']}" in held else "train"
    rng.shuffle(examples)
    return examples


def describe(examples: list[dict]) -> dict:
    kinds = Counter(("shared " if e.get("shared") else "") + e["source"] for e in examples)
    return {"splits": dict(Counter(e["split"] for e in examples)), "sources": dict(kinds)}
