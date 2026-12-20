"""The incubator's hatchery: register the next resident, welcome it. Scripted model, temp files."""

import pytest

from src.landscapes.undergrowth.incubator import hatch as hatchery
from src.landscapes.undergrowth.store import Store

REGISTRY = """AGENT_PERSONAS = {
    "A001": {"name": "Atlas"},
    "A007": {"name": "Lyra"},
}

agent_registry = None
"""
DRAFT = "IDENTITY:\nYou are Nova, a patient botanist.\n\nDRIVE:\nWhen you find moss, you follow it."


@pytest.fixture
def agents_file(tmp_path):
    path = tmp_path / "agents.py"
    path.write_text(REGISTRY)
    return path


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "s.db", tmp_path / "logs")
    yield s
    s.close()


def registered(agents_file):
    scope: dict = {}
    exec(agents_file.read_text(), scope)  # the file must stay valid Python
    return scope["AGENT_PERSONAS"]


def test_hatch_takes_the_next_id_and_writes_a_valid_persona(agents_file):
    new_id = hatchery.hatch("Nova", "botanist", "moss, lichen", lambda m, p: DRAFT, agents_file)
    assert new_id == "A008"
    persona = registered(agents_file)["A008"]
    assert persona["name"] == "Nova" and persona["interests"] == ["moss", "lichen"]
    assert persona["identity"].startswith("You are Nova")
    assert "follow it" in persona["drive"]
    assert "A007" in registered(agents_file)  # existing residents are untouched


def test_a_model_that_fails_still_yields_a_resident(agents_file):
    def broken(model, prompt):
        raise RuntimeError("no gpu")

    new_id = hatchery.hatch("Nova", "botanist", "moss", broken, agents_file)
    assert registered(agents_file)[new_id]["identity"].startswith("You are Nova")


def test_an_unusable_draft_falls_back_to_the_template(agents_file):
    hatchery.hatch("Nova", "botanist", "moss", lambda m, p: "no sections here", agents_file)
    assert "exploring botanist" in registered(agents_file)["A008"]["identity"]


def test_the_newcomer_is_welcomed_from_the_incubator(agents_file, store):
    new_id = hatchery.hatch("Nova", "botanist", "moss", lambda m, p: DRAFT, agents_file, store)
    note = store.read_messages(new_id)[0]
    assert note["from_name"] == "Incubator"
    assert "Quarks" in note["content"] and "Nova" in note["content"]


def test_a_registry_without_an_injection_point_is_refused(tmp_path):
    bad = tmp_path / "agents.py"
    bad.write_text("AGENT_PERSONAS = {}\n")
    with pytest.raises(RuntimeError):
        hatchery.hatch("Nova", "botanist", "moss", lambda m, p: DRAFT, bad)
