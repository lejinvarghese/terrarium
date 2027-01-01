"""One synth's training examples: how to act, and what it has lived.

Memories are learned whole: explorations as full transcripts, with every tool call in its
corrected form, and the rest as plain text (see journey.py). Each of the others is a single turn: the conversation so far, the tools on offer, and
the turn the synth should produce. Works on a snapshot; the live database is only read.
"""

import hashlib
import json
import math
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
from src.landscapes.undergrowth.practice import PRACTICE
from src.landscapes.undergrowth.sleep.clean import (
    MIN_REMARK,
    clean_journal,
    clean_say,
    clean_steps,
    clean_turn,
    prose_calls,
)
from src.landscapes.undergrowth.sleep.facts import PASSAGES, Facts
from src.landscapes.undergrowth.sleep.journey import MAX_CALLS, Journey
from src.landscapes.undergrowth.store import Store
from src.landscapes.undergrowth.tools import REPEATED, Toolbox, by_name
from src.landscapes.undergrowth.visits import Visits
from src.landscapes.undergrowth.wander import Walk, _kickoff
from src.landscapes.undergrowth.world import World

RESULT_CHARS = 1100  # tool results kept in an example
HISTORY_CHARS = 6000  # conversation kept after the opening, newest first
SHARED_CALLS = 12  # borrowed from the others for every tool they have used, whichever it is
SHARED = {
    "say": 36,  # knowing when to stop and react matters as much as calling well
    "moved on": 10,
}
VISITS = 8
PRACTISED = 20  # moments a tool brings, for each tool that has some
SLIPS = 16
RARE = 0.25  # every kind of act is practised at least this often, next to the commonest
MOST_COPIES = 2
OLDER = 0.5  # older things replayed next to the new ones, so a week is not mostly repeats
OLDER_AT_LEAST = 120  # and never fewer than this, for a quiet week
SMALL_KIND = 40  # a kind of example with no more than this many is practised whole, every night
HELD = 40  # held-out examples such a night is scored on
RETOLD = {"fact", "memory:facts", "moved on"}  # made anew each time, so never news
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


def _call(name: str, args: dict, lead: str = "") -> dict:
    call = {"function": {"name": name, "arguments": args}}
    return {"role": "assistant", "content": lead, "tool_calls": [call]}


def practice_setting(cfg: dict, tools: list[dict], tool: str) -> tuple[str, list[dict]]:
    """The brief and the tools a tool is practised with: a conversation's if it is offered there,
    otherwise the exploring brief's."""
    if tool in CONVERSE_TOOLS:
        return _build_chat_prompt(cfg, "discord"), [
            s for s in tools if s["function"]["name"] in CONVERSE_TOOLS
        ]
    return _build_system_prompt(cfg), tools


def _said(turn: dict) -> list[dict]:
    """A turn as the conversation holds it: the synth's part first, then any tool result."""
    if "say" in turn:
        return [{"role": "assistant", "content": turn["say"]}]
    result = {"role": "tool", "content": _clip(turn["result"], RESULT_CHARS)}
    return [
        _call(turn["call"], turn["args"], turn.get("lead", "")),
        {**result, "tool_name": turn["call"]},
    ]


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
        if not t.get("cut"):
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

    # -- tools practised before and beside their use -------------------------------
    def practised(self) -> None:
        """Moments made for every tool that can make them: one asked for in a conversation is
        practised there, any other in the exploring brief."""
        for tool in sorted({s["function"]["name"] for s in self.tools} & PRACTICE.keys()):
            prompt, tools = practice_setting(self.cfg, self.tools, tool)
            moments = PRACTICE[tool](self.store, self.agent_id)
            for m in self.rng.sample(moments, min(PRACTISED, len(moments))):
                history = [
                    {"role": "system", "content": prompt},
                    {"role": "user", "content": m.ask},
                ]
                self.add(f"practice:{tool}", m.group, history, _call(tool, m.call), tools)

    # -- what every synth should know ----------------------------------------------
    def facts(self, beside: int) -> list[dict]:
        """Told as passages, more of them the more there is beside them to learn, and once each
        as an answer to someone who asks."""
        asked_from = len(self.examples)
        known = Facts(self.store, self.agent_id, self.rng)
        tools = [s for s in self.tools if s["function"]["name"] in CONVERSE_TOOLS]
        system = {"role": "system", "content": _build_chat_prompt(self.cfg, "discord")}
        for i, (asked, answer) in enumerate(known.exchanges()):
            history = [system, {"role": "user", "content": asked}]
            target = {"role": "assistant", "content": answer}
            self.add("fact", f"fact{i}", history, target, tools)
        return self.examples[asked_from:] + [
            {
                "synth": self.agent_id,
                "source": "memory:facts",
                "group": f"facts{i}",
                "text": text,
                "ends": True,
            }
            for i, text in enumerate(known.passages(max(PASSAGES, beside // 25)))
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
        for post, before in kept:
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

    # -- walks: every good turn of the real ones, and a few generated first steps ---
    def walked(self) -> None:
        tools, system = self._walking()
        rows = self.store.conn.execute(
            "SELECT t.* FROM transcripts t JOIN episodes e ON e.id = t.episode_id "
            "WHERE t.agent_id=? AND e.objective LIKE '[wander]%' ORDER BY e.id",
            (self.agent_id,),
        )
        for row in rows.fetchall():
            messages = json.loads(by_name(row["messages"]))
            history = [{**messages[0], "content": system}, *messages[1:2]]
            for m, after in zip(messages[2:], messages[3:], strict=False):
                kept = clean_turn(self.agent_id, m, after)
                if kept and not _already_done(kept, history):
                    name = kept["tool_calls"][0]["function"]["name"]
                    self.add(f"walk:{name}", f"ep{row['episode_id']}", history, kept, tools)
                history.append(kept or m)

    def _walking(self) -> tuple[list, str]:
        """The tools and the brief a synth sets out with."""
        walk = Walk(self.store, World(self.store), Visits(self.store.conn), self.agent_id, "")
        tools = Toolbox(
            self.store, self.agent_id, self.cfg["name"], share="discord", extra=walk
        ).schemas
        return tools, prompts.compose(
            self.cfg, task=prompts.WANDER, delivery="channel", tools=tools
        )

    def walks(self) -> None:
        visits, world = Visits(self.store.conn), World(self.store)
        walk = Walk(self.store, world, visits, self.agent_id, "")
        tools, system = self._walking()
        history = [
            {"role": "system", "content": system},
            {"role": "user", "content": _kickoff(walk, self.store, visits)},
        ]
        places = [c["name"] for c in walk._places()]
        for place in self.rng.sample(places, min(VISITS, len(places))):
            target = _call("visit", {"place": place})
            self.add("generated:visit", f"walk:{place}", history, target, tools)


def _already_done(turn: dict, history: list[dict]) -> bool:
    """Whether the conversation already holds this very call."""
    return any(turn["tool_calls"] == m.get("tool_calls") for m in history)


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
    return _named(_joined([m for s in steps[:at] for m in _as_lived(s)])) if at >= 2 else []


def _named(lived):
    """A conversation, or a turn of one, with the synths called by name throughout."""
    return json.loads(by_name(json.dumps(lived, ensure_ascii=False)))


def _joined(messages: list[dict]) -> list[dict]:
    """Words and the call logged right after them, as the one turn they were."""
    out: list[dict] = []
    for m in messages:
        if m.get("tool_calls") and out and out[-1]["role"] == "assistant":
            m = {**m, "content": out.pop()["content"]}
        out.append(m)
    return out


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
    chosen = [e for source, n in _wanted(pool).items() for e in _some(pool, source, n, rng)]
    return [{**e, "shared": True} for e in chosen]


def _wanted(pool: list[dict]) -> dict[str, int]:
    """How many of each kind to borrow: some of every call any synth has made, whatever the tool."""
    calls = sorted({e["source"] for e in pool if e["source"].startswith("call:")})
    return {**{source: SHARED_CALLS for source in calls}, **SHARED}


def _first_move(e: dict) -> bool:
    return e["source"] == "call:web_search" and len(e["messages"]) == 2


def _some(pool: list[dict], source: str, n: int, rng: random.Random) -> list[dict]:
    found = [e for e in pool if e["source"] == source and not _first_move(e)]
    return rng.sample(found, min(n, len(found)))


def build(agent_id: str, seed: object = 0, db_path: Path = DB_PATH) -> list[dict]:
    """Every training example for one synth: a full night, learned from the start."""
    return practice(gather(agent_id, seed, db_path), random.Random(f"{agent_id}{seed}"))


def gather(agent_id: str, seed: object = 0, db_path: Path = DB_PATH) -> list[dict]:
    """All there is to learn from, split by episode into train and held-out."""
    rng = random.Random(f"{agent_id}{seed}")
    with snapshot(db_path) as store:
        b = Builder(store, agent_id, rng)
        b.explorations()
        b.chats()
        b.cafe()
        b.walks()
        b.walked()
        b.practised()
        # All that a synth lived is kept; only made-up and borrowed examples are limited.
        examples = [e for e in b.examples if e["source"] != "moved on"]
        searches = Counter(_act(e) for e in examples)["web_search"]
        examples += _some(b.examples, "moved on", max(12, round(RARE * searches)), rng)
        examples += shared_calls(store, agent_id, rng)
        examples += Journey(store, agent_id).everything() + b.days
        examples += b.facts(len(examples))
    for e in examples:
        e.update({k: _named(e[k]) for k in ("messages", "target", "transcript") if k in e})
        e["split"] = "held" if _held(f"{e['synth']}{e['group']}") else "train"
    return examples


def _held(group: str) -> bool:
    """One group in ten, and the same ones every night, so none is trained on later."""
    return hashlib.sha256(group.encode()).digest()[0] % 10 == 0


def key(e: dict) -> str:
    """What an example is of: the episode it came from, or a memory's own words."""
    return e.get("text") or f"{e['synth']}{e['group']}"


def is_new(e: dict, lived: set[str]) -> bool:
    made_up = e.get("shared") or e["source"] in RETOLD or e["source"].startswith("generated")
    return not made_up and key(e) not in lived


def practice(pool: list[dict], rng: random.Random, lived: set[str] | None = None) -> list[dict]:
    """What a night goes over. With `lived`, the keys of what earlier nights could draw on, that is
    everything new and a different handful of older things each time; without it, everything."""
    if lived is not None:
        pool = _tonight(pool, rng, lived)
    examples = pool + _more_of_the_rare(pool)
    rng.shuffle(examples)
    return examples


def _kind(e: dict) -> str:
    return e["source"].split(":")[0]


def _split_small(train: list[dict]) -> tuple[list[dict], list[dict]]:
    """Kinds with few examples (walks, practice moments), apart from the rest."""
    sizes = Counter(_kind(e) for e in train)
    return (
        [e for e in train if sizes[_kind(e)] <= SMALL_KIND],
        [e for e in train if sizes[_kind(e)] > SMALL_KIND],
    )


def _tonight(pool: list[dict], rng: random.Random, lived: set[str]) -> list[dict]:
    small, rest = _split_small([e for e in pool if e["split"] == "train"])
    held = [e for e in pool if e["split"] == "held"]
    new = [e for e in rest if is_new(e, lived)]
    old = [e for e in rest if not is_new(e, lived)]
    older = rng.sample(old, min(len(old), max(int(OLDER * len(new)), OLDER_AT_LEAST)))
    return small + new + older + rng.sample(held, min(len(held), HELD))


def _act(e: dict) -> str | None:
    """What an example practises: a tool, or finding a way out of a repeat."""
    calls = e.get("target", {}).get("tool_calls")
    if not calls:
        return None
    return "moved on" if e["source"] == "moved on" else calls[0]["function"]["name"]


def _more_of_the_rare(examples: list[dict]) -> list[dict]:
    """Extra copies of the acts a synth seldom does, so the common ones do not become its answer
    to everything. The same rule for a short history and a long one; nothing is taken out."""
    acts: dict[str, list[dict]] = {}
    for e in examples:
        if e["split"] == "train" and _act(e):
            acts.setdefault(_act(e), []).append(e)
    enough = RARE * max((len(found) for found in acts.values()), default=0)
    copies = {a: min(MOST_COPIES, math.ceil(enough / len(found))) for a, found in acts.items()}
    return [e for a, found in acts.items() for e in found * (copies[a] - 1)]


def describe(examples: list[dict]) -> dict:
    kinds = Counter(("shared " if e.get("shared") else "") + e["source"] for e in examples)
    return {"splits": dict(Counter(e["split"] for e in examples)), "sources": dict(kinds)}
