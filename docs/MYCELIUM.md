# Mycelium: running ALIEN under Nyx

The Mycelium is a sealed Canopy cell. Nyx tends an ALIEN world, Sage interprets it, and the
Undergrowth never learns of it. Background and decisions are in `ALIEN_INTEGRATION.md`.

## Pieces

- **ALIEN fork:** `lejinvarghese/alien`, branch `mycelium-metrics`, checked out beside this repo at
  `../alien`. It adds mutation rate, energy, generation and accumulated metrics to
  `get_statistics`, plus `parent_lineage_id` for a true family tree.
- **Build:** `../alien/docker/toolchain/build.sh` builds `alien-cli` in Docker (gcc 13, CUDA 12.6) into
  `../alien/build-docker/`. The host toolchain is not used.
- **Runner** (`src/landscapes/canopy/mycelium/runner.py`): one Docker container and one MCP port per
  run. The world is paused between turns. A turn takes the first-come, first-served GPU lock
  (`src/core/gpu_lock.py`), calculates a chunk of steps sized to about 20 seconds, releases the lock
  and records. It backs off when free VRAM is below the reserve.
- **Recorder:** `overall.csv`, `lineages.csv` and `lineages.jsonl` (each lineage once, with its parent)
  in `data/mycelium/<run>/`, plus `.sim` checkpoints that are never overwritten.
- **Guard:** Nyx reaches ALIEN only through the additive-only guard. Deleting, overwriting, resetting
  and mass edits are refused, every change needs a reason, and `interventions.jsonl` keeps the log.
- **Ledger:** `hypotheses.jsonl` and `observations.jsonl`. A hypothesis registered after the first step
  is marked late.
- **Nyx's tools:** `src/landscapes/canopy/mycelium/server.py` (an MCP server over stdio).
- **Steward:** `src/landscapes/canopy/mycelium/steward.py` runs Nyx and Sage.

## Commands

```
# start a run (one container and port per run), from ALIEN's own preset
uv run python -m src.landscapes.canopy.mycelium.runner start RUN --preset "Evolution/Presets/Undergrowth/Base" --port 8765
uv run python -m src.landscapes.canopy.mycelium.runner tick RUN --minutes 30
uv run python -m src.landscapes.canopy.mycelium.runner status RUN
uv run python -m src.landscapes.canopy.mycelium.runner stop RUN

# Nyx and Sage
uv run python -m src.landscapes.canopy.mycelium.steward hypotheses RUN --partner OTHER
uv run python -m src.landscapes.canopy.mycelium.steward checkin RUN --partner OTHER
uv run python -m src.landscapes.canopy.mycelium.steward report RUN --partner OTHER
```

Note that "Undergrowth" in the preset name is ALIEN's own preset and has nothing to do with the
Terrarium landscape of the same name.

## Schedule (proposed, not installed)

These would go into `configs/schedule.json`, which is private and not in the repo:

- every day at 02:00: `runner tick RUN --minutes 240` for each run (the GPU lock lets the nightly
  sleep and any other inference go first).
- every day at 09:00: `steward checkin RUN --partner OTHER`.
- every monday at 11:00: `steward report RUN --partner OTHER`.

## Known limits

- Screenshots fail inside the container: the NVIDIA Vulkan driver does not load, so
  `take_screenshot` returns an error. Charts from the recorded CSV stand in for now.
- ALIEN holds about 700 MB of VRAM per running world.
- The statistics tool returns at most 100 lineages. `overall.csv` flags when it truncated.
