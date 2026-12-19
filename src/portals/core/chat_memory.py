"""Remembering what was said in a portal chat.

Memory is written verbatim, with no model in the write path, so something has to
decide to write it. Agents are told to save what matters, but in a live chat they
answer and move on, so whatever a person shares would be gone with the session.
The portals call this after every reply instead: the person's words and the
agent's answer are stored as one episodic memory under that person, where
search_memory and the next prompt can find them.
"""

import click

from src.core import activity
from src.engine import memory_store, user_db

QUESTION_CHARS = 800
ANSWER_CHARS = 600


def remember_turn(
    agent: str,
    identity: str | None,
    asker: str,
    question: str,
    answer: str,
    where: str,
) -> dict | None:
    """Store one exchange. Blocking (an embedding call and a Qdrant write).

    `identity` is how the portal knows the person ("discord:123", a Telegram id).
    People we don't recognise are not remembered: filing a stranger's words under
    the owner's profile would be worse than forgetting them. None means the asker
    is another agent, whose turn is stored against the default user.
    """
    user_id = None
    if identity is not None:
        record = user_db.get_user(identity)
        if not record:
            click.secho(f"ℹ️  Not remembering {asker}: unknown user {identity}", fg="yellow")
            return None
        user_id = record["user_id"]

    data = (
        f"[{where}] {asker} said: {question.strip()[:QUESTION_CHARS]}\n"
        f"{agent.title()} replied: {answer.strip()[:ANSWER_CHARS]}"
    )
    stored = memory_store.add_fact(data=data, user_id=user_id, agent_id=agent, category="episodic")
    activity.record(agent, f"talked with {asker}")
    return stored
