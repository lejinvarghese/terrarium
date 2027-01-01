"""Moments a tool can be practised on before anyone has used it.

A tool is learned from the moments synths really used it. One that nobody has used yet has none,
so it may bring a way to make some: a function, registered under its name, that turns what a
synth has lived into `Moment`s. Training and the tests take them from here for every tool that has
one. A tool without one is learned from real use alone, and needs nothing added anywhere.
"""

import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass

from src.landscapes.undergrowth.store import Store


@dataclass(frozen=True)
class Moment:
    group: str  # moments of one thing stay on one side of the training/held-out split
    ask: str  # what someone says to the synth
    call: dict  # the arguments the right tool call has


PRACTICE: dict[str, Callable[[Store, str], list[Moment]]] = {}


def practises(tool: str):
    """Register how a tool makes moments, from a store and a synth's id."""

    def register(make):
        PRACTICE[tool] = make
        return make

    return register


ASKS = {
    "journal": (
        "What did you write in your journal about {}?",
        "Do you remember what your journal says about {}?",
        "I forget what you wrote down about {}. Can you tell me?",
    ),
    "exploration": (
        "What did you find out when you explored {}? It was a while ago.",
        "Remind me what you learned about {} on one of your explorations.",
    ),
    "cafe": (
        "What did you take away from the evening at the cafe about {}?",
        "Last time at the cafe {} came up. What was it about?",
    ),
    "note": (
        "What was that note about {}? Look back at what was said.",
        "Someone left you a note about {}. What did it say?",
    ),
}
ANY = ("Do you remember what you wrote about {} before?", "What do you know about {} from earlier?")


def _distinctive(texts: list[str]) -> list[str | None]:
    """For each text, a long word no other text has: what it is about. None if it has none."""
    words = [set(re.findall(r"[a-z]{8,}", t.lower())) for t in texts]
    seen = Counter(w for ws in words for w in ws)
    own = [[w for w in ws if seen[w] == 1] for ws in words]
    return [max(ws, key=lambda w: (len(w), w)) if ws else None for ws in own]


def _ask(kind: str, i: int) -> str:
    asks = ASKS.get(kind, ANY)
    return asks[i % len(asks)]


@practises("fetch_memory")
def recall(store: Store, agent_id: str) -> list[Moment]:
    """Being asked about something long past, and looking it up."""
    past = store.remembered(agent_id)
    topics = _distinctive([m["text"] for m in past])
    return [
        Moment(f"recall:{m['kind']}{m['day']}{i}", _ask(m["kind"], i).format(w), {"about": w})
        for i, (m, w) in enumerate(zip(past, topics, strict=True))
        if w
    ]
