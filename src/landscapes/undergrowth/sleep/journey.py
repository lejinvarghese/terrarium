"""What happened to a synth away from its tools, as plain text to learn whole.

Evenings at the bar, notes, chats, walks and the landscape itself. Explorations are not
here: they are learned as full transcripts, because they are made of tool calls and those
must only ever be seen in their proper form.
"""

import json
import re

from src.landscapes.undergrowth.agents import agent_registry
from src.landscapes.undergrowth.cafe import _similar
from src.landscapes.undergrowth.config import CAFE_HOST, CAFE_NAME, LANDSCAPE_DISPLAY_NAME
from src.landscapes.undergrowth.store import Store

MAX_CALLS = 40  # an episode with more is a runaway loop, not a day's exploring
CHUNK_CHARS = 2600
READ_CHARS = 1500
# Addresses, phone numbers and secrets a person may have typed. Dates and links stay.
PRIVATE = re.compile(
    r"[\w.+-]+@[\w-]+\.\w+"
    r"|(?<![\w/.=-])(?!\d{4}-\d\d-\d\d)\+?(?:\d[ ().-]{0,2}){10,}(?!\w)"
    r"|(?:password|passcode|api key|token)\s*(?:is|:|=)\s*\S+",
    re.I,
)


def _name(agent_id: str) -> str:
    known = agent_id in agent_registry.list_agents()
    return agent_registry.get_config(agent_id)["name"] if known else "everyone"


def _flat(text: str, n: int = READ_CHARS) -> str:
    text = re.sub(r"\n{2,}", "\n", (text or "").strip())
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0] + "…"


class Journey:
    def __init__(self, store: Store, agent_id: str):
        self.store, self.agent_id = store, agent_id
        self.name = agent_registry.get_config(agent_id)["name"]

    def _rows(self, sql: str, *args) -> list[dict]:
        return [dict(r) for r in self.store.conn.execute(sql, args)]

    def letters(self) -> list[str]:
        """Notes other synths left, by day, each once."""
        by_day: dict[str, dict[str, None]] = {}
        for m in self._rows(
            "SELECT * FROM messages WHERE to_agent IN (?, ?, 'all') AND from_agent != ? "
            "ORDER BY id",
            self.agent_id,
            self.name,
            self.agent_id,
        ):
            line = f"{m['from_name']} wrote to me: {_flat(m['content'], 600)}"
            by_day.setdefault(m["ts"][:10], {})[line] = None
        return [f"{day}. Notes I received.\n\n" + "\n".join(ls) for day, ls in by_day.items()]

    def _said_at(self, session_id: int) -> list[str]:
        """The evening's lines, without the ones that echo what was just said."""
        said: list[str] = []
        for p in self._rows(
            "SELECT * FROM cafe_posts WHERE session_id=? AND kind='say' ORDER BY seq", session_id
        ):
            if not any(_similar(p["content"], q) for q in said[-8:]):
                said.append(f"{p['agent_name']}: {p['content']}")
        return said

    def evenings(self) -> list[str]:
        out = []
        for s in self._rows("SELECT * FROM cafe_sessions ORDER BY id"):
            if self.agent_id not in json.loads(s["attendees"] or "[]"):
                continue
            said = self._said_at(s["id"])
            memory = self._rows(
                "SELECT summary FROM cafe_memories WHERE agent_id=? AND session_id=?",
                self.agent_id,
                s["id"],
            )
            took = [f"What I took away: {m['summary']}" for m in memory if m["summary"]]
            out.append("\n".join([f"{s['day']}. An evening at {CAFE_NAME}.", *said, *took]))
        return out

    def chats(self) -> list[str]:
        return [
            f"{c['started_at'][:10]}. Someone said to me: "
            f"{c['objective'].removeprefix('[chat] ')}\nI answered: {_flat(c['summary'])}"
            for c in self.store.recent_chats(self.agent_id, limit=200)
        ]

    def walks(self) -> list[str]:
        out = []
        for v in self._rows("SELECT * FROM world_visits WHERE agent_id=?", self.agent_id):
            left = f" I left a line there: {v['trace']}" if v["trace"] else ""
            out.append(f"{v['day']}. I walked to {v['place']}.{left} {v['reflection'] or ''}")
        return out

    def the_place(self) -> list[str]:
        """The world itself: its name, who lives in it, and what has been built and why."""
        cells = self._rows("SELECT * FROM world_cells WHERE status='built'")
        everyone = [agent_registry.get_config(a) for a in agent_registry.list_agents()]
        people = ", ".join(f"{c['name']} the {c['archetype']}" for c in everyone)
        places = ", ".join(c["name"] for c in cells)
        world = (
            f"We live in {LANDSCAPE_DISPLAY_NAME}. The synths here are {people}. "
            f"I am {self.name}. In the evenings we meet at {CAFE_NAME}, where {CAFE_HOST} tends "
            f"the bar. We build the landscape together, and so far it has these places: {places}."
        )
        neighbours = [
            f"{c['name']} ({c['id']}) is the {c['archetype']} among the synths of "
            f"{LANDSCAPE_DISPLAY_NAME}. What draws {c['name']}: {', '.join(c['interests'])}."
            for c in everyone
            if c["id"] != self.agent_id
        ]
        built = [
            f"{c['name']} is a place in {LANDSCAPE_DISPLAY_NAME}: {c['purpose'] or ''} "
            f"{c['blurb'] or ''} "
            f"Built by {', '.join(map(_name, json.loads(c['founders'] or '[]'))) or 'all of us'}."
            for c in cells
        ]
        return [world, *neighbours, *built]

    def everything(self) -> list[dict]:
        told = {
            "letters": self.letters(),
            "evenings": self.evenings(),
            "chats": self.chats(),
            "walks": self.walks(),
            "the place": self.the_place(),
        }
        return [
            {"synth": self.agent_id, "source": f"memory:{kind}", "group": f"{kind}{i}", **piece}
            for kind, texts in told.items()
            for i, text in enumerate(texts)
            for piece in pieces(PRIVATE.sub("[private]", text))
        ]


def _lines(text: str) -> list[str]:
    return [line[i : i + 1200] for line in text.split("\n") for i in range(0, len(line) or 1, 1200)]


def pieces(text: str) -> list[dict]:
    """Lengths that fit in training, broken between lines."""
    chunks = [""]
    for line in _lines(text):
        if len(chunks[-1]) + len(line) > CHUNK_CHARS:
            chunks.append("")
        chunks[-1] += line + "\n"
    return [{"text": c.strip(), "ends": c is chunks[-1]} for c in chunks if c.strip()]
