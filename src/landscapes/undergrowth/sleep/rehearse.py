"""Whole explorations in a throwaway copy of the world, before a synth wakes on a new model.

A single good turn says little about a day: a model can call every tool properly and
still ask the same question five times. The web is played back from what past searches
found, so rehearsals are free, repeatable and never leave the machine.
"""

import json
import random
import re
from unittest.mock import patch

from src.landscapes.undergrowth import tools
from src.landscapes.undergrowth.explore import run_episode
from src.landscapes.undergrowth.sleep.clean import FAILED, prose_calls
from src.landscapes.undergrowth.sleep.dataset import slips, snapshot
from src.landscapes.undergrowth.store import Store

GOALS = 6
TIMES = 2  # each goal is lived this often, since no two days go alike
ASKING = set(
    "search for recent research investigate new developments explore the history find practical "
    "uses look into how discover early past methods applications current approaches about deep "
    "insights papers articles innovative and interdisciplinary techniques".split()
)


def _words(text: str) -> set[str]:
    return set(re.findall(r"\w{3,}", text.lower()))


class PastWeb:
    """Answers searches and fetches with the nearest thing the synths have really seen."""

    def __init__(self, store: Store):
        rows = store.conn.execute(
            "SELECT tool_name, tool_args, tool_result FROM steps "
            "WHERE tool_name IN ('web_search', 'web_fetch') ORDER BY id"
        ).fetchall()
        good = [r for r in rows if not FAILED.search((r["tool_result"] or "")[:200])]
        self.found = {"web_search": {}, "web_fetch": {}}
        for r in good:
            asked = next(iter(json.loads(r["tool_args"] or "{}").values()), "")
            self.found[r["tool_name"]][str(asked)] = r["tool_result"]

    def _nearest(self, tool: str, asked: str) -> str:
        pages, want = self.found[tool], _words(asked)
        best = max(pages, key=lambda k: len(want & _words(k)) / (len(want | _words(k)) or 1))
        return pages[best].replace(best, asked)

    def search(self, query: str, **_) -> str:
        return self._nearest("web_search", query)

    def fetch(self, url: str, **_) -> str:
        return self.found["web_fetch"].get(url) or self._nearest("web_fetch", url)


def _on_goal(goal: str, steps: list[dict]) -> bool:
    """Whether the day's first search was about the goal it was given."""
    first = next((s["tool_args"] for s in steps if s["tool_name"] == "web_search"), "")
    return bool((_words(goal) - ASKING) & _words(first))


def _tally(agent_id: str, goal: str, steps: list[dict]) -> dict:
    calls = [(s["tool_name"], s["tool_args"]) for s in steps if s["kind"] == "tool"]
    said = [s["content"][:200] for s in steps if s["kind"] == "thought"]
    return {
        "calls": len(calls),
        "repeats": len(calls) - len(set(calls)) + len(said) - len(set(said)),
        "prose_calls": sum(bool(prose_calls(agent_id, s["content"] or "")) for s in steps),
        "turns": len(calls) + len(said),
        "on_goal": int(_on_goal(goal, steps)),
    }


def _brief_step(step: dict) -> str:
    return (
        f"{step['tool_name'] or step['kind']}: {(step['tool_args'] or step['content'] or '')[:300]}"
    )


def goals_for(store: Store, agent_id: str) -> list[str]:
    """Goals the past web has pages about, from episodes that no synth trains on."""
    return list(dict.fromkeys(s["objective"] for s in slips(store, agent_id)))[:GOALS]


def rehearse(agent_id: str, model: str) -> dict:
    """Totals over every goal, each lived a few times."""
    days, log = [], []
    with snapshot() as store:
        web = PastWeb(store)
        with patch.multiple(tools, web_search=web.search, web_fetch=web.fetch):
            for i, goal in enumerate(goals_for(store, agent_id) * TIMES):
                random.seed(i)  # the same nudges for every model
                ran = run_episode(agent_id, goal, model_name=model, store=store, verbose=False)
                steps = store.episode_steps(ran["episode_id"])
                days.append(_tally(agent_id, goal, steps))
                log.append({"goal": goal, "steps": [_brief_step(s) for s in steps]})
    total = {k: sum(d[k] for d in days) for k in days[0]}
    slack = max(1, total["turns"])
    return {
        **total,
        "repeat_rate": round(total["repeats"] / slack, 3),
        "prose_rate": round(total["prose_calls"] / slack, 3),
        "log": log,
    }
