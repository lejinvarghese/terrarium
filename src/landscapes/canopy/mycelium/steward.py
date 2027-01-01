"""Nyx tends the Mycelium: she sets her hypotheses, checks in on the run and briefs Sage.

Each step starts a Claude agent with her persona, the Mycelium tools and the existing Terrarium
tools, the same way the other scheduled agent jobs run. The prompts fix the rules of the cell:
steering is additive and logged, hypotheses come before results, and a measurement is kept apart
from what is read into it. Nothing is sent to the user unless `--send` is given.
"""

import json
import subprocess
import sys
import tempfile
import uuid
from datetime import datetime
from pathlib import Path

import click

from src.landscapes.canopy.mycelium import config
from src.landscapes.canopy.mycelium.config import run_paths

SERVER = Path(__file__).with_name("server.py")
AGENT_TIMEOUT_SECONDS = 1800

RULES = """\
You tend the Mycelium, a sealed artificial-life world (ALIEN) that only the Canopy knows about.
The run is called `{run}`. Use the mycelium_* tools for it.

Rules of the cell:
- Steering is additive only: you may add new creatures, genomes, habitats and mutations, and you
  may never delete, overwrite, reset or mass-edit existing material. The tools refuse those.
  Every change needs a `reason`. Steer only when the world would otherwise stall or die out, and
  say why in the reason. The aim is to become hands-off.
- Time steps are calculated by `mycelium_run`, which shares the GPU. Do not try to step the world
  any other way.
- Hypotheses come before results. Never edit one; a late one is marked late.
- Keep what the numbers show (kind `observation`, with the numbers) apart from what you read
  into it (kind `interpretation`).
- ALIEN has no explicit fitness function: survival and reproduction under limited energy is the
  only selection. Do not tune parameters to make the world look better.
- Write notes for your future self with add_memory(agent_id="nyx"), starting each with
  "[MYCELIUM {run}]". Do not send anything to the user.
"""

HYPOTHESES_TASK = """\
Before the run starts, state your hypotheses. First call mycelium_status and mycelium_call with
tool get_statistics and get_simulation_info to see the world, and mycelium_ledger to see what is
already registered. Then register 3 to 5 hypotheses with mycelium_register_hypothesis. Each needs
the claim, the concrete prediction (with a number or a direction), and what would refute it.
Candidates you may use or replace: does adaptation plateau, and when; do lineages diversify, and
does diversity collapse under pressure; does the mutation rate itself change; does anything new
appear that was not in the starting world. Finish with a three-line summary of what you expect.
"""

CHECKIN_TASK = """\
Daily check-in. Call mycelium_status, then read the state of the world with get_statistics. If the
world has not advanced in the last day, call mycelium_run for about 10 minutes. Compare with the
previous observations (mycelium_ledger) and your earlier notes (search_memory). Record what the
numbers show with mycelium_record_observation (kind observation) and, separately, any reading of
them (kind interpretation), and link the hypotheses they bear on. Steer only if you must, and then
only by adding. Save one short note to memory. Finish with a five-line summary.
"""

BRIEF_TASK = """\
Write the weekly brief for Sage. Call mycelium_ledger and get_statistics, and mycelium_phylogeny.
Write: what the numbers show (with the numbers), which hypotheses they support or refute, what
surprised you, and what you are unsure of. Keep observation and interpretation in separate
sections. Under 400 words. Reply with the brief only.
"""

SAGE_ASK = """\
Nyx tends a sealed artificial-life world called the Mycelium. Her brief for this week is below.
Read it as a thoughtful sceptic. Ask her 3 to 5 questions that would sharpen or challenge the
reading, and point out anything that looks like an interpretation passed off as an observation.
Reply with the questions only.

--- Nyx's brief ---
{brief}
"""

NYX_ANSWER = """\
Sage has read your brief and asks:

{questions}

Answer each question briefly and honestly. Use the tools if you need a number. Say "I don't know"
where that is the truth. Reply with the answers only.
"""

SAGE_MEANING = """\
Here is Nyx's brief, your questions and her answers. Write one paragraph of meaning for the
household: what this week in the Mycelium tells us, what it does not, and what to watch next.
Plain words, no jargon, under 150 words. Reply with the paragraph only.

--- Brief ---
{brief}

--- Your questions ---
{questions}

--- Nyx's answers ---
{answers}
"""


def mcp_config(path: Path) -> Path:
    """Write the MCP config that adds the Mycelium tools next to the agent's usual ones."""
    root = Path(__file__).resolve().parents[4]
    config_json = {
        "mcpServers": {
            "mycelium": {
                "command": "uv",
                "args": ["run", "--project", str(root), "python", str(SERVER)],
            }
        }
    }
    path.write_text(json.dumps(config_json))
    return path


def persona(agent: str) -> str:
    """The persona prompt of `agent`, built in the main checkout where the agent files live."""
    return subprocess.run(
        ["uv", "run", "python", "-m", "src.engine.build_prompt", agent],
        cwd=config.MAIN,
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def partner_note(partner: str | None) -> str:
    """The sentence that tells an agent a second run exists, started from the same world."""
    if not partner:
        return ""
    return (
        f"\nA paired run, `{partner}`, started from the same world and differs in its parameters "
        f"(see mycelium_status for both). Compare the two; the tools take either run name."
    )


def ask(agent: str, task: str, run: str, rules: bool = True) -> str:
    """Run `agent` once on `task` and return its reply."""
    prompt = (RULES.format(run=run) + "\n" if rules else "") + task
    with tempfile.TemporaryDirectory() as tmp:
        cfg = mcp_config(Path(tmp) / "mycelium.mcp.json")
        result = subprocess.run(
            [
                "claude", "-p", "--dangerously-skip-permissions", "--session-id", str(uuid.uuid4()),
                "--mcp-config", str(cfg), prompt,
            ],
            input=persona(agent),
            cwd=config.MAIN,
            capture_output=True,
            text=True,
            timeout=AGENT_TIMEOUT_SECONDS,
        )  # fmt: skip
    if result.returncode != 0:
        raise RuntimeError(f"{agent} failed ({result.returncode}): {result.stderr[-500:]}")
    return result.stdout.strip()


def write_report(run: str, brief: str, questions: str, answers: str, meaning: str) -> Path:
    """Save the weekly report: Nyx's facts, the exchange with Sage, and Sage's paragraph."""
    folder = run_paths(run).root / "reports"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{datetime.now():%Y-%m-%d}.md"
    path.write_text(
        f"# Mycelium, run {run}, {datetime.now():%Y-%m-%d}\n\n"
        f"## What Nyx saw\n\n{brief}\n\n"
        f"## What Sage asked\n\n{questions}\n\n"
        f"## What Nyx answered\n\n{answers}\n\n"
        f"## What it means (Sage)\n\n{meaning}\n"
    )
    return path


@click.group()
def main() -> None:
    """Nyx's steps for tending the Mycelium."""


@main.command()
@click.argument("run")
@click.option("--partner", default=None, help="The paired run to compare against.")
def hypotheses(run: str, partner: str | None) -> None:
    """Nyx registers her hypotheses before the run starts."""
    click.echo(ask("nyx", HYPOTHESES_TASK + partner_note(partner), run))


@main.command()
@click.argument("run")
@click.option("--partner", default=None, help="The paired run to compare against.")
def checkin(run: str, partner: str | None) -> None:
    """Nyx's daily check-in on the run."""
    click.echo(ask("nyx", CHECKIN_TASK + partner_note(partner), run))


@main.command()
@click.argument("run")
@click.option("--partner", default=None, help="The paired run to compare against.")
def report(run: str, partner: str | None) -> None:
    """Nyx briefs Sage, they talk it through, and the report is saved."""
    brief = ask("nyx", BRIEF_TASK + partner_note(partner), run)
    questions = ask("sage", SAGE_ASK.format(brief=brief), run, rules=False)
    answers = ask("nyx", NYX_ANSWER.format(questions=questions), run)
    meaning = ask(
        "sage",
        SAGE_MEANING.format(brief=brief, questions=questions, answers=answers),
        run,
        rules=False,
    )
    click.echo(str(write_report(run, brief, questions, answers, meaning)))


if __name__ == "__main__":
    sys.exit(main())
