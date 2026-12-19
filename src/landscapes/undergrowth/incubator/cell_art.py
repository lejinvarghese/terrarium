"""A picture for every cell: generated once, saved where the dashboard serves it.

Each built cell gets one Runware image, painted in a single house style so the map
reads as one place. Art is a nicety - a failed render is logged and the cell simply
shows its glyph until `python -m ...cell_art` fills the gap.
"""

import asyncio
import logging
import os
from pathlib import Path

import click
import httpx
from dotenv import load_dotenv

from src.landscapes.undergrowth.incubator.cafe_store import CafeStore
from src.landscapes.undergrowth.incubator.config import LANDSCAPE_NAME
from src.landscapes.undergrowth.incubator.world import World, slug

log = logging.getLogger("cell_art")

ROOT = Path(__file__).resolve().parents[4]
ART_DIR = ROOT / "web" / "public" / "assets" / "cells"
URL_BASE = "/assets/cells"
MODEL = "runware:101@1"
SIZE = 640
STYLE = (
    "concept art, a single place seen from a slight height, sharp angular futuristic "
    "architecture and nature, thin glowing neon line-work, translucent glass, deep "
    "teal-black background, cyan and acid-yellow light beams, volumetric haze, "
    "clean composition centred in frame, no text, no people, no borders"
)
KIND_SCENE = {
    "garden": "a terraced bioluminescent garden",
    "grove": "a grove of tall luminous trees",
    "water": "still dark water with glowing ripples",
    "workshop": "an open-air workshop of floating tools",
    "lab": "a glass laboratory of strange apparatus",
    "observatory": "a high observatory reading the sky",
    "portal": "a ringed cybernetic gateway to elsewhere",
    "sanctuary": "a quiet sanctuary of soft light",
    "arena": "a circular arena for contests",
    "archive": "towering shelves of glowing records",
    "social": "a warm bar full of light",
    "comms": "a wall of signal lamps and antennae",
}


def art_prompt(cell: dict) -> str:
    scene = KIND_SCENE.get(cell.get("kind"), "a strange new place")
    return f"{cell['name']}: {cell['blurb']} ({scene}). {STYLE}"


async def _render(prompt: str) -> str:
    from runware import IImageInference, Runware

    runware = Runware(api_key=os.getenv("RUNWARE_API_KEY"))
    await runware.connect()
    request = IImageInference(
        positivePrompt=prompt,
        model=MODEL,
        numberResults=1,
        width=SIZE,
        height=SIZE,
        outputFormat="JPG",
    )
    images = await runware.imageInference(requestImage=request)
    if not images:
        raise RuntimeError("no image returned")
    return images[0].imageURL


async def _fetch(url: str, path: Path) -> None:
    async with httpx.AsyncClient(timeout=60, follow_redirects=True) as http:
        resp = await http.get(url)
        resp.raise_for_status()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(resp.content)


async def _paint(cell: dict) -> str:
    path = ART_DIR / f"{slug(cell['name'])}.jpg"
    await _fetch(await _render(art_prompt(cell)), path)
    return f"{URL_BASE}/{path.name}"


def paint(world: World, cell: dict) -> str | None:
    """Render and attach a picture to one cell. Returns its web path, or None on failure."""
    load_dotenv(ROOT / ".env")
    try:
        url = asyncio.run(_paint(cell))
    except Exception as exc:
        log.warning("no art for %s: %s", cell.get("name"), exc)
        return None
    world.set_image(cell["q"], cell["r"], url)
    return url


@click.command()
@click.option("--db", default=None, help="Incubator database (default: the configured one).")
@click.option("--dry-run", is_flag=True, help="List the cells that lack a picture and stop.")
def main(db, dry_run):
    """Paint every settled cell that has no picture yet."""
    world = World(CafeStore(db) if db else CafeStore())
    todo = world.unpictured()
    click.echo(f"{len(todo)} cell(s) without art in {LANDSCAPE_NAME}")
    for cell in todo:
        click.echo(f"  {cell['name']}: {art_prompt(cell)[:90]}…")
        if not dry_run:
            click.echo(f"    -> {paint(world, cell) or 'failed'}")


if __name__ == "__main__":
    main()
