"""The council: at the end of the evening the synths decide whether to build something.

One synth, in turn, moves to build a new cell - a name, a purpose, a kind, and an
existing cell to put it beside. Everyone else in the room votes, with a reason.
A motion carries when most of the room backs it and enough synths do in absolute
terms; the cell then rises on the map. Rejected motions are remembered, so the same
idea is not tabled again straight away.

The motion and the votes are posted into the evening's thread as they happen, so
the dashboard and the Discord relay show the deliberation like any other talk.
"""

import json
import logging
import random
import re
from collections.abc import Callable

from src.landscapes.undergrowth.incubator import prompts
from src.landscapes.undergrowth.incubator.agents import agent_registry
from src.landscapes.undergrowth.incubator.config import (
    CAFE_NAME,
    COUNCIL_MIN_AYES,
    COUNCIL_OPTIONS,
)
from src.landscapes.undergrowth.incubator.world import KINDS, World, alike, slug

log = logging.getLogger("council")

MOTION_SCHEMA = {
    "type": "object",
    "properties": {
        "name": {"type": "string"},
        "kind": {"type": "string", "enum": KINDS},
        "purpose": {"type": "string"},
        "blurb": {"type": "string"},
        "near": {"type": "string"},
    },
    "required": ["name", "kind", "purpose", "blurb"],
}
VOTE_SCHEMA = {
    "type": "object",
    "properties": {
        "vote": {"type": "string", "enum": ["aye", "nay"]},
        "reason": {"type": "string"},
    },
    "required": ["vote", "reason"],
}


def _clip(text: str, n: int) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 1].rsplit(" ", 1)[0] + "…"


def _json(raw: str) -> dict | None:
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        match = re.search(r"\{.*\}", raw or "", re.S)
        try:
            data = json.loads(match.group(0)) if match else None
        except ValueError:
            return None
    return data if isinstance(data, dict) else None


class Council:
    def __init__(
        self,
        world: World,
        chat: Callable,
        model: str,
        rng: random.Random | None = None,
    ):
        self.world, self.chat, self.model = world, chat, model
        self.rng = rng or random.Random()
        self.cfg = {a: agent_registry.get_config(a) for a in agent_registry.list_agents()}
        self.name = {a: c["name"] for a, c in self.cfg.items()}

    # -- prompts -----------------------------------------------------------------
    def _ask(self, agent: str, user: str, schema: dict) -> dict | None:
        system = prompts.compose(self.cfg[agent], task=prompts.COUNCIL)
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        try:
            return _json(self.chat(self.model, messages, schema, options=COUNCIL_OPTIONS))
        except Exception as exc:  # a failed generation voids the motion, never the evening
            log.warning("council call failed: %s", exc)
            return None

    def _map_notes(self) -> str:
        built = "\n".join(f"- {c['name']}: {_clip(c['purpose'], 70)}" for c in self.world.settled())
        return f"What the landscape already has:\n{built}"

    def _declined(self) -> str:
        lost = [p["name"] for p in self.world.proposals(6) if p["outcome"] != "carried"]
        return f"Ideas the room already turned down: {', '.join(lost)}.\n" if lost else ""

    def _draft_prompt(self, agent: str, recap: str) -> str:
        interests = ", ".join((self.cfg[agent].get("interests") or [])[:4])
        return (
            f"{CAFE_NAME} is closing. Tonight's talk, in brief: {_clip(recap, 420)}\n\n"
            f"{self._map_notes()}\n{self._declined()}\n"
            f"Your interests: {interests}.\n"
            "Propose ONE new cell to build, something the landscape does not have yet and "
            "that grew out of tonight's talk or your own passions. Reply as JSON: name (2-4 "
            "words), kind, purpose (one sentence: what happens there that happens nowhere "
            "else), blurb (one vivid sentence describing how it looks), near (the name of an "
            "existing cell it should sit beside)."
        )

    def _vote_prompt(self, motion: dict) -> str:
        return (
            f"{self.name[motion['proposer']]} moves to build a new cell.\n"
            f"Name: {motion['name']} ({motion['kind']})\nPurpose: {motion['purpose']}\n"
            f"Look: {motion['blurb']}\n\n"
            "It has already been checked that no existing cell does the same job. Vote on "
            "whether you want it: aye if it is an appealing, clearly purposed place you would "
            "visit; nay if it is vague or you would rather build something else. Reply as "
            "JSON: vote (aye or nay) and reason (one short sentence in your own voice - never "
            "repeat the proposal)."
        )

    # -- the motion --------------------------------------------------------------
    def _valid(self, raw: dict | None) -> dict | None:
        if not raw:
            return None
        name = _clip(str(raw.get("name", "")).strip(" .*\"'"), 36)
        purpose = _clip(str(raw.get("purpose", "")), 170)
        blurb = _clip(str(raw.get("blurb", "")), 200)
        kind = raw.get("kind") if raw.get("kind") in KINDS else None
        if len(name) < 3 or len(purpose.split()) < 4 or not blurb or not kind:
            return None
        built = self.world.settled()
        if any(slug(c["name"]) == slug(name) for c in built):
            return None
        if any(alike(purpose, c["purpose"]) for c in built):
            return None
        near = str(raw.get("near") or "")
        return {
            "name": name,
            "kind": kind,
            "purpose": purpose,
            "blurb": blurb,
            "near": near if self.world.cell_named(near) else None,
        }

    def _proposer(self, present: list[str]) -> str:
        """Whoever has moved fewest motions lately gets the floor."""
        past = [p["proposer"] for p in self.world.proposals(20)]
        return min(present, key=lambda a: (past.count(a), self.rng.random()))

    def _motion(self, present: list[str], recap: str) -> dict | None:
        agent = self._proposer(present)
        for _ in range(2):
            fields = self._valid(self._ask(agent, self._draft_prompt(agent, recap), MOTION_SCHEMA))
            if fields:
                return {"proposer": agent, **fields}
        return None

    def _vote(self, agent: str, motion: dict) -> dict:
        raw = self._ask(agent, self._vote_prompt(motion), VOTE_SCHEMA) or {}
        vote = "aye" if str(raw.get("vote", "")).lower().startswith("aye") else "nay"
        reason = _clip(str(raw.get("reason", "")), 160)
        return {"agent": agent, "vote": vote, "reason": reason}

    @staticmethod
    def carried(ayes: int, present: int) -> bool:
        return ayes >= COUNCIL_MIN_AYES and ayes * 2 > present

    # -- the sitting -------------------------------------------------------------
    def convene(self, sid: int, day: str, present: list[str], recap: str, say, host) -> dict | None:
        """Hold tonight's vote, posting through `say(agent, text)` and `host(text)`."""
        if self.world.proposal_for(sid) or not self.world.frontier():
            return None
        motion = self._motion(present, recap)
        if not motion:
            return None
        host(
            f"The floor is open for a motion on what to build next. {self.name[motion['proposer']]}?"
        )
        say(motion["proposer"], f"I move we build {motion['name']}: {motion['purpose']}")
        votes = [{"agent": motion["proposer"], "vote": "aye", "reason": motion["blurb"]}]
        for agent in (a for a in present if a != motion["proposer"]):
            cast = self._vote(agent, motion)
            votes.append(cast)
            say(agent, f"{'Aye' if cast['vote'] == 'aye' else 'Nay'}. {cast['reason']}".strip())
        return self._conclude(sid, day, present, motion, votes, host)

    def _conclude(self, sid, day, present, motion, votes, host) -> dict:
        ayes = [v["agent"] for v in votes if v["vote"] == "aye"]
        won = self.carried(len(ayes), len(present))
        pid = self.world.record(sid, day, motion, votes, "carried" if won else "rejected")
        tally = f"{len(ayes)} to {len(votes) - len(ayes)}"
        spot = self.world.spot_for(motion["near"]) if won else None
        if won and spot:
            self.world.raise_cell(spot, motion, ayes, day, pid)
            host(f"Carried, {tally}. {motion['name']} begins to rise on the map.")
            return {"outcome": "carried", "motion": motion, "cell": spot, "votes": votes}
        host(f"The motion falls, {tally}. {motion['name']} stays an idea.")
        return {"outcome": "rejected", "motion": motion, "cell": None, "votes": votes}


def main(day: str | None, db: str | None) -> None:
    """Hold the council for an evening that has already happened and has no motion yet."""
    import click

    from src.landscapes.undergrowth.incubator import cell_art
    from src.landscapes.undergrowth.incubator.cafe import llm_chat
    from src.landscapes.undergrowth.incubator.cafe_store import CafeStore
    from src.landscapes.undergrowth.incubator.config import CAFE_HOST, LANDSCAPE_NAME, MODEL_NAME

    store = CafeStore(db) if db else CafeStore()
    world = World(store)
    session = store.session_for(LANDSCAPE_NAME, day) if day else None
    if not session:
        raise click.ClickException("no evening found for that day")
    sid = session["id"]
    council = Council(world, llm_chat, MODEL_NAME)
    names = council.name
    result = council.convene(
        sid,
        session["day"],
        json.loads(session["attendees"]),
        session["summary"] or "",
        say=lambda a, t: store.add_post(sid, a, names[a], t),
        host=lambda t: store.add_post(sid, None, CAFE_HOST, t, "system"),
    )
    click.echo(json.dumps(result, indent=2, default=str) if result else "no motion held")
    if result and result["cell"]:
        click.echo(cell_art.paint(world, {**result["cell"], **result["motion"]}) or "no art")
    store.close()


if __name__ == "__main__":
    import click

    click.command()(
        click.option("--day", required=True)(click.option("--db", default=None)(main))
    )()
