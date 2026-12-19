"""Cafe engine tests: scripted model, temporary database, no GPU."""

import json
import random

import pytest

from src.landscapes.undergrowth.incubator.cafe import Cafe, pick_attendees
from src.landscapes.undergrowth.incubator.cafe_store import CafeStore
from src.landscapes.undergrowth.incubator.store import Store

IDS = [f"A00{i}" for i in range(1, 8)]


@pytest.fixture
def store(tmp_path):
    s = CafeStore(tmp_path / "t.db", tmp_path / "logs")
    yield s
    s.close()


class Script:
    """A stand-in model: unique lines, with the first speaker inviting someone."""

    def __init__(self):
        self.n = 0
        self.calls = 0

    def __call__(self, model, messages, schema=None, options=None):
        self.calls += 1
        if schema and "follow_up" in schema["properties"]:
            return json.dumps({"memory": "A good night.", "follow_up": "ambient radio"})
        if not schema:
            return "They traded stories about the day."
        self.n += 1
        say = " ".join(f"w{self.n}x{i}" for i in range(6))  # no overlap between lines
        move = {"say": say, "move": "stay"}
        if self.n == 2:
            move.update(move="invite", to="", topic="the weather")
            room = messages[-1]["content"].split("In the room: ")[1].split(".\n")[0].split(", ")
            move["with"] = next(n for n in room if f"You are {n}" not in messages[0]["content"])
        if "has invited you" in messages[-1]["content"]:
            move["move"] = "accept"
        return json.dumps(move)


def test_attendance_bounds():
    for seed in range(200):
        present, absent = pick_attendees(IDS, random.Random(seed), p_absent=0.9)
        assert len(absent) <= 2 and len(present) >= 3
        assert set(present) | set(absent) == set(IDS)


def test_attendance_can_be_full():
    present, absent = pick_attendees(IDS, random.Random(1), p_absent=0.0)
    assert present == IDS and absent == []


def test_evening_runs_and_is_idempotent(store):
    cafe = Cafe(store, chat=Script(), rng=random.Random(3), max_turns=16)
    result = cafe.run("2026-01-01")
    assert result["status"] == "done" and result["turns"] >= 10

    posts = store.posts(result["session_id"])
    assert [p["seq"] for p in posts] == list(range(1, len(posts) + 1))
    assert posts[0]["kind"] == "system" and "open" in posts[0]["content"]

    for agent in result["attendees"]:
        assert store.last_cafe_memory(agent)["attended"] == 1
    for agent in result["absentees"]:
        assert store.last_cafe_memory(agent)["attended"] == 0

    again = Cafe(store, chat=Script(), rng=random.Random(3)).run("2026-01-01")
    assert again["status"] == "already_done"


def test_follow_ups_reach_the_board(store):
    result = Cafe(store, chat=Script(), rng=random.Random(5), max_turns=12).run("2026-01-02")
    agent = result["attendees"][0]
    notes = Store(store.conn.execute("PRAGMA database_list").fetchone()[2]).read_messages(agent)
    assert any("ambient radio" in n["content"] for n in notes)


def test_side_table_opens_and_digests_back(store):
    cafe = Cafe(store, chat=Script(), rng=random.Random(11), max_turns=30)
    result = cafe.run("2026-01-03")
    tables = store.conn.execute("SELECT * FROM cafe_tables").fetchall()
    assert tables, "an accepted invitation should open a table"
    digests = [p for p in store.posts(result["session_id"]) if p["kind"] == "digest"]
    assert digests and all(p["table_id"] is None for p in digests)


def test_model_failures_end_the_evening_without_crashing(store):
    def broken(model, messages, schema=None):
        raise RuntimeError("model down")

    result = Cafe(store, chat=broken, rng=random.Random(2), max_turns=10).run("2026-01-04")
    assert result["status"] == "done" and result["turns"] == 0


def test_prompt_size_is_bounded(store):
    cafe = Cafe(store, chat=Script(), rng=random.Random(4), max_turns=40)
    result = cafe.run("2026-01-05")
    cafe._reset(result["session_id"], result["attendees"])
    size = len(json.dumps(cafe._turn_messages(result["attendees"][0], None)))
    assert size < 6000


def test_an_unaddressed_table_reply_still_answers_the_last_speaker_despite_bar_chatter(store):
    cafe = Cafe(store, chat=Script(), rng=random.Random(1), max_turns=4)
    sid = store.open_session("undergrowth", "2026-02-01", IDS[:4], [])
    cafe._reset(sid, IDS[:4])
    tid = store.open_table(sid, ["A001", "A002"], "x", 0)
    store.add_post(sid, "A001", "Atlas", "a line at the table", "say", tid, None)
    for i in range(8):  # the bar carries on while the table talks
        store.add_post(sid, "A003", "Aris", f"bar chatter {i}", "say", None, None)
    move = {"to": "", "say": "an answer", "move": "stay", "with": "", "topic": ""}
    assert cafe._addressee("A002", move, tid) == "Atlas"
