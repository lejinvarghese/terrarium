"""System prompts, composed from context rather than baked into personas.

Independent layers, assembled per call:

  identity   who the agent is - temperament, interests, voice. Always present.
             Names no tools and no people, so it travels anywhere.
  home       where it lives and with whom, in a few lines. Always present.
  task       what it is doing right now: a daily exploration, or a conversation.
  delivery   where its output goes - the finds channel, Telegram, a live Discord
             conversation, or nowhere.
             Appended only when there is somewhere for a finding to land.

`compose()` is the only way a system prompt is built. Adding a surface means
adding a delivery block, not editing three personas.
"""

from src.landscapes.undergrowth.agents import agent_registry
from src.landscapes.undergrowth.config import (
    CAFE_BRIEF,
    CAFE_HOST,
    CAFE_NAME,
    CONVERSATION_BRIEF,
    COUNCIL_BRIEF,
    DELIVERY_CHANNEL,
    DELIVERY_DISCORD,
    DELIVERY_TELEGRAM,
    LANDSCAPE_DISPLAY_NAME,
    LANDSCAPE_INSTRUCTIONS,
    TOOL_INSTRUCTIONS,
    TOOLS_IN_CHAT,
    WANDER_BRIEF,
)
from src.landscapes.undergrowth.tools import CONVERSE_TOOLS, Toolbox, briefing

EXPLORE = "explore"
CHAT = "chat"
CAFE = "cafe"
COUNCIL = "council"
WANDER = "wander"

DELIVERY = {
    "channel": DELIVERY_CHANNEL,
    "telegram": DELIVERY_TELEGRAM,
    "discord": DELIVERY_DISCORD,
    None: "",
}


def _home(cfg: dict) -> str:
    """The world an agent lives in, so it never has to guess at it."""
    others = [agent_registry.get_config(a) for a in agent_registry.list_agents()]
    named = ", ".join(f"{c['name']} the {c['archetype']}" for c in others if c["id"] != cfg["id"])
    return (
        f"You are one of the synths who live in {LANDSCAPE_DISPLAY_NAME}, a landscape you all "
        f"build together. The others are {named}. In the evenings you meet at {CAFE_NAME}, the "
        f"bar that {CAFE_HOST} tends."
    )


def _offered(cfg: dict, task: str, tools: list[dict] | None) -> list[dict]:
    """The tools a synth has in this context: those it is given, or else what its task allows."""
    if tools is not None:
        return tools
    if task not in (EXPLORE, CHAT, WANDER):
        return []
    allow = CONVERSE_TOOLS if task == CHAT else None
    return Toolbox(None, cfg["id"], cfg["name"], allow=allow, share=None).schemas


def _tool_layer(cfg: dict, tools: list[dict]) -> str:
    """The tools and how to use them, with a neighbour as the example of whom to write to."""
    ids = agent_registry.list_agents()
    after = ids.index(cfg["id"]) + 1 if cfg["id"] in ids else 0
    peer = agent_registry.get_config(ids[after % len(ids)])["name"]
    return TOOL_INSTRUCTIONS.format(peer=peer, tools=briefing(tools))


def _task_layer(cfg: dict, task: str, tools: list[dict]) -> list[str]:
    """How the agent should be working right now."""
    if task == EXPLORE:
        return [cfg["drive"], LANDSCAPE_INSTRUCTIONS, _tool_layer(cfg, tools)]
    if task == CAFE:
        return [CAFE_BRIEF.format(cafe=CAFE_NAME, host=CAFE_HOST)]
    if task == WANDER:
        return [WANDER_BRIEF, _tool_layer(cfg, tools)]
    if task == COUNCIL:
        return [COUNCIL_BRIEF]
    return [CONVERSATION_BRIEF, TOOLS_IN_CHAT.format(tools=briefing(tools)) if tools else ""]


def compose(
    cfg: dict,
    task: str = CHAT,
    delivery: str | None = None,
    extra: str = "",
    tools: list[dict] | None = None,
) -> str:
    """Build one agent's system prompt for one context.

    Args:
        cfg: the agent's persona config
        task: EXPLORE for a daily episode, CHAT for a conversation, CAFE for the evening
        delivery: "channel" (finds posted to Discord), "telegram", "discord" (a live
            conversation there), or None when the reply is the output
        extra: anything context-specific, e.g. who else is in the room
        tools: the tool schemas it is given; what the task allows if not said
    """
    layers = [
        cfg["identity"],
        _home(cfg),
        *_task_layer(cfg, task, _offered(cfg, task, tools)),
        DELIVERY.get(delivery, ""),
        extra,
    ]
    return "\n\n".join(layer.strip() for layer in layers if layer and layer.strip())
