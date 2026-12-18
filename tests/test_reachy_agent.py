"""PersistentAgent against a stand-in for the claude CLI (a script speaking stream-json)."""

import asyncio
import sys
import textwrap

import pytest

from src.portals.reachy.agent import PersistentAgent

FAKE = textwrap.dedent(
    """
    import json, os, sys
    turns = 0
    die_after = int(os.environ.get("FAKE_DIE_AFTER", "0"))
    for line in sys.stdin:
        turns += 1
        text = json.loads(line)["message"]["content"]
        if text == "boom":
            print(json.dumps({"type": "result", "is_error": True, "result": "model not found",
                              "session_id": "s1"}), flush=True)
            continue
        print(json.dumps({"type": "system", "session_id": "s1"}), flush=True)
        print(json.dumps({"type": "result", "is_error": False, "session_id": "s1",
                          "result": f"pid{os.getpid()} turn{turns}: {text}"}), flush=True)
        if die_after and turns >= die_after:
            sys.exit(1)
    """
)


@pytest.fixture
def agent(tmp_path, monkeypatch):
    script = tmp_path / "fake_claude.py"
    script.write_text(FAKE)
    monkeypatch.delenv("FAKE_DIE_AFTER", raising=False)
    return PersistentAgent("cassia", executable=[sys.executable, str(script)], turn_timeout=10)


def test_turns_share_one_process_and_remember_the_session(agent):
    async def go():
        first = await agent.send("hello")
        second = await agent.send("again")
        await agent.close()
        return first, second

    first, second = asyncio.run(go())
    assert first.split(" ")[0] == second.split(" ")[0]  # same pid: one process
    assert "turn1: hello" in first and "turn2: again" in second
    assert agent.session == "s1"


def test_a_crashed_process_is_restarted_and_the_turn_retried(agent, monkeypatch):
    monkeypatch.setenv("FAKE_DIE_AFTER", "1")

    async def go():
        first = await agent.send("one")
        second = await agent.send("two")  # the process died after one turn
        await agent.close()
        return first, second

    first, second = asyncio.run(go())
    assert first.split(" ")[0] != second.split(" ")[0]
    assert second.endswith("two")


def test_an_agent_error_is_raised_not_retried(agent):
    async def go():
        try:
            await agent.send("boom")
        finally:
            await agent.close()

    with pytest.raises(RuntimeError, match="model not found"):
        asyncio.run(go())


def test_voice_mode_withholds_machine_and_file_tools():
    from src.portals.reachy.converse import BLOCKED_TOOLS

    command = PersistentAgent("cassia", blocked_tools=BLOCKED_TOOLS)._command()
    blocked = command[command.index("--disallowed-tools") + 1 :]
    for tool in ("Bash", "Edit", "Write", "Read", "Glob", "Grep", "Agent"):
        assert tool in blocked
    assert "mcp__terrarium__reachy_say" in blocked
