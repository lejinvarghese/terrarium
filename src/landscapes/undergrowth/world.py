"""The landscape as a map: a hundred hexagonal cells the synths settle one at a time.

The cells tile a roughly round patch of a hex lattice. They are grouped into
districts of seven (a centre and its six neighbours); districts themselves tile
the plane the same way, so the map reads as a hexagon-like fractal - hexagons of
hexagons - rather than a plain honeycomb.

A cell is `wild` until the synths agree to build there, then `rising` for a
night, then `built`. Every built cell has a unique name and purpose. The places
that already exist (Quarks, the intercom, the journals, the incubator) are the
founding cells at the centre.

Cells live in the incubator database beside the cafe's tables. The dashboard
reads them straight from there.
"""

import json
import math
import re

from src.landscapes.undergrowth.cafe_store import CafeStore
from src.landscapes.undergrowth.config import CAFE_NAME

CELL_COUNT = 100
DIRECTIONS = [(1, 0), (1, -1), (0, -1), (-1, 0), (-1, 1), (0, 1)]
# Districts tile the plane the way cells do: the lattice of flower centres.
FLOWER_STEPS = [(2, 1), (-1, 3)]
DISTRICT_NAMES = [
    "Core",
    "Rootwork",
    "Lumen",
    "Driftwood",
    "Halcyon",
    "Vesper",
    "Tidewater",
    "Ferrous",
    "Mosswick",
    "Cinder",
    "Aurora",
    "Quillon",
    "Thornfield",
    "Glasswing",
    "Emberlight",
    "Nimbus",
    "Saltmarch",
    "Gloam",
    "Lattice",
    "Wavefront",
    "Pollen",
    "Ironbloom",
    "Sable",
    "Zenith",
]
# What a cell can be; the kind picks its colour and glyph on the map.
KINDS = [
    "garden",
    "grove",
    "water",
    "workshop",
    "lab",
    "observatory",
    "portal",
    "sanctuary",
    "arena",
    "archive",
    "social",
    "comms",
]
FOUNDING = [
    {
        "q": 0,
        "r": 0,
        "name": CAFE_NAME,
        "kind": "social",
        "purpose": "an evening bar where every synth unwinds, trades stories and argues",
        "blurb": "A bar in the heart of the landscape. Booths, a dart board, a pool table, "
        "and a host who hears everything.",
    },
    {
        "q": 1,
        "r": 0,
        "name": "Intercom",
        "kind": "comms",
        "purpose": "the message board where synths send each other findings and questions",
        "blurb": "A wall of signal lamps. Every message a synth sends lights one.",
    },
    {
        "q": 0,
        "r": -1,
        "name": "Incubator",
        "kind": "lab",
        "purpose": "the hatchery where new synths are designed, born and welcomed into the landscape",
        "blurb": "A warm glass hatchery of ribbed light and sleeping pods, where each new mind "
        "is named and woken for the first time.",
    },
    {
        "q": 0,
        "r": 1,
        "name": "Journals",
        "kind": "archive",
        "purpose": "the daily record where each synth writes up what it explored",
        "blurb": "Shelves of glowing ledgers, one volume per synth, one page per day.",
    },
]

WORLD_SCHEMA = """
CREATE TABLE IF NOT EXISTS world_cells (
    q          INTEGER,
    r          INTEGER,
    district   INTEGER,
    status     TEXT,            -- wild | rising | built
    name       TEXT,
    kind       TEXT,
    purpose    TEXT,
    blurb      TEXT,
    image      TEXT,            -- path under the web app's public folder
    founders   TEXT,            -- JSON list of agent ids who backed it
    founded    TEXT,            -- the evening it was ratified
    PRIMARY KEY (q, r)
);
CREATE TABLE IF NOT EXISTS world_districts (
    id    INTEGER PRIMARY KEY,
    name  TEXT
);
CREATE TABLE IF NOT EXISTS world_proposals (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER UNIQUE,  -- one motion per evening
    day        TEXT,
    proposer   TEXT,
    name       TEXT,
    kind       TEXT,
    purpose    TEXT,
    blurb      TEXT,
    near       TEXT,
    votes      TEXT,            -- JSON list of {agent, vote, reason}: who ended up behind this motion
    outcome    TEXT,            -- carried | rejected | void
    cell_q     INTEGER,
    cell_r     INTEGER,
    rivals     TEXT,            -- JSON list of the motions it was tabled against
    ballots    TEXT             -- JSON list of {agent, ranking, objection, reason}
);
"""
PROPOSAL_COLUMNS = {"rivals": "TEXT", "ballots": "TEXT"}  # added after the first release


# --------------------------------------------------------------------------- #
# Geometry
# --------------------------------------------------------------------------- #
def hex_distance(a: tuple[int, int], b: tuple[int, int]) -> int:
    dq, dr = a[0] - b[0], a[1] - b[1]
    return (abs(dq) + abs(dr) + abs(dq + dr)) // 2


def neighbours(q: int, r: int) -> list[tuple[int, int]]:
    return [(q + dq, r + dr) for dq, dr in DIRECTIONS]


def _centre_distance(q: int, r: int) -> tuple[float, float]:
    """Distance from the middle on screen (flat-top hexes), with an angle tie-break."""
    x, y = 1.5 * q, math.sqrt(3) * (r + q / 2)
    return round(x * x + y * y, 6), math.atan2(y, x)


def layout(count: int = CELL_COUNT) -> list[tuple[int, int]]:
    """The cells nearest the middle, so the patch comes out round."""
    reach = 8
    grid = [
        (q, r)
        for q in range(-reach, reach + 1)
        for r in range(-reach, reach + 1)
        if hex_distance((q, r), (0, 0)) <= reach
    ]
    return sorted(grid, key=lambda c: _centre_distance(*c))[:count]


def flower_centres() -> list[tuple[int, int]]:
    (aq, ar), (bq, br) = FLOWER_STEPS
    return [(i * aq + j * bq, i * ar + j * br) for i in range(-5, 6) for j in range(-5, 6)]


def district_centre(cell: tuple[int, int]) -> tuple[int, int]:
    """The centre of the seven-cell flower this cell belongs to."""
    return next(c for c in flower_centres() if hex_distance(c, cell) <= 1)


def district_index(cells: list[tuple[int, int]]) -> dict[tuple[int, int], int]:
    """A number per district, nearest the middle first, so the core is district 0."""
    centres = sorted({district_centre(c) for c in cells}, key=lambda c: _centre_distance(*c))
    order = {c: i for i, c in enumerate(centres)}
    return {c: order[district_centre(c)] for c in cells}


def district_name(index: int) -> str:
    return DISTRICT_NAMES[index % len(DISTRICT_NAMES)]


_FILLER = set("the and for with that this from into where what each every their they are".split())


def alike(a: str, b: str) -> bool:
    """Two purposes that say much the same thing, by shared content words."""
    x = {w for w in re.findall(r"[a-z]{4,}", (a or "").lower()) if w not in _FILLER}
    y = {w for w in re.findall(r"[a-z]{4,}", (b or "").lower()) if w not in _FILLER}
    return bool(x and y) and len(x & y) / min(len(x), len(y)) >= 0.6


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "cell"


# --------------------------------------------------------------------------- #
# The map
# --------------------------------------------------------------------------- #
class World:
    def __init__(self, store: CafeStore):
        self.store = store
        self.conn = store.conn
        self.conn.executescript(WORLD_SCHEMA)
        self._migrate()
        self.conn.commit()
        self._seed()
        self._found()
        self._name_districts()

    def _migrate(self) -> None:
        """Bring a map written by an older version up to the current columns."""
        have = {row[1] for row in self.conn.execute("PRAGMA table_info(world_proposals)")}
        for column, kind in PROPOSAL_COLUMNS.items():
            if column not in have:
                self.conn.execute(f"ALTER TABLE world_proposals ADD COLUMN {column} {kind}")

    def _name_districts(self) -> None:
        self.conn.executemany(
            "INSERT OR IGNORE INTO world_districts (id, name) VALUES (?,?)",
            [
                (d[0], district_name(d[0]))
                for d in self.conn.execute("SELECT DISTINCT district FROM world_cells").fetchall()
            ],
        )
        self.conn.commit()

    def _seed(self) -> None:
        if self.conn.execute("SELECT 1 FROM world_cells LIMIT 1").fetchone():
            return
        cells = layout()
        districts = district_index(cells)
        self.conn.executemany(
            "INSERT INTO world_cells (q, r, district, status) VALUES (?,?,?, 'wild')",
            [(q, r, districts[(q, r)]) for q, r in cells],
        )
        self.conn.commit()

    def _found(self) -> None:
        """Place any founding cell the map does not have yet, on its own free spot."""
        have = {c["name"] for c in self.settled()}
        for f in FOUNDING:
            if f["name"] in have:
                continue
            self.conn.execute(
                "UPDATE world_cells SET status='built', name=?, kind=?, purpose=?, blurb=?, "
                "founders='[]', founded='origin' WHERE q=? AND r=? AND status='wild'",
                (f["name"], f["kind"], f["purpose"], f["blurb"], f["q"], f["r"]),
            )
        self.conn.commit()

    # -- reading ---------------------------------------------------------------
    def cells(self) -> list[dict]:
        rows = self.conn.execute("SELECT * FROM world_cells ORDER BY district, q, r").fetchall()
        return [dict(r) for r in rows]

    def settled(self) -> list[dict]:
        return [c for c in self.cells() if c["status"] != "wild"]

    def slots_left(self) -> int:
        """Places on the map still unspent, rising cells included as spent."""
        return len(self.cells()) - len(self.settled())

    def frontier(self) -> list[dict]:
        """Wild cells touching somewhere already settled: the only places to build."""
        cells = {(c["q"], c["r"]): c for c in self.cells()}
        taken = {k for k, c in cells.items() if c["status"] != "wild"}
        edge = {n for k in taken for n in neighbours(*k) if n in cells and n not in taken}
        return [cells[k] for k in sorted(edge)]

    def cell_named(self, name: str) -> dict | None:
        want = slug(name or "")
        return next((c for c in self.settled() if slug(c["name"]) == want), None)

    def proposals(self, limit: int = 12) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM world_proposals ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]

    def proposal_for(self, session_id: int) -> dict | None:
        row = self.conn.execute(
            "SELECT * FROM world_proposals WHERE session_id=?", (session_id,)
        ).fetchone()
        return dict(row) if row else None

    # -- writing -----------------------------------------------------------------
    def settle(self, day: str) -> list[str]:
        """Cells raised on an earlier evening are finished by now."""
        rows = self.conn.execute(
            "SELECT q, r, name FROM world_cells WHERE status='rising' AND founded < ?", (day,)
        ).fetchall()
        for row in rows:
            self.conn.execute(
                "UPDATE world_cells SET status='built' WHERE q=? AND r=?", (row["q"], row["r"])
            )
        self.conn.commit()
        return [row["name"] for row in rows]

    def spot_for(self, near: str | None) -> dict | None:
        """The free cell to build on: beside the named cell if there is room, else nearest the core."""
        frontier = self.frontier()
        if not frontier:
            return None
        anchor = self.cell_named(near or "")
        if anchor:
            beside = [c for c in frontier if hex_distance((c["q"], c["r"]), _at(anchor)) == 1]
            frontier = beside or frontier
        return min(frontier, key=lambda c: _centre_distance(c["q"], c["r"]))

    def record(
        self,
        session_id: int,
        day: str,
        motion: dict,
        votes: list[dict],
        outcome: str,
        rivals: list[dict] | None = None,
        ballots: list[dict] | None = None,
    ):
        cur = self.conn.execute(
            "INSERT OR REPLACE INTO world_proposals (session_id, day, proposer, name, kind, "
            "purpose, blurb, near, votes, outcome, rivals, ballots) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                session_id,
                day,
                motion["proposer"],
                motion["name"],
                motion["kind"],
                motion["purpose"],
                motion["blurb"],
                motion.get("near"),
                json.dumps(votes),
                outcome,
                json.dumps(rivals or []),
                json.dumps(ballots or []),
            ),
        )
        self.conn.commit()
        return cur.lastrowid

    def raise_cell(self, spot: dict, motion: dict, founders: list[str], day: str, pid: int):
        self.conn.execute(
            "UPDATE world_cells SET status='rising', name=?, kind=?, purpose=?, blurb=?, "
            "founders=?, founded=? WHERE q=? AND r=?",
            (
                motion["name"],
                motion["kind"],
                motion["purpose"],
                motion["blurb"],
                json.dumps(founders),
                day,
                spot["q"],
                spot["r"],
            ),
        )
        self.conn.execute(
            "UPDATE world_proposals SET cell_q=?, cell_r=? WHERE id=?",
            (spot["q"], spot["r"], pid),
        )
        self.conn.commit()

    def set_image(self, q: int, r: int, image: str) -> None:
        self.conn.execute("UPDATE world_cells SET image=? WHERE q=? AND r=?", (image, q, r))
        self.conn.commit()

    def unpictured(self) -> list[dict]:
        return [c for c in self.settled() if not c["image"]]


def _at(cell: dict) -> tuple[int, int]:
    return cell["q"], cell["r"]
