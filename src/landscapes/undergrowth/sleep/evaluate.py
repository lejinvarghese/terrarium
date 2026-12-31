"""Does a model call its tools properly? Asked through Ollama, exactly as a synth runs.

Most scenarios are one turn with canned tool results, on subjects no synth has
explored; the rest replay real moments when a synth got a call wrong. Replies are judged raw, before the toolbox forgives anything.
"""

import hashlib
import json
from collections import defaultdict

import ollama

from src.core.gpu_lock import gpu_lock
from src.landscapes.undergrowth import prompts
from src.landscapes.undergrowth.agents import agent_registry
from src.landscapes.undergrowth.config import (
    FOLLOWUP_PROMPTS,
    MODEL_OPTIONS,
    REFLECTION_PROMPT,
    THINK,
)
from src.landscapes.undergrowth.explore import _build_kickoff, _build_system_prompt
from src.landscapes.undergrowth.practice import PRACTICE
from src.landscapes.undergrowth.sleep.clean import TOOL_TALK
from src.landscapes.undergrowth.sleep.dataset import (
    _call,
    _held,
    practice_setting,
    slips,
    snapshot,
)
from src.landscapes.undergrowth.tools import Toolbox, by_name
from src.landscapes.undergrowth.visits import Visits
from src.landscapes.undergrowth.wander import Walk, _kickoff
from src.landscapes.undergrowth.world import World

SUBJECTS = [
    ("lighthouse lenses", "How Fresnel stacked glass prisms to throw a beam twenty miles."),
    ("typewriter forensics", "Worn type slugs identify one machine among thousands."),
    ("tide-predicting machines", "Brass pulleys summed harmonic waves to forecast the sea."),
    ("seed vault cataloguing", "Each packet carries a provenance label and a germination log."),
    ("canal lock engineering", "Mitre gates seal harder as the water rises against them."),
    ("bell-ringing notation", "Change ringers write permutations as columns of numbers."),
]
PRACTISED_TESTS = 6  # moments of each practised tool the tests ask about
HARD = {"replayed slip": 4, "walk": 12}  # asked more than once, since replies vary


def asked(agent_id: str) -> dict:
    """What marks two scores as of the same tests: how often each is asked, and the brief and
    tools they are asked with."""
    cfg = agent_registry.get_config(agent_id)
    brief = [_build_system_prompt(cfg), Toolbox(None, agent_id, cfg["name"]).schemas]
    return {**HARD, "brief": hashlib.sha256(json.dumps(brief).encode()).hexdigest()[:12]}


def names(schemas: list[dict]) -> set[str]:
    return {s["function"]["name"] for s in schemas}


def _results(topic: str, fact: str) -> str:
    slug = topic.replace(" ", "-")
    return (
        f"Search results for '{topic}' (via tavily):\n"
        f"1. A short history of {topic}\n   https://fieldnotes.example/{slug}\n   {fact}\n"
        f"2. {topic.capitalize()}: a primer\n   https://primer.example/{slug}-101\n"
        f"   An introduction with diagrams and a reading list."
    )


def _tool(name: str, content: str) -> dict:
    return {"role": "tool", "content": content, "tool_name": name}


def scenarios(agent_id: str) -> list[dict]:
    cfg = agent_registry.get_config(agent_id)
    out = []

    def add(kind, messages, tools, expect, places=()):
        out.append(
            {
                "kind": kind,
                "messages": messages,
                "tools": tools,
                "expect": expect,
                "places": list(places),
            }
        )

    with snapshot() as store:
        tools = Toolbox(store, agent_id, cfg["name"]).schemas
        walk = Walk(store, World(store), Visits(store.conn), agent_id, "")
        walk_tools = Toolbox(store, agent_id, cfg["name"], extra=walk).schemas
        places = [c["name"] for c in walk._places()]
        setting_out = _kickoff(walk, store, Visits(store.conn))
        slipped = slips(store, agent_id)
        practised = {t: PRACTICE[t](store, agent_id) for t in sorted(PRACTICE) if t in names(tools)}
    system = {"role": "system", "content": _build_system_prompt(cfg)}
    for topic, fact in SUBJECTS:
        url = f"https://fieldnotes.example/{topic.replace(' ', '-')}"
        kickoff = _build_kickoff(f"Investigate new developments in {topic}", None, [])
        start = [system, {"role": "user", "content": kickoff}]
        add("first move", start, tools, {"web_search", "read_message"})
        searched = [
            *start,
            _call("web_search", {"query": topic}),
            _tool("web_search", _results(topic, fact)),
        ]
        add(
            "open a link",
            [*searched, {"role": "user", "content": FOLLOWUP_PROMPTS[3]}],
            tools,
            {"web_fetch"},
        )
        page = f"Fetched {url}:\n{fact} Curators still argue about who deserves the credit."
        read = [*searched, _call("web_fetch", {"url": url}), _tool("web_fetch", page)]
        add(
            "tell a peer",
            [*read, {"role": "user", "content": FOLLOWUP_PROMPTS[5]}],
            tools,
            {"write_message"},
        )
        add(
            "share a find",
            [*read, {"role": "user", "content": FOLLOWUP_PROMPTS[6]}],
            tools,
            {"share_to_discord", "write_message"},
        )
        add("journal", [*read, {"role": "user", "content": REFLECTION_PROMPT}], [], set())
    for slip in slipped:
        opening = {"role": "user", "content": _build_kickoff(slip["objective"], None, [])}
        nudge = {"role": "user", "content": FOLLOWUP_PROMPTS[5]}
        messages = [system, opening, *slip["before"], nudge]
        add("replayed slip", messages, tools, {"write_message", "share_to_discord"})
    out += _practised(cfg, tools, agent_id, practised)
    wander = prompts.compose(cfg, task=prompts.WANDER, delivery="channel", tools=walk_tools)
    outing = [{"role": "system", "content": wander}, {"role": "user", "content": setting_out}]
    add("walk", outing, walk_tools, {"visit", "read_message"}, ["home", *places])
    return out


def _practised(cfg: dict, tools: list, agent_id: str, practised: dict) -> list[dict]:
    """Every tool that makes moments is asked about, on moments it was never trained on."""
    out = []
    for tool, moments in practised.items():
        prompt, offered = practice_setting(cfg, tools, tool)
        held = [m for m in moments if _held(f"{agent_id}{m.group}")]
        for m in held[:PRACTISED_TESTS]:
            messages = [{"role": "system", "content": prompt}, {"role": "user", "content": m.ask}]
            case = {"messages": messages, "tools": offered, "expect": {tool}, "places": []}
            out.append({"kind": f"practised {tool}", **case})
    return out


def _good_args(name: str, args: dict, scenario: dict) -> bool:
    schema = next(
        s["function"]["parameters"] for s in scenario["tools"] if s["function"]["name"] == name
    )
    if any(not str(args.get(k) or "").strip() for k in schema.get("required", [])):
        return False
    if set(args) - set(schema["properties"]):
        return False
    if name == "write_message":
        known = schema["properties"]["to"]["enum"]
        return "(" not in args["to"] and by_name(args["to"]) in known
    if name == "web_fetch":
        return args["url"] in json.dumps(scenario["messages"])
    if name == "visit":
        return args["place"] in scenario["places"]
    return True


def judge(scenario: dict, content: str, calls: list[tuple[str, dict]]) -> dict:
    offered = {s["function"]["name"] for s in scenario["tools"]}
    leaked = bool(TOOL_TALK.search(content))
    if not scenario["expect"]:
        return {"ok": not calls and not leaked and len(content) >= 80, "leaked": leaked}
    named = bool(calls) and all(n in offered for n, _ in calls)
    args = named and all(_good_args(n, a, scenario) for n, a in calls)
    right = bool(calls) and calls[0][0] in scenario["expect"]
    return {
        "ok": bool(args and right and not leaked),
        "called": bool(calls),
        "right_tool": right,
        "good_args": bool(args),
        "leaked": leaked,
    }


def _repetition(texts: list[str], n: int = 8) -> float:
    """Share of word runs a reply has already used, the worst reply counting."""
    worst = 0.0
    for t in texts:
        w = t.split()
        runs = [tuple(w[i : i + n]) for i in range(len(w) - n + 1)]
        if runs:
            worst = max(worst, 1 - len(set(runs)) / len(runs))
    return round(worst, 3)


def _ask(model: str, case: dict, seed: int) -> tuple[str, list[tuple[str, dict]]]:
    with gpu_lock():
        reply = ollama.chat(
            model=model,
            messages=case["messages"],
            tools=case["tools"] or None,
            think=THINK,
            options={**MODEL_OPTIONS, "seed": seed, "num_predict": 300},
        )["message"]
    calls = [
        (t.function.name, dict(t.function.arguments or {})) for t in reply.get("tool_calls") or []
    ]
    return reply.get("content") or "", calls


def evaluate(model: str, cases: list[dict]) -> dict:
    texts, log = [], []
    for case in cases:
        for seed in range(HARD.get(case["kind"], 1)):
            content, calls = _ask(model, case, seed)
            texts += [content, *(str(v) for _, args in calls for v in args.values())]
            mark = judge(case, content, calls)
            log.append({"kind": case["kind"], **mark, "content": content, "calls": calls})
    kinds = defaultdict(list)
    for mark in log:
        kinds[mark["kind"]].append(mark["ok"])
    return {
        "model": model,
        "score": round(sum(m["ok"] for m in log) / len(log), 3),
        "leaked": round(sum(m["leaked"] for m in log) / len(log), 3),
        "repetition": _repetition(texts),
        "by_kind": {k: f"{sum(v)}/{len(v)}" for k, v in kinds.items()},
        "log": log,
    }


# How far a LoRA may fall behind before it is held back: about what chance alone can do.
SCORE_DROP = 0.07
RATE_RISE = 0.07
GOAL_DROP = 2


def harm(new: dict, old: dict) -> list[str]:
    """What a new LoRA does clearly worse than another model. Standing still is fine."""
    a, b = new["rehearsal"], old["rehearsal"]
    checks = {
        "tool calls": new["score"] < old["score"] - SCORE_DROP,
        "going in circles": a["repeat_rate"] > b["repeat_rate"] + RATE_RISE,
        "calls typed as prose": a["prose_rate"] > b["prose_rate"] + RATE_RISE,
        "ignoring the goal": a["on_goal"] < b["on_goal"] - GOAL_DROP,
        "doing too little": a["calls"] < b["calls"] / 2,
    }
    return [what for what, worse in checks.items() if worse]
