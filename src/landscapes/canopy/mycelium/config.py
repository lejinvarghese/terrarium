"""Where the Mycelium keeps its runs and how its ALIEN container is started."""

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]


def _main_checkout(root: Path) -> Path:
    """The main checkout of the repository, which is `root` itself unless `root` is a linked worktree."""
    try:
        common = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--path-format=absolute", "--git-common-dir"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        return Path(common).parent
    except (OSError, subprocess.CalledProcessError):
        return root


MAIN = _main_checkout(ROOT)
RUN_ROOT = Path(os.getenv("MYCELIUM_RUNS", MAIN / "data" / "mycelium"))
ALIEN_HOME = Path(os.getenv("ALIEN_HOME", MAIN.parent / "alien"))
ALIEN_URL = os.getenv("ALIEN_MCP_URL", "http://127.0.0.1:8765/mcp")
IMAGE = "alien-build:cuda12.6"
CONTAINER = "mycelium-alien"

# Steps per turn on the GPU. A turn is short so that other inference waits at most one turn.
DEFAULT_CHUNK_STEPS = int(os.getenv("MYCELIUM_CHUNK_STEPS", "2000"))
# Seconds a turn waits for the GPU before giving up and leaving the world paused.
LOCK_TIMEOUT_SECONDS = float(os.getenv("MYCELIUM_LOCK_TIMEOUT", "600"))
# Free VRAM (MiB) that must remain for other work while ALIEN runs.
VRAM_RESERVE_MIB = int(os.getenv("MYCELIUM_VRAM_RESERVE_MIB", "1500"))


@dataclass(frozen=True)
class RunPaths:
    """The files of one run, all inside one directory under RUN_ROOT."""

    root: Path

    @property
    def hypotheses(self) -> Path:
        return self.root / "hypotheses.jsonl"

    @property
    def observations(self) -> Path:
        return self.root / "observations.jsonl"

    @property
    def interventions(self) -> Path:
        return self.root / "interventions.jsonl"

    @property
    def state(self) -> Path:
        return self.root / "state.json"

    @property
    def checkpoints(self) -> Path:
        return self.root / "checkpoints"

    def ensure(self) -> "RunPaths":
        self.checkpoints.mkdir(parents=True, exist_ok=True)
        return self


def run_paths(name: str) -> RunPaths:
    """Paths of the run called `name`; the name may only contain letters, digits, `-` and `_`."""
    if not name or not all(c.isalnum() or c in "-_" for c in name):
        raise ValueError(f"Invalid run name: {name!r}")
    return RunPaths(RUN_ROOT / name)
