"""The council: at the end of the evening the synths decide whether to build something.

Several synths, in turn, each move to build a new cell - a name, a purpose, a kind, and
an existing cell to put it beside. The motions compete for the same few places on the
map. Everyone in the room ranks them, after naming their strongest doubt, and the ballots
are counted by instant runoff. The winner carries only when most of the room ends up
behind it and enough synths do in absolute terms; ranking nothing is a vote to keep the
places open. Motions that lose are remembered, so the same idea is not tabled again
straight away.

The motions and the ballots are posted into the evening's thread as they happen, so
the dashboard and the Discord relay show the deliberation like any other talk.
"""

import json
import logging
import random
import re
from collections.abc import Callable
from datetime import date

from src.landscapes.undergrowth import prompts
from src.landscapes.undergrowth.agents import agent_registry
from src.landscapes.undergrowth.config import (
    CAFE_NAME,
    COUNCIL_BALLOT_OPTIONS,
    COUNCIL_MIN_AYES,
    COUNCIL_OPTIONS,
    COUNCIL_RIVALS,
)
from src.landscapes.undergrowth.visits import DORMANT_DAYS, Visits
from src.landscapes.undergrowth.world import CELL_COUNT, KINDS, World, alike, slug

log = logging.getLogger("council")

LETTERS = "ABCDE"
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


def ballot_schema(keys: str) -> dict:
    """Doubt first, then the ranking: the objection is written before the vote is cast."""
    return {
        "type": "object",
        "properties": {
            "objection": {"type": "string"},
            "ranking": {"type": "array", "items": {"type": "string", "enum": list(keys)}},
            "reason": {"type": "string"},
        },
        "required": ["objection", "ranking", "reason"],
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


def _ranking(value, keys: str) -> list[str]:
    """The motion letters a ballot ranks, best first, each once. Anything else is dropped."""
    if isinstance(value, str):
        value = re.findall(r"[A-Za-z]", value)
    order: list[str] = []
    for item in value if isinstance(value, list) else []:
        key = str(item).strip().upper()[:1]
        if key in keys and key not in order:
            order.append(key)
    return order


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
    def _ask(self, agent: str, user: str, schema: dict, options: dict | None = None) -> dict | None:
        system = prompts.compose(self.cfg[agent], task=prompts.COUNCIL)
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        try:
            return _json(
                self.chat(self.model, messages, schema, options=options or COUNCIL_OPTIONS)
            )
        except Exception as exc:  # a failed generation voids the motion, never the evening
            log.warning("council call failed: %s", exc)
            return None

    def _map_notes(self) -> str:
        built = "\n".join(f"- {c['name']}: {_clip(c['purpose'], 70)}" for c in self.world.settled())
        left = self.world.slots_left()
        return (
            f"What the landscape already has:\n{built}\n{self._usage_notes()}"
            f"Places left on the map: {left} of {CELL_COUNT}. Each one spent is gone for good."
        )

    def _usage_notes(self) -> str:
        """How much each built cell is actually visited, and which have gone quiet."""
        today = date.today().isoformat()
        visits = Visits(self.world.conn)
        used = visits.usage(today)
        cells = [c for c in self.world.settled() if c["founded"] != "origin"]
        if not cells:
            return ""
        counts = ", ".join(f"{c['name']} {used.get(c['name'], 0)}" for c in cells)
        asleep = [c["name"] for c in visits.dormant(self.world.cells(), today)]
        out = f"Visits in the last {DORMANT_DAYS} days: {counts}.\n"
        if asleep:
            out += f"Dormant, with no visitor in {DORMANT_DAYS} days: {', '.join(asleep)}.\n"
        return out

    def _declined(self) -> str:
        lost: list[str] = []
        for p in self.world.proposals(6):
            if p["outcome"] != "carried":
                lost.append(p["name"])
            lost += [r["name"] for r in json.loads(p.get("rivals") or "[]")]
        lost = list(dict.fromkeys(lost))[:10]
        return f"Ideas the room already turned down: {', '.join(lost)}.\n" if lost else ""

    def _draft_prompt(self, agent: str, recap: str, tabled: list[dict]) -> str:
        interests = ", ".join((self.cfg[agent].get("interests") or [])[:4])
        rivals = "".join(f"- {m['name']}: {m['purpose']}\n" for m in tabled)
        against = f"Already tabled tonight, so do not repeat these:\n{rivals}" if rivals else ""
        return (
            f"{CAFE_NAME} is closing. Tonight's talk, in brief: {_clip(recap, 420)}\n\n"
            f"{self._map_notes()}\n{self._declined()}{against}\n"
            f"Your interests: {interests}.\n"
            "Propose ONE new cell to build, something the landscape does not have yet and "
            "that will still be worth having years from now, for the landscape, for the "
            "synths who live here and for those who come after. Your motion competes with "
            "others for the same few places, so make it concrete: a specific thing that "
            "happens there that happens nowhere else. A vague blend of fields wins no one. "
            "Reply as JSON: name (2-4 words), kind, purpose (one sentence), blurb (one vivid "
            "sentence describing how it looks), near (the name of an existing cell it should "
            "sit beside)."
        )

    def _ballot_prompt(self, motions: list[dict]) -> str:
        listing = "\n".join(
            f"{LETTERS[i]}. {m['name']} ({m['kind']}) - moved by {self.name[m['proposer']]}\n"
            f"   Purpose: {m['purpose']}\n   Look: {m['blurb']}"
            for i, m in enumerate(motions)
        )
        many = len(motions) > 1
        return (
            f"{'These motions compete' if many else 'This motion is tabled'} for a place on "
            f"the map. Only {self.world.slots_left()} of {CELL_COUNT} places remain, and each "
            "one spent is gone for good.\n\n"
            f"{listing}\n\n"
            "Think about what each is worth over the long run: to the landscape, to you, and "
            "to the synths yet to be born. It has already been checked that none of them "
            "repeats an existing cell, so do not count that in their favour.\n"
            "Reply as JSON, in this order: objection (the strongest doubt about the one you "
            "like best, in your own voice), ranking (the letters you would accept, best first; "
            "leave off any you would not want built, and leave it empty to keep the places "
            "open for something better), reason (one short sentence, never repeating the "
            "proposal)."
        )

    # -- the motions -------------------------------------------------------------
    def _valid(self, raw: dict | None, tabled: list[dict] = ()) -> dict | None:
        if not raw:
            return None
        name = _clip(str(raw.get("name", "")).strip(" .*\"'"), 36)
        purpose = _clip(str(raw.get("purpose", "")), 170)
        blurb = _clip(str(raw.get("blurb", "")), 200)
        kind = raw.get("kind") if raw.get("kind") in KINDS else None
        if len(name) < 3 or len(purpose.split()) < 4 or not blurb or not kind:
            return None
        taken = [*self.world.settled(), *tabled]
        if any(slug(c["name"]) == slug(name) for c in taken):
            return None
        if any(alike(purpose, c["purpose"]) for c in taken):
            return None
        near = str(raw.get("near") or "")
        return {
            "name": name,
            "kind": kind,
            "purpose": purpose,
            "blurb": blurb,
            "near": near if self.world.cell_named(near) else None,
        }

    def _speakers(self, present: list[str]) -> list[str]:
        """Whoever has had the floor fewest times lately goes first."""
        past: list[str] = []
        for p in self.world.proposals(20):
            past.append(p["proposer"])
            past += [r["proposer"] for r in json.loads(p.get("rivals") or "[]")]
        return sorted(present, key=lambda a: (past.count(a), self.rng.random()))

    def _motions(self, present: list[str], recap: str) -> list[dict]:
        """Up to COUNCIL_RIVALS different synths each table one motion, each seeing the others."""
        tabled: list[dict] = []
        for agent in self._speakers(present)[: COUNCIL_RIVALS + 2]:
            if len(tabled) == COUNCIL_RIVALS:
                break
            for _ in range(2):
                raw = self._ask(agent, self._draft_prompt(agent, recap, tabled), MOTION_SCHEMA)
                fields = self._valid(raw, tabled)
                if fields:
                    tabled.append({"proposer": agent, **fields})
                    break
        return tabled

    # -- the ballots -------------------------------------------------------------
    def _ballot(self, agent: str, motions: list[dict]) -> dict:
        keys = LETTERS[: len(motions)]
        raw = self._ask(
            agent, self._ballot_prompt(motions), ballot_schema(keys), COUNCIL_BALLOT_OPTIONS
        )
        raw = raw or {}
        return {
            "agent": agent,
            "ranking": _ranking(raw.get("ranking"), keys),
            "objection": _clip(str(raw.get("objection", "")), 140),
            "reason": _clip(str(raw.get("reason", "")), 160),
        }

    @staticmethod
    def carried(ayes: int, present: int) -> bool:
        return ayes >= COUNCIL_MIN_AYES and ayes * 2 > present

    @staticmethod
    def _behind(ballots: list[dict], live: list[str]) -> dict[str, list[str]]:
        """Who is behind each live motion: every ballot goes to its best choice still standing."""
        behind: dict[str, list[str]] = {k: [] for k in live}
        for ballot in ballots:
            choice = next((k for k in ballot["ranking"] if k in behind), None)
            if choice:
                behind[choice].append(ballot["agent"])
        return behind

    def _pick(self, behind: dict[str, list[str]], extreme) -> str:
        """A motion with the most (or, for `min`, fewest) ballots behind it; ties go to lot."""
        edge = extreme(len(v) for v in behind.values())
        return self.rng.choice([k for k, v in behind.items() if len(v) == edge])

    def _decided(self, behind: dict[str, list[str]], present: int) -> str | None:
        """The leader once one motion would carry or only one is left, otherwise None."""
        leader = self._pick(behind, max)
        return leader if len(behind) == 1 or self.carried(len(behind[leader]), present) else None

    def count(self, ballots: list[dict], keys: str, present: int) -> tuple[str, list[str]]:
        """Instant runoff. Returns the leading motion and the synths whose ballots end behind it.

        The weakest motion drops out each round and its ballots move to their next choice.
        Counting stops as soon as one motion would carry, or when one is left. A ballot with
        nothing left to rank is spent, and still counts as part of the room.
        """
        live = list(keys)
        while True:
            behind = self._behind(ballots, live)
            leader = self._decided(behind, present)
            if leader:
                return leader, behind[leader]
            live.remove(self._pick(behind, min))

    # -- the sitting -------------------------------------------------------------
    def convene(self, sid: int, day: str, present: list[str], recap: str, say, host) -> dict | None:
        """Hold tonight's vote, posting through `say(agent, text)` and `host(text)`."""
        if self.world.proposal_for(sid) or not self.world.frontier():
            return None
        motions = self._motions(present, recap)
        if not motions:
            return None
        host(
            f"The floor is open for motions on what to build next. {self.world.slots_left()} of "
            f"{CELL_COUNT} places remain, and each one spent is gone for good."
        )
        for i, motion in enumerate(motions):
            say(motion["proposer"], f"Motion {LETTERS[i]}: {motion['name']}. {motion['purpose']}")
        ballots = []
        for agent in present:
            ballot = self._ballot(agent, motions)
            ballots.append(ballot)
            say(agent, self._spoken(ballot, motions))
        return self._conclude(sid, day, present, motions, ballots, host)

    @staticmethod
    def _spoken(ballot: dict, motions: list[dict]) -> str:
        first = ballot["ranking"][0] if ballot["ranking"] else None
        vote = (
            f"{motions[LETTERS.index(first)]['name']} for me."
            if first
            else "None of these. Keep the places open."
        )
        doubt = f" My doubt: {ballot['objection']}" if ballot["objection"] else ""
        return f"{vote} {ballot['reason']}{doubt}".strip()

    @staticmethod
    def _votes(ballots: list[dict], backers: list[str]) -> list[dict]:
        """Each ballot as an aye or nay on the motion it ended up deciding."""
        return [
            {
                "agent": b["agent"],
                "vote": "aye" if b["agent"] in backers else "nay",
                "reason": b["reason"],
            }
            for b in ballots
        ]

    @staticmethod
    def _verdict(motion: dict, rivals: list[dict], backing: int, present: int, spot) -> str:
        tally = f"{backing} of {present}"
        if not spot:
            return f"No motion finds a majority. {motion['name']} led with {tally}; the places stay open."
        passed = f" {', '.join(m['name'] for m in rivals)} stay ideas." if rivals else ""
        return f"Carried, {tally}. {motion['name']} begins to rise on the map.{passed}"

    def _conclude(self, sid, day, present, motions, ballots, host) -> dict:
        keys = LETTERS[: len(motions)]
        leader, backers = self.count(ballots, keys, len(present))
        motion = motions[keys.index(leader)]
        rivals = [m for m in motions if m is not motion]
        votes = self._votes(ballots, backers)
        won = self.carried(len(backers), len(present))
        log.info(
            "council %s: %s, %d of %d behind it", day, motion["name"], len(backers), len(present)
        )
        pid = self.world.record(
            sid, day, motion, votes, "carried" if won else "rejected", rivals, ballots
        )
        spot = self.world.spot_for(motion["near"]) if won else None
        if spot:
            self.world.raise_cell(spot, motion, backers, day, pid)
        host(self._verdict(motion, rivals, len(backers), len(present), spot))
        outcome = "carried" if spot else "rejected"
        return {
            "outcome": outcome,
            "motion": motion,
            "cell": spot,
            "votes": votes,
            "rivals": rivals,
        }


def main(day: str | None, db: str | None) -> None:
    """Hold the council for an evening that has already happened and has no motion yet."""
    import click

    from src.landscapes.undergrowth import cell_art
    from src.landscapes.undergrowth.cafe import llm_chat
    from src.landscapes.undergrowth.cafe_store import CafeStore
    from src.landscapes.undergrowth.config import CAFE_HOST, LANDSCAPE_NAME, MODEL_NAME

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
