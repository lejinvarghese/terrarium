"""The map and the council: geometry, settling rules, voting. Scripted model, no GPU."""

import json
import random

import pytest

from src.landscapes.undergrowth.cafe_store import CafeStore
from src.landscapes.undergrowth.council import Council
from src.landscapes.undergrowth.world import (
    CELL_COUNT,
    World,
    alike,
    district_index,
    hex_distance,
    layout,
)

PRESENT = ["A001", "A002", "A003", "A004"]
MOTION = {
    "name": "Mycelial Exchange",
    "kind": "lab",
    "purpose": "a lab where fungal networks trade nutrients for stories",
    "blurb": "Glass vats of threaded light under a vaulted canopy.",
    "near": "Journals",
}


@pytest.fixture
def world(tmp_path):
    store = CafeStore(tmp_path / "w.db", tmp_path / "logs")
    yield World(store)
    store.close()


def scripted(motion, votes):
    """A model that drafts `motion`, then votes from `votes` in order."""
    queue = list(votes)

    def chat(model, messages, schema=None, options=None):
        if "name" in schema["properties"]:
            return json.dumps(motion)
        return json.dumps({"vote": queue.pop(0), "reason": "because"})

    return chat


def sit(world, chat, day="2026-01-01", sid=1):
    posts = []
    council = Council(world, chat, "m", random.Random(1))
    result = council.convene(
        sid, day, PRESENT, "talk of gardens", lambda a, t: posts.append((a, t)), posts.append
    )
    return result, posts


def test_map_has_a_hundred_connected_cells(world):
    cells = layout()
    assert len(cells) == len(set(cells)) == CELL_COUNT
    seen, todo = set(), [cells[0]]
    while todo:
        c = todo.pop()
        if c not in seen:
            seen.add(c)
            todo += [o for o in cells if hex_distance(c, o) == 1]
    assert seen == set(cells)
    assert len(world.cells()) == CELL_COUNT


def test_districts_are_flowers_of_seven(world):
    groups = {}
    for cell, d in district_index(layout()).items():
        groups.setdefault(d, []).append(cell)
    assert all(len(g) <= 7 for g in groups.values())
    assert len(groups[0]) == 7  # the core is a whole flower


def test_founding_cells_are_built_and_frontier_touches_them(world):
    built = {c["name"] for c in world.settled()}
    assert built == {"Quarks", "Intercom", "Journals", "Incubator"}
    taken = {(c["q"], c["r"]) for c in world.settled()}
    for spot in world.frontier():
        assert spot["status"] == "wild"
        assert any(hex_distance((spot["q"], spot["r"]), t) == 1 for t in taken)


def test_carried_motion_raises_a_cell_beside_its_neighbour(world):
    result, posts = sit(world, scripted(MOTION, ["aye", "aye", "nay"]))
    assert result["outcome"] == "carried"
    cell = result["cell"]
    journals = world.cell_named("Journals")
    assert hex_distance((cell["q"], cell["r"]), (journals["q"], journals["r"])) == 1
    row = world.cell_named("Mycelial Exchange")
    assert row["status"] == "rising" and len(json.loads(row["founders"])) == 3
    assert any("Carried" in str(p) for p in posts)


def test_rejected_motion_leaves_the_map_alone(world):
    result, _ = sit(world, scripted(MOTION, ["nay", "nay", "aye"]))
    assert result["outcome"] == "rejected" and result["cell"] is None
    assert world.cell_named("Mycelial Exchange") is None
    assert world.proposals()[0]["outcome"] == "rejected"


def test_vote_needs_a_majority_of_the_room():
    assert Council.carried(3, 4) and not Council.carried(2, 3) and not Council.carried(3, 7)


def test_duplicate_names_and_purposes_are_refused(world):
    same_name = {**MOTION, "name": "journals"}
    same_job = {**MOTION, "purpose": "the daily record where synths write up what they explored"}
    for bad in (same_name, same_job):
        result, _ = sit(world, scripted(bad, ["aye"] * 3))
        assert result is None
    assert alike("a bar where synths unwind and argue", "a bar for synths to argue and unwind")


def test_one_motion_per_evening_and_rising_cells_finish_next_day(world):
    sit(world, scripted(MOTION, ["aye"] * 3))
    assert sit(world, scripted(MOTION, ["aye"] * 3))[0] is None
    assert world.settle("2026-01-01") == []
    assert world.settle("2026-01-02") == ["Mycelial Exchange"]
    assert world.cell_named("Mycelial Exchange")["status"] == "built"


def test_a_failing_model_voids_the_motion(world):
    def broken(model, messages, schema=None, options=None):
        raise RuntimeError("gpu on fire")

    assert sit(world, broken)[0] is None


def test_founding_cells_are_added_to_an_older_map(tmp_path):
    store = CafeStore(tmp_path / "old.db", tmp_path / "logs")
    first = World(store)
    store.conn.execute(
        "UPDATE world_cells SET status='wild', name=NULL, kind=NULL, purpose=NULL, blurb=NULL "
        "WHERE name='Incubator'"
    )
    store.conn.commit()
    assert first.cell_named("Incubator") is None
    again = World(store)
    assert again.cell_named("Incubator")["founded"] == "origin"
    assert len([c for c in again.settled() if c["name"] == "Incubator"]) == 1
    store.close()
