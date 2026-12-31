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


ASKS = (
    "Do you remember what you wrote about {} before?",
    "What did you find out about {}? It was a while ago.",
    "Remind me, what happened with {}?",
    "I forget what you said about {}. Can you tell me?",
    "Last time you mentioned {}. What was it?",
    "Before we go on: what do you know about {} from earlier?",
)


def _distinctive(texts: list[str]) -> list[str | None]:
    """For each text, its rarest long word among all of them: what it is about."""
    words = [set(re.findall(r"[a-z]{6,}", t.lower())) for t in texts]
    seen = Counter(w for ws in words for w in ws)
    return [min(ws, key=lambda w: (seen[w], -len(w), w)) if ws else None for ws in words]


@practises("fetch_memory")
def recall(store: Store, agent_id: str) -> list[Moment]:
    """Being asked about something long past, and looking it up."""
    past = store.remembered(agent_id)
    topics = _distinctive([m["text"] for m in past])
    return [
        Moment(f"recall:{m['kind']}{m['day']}{i}", ASKS[i % len(ASKS)].format(w), {"about": w})
        for i, (m, w) in enumerate(zip(past, topics, strict=True))
        if w
    ]
