"""Hypotheses and observations of a run, written as append-only JSON lines.

A hypothesis is registered before the run starts and is never edited. One registered after
the first step is kept but marked late, so a reader can tell prediction from hindsight.
An observation is either a measurement or an interpretation and says which.
"""

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from src.landscapes.canopy.mycelium.config import RunPaths

ObservationKind = Literal["observation", "interpretation"]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _append(path: Path, entry: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        f.write(json.dumps(entry) + "\n")


def _read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


class Ledger:
    """The record of what a run was expected to show and what it showed."""

    def __init__(self, paths: RunPaths):
        self.paths = paths

    def _started(self) -> bool:
        if not self.paths.state.exists():
            return False
        return json.loads(self.paths.state.read_text()).get("first_step_at") is not None

    def register_hypothesis(self, text: str, prediction: str, falsifier: str) -> dict:
        """Record a hypothesis with what would confirm and what would refute it."""
        if not (text.strip() and prediction.strip() and falsifier.strip()):
            raise ValueError("A hypothesis needs a statement, a prediction and a falsifier")
        entry = {
            "id": f"H{len(_read(self.paths.hypotheses)) + 1}",
            "registered_at": _now(),
            "late": self._started(),
            "text": text.strip(),
            "prediction": prediction.strip(),
            "falsifier": falsifier.strip(),
        }
        _append(self.paths.hypotheses, entry)
        return entry

    def record_observation(
        self,
        kind: ObservationKind,
        text: str,
        time_step: int,
        hypothesis_ids: list[str] | None = None,
    ) -> dict:
        """Record something seen (`observation`, with its numbers) or read into it (`interpretation`)."""
        if kind not in ("observation", "interpretation"):
            raise ValueError("kind must be 'observation' or 'interpretation'")
        if not text.strip():
            raise ValueError("An observation needs text")
        known = {h["id"] for h in self.hypotheses()}
        unknown = set(hypothesis_ids or []) - known
        if unknown:
            raise ValueError(f"Unknown hypotheses: {sorted(unknown)}")
        entry = {
            "at": _now(),
            "time_step": time_step,
            "kind": kind,
            "text": text.strip(),
            "hypotheses": hypothesis_ids or [],
        }
        _append(self.paths.observations, entry)
        return entry

    def hypotheses(self) -> list[dict]:
        return _read(self.paths.hypotheses)

    def observations(self) -> list[dict]:
        return _read(self.paths.observations)
