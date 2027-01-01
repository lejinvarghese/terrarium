"""Records ALIEN statistics to disk: per-lineage rows, a lineage registry and a phylogeny."""

from __future__ import annotations

import csv
import json
import time
from pathlib import Path
from typing import Any, Protocol

ALIEN_MCP_URL = "http://127.0.0.1:8765/mcp"
MAX_LINEAGES = 100

LINEAGE_METRICS = (
    "creatures",
    "genomes",
    "average_cells_per_creature",
    "average_generation",
    "average_genome_nodes",
    "created_creatures",
    "average_mutation_rate",
    "average_creature_energy",
    "max_generation",
    "total_mutations",
    "total_attacked_energy",
    "total_muscle_activity",
)
LINEAGE_COLUMNS = ("wall_time", "time_step", "lineage_id", "parent_lineage_id", *LINEAGE_METRICS)
OVERALL_COLUMNS = (
    "wall_time",
    "time_step",
    "cells",
    "energy_particles",
    "total_energy",
    "lineages",
    "lineages_returned",
    "truncated",
)


class ToolClient(Protocol):
    """The part of an MCP client the recorder needs."""

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        """Call one MCP tool and return its result."""


def result_text(result: Any) -> str:
    """Text of an MCP tool result, whether a plain string, a dict or a fastmcp result."""
    if isinstance(result, str):
        return result
    if isinstance(result, dict):
        return json.dumps(result)
    content = getattr(result, "content", None)
    if content:
        return "".join(getattr(part, "text", "") for part in content)
    raise ValueError(f"unreadable tool result: {result!r}")


def parse_statistics(result: Any) -> dict[str, Any]:
    """The statistics JSON object of a get_statistics result."""
    if isinstance(result, dict):
        return result
    return json.loads(result_text(result))


class StatsRecorder:
    """Polls get_statistics and appends the numbers to CSV and JSONL files in a run directory.

    Each poll adds one row per returned lineage to lineages.csv and one row to overall.csv.
    lineages.jsonl holds each lineage once, at the first poll that shows it. The set of
    seen lineages is reloaded from that file, so a restarted recorder never logs one twice.
    """

    def __init__(
        self,
        client: ToolClient,
        run_dir: Path | str,
        max_lineages: int = MAX_LINEAGES,
    ) -> None:
        self.client = client
        self.run_dir = Path(run_dir)
        self.max_lineages = min(max(max_lineages, 0), MAX_LINEAGES)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.lineages_csv = self.run_dir / "lineages.csv"
        self.overall_csv = self.run_dir / "overall.csv"
        self.registry = self.run_dir / "lineages.jsonl"
        self.seen: set[int] = set()
        self._load_seen()

    def _load_seen(self) -> None:
        if not self.registry.exists():
            return
        for line in self.registry.read_text().splitlines():
            if line.strip():
                self.seen.add(int(json.loads(line)["lineage_id"]))

    @staticmethod
    def _append_row(path: Path, columns: tuple[str, ...], row: dict[str, Any]) -> None:
        new = not path.exists() or path.stat().st_size == 0
        with path.open("a", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
            if new:
                writer.writeheader()
            writer.writerow(row)

    async def poll_once(self) -> dict[str, Any]:
        """Read the statistics once, record them and return the parsed statistics."""
        result = await self.client.call_tool("get_statistics", {"max_lineages": self.max_lineages})
        stats = parse_statistics(result)
        now = time.time()
        step = stats["time_step"]
        lineages = stats.get("largest_lineages", [])
        total = stats.get("lineages", len(lineages))

        for entry in lineages:
            row = {"wall_time": now, "time_step": step, "lineage_id": entry["lineage_id"]}
            row["parent_lineage_id"] = entry.get("parent_lineage_id", "")
            row.update({key: entry.get(key, "") for key in LINEAGE_METRICS})
            self._append_row(self.lineages_csv, LINEAGE_COLUMNS, row)
            if entry["lineage_id"] not in self.seen:
                self.seen.add(entry["lineage_id"])
                record = {
                    "lineage_id": entry["lineage_id"],
                    "parent_lineage_id": entry.get("parent_lineage_id"),
                    "first_time_step": step,
                    "representative_cell_id": entry.get("representative_cell_id"),
                }
                with self.registry.open("a") as handle:
                    handle.write(json.dumps(record) + "\n")

        self._append_row(
            self.overall_csv,
            OVERALL_COLUMNS,
            {
                "wall_time": now,
                "time_step": step,
                "cells": stats.get("cells", ""),
                "energy_particles": stats.get("energy_particles", ""),
                "total_energy": stats.get("total_energy", ""),
                "lineages": total,
                "lineages_returned": len(lineages),
                "truncated": len(lineages) < total,
            },
        )
        return stats


def connect(url: str = ALIEN_MCP_URL) -> Any:
    """A fastmcp client for ALIEN's MCP server, to be used as an async context manager."""
    from fastmcp import Client

    return Client(url)


def load_lineages(run_dir: Path | str) -> list[dict[str, Any]]:
    """Every record of a run's lineages.jsonl, in the order first seen."""
    path = Path(run_dir) / "lineages.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def children_map(run_dir: Path | str) -> dict[int | None, list[int]]:
    """Parent lineage id -> child lineage ids. Lineages without a known parent sit under None."""
    tree: dict[int | None, list[int]] = {}
    for record in load_lineages(run_dir):
        tree.setdefault(record.get("parent_lineage_id"), []).append(record["lineage_id"])
    return tree


def newick(run_dir: Path | str) -> str:
    """The phylogeny of a run as a Newick string; several roots are joined under one node."""
    tree = children_map(run_dir)
    known = {record["lineage_id"] for record in load_lineages(run_dir)}
    roots = [
        child
        for parent, kids in tree.items()
        if parent is None or parent not in known
        for child in kids
    ]

    def render(node: int) -> str:
        kids = tree.get(node, [])
        return f"({','.join(render(k) for k in kids)}){node}" if kids else str(node)

    if not roots:
        return ";"
    if len(roots) == 1:
        return render(roots[0]) + ";"
    return f"({','.join(render(r) for r in roots)});"
