"""Walking the map: visits, what a place shows, meetings, and dormancy. No GPU, no network."""

import pytest

from src.landscapes.undergrowth import wander
from src.landscapes.undergrowth.store import Store
from src.landscapes.undergrowth.tools import Toolbox
from src.landscapes.undergrowth.visits import HOME, Visits
from src.landscapes.undergrowth.wander import Walk
from src.landscapes.undergrowth.world import World

DAY = "2026-12-28"
BUILT = {
    "q": -1,
    "r": 1,
    "name": "FungalBridge",
    "kind": "garden",
    "purpose": "a bridge of living threads",
    "blurb": "Roots knit across a dark stream.",
}


@pytest.fixture
def parts(tmp_path):
    store = Store(tmp_path / "w.db", tmp_path / "logs")
    world = World(store)
    store.conn.execute(
        "UPDATE world_cells SET status='built', name=?, kind=?, purpose=?, blurb=?, "
        "founders='[\"A001\"]', founded='2026-12-01' WHERE q=? AND r=?",
        (BUILT["name"], BUILT["kind"], BUILT["purpose"], BUILT["blurb"], BUILT["q"], BUILT["r"]),
    )
    store.conn.commit()
    yield store, world, Visits(store.conn)
    store.close()


def walk_for(parts, agent="A001", day=DAY):
    store, world, visits = parts
    return Walk(store, world, visits, agent, day)


def test_a_visit_shows_the_cell_and_its_founders(parts):
    out = walk_for(parts).go("fungalbridge")
    assert "FungalBridge" in out and "living threads" in out
    assert "Built by Atlas" in out
    assert "tend an idea" in out.lower()  # the nudge for a garden


def test_operational_cells_cannot_be_visited(parts):
    out = walk_for(parts).go("Incubator")
    assert "no place called" in out and "Incubator" not in out.split("go to:")[1]


def test_home_shows_what_the_synth_really_kept(parts):
    store, _, _ = parts
    store.set_journal("A001", "2026-12-20", "I traced how moss stores rainwater.")
    store.add_find("A001", "Atlas", "Moss holds twenty times its weight in water.")
    out = walk_for(parts).go("home")
    assert "traced how moss stores rainwater" in out
    assert "twenty times its weight" in out


def test_the_journals_read_back_a_real_page(parts):
    store, _, _ = parts
    store.set_journal("A001", "2026-12-10", "An old page about tide pools.")
    store.set_journal("A001", "2026-12-11", "Newer page.")
    store.set_journal("A001", "2026-12-12", "Newest page.")
    out = walk_for(parts).go("Journals")
    assert "tide pools" in out


def test_a_trace_is_kept_in_the_guestbook_for_the_next_visitor(parts):
    store, world, visits = parts
    first = walk_for(parts, "A001")
    first.go("FungalBridge")
    first.trace("The third root from the left hums when you listen.")
    first.finish("I listened to the roots.")
    second = walk_for(parts, "A002")
    out = second.go("FungalBridge")
    assert "third root from the left hums" in out
    assert "Atlas" in out and "Here now: Atlas" in out
    assert visits.regulars("FungalBridge")[0]["agent_name"] == "Atlas"


def test_speech_in_a_cell_is_heard_by_later_arrivals_that_day(parts):
    first = walk_for(parts, "A001")
    first.go("FungalBridge")
    first.say("Does anyone know where this stream goes?")
    out = walk_for(parts, "A002").go("FungalBridge")
    assert "where this stream goes" in out


def test_staying_home_is_a_visit_too(parts):
    _, _, visits = parts
    walk = walk_for(parts)
    walk.finish("I stayed with my notes.")
    assert visits.last("A001")["place"] == HOME


def test_a_note_to_a_peer_shows_in_their_next_walk(parts):
    store, world, visits = parts
    store.write_message("A001", "Atlas", "A002", "Going to FungalBridge tomorrow, come along?")
    out = wander._kickoff(walk_for(parts, "A002"), store, visits)
    assert "come along" in out and "Atlas" in out


def test_the_walk_tools_ride_in_the_toolbox(parts):
    store, _, _ = parts
    walk = walk_for(parts)
    box = Toolbox(store, "A001", "Atlas", extra=walk)
    names = {s["function"]["name"] for s in box.schemas}
    assert {"visit", "speak", "write", "write_message", "web_search"} <= names
    assert "FungalBridge" in box.call("visit", {"place": "FungalBridge"})


def test_a_cell_nobody_visits_goes_dormant_after_thirty_days(parts):
    _, world, visits = parts
    cells = world.cells()
    assert visits.dormant(cells, "2026-12-20") == []  # 19 days
    assert [c["name"] for c in visits.dormant(cells, "2027-01-05")] == ["FungalBridge"]
    visits.record("2027-01-04", "A001", "Atlas", "FungalBridge", [], "back again")
    assert visits.dormant(cells, "2027-01-05") == []  # a visit wakes it
    assert all(c["name"] != "Quarks" for c in visits.dormant(cells, "2030-01-01"))  # founding


def test_two_synths_in_one_cell_make_a_meeting(parts):
    _, _, visits = parts
    visits.record(DAY, "A001", "Atlas", "FungalBridge", [], "r")
    visits.record(DAY, "A002", "Aria", "FungalBridge", ["Atlas"], "r")
    visits.record(DAY, "A003", "Aris", "Journals", [], "r")
    assert wander.meetings(visits, DAY) == {"FungalBridge": ["A001", "A002"]}


def test_a_person_can_join_a_meeting(parts, monkeypatch):
    _, _, visits = parts
    prompts_seen = []

    def fake_chat(**kwargs):
        prompts_seen.append(kwargs["messages"][-1]["content"])
        words = [
            "Welcome, glad you came.",
            "Roots hum under the bridge.",
            "Moss climbs the north rail.",
        ]
        return {"message": {"content": words[len(prompts_seen) % 3]}}

    monkeypatch.setattr(wander, "_chat", fake_chat)
    visits.add_words("a visitor", "What are you two building here?")
    lines = wander.gather(
        visits, DAY, "FungalBridge", ["A001", "A002"], "m", pace=0, turns=3, sleep=lambda s: None
    )
    assert any("What are you two building here?" in p for p in prompts_seen)
    assert any("who is not a synth" in p for p in prompts_seen)
    scene = visits.scene("FungalBridge", DAY)
    assert [s["kind"] for s in scene].count("visitor") == 1
    assert len(lines) >= 3
    assert visits.unposted() and all(s["kind"] != "visitor" for s in visits.unposted())
    assert visits.take_words() == []  # heard once


def test_a_whole_walk_files_the_visit_and_the_reflection(parts, monkeypatch):
    store, world, visits = parts

    def fake_turn(history, toolbox, model, rec):
        toolbox.call("visit", {"place": "FungalBridge"})
        toolbox.call("write", {"text": "Moss on the north rail."})
        return False

    monkeypatch.setattr(wander, "_turn", fake_turn)
    monkeypatch.setattr(
        wander, "_chat", lambda **k: {"message": {"content": "I noticed the moss."}}
    )
    result = wander.run_walk("A001", store, world, visits, DAY, steps=2)
    assert result["stops"] == ["FungalBridge"]
    saved = visits.last("A001")
    assert (
        saved["reflection"] == "I noticed the moss." and saved["trace"] == "Moss on the north rail."
    )
    kinds = [s["kind"] for s in visits.scene("FungalBridge", DAY)]
    assert kinds[0] == "arrive" and "reflect" in kinds
