import json
from types import SimpleNamespace

from src.landscapes.canopy.mycelium import steward
from src.landscapes.canopy.mycelium.config import RunPaths


def test_rules_name_the_run_and_forbid_destructive_steering():
    text = steward.RULES.format(run="r1")
    assert "`r1`" in text and "additive only" in text and 'agent_id="nyx"' in text


def test_mcp_config_adds_the_mycelium_server(tmp_path):
    cfg = json.loads(steward.mcp_config(tmp_path / "c.json").read_text())
    args = cfg["mcpServers"]["mycelium"]["args"]
    assert args[-1].endswith("mycelium/server.py")


def test_ask_sends_persona_on_stdin_and_the_rules_in_the_prompt(monkeypatch):
    seen = {}

    def fake_run(cmd, **kwargs):
        seen["cmd"], seen["input"], seen["cwd"] = cmd, kwargs.get("input"), kwargs.get("cwd")
        return SimpleNamespace(returncode=0, stdout=" reply \n", stderr="")

    monkeypatch.setattr(steward, "persona", lambda agent: f"persona:{agent}")
    monkeypatch.setattr(steward.subprocess, "run", fake_run)
    assert steward.ask("nyx", "do it", "r1") == "reply"
    assert seen["input"] == "persona:nyx"
    assert seen["cmd"][0] == "claude" and "--mcp-config" in seen["cmd"]
    assert "additive only" in seen["cmd"][-1] and seen["cmd"][-1].endswith("do it")


def test_write_report_keeps_the_four_parts(tmp_path, monkeypatch):
    monkeypatch.setattr(steward, "run_paths", lambda name: RunPaths(tmp_path / name))
    path = steward.write_report("r1", "facts", "questions", "answers", "meaning")
    body = path.read_text()
    assert all(part in body for part in ("facts", "questions", "answers", "meaning"))
