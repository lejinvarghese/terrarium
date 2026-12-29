"""Does a synth know its own world? The same questions, with and without its LoRA.

Both models get exactly the context a synth has in a live chat, so whatever one knows
and the other does not came from training. Tools are off: this is about knowing, not
looking up. What counts is the multiple choice, asked from memory and then with the facts
in front of it. The open answers are there to be read: marking them by the words they
contain favours whoever says more.
"""

import json
import random
import re

import ollama

from src.core.gpu_lock import gpu_lock
from src.landscapes.undergrowth.agents import agent_registry
from src.landscapes.undergrowth.config import (
    CAFE_HOST,
    LANDSCAPE_DISPLAY_NAME,
    MODEL_OPTIONS,
    THINK,
)
from src.landscapes.undergrowth.explore import _background, _build_chat_prompt
from src.landscapes.undergrowth.sleep.clean import clean_journal
from src.landscapes.undergrowth.sleep.dataset import snapshot
from src.landscapes.undergrowth.sleep.journey import MAX_CALLS
from src.landscapes.undergrowth.store import Store

ASKS = 2  # times each question is put, since replies vary
DAYS_ASKED = 6
SHUFFLES = 4  # times each choice is put, with other wrong answers in another order
COMMON = set(
    "space hub collaborative specialized social synth synths landscape explore exploring "
    "exploration insights environments future related focusing between where which their "
    "other every through more each with from found today surprised surprising interesting particularly "
    "discovered tomorrow want thread pull this that what have been using used about into".split()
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
    return [
        *out,
        *(_drawn_to(c) for c in others),
        *(q for q in places if len(q["want"]) >= 2),
        *_lived(store, agent_id),
    ]


def _drawn_to(cfg: dict) -> dict:
    words = re.findall(r"[a-z]{4,}", " ".join(cfg["interests"]).lower())
    want = sorted({_stem(w) for w in words if w not in COMMON})
    return {
        "ask": f"What could I ask {cfg['name']} about?",
        "want": want,
        "need": 2,
        "unseen": True,
    }


def _lived(store: Store, agent_id: str) -> list[dict]:
    """Past explorations, older than the journal page a synth carries around."""
    rows = store.conn.execute(
        "SELECT objective, summary FROM episodes WHERE agent_id=? AND objective NOT LIKE '[%' "
        "AND num_tool_calls BETWEEN 1 AND ? ORDER BY id DESC LIMIT ? OFFSET 1",
        (agent_id, MAX_CALLS, DAYS_ASKED),
    ).fetchall()
    asked = []
    for r in rows:
        page = clean_journal(r["summary"] or "")
        want = _telling(r["objective"], page) if page else []
        if len(want) >= 8:
            ask = f'You once set out to "{r["objective"]}". What did you find?'
            asked.append({"ask": ask, "want": want, "need": 5, "unseen": True})
    return asked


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
            think=THINK,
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
        # Told in the prompt, so no training is needed to answer.
        given = not q.get("unseen") and q.get("about", "") in system and right(q, system)
        log.append({"ask": q["ask"], "right": marks, "in_context": given, "answers": answers})
    return {
        "model": model,
        "score": _share([e for e in log if not e["in_context"]]),
        "told": _share([e for e in log if e["in_context"]]),
        "choices": choices(agent_id, model, system),
        "log": log,
    }


def _choice_questions(agent_id: str) -> tuple[list[dict], str]:
    """Which description belongs to this place or synth? With the facts that answer them all."""
    with snapshot() as store:
        rows = store.conn.execute("SELECT * FROM world_cells WHERE status='built' ORDER BY name")
        places = [(r["name"], r["purpose"].strip()) for r in rows if r["purpose"]]
    peers = [agent_registry.get_config(a) for a in agent_registry.list_agents() if a != agent_id]
    synths = [(c["name"], ", ".join(c["interests"][:5])) for c in peers]
    asked = [
        _choice(f"What is {name}, here in {LANDSCAPE_DISPLAY_NAME}?", name, places, i)
        for name, _ in places
        for i in range(SHUFFLES)
    ]
    asked += [
        _choice(f"What is {name} most drawn to?", name, synths, i)
        for name, _ in synths
        for i in range(SHUFFLES)
    ]
    facts = "\n".join(f"- {name}: {what}" for name, what in places + synths)
    return asked, f"\n\nAbout {LANDSCAPE_DISPLAY_NAME}:\n{facts}"


def _choice(ask: str, name: str, known: list[tuple[str, str]], turn: int) -> dict:
    rng = random.Random(f"{name}{turn}")
    true = dict(known)[name]
    options = [true, *rng.sample([what for n, what in known if n != name], 3)]
    rng.shuffle(options)
    lines = [f"{k}. {o.replace(name, 'It')}" for k, o in zip("ABCD", options, strict=True)]
    text = "\n".join([ask, *lines, "Answer with one letter only."])
    return {"ask": text, "right": "ABCD"[options.index(true)]}


def choices(agent_id: str, model: str, system: str) -> dict:
    """The share answered right. Guessing gets a quarter."""
    asked, facts = _choice_questions(agent_id)
    return {
        "memory": _picked(model, system, asked),
        "with facts": _picked(model, system + facts, asked),
    }


def _picked(model: str, system: str, asked: list[dict]) -> float:
    options = {**MODEL_OPTIONS, "temperature": 0, "num_predict": 4}
    right = 0
    for q in asked:
        messages = [{"role": "system", "content": system}, {"role": "user", "content": q["ask"]}]
        with gpu_lock():
            reply = ollama.chat(model=model, messages=messages, think=THINK, options=options)
        letter = re.search(r"\b([ABCD])\b", reply["message"].get("content") or "")
        right += bool(letter) and letter.group(1) == q["right"]
    return round(right / max(1, len(asked)), 3)


def _share(log: list[dict]) -> float:
    marks = [m for entry in log for m in entry["right"]]
    return round(sum(marks) / max(1, len(marks)), 3)


def side_by_side(base: dict, tuned: dict) -> str:
    """The two sets of answers as a page to read."""
    lines = [
        f"# Quiz: base {base['score']:.0%}, with LoRA {tuned['score']:.0%}",
        "\nBoth models have the same chat context. The scores leave out what that context already "
        f"answers; there, base {base['told']:.0%} and LoRA {tuned['told']:.0%}.\n",
    ]
    for b, t in zip(base["log"], tuned["log"], strict=True):
        note = " (answer is in the context)" if b["in_context"] else ""
        lines.append(f"## {b['ask']}{note}\n")
        for who, entry in (("Base", b), ("LoRA", t)):
            for ok, text in zip(entry["right"], entry["answers"], strict=True):
                lines.append(f"- **{who} {'✓' if ok else '✗'}** {json.dumps(text)[1:-1]}")
        lines.append("")
    return "\n".join(lines)
