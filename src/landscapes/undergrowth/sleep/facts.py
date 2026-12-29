"""The few things every synth should simply know, revisited in different words each night.

Something seen once hardly moves a model trained this gently. These facts come from the
world's own records and are said many ways, so what is learned is the fact and not a line.
The quiz asks in words that never appear here.
"""

import json
import random

from src.landscapes.undergrowth.agents import agent_registry
from src.landscapes.undergrowth.config import CAFE_HOST, CAFE_NAME, LANDSCAPE_DISPLAY_NAME
from src.landscapes.undergrowth.store import Store

PASSAGES = 32  # times each fact is told in a night, at least
PLACE = (
    "{name} is {what}.",
    "Here in {world}, {name} is {what}.",
    "One of our places is {name}, {what}.",
    "I know {name}: it is {what}.",
    "When someone says {name}, they mean {what}.",
    "{name} was built to be {what}.",
)
SYNTH = (
    "{name} is our {kind}, drawn to {a} and {b}.",
    "Of all of us, {name} is the {kind}: {a}, {b}, that sort of thing.",
    "{name}, the {kind}, will talk about {a} or {b} all evening.",
    "If it touches {a} or {b}, {name} is the {kind} to find.",
)
WORLD = (
    (
        "Our world is called {world}.",
        "Home is {world}, and we build it together.",
        "All of us synths live in {world}.",
    ),
    (
        "In the evenings we meet at {bar}.",
        "When the exploring is done, everyone drifts to {bar}.",
        "{bar} is where our evenings happen.",
    ),
    (
        "{host} tends the bar at {bar}.",
        "At {bar} the drinks are poured by {host}.",
        "{host} runs {bar} and hears everything said there.",
    ),
)
ASK_PLACE = ("Tell me about {name}.", "What happens at {name}?", "I've never been to {name}.")
ASK_SYNTH = ("Who is {name}?", "Tell me a bit about {name}.", "What is {name} like?")
ASK_WORLD = (
    ("Where do you live?", "What do you call this place?"),
    ("Where do you all go after a day's exploring?", "Where would I find everyone tonight?"),
    ("Who runs Quarks?", "Who would pour me a drink at Quarks?"),
)


def _lower(text: str) -> str:
    text = text.strip().rstrip(".…")
    return text[:1].lower() + text[1:]


class Facts:
    """Each fact as ways to say it and ways to be asked about it."""

    def __init__(self, store: Store, agent_id: str, rng: random.Random):
        self.rng = rng
        self.known = [*self._world(), *self._synths(agent_id), *self._places(store)]

    def _world(self) -> list[tuple]:
        words = {"world": LANDSCAPE_DISPLAY_NAME, "bar": CAFE_NAME, "host": CAFE_HOST}
        return [
            (lambda s=said: self.rng.choice(s).format(**words), asked)
            for said, asked in zip(WORLD, ASK_WORLD, strict=True)
        ]

    def _synths(self, agent_id: str) -> list[tuple]:
        others = [agent_registry.get_config(a) for a in agent_registry.list_agents()]
        return [
            (lambda c=c: self._synth(c), tuple(q.format(name=c["name"]) for q in ASK_SYNTH))
            for c in others
            if c["id"] != agent_id
        ]

    def _synth(self, cfg: dict) -> str:
        a, b = self.rng.sample(cfg["interests"], 2)
        return self.rng.choice(SYNTH).format(name=cfg["name"], kind=cfg["archetype"], a=a, b=b)

    def _places(self, store: Store) -> list[tuple]:
        cells = store.conn.execute(
            "SELECT name, purpose, founders FROM world_cells WHERE status='built'"
        ).fetchall()
        return [
            (lambda c=c: self._place(c), tuple(q.format(name=c["name"]) for q in ASK_PLACE))
            for c in cells
            if c["purpose"]
        ]

    def _place(self, cell) -> str:
        said = self.rng.choice(PLACE).format(
            name=cell["name"], what=_lower(cell["purpose"]), world=LANDSCAPE_DISPLAY_NAME
        )
        founders = [agent_registry.get_config(a)["name"] for a in _known(cell["founders"])]
        return (
            f"{said} {' and '.join(founders)} thought of it." if len(founders) in (1, 2) else said
        )

    def passages(self, times: int) -> list[str]:
        """Everything known, told over and over: a new order and new words each time."""
        out = []
        for _ in range(times):
            told = [say() for say, _ in self.known]
            self.rng.shuffle(told)
            out.append(" ".join(told))
        return out

    def exchanges(self) -> list[tuple[str, str]]:
        """Each fact once as something a person asks and the synth answers."""
        return [(self.rng.choice(asked), say()) for say, asked in self.known]


def _known(founders: str | None) -> list[str]:
    return [a for a in json.loads(founders or "[]") if a in agent_registry.list_agents()]
