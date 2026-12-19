"""Agents read back what people told them."""

from src.landscapes.undergrowth.incubator import conversations as conv
from src.landscapes.undergrowth.incubator.explore import _build_kickoff


def _turn(who, said, when="2026-12-19T10:00:00-05:00"):
    return {
        "memory": f"[#general] {who} said: {said}\nAria replied: ok",
        "created_at": when,
    }


def test_feedback_is_found_and_trimmed_to_what_the_person_said(monkeypatch):
    monkeypatch.setattr(
        conv.memory_store, "search", lambda *a, **k: [_turn("Lejin", "keep journals short")]
    )
    monkeypatch.setattr(conv.memory_store, "get_all", lambda **k: [])
    assert conv.told_recently("aria", query="journal") == ["Dec 19, Lejin: keep journals short"]


def test_the_latest_turns_come_back_even_without_a_matching_query(monkeypatch):
    monkeypatch.setattr(
        conv.memory_store, "get_all", lambda **k: [_turn("Lejin", "a"), _turn("Lejin", "b")]
    )
    assert len(conv.told_recently("aria")) == 2


def test_things_that_are_not_conversation_turns_are_ignored(monkeypatch):
    stray = {"memory": "@nyx FROM sage [note]: hello", "created_at": "2026-12-19T10:00:00-05:00"}
    monkeypatch.setattr(conv.memory_store, "get_all", lambda **k: [stray, _turn("L", "real")])
    assert conv.told_recently("aria") == ["Dec 19, L: real"]


def test_an_unreachable_memory_store_costs_nothing(monkeypatch):
    def down(*a, **k):
        raise ConnectionError("qdrant down")

    monkeypatch.setattr(conv.memory_store, "get_all", down)
    assert conv.told_recently("aria", query="x") == []
    assert conv.as_background([]) == ""


def test_exploration_is_told_what_people_said():
    kickoff = _build_kickoff("explore", None, [], None, ["Dec 19, Lejin: shorter journals"])
    assert "Things people have told you" in kickoff and "shorter journals" in kickoff
    assert "Things people have told you" not in _build_kickoff("explore", None, [])
