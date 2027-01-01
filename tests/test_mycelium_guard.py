"""GuardedAlien: allowlist, deny by default and the intervention log."""

import asyncio
import json
import re
from pathlib import Path

import pytest

from src.landscapes.canopy.mycelium import guard

ALIEN_TOOLS = Path("/media/starscream/bumblebee1/blaze/alien/source/McpTools/Impl")


class FakeClient:
    def __init__(self):
        self.calls = []
        self.level = 1

    async def call_tool(self, name, arguments):
        self.calls.append(name)
        if name == "get_parameters":
            return json.dumps(
                {"parameters": [{"path": "Physics: Motion.Friction", "value": self.level}]}
            )
        if name == "set_parameters":
            self.level = arguments["changes"][0]["value"]
        return "ok"


def make(tmp_path):
    client = FakeClient()
    return client, guard.GuardedAlien(client, tmp_path / "interventions.jsonl")


def run(coro):
    return asyncio.run(coro)


def test_classification_covers_every_tool_in_the_fork():
    if not ALIEN_TOOLS.exists():
        pytest.skip("ALIEN checkout not available")
    names = set()
    for source in ALIEN_TOOLS.glob("Mcp*Tools.cpp"):
        names |= set(re.findall(r"\.name = \"([a-z_]+)\"", source.read_text()))
    assert names, "no tools found"
    assert names - set(guard.CLASSIFICATION) == set()


def test_classes_do_not_overlap():
    groups = [
        guard.READ_TOOLS,
        guard.CONTROL_TOOLS,
        guard.ADDITIVE_TOOLS,
        guard.PARAMETER_TOOLS,
        guard.DENIED_TOOLS,
    ]
    assert sum(len(g) for g in groups) == len(set().union(*groups))


@pytest.mark.parametrize("tool", sorted(guard.DENIED_TOOLS) + ["not_a_tool", "drop_everything"])
def test_denied_and_unknown_tools_are_refused_without_a_call(tmp_path, tool):
    client, alien = make(tmp_path)
    with pytest.raises(guard.InterventionRefused):
        run(alien.call(tool, {}, reason="because"))
    assert client.calls == []
    assert not (tmp_path / "interventions.jsonl").exists()


@pytest.mark.parametrize("tool", sorted(guard.READ_TOOLS | guard.CONTROL_TOOLS))
def test_read_and_control_tools_pass_without_reason_or_log(tmp_path, tool):
    client, alien = make(tmp_path)
    run(alien.call(tool, {}))
    assert client.calls == [tool]
    assert not (tmp_path / "interventions.jsonl").exists()


def test_additive_call_needs_a_reason_and_is_logged(tmp_path):
    client, alien = make(tmp_path)
    for blank in ("", "   "):
        with pytest.raises(guard.InterventionRefused):
            run(alien.call("create_seed", {"x": 1}, reason=blank))
    assert client.calls == []
    run(alien.create_seed({"x": 1, "y": 2}, reason="new grazer habitat"))
    entry = json.loads((tmp_path / "interventions.jsonl").read_text())
    assert entry["tool"] == "create_seed"
    assert entry["arguments"] == {"x": 1, "y": 2}
    assert entry["reason"] == "new grazer habitat"
    assert isinstance(entry["timestamp"], float)


def test_parameter_change_logs_old_and_new_value(tmp_path):
    _, alien = make(tmp_path)
    change = {"changes": [{"path": "Physics: Motion.Friction", "value": 5}]}
    run(alien.call("set_parameters", change, reason="lower the energy"))
    entry = json.loads((tmp_path / "interventions.jsonl").read_text())
    assert entry["old_values"] == {"Physics: Motion.Friction": 1}
    assert entry["new_values"] == {"Physics: Motion.Friction": 5}


def test_parameter_change_without_reason_is_refused(tmp_path):
    client, alien = make(tmp_path)
    with pytest.raises(guard.InterventionRefused):
        run(alien.call("set_parameters", {"changes": []}))
    assert client.calls == []


def test_private_attributes_are_not_tools(tmp_path):
    _, alien = make(tmp_path)
    with pytest.raises(AttributeError):
        _ = alien._secret
