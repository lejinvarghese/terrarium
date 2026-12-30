"""The run that takes every synth through the night."""

import json
import os
from datetime import datetime, timedelta

import pytest

from src.landscapes.undergrowth.sleep import nightly, registry, run, serve
from src.landscapes.undergrowth.sleep.base import BASES, DEFAULT_BASE
from src.landscapes.undergrowth.sleep.evaluate import asked


def test_the_night_ends_the_next_morning():
    late, early = datetime(2026, 12, 30, 23, 0), datetime(2026, 12, 31, 1, 0)
    assert nightly.morning_after(late, "05:30") == datetime(2026, 12, 31, 5, 30)
    assert nightly.morning_after(early, "05:30") == datetime(2026, 12, 31, 5, 30)


def test_who_waited_longest_goes_first_and_no_one_starts_too_late(monkeypatch):
    slept, took = {"A001": "2026-12-30", "A002": "", "A003": "2026-12-29"}, []
    monkeypatch.setattr(nightly, "last_slept", slept.get)
    monkeypatch.setattr(nightly, "needs", lambda a: (25, timedelta(hours=9 if a == "A003" else 1)))
    monkeypatch.setattr(nightly, "put_to_bed", lambda a, *_: took.append(a) or "slept")
    out = nightly.sleep_all(list(slept), datetime.now() + timedelta(hours=6))
    assert took == ["A002", "A001"] and out["A003"] == "left for tomorrow"


def test_a_night_still_going_in_the_morning_is_stopped(monkeypatch, tmp_path):
    monkeypatch.setattr(nightly, "SLEEP_DIR", tmp_path)
    sleeper = tmp_path / "python"
    sleeper.write_text("#!/bin/sh\nsleep 60\n")
    sleeper.chmod(0o755)
    monkeypatch.setattr(nightly.sys, "executable", str(sleeper))
    assert nightly.put_to_bed("A005", 25, datetime.now()) == "stopped by the morning"


def test_synths_are_asleep_only_while_one_trains(tmp_path):
    note = tmp_path / "asleep"
    assert not registry.asleep(note)
    with registry.sleeping(note):
        assert registry.asleep(note)
    assert not registry.asleep(note)
    note.write_text("999999999")  # left by a run that died
    assert not registry.asleep(note)


@pytest.mark.parametrize(
    ("days", "tests", "found"), [(1, asked("A005"), 1), (9, asked("A005"), 0), (1, {}, 0)]
)
def test_plain_scores_are_used_for_a_week_while_the_tests_are_the_same(
    monkeypatch, tmp_path, days, tests, found
):
    monkeypatch.setattr(run, "SLEEP_DIR", tmp_path)
    day = (datetime.now() - timedelta(days=days)).date().isoformat()
    folder = tmp_path / "A005" / f"{day}-{DEFAULT_BASE}"
    folder.mkdir(parents=True)
    scored = {"day": day, "eval": {"tests": tests}, "quiz": {}}
    (folder / "scored.json").write_text(json.dumps(scored))
    assert bool(run._plain_before("A005", BASES[DEFAULT_BASE])) == bool(found)


def test_a_night_goes_on_from_the_lora_in_use(monkeypatch, tmp_path):
    monkeypatch.setattr(run, "SLEEP_DIR", tmp_path)
    entry = {"A005": {"night": "2026-12-29", "tag": "t", "base": DEFAULT_BASE}}
    monkeypatch.setattr(run.registry, "load", lambda: entry)
    assert run._start("A005", BASES[DEFAULT_BASE]) is None  # its weights are gone
    folder = tmp_path / "A005" / f"2026-12-29-{DEFAULT_BASE}"
    (folder / "adapter").mkdir(parents=True)
    assert run._start("A005", BASES[DEFAULT_BASE]) == folder
    assert run._start("A001", BASES[DEFAULT_BASE]) is None


def test_a_dropped_night_keeps_its_scores(monkeypatch, tmp_path):
    monkeypatch.setattr(serve, "SLEEP_DIR", tmp_path)
    folder = tmp_path / "A005" / "2026-12-20-2-qwen2.5-3b"
    (folder / "adapter").mkdir(parents=True)
    (folder / "eval.json").write_text("{}")
    (folder / "adapter.gguf").write_text("weights")
    serve._drop_weights("A005", "synth-a005:qwen2.5-3b-2026-12-20-2")
    assert os.listdir(folder) == ["eval.json"]


@pytest.mark.parametrize(("plain", "tested"), [(None, 3), ({"score": 0.7}, 2)])
def test_the_new_and_the_last_lora_are_tested_every_night(monkeypatch, plain, tested):
    asked = []
    monkeypatch.setattr(run, "scenarios", lambda a: [])
    monkeypatch.setattr(run, "_previous", lambda *a: "old")
    monkeypatch.setattr(run, "evaluate", lambda m, c: asked.append(m) or {"score": 0.7})
    monkeypatch.setattr(run, "rehearse", lambda *a: {})
    assert set(run._scores("A005", BASES[DEFAULT_BASE], "new", plain)) == {"plain", "lora", "last"}
    assert len(asked) == tested and {"new", "old"} <= set(asked)
