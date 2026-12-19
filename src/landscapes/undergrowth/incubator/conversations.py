"""What people have told an agent in conversation.

The portals save every chat turn to the shared memory store. The incubator keeps
its own database and never looked there, so feedback given in a chat was gone
after a few turns. This reads it back: the turns most like what is being said now,
plus the latest few, so a correction sticks and reaches the next exploration too.
"""

import logging
import re
from datetime import datetime

from src.engine import memory_store

log = logging.getLogger(__name__)

CHAT_TURN = re.compile(r"^\[[^\]]+\] (?P<who>.+?) said: (?P<said>.*?)(?:\n.+? replied:|\Z)", re.S)
MAX_SCAN = 400
SAID_CHARS = 220


def _line(memory: dict) -> str | None:
    """ "Dec 19, Lejin: <what they said>" for a stored chat turn; None for anything else."""
    match = CHAT_TURN.match(memory.get("memory", ""))
    if not match:
        return None
    said = " ".join(match["said"].split())[:SAID_CHARS]
    try:
        day = datetime.fromisoformat(memory["created_at"]).strftime("%b %d")
    except (KeyError, TypeError, ValueError):
        day = "earlier"
    return f"{day}, {match['who']}: {said}"


def told_recently(agent_id: str, query: str | None = None, limit: int = 4) -> list[str]:
    """Up to `limit` things people told this agent, the most relevant first.

    Never raises: with the memory store unreachable an agent simply starts from
    what it already knows.
    """
    try:
        found: list[dict] = []
        if query:
            found += memory_store.search(
                query, agent_id=agent_id, category=memory_store.EPISODIC, limit=limit * 3
            )
        recent = memory_store.get_all(
            agent_id=agent_id, category=memory_store.EPISODIC, limit=MAX_SCAN
        )
        found += recent[: limit * 3]
    except Exception as e:
        log.warning("could not read conversation memory for %s: %s", agent_id, e)
        return []

    lines: list[str] = []
    for memory in found:
        line = _line(memory)
        if line and line not in lines:
            lines.append(line)
    return lines[:limit]


def as_background(lines: list[str]) -> str:
    """A prompt block for these lines, or nothing."""
    if not lines:
        return ""
    return (
        "\n\nThings people have told you in conversation (remember them, and honour any "
        "feedback they gave you):\n" + "\n".join(f"- {line}" for line in lines)
    )
