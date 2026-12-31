"""What an exploring synth can reach: notes go to synths, finds go to the Discord channel."""

import json

import pytest

from src.landscapes.undergrowth import explore, prompts, tools
from src.landscapes.undergrowth.agents import agent_registry
from src.landscapes.undergrowth.config import MODEL_OPTIONS, REFLECTION_PROMPT
from src.landscapes.undergrowth.explore import _build_kickoff, _build_system_prompt
from src.landscapes.undergrowth.store import Store
from src.landscapes.undergrowth.tools import Toolbox


class Board:
    def __init__(self):
        self.notes = []
        self.finds = []

    def add_find(self, agent_id, agent_name, content):
        self.finds.append((agent_id, agent_name, content))

    def write_message(self, from_agent, from_name, to_agent, content):
        self.notes.append((from_agent, to_agent, content))


@pytest.fixture
def board():
    return Board()


def names(box):
    return {s["function"]["name"] for s in box.schemas}


def test_finds_go_to_discord_by_default_and_telegram_only_on_request(board):
    assert "share_to_discord" in names(Toolbox(board, "A001", "Atlas"))
    assert "send_telegram_message" not in names(Toolbox(board, "A001", "Atlas"))
    assert "send_telegram_message" in names(Toolbox(board, "A001", "Atlas", share="telegram"))
    assert not names(Toolbox(board, "A001", "Atlas", share=None)) & {
        "share_to_discord",
        "send_telegram_message",
    }


def test_a_conversation_cannot_share_anywhere_else(board):
    box = Toolbox(board, "A001", "Atlas", allow=("web_search",))
    assert names(box) == {"web_search"}
    assert "not available" in box.call("share_to_discord", {"text": "hi"})


@pytest.mark.parametrize("to", ["A002", "a002", "Aria", "all"])
def test_notes_reach_a_synth_by_id_or_name(board, to):
    result = Toolbox(board, "A001", "Atlas").call("write_message", {"to": to, "content": "look"})
    assert result.startswith("Message left")
    assert board.notes[0][1] in {"A002", "all"}


@pytest.mark.parametrize("to", ["Aria (A002)", "A002 (Aria)", "aria(a002)"])
def test_a_name_and_id_that_agree_are_one_synth(board, to):
    Toolbox(board, "A001", "Atlas").call("write_message", {"to": to, "content": "look"})
    assert board.notes[0][1] == "A002"


@pytest.mark.parametrize("to", ["Aria (A004)", "Quarks (cafe)"])
def test_a_name_and_id_that_disagree_are_refused(board, to):
    result = Toolbox(board, "A001", "Atlas").call("write_message", {"to": to, "content": "hi"})
    assert "not a synth" in result and board.notes == []


def test_a_transcript_keeps_the_conversation_and_the_tools_offered(tmp_path):
    from ollama import Message

    store = Store(tmp_path / "t.db", tmp_path / "logs")
    call = Message.ToolCall(
        function=Message.ToolCall.Function(name="web_search", arguments={"query": "moss"})
    )
    history = [{"role": "assistant", "content": "", "tool_calls": [call]}]
    store.save_transcript(7, "A004", "m", history, [{"type": "function"}])
    row = store.conn.execute("SELECT * FROM transcripts WHERE episode_id=7").fetchone()
    kept = json.loads(row["messages"])[0]["tool_calls"][0]["function"]
    assert kept == {"name": "web_search", "arguments": {"query": "moss"}}
    store.close()


@pytest.mark.parametrize("to", ["Danieliele (main)", "danielle", "main", "Ardis (danielle)", ""])
def test_notes_to_people_are_refused_and_say_who_can_be_written_to(board, to):
    result = Toolbox(board, "A001", "Atlas").call(
        "write_message", {"to": to or "x", "content": "hi"}
    )
    assert "not a synth" in result and "Aria, Aris" in result and "A00" not in result
    assert board.notes == []


def test_a_find_is_queued_once_and_only_a_couple_a_day(board):
    box = Toolbox(board, "A001", "Atlas")
    assert box.call("share_to_discord", {"text": "fusion record"}).startswith("Shared")
    assert "already" in box.call("share_to_discord", {"text": "fusion record"})
    assert box.call("share_to_discord", {"text": "a second find"}).startswith("Shared")
    assert "enough" in box.call("share_to_discord", {"text": "a third find"})
    assert board.finds == [
        ("A001", "Atlas", "fusion record"),
        ("A001", "Atlas", "a second find"),
    ]


def test_an_empty_find_is_refused(board):
    assert "empty" in Toolbox(board, "A001", "Atlas").call("share_to_discord", {"text": "  "})
    assert board.finds == []


def test_finds_wait_in_the_store_until_the_portal_posts_them(tmp_path):
    store = Store(tmp_path / "f.db", tmp_path / "logs")
    first = store.add_find("A002", "Aria", "a dark ambient label")
    store.add_find("A001", "Atlas", "a fusion record")
    assert [f["agent_name"] for f in store.unposted_finds()] == ["Aria", "Atlas"]
    store.mark_find_posted(first)
    assert [f["agent_name"] for f in store.unposted_finds()] == ["Atlas"]
    store.close()


def test_the_journal_asks_for_no_message_and_every_turn_is_capped():
    assert "share it now" not in REFLECTION_PROMPT and "write_message" not in REFLECTION_PROMPT
    assert MODEL_OPTIONS["num_predict"] <= 1000


def test_the_exploring_prompt_points_finds_at_the_channel():
    cfg = agent_registry.get_config("A001")
    text = prompts.compose(cfg, task=prompts.EXPLORE, delivery="channel")
    assert "share_to_discord" in text and "never for people" in text


def test_an_exact_repeat_is_turned_away_without_running(tmp_path, monkeypatch):
    ran = []
    monkeypatch.setattr(tools, "web_search", lambda q: ran.append(q) or "results")
    box = tools.Toolbox(Store(tmp_path / "r.db", tmp_path / "logs"), "A005", "Aero")
    assert box.call("web_search", {"query": "Swarms"}) == "results"
    assert box.call("web_search", {"query": "swarms"}) == tools.REPEATED["web_search"]
    assert box.call("web_search", {"query": "bees"}) == "results"
    assert ran == ["Swarms", "bees"]
    note = {"to": "A002", "content": "Swarms elect a leader by shouting."}
    assert box.call("write_message", note) == "Message left for Aria."
    assert box.call("write_message", {**note, "to": "Atlas"}) == tools.REPEATED["write_message"]


def test_every_prompt_says_where_home_is():
    cfg = agent_registry.get_config("A005")
    for task in (prompts.EXPLORE, prompts.CHAT, prompts.CAFE, prompts.WANDER):
        text = prompts.compose(cfg, task=task)
        assert "Quarks" in text and "Lyra the historian" in text and "Aero the" not in text


def test_a_note_can_name_several_synths(tmp_path):
    store = Store(tmp_path / "m.db", tmp_path / "logs")
    box = tools.Toolbox(store, "A005", "Aero")
    several = {"to": "Atlas, A002 and Lyra (A007)", "content": "Bees vote with dances."}
    assert box.call("write_message", several) == "Message left for Atlas, Aria, Lyra."
    assert "not a synth" in box.call("write_message", {"to": "Atlas, Bob", "content": "Hm."})
    assert [m["from_name"] for m in store.read_messages("A007", mark_read=False)] == ["Aero"]


def test_the_day_opens_and_closes_on_its_own_goal():
    carry = {"day": "2026-12-20", "summary": "HMAC all day."}
    text = _build_kickoff("Explore glaciers", carry, [])
    assert text.startswith("Today's exploration goal: Explore glaciers")
    assert text.rindex("Explore glaciers") > text.index("HMAC all day.")


def test_synths_write_to_each_other_by_name_and_never_to_themselves(tmp_path):
    store = Store(tmp_path / "n.db", tmp_path / "logs")
    box = tools.Toolbox(store, "A002", "Aria")
    schema = next(s for s in box.schemas if s["function"]["name"] == "write_message")
    offered = schema["function"]["parameters"]["properties"]["to"]["enum"]
    assert "Atlas" in offered and "all" in offered and "Aria" not in offered
    for me in ("A002", "Aria"):
        said = box.call("write_message", {"to": me, "content": f"A note to {me}."})
        assert "you are Aria" in said and "Atlas" in said
    both = {"to": "Aria and Lyra", "content": "Bees vote with dances."}
    assert box.call("write_message", both) == "Message left for Lyra."


def test_nothing_a_synth_reads_calls_anyone_by_id():
    for agent_id in agent_registry.list_agents():
        cfg = agent_registry.get_config(agent_id)
        shown = _build_system_prompt(cfg) + prompts.compose(cfg, task=prompts.WANDER)
        shown += json.dumps(tools.Toolbox(None, agent_id, cfg["name"]).schemas)
        assert "A00" not in shown and "{peer}" not in shown
        assert f'write_message("{cfg["name"]}"' not in shown


def test_ids_in_a_text_become_names():
    assert tools.by_name("Aria (A002), A001 (Atlas) and A003") == "Aria, Atlas and Aris"


def test_a_synth_can_look_up_its_own_past_and_nobody_elses(tmp_path):
    store = Store(tmp_path / "t.db")
    store.set_journal("A001", "2026-12-01", "Learned how octopus arms think on their own.")
    store.set_journal("A001", "2026-12-02", "Read about sourdough starters.")
    store.set_journal("A002", "2026-12-01", "Octopus secrets only Aria knows.")
    store.write_message("A002", "Aria", "A001", "Try the octopus paper by Hanlon.")
    box = Toolbox(store, "A001", "Atlas")
    found = box.call("fetch_memory", {"about": "octopus arms"})
    assert "octopus arms think" in found and "[2026-12-01 journal]" in found
    assert "Aria knows" not in found and "sourdough" not in found
    assert "Hanlon" in box.call("fetch_memory", {"about": "octopus paper"})
    assert box.call("fetch_memory", {"about": "volcano"}) == "Nothing in your memory matches that."
    latest = box.call("fetch_memory", {})
    assert "Aria to Atlas: Try the octopus paper" in latest and "A00" not in latest
    assert latest.index("sourdough") < latest.index("octopus arms")
    store.close()


def test_a_synth_with_no_past_is_told_so_and_conversations_may_look_back(tmp_path):
    store = Store(tmp_path / "t.db")
    assert Toolbox(store, "A001", "Atlas").call("fetch_memory", {}) == "You have no memories yet."
    assert "fetch_memory" in names(Toolbox(store, "A001", "Atlas", allow=explore.CONVERSE_TOOLS))
    store.close()


NEW_TOOL = {
    "type": "function",
    "function": {
        "name": "check_weather",
        "description": "Look at the sky outside. Use when you wonder about the weather.",
        "parameters": {"type": "object", "properties": {"where": {"type": "string"}}},
    },
}


def test_a_new_tool_is_in_every_prompt_that_offers_it_without_editing_a_prompt(monkeypatch):
    cfg = agent_registry.get_config("A001")
    monkeypatch.setattr(tools, "TOOL_SCHEMAS", [*tools.TOOL_SCHEMAS, NEW_TOOL])
    for task in (prompts.EXPLORE, prompts.WANDER):
        assert "check_weather(where)  Look at the sky" in prompts.compose(cfg, task=task)
    chat = prompts.compose(cfg, task=prompts.CHAT)
    assert "check_weather" not in chat  # a conversation offers only what it allows
    assert "check_weather(where)" in prompts.compose(cfg, task=prompts.CHAT, tools=[NEW_TOOL])


def test_every_tool_a_context_offers_is_in_its_prompt():
    cfg = agent_registry.get_config("A001")
    for task, allow in ((prompts.EXPLORE, None), (prompts.CHAT, tools.CONVERSE_TOOLS)):
        offered = Toolbox(None, "A001", "Atlas", allow=allow, share=None).schemas
        prompt = prompts.compose(cfg, task=task)
        assert all(f"• {s['function']['name']}(" in prompt for s in offered)
    assert "• fetch_memory(" in prompts.compose(cfg, task=prompts.CHAT)


def test_the_brief_for_a_walk_lists_the_tools_of_a_walk():
    cfg = agent_registry.get_config("A001")
    walk_tool = {**NEW_TOOL, "function": {**NEW_TOOL["function"], "name": "visit"}}
    assert "• visit(where)" in prompts.compose(cfg, task=prompts.WANDER, tools=[walk_tool])
