"""StatsRecorder: rows per lineage, a once-only lineage registry and the phylogeny."""

import asyncio
import csv
import json

from src.landscapes.canopy.mycelium import recorder


class FakeClient:
    def __init__(self, *snapshots):
        self.snapshots = list(snapshots)
        self.calls = []

    async def call_tool(self, name, arguments):
        self.calls.append((name, arguments))
        return json.dumps(self.snapshots.pop(0))


def lineage(lid, parent=None, creatures=5, rep=None):
    entry = dict.fromkeys(recorder.LINEAGE_METRICS, 1.0)
    entry.update(lineage_id=lid, creatures=creatures)
    if parent is not None:
        entry["parent_lineage_id"] = parent
    if rep is not None:
        entry["representative_cell_id"] = rep
    return entry


def snap(step, lineages, total=None):
    return {
        "time_step": step,
        "cells": 100,
        "energy_particles": 7,
        "total_energy": 1234.5,
        "lineages": len(lineages) if total is None else total,
        "largest_lineages": lineages,
    }


def rows(path):
    with path.open() as handle:
        return list(csv.DictReader(handle))


def test_poll_writes_lineage_rows_overall_row_and_requests_max_lineages(tmp_path):
    client = FakeClient(snap(10, [lineage(1), lineage(2, parent=1, rep="99")]))
    rec = recorder.StatsRecorder(client, tmp_path)
    asyncio.run(rec.poll_once())
    assert client.calls == [("get_statistics", {"max_lineages": recorder.MAX_LINEAGES})]
    lines = rows(tmp_path / "lineages.csv")
    assert [r["lineage_id"] for r in lines] == ["1", "2"]
    assert lines[1]["parent_lineage_id"] == "1" and lines[0]["parent_lineage_id"] == ""
    assert set(recorder.LINEAGE_COLUMNS) <= set(lines[0])
    overall = rows(tmp_path / "overall.csv")
    assert len(overall) == 1 and overall[0]["cells"] == "100" and overall[0]["truncated"] == "False"


def test_each_lineage_is_registered_once(tmp_path):
    client = FakeClient(snap(10, [lineage(1)]), snap(20, [lineage(1), lineage(2, 1, rep="5")]))
    rec = recorder.StatsRecorder(client, tmp_path)
    asyncio.run(rec.poll_once())
    asyncio.run(rec.poll_once())
    records = recorder.load_lineages(tmp_path)
    assert [r["lineage_id"] for r in records] == [1, 2]
    assert records[1] == {
        "lineage_id": 2,
        "parent_lineage_id": 1,
        "first_time_step": 20,
        "representative_cell_id": "5",
    }
    assert len(rows(tmp_path / "lineages.csv")) == 3


def test_seen_set_survives_restart(tmp_path):
    asyncio.run(recorder.StatsRecorder(FakeClient(snap(1, [lineage(1)])), tmp_path).poll_once())
    again = recorder.StatsRecorder(FakeClient(snap(2, [lineage(1), lineage(3)])), tmp_path)
    assert again.seen == {1}
    asyncio.run(again.poll_once())
    assert [r["lineage_id"] for r in recorder.load_lineages(tmp_path)] == [1, 3]
    assert len(rows(tmp_path / "overall.csv")) == 2


def test_truncation_is_recorded(tmp_path):
    client = FakeClient(snap(1, [lineage(1), lineage(2)], total=150))
    asyncio.run(recorder.StatsRecorder(client, tmp_path).poll_once())
    row = rows(tmp_path / "overall.csv")[0]
    assert (row["lineages"], row["lineages_returned"], row["truncated"]) == ("150", "2", "True")


def test_phylogeny_children_and_newick(tmp_path):
    client = FakeClient(snap(1, [lineage(1), lineage(2, 1), lineage(3, 1), lineage(4, 2)]))
    asyncio.run(recorder.StatsRecorder(client, tmp_path).poll_once())
    assert recorder.children_map(tmp_path) == {None: [1], 1: [2, 3], 2: [4]}
    assert recorder.newick(tmp_path) == "((4)2,3)1;"


def test_newick_with_several_roots_and_empty(tmp_path):
    assert recorder.newick(tmp_path) == ";"
    client = FakeClient(snap(1, [lineage(1), lineage(2)]))
    asyncio.run(recorder.StatsRecorder(client, tmp_path).poll_once())
    assert recorder.newick(tmp_path) == "(1,2);"


def test_result_text_reads_fastmcp_style_results():
    class Part:
        text = '{"time_step": 3}'

    class Result:
        content = [Part()]

    assert recorder.parse_statistics(Result()) == {"time_step": 3}
