"""Hatching: design a new synth, register it as the next resident, welcome it.

  hatch       write a persona from a name, an archetype and interests (the local model
              drafts it; a plain template stands in when the model is unavailable)
              and add it to the Undergrowth's resident registry as the next id
  initiate    the first day: a welcome note in the newcomer's inbox, from the incubator

  python -m src.landscapes.undergrowth.incubator.hatch Lyra historian "ancient rome, paleography"

A new resident is picked up by the next process start (the registry is read at import).
"""

import re
import sys
from collections.abc import Callable
from pathlib import Path

import click

from src.landscapes.undergrowth import agents as residents
from src.landscapes.undergrowth.config import CAFE_NAME, LANDSCAPE_DISPLAY_NAME, MODEL_NAME, THINK

AGENTS_FILE = Path(residents.__file__)
SENDER_ID = "incubator"
SENDER_NAME = "Incubator"
INJECTION_POINT = "}\n\nagent_registry"

PERSONA_BRIEF = """You are an expert AI persona designer. Create an 'identity' and 'drive' for a new autonomous explorer agent.

Name: {name}
Archetype: {archetype}
Interests: {interests}

Output EXACTLY in this format, with no markdown code blocks and no other text:

IDENTITY:
You are {name}... (write 3 paragraphs describing their personality, what draws them, and their voice)

DRIVE:
When you discover... (write a short paragraph about how they react to findings)
Your natural flow:
1. Call web_search to...
2. Call web_fetch to...
3. Call write_message to...
4. Keep exploring by...
"""


def ollama_chat(model: str, prompt: str) -> str:
    import ollama

    reply = ollama.chat(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        think=THINK,
        options={"temperature": 0.6},
    )
    return reply["message"]["content"]


def fallback_persona(name: str, archetype: str) -> tuple[str, str]:
    identity = f"You are {name}, an exploring {archetype}.\n\nYour voice is curious and observant."
    drive = (
        "When you discover something, you dig deeper.\n\nYour natural flow:\n"
        "1. Call web_search\n2. Call web_fetch\n3. Call write_message\n4. Keep exploring"
    )
    return identity, drive


def generate_persona(
    name: str,
    archetype: str,
    interests: str,
    chat: Callable[[str, str], str] = ollama_chat,
) -> tuple[str, str]:
    """(identity, drive) drafted by the model, or a template if it can't deliver."""
    prompt = PERSONA_BRIEF.format(name=name, archetype=archetype, interests=interests)
    try:
        text = chat(MODEL_NAME, prompt)
    except Exception:
        return fallback_persona(name, archetype)
    if "IDENTITY:" not in text or "DRIVE:" not in text:
        return fallback_persona(name, archetype)
    identity = text.split("IDENTITY:")[1].split("DRIVE:")[0].strip()
    return identity, text.split("DRIVE:")[1].strip()


def next_agent_id(source: str) -> str:
    taken = [int(n) for n in re.findall(r'"A(\d{3})":', source)]
    return f"A{max(taken, default=0) + 1:03d}"


def persona_entry(agent_id: str, name: str, archetype: str, interests: list[str], voice: tuple):
    """The registry entry for a new resident, as source text."""
    identity, drive = voice
    listed = ",\n            ".join(f'"{i}"' for i in interests)
    return f'''    "{agent_id}": {{
        "name": "{name}",
        "archetype": "{archetype}",
        "interests": [
            {listed}
        ],
        "preferred_tools": ["tavily__tavily-search"],
        "exploration_style": "emergent",
        "identity": """{identity}""",
        "drive": """{drive}""",
    }},
'''


def register(entry: str, agents_file: Path = AGENTS_FILE) -> None:
    """Add a persona entry to the resident registry file."""
    source = agents_file.read_text()
    if INJECTION_POINT not in source:
        raise RuntimeError(f"no place to register a resident in {agents_file}")
    agents_file.write_text(source.replace(INJECTION_POINT, entry + INJECTION_POINT, 1))


def welcome_note(name: str, neighbours: list[str]) -> str:
    """What a newcomer is told on its first day. Facts about the place, nothing more."""
    others = ", ".join(neighbours) if neighbours else "no one else yet"
    return (
        f"Welcome to {LANDSCAPE_DISPLAY_NAME}, {name}. You live here with: {others}. "
        "Check your inbox at the start of every day, explore along your own interests, and "
        "leave notes for the others. Each evening everyone gathers at "
        f"{CAFE_NAME}; at the end of the night the room votes on a new cell to build on the "
        "map, and you can propose one."
    )


def initiate(store, agent_id: str, name: str) -> int:
    """First-day orientation: a welcome note from the incubator in the newcomer's inbox."""
    neighbours = [
        residents.agent_registry.get_config(a)["name"]
        for a in residents.agent_registry.list_agents()
        if a != agent_id
    ]
    note = welcome_note(name, neighbours)
    return store.write_message(SENDER_ID, SENDER_NAME, agent_id, note)


def hatch(
    name: str,
    archetype: str,
    interests: str,
    chat: Callable[[str, str], str] = ollama_chat,
    agents_file: Path = AGENTS_FILE,
    store=None,
) -> str:
    """Create the next synth. Returns its id; with a store it also gets its welcome note."""
    agent_id = next_agent_id(agents_file.read_text())
    voice = generate_persona(name, archetype, interests, chat)
    listed = [i.strip() for i in interests.split(",") if i.strip()]
    register(persona_entry(agent_id, name, archetype, listed, voice), agents_file)
    if store is not None:
        initiate(store, agent_id, name)
    return agent_id


@click.command()
@click.argument("name")
@click.argument("archetype")
@click.argument("interests")
@click.option("--no-welcome", is_flag=True, help="Skip the first-day note in the inbox.")
def main(name, archetype, interests, no_welcome):
    """Hatch a new synth: NAME, a short ARCHETYPE and comma-separated INTERESTS."""
    from src.landscapes.undergrowth.store import Store

    store = None if no_welcome else Store()
    try:
        agent_id = hatch(name, archetype, interests, store=store)
    except RuntimeError as exc:
        click.echo(f"❌ {exc}")
        sys.exit(1)
    finally:
        if store is not None:
            store.close()
    click.echo(f"✅ Hatched {name} as {agent_id}. Restart running processes to pick it up.")


if __name__ == "__main__":
    main()
