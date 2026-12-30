"""Which model each synth wakes up as.

One JSON file. A synth without a LoRA, or whose LoRA was trained for another
base, runs on the landscape's plain model.
"""

import json
import os
from contextlib import contextmanager
from pathlib import Path

from src.landscapes.undergrowth.config import MODEL_NAME
from src.landscapes.undergrowth.sleep.base import BASES, DEFAULT_BASE, SLEEP_DIR

REGISTRY = SLEEP_DIR / "registry.json"
ASLEEP = SLEEP_DIR / "asleep"  # there while a LoRA trains, with the id of the process


@contextmanager
def sleeping(path: Path = ASLEEP):
    """While a synth trains, the GPU is taken and none of them can answer."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(os.getpid()))
    try:
        yield
    finally:
        path.unlink(missing_ok=True)


def asleep(path: Path = ASLEEP) -> bool:
    """Whether a LoRA is training now. A note left behind by a run that died does not count."""
    try:
        os.kill(int(path.read_text()), 0)
    except (OSError, ValueError):
        return False
    return True


def load(path: Path = REGISTRY) -> dict:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def attach(agent_id: str, night: str, tag: str, base: str, path: Path = REGISTRY) -> None:
    _save({**load(path), agent_id: {"night": night, "tag": tag, "base": base}}, path)


def detach(agent_id: str, path: Path = REGISTRY) -> None:
    """Back to the plain model. The LoRA itself is kept."""
    _save({k: v for k, v in load(path).items() if k != agent_id}, path)


def _save(entries: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = path.with_suffix(".tmp")
    fresh.write_text(json.dumps(entries, indent=2))
    fresh.replace(path)  # a synth starting up never reads half a file


def set_plain(tag: str, path: Path = REGISTRY) -> None:
    """What synths without a LoRA run on: the base with its chat template corrected."""
    _save({**load(path), "plain": {"tag": tag}}, path)


def model_for(agent_id: str, asked: str = MODEL_NAME, path: Path = REGISTRY) -> str:
    """The synth's own model; a model asked for by name on the command line wins."""
    if asked != MODEL_NAME:
        return asked
    if BASES[DEFAULT_BASE].ollama != MODEL_NAME:
        return asked
    known = load(path)
    entry = known.get(agent_id)
    if entry and entry["base"] == DEFAULT_BASE:
        return entry["tag"]
    return known.get("plain", {}).get("tag", asked)
