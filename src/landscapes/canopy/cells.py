"""The Canopy as a map: the places the agents keep, drawn as hexagonal cells.

The Canopy's cells are the substations of the Terrarium. Each one is a service the
agents tend and the user visits - the Dome, the Library, the Engine - kept by the agent
that suits it. They share the look of the Undergrowth's cells (the dashboard draws both
with the same map), but nobody votes here: a cell appears when a service is built.

`world.json` beside this file is what the dashboard reads. It is generated from the
definitions below; every cell also gets a picture, painted once in the Canopy's own
house style (sunlit, airy, glass and leaves), by `python -m src.landscapes.canopy.cells`.
"""

import asyncio
import json
import logging
from pathlib import Path

import click
from dotenv import load_dotenv

from src.landscapes.undergrowth.cell_art import ART_DIR, ROOT, URL_BASE, download, render_image
from src.landscapes.undergrowth.world import slug

log = logging.getLogger("canopy_cells")

WORLD_FILE = Path(__file__).with_name("world.json")
RADIUS = 2
DISTRICT = {"id": 1, "name": "The Crown"}

STYLE = (
    "concept art, a single place seen from a slight height, high in the sunlit treetops, "
    "airy futuristic architecture of white ceramic and translucent glass woven through "
    "giant leaves and branches, thin glowing line-work, bright cyan and emerald light, "
    "golden shafts of sunlight through foliage, soft mist far below, clean composition "
    "centred in frame, no text, no people, no borders"
)

# `service` ties a cell to the substation the dashboard opens when it is clicked.
CELLS = [
    {
        "q": 0,
        "r": 0,
        "name": "Dome",
        "kind": "observatory",
        "service": "dome",
        "keepers": ["casper"],
        "purpose": "the glass dome where you talk with every mind at once",
        "blurb": (
            "a great glass dome open to the sky, its curved panes holding a ring of quiet "
            "conversation lamps"
        ),
    },
    {
        "q": 1,
        "r": 0,
        "name": "Library",
        "kind": "archive",
        "service": "archive",
        "keepers": ["sage"],
        "purpose": "the reading rooms of notes, sources and research the agents draw on",
        "blurb": (
            "a tall open library hung in the branches, curved shelves of glowing books "
            "reached by hanging bridges"
        ),
    },
    {
        "q": 0,
        "r": 1,
        "name": "Engine",
        "kind": "workshop",
        "service": "scheduler",
        "keepers": ["cassia"],
        "purpose": "the engine room that keeps every agent's rituals running on time",
        "blurb": (
            "a bright engine room of slowly turning brass-and-glass gears and a great "
            "clock, light spilling through its leaf-shaped vents"
        ),
    },
    {
        "q": -1,
        "r": 0,
        "name": "World Monitor",
        "kind": "watchtower",
        "service": "worldmonitor",
        "keepers": ["nyx"],
        "purpose": "the lookout where live feeds from around the world are watched and summarised",
        "blurb": (
            "an open watchtower crowned with a slow-turning glass globe, ringed by "
            "hovering lenses that catch light from distant places"
        ),
    },
    {
        "q": -1,
        "r": 1,
        "name": "Meanwhile",
        "kind": "gallery",
        "service": "meanwhile",
        "keepers": ["anya"],
        "purpose": "a curtain of falling headlines and poetry, the world's news as code rain",
        "blurb": (
            "a quiet balcony hung with cascading strands of glowing glyphs, like rain "
            "made of light, falling past leaf-shaped windows"
        ),
    },
    {
        "q": 1,
        "r": -1,
        "name": "Jarvis",
        "kind": "comms",
        "service": "jarvis",
        "keepers": ["casper"],
        "purpose": "the command deck where the machine's vitals and services are read at a glance",
        "blurb": (
            "a round command deck among the branches, slow rings of golden light hung in "
            "the air above a glowing glass floor, leaf-shaped instrument panels at its edge"
        ),
    },
    {
        "q": -2,
        "r": 1,
        "name": "Mycelium",
        "kind": "tide pool",
        "service": "mycelium",
        "keepers": ["nyx", "sage"],
        "purpose": (
            "a sealed, slow-running artificial-life tide pool, tended by Nyx, where "
            "evolution can be watched"
        ),
        "blurb": (
            "under the canopy, a small dark sea of glowing cells drifts and divides; "
            "green grazers feed on light and red hunters follow"
        ),
    },
]


def art_prompt(cell: dict) -> str:
    return f"{cell['name']}: {cell['blurb']}. {STYLE}"


def _ring(radius: int) -> list[tuple[int, int]]:
    return [
        (q, r)
        for q in range(-radius, radius + 1)
        for r in range(-radius, radius + 1)
        if abs(q + r) <= radius
    ]


def build_world(existing: dict | None = None) -> dict:
    """The map as the dashboard reads it: every slot, the built cells with their keepers."""
    images = {
        (c["q"], c["r"]): c.get("image")
        for c in (existing or {}).get("cells", [])
        if c.get("image")
    }
    built = {(c["q"], c["r"]): c for c in CELLS}
    cells = []
    for q, r in sorted(_ring(RADIUS)):
        cell = built.get((q, r))
        base = {"q": q, "r": r, "district": DISTRICT["id"]}
        if cell is None:
            cells.append(
                {**base, "status": "wild"}
                | dict.fromkeys(("name", "kind", "purpose", "blurb", "image", "service"))
                | {"founders": [], "founded": None}
            )
            continue
        cells.append(
            {
                **base,
                "status": "built",
                "name": cell["name"],
                "kind": cell["kind"],
                "purpose": cell["purpose"],
                "blurb": cell["blurb"],
                "image": images.get((q, r)),
                "service": cell["service"],
                "founders": cell["keepers"],
                "founded": "origin",
            }
        )
    return {"cells": cells, "districts": [DISTRICT], "proposals": []}


def load_world() -> dict:
    if WORLD_FILE.exists():
        return json.loads(WORLD_FILE.read_text())
    return build_world()


def save_world(world: dict) -> None:
    WORLD_FILE.write_text(json.dumps(world, indent=2) + "\n")


async def _paint(cell: dict) -> str:
    path = ART_DIR / f"canopy-{slug(cell['name'])}.jpg"
    await download(await render_image(art_prompt(cell)), path)
    return f"{URL_BASE}/{path.name}"


def paint(cell: dict) -> str | None:
    """Render one cell's picture. Returns its web path, or None if the render failed."""
    load_dotenv(ROOT / ".env")
    try:
        return asyncio.run(_paint(cell))
    except Exception as exc:
        log.warning("no art for %s: %s", cell.get("name"), exc)
        return None


@click.command()
@click.option("--dry-run", is_flag=True, help="List the cells that lack a picture and stop.")
@click.option("--repaint", is_flag=True, help="Paint every cell again, not just the bare ones.")
def main(dry_run, repaint):
    """Write world.json and paint every built cell that has no picture yet."""
    world = build_world(load_world())
    todo = [c for c in world["cells"] if c["status"] == "built" and (repaint or not c["image"])]
    click.echo(f"{len(todo)} Canopy cell(s) to paint")
    for cell in todo:
        click.echo(f"  {cell['name']}: {art_prompt(cell)[:90]}…")
        if not dry_run:
            cell["image"] = paint(cell)
            click.echo(f"    -> {cell['image'] or 'failed'}")
    if not dry_run:
        save_world(world)
        click.echo(f"wrote {WORLD_FILE.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
