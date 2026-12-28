"""Does a synth know its own world? The same questions, with and without its LoRA.

Both models get exactly the context a synth has in a live chat, so whatever one knows
and the other does not came from training. Tools are off: this is about knowing, not
looking up. Answers are marked by the words any right one must contain.
"""

import json
import re

import ollama

from src.core.gpu_lock import gpu_lock
from src.landscapes.undergrowth.agents import agent_registry
from src.landscapes.undergrowth.config import CAFE_HOST, LANDSCAPE_DISPLAY_NAME, MODEL_OPTIONS
from src.landscapes.undergrowth.explore import _background, _build_chat_prompt
from src.landscapes.undergrowth.sleep.dataset import snapshot
from src.landscapes.undergrowth.store import Store

ASKS = 2  # times each question is put, since replies vary
COMMON = set(
    "space hub collaborative specialized social synth synths landscape explore exploring "
    "exploration insights environments future related focusing between where which their "
    "other every through more each with from".split()
)


def _stem(word: str) -> str:
    return word.lower()[:6]


def _telling(name: str, purpose: str) -> list[str]:
    """Words of a place's purpose that its name does not already give away."""
    words = re.findall(r"[a-z]{4,}", purpose.lower())
    shown = name.lower()
    return sorted({_stem(w) for w in words if w not in COMMON and _stem(w)[:5] not in shown})


def questions(store: Store, agent_id: str) -> list[dict]:
    """Each with the stems that show a right answer, and how many of them it takes."""
    out = [
        {"ask": "What is the world you live in called?", "want": ["underg"], "need": 1},
        {"ask": "Where do the synths meet in the evening?", "want": ["quarks"], "need": 1},
        {"ask": "Who tends the bar there in the evenings?", "want": [CAFE_HOST.lower()], "need": 1},
    ]
    others = [agent_registry.get_config(a) for a in agent_registry.list_agents() if a != agent_id]
    out.append(
        {
            "ask": "Name three of the other synths who live here.",
            "want": [_stem(c["name"]) for c in others],
            "need": 3,
        }
    )
    out += [
        {"ask": f"Which synth here is the {c['archetype']}?", "want": [_stem(c["name"])], "need": 1}
        for c in others[-3:]
    ]
    cells = store.conn.execute(
        "SELECT name, purpose FROM world_cells WHERE status='built' ORDER BY founded, name"
    )
    places = [_about(c["name"], _telling(c["name"], c["purpose"] or "")) for c in cells]
    return out + [q for q in places if len(q["want"]) >= 2]


def _about(name: str, want: list[str]) -> dict:
    return {
        "ask": f"What is {name}, here in {LANDSCAPE_DISPLAY_NAME}?",
        "want": want,
        "need": 3 if len(want) >= 5 else 2,  # a lucky guess at the name finds one or two
        "about": name,
    }


def right(question: dict, answer: str) -> bool:
    said = {_stem(w) for w in re.findall(r"[a-z]{4,}", answer.lower())}
    return sum(w in said for w in question["want"]) >= question["need"]


def _answer(model: str, system: str, ask: str, seed: int) -> str:
    with gpu_lock():
        reply = ollama.chat(
            model=model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": ask}],
            options={**MODEL_OPTIONS, "seed": seed, "num_predict": 160},
        )
    return (reply["message"].get("content") or "").strip()


def quiz(agent_id: str, model: str) -> dict:
    with snapshot() as store:
        asked = questions(store, agent_id)
        system = _build_chat_prompt(agent_registry.get_config(agent_id), "discord")
        system += _background(store.last_journal(agent_id))
    log = []
    for q in asked:
        answers = [_answer(model, system, q["ask"], seed) for seed in range(ASKS)]
        marks = [right(q, a) for a in answers]
        given = q.get("about", "") in system and right(q, system)  # no training needed
        log.append({"ask": q["ask"], "right": marks, "in_context": given, "answers": answers})
    marks = [m for entry in log for m in entry["right"]]
    return {"model": model, "score": round(sum(marks) / len(marks), 3), "log": log}


def side_by_side(base: dict, tuned: dict) -> str:
    """The two sets of answers as a page to read."""
    lines = [
        f"# Quiz: base {base['score']:.0%}, with LoRA {tuned['score']:.0%}",
        "\nBoth models have the same chat context.\n",
    ]
    for b, t in zip(base["log"], tuned["log"], strict=True):
        note = " (answer is in the context)" if b["in_context"] else ""
        lines.append(f"## {b['ask']}{note}\n")
        for who, entry in (("Base", b), ("LoRA", t)):
            for ok, text in zip(entry["right"], entry["answers"], strict=True):
                lines.append(f"- **{who} {'✓' if ok else '✗'}** {json.dumps(text)[1:-1]}")
        lines.append("")
    return "\n".join(lines)
