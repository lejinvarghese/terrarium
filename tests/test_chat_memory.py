"""Portal chats are remembered under the person who spoke."""

from src.core import activity
from src.portals.core import chat_memory


def _wire(monkeypatch, tmp_path, known=None):
    saved = []
    monkeypatch.setattr(activity, "LOG", tmp_path / "a.jsonl")
    monkeypatch.setattr(
        chat_memory.user_db, "get_user", lambda ident: known.get(ident) if known else None
    )
    monkeypatch.setattr(chat_memory.memory_store, "add_fact", lambda **kw: saved.append(kw) or kw)
    return saved


def test_a_known_person_is_remembered_with_both_sides_of_the_exchange(monkeypatch, tmp_path):
    saved = _wire(monkeypatch, tmp_path, {"12345": {"user_id": "u-lejin"}})
    chat_memory.remember_turn(
        "casper", "12345", "Lejin", "I moved to Toronto", "Noted!", "telegram"
    )
    (fact,) = saved
    assert fact["user_id"] == "u-lejin" and fact["agent_id"] == "casper"
    assert fact["category"] == "episodic"
    assert (
        "Lejin said: I moved to Toronto" in fact["data"]
        and "Casper replied: Noted!" in fact["data"]
    )
    assert activity.last_seen()["casper"]["what"] == "talked with Lejin"


def test_a_stranger_is_not_filed_under_anyone(monkeypatch, tmp_path):
    saved = _wire(monkeypatch, tmp_path, {})
    assert (
        chat_memory.remember_turn("nyx", "discord:999", "Guest", "hi", "hello", "#general") is None
    )
    assert saved == []


def test_an_agent_asking_another_agent_is_stored_without_a_person(monkeypatch, tmp_path):
    saved = _wire(monkeypatch, tmp_path, {})
    chat_memory.remember_turn("sage", None, "nyx", "thoughts?", "yes", "#general")
    assert saved[0]["user_id"] is None


def test_long_messages_are_trimmed(monkeypatch, tmp_path):
    saved = _wire(monkeypatch, tmp_path, {"1": {"user_id": "u"}})
    chat_memory.remember_turn("casper", "1", "L", "q" * 5000, "a" * 5000, "telegram")
    assert len(saved[0]["data"]) < 1600
