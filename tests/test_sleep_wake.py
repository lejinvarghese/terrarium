"""Waking up: which model a synth runs on, and what a LoRA must show before it is used."""

import json

import pytest

from src.landscapes.undergrowth.config import MODEL_NAME
from src.landscapes.undergrowth.sleep import registry, serve
from src.landscapes.undergrowth.sleep.base import DEFAULT_BASE
from src.landscapes.undergrowth.sleep.evaluate import judge, passes

TAG = "synth-a005:x-2026-12-27"


def test_a_synth_wakes_on_its_own_model_and_the_rest_on_the_base(tmp_path):
    path = tmp_path / "r.json"
    assert registry.model_for("A005", path=path) == MODEL_NAME
    registry.attach("A005", "2026-12-27", TAG, DEFAULT_BASE, path)
    assert registry.model_for("A005", path=path) == TAG
    assert registry.model_for("A001", path=path) == MODEL_NAME
    assert registry.model_for("A005", asked="llama3.2:3b", path=path) == "llama3.2:3b"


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


SCENE = {
    "messages": [{"role": "tool", "content": "see https://a.example/one"}],
    "tools": [param("write_message", "to", "content"), param("web_fetch", "url")],
    "expect": {"write_message", "web_fetch"},
    "places": [],
}


@pytest.mark.parametrize(
    ("call", "ok"),
    [
        (("write_message", {"to": "A002", "content": "hi"}), True),
        (("write_message", {"to": "Aria (A002)", "content": "hi"}), False),
        (("web_fetch", {"url": "https://a.example/one"}), True),
        (("web_fetch", {"url": "https://guessed.example"}), False),
        (("web_fetch", {}), False),
        (("no_such_tool", {}), False),
    ],
)
def test_calls_are_judged_as_the_model_wrote_them(call, ok):
    assert judge(SCENE, "", [call])["ok"] is ok


def test_a_call_typed_as_prose_fails():
    assert not judge(SCENE, 'write_message("A002", "hi")', [])["ok"]


def test_a_worse_or_looping_model_is_not_woken():
    old = {"score": 0.6, "repetition": 0.0}
    assert passes({"score": 0.6, "repetition": 0.1}, old)
    assert not passes({"score": 0.5, "repetition": 0.0}, old)
    assert not passes({"score": 0.9, "repetition": 0.7}, old)


def test_a_damaged_registry_means_the_base_model(tmp_path):
    path = tmp_path / "r.json"
    path.write_text(json.dumps({"A005": {}})[:-3])
    assert registry.model_for("A005", path=path) == MODEL_NAME
