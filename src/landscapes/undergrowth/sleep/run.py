#!/usr/bin/env python3
"""One synth's night: gather, train, register, test, and wake on the result unless it does harm.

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
from src.landscapes.undergrowth.sleep.evaluate import evaluate, harm, scenarios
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
        f"{day['repeat_rate']:.0%} repeated, {day['prose_rate']:.0%} typed as prose, "
        f"{day['on_goal']} of {len(day['log'])} began with the goal"
    )


def _gather(agent_id: str, base: BaseModel, folder) -> None:
    examples = build(agent_id)
    with (folder / "examples.jsonl").open("w") as fh:
        fh.writelines(json.dumps(e, ensure_ascii=False) + "\n" for e in examples)
    _say("data", describe(examples))
    render_file(base, examples, folder / "rendered.jsonl")


def _previous(agent_id: str, base: BaseModel) -> str | None:
    """The LoRA the synth runs on now, if it is of the same base."""
    now = registry.load().get(agent_id, {})
    return now["tag"] if now.get("base") == base.key else None


def _test(agent_id: str, base: BaseModel, tag: str, folder) -> tuple[list[str], list[str]]:
    """What the new model does clearly worse than the plain base or the last LoRA, and what
    the last LoRA does clearly worse than the plain base."""
    cases = scenarios(agent_id)
    models = {"plain": base.tag, "lora": tag}
    last = _previous(agent_id, base)
    if last:
        models["last"] = last
    results = {
        k: {**evaluate(m, cases), "rehearsal": rehearse(agent_id, m)} for k, m in models.items()
    }
    for k, result in results.items():
        _say(k, _brief(result))
    (folder / "eval.json").write_text(json.dumps(results, indent=2, ensure_ascii=False))
    known = _quiz(agent_id, base, tag, folder)
    new = results["lora"]
    worse = sorted({w for k in results if k != "lora" for w in harm(new, results[k])})
    _remember(agent_id, tag, {k: _numbers(r) for k, r in results.items()}, known, worse)
    return worse, harm(results["last"], results["plain"]) if last else []


def _numbers(result: dict) -> dict:
    day = {k: v for k, v in result["rehearsal"].items() if k != "log"}
    return {"score": result["score"], **day}


def _remember(agent_id: str, tag: str, scores: dict, known: dict, worse: list[str]) -> None:
    """One line a night in the synth's history, to follow its progress over months."""
    line = {"night": date.today().isoformat(), "tag": tag, **scores, "quiz": known, "worse": worse}
    with (SLEEP_DIR / agent_id / "history.jsonl").open("a") as fh:
        fh.write(json.dumps(line) + "\n")


def _quiz(agent_id: str, base: BaseModel, tag: str, folder) -> dict:
    """What the synth knows of its world, from memory and with the facts in front of it."""
    plain, tuned = quiz(agent_id, base.tag), quiz(agent_id, tag)
    (folder / "quiz.md").write_text(side_by_side(plain, tuned))
    (folder / "quiz.json").write_text(
        json.dumps({"plain": plain, "lora": tuned}, indent=2, ensure_ascii=False)
    )
    known = {"plain": plain["choices"], "lora": tuned["choices"]}
    _say("quiz", known)
    return known


def _new_folder(agent_id: str, base: BaseModel):
    """A label and folder of tonight's own. A second run in a day is numbered, so it never
    replaces a model the synth may be running on."""
    today = date.today().isoformat()
    for n in range(1, 100):
        label = today if n == 1 else f"{today}-{n}"
        folder = SLEEP_DIR / agent_id / f"{label}-{base.key}"
        if not folder.exists():
            folder.mkdir(parents=True)
            return label, folder
    raise RuntimeError(f"{agent_id} has had too many nights today")


def _wake(agent_id, night_label, tag, base: BaseModel, worse: list, last_worse: list) -> None:
    """On the new LoRA; else the last one; else, if that does harm too, the plain base."""
    if not worse:
        registry.attach(agent_id, night_label, tag, base.key)
    elif last_worse:
        _say("taken off", f"the last LoRA too: {', '.join(last_worse)}")
        registry.detach(agent_id)


def night(agent_id: str, base: BaseModel, steps, minutes: float, offload: bool, wake: bool) -> None:
    today, folder = _new_folder(agent_id, base)
    serve.ensure_base(base)
    serve.ensure_weights(base)
    _gather(agent_id, base, folder)
    report = _train(base, folder, steps, minutes, offload)
    _say("training", {k: v for k, v in report.items() if k != "log"})
    morning(agent_id, base, today, folder, wake)


def morning(agent_id: str, base: BaseModel, today: str, folder, wake: bool) -> None:
    """Register what a night trained, test it, and choose what the synth wakes as."""
    tag = serve.register(agent_id, base, today, folder / "adapter")
    _say("registered", tag)

    worse, last_worse = _test(agent_id, base, tag, folder)
    if worse:
        _say("held back", ", ".join(worse))
    if wake:
        registry.set_plain(base.tag)
        _wake(agent_id, today, tag, base, worse, last_worse)
    serve.prune(agent_id)
    _say("runs on", registry.model_for(agent_id))


@click.command()
@click.option("--agent", type=click.Choice(agent_registry.list_agents()), required=True)
@click.option("--base", type=click.Choice(list(BASES)), default=DEFAULT_BASE)
@click.option("--steps", type=int, help="Optimizer steps; a full night if not given.")
@click.option("--minutes", default=40.0, help="Stop training after this long.")
@click.option("--offload/--no-offload", default=True, help="Keep activations in CPU memory.")
@click.option("--again", help="Only register and test this earlier night, such as 2026-12-29.")
@click.option("--wake/--no-wake", default=True, help="Attach the LoRA unless it does harm.")
def main(agent, base, steps, minutes, offload, again, wake):
    """Synths keep running on the default base: a LoRA for another one is only tried out."""
    wake = wake and base == DEFAULT_BASE
    if again:
        morning(agent, BASES[base], again, SLEEP_DIR / agent / f"{again}-{base}", wake)
    else:
        night(agent, BASES[base], steps, minutes, offload, wake)


if __name__ == "__main__":
    main()
