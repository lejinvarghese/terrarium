"""The tools Nyx uses to tend the Mycelium, as an MCP server over stdio.

Every call to ALIEN goes through the intervention guard, so Nyx can look, run and add, and can
never delete or overwrite. Time steps are not calculated here: the scheduled runner takes turns
on the GPU lock, so Nyx asks for a turn through `mycelium_run` and never steps the world directly.
"""

import asyncio
import base64
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from fastmcp import FastMCP  # noqa: E402

from src.landscapes.canopy.mycelium import config  # noqa: E402
from src.landscapes.canopy.mycelium.config import run_paths  # noqa: E402
from src.landscapes.canopy.mycelium.guard import GuardedAlien, InterventionRefused  # noqa: E402
from src.landscapes.canopy.mycelium.ledger import Ledger  # noqa: E402
from src.landscapes.canopy.mycelium.recorder import connect, newick, result_text  # noqa: E402
from src.landscapes.canopy.mycelium.runner import Runner  # noqa: E402

mcp = FastMCP("mycelium")

# Run control belongs to the runner, which holds the GPU lock while it calculates.
RUNNER_ONLY = {"run_simulation", "pause_simulation", "step_forward", "set_speed_limit"}
MAX_TURN_MINUTES = 30.0


def _guarded_call(run: str, tool: str, arguments: dict[str, Any], reason: str) -> Any:
    if tool in RUNNER_ONLY:
        raise InterventionRefused(
            f"{tool}: time steps are calculated by mycelium_run, which shares the GPU"
        )
    paths = run_paths(run)

    async def go() -> Any:
        async with connect(config.ALIEN_URL) as client:
            return await GuardedAlien(client, paths.interventions).call(
                tool, arguments, reason=reason
            )

    return asyncio.run(go())


def _save_images(run: str, result: Any) -> list[str]:
    folder = run_paths(run).root / "screenshots"
    folder.mkdir(parents=True, exist_ok=True)
    saved = []
    for part in getattr(result, "content", []) or []:
        data = getattr(part, "data", None)
        if data:
            mime = getattr(part, "mimeType", "image/jpeg")
            path = (
                folder
                / f"{len(list(folder.iterdir())) + 1:05d}.{'png' if 'png' in mime else 'jpg'}"
            )
            path.write_bytes(base64.b64decode(data))
            saved.append(str(path))
    return saved


@mcp.tool()
def mycelium_status(run: str) -> dict:
    """State of a run: time step, speed, last turn, and whether the ALIEN container is up."""
    runner = Runner(run)
    return {**runner.state(), "container_running": runner.container_running()}


@mcp.tool()
def mycelium_call(run: str, tool: str, arguments: dict | None = None, reason: str = "") -> dict:
    """Call an ALIEN tool through the guard: reads, additive edits and parameter changes.

    Deletes, overwrites, resets and mass edits are refused. Anything that changes the world needs
    a `reason`, which is logged with the call. Screenshots are saved and returned as file paths.
    """
    try:
        result = _guarded_call(run, tool, arguments or {}, reason)
    except InterventionRefused as exc:
        return {"refused": str(exc)}
    except Exception as exc:  # ALIEN reports invalid requests as tool errors
        return {"error": str(exc)}
    images = _save_images(run, result)
    return {"text": result_text(result) if not images else "", "images": images}


@mcp.tool()
def mycelium_run(run: str, minutes: float = 10.0) -> dict:
    """Let the world evolve for about `minutes`, in short turns that share the GPU with everything else."""
    return Runner(run).tick(min(max(minutes, 0.1), MAX_TURN_MINUTES))


@mcp.tool()
def mycelium_register_hypothesis(run: str, text: str, prediction: str, falsifier: str) -> dict:
    """Record a hypothesis before the run: the claim, what you expect to see, and what would refute it."""
    return Ledger(run_paths(run)).register_hypothesis(text, prediction, falsifier)


@mcp.tool()
def mycelium_record_observation(
    run: str, kind: str, text: str, time_step: int, hypothesis_ids: list[str] | None = None
) -> dict:
    """Record `observation` (what the numbers show) or `interpretation` (what you read into it)."""
    return Ledger(run_paths(run)).record_observation(kind, text, time_step, hypothesis_ids)  # type: ignore[arg-type]


@mcp.tool()
def mycelium_ledger(run: str) -> dict:
    """All hypotheses and observations of a run."""
    ledger = Ledger(run_paths(run))
    return {"hypotheses": ledger.hypotheses(), "observations": ledger.observations()}


@mcp.tool()
def mycelium_phylogeny(run: str) -> dict:
    """The family tree of lineages seen so far, as Newick text, with how many lineages it holds."""
    root = run_paths(run).root
    registry = root / "lineages.jsonl"
    count = len(registry.read_text().splitlines()) if registry.exists() else 0
    return {"lineages": count, "newick": newick(root) if count else ""}


if __name__ == "__main__":
    mcp.run()
