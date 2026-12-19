"""The activity ledger and what /status makes of it."""

import json
from datetime import datetime, timedelta

from src.core import activity
from src.engine import scheduler
from src.portals.discord import status


def test_latest_entry_per_agent_wins(tmp_path, monkeypatch):
    log = tmp_path / "a.jsonl"
    monkeypatch.setattr(activity, "LOG", log)
    activity.record("Anya", "first", datetime.now() - timedelta(hours=2))
    activity.record("anya", "second", datetime.now() - timedelta(hours=1))
    activity.record("nyx", "once")
    activity.record(None, "nobody")
    seen = activity.last_seen(log)
    assert seen["anya"]["what"] == "second" and set(seen) == {"anya", "nyx"}


def test_a_scheduled_task_knows_which_agent_it_runs_as():
    cmd = "uv run python -m src.engine.build_prompt anya | claude -p 'x'"
    assert scheduler._agent_of(cmd) == "anya"
    assert scheduler._agent_of("echo hi") is None


def test_status_shows_whichever_source_saw_the_agent_last(tmp_path, monkeypatch):
    old = (datetime.now() - timedelta(days=100)).astimezone().isoformat()
    monkeypatch.setattr(
        status.memory_store,
        "get_all",
        lambda **_: [
            {"agent_id": "anya", "memory": "an old note", "created_at": old},
            {"agent_id": "test-agent", "memory": "not a real agent", "created_at": old},
        ],
    )
    ledger = tmp_path / "a.jsonl"
    monkeypatch.setattr(activity, "LOG", ledger)
    activity.record("anya", "ran a session")
    monkeypatch.setattr(status, "RUN_LOG", tmp_path / "runs.jsonl")

    text = status.agent_activity(["anya", "casper"])
    assert "ran a session" in text and "an old note" not in text
    assert "test-agent" not in text
    assert "casper" in text.lower() and "no activity on record" in text


def test_a_failed_scheduled_run_is_reported_as_failed(tmp_path, monkeypatch):
    runs = tmp_path / "runs.jsonl"
    monkeypatch.setattr(status, "RUN_LOG", runs)
    monkeypatch.setattr(activity, "LOG", tmp_path / "none.jsonl")
    monkeypatch.setattr(status.memory_store, "get_all", lambda **_: [])
    runs.write_text(
        json.dumps(
            {
                "task": "Evening",
                "agent": "anya",
                "at": datetime.now().isoformat(timespec="seconds"),
                "ok": False,
            }
        )
        + "\n"
    )
    assert "failed: Evening" in status.agent_activity(["anya"])
