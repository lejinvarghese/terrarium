"""Command line for talking through Reachy: `dev reachy say "hello"`."""

import asyncio
import sys

import click

from src.portals.reachy import client
from src.portals.reachy.emotions import EMOTIONS


def _run(coro):
    try:
        return asyncio.run(coro)
    except client.ReachyError as e:
        raise click.ClickException(str(e)) from e


@click.group()
def cli() -> None:
    """Send speech and gestures to the Reachy bridge."""


@cli.command()
@click.argument("text", nargs=-1, required=True)
@click.option(
    "-p", "--persona", default="casper", show_default=True, help="Agent whose voice to use"
)
@click.option("-e", "--emotion", type=click.Choice(EMOTIONS), help="Gesture while speaking")
@click.option("--voice", help="Installed Piper voice to use, e.g. en_US-joe-medium")
def say(text: tuple[str, ...], persona: str, emotion: str | None, voice: str | None) -> None:
    """Speak TEXT aloud. Use '-' to read the text from stdin."""
    message = sys.stdin.read() if text == ("-",) else " ".join(text)
    result = _run(client.say(message, persona=persona, emotion=emotion, voice=voice))
    voice_note = f" [{result['voice']}]" if result.get("voice") else ""
    click.echo(f"🔊 queued (position {result['position']}){voice_note}: {result['spoken_text']}")


@cli.command()
@click.argument("emotion", type=click.Choice(EMOTIONS))
def emote(emotion: str) -> None:
    """Perform a gesture without speaking."""
    _run(client.emote(emotion))
    click.echo(f"🎭 {emotion}")


@cli.command()
def status() -> None:
    """Show whether the bridge is reachable and the robot connected."""
    info = _run(client.health())
    hardware = (
        "dry-run" if info["dry_run"] else "connected" if info["robot_connected"] else "offline"
    )
    click.echo(f"🤖 bridge up, robot {hardware}, {info['queued']} queued")


if __name__ == "__main__":
    cli()
