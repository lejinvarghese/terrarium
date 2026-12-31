"""Persistence + logging for the incubator.

One SQLite database holds everything worth observing:
  - episodes   one row per agent per daily exploration run
  - steps      every thought, tool call and tool result, in order
  - messages   the shared board agents use to leave notes for each other
  - journal    the one carry-over summary each agent writes at the end of a day
               (this is what "continue where you left off" reads the next day)
  - transcripts  the whole conversation of an episode as the model saw it, which is
               what the sleep phase learns from
  - finds      discoveries a synth shared with people, waiting for the Discord portal to
               post them (the incubator never talks to Discord itself)

Every event is ALSO appended to a per-day JSONL file for easy tailing/analysis.
"""

import json
import sqlite3
from datetime import date, datetime
from pathlib import Path

from src.landscapes.undergrowth.config import DB_PATH, LOG_DIR

SCHEMA = """
CREATE TABLE IF NOT EXISTS episodes (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    agent_id      TEXT,
    agent_name    TEXT,
    day           TEXT,
    objective     TEXT,
    started_at    TEXT,
    ended_at      TEXT,
    num_steps     INTEGER,
    num_tool_calls INTEGER,
    summary       TEXT
);
CREATE TABLE IF NOT EXISTS steps (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    episode_id  INTEGER,
    agent_id    TEXT,
    idx         INTEGER,
    kind        TEXT,           -- thought | tool | summary
    content     TEXT,
    tool_name   TEXT,
    tool_args   TEXT,
    tool_result TEXT,
    ts          TEXT
);
CREATE TABLE IF NOT EXISTS messages (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    from_agent  TEXT,
    from_name   TEXT,
    to_agent    TEXT,           -- an agent id, or "all"
    content     TEXT,
    ts          TEXT,
    read_by     TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS journal (
    agent_id    TEXT,
    day         TEXT,
    summary     TEXT,
    ts          TEXT,
    PRIMARY KEY (agent_id, day)
);
CREATE TABLE IF NOT EXISTS transcripts (
    episode_id  INTEGER PRIMARY KEY,
    agent_id    TEXT,
    model       TEXT,
    messages    TEXT,           -- JSON, exactly as the model was given them
    tools       TEXT,           -- JSON tool schemas offered during the episode
    ts          TEXT
);
CREATE TABLE IF NOT EXISTS finds (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    agent_id    TEXT,
    agent_name  TEXT,
    content     TEXT,
    ts          TEXT,
    posted      INTEGER DEFAULT 0
);
"""


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class Store:
    """Thin, synchronous wrapper over the incubator SQLite db + JSONL log."""

    def __init__(self, db_path: Path = DB_PATH, log_dir: Path = LOG_DIR):
        db_path = Path(db_path)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(db_path))
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    # -- low-level logging --------------------------------------------------
    def _jsonl(self, event: dict) -> None:
        event = {"ts": _now(), **event}
        path = self.log_dir / f"incubator_{date.today().isoformat()}.jsonl"
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, ensure_ascii=False) + "\n")

    # -- episodes -----------------------------------------------------------
    def start_episode(self, agent_id, agent_name, objective, day=None) -> int:
        day = day or date.today().isoformat()
        cur = self.conn.execute(
            "INSERT INTO episodes (agent_id, agent_name, day, objective, started_at) "
            "VALUES (?,?,?,?,?)",
            (agent_id, agent_name, day, objective, _now()),
        )
        self.conn.commit()
        ep_id = cur.lastrowid
        self._jsonl(
            {
                "event": "episode_start",
                "episode_id": ep_id,
                "agent_id": agent_id,
                "agent_name": agent_name,
                "day": day,
                "objective": objective,
            }
        )
        return ep_id

    def end_episode(self, episode_id, num_steps, num_tool_calls, summary) -> None:
        self.conn.execute(
            "UPDATE episodes SET ended_at=?, num_steps=?, num_tool_calls=?, summary=? WHERE id=?",
            (_now(), num_steps, num_tool_calls, summary, episode_id),
        )
        self.conn.commit()
        self._jsonl(
            {
                "event": "episode_end",
                "episode_id": episode_id,
                "num_steps": num_steps,
                "num_tool_calls": num_tool_calls,
                "summary": summary,
            }
        )

    def log_step(
        self,
        episode_id,
        agent_id,
        idx,
        kind,
        content=None,
        tool_name=None,
        tool_args=None,
        tool_result=None,
    ) -> None:
        self.conn.execute(
            "INSERT INTO steps (episode_id, agent_id, idx, kind, content, "
            "tool_name, tool_args, tool_result, ts) VALUES (?,?,?,?,?,?,?,?,?)",
            (episode_id, agent_id, idx, kind, content, tool_name, tool_args, tool_result, _now()),
        )
        self.conn.commit()
        self._jsonl(
            {
                "event": "step",
                "episode_id": episode_id,
                "agent_id": agent_id,
                "idx": idx,
                "kind": kind,
                "content": content,
                "tool_name": tool_name,
                "tool_args": tool_args,
                "tool_result": (tool_result[:500] if tool_result else None),
            }
        )

    def save_transcript(self, episode_id, agent_id, model, messages, tools) -> None:
        """Keep an episode's conversation verbatim. Ollama's reply objects become plain dicts."""

        def plain(obj):
            return obj.model_dump(exclude_none=True) if hasattr(obj, "model_dump") else str(obj)

        self.conn.execute(
            "INSERT OR REPLACE INTO transcripts VALUES (?,?,?,?,?,?)",
            (
                episode_id,
                agent_id,
                model,
                json.dumps(messages, ensure_ascii=False, default=plain),
                json.dumps(tools, ensure_ascii=False),
                _now(),
            ),
        )
        self.conn.commit()

    # -- messages (the shared board) ----------------------------------------
    def write_message(self, from_agent, from_name, to_agent, content) -> int:
        cur = self.conn.execute(
            "INSERT INTO messages (from_agent, from_name, to_agent, content, ts) "
            "VALUES (?,?,?,?,?)",
            (from_agent, from_name, to_agent, content, _now()),
        )
        self.conn.commit()
        self._jsonl(
            {
                "event": "message",
                "from_agent": from_agent,
                "from_name": from_name,
                "to_agent": to_agent,
                "content": content,
            }
        )
        return cur.lastrowid

    def read_messages(self, agent_id, mark_read=True, limit=10) -> list[dict]:
        """Messages addressed to this agent (or 'all'), not sent by it, that it
        hasn't already read. Optionally marks them read."""
        rows = self.conn.execute(
            "SELECT * FROM messages "
            "WHERE (to_agent=? OR to_agent='all') AND from_agent!=? "
            "ORDER BY id DESC LIMIT ?",
            (agent_id, agent_id, limit),
        ).fetchall()
        out = []
        for r in rows:
            read_by = set(filter(None, (r["read_by"] or "").split(",")))
            if agent_id in read_by:
                continue
            out.append(dict(r))
            if mark_read:
                read_by.add(agent_id)
                self.conn.execute(
                    "UPDATE messages SET read_by=? WHERE id=?", (",".join(sorted(read_by)), r["id"])
                )
        if mark_read and out:
            self.conn.commit()
        return list(reversed(out))  # oldest first

    def all_messages(self, limit=30) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM messages ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in reversed(rows)]

    # -- journal (daily carry-over memory) ----------------------------------
    def add_find(self, agent_id: str, agent_name: str, content: str) -> int:
        """Queue a discovery for the people's channel."""
        cur = self.conn.execute(
            "INSERT INTO finds (agent_id, agent_name, content, ts) VALUES (?,?,?,?)",
            (agent_id, agent_name, content, _now()),
        )
        self.conn.commit()
        self._jsonl({"event": "find", "agent_id": agent_id, "content": content})
        return cur.lastrowid

    def unposted_finds(self, limit: int = 10) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM finds WHERE posted=0 ORDER BY id LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]

    def mark_find_posted(self, find_id: int) -> None:
        self.conn.execute("UPDATE finds SET posted=1 WHERE id=?", (find_id,))
        self.conn.commit()

    def set_journal(self, agent_id, day, summary) -> None:
        self.conn.execute(
            "INSERT INTO journal (agent_id, day, summary, ts) VALUES (?,?,?,?) "
            "ON CONFLICT(agent_id, day) DO UPDATE SET summary=excluded.summary, ts=excluded.ts",
            (agent_id, day, summary, _now()),
        )
        self.conn.commit()

    def last_journal(self, agent_id, before_day=None) -> dict | None:
        """The most recent journal entry (optionally strictly before a day)."""
        if before_day:
            row = self.conn.execute(
                "SELECT * FROM journal WHERE agent_id=? AND day<? ORDER BY day DESC LIMIT 1",
                (agent_id, before_day),
            ).fetchone()
        else:
            row = self.conn.execute(
                "SELECT * FROM journal WHERE agent_id=? ORDER BY day DESC LIMIT 1",
                (agent_id,),
            ).fetchone()
        return dict(row) if row else None

    def last_cafe_memory(self, agent_id) -> dict | None:
        """What this agent took away from its most recent evening at the cafe."""
        try:
            row = self.conn.execute(
                "SELECT * FROM cafe_memories WHERE agent_id=? ORDER BY day DESC LIMIT 1",
                (agent_id,),
            ).fetchone()
        except sqlite3.OperationalError:  # cafe has never run against this database
            return None
        return dict(row) if row else None

    def recent_journals(self, agent_id, limit=5) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM journal WHERE agent_id=? ORDER BY day DESC LIMIT ?",
            (agent_id, limit),
        ).fetchall()
        return [dict(r) for r in rows]

    def remembered(self, agent_id) -> list[dict]:
        """Everything this agent could look back on, newest first: its journal, what it took away
        from the cafe, its own exploration and chat summaries, and notes it sent or was sent."""
        found = [
            ("journal", r["day"], r["summary"])
            for r in self.conn.execute("SELECT * FROM journal WHERE agent_id=?", (agent_id,))
        ]
        found += [
            ("exploration", (r["day"] or r["started_at"] or "")[:10], r["summary"])
            for r in self.conn.execute(
                "SELECT * FROM episodes WHERE agent_id=? AND summary IS NOT NULL AND summary!=''",
                (agent_id,),
            )
        ]
        found += [
            ("note", (r["ts"] or "")[:10], f"{r['from_name']} to {r['to_agent']}: {r['content']}")
            for r in self.conn.execute(
                "SELECT * FROM messages WHERE from_agent=? OR to_agent IN (?, 'all')",
                (agent_id, agent_id),
            )
        ]
        try:
            found += [
                ("cafe", r["day"], r["summary"])
                for r in self.conn.execute(
                    "SELECT * FROM cafe_memories WHERE agent_id=?", (agent_id,)
                )
            ]
        except sqlite3.OperationalError:  # cafe has never run against this database
            pass
        found = [f for f in found if f[2]]
        return [
            {"kind": k, "day": d, "text": t}
            for k, d, t in sorted(found, key=lambda f: f[1] or "", reverse=True)
        ]

    # -- observation helpers ------------------------------------------------
    def recent_episodes(self, agent_id=None, limit=10) -> list[dict]:
        if agent_id:
            rows = self.conn.execute(
                "SELECT * FROM episodes WHERE agent_id=? ORDER BY id DESC LIMIT ?",
                (agent_id, limit),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM episodes ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    def recent_chats(self, agent_id, limit=6) -> list[dict]:
        """Finished conversation turns for this agent, oldest first.

        This is what lets a conversation carry across messages: an in-flight
        episode has no summary yet, so it never sees itself.
        """
        rows = self.conn.execute(
            "SELECT objective, summary, started_at FROM episodes "
            "WHERE agent_id=? AND objective LIKE '[chat]%' "
            "AND summary IS NOT NULL AND summary != '' "
            "ORDER BY id DESC LIMIT ?",
            (agent_id, limit),
        ).fetchall()
        return [dict(r) for r in reversed(rows)]

    def episode_steps(self, episode_id) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM steps WHERE episode_id=? ORDER BY idx", (episode_id,)
        ).fetchall()
        return [dict(r) for r in rows]

    def close(self) -> None:
        self.conn.close()
