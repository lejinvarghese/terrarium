"""Persistence for the cafe: sessions, the common thread, side tables, memories.

Lives in the incubator database next to the agents' own notes, but in its own
tables - an evening of chatter must never flood the one-to-one `messages` board
that exploration reads from.

  cafe_sessions   one row per landscape per evening; status makes a crashed
                  evening resumable and a finished one idempotent
  cafe_posts      the thread. table_id NULL is the bar (the common thread); a
                  value is a side table. `seq` is gapless per session, so a
                  reader can poll with "give me everything after seq N"
  cafe_tables     side tables, with a digest posted back to the bar when they close
  cafe_memories   what each agent took away, read by its next exploration
  cafe_mirror     how far each evening has been relayed to chat, so a restart
                  neither repeats lines nor skips them
"""

import json

from src.landscapes.undergrowth.incubator.store import Store, _now

CAFE_SCHEMA = """
CREATE TABLE IF NOT EXISTS cafe_sessions (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    landscape     TEXT,
    day           TEXT,
    started_at    TEXT,
    ended_at      TEXT,
    status        TEXT,          -- running | done
    attendees     TEXT,          -- JSON list of agent ids
    absentees     TEXT,          -- JSON list of agent ids
    summary       TEXT,          -- rolling, then final
    heartbeat     TEXT,
    UNIQUE (landscape, day)
);
CREATE TABLE IF NOT EXISTS cafe_posts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  INTEGER,
    seq         INTEGER,
    ts          TEXT,
    agent_id    TEXT,            -- NULL for the host
    agent_name  TEXT,
    kind        TEXT,            -- say | system | game | digest
    table_id    INTEGER,         -- NULL = the bar
    to_agent    TEXT,
    content     TEXT,
    UNIQUE (session_id, seq)
);
CREATE INDEX IF NOT EXISTS idx_cafe_posts_session ON cafe_posts (session_id, seq);
CREATE TABLE IF NOT EXISTS cafe_tables (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  INTEGER,
    members     TEXT,            -- JSON list of agent ids
    topic       TEXT,
    opened_seq  INTEGER,
    closed_seq  INTEGER,
    digest      TEXT
);
CREATE TABLE IF NOT EXISTS cafe_memories (
    agent_id    TEXT,
    day         TEXT,
    session_id  INTEGER,
    attended    INTEGER,
    summary     TEXT,
    PRIMARY KEY (agent_id, day)
);
CREATE TABLE IF NOT EXISTS cafe_mirror (
    session_id  INTEGER PRIMARY KEY,
    last_seq    INTEGER
);
"""


class CafeStore(Store):
    """The incubator Store plus the cafe's tables."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # WAL lets the web dashboard poll the thread while the evening writes to it.
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript(CAFE_SCHEMA)
        self.conn.commit()

    # -- sessions -----------------------------------------------------------
    def session_for(self, landscape: str, day: str) -> dict | None:
        row = self.conn.execute(
            "SELECT * FROM cafe_sessions WHERE landscape=? AND day=?", (landscape, day)
        ).fetchone()
        return dict(row) if row else None

    def open_session(self, landscape, day, attendees, absentees) -> int:
        cur = self.conn.execute(
            "INSERT INTO cafe_sessions (landscape, day, started_at, status, attendees, "
            "absentees, heartbeat) VALUES (?,?,?,?,?,?,?)",
            (
                landscape,
                day,
                _now(),
                "running",
                json.dumps(attendees),
                json.dumps(absentees),
                _now(),
            ),
        )
        self.conn.commit()
        self._jsonl({"event": "cafe_open", "session_id": cur.lastrowid, "day": day})
        return cur.lastrowid

    def close_session(self, session_id, summary) -> None:
        self.conn.execute(
            "UPDATE cafe_sessions SET status='done', ended_at=?, summary=? WHERE id=?",
            (_now(), summary, session_id),
        )
        self.conn.commit()
        self._jsonl({"event": "cafe_close", "session_id": session_id})

    def set_summary(self, session_id, summary) -> None:
        self.conn.execute(
            "UPDATE cafe_sessions SET summary=?, heartbeat=? WHERE id=?",
            (summary, _now(), session_id),
        )
        self.conn.commit()

    # -- the thread ---------------------------------------------------------
    def add_post(
        self, session_id, agent_id, agent_name, content, kind="say", table_id=None, to_agent=None
    ) -> dict:
        seq = self.conn.execute(
            "SELECT COALESCE(MAX(seq), 0) + 1 FROM cafe_posts WHERE session_id=?", (session_id,)
        ).fetchone()[0]
        self.conn.execute(
            "INSERT INTO cafe_posts (session_id, seq, ts, agent_id, agent_name, kind, table_id, "
            "to_agent, content) VALUES (?,?,?,?,?,?,?,?,?)",
            (session_id, seq, _now(), agent_id, agent_name, kind, table_id, to_agent, content),
        )
        self.conn.execute("UPDATE cafe_sessions SET heartbeat=? WHERE id=?", (_now(), session_id))
        self.conn.commit()
        post = {
            "session_id": session_id,
            "seq": seq,
            "agent_id": agent_id,
            "agent_name": agent_name,
            "kind": kind,
            "table_id": table_id,
            "to_agent": to_agent,
            "content": content,
        }
        self._jsonl({"event": "cafe_post", **post})
        return post

    def posts(self, session_id, after_seq=0, table_id=None, limit=500) -> list[dict]:
        """Posts after a sequence number. table_id=None means every scene."""
        sql = "SELECT * FROM cafe_posts WHERE session_id=? AND seq>?"
        args: list = [session_id, after_seq]
        if table_id is not None:
            sql += " AND table_id=?"
            args.append(table_id)
        rows = self.conn.execute(sql + " ORDER BY seq LIMIT ?", (*args, limit)).fetchall()
        return [dict(r) for r in rows]

    # -- relaying to chat ---------------------------------------------------
    def unmirrored(self, limit=20) -> list[dict]:
        """The next posts, oldest first, that no chat channel has been shown yet."""
        rows = self.conn.execute(
            "SELECT p.* FROM cafe_posts p LEFT JOIN cafe_mirror m ON m.session_id=p.session_id "
            "WHERE p.seq > COALESCE(m.last_seq, 0) ORDER BY p.session_id, p.seq LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]

    def mark_mirrored(self, session_id, seq) -> None:
        self.conn.execute(
            "INSERT INTO cafe_mirror (session_id, last_seq) VALUES (?,?) "
            "ON CONFLICT(session_id) DO UPDATE SET last_seq=excluded.last_seq",
            (session_id, seq),
        )
        self.conn.commit()

    def skip_finished_evenings(self) -> None:
        """Treat evenings already over as relayed, so switching a mirror on doesn't replay them."""
        self.conn.execute(
            "INSERT OR IGNORE INTO cafe_mirror (session_id, last_seq) "
            "SELECT s.id, COALESCE((SELECT MAX(seq) FROM cafe_posts WHERE session_id=s.id), 0) "
            "FROM cafe_sessions s WHERE s.status='done'"
        )
        self.conn.commit()

    # -- tables -------------------------------------------------------------
    def open_table(self, session_id, members, topic, opened_seq) -> int:
        cur = self.conn.execute(
            "INSERT INTO cafe_tables (session_id, members, topic, opened_seq) VALUES (?,?,?,?)",
            (session_id, json.dumps(members), topic, opened_seq),
        )
        self.conn.commit()
        return cur.lastrowid

    def close_table(self, table_id, closed_seq, digest) -> None:
        self.conn.execute(
            "UPDATE cafe_tables SET closed_seq=?, digest=? WHERE id=?",
            (closed_seq, digest, table_id),
        )
        self.conn.commit()

    # -- memories -----------------------------------------------------------
    def set_cafe_memory(self, agent_id, day, session_id, attended, summary) -> None:
        self.conn.execute(
            "INSERT INTO cafe_memories (agent_id, day, session_id, attended, summary) "
            "VALUES (?,?,?,?,?) ON CONFLICT(agent_id, day) DO UPDATE SET "
            "session_id=excluded.session_id, attended=excluded.attended, summary=excluded.summary",
            (agent_id, day, session_id, int(attended), summary),
        )
        self.conn.commit()

    def recent_cafe_memories(self, agent_id, limit=3) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM cafe_memories WHERE agent_id=? ORDER BY day DESC LIMIT ?",
            (agent_id, limit),
        ).fetchall()
        return [dict(r) for r in rows]
