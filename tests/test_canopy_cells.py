"""The Canopy map: its cells are services, kept by real Canopy agents, each with a picture."""

from src.landscapes import canopy
from src.landscapes.canopy import cells
from src.landscapes.undergrowth.cell_art import ROOT

BUILT = {"Dome", "Library", "Engine"}


def test_built_cells_are_the_substations():
    world = cells.build_world()
    built = {c["name"] for c in world["cells"] if c["status"] == "built"}
    assert built == BUILT


def test_every_slot_is_unique_and_the_rest_is_open_ground():
    world = cells.build_world()
    slots = [(c["q"], c["r"]) for c in world["cells"]]
    assert len(slots) == len(set(slots)) == 19
    assert all(c["image"] is None for c in world["cells"] if c["status"] == "wild")


def test_keepers_are_canopy_agents():
    for cell in cells.CELLS:
        assert set(cell["keepers"]) <= set(canopy.agents())


def test_generated_map_is_saved_with_a_picture_for_each_built_cell():
    world = cells.load_world()
    for cell in (c for c in world["cells"] if c["status"] == "built"):
        assert cell["service"]
        assert cell["image"], f"{cell['name']} has no picture"
        assert (ROOT / "web" / "public" / cell["image"].lstrip("/")).exists()


def test_rebuilding_keeps_existing_pictures():
    saved = cells.load_world()
    rebuilt = cells.build_world(saved)
    assert {c["name"]: c["image"] for c in rebuilt["cells"]} == {
        c["name"]: c["image"] for c in saved["cells"]
    }
