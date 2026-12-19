"""The local synthetics, read from the incubator's own registry.

The portal never keeps its own list of them: whoever joins the colony can be
mentioned, listed and mirrored without touching the bot.
"""

from src.landscapes.undergrowth.incubator.agents import agent_registry


def roster() -> dict[str, str]:
    """Lowercase name -> agent id, e.g. {"atlas": "A001"}."""
    return {agent_registry.get_config(a)["name"].lower(): a for a in agent_registry.list_agents()}


def profiles() -> list[dict]:
    """Name, archetype and interests of every synth, in registry order."""
    cards = []
    for agent_id in agent_registry.list_agents():
        cfg = agent_registry.get_config(agent_id)
        cards.append(
            {
                "id": agent_id,
                "name": cfg["name"],
                "archetype": cfg.get("archetype", ""),
                "interests": cfg.get("interests", []),
            }
        )
    return cards
