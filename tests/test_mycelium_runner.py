import json
from contextlib import asynccontextmanager

import pytest

from src.landscapes.canopy.mycelium import runner as runner_module
from src.landscapes.canopy.mycelium.config import RunPaths
from src.landscapes.canopy.mycelium.runner import (
    MAX_CHUNK_STEPS,
    MIN_CHUNK_STEPS,
    Runner,
    next_chunk,
)


class FakeAlien:
    def __init__(self):
        self.step = 0
        self.calls = []

    async def call_tool(self, name, arguments):
        self.calls.append((name, arguments))
        if name == "step_forward":
            self.step += arguments["count"]
            return {}
        if name == "get_statistics":
            return {
                "time_step": self.step,
                "cells": 10,
                "energy_particles": 5,
                "total_energy": 1.0,
                "lineages": 1,
                "largest_lineages": [{"lineage_id": 1, "creatures": 3}],
            }
        if name == "list_network_resources":
            return json.dumps({"resources": [{"id": "abc", "name": "Hanging Garden/Base"}]})
        return {}


@pytest.fixture
def alien():
    return FakeAlien()


@pytest.fixture
def runner(tmp_path, alien, monkeypatch):
    monkeypatch.setattr(runner_module, "free_vram_mib", lambda: None)

    @asynccontextmanager
    async def factory():
        yield alien

    return Runner("r1", factory, lock_path=tmp_path / "gpu.lock", paths=RunPaths(tmp_path / "r1"))


def test_tick_steps_records_and_saves_state(runner, alien):
    result = runner.tick(minutes=0.001, checkpoint_every=0, chunk=500)
    assert result["turns"] >= 1
    assert result["time_step"] == alien.step > 0
    assert result["first_step_at"]
    assert (runner.paths.root / "overall.csv").exists()
    assert (runner.paths.root / "lineages.jsonl").exists()


def test_checkpoint_is_saved_once_per_interval_and_never_overwrites(runner, alien):
    runner.tick(minutes=0.001, checkpoint_every=100, chunk=500)
    saves = [a for n, a in alien.calls if n == "save_simulation"]
    assert saves and all("overwrite" not in a for a in saves)
    assert all(a["file_path"].startswith("/runs/r1/checkpoints/step-") for a in saves)


def test_tick_backs_off_when_vram_is_short(runner, alien, monkeypatch):
    monkeypatch.setattr(runner_module, "free_vram_mib", lambda: 10)
    monkeypatch.setattr(runner_module.time, "sleep", lambda s: None)
    result = runner.tick(minutes=0.0005, chunk=500)
    assert result["turns"] == 0 and alien.step == 0


def test_setup_downloads_the_matching_preset_and_records_it(runner, alien):
    import asyncio

    state = asyncio.run(
        runner.setup({"preset": "Hanging Garden", "parameters": [{"path": "p", "value": 0}]})
    )
    names = [n for n, _ in alien.calls]
    assert names == [
        "list_network_resources",
        "download_network_resource",
        "set_parameters",
        "pause_simulation",
    ]
    assert state["resource_id"] == "abc"


def test_setup_fails_without_a_matching_preset(runner):
    import asyncio

    with pytest.raises(LookupError):
        asyncio.run(runner.setup({"preset": "Nonexistent"}))


def test_next_chunk_targets_a_turn_length_and_is_bounded():
    assert next_chunk(500, None) == 500
    assert next_chunk(500, 1e9) == MAX_CHUNK_STEPS
    assert next_chunk(500, 1.0) == MIN_CHUNK_STEPS
    assert next_chunk(500, 1000.0) == 20000
