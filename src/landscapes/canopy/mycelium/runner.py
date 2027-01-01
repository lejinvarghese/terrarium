"""Runs ALIEN for the Mycelium in short turns on the shared GPU.

ALIEN lives in a Docker container started from the fork's build. The simulation stays paused
between turns. A turn takes the first-come-first-served GPU lock, calculates a chunk of time
steps, releases the lock and records the statistics, so other inference waits at most one turn.
Between turns the runner backs off when the GPU has too little free memory.
"""

import asyncio
import json
import logging
import subprocess
import time
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import click

from src.core.gpu_lock import gpu_lock
from src.landscapes.canopy.mycelium import config
from src.landscapes.canopy.mycelium.config import RunPaths, run_paths
from src.landscapes.canopy.mycelium.recorder import (
    StatsRecorder,
    connect,
    parse_statistics,
    result_text,
)

log = logging.getLogger("mycelium")

# A turn aims at this many seconds of GPU time; the chunk of steps adapts to the measured speed.
TARGET_TURN_SECONDS = 20.0
MIN_CHUNK_STEPS = 100
MAX_CHUNK_STEPS = 200_000
BACKOFF_SECONDS = 30.0

ClientFactory = Callable[[], AbstractAsyncContextManager[Any]]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def free_vram_mib() -> int | None:
    """Free memory of the first GPU in MiB, or None when it cannot be read."""
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        ).stdout
        return int(out.strip().splitlines()[0])
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


def next_chunk(current: int, steps_per_second: float | None) -> int:
    """The chunk of steps whose turn should last about TARGET_TURN_SECONDS."""
    if not steps_per_second or steps_per_second <= 0:
        return current
    return int(min(MAX_CHUNK_STEPS, max(MIN_CHUNK_STEPS, steps_per_second * TARGET_TURN_SECONDS)))


class Runner:
    """One run: the ALIEN container, its recorder, its checkpoints and its state file."""

    def __init__(
        self,
        name: str,
        client_factory: ClientFactory | None = None,
        lock_path: Path | None = None,
        paths: RunPaths | None = None,
        port: int | None = None,
    ) -> None:
        self.name = name
        self.paths = (paths or run_paths(name)).ensure()
        self.port = port or int(self.state().get("port") or config.DEFAULT_PORT)
        self.container = f"mycelium-{name}"
        self.url = f"http://127.0.0.1:{self.port}/mcp"
        self.client_factory = client_factory or (lambda: connect(self.url))
        self.lock_kwargs = {"path": lock_path} if lock_path else {}

    def state(self) -> dict[str, Any]:
        return json.loads(self.paths.state.read_text()) if self.paths.state.exists() else {}

    def _save_state(self, **changes: Any) -> dict[str, Any]:
        state = {**self.state(), **changes}
        self.paths.state.write_text(json.dumps(state, indent=2))
        return state

    def binary(self) -> Path:
        """The alien-cli the Docker build produced in the fork checkout."""
        found = sorted((config.ALIEN_HOME / "build-docker").glob("**/alien-cli"))
        if not found:
            raise FileNotFoundError(
                f"No alien-cli under {config.ALIEN_HOME}/build-docker; run docker/build/build.sh"
            )
        return found[0]

    def container_running(self) -> bool:
        out = subprocess.run(
            ["docker", "ps", "--filter", f"name=^{self.container}$", "--format", "{{.Names}}"],
            capture_output=True,
            text=True,
        ).stdout
        return self.container in out.split()

    def start_container(self) -> None:
        """Start ALIEN with its MCP server, on the host network so the server is reachable locally."""
        if self.container_running():
            return
        binary = self.binary()
        subprocess.run(["docker", "rm", "-f", self.container], capture_output=True)
        uid_gid = f"{subprocess.check_output(['id', '-u']).decode().strip()}:{subprocess.check_output(['id', '-g']).decode().strip()}"
        inside = Path("/alien") / binary.parent.relative_to(config.ALIEN_HOME)
        subprocess.run(
            [
                "docker", "run", "-d", "--name", self.container, "--gpus", "all", "--network", "host",
                "--user", uid_gid, "-e", "HOME=/tmp", "-e", "NVIDIA_DRIVER_CAPABILITIES=all",
                "-v", f"{config.ALIEN_HOME}:/alien", "-v", f"{config.RUN_ROOT}:/runs",
                "-w", str(inside), config.IMAGE, "./alien-cli", "--mcp", "--mcp-port", str(self.port),
            ],
            check=True,
        )  # fmt: skip
        self._save_state(port=self.port, container=self.container)

    def stop_container(self) -> None:
        subprocess.run(["docker", "stop", self.container], capture_output=True)
        subprocess.run(["docker", "rm", self.container], capture_output=True)

    async def setup(self, spec: dict[str, Any]) -> dict[str, Any]:
        """Load the starting world before the first step, as the privileged setup of a run.

        `spec` has `preset` (a text the name of an ALIEN project simulation contains) and an
        optional `parameters` list of {path, value[, color]} changes. It is saved with the run.
        """
        async with self.client_factory() as client:
            listing = await client.call_tool(
                "list_network_resources",
                {
                    "resource_type": "simulation",
                    "workspace": "alien_project",
                    "filter": spec["preset"],
                    "max_results": 20,
                },
            )
            resource = self._pick_resource(listing, spec["preset"])
            await client.call_tool("download_network_resource", {"resource_id": resource})
            if spec.get("parameters"):
                await client.call_tool("set_parameters", {"changes": spec["parameters"]})
            await client.call_tool("pause_simulation", {})
        self._save_state(spec=spec, resource_id=resource, prepared_at=_now())
        return self.state()

    @staticmethod
    def _pick_resource(listing: Any, preset: str) -> str:
        text = result_text(listing)
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Unreadable resource list: {text[:200]}") from exc
        items = data if isinstance(data, list) else data.get("resources", [])
        wanted = preset.lower()
        for match in (lambda n: n == wanted, lambda n: wanted in n):
            for item in items:
                if match(str(item.get("name", "")).lower()):
                    return str(item.get("id") or item.get("resource_id"))
        raise LookupError(f"No ALIEN project simulation matches {preset!r}")

    async def _turn(self, steps: int, checkpoint_every: int) -> dict[str, Any]:
        """Calculate `steps` time steps, then record the statistics and maybe save a checkpoint."""
        async with self.client_factory() as client:
            await client.call_tool("pause_simulation", {})
            started = time.monotonic()
            await client.call_tool("step_forward", {"count": steps})
            elapsed = time.monotonic() - started
            recorder = StatsRecorder(client, self.paths.root)
            stats = parse_statistics(await recorder.poll_once())
            step = int(stats["time_step"])
            if (
                checkpoint_every
                and step // checkpoint_every
                > self.state().get("last_checkpoint", -1) // checkpoint_every
            ):
                target = self.paths.checkpoints / f"step-{step:012d}.sim"
                await client.call_tool(
                    "save_simulation", {"file_path": f"/runs/{self.name}/checkpoints/{target.name}"}
                )
                self._save_state(last_checkpoint=step)
        state = self.state()
        self._save_state(
            first_step_at=state.get("first_step_at") or _now(),
            time_step=step,
            last_turn_at=_now(),
            steps_per_second=steps / elapsed if elapsed > 0 else None,
        )
        return stats

    def tick(
        self, minutes: float, checkpoint_every: int = 1_000_000, chunk: int | None = None
    ) -> dict[str, Any]:
        """Run turns for about `minutes` of wall time, yielding the GPU between turns."""
        deadline = time.monotonic() + minutes * 60
        chunk = chunk or int(self.state().get("chunk_steps") or config.DEFAULT_CHUNK_STEPS)
        turns = 0
        while time.monotonic() < deadline:
            free = free_vram_mib()
            if free is not None and free < config.VRAM_RESERVE_MIB:
                log.info("Only %s MiB of VRAM free, backing off", free)
                time.sleep(min(BACKOFF_SECONDS, max(0.0, deadline - time.monotonic())))
                continue
            try:
                with gpu_lock(timeout=config.LOCK_TIMEOUT_SECONDS, **self.lock_kwargs):
                    asyncio.run(self._turn(chunk, checkpoint_every))
            except TimeoutError:
                log.info("GPU lock not available within the timeout, ending the tick")
                break
            turns += 1
            chunk = next_chunk(chunk, self.state().get("steps_per_second"))
            self._save_state(chunk_steps=chunk)
        return {**self.state(), "turns": turns}


@click.group()
def main() -> None:
    """Run and inspect the Mycelium's ALIEN world."""


@main.command()
@click.argument("run")
@click.option("--preset", required=True, help="Text in the name of an ALIEN project simulation.")
@click.option(
    "--parameter",
    "parameters",
    multiple=True,
    help='JSON change, e.g. \'{"path": "...", "value": 0}\'.',
)
@click.option(
    "--port", default=None, type=int, help="Port of this run's MCP server, one per running world."
)
def start(run: str, preset: str, parameters: tuple[str, ...], port: int | None) -> None:
    """Start the container and load the starting world of RUN."""
    runner = Runner(run, port=port)
    runner.start_container()
    time.sleep(5)
    state = asyncio.run(
        runner.setup({"preset": preset, "parameters": [json.loads(p) for p in parameters]})
    )
    click.echo(json.dumps(state, indent=2))


@main.command()
@click.argument("run")
@click.option("--minutes", default=30.0, show_default=True)
def tick(run: str, minutes: float) -> None:
    """Run RUN in short GPU turns for about MINUTES."""
    click.echo(json.dumps(Runner(run).tick(minutes), indent=2))


@main.command()
@click.argument("run")
def status(run: str) -> None:
    """Print the state file of RUN and whether the container is up."""
    runner = Runner(run)
    click.echo(
        json.dumps({**runner.state(), "container_running": runner.container_running()}, indent=2)
    )


@main.command()
@click.argument("run")
def stop(run: str) -> None:
    """Stop and remove the ALIEN container of RUN."""
    Runner(run).stop_container()


if __name__ == "__main__":
    main()
