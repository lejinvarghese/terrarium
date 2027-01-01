"""What a synth learns from: calls in proper form, nothing that failed, no promises to act."""

import json
import random
from collections import Counter

import httpx
import pytest

from src.landscapes.undergrowth.cafe_store import CafeStore
from src.landscapes.undergrowth.sleep.base import BASES, DEFAULT_BASE
from src.landscapes.undergrowth.sleep.clean import (
    CALL_START,
    clean_args,
    clean_journal,
    clean_say,
    clean_steps,
    prose_calls,
)
from src.landscapes.undergrowth.sleep.dataset import (
    OLDER_AT_LEAST,
    Builder,
    _act,
    _already_done,
    _call,
    _more_of_the_rare,
    build,
    key,
    practice,
    slips,
    snapshot,
)
from src.landscapes.undergrowth.sleep.facts import (
    ASK_PLACE,
    ASK_SYNTH,
    ASK_WORLD,
    PASSAGES,
    Facts,
)
from src.landscapes.undergrowth.sleep.journey import CHUNK_CHARS, PRIVATE, pieces
from src.landscapes.undergrowth.sleep.quiz import questions
from src.landscapes.undergrowth.sleep.render import render
from src.landscapes.undergrowth.store import Store
from src.landscapes.undergrowth.tools import REPEATED, Toolbox
from src.landscapes.undergrowth.world import World

NOTE = "HMAC keeps drone swarms honest about who is speaking, which felt like your territory."


def tool(name, args, result="ok"):
    return {"kind": "tool", "tool_name": name, "tool_args": json.dumps(args), "tool_result": result}


def thought(text):
    return {"kind": "thought", "content": text}


@pytest.mark.parametrize("to", ["Aria (A002)", "aria", "A002"])
def test_recipients_become_plain_names(to):
    assert clean_args("A005", "write_message", {"to": to, "content": NOTE}) == (
        "write_message",
        {"to": "Aria", "content": NOTE},
    )


def test_a_note_to_every_other_synth_is_a_note_to_all():
    everyone = "A001, A002, A003, A004, A006, A007"
    name, args = clean_args("A005", "write_message", {"to": everyone, "content": NOTE})
    assert args["to"] == "all"
    assert clean_args("A005", "write_message", {"to": "A001, A002", "content": NOTE}) is None


@pytest.mark.parametrize("to", ["main", "Quarks (cafe)", "Aria (A004)", "danielle", "A005"])
def test_notes_to_nobody_or_oneself_are_not_learned(to):
    assert clean_args("A005", "write_message", {"to": to, "content": NOTE}) is None


def test_an_old_telegram_share_becomes_a_discord_one():
    args = {"text": NOTE, "to_user": "someone"}
    assert clean_args("A005", "send_telegram_message", args) == ("share_to_discord", {"text": NOTE})


def test_a_call_typed_as_prose_is_recovered():
    text = f'Sharing:\n```\nwrite_message("Atlas (A001)", "{NOTE}")\n```\nDone.'
    assert prose_calls("A005", text) == [("write_message", {"to": "Atlas", "content": NOTE})]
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
    assert turns[-1]["fixed"] and turns[-1]["result"] == "Message left for Atlas."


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


def test_each_turn_is_an_example_and_words_stay_with_their_call(lived):
    with snapshot(lived) as store:
        b = Builder(store, "A005", random.Random(0))
        b.explorations()
    assert [e["source"] for e in b.examples] == ["call:web_search", "moved on", "call:web_fetch"]
    assert [m["role"] for m in b.examples[-1]["messages"]] == [
        *("system", "user", "assistant", "tool"),
    ]
    target = b.examples[-1]["target"]
    assert target["content"].startswith("The Scytale is a rod") and target["tool_calls"]


def test_words_whose_call_failed_are_not_an_example_of_stopping():
    said = "The Scytale is a rod with a leather strip. " * 3
    step = {"kind": "tool", "tool_name": "web_search", "tool_args": '{"query": "x"}'}
    failed = {**step, "tool_result": "web_search failed: timed out"}
    turns = clean_steps("A005", [{"kind": "thought", "content": said}, failed])
    assert turns == [{"say": said.strip(), "cut": True}]


def test_the_same_find_told_to_a_second_synth_is_not_learned():
    def sent(to, content):
        args = json.dumps({"to": to, "content": content})
        result = f"Message left for {to}."
        return {
            "kind": "tool",
            "tool_name": "write_message",
            "tool_args": args,
            "tool_result": result,
        }

    again = NOTE.rstrip(".") + ", as it happens."
    assert len(clean_steps("A005", [sent("A001", NOTE), sent("A002", again)])) == 1


def test_a_promise_is_kept_when_the_call_was_made():
    step = {"kind": "tool", "tool_name": "web_search", "tool_args": '{"query": "moss"}'}
    done = {**step, "tool_result": "1. Moss https://a.example"}
    turns = clean_steps("A005", [{"kind": "thought", "content": "Let me search for moss."}, done])
    assert turns[0]["lead"] == "Let me search for moss."


def test_rare_acts_are_practised_more_and_nothing_is_taken_out():
    def act(name, n):
        call = {"tool_calls": [{"function": {"name": name, "arguments": {}}}]}
        return [{"source": f"call:{name}", "split": "train", "target": call} for _ in range(n)]

    extra = Counter(_act(e) for e in _more_of_the_rare(act("web_search", 80) + act("visit", 6)))
    assert extra == {"visit": 6}  # two of each, which is as far as it goes
    assert not _more_of_the_rare(act("web_search", 8) + act("visit", 6))


def test_a_call_made_again_on_a_walk_is_not_practised():
    before = [_call("read_message", {}), {"role": "tool", "content": "No new messages."}]
    assert _already_done(_call("read_message", {}, "Any news?"), before)
    assert not _already_done(_call("visit", {"place": "home"}), before)


def test_more_talk_is_never_the_answer_to_a_nudge(lived):
    with snapshot(lived) as store:
        b = Builder(store, "A005", random.Random(0))
        history = [{"role": "user", "content": "go"}]
        first, second = {"say": "Rods and strips."}, {"say": "Sparta used them."}
        b._turn("ep", history, {}, first)
        b._turn("ep", history, first, second)
    assert [e["target"]["content"] for e in b.examples] == ["Rods and strips."]
    assert history[1:] == [
        {"role": "assistant", "content": "Rods and strips.\n\nSparta used them."}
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


class FakeOllama:
    """Renders like the real thing, in a format of its own."""

    def post(self, _url, json):
        text = "".join(
            f"<|im_start|>{m['role']}\n{m['content']}{m.get('tool_calls', '')}<|im_end|>\n"
            for m in json["messages"]
        )
        return httpx.Response(
            200,
            json={"_debug_info": {"rendered_template": text.removesuffix("<|im_end|>\n")}},
            request=httpx.Request("POST", "http://x"),
        )


def test_a_whole_exploration_is_learned_with_its_calls_corrected(tmp_path):
    store = Store(tmp_path / "s.db", tmp_path / "logs")
    ep = store.start_episode("A005", "Aero", "Explore swarms", "2026-12-20")
    found = "1. A page\n https://a.example/two"
    store.log_step(ep, "A005", 0, "tool", None, "web_search", '{"query": "swarms"}', found)
    note = json.dumps({"to": "Aria (A002)", "content": NOTE})
    store.log_step(ep, "A005", 1, "tool", None, "write_message", note, "Message left")
    store.log_step(
        ep,
        "A005",
        2,
        "thought",
        'write_message("Aris (A003)", "Lichens can live for centuries on bare rock, growing a millimetre a year.")',
    )
    store.end_episode(ep, 3, 2, "short")
    store.close()
    with snapshot(tmp_path / "s.db") as copy:
        b = Builder(copy, "A005", random.Random(0))
        b.explorations()
    calls = [c["function"] for m in b.days[0]["transcript"] for c in m.get("tool_calls", [])]
    assert [c["name"] for c in calls] == ["web_search", "write_message", "write_message"]
    assert [c["arguments"].get("to") for c in calls] == [None, "Aria", "Aris"]
    rows = render(FakeOllama(), BASES[DEFAULT_BASE], b.days[0])
    text = "".join(r["completion"] for r in rows)
    assert all(r["prompt"] == "" for r in rows) and "Explore swarms" in text
    assert text.count("tool_calls") == 0 and not CALL_START.search(text)
    assert text.startswith("<|im_start|>user") and text.endswith("<|im_end|>")


def test_secrets_are_taken_out_and_dates_and_links_are_not():
    kept = "2026-12-20 https://a.example/2609.17926v2 A005"
    assert PRIVATE.sub("[private]", kept) == kept
    typed = "write to me@home.example or 416 555 0199 22, password: hunter2"
    assert PRIVATE.sub("X", typed) == "write to X or X, X"


def test_long_memories_break_into_pieces_and_only_the_last_one_ends():
    parts = pieces("\n".join(["a line of memory " * 10] * 60))
    assert len(parts) > 2 and [p["ends"] for p in parts] == [False] * (len(parts) - 1) + [True]
    assert max(len(p["text"]) for p in parts) <= CHUNK_CHARS + 1


def test_a_memory_is_rendered_as_plain_text_without_the_chat_format():
    base = BASES[DEFAULT_BASE]
    assert render(None, base, {"text": "I walked home.", "ends": True}) == [
        {"prompt": "", "completion": "I walked home." + base.doc_end}
    ]


def test_a_repeated_call_is_followed_by_what_the_synth_really_did_next(tmp_path):
    store = CafeStore(tmp_path / "s.db", tmp_path / "logs")
    ep = store.start_episode("A005", "Aero", "Explore swarms", "2026-12-20")
    store.log_step(ep, "A005", 0, "tool", None, "web_search", '{"query": "swarms"}', "1. A page")
    store.log_step(ep, "A005", 1, "tool", None, "web_search", '{"query": "bees"}', "1. Bees")
    store.end_episode(ep, 2, 2, "short")
    b = Builder(store, "A005", random.Random(0))
    b.explorations()
    (moved,) = (e for e in b.examples if e["source"] == "moved on")
    assert moved["messages"][-1]["content"] == REPEATED["web_search"]
    assert moved["target"]["tool_calls"][0]["function"]["arguments"] == {"query": "bees"}
    assert len(b.days[0]["transcript"]) == 6  # the made-up repeat is not a memory
    store.close()


def test_facts_are_told_many_ways_and_never_in_the_words_of_the_quiz(tmp_path):
    store = Store(tmp_path / "s.db", tmp_path / "logs")
    World(store)
    facts = Facts(store, "A005", random.Random(0))
    passages = facts.passages(PASSAGES)
    assert len(set(passages)) == PASSAGES
    assert all("Quarks" in p and "historian" in p for p in passages)
    names = ["Atlas", "Quarks", "Intercom"]
    taught = {q.format(name=n) for q in (*ASK_PLACE, *ASK_SYNTH) for n in names}
    taught |= {q for asked in ASK_WORLD for q in asked}
    assert not taught & {q["ask"] for q in questions(store, "A005")}
    store.close()


def _pool(days: int) -> list[dict]:
    call = {"tool_calls": [{"function": {"name": "web_search", "arguments": {}}}]}
    e = {"synth": "A005", "source": "call:web_search", "split": "train", "target": call}
    return [{**e, "group": f"ep{d}", "n": n} for d in range(days) for n in range(10)]


def test_a_later_night_learns_all_that_is_new_and_a_few_older_things():
    lived = {key(e) for e in _pool(99)}
    first = practice(_pool(100), random.Random(1), lived)
    second = practice(_pool(100), random.Random(2), lived)
    assert len(first) == 10 + OLDER_AT_LEAST and sum(e["group"] == "ep99" for e in first) == 10
    assert {(e["group"], e["n"]) for e in first} != {(e["group"], e["n"]) for e in second}
    assert len(practice(_pool(100), random.Random(1))) == 1000


def test_a_busy_day_is_never_cut_short():
    assert sum(e["group"] != "ep0" for e in practice(_pool(80), random.Random(1), {"A005ep0"})) == (
        sum(e["group"] != "ep0" for e in _pool(80))
    )


def test_borrowed_and_retold_examples_are_not_news():
    old = [{**e, "shared": True} for e in _pool(50)]
    chosen = practice(old + _pool(1), random.Random(1), set())
    assert len(chosen) == 10 + OLDER_AT_LEAST and sum(not e.get("shared") for e in chosen) == 10


def _lived_store(tmp_path):
    store = Store(tmp_path / "p.db", tmp_path / "logs")
    for day, text in (
        ("2026-12-01", "Learned how cephalopods think with their arms on their own."),
        ("2026-12-02", "Read about sourdough fermentation and their wild yeasts."),
        ("2026-12-03", "Studied lighthouse lenses and the Fresnel engineering."),
    ):
        store.set_journal("A001", day, text)
    return store


def test_moments_for_looking_back_come_from_what_a_synth_lived(tmp_path):
    from src.landscapes.undergrowth.practice import PRACTICE

    store = _lived_store(tmp_path)
    moments = PRACTICE["fetch_memory"](store, "A001")
    assert len(moments) == 3 and len({m.call["about"] for m in moments}) == 3
    assert all(m.call["about"] in m.ask for m in moments)
    assert all(Toolbox(store, "A001", "Atlas").call("fetch_memory", m.call) for m in moments)
    assert not any(
        "Nothing" in Toolbox(store, "A001", "Atlas").call("fetch_memory", m.call) for m in moments
    )
    store.close()


def test_every_tool_that_makes_moments_is_practised_and_tested_with_no_list_to_edit(
    tmp_path, monkeypatch
):
    from src.landscapes.undergrowth import practice, tools
    from src.landscapes.undergrowth.practice import Moment

    sky = {
        "type": "function",
        "function": {
            "name": "check_weather",
            "description": "Look at the sky.",
            "parameters": {"type": "object", "properties": {"where": {"type": "string"}}},
        },
    }
    monkeypatch.setattr(tools, "TOOL_SCHEMAS", [*tools.TOOL_SCHEMAS, sky])
    monkeypatch.setitem(
        practice.PRACTICE,
        "check_weather",
        lambda store, agent: [
            Moment(f"sky{i}", f"What is it like out, number {i}?", {"where": "here"})
            for i in range(5)
        ],
    )
    store = _lived_store(tmp_path)
    b = Builder(store, "A001", random.Random(0))
    b.practised()
    made = Counter(e["source"] for e in b.examples)
    assert made["practice:check_weather"] == 5 and made["practice:fetch_memory"] == 3
    weather = next(e for e in b.examples if e["source"] == "practice:check_weather")
    assert "check_weather(where)" in weather["messages"][0]["content"]
    assert _act(weather) == "check_weather"
    store.close()


def test_calls_borrowed_from_the_others_cover_any_tool_they_have_used(tmp_path, monkeypatch):
    from src.landscapes.undergrowth.sleep import dataset

    def lived(store, agent, rng):
        return [
            {"source": "call:check_weather", "group": f"ep{i}", "messages": [1, 2, 3, 4]}
            for i in range(30)
        ]

    monkeypatch.setattr(dataset, "_explored_by", lived)
    monkeypatch.setattr(dataset, "slips", lambda store, agent: [])
    shared = dataset.shared_calls(None, "A001", random.Random(0))
    assert len(shared) == dataset.SHARED_CALLS and all(e["shared"] for e in shared)


def test_a_small_kind_of_example_is_practised_whole_every_night_and_never_sampled_away():
    walk = {"source": "walk:visit", "split": "train", "group": "w", "target": {}}
    walks = [{**walk, "n": i, "group": f"w{i}"} for i in range(12)]
    lived = {key(e) for e in _pool(99)}
    tonight = practice(_pool(100) + walks, random.Random(1), lived)
    assert sum(e["source"] == "walk:visit" for e in tonight) == 12
    assert len(tonight) == 10 + OLDER_AT_LEAST + 12
