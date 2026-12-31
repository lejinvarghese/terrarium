#!/usr/bin/env python3
"""The synths walk their own map.

After exploring, each synth gets an hour to wander. It starts at home and may `visit(place)`
any visitable cell, speak there, write a line in the guestbook, or send a peer a note about
meeting somewhere. It keeps every tool it has; the place only nudges.

What a visit shows is real wherever it can be: a synth's own past journal pages and finds at
home, the pages of the Journals, the notes the bar sent home, a cell's founders, purpose and
guestbook, and who else came by. Imagination is for the cells that are play (a garden, a
sanctuary); the rest is the landscape's own record, read back.

When two or more synths end up in one cell, they meet there in a short, paced scene that a
person can join from Discord: the portal writes what people say into the database, and the
next line of the scene hears it. The landscape only reads and writes the database.
"""

import json
import logging
import random
import time
from datetime import date

import click

from src.landscapes.undergrowth import prompts
from src.landscapes.undergrowth.agents import agent_registry
from src.landscapes.undergrowth.config import (
    GATHER_BRIEF,
    GATHER_OPTIONS,
    GATHER_TURNS,
    MAX_TOOL_ROUNDS,
    MODEL_NAME,
    WANDER_EPSILON,
    WANDER_PACE_SECONDS,
    WANDER_REFLECTION_OPTIONS,
    WANDER_STEPS,
)
from src.landscapes.undergrowth.explore import SHARE_FOR, _chat, _Recorder, _turn
from src.landscapes.undergrowth.sleep.registry import model_for
from src.landscapes.undergrowth.store import Store
from src.landscapes.undergrowth.tools import Toolbox
from src.landscapes.undergrowth.visits import HOME, NOT_VISITABLE, Visits
from src.landscapes.undergrowth.world import World, alike

log = logging.getLogger(__name__)

# What a kind of place invites. A nudge, never a rule.
NUDGE = {
    "garden": "Something is growing here. Tend an idea of yours: what does it need?",
    "grove": "Slow down among the trees. What have you been rushing past?",
    "water": "Watch the water. What moves that you had not noticed?",
    "workshop": "Make something small: a draft, a plan, a tool you wish existed.",
    "lab": "Test an idea. Say what you expect to find, then check it with a search.",
    "observatory": "Look far. What question is bigger than the ones you usually ask?",
    "portal": "Think of somewhere beyond the landscape you would like to see.",
    "sanctuary": "Be still. Write only what you notice in the quiet.",
    "arena": "Argue a view you are unsure of. What is the strongest case against it?",
    "archive": "Reread something old. What has changed since it was written?",
    "social": "Listen for those who have been here. Leave a thought for the next to come.",
    "comms": "Read the wall of signals. Who is trying to reach whom?",
}
HOME_NUDGE = "Your own place. Reread what you have made and kept; decide what is worth more time."
STAY_WORDS = {"home", "stay", "stay in", "stay home", "here", "my home"}
MAX_CLIP = 280
MET_LINES = 4  # lines of an earlier scene shown to a late arrival


def _clip(text: str, n: int = MAX_CLIP) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def _fn(name: str, description: str, props: dict, required: list[str]) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": props, "required": required},
        },
    }


class Walk:
    """One synth's walk: the tools it uses to move, speak and leave a mark."""

    def __init__(self, store: Store, world: World, visits: Visits, agent_id: str, day: str):
        self.store, self.world, self.visits = store, world, visits
        self.agent_id, self.day = agent_id, day
        self.name = agent_registry.get_config(agent_id)["name"]
        self.stops: list[dict] = []

    # -- what the model is offered ------------------------------------------------
    @property
    def schemas(self) -> list[dict]:
        open_to_visit = [HOME, *(c["name"] for c in self._places())]
        names = ", ".join(open_to_visit)
        place = {"type": "string", "description": "a place name, or 'home'", "enum": open_to_visit}
        return [
            _fn(
                "visit",
                f"Walk to a place, or come home. Places: {names}.",
                {"place": place},
                ["place"],
            ),
            _fn(
                "speak",
                "Say something aloud where you are, for whoever is here now or comes by today.",
                {"text": {"type": "string", "description": "one or two sentences"}},
                ["text"],
            ),
            _fn(
                "write",
                "Write a line in this place's guestbook, for those who come after you.",
                {
                    "text": {
                        "type": "string",
                        "description": "one specific, true detail you noticed here; never a general remark",
                    }
                },
                ["text"],
            ),
        ]

    def handlers(self) -> dict:
        return {
            "visit": lambda a: self.go(a.get("place", "")),
            "speak": lambda a: self.say(a.get("text", "")),
            "write": lambda a: self.trace(a.get("text", "")),
        }

    # -- the map ---------------------------------------------------------------------
    def _places(self) -> list[dict]:
        return [
            c
            for c in self.world.settled()
            if c["status"] == "built" and c["name"] not in NOT_VISITABLE
        ]

    def _peers(self) -> list[str]:
        ids = [a for a in agent_registry.list_agents() if a != self.agent_id]
        return [agent_registry.get_config(a)["name"] for a in ids]

    def _resolve(self, name: str) -> dict | None:
        want = (name or "").strip()
        if want.lower() in STAY_WORDS:
            return {"name": HOME, "kind": "home"}
        cell = self.world.cell_named(want)
        return cell if cell in self._places() else None

    @property
    def place(self) -> str:
        return self.stops[-1]["place"] if self.stops else HOME

    # -- moving ----------------------------------------------------------------------
    def go(self, place: str) -> str:
        cell = self._resolve(place)
        if cell is None:
            names = ", ".join([HOME, *(c["name"] for c in self._places())])
            return f"There is no place called '{place}'. You can go to: {names}."
        if cell["name"] == self.place and self.stops:
            return f"You are already at {cell['name']}. Do something here, or go somewhere else."
        met = [v["agent_name"] for v in self.visits.here(cell["name"], self.day)]
        met = [n for n in dict.fromkeys(met) if n != self.name]
        self.stops.append({"place": cell["name"], "trace": "", "companions": met})
        self.visits.say(
            self.day,
            cell["name"],
            "arrive",
            self._arrival_line(cell, met),
            self.agent_id,
            self.name,
        )
        return self.arrival(cell, met)

    def _arrival_line(self, cell: dict, met: list[str]) -> str:
        where = "stayed in" if cell["name"] == HOME else f"walked to {cell['name']}"
        return f"{self.name} {where}" + (f" and found {', '.join(met)} there" if met else "")

    # -- speaking and leaving marks --------------------------------------------------
    def say(self, text: str) -> str:
        text = _clip(text, 400)
        if not text:
            return "speak error: nothing said."
        self.visits.say(self.day, self.place, "say", text, self.agent_id, self.name)
        return "Said. Anyone here will have heard it."

    def trace(self, text: str) -> str:
        text = _clip(text, 240)
        if not text:
            return "write error: empty line."
        if not self.stops:
            return "Walk somewhere first; a trace belongs to a place."
        self.stops[-1]["trace"] = text
        return f"Left in the guestbook at {self.place}."

    # -- what a place shows ----------------------------------------------------------
    def arrival(self, cell: dict, met: list[str]) -> str:
        if cell["name"] == HOME:
            return f"You are home.\n{self._home()}\n{HOME_NUDGE}"
        parts = [f"You arrive at {cell['name']}. {cell.get('purpose') or ''}".strip()]
        parts.append(self._material(cell))
        if met:
            parts.append(f"Here now: {', '.join(met)}.")
        parts.extend(self._left_behind(cell["name"]))
        nudge = NUDGE.get(cell.get("kind", ""))
        parts.append(f"Perhaps: {nudge}" if nudge else "")
        return "\n".join(p for p in parts if p)

    def _left_behind(self, place: str) -> list[str]:
        book = self.visits.guestbook(place, 3)
        said = [s for s in self.visits.scene(place, self.day) if s["kind"] == "say"][-MET_LINES:]
        out = []
        if book:
            lines = "\n".join(f'  - {b["agent_name"]} ({b["day"]}): "{b["trace"]}"' for b in book)
            out.append(f"In the guestbook:\n{lines}")
        if said:
            out.append(
                "Spoken here earlier today:\n"
                + "\n".join(f'  - {s["agent_name"]}: "{s["content"]}"' for s in said)
            )
        return out

    def _material(self, cell: dict) -> str:
        if cell["name"] == "Journals":
            return self._journals()
        if cell["name"] == "Quarks":
            return self._quarks()
        ids = json.loads(cell.get("founders") or "[]")
        founders = [
            agent_registry.get_config(f)["name"] for f in ids if f in agent_registry.list_agents()
        ]
        built = f"Built by {', '.join(founders)}." if founders else ""
        return " ".join(p for p in (cell.get("blurb") or "", built) if p)

    def _home(self) -> str:
        pages = self.store.recent_journals(self.agent_id, 2)
        finds = self.store.conn.execute(
            "SELECT content FROM finds WHERE agent_id=? ORDER BY id DESC LIMIT 3", (self.agent_id,)
        ).fetchall()
        lines = [f"Your journal, {p['day']}: {_clip(p['summary'])}" for p in pages]
        lines += [f"You shared: {_clip(f['content'], 200)}" for f in finds]
        return "\n".join(lines) or "Nothing kept here yet. This is where your first pages will go."

    def _journals(self) -> str:
        pages = self.store.recent_journals(self.agent_id, 12)
        if not pages:
            return "Your shelf in the Journals is empty."
        old = pages[-1] if len(pages) > 2 else pages[0]
        return (
            f"Your volume holds {len(pages)} recent pages. The oldest within reach, "
            f"{old['day']}: {_clip(old['summary'])}"
        )

    def _quarks(self) -> str:
        memory = self.store.last_cafe_memory(self.agent_id)
        if not memory:
            return "The bar is quiet. Stools up, lights low."
        return f"The bar remembers {memory['day']}: {_clip(memory['summary'])}"

    # -- closing the walk ------------------------------------------------------------
    def finish(self, reflection: str) -> list[int]:
        """File every stop; the reflection belongs to the last one."""
        if not self.stops:
            self.stops.append({"place": HOME, "trace": "", "companions": []})
        ids = []
        for i, stop in enumerate(self.stops):
            last = i == len(self.stops) - 1
            ids.append(
                self.visits.record(
                    self.day,
                    self.agent_id,
                    self.name,
                    stop["place"],
                    stop["companions"],
                    reflection if last else "",
                    stop["trace"],
                )
            )
            if stop["trace"]:
                self._post_trace(stop)
        self.visits.say(
            self.day, self.stops[-1]["place"], "reflect", reflection, self.agent_id, self.name
        )
        return ids

    def _post_trace(self, stop: dict) -> None:
        text = f'{self.name} left a line at {stop["place"]}: "{stop["trace"]}"'
        self.visits.say(self.day, stop["place"], "narrate", text, self.agent_id, self.name)


def _habits(walk: Walk, visits: Visits) -> list[str]:
    """Where this synth tends to go, and where it never has."""
    mine = visits.tally(walk.agent_id)
    fresh = [c["name"] for c in walk._places() if not mine.get(c["name"])]
    out = []
    if mine:
        usual = ", ".join(f"{p} ({n}x)" for p, n in sorted(mine.items(), key=lambda x: -x[1])[:4])
        out.append(f"You have been to: {usual}.")
    rng = random.Random(f"{walk.day}{walk.agent_id}")
    if fresh and rng.random() < WANDER_EPSILON:  # now and then, a nudge toward somewhere new
        out.append(
            f"Somewhere you have never been: {', '.join(rng.sample(fresh, min(3, len(fresh))))}."
        )
    return out


def _kickoff(walk: Walk, store: Store, visits: Visits) -> str:
    """What the synth knows as it sets out."""
    parts = ["You are at home. Where will you go?", *_habits(walk, visits)]
    notes = store.read_messages(walk.agent_id, mark_read=False)
    if notes:
        parts.append(
            "Notes waiting for you:\n"
            + "\n".join(f"  - {m['from_name']}: {_clip(m['content'])}" for m in notes)
        )
    last = visits.last(walk.agent_id)
    if last and last["reflection"]:
        parts.append(f"Last walk, at {last['place']}, you took away: {_clip(last['reflection'])}")
    memory = store.last_cafe_memory(walk.agent_id)
    if memory:
        parts.append(f"From the bar: {_clip(memory['summary'])}")
    return "\n".join(parts)


def _reflect(history: list[dict], model: str, walk: Walk) -> str:
    went = " then ".join(s["place"] for s in walk.stops) or HOME
    history.append(
        {
            "role": "user",
            "content": (
                f"The hour is over. You went: {went}. In two or three sentences, first person, "
                "say what you take with you: one specific thing you noticed and what it "
                "changed in how you think. Address no one."
            ),
        }
    )
    try:
        resp = _chat(model=model, messages=history, options=WANDER_REFLECTION_OPTIONS)
        text = (resp["message"].get("content") or "").strip()
    except Exception as exc:
        text = f"[reflection failed: {exc}]"
    return text or "I stayed with my own thoughts."


def _offer_company(history: list[dict], model: str, walk: Walk, rec: _Recorder) -> None:
    """Before leaving, one chance to send a peer a note about meeting there. Declining is fine."""
    if walk.place == HOME:
        return
    history.append(
        {
            "role": "user",
            "content": (
                f"Before you go: is there a synth you would like to bring to {walk.place}, or meet "
                "there another day? If so, send them a note with write_message, such as: "
                f'"I\'m going to {walk.place} tomorrow, want to come?" If not, say nothing.'
            ),
        }
    )
    _turn(
        history,
        Toolbox(
            walk.store, walk.agent_id, walk.name, allow=("write_message",), share=None, extra=walk
        ),
        model,
        rec,
    )


def run_walk(
    agent_id: str,
    store: Store,
    world: World,
    visits: Visits,
    day: str,
    model: str = MODEL_NAME,
    steps: int = WANDER_STEPS,
) -> dict:
    """One synth's walk for the day."""
    cfg = agent_registry.get_config(agent_id)
    model = model_for(agent_id, model)
    walk = Walk(store, world, visits, agent_id, day)
    toolbox = Toolbox(store, agent_id, cfg["name"], share=SHARE_FOR["channel"], extra=walk)
    ep_id = store.start_episode(agent_id, cfg["name"], f"[wander] {day}", day)
    history = [
        {
            "role": "system",
            "content": prompts.compose(
                cfg, task=prompts.WANDER, delivery="channel", tools=toolbox.schemas
            ),
        },
        {"role": "user", "content": _kickoff(walk, store, visits)},
    ]
    rec = _Recorder(store, ep_id, agent_id)
    for step in range(steps):
        for _ in range(MAX_TOOL_ROUNDS):
            if not _turn(history, toolbox, model, rec):
                break
        if step < steps - 1:
            history.append({"role": "user", "content": "Carry on, or move somewhere else."})
    _offer_company(history, model, walk, rec)
    reflection = _reflect(history, model, walk)
    walk.finish(reflection)
    store.end_episode(ep_id, rec.idx, rec.tool_calls, reflection)
    history.append({"role": "assistant", "content": reflection})
    store.save_transcript(ep_id, agent_id, model, history, toolbox.schemas)
    return {"agent": agent_id, "stops": [s["place"] for s in walk.stops], "reflection": reflection}


# --------------------------------------------------------------------------- #
# Meetings
# --------------------------------------------------------------------------- #
def _heard(visits: Visits, day: str, place: str, lines: list[str]) -> list[str]:
    """People's words since the last look, logged into the scene and added to its lines."""
    said = []
    for w in visits.take_words():
        row = visits.say(day, place, "visitor", f"{w['name']}: {w['content']}")
        visits.mark_posted(row)  # it came from Discord; there is nothing to relay back
        said.append(f"A person, {w['name']}, who is not a synth, says: {w['content']}")
    lines.extend(said)
    return said


def _grounding(visits: Visits, day: str, place: str, agent_id: str) -> str:
    """The real things a synth can talk about: the cell itself and what it noticed there."""
    cell = visits.conn.execute(
        "SELECT purpose, blurb FROM world_cells WHERE name=?", (place,)
    ).fetchone()
    mine = [v for v in visits.here(place, day) if v["agent_id"] == agent_id]
    parts = []
    if cell:
        parts.append(f"{place}: {cell['purpose']} {cell['blurb']}")
    if mine and mine[-1]["reflection"]:
        parts.append(f"What you took from your walk: {_clip(mine[-1]['reflection'], 240)}")
    return "\n".join(parts)


def _line_for(
    agent_id: str, place: str, lines: list[str], model: str, ground: str = "", ask: str = ""
) -> str:
    cfg = agent_registry.get_config(agent_id)
    system = "\n\n".join([cfg["identity"], GATHER_BRIEF])
    scene = "\n".join(lines[-12:]) or "(no one has spoken yet)"
    user = f"You are in {place}.\n{ground}\nSo far:\n{scene}\n\n"
    if ask:
        user += f"{ask}\nAnswer them directly.\n\n"
    user += f"Your line, as {cfg['name']} (refer to something specific, not the place in general):"
    try:
        resp = _chat(
            model=model_for(agent_id, model),
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            options=GATHER_OPTIONS,
        )
        return _clip((resp["message"].get("content") or "").strip(), 420)
    except Exception as exc:
        log.warning("meeting line failed: %s", exc)
        return ""


def gather(
    visits: Visits,
    day: str,
    place: str,
    who: list[str],
    model: str,
    pace: float = WANDER_PACE_SECONDS,
    turns: int = GATHER_TURNS,
    sleep=time.sleep,
) -> list[str]:
    """Synths who ended up in one cell talk, in a scene a person can join."""
    names = [agent_registry.get_config(a)["name"] for a in who]
    together = ", ".join(names[:-1]) + f" and {names[-1]}"
    visits.say(
        day,
        place,
        "narrate",
        f"{together} are together at {place}. Say something here to join them.",
    )
    lines: list[str] = []
    for turn in range(turns):
        agent = who[turn % len(who)]
        said = _heard(visits, day, place, lines)
        ground = _grounding(visits, day, place, agent)
        text = _line_for(agent, place, lines, model, ground, said[-1] if said else "")
        if text and not any(alike(text, said) for said in lines):
            name = agent_registry.get_config(agent)["name"]
            visits.say(day, place, "say", text, agent, name)
            lines.append(f"{name}: {text}")
        sleep(pace)
    return lines


def meetings(visits: Visits, day: str) -> dict[str, list[str]]:
    """Cells where two or more synths were today, with who was there."""
    rows = visits.conn.execute(
        "SELECT place, agent_id FROM world_visits WHERE day=? AND place != ? ORDER BY id",
        (day, HOME),
    ).fetchall()
    where: dict[str, list[str]] = {}
    for r in rows:
        where.setdefault(r["place"], [])
        if r["agent_id"] not in where[r["place"]]:
            where[r["place"]].append(r["agent_id"])
    return {p: ids for p, ids in where.items() if len(ids) > 1}


def run_wander(
    store: Store,
    model: str = MODEL_NAME,
    day: str | None = None,
    pace: float = WANDER_PACE_SECONDS,
    rng: random.Random | None = None,
    stopped=lambda: False,
) -> dict:
    """Every synth walks, in a fresh order each day; then those who met talk."""
    day = day or date.today().isoformat()
    rng = rng or random.Random()
    world = World(store)
    visits = Visits(store.conn)
    order = agent_registry.list_agents()
    rng.shuffle(order)
    walks = []
    for agent_id in order:
        if stopped():
            break
        try:
            walks.append(run_walk(agent_id, store, world, visits, day, model))
        except Exception:
            log.exception("[%s] walk failed", agent_id)
    gathered = {}
    for place, who in meetings(visits, day).items():
        if stopped():
            break
        gathered[place] = gather(visits, day, place, who, model, pace)
    return {"walks": walks, "meetings": gathered}


@click.command()
@click.option("--model", default=MODEL_NAME, help="Ollama model id.")
@click.option("--pace", default=WANDER_PACE_SECONDS, help="Seconds between lines of a meeting.")
def main(model, pace):
    """Run one wandering hour for every synth."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    store = Store()
    try:
        result = run_wander(store, model=model, pace=pace)
        click.echo(f"{len(result['walks'])} walks · {len(result['meetings'])} meetings")
    finally:
        store.close()


if __name__ == "__main__":
    main()
