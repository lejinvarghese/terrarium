import json

import pytest

from src.landscapes.canopy.mycelium.config import RunPaths, run_paths
from src.landscapes.canopy.mycelium.ledger import Ledger


@pytest.fixture
def ledger(tmp_path):
    return Ledger(RunPaths(tmp_path / "run"))


def test_hypotheses_get_sequential_ids_and_are_not_late_before_start(ledger):
    first = ledger.register_hypothesis("a", "p", "f")
    second = ledger.register_hypothesis("b", "p", "f")
    assert (first["id"], second["id"]) == ("H1", "H2")
    assert not first["late"]


def test_hypothesis_registered_after_first_step_is_marked_late(ledger):
    ledger.paths.root.mkdir(parents=True)
    ledger.paths.state.write_text(json.dumps({"first_step_at": "2027-01-02T00:00:00+00:00"}))
    assert ledger.register_hypothesis("a", "p", "f")["late"]


def test_hypothesis_needs_statement_prediction_and_falsifier(ledger):
    with pytest.raises(ValueError):
        ledger.register_hypothesis("a", "p", " ")


def test_observation_links_known_hypotheses_only(ledger):
    ledger.register_hypothesis("a", "p", "f")
    ledger.record_observation("observation", "3 lineages", 100, ["H1"])
    with pytest.raises(ValueError):
        ledger.record_observation("interpretation", "so what", 100, ["H9"])
    assert len(ledger.observations()) == 1


def test_observation_kind_is_checked(ledger):
    with pytest.raises(ValueError):
        ledger.record_observation("guess", "x", 1)


def test_run_name_is_restricted():
    with pytest.raises(ValueError):
        run_paths("../escape")
