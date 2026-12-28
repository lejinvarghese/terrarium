"""What a synth learns from: calls in proper form, nothing that failed, no promises to act."""

import json
import random

import pytest

from src.landscapes.undergrowth.sleep.clean import (
    clean_args,
    clean_journal,
    clean_say,
    clean_steps,
    prose_calls,
)
from src.landscapes.undergrowth.sleep.dataset import Builder, build, slips, snapshot
from src.landscapes.undergrowth.store import Store

NOTE = "HMAC keeps drone swarms honest about who is speaking, which felt like your territory."


def tool(name, args, result="ok"):
    return {"kind": "tool", "tool_name": name, "tool_args": json.dumps(args), "tool_result": result}


def thought(text):
    return {"kind": "thought", "content": text}


@pytest.mark.parametrize("to", ["Aria (A002)", "aria", "A002"])
def test_recipients_become_plain_ids(to):
    assert clean_args("A005", "write_message", {"to": to, "content": NOTE}) == (
        "write_message",
        {"to": "A002", "content": NOTE},
    )


@pytest.mark.parametrize("to", ["main", "Quarks (cafe)", "Aria (A004)", "danielle", "A005"])
def test_notes_to_nobody_or_oneself_are_not_learned(to):
    assert clean_args("A005", "write_message", {"to": to, "content": NOTE}) is None


def test_an_old_telegram_share_becomes_a_discord_one():
    args = {"text": NOTE, "to_user": "someone"}
    assert clean_args("A005", "send_telegram_message", args) == ("share_to_discord", {"text": NOTE})


def test_a_call_typed_as_prose_is_recovered():
    text = f'Sharing:\n```\nwrite_message("Atlas (A001)", "{NOTE}")\n```\nDone.'
    assert prose_calls("A005", text) == [("write_message", {"to": "A001", "content": NOTE})]
    assert prose_calls("A005", 'I used write_message("A001", unfinished') == []


def test_remarks_lose_promises_and_tool_talk_and_failures():
    fact = "The Atbash cipher simply reverses the alphabet, which makes it its own inverse key."
    assert clean_say(f"{fact} I'll share this with Aria next.") == fact
    assert clean_say(f"{fact} The article returned a 403 Forbidden error.") is None
    assert clean_say("Let me search for more on this topic right away.") is None


def test_a_journal_loses_its_title_and_the_message_pasted_below():
    entry = (
        "Today I read about the Scytale, a rod and a strip of leather. It surprised me how "
        "physical early secrecy was. Tomorrow I want to follow it into Sparta."
    )
    assert clean_journal(f"### Journal Entry:\n\n{entry}\n\n**Message:**\n\nHi Aria") == entry


def test_failures_guessed_urls_and_repeats_are_dropped():
    steps = [
        tool("web_search", {"query": "scytale"}, "1. A page\n https://a.example/one"),
        tool("web_search", {"query": "scytale"}, "1. A page\n https://a.example/one"),
        tool("web_fetch", {"url": "https://a.example/one"}, "Fetched https://a.example/one: hi"),
        tool("web_fetch", {"url": "https://guessed.example"}, "Fetched https://guessed.example: x"),
        tool("web_search", {"query": "x"}, "web_search failed for 'x': timed out"),
        thought(f'I will now call write_message("A001", "{NOTE}")'),
    ]
    turns = clean_steps("A005", steps)
    assert [t["call"] for t in turns] == ["web_search", "web_fetch", "write_message"]
    assert turns[-1]["fixed"] and turns[-1]["result"] == "Message left for A001."


@pytest.fixture
def lived(tmp_path):
    path = tmp_path / "s.db"
    store = Store(path, tmp_path / "logs")
    for agent, name in (("A005", "Aero"), ("A001", "Atlas")):
        ep = store.start_episode(agent, name, "Explore ciphers", "2026-12-20")
        found = "1. A page\n https://a.example/one"
        store.log_step(ep, agent, 0, "tool", None, "web_search", '{"query": "scytale"}', found)
        store.log_step(ep, agent, 1, "thought", "The Scytale is a rod with a leather strip. " * 2)
        page = "Fetched https://a.example/one: Sparta"
        url = '{"url": "https://a.example/one"}'
        store.log_step(ep, agent, 2, "tool", None, "web_fetch", url, page)
        store.end_episode(ep, 4, 2, "short")
    store.close()
    return path


def test_each_turn_is_an_example_and_a_nudge_follows_every_remark(lived):
    with snapshot(lived) as store:
        b = Builder(store, "A005", random.Random(0))
        b.explorations()
    assert [e["source"] for e in b.examples] == ["call:web_search", "say", "call:web_fetch"]
    assert [m["role"] for m in b.examples[-1]["messages"]] == [
        *("system", "user", "assistant", "tool", "assistant", "user"),
    ]


def test_building_leaves_the_live_database_untouched(lived):
    before = lived.read_bytes()
    examples = build("A005", db_path=lived)
    assert lived.read_bytes() == before
    assert any(e.get("shared") and e["synth"] == "A001" for e in examples)


def test_moments_a_synth_slipped_are_tested_on_and_not_trained_on(lived):
    store = Store(lived, lived.parent / "logs")
    ep = store.start_episode("A001", "Atlas", "Explore swarms", "2026-12-21")
    found = "1. A page\n https://a.example/two"
    store.log_step(ep, "A001", 0, "tool", None, "web_search", '{"query": "swarms"}', found)
    store.log_step(ep, "A001", 1, "thought", "Swarms agree without a leader, which is remarkable.")
    store.log_step(ep, "A001", 2, "thought", f'write_message("A003", "{NOTE}")')
    store.end_episode(ep, 3, 1, "short")
    store.close()
    with snapshot(lived) as copy:
        (slip,) = slips(copy, "A005")
    assert slip["id"] == ep
    assert [m["role"] for m in slip["before"]] == ["assistant", "tool", "assistant"]
    assert f"ep{ep}" not in {e["group"] for e in build("A005", db_path=lived)}
