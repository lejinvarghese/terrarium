#!/usr/bin/env python3
"""Every synth's weekly night, one after another, until morning.

python -m src.landscapes.undergrowth.sleep.nightly

Whoever has waited longest goes first, so a night that runs out of time catches up on the next
one, a week later. Each synth trains in a process of its own: one that fails does not keep the others awake.
"""

import fcntl
import os
import signal
import subprocess
import sys
from datetime import datetime, time, timedelta

import click

from src.landscapes.undergrowth.agents import agent_registry
from src.landscapes.undergrowth.sleep.base import BASES, DEFAULT_BASE, ROOT, SLEEP_DIR
from src.landscapes.undergrowth.sleep.run import _start

TRAIN_MINUTES = 40  # going on from last week, over everything since
WHOLE_NIGHT = timedelta(minutes=55)  # one synth with its tests
FIRST_TRAIN_MINUTES = 100  # everything a synth ever lived, once
FIRST_NIGHT = timedelta(minutes=165)
LOG = "night.log"


def morning_after(now: datetime, until: str) -> datetime:
    """The next time the clock shows `until`."""
    end = datetime.combine(now.date(), time.fromisoformat(until))
    return end if end > now else end + timedelta(days=1)


def last_slept(agent_id: str) -> str:
    """When a synth last finished a night, tests and all; empty if it never has."""
    done = (SLEEP_DIR / agent_id).glob(f"*-{DEFAULT_BASE}/eval.json")
    return max((datetime.fromtimestamp(f.stat().st_mtime).isoformat() for f in done), default="")


def needs(agent_id: str) -> tuple[int, timedelta]:
    """Minutes of training, and the time the whole night takes."""
    if _start(agent_id, BASES[DEFAULT_BASE]):
        return TRAIN_MINUTES, WHOLE_NIGHT
    return FIRST_TRAIN_MINUTES, FIRST_NIGHT


def put_to_bed(agent_id: str, minutes: int, end: datetime) -> str:
    """One synth's night, stopped with everything it started if morning comes first."""
    cmd = [sys.executable, "-m", "src.landscapes.undergrowth.sleep.run", "--agent", agent_id]
    log = SLEEP_DIR / agent_id / LOG
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a") as fh:
        ran = subprocess.Popen(
            [*cmd, "--minutes", str(minutes)],
            cwd=ROOT,
            stdout=fh,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            code = ran.wait(timeout=max(1, (end - datetime.now()).total_seconds()))
        except subprocess.TimeoutExpired:
            os.killpg(ran.pid, signal.SIGKILL)
            ran.wait()
            return "stopped by the morning"
    return "slept" if code == 0 else f"failed ({code}), see {log}"


def sleep_all(agents: list[str], end: datetime) -> dict[str, str]:
    out = {}
    for agent_id in sorted(agents, key=last_slept):
        minutes, takes = needs(agent_id)
        if datetime.now() + takes > end:
            out[agent_id] = "left for tomorrow"
        else:
            out[agent_id] = put_to_bed(agent_id, minutes, end)
        click.echo(f"{datetime.now():%H:%M} {agent_id} {out[agent_id]}")
    return out


@click.command()
@click.option("--until", default="05:30", help="Everything ends by this time.")
@click.option("--agent", "agents", multiple=True, type=click.Choice(agent_registry.list_agents()))
def main(until, agents):
    """Only one night runs at a time."""
    SLEEP_DIR.mkdir(parents=True, exist_ok=True)
    with (SLEEP_DIR / "nightly.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise click.ClickException("a night is already under way") from None
        now = datetime.now()
        click.echo(f"{now:%Y-%m-%d %H:%M} good night")
        sleep_all(list(agents) or agent_registry.list_agents(), morning_after(now, until))


if __name__ == "__main__":
    main()
