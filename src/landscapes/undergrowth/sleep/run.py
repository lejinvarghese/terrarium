#!/usr/bin/env python3
"""One synth's night: gather, train, register, test, and wake on the result if it is better.

python -m src.landscapes.undergrowth.sleep.run --agent A005
"""

import json
import os
import subprocess
from datetime import date

import click

from src.core.gpu_lock import gpu_lock
from src.landscapes.undergrowth.agents import agent_registry
from src.landscapes.undergrowth.sleep import registry, serve
from src.landscapes.undergrowth.sleep.base import (
    BASES,
    DEFAULT_BASE,
    SLEEP_DIR,
    TRAIN_PYTHON,
    BaseModel,
)
from src.landscapes.undergrowth.sleep.dataset import build, describe
from src.landscapes.undergrowth.sleep.evaluate import evaluate, passes, scenarios
from src.landscapes.undergrowth.sleep.quiz import quiz, side_by_side
from src.landscapes.undergrowth.sleep.rehearse import rehearse
from src.landscapes.undergrowth.sleep.render import render_file


def _train(base: BaseModel, folder, steps: int | None, minutes: float, offload: bool) -> dict:
    trainer = SLEEP_DIR.parents[1] / "src/landscapes/undergrowth/sleep/train.py"
    cmd = [str(TRAIN_PYTHON), str(trainer), "--data", str(folder / "rendered.jsonl")]
    cmd += ["--out", str(folder / "adapter"), "--base", json.dumps(base.as_dict())]
    cmd += ["--minutes", str(minutes), *(["--steps", str(steps)] if steps else [])]
    if offload:
        cmd.append("--offload")
    with gpu_lock():
        serve.unload()
        with (folder / "train.log").open("w") as log:
            env = {**os.environ, "HF_HUB_OFFLINE": "1"}
            subprocess.run(cmd, check=True, stdout=log, stderr=subprocess.STDOUT, env=env)
    return json.loads((folder / "adapter" / "report.json").read_text())


def _say(what: str, detail: object = "") -> None:
    click.echo(click.style(f"{what:<10}", fg="cyan") + str(detail))


def _brief(result: dict) -> str:
    kinds = ", ".join(f"{k} {v}" for k, v in result["by_kind"].items())
    day = result["rehearsal"]
    return (
        f"{result['score']:.0%} ({kinds}) · whole days: {day['calls']} calls, "
        f"{day['repeat_rate']:.0%} repeated, {day['prose_rate']:.0%} typed as prose"
    )


def _gather(agent_id: str, base: BaseModel, folder) -> None:
    examples = build(agent_id)
    with (folder / "examples.jsonl").open("w") as fh:
        fh.writelines(json.dumps(e, ensure_ascii=False) + "\n" for e in examples)
    _say("data", describe(examples))
    render_file(base, examples, folder / "rendered.jsonl")


def _test(agent_id: str, tag: str, folder) -> bool:
    """Whether the new model is at least as good as what the synth runs on now."""
    current = registry.load().get(agent_id, {}).get("tag")
    old = current if current and current != tag else BASES[DEFAULT_BASE].tag
    cases = scenarios(agent_id)
    before, after = ({**evaluate(m, cases), "rehearsal": rehearse(agent_id, m)} for m in (old, tag))
    _say("before", _brief(before))
    _say("after", _brief(after))
    (folder / "eval.json").write_text(
        json.dumps({"before": before, "after": after}, indent=2, ensure_ascii=False)
    )
    _quiz(agent_id, tag, folder)
    return passes(after, before)


def _quiz(agent_id: str, tag: str, folder) -> None:
    """What the synth knows of its world: base and context, then LoRA and context."""
    base, tuned = quiz(agent_id, BASES[DEFAULT_BASE].tag), quiz(agent_id, tag)
    (folder / "quiz.md").write_text(side_by_side(base, tuned))
    (folder / "quiz.json").write_text(
        json.dumps({"base": base, "lora": tuned}, indent=2, ensure_ascii=False)
    )
    _say("quiz", f"base {base['score']:.0%}, with LoRA {tuned['score']:.0%} (see quiz.md)")


def night(agent_id: str, steps: int, minutes: float, offload: bool, wake: bool) -> bool:
    base, today = BASES[DEFAULT_BASE], date.today().isoformat()
    folder = SLEEP_DIR / agent_id / today
    folder.mkdir(parents=True, exist_ok=True)

    serve.ensure_base(base)
    _gather(agent_id, base, folder)
    report = _train(base, folder, steps, minutes, offload)
    _say("training", {k: v for k, v in report.items() if k != "log"})
    tag = serve.register(agent_id, base, today, folder / "adapter")
    _say("registered", tag)

    wakes = _test(agent_id, tag, folder) and wake
    if wakes:
        registry.attach(agent_id, today, tag, base.key)
        serve.prune(agent_id)
    _say("woke on", tag if wakes else "what it had before")
    return wakes


@click.command()
@click.option("--agent", type=click.Choice(agent_registry.list_agents()), required=True)
@click.option("--steps", type=int, help="Optimizer steps; one pass over the data if not given.")
@click.option("--minutes", default=30.0, help="Stop training after this long.")
@click.option("--offload/--no-offload", default=True, help="Keep activations in CPU memory.")
@click.option("--wake/--no-wake", default=True, help="Attach the LoRA if it passes.")
def main(agent, steps, minutes, offload, wake):
    night(agent, steps, minutes, offload, wake)


if __name__ == "__main__":
    main()
