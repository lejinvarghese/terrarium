"""Who has been where on the map, and what happened there.

Everything a visit leaves behind lives in the incubator database beside the world itself:

  world_visits    one row per visit: where, with whom, the reflection and any trace left
  world_scene     the lines of a visit as they happened (arrivals, speech, reflections), which
                  the Discord portal relays and the web map reads
  visitor_words   what people say into a scene, written by the portal and read by the next turn

The landscape only reads and writes here; the portal relays. A cell nobody has visited for
`DORMANT_DAYS` is dormant: still on the map, but dimmed, and the council sees it.
"""

import json
from datetime import date, timedelta

from src.landscapes.undergrowth.store import _now

HOME = "home"
DORMANT_DAYS = 30
NOT_VISITABLE = {"Incubator", "Intercom"}  # operational: nothing there to walk into

VISITS_SCHEMA = """
CREATE TABLE IF NOT EXISTS world_visits (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    day         TEXT,
    ts          TEXT,
    agent_id    TEXT,
    agent_name  TEXT,
    place       TEXT,            -- a cell name, or 'home'
    companions  TEXT,            -- JSON list of names who were there with them
    reflection  TEXT,
    trace       TEXT             -- the line they left in the guestbook, if any
);
CREATE INDEX IF NOT EXISTS idx_visits_place ON world_visits (place, day);
CREATE TABLE IF NOT EXISTS world_scene (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          TEXT,
    day         TEXT,
    place       TEXT,
    agent_id    TEXT,            -- NULL for narration
    agent_name  TEXT,
    kind        TEXT,            -- arrive | say | reflect | trace | visitor | narrate
    content     TEXT,
    posted      INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS visitor_words (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          TEXT,
    name        TEXT,
    content     TEXT,
    taken       INTEGER DEFAULT 0
);
"""


def _days_between(a: str, b: str) -> int:
    return (date.fromisoformat(a) - date.fromisoformat(b)).days


class Visits:
    """Reads and writes visit records on a shared connection."""

    def __init__(self, conn):
        self.conn = conn
        self.conn.executescript(VISITS_SCHEMA)
        self.conn.commit()

    # -- visits ---------------------------------------------------------------
    def record(
        self,
        day: str,
        agent_id: str,
        agent_name: str,
        place: str,
        companions: list[str],
        reflection: str,
        trace: str = "",
    ) -> int:
        cur = self.conn.execute(
            "INSERT INTO world_visits (day, ts, agent_id, agent_name, place, companions, "
            "reflection, trace) VALUES (?,?,?,?,?,?,?,?)",
            (
                day,
                _now(),
                agent_id,
                agent_name,
                place,
                json.dumps(companions),
                reflection,
                trace,
            ),
        )
        self.conn.commit()
        return cur.lastrowid

    def by_agent(self, agent_id: str, limit: int = 6) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM world_visits WHERE agent_id=? ORDER BY id DESC LIMIT ?",
            (agent_id, limit),
        ).fetchall()
        return [dict(r) for r in rows]

    def last(self, agent_id: str) -> dict | None:
        found = self.by_agent(agent_id, 1)
        return found[0] if found else None

    def tally(self, agent_id: str) -> dict[str, int]:
        rows = self.conn.execute(
            "SELECT place, COUNT(*) n FROM world_visits WHERE agent_id=? GROUP BY place",
            (agent_id,),
        ).fetchall()
        return {r["place"]: r["n"] for r in rows}

    def here(self, place: str, day: str) -> list[dict]:
        """The visits made to a place on a day, earliest first."""
        rows = self.conn.execute(
            "SELECT * FROM world_visits WHERE place=? AND day=? ORDER BY id", (place, day)
        ).fetchall()
        return [dict(r) for r in rows]

    def guestbook(self, place: str, limit: int = 5) -> list[dict]:
        rows = self.conn.execute(
            "SELECT agent_name, day, trace FROM world_visits "
            "WHERE place=? AND trace != '' ORDER BY id DESC LIMIT ?",
            (place, limit),
        ).fetchall()
        return [dict(r) for r in rows]

    def regulars(self, place: str, limit: int = 3) -> list[dict]:
        rows = self.conn.execute(
            "SELECT agent_name, COUNT(*) n FROM world_visits WHERE place=? "
            "GROUP BY agent_id ORDER BY n DESC LIMIT ?",
            (place, limit),
        ).fetchall()
        return [dict(r) for r in rows]

    # -- usage and dormancy ---------------------------------------------------
    def usage(self, day: str, days: int = DORMANT_DAYS) -> dict[str, int]:
        """Visits per place over the last `days` days."""
        since = (date.fromisoformat(day) - timedelta(days=days)).isoformat()
        rows = self.conn.execute(
            "SELECT place, COUNT(*) n FROM world_visits WHERE day>? GROUP BY place", (since,)
        ).fetchall()
        return {r["place"]: r["n"] for r in rows}

    def last_seen(self) -> dict[str, str]:
        rows = self.conn.execute(
            "SELECT place, MAX(day) d FROM world_visits GROUP BY place"
        ).fetchall()
        return {r["place"]: r["d"] for r in rows}

    def dormant(self, cells: list[dict], day: str, days: int = DORMANT_DAYS) -> list[dict]:
        """Built cells no one has visited, or founded, for `days` days. Founding cells never sleep."""
        seen = self.last_seen()
        out = []
        for cell in cells:
            founded = cell.get("founded") or ""
            if cell.get("status") != "built" or founded == "origin" or not founded:
                continue
            latest = max(seen.get(cell["name"], ""), founded)
            if _days_between(day, latest) >= days:
                out.append(cell)
        return out

    # -- the scene log --------------------------------------------------------
    def say(
        self,
        day: str,
        place: str,
        kind: str,
        content: str,
        agent_id: str | None = None,
        agent_name: str | None = None,
    ) -> int:
        cur = self.conn.execute(
            "INSERT INTO world_scene (ts, day, place, agent_id, agent_name, kind, content) "
            "VALUES (?,?,?,?,?,?,?)",
            (_now(), day, place, agent_id, agent_name, kind, content),
        )
        self.conn.commit()
        return cur.lastrowid

    def scene(self, place: str, day: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM world_scene WHERE place=? AND day=? ORDER BY id", (place, day)
        ).fetchall()
        return [dict(r) for r in rows]

    def unposted(self, limit: int = 20) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM world_scene WHERE posted=0 ORDER BY id LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]

    def mark_posted(self, scene_id: int) -> None:
        self.conn.execute("UPDATE world_scene SET posted=1 WHERE id=?", (scene_id,))
        self.conn.commit()

    # -- people ---------------------------------------------------------------
    def add_words(self, name: str, content: str) -> int:
        cur = self.conn.execute(
            "INSERT INTO visitor_words (ts, name, content) VALUES (?,?,?)",
            (_now(), name, content[:600]),
        )
        self.conn.commit()
        return cur.lastrowid

    def take_words(self) -> list[dict]:
        """What people have said since a scene last looked, marked as heard."""
        rows = [
            dict(r)
            for r in self.conn.execute(
                "SELECT * FROM visitor_words WHERE taken=0 ORDER BY id"
            ).fetchall()
        ]
        if rows:
            self.conn.executemany(
                "UPDATE visitor_words SET taken=1 WHERE id=?", [(r["id"],) for r in rows]
            )
            self.conn.commit()
        return rows
