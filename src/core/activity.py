"""When each agent was last seen doing something.

Agents leave traces in different places - a scheduled run, a message sent through
a tool, a chat in a portal, a saved memory - and none of them is complete on its
own: a task that only queues music never saves a memory, a chat leaves nothing in
the memory store. Everything that acts as an agent appends one line here, so
"last seen" can be answered from one place.
"""

import json
from datetime import datetime
from pathlib import Path

LOG = Path(__file__).parent.parent.parent / "data" / "agent_activity.jsonl"
TAIL = 5000


def record(agent: str | None, what: str, at: datetime | None = None) -> None:
    """Note that an agent just did something. Never raises: tracking must not break work."""
    if not agent:
        return
    entry = {
        "agent": agent.lower(),
        "what": " ".join(what.split())[:140],
        "at": (at or datetime.now()).astimezone().isoformat(timespec="seconds"),
    }
    try:
        LOG.parent.mkdir(exist_ok=True)
        with LOG.open("a") as f:
            f.write(json.dumps(entry) + "\n")
    except OSError:
        pass


def last_seen(path: Path | None = None) -> dict[str, dict]:
    """The latest entry per agent: {"agent", "what", "at"}."""
    try:
        lines = (path or LOG).read_text().splitlines()[-TAIL:]
    except OSError:
        return {}
    latest: dict[str, dict] = {}
    for line in lines:
        try:
            entry = json.loads(line)
            if entry["agent"] not in latest or entry["at"] >= latest[entry["agent"]]["at"]:
                latest[entry["agent"]] = entry
        except (ValueError, KeyError):
            continue
    return latest
