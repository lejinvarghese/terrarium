"""Waking up: which model a synth runs on, and what counts as a LoRA doing harm."""

import json

import pytest

from src.landscapes.undergrowth.config import MODEL_NAME
from src.landscapes.undergrowth.sleep import registry, run, serve
from src.landscapes.undergrowth.sleep.base import BASES, DEFAULT_BASE
from src.landscapes.undergrowth.sleep.evaluate import harm, judge
from src.landscapes.undergrowth.sleep.quiz import _choice, _telling, right, side_by_side
from src.landscapes.undergrowth.sleep.rehearse import PastWeb, _tally
from src.landscapes.undergrowth.store import Store

TAG = "synth-a005:x-2026-12-27"


def test_a_synth_wakes_on_its_own_model_and_the_rest_on_the_base(tmp_path):
    path = tmp_path / "r.json"
    assert registry.model_for("A005", path=path) == MODEL_NAME
    registry.attach("A005", "2026-12-27", TAG, DEFAULT_BASE, path)
    assert registry.model_for("A005", path=path) == TAG
    assert registry.model_for("A001", path=path) == MODEL_NAME
    assert registry.model_for("A005", asked="llama3.2:3b", path=path) == "llama3.2:3b"


@pytest.mark.parametrize(
    ("worse", "last_worse", "then"),
    [
        ([], ["tool calls"], [TAG]),
        (["tool calls"], [], []),
        (["tool calls"], ["going in circles"], ["plain"]),
    ],
)
def test_the_latest_night_is_used_unless_it_does_harm(
    monkeypatch, tmp_path, worse, last_worse, then
):
    done = []
    monkeypatch.setattr(run, "SLEEP_DIR", tmp_path)
    for name in ("ensure_base", "ensure_weights", "prune"):
        monkeypatch.setattr(run.serve, name, lambda *a: None)
    monkeypatch.setattr(run, "_gather", lambda *a: None)
    monkeypatch.setattr(run, "_train", lambda *a: {})
    monkeypatch.setattr(run.serve, "register", lambda *a: TAG)
    monkeypatch.setattr(run, "_test", lambda *a: (worse, last_worse))
    monkeypatch.setattr(run.registry, "attach", lambda *a: done.append(a[2]))
    monkeypatch.setattr(run.registry, "detach", lambda *a: done.append("plain"))
    monkeypatch.setattr(run.registry, "set_plain", lambda *a: None)
    run.night("A005", BASES[DEFAULT_BASE], None, 1, True, True, False)
    assert done == then


def test_a_synth_without_a_lora_runs_on_the_corrected_base(tmp_path):
    path = tmp_path / "r.json"
    registry.set_plain("synth-base:x", path)
    registry.attach("A005", "2026-12-27", TAG, DEFAULT_BASE, path)
    assert registry.model_for("A001", path=path) == "synth-base:x"
    assert registry.model_for("A005", path=path) == TAG
    registry.detach("A005", path)
    assert registry.model_for("A005", path=path) == "synth-base:x"


def test_a_lora_is_softened_and_the_trained_one_left_whole(tmp_path):
    trained, soft = tmp_path / "adapter", tmp_path / "soft"
    trained.mkdir(), soft.mkdir()
    (trained / "adapter_config.json").write_text('{"lora_alpha": 32}')
    (trained / "adapter_model.safetensors").write_text("weights")
    serve._softened(trained, 0.5, soft)
    assert json.loads((soft / "adapter_config.json").read_text()) == {"lora_alpha": 16}
    assert json.loads((trained / "adapter_config.json").read_text()) == {"lora_alpha": 32}
    assert (soft / "adapter_model.safetensors").read_text() == "weights"


def test_a_lora_for_another_base_is_not_used(tmp_path):
    path = tmp_path / "r.json"
    registry.attach("A005", "2026-12-27", TAG, "some-older-base", path)
    assert registry.model_for("A005", path=path) == MODEL_NAME


def test_only_the_oldest_nights_go_and_never_the_one_in_use(monkeypatch):
    tags = {f"synth-a005:q-2026-12-{d:02d}" for d in range(1, 11)}
    gone = []
    monkeypatch.setattr(serve, "installed", lambda: tags | {"synth-a001:q-2026-01-01", "other:x"})
    monkeypatch.setattr(serve.ollama, "delete", gone.append)
    monkeypatch.setattr(
        serve.registry, "load", lambda: {"A005": {"tag": "synth-a005:q-2026-12-01"}}
    )
    serve.prune("A005")
    assert sorted(gone) == ["synth-a005:q-2026-12-02", "synth-a005:q-2026-12-03"]


def param(name, *fields):
    props = {f: {"type": "string"} for f in fields}
    return {"function": {"name": name, "parameters": {"properties": props, "required": [*fields]}}}


NOTE_TOOL = param("write_message", "to", "content")
NOTE_TOOL["function"]["parameters"]["properties"]["to"]["enum"] = ["Aria", "Aris", "all"]
SCENE = {
    "messages": [{"role": "tool", "content": "see https://a.example/one"}],
    "tools": [NOTE_TOOL, param("web_fetch", "url")],
    "expect": {"write_message", "web_fetch"},
    "places": [],
}


@pytest.mark.parametrize(
    ("call", "ok"),
    [
        (("write_message", {"to": "Aria", "content": "hi"}), True),
        (("write_message", {"to": "A002", "content": "hi"}), True),
        (("write_message", {"to": "A005", "content": "hi"}), False),  # not on offer: itself
        (("write_message", {"to": "Aria (A002)", "content": "hi"}), False),
        (("web_fetch", {"url": "https://a.example/one"}), True),
        (("web_fetch", {"url": "https://guessed.example"}), False),
        (("web_fetch", {}), False),
        (("no_such_tool", {}), False),
    ],
)
def test_calls_are_judged_as_the_model_wrote_them(call, ok):
    assert judge(SCENE, "", [call])["ok"] is ok


def test_the_template_shows_a_call_made_along_with_words():
    old, new = BASES["qwen2.5-3b"].template_fixes[1]
    assert "else if .ToolCalls" in old and "else" not in new


def test_a_choice_has_one_right_answer_and_does_not_name_it():
    known = [(n, f"{n} is about {n.lower()}s") for n in ("Moss", "Tide", "Bell", "Lens", "Seed")]
    q = _choice("What is Moss?", "Moss", known, 0)
    assert f"{q['right']}. It is about mosss" in q["ask"]


def test_a_call_typed_as_prose_fails():
    assert not judge(SCENE, 'write_message("A002", "hi")', [])["ok"]


def result(score=0.7, calls=20, repeat_rate=0.1, prose_rate=0.0, on_goal=5):
    day = {"calls": calls, "repeat_rate": repeat_rate, "prose_rate": prose_rate, "on_goal": on_goal}
    return {"score": score, "rehearsal": day}


@pytest.mark.parametrize(
    ("new", "worse"),
    [
        (result(), []),
        (result(score=0.64, repeat_rate=0.16, on_goal=3), []),
        (result(score=0.55), ["tool calls"]),
        (result(repeat_rate=0.4), ["going in circles"]),
        (result(prose_rate=0.3), ["calls typed as prose"]),
        (result(on_goal=2), ["ignoring the goal"]),
        (result(calls=5), ["doing too little"]),
    ],
)
def test_only_clear_harm_holds_a_lora_back(new, worse):
    assert harm(new, result()) == worse


def test_a_second_run_in_a_day_gets_its_own_name(monkeypatch, tmp_path):
    monkeypatch.setattr(run, "SLEEP_DIR", tmp_path)
    base = BASES[DEFAULT_BASE]
    first, second = run._new_folder("A005", base), run._new_folder("A005", base)
    assert second[0] == f"{first[0]}-2" and first[1] != second[1]


def test_each_night_adds_a_line_to_the_history(monkeypatch, tmp_path):
    monkeypatch.setattr(run, "SLEEP_DIR", tmp_path)
    (tmp_path / "A005").mkdir()
    night = result()
    night["rehearsal"]["log"] = ["long"]
    for _ in range(2):
        run._remember("A005", TAG, {"lora": run._numbers(night)}, {"lora": 0.2}, [])
    lines = (tmp_path / "A005" / "history.jsonl").read_text().splitlines()
    first = json.loads(lines[0])
    assert len(lines) == 2 and first["lora"]["score"] == 0.7 and "log" not in first["lora"]


def test_a_rehearsal_plays_back_past_pages_and_counts_repeats(tmp_path):
    store = Store(tmp_path / "s.db", tmp_path / "logs")
    ep = store.start_episode("A001", "Atlas", "x")
    query = '{"query": "mesh radio"}'
    store.log_step(ep, "A001", 0, "tool", None, "web_search", query, "Results for 'mesh radio'")
    web = PastWeb(store)
    store.close()
    assert web.search("mesh radio range") == "Results for 'mesh radio range'"
    step = {"kind": "tool", "tool_name": "web_search", "tool_args": query, "content": None}
    day = _tally("A005", "Investigate new developments in mesh radio networks", [step, step])
    assert day["repeats"] == 1 and day["on_goal"] == 1
    assert _tally("A005", "Explore the history of glaciers", [step])["on_goal"] == 0


def test_a_damaged_registry_means_the_base_model(tmp_path):
    path = tmp_path / "r.json"
    path.write_text(json.dumps({"A005": {}})[:-3])
    assert registry.model_for("A005", path=path) == MODEL_NAME


def test_a_quiz_answer_must_name_what_the_place_is_really_for():
    want = _telling("Intercom", "the message board where synths send each other findings")
    q = {"want": want, "need": 2}
    assert right(q, "It's the message board, where we leave findings for one another.")
    assert not right(q, "Intercom is a hub where synths explore the landscape together.")


def test_the_quiz_page_shows_both_answers():
    entry = {"ask": "Where?", "right": [True], "in_context": False, "answers": ["Quarks"]}
    miss = {**entry, "right": [False], "answers": ["A cafe"]}
    page = side_by_side(
        {"score": 0.0, "told": 0.0, "log": [miss]}, {"score": 1.0, "told": 0.0, "log": [entry]}
    )
    assert "**Base ✗** A cafe" in page and "**LoRA ✓** Quarks" in page
