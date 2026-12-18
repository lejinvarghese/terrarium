"""Command line for talking through Reachy: `dev reachy say "hello"`."""

import asyncio
import sys
import wave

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


def _write_wav(path: str, pcm: bytes, rate: int) -> None:
    with wave.open(path, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(pcm)


@cli.command()
@click.option("--wait", default=8.0, show_default=True, help="Seconds to wait for someone to speak")
@click.option(
    "--save", type=click.Path(dir_okay=False), help="Also save the recording as a WAV file"
)
@click.option("--debug", is_flag=True, help="Show every Whisper segment with its confidence")
def listen(wait: float, save: str | None, debug: bool) -> None:
    """Listen once and print what was said (a test of the microphone and speech-to-text)."""
    from src.portals.reachy.stt import Transcriber

    click.echo("🎤 listening...")
    heard = _run(client.listen(wait=wait))
    if not heard["heard"]:
        click.echo("(nobody spoke)")
        return
    click.echo(f"captured {heard['seconds']}s, transcribing...")
    if save:
        _write_wav(save, heard["pcm"], heard["sample_rate"])
        click.echo(f"saved {save}")

    transcriber = Transcriber()
    if debug:
        for seg in transcriber.segments(heard["pcm"], heard["sample_rate"]):
            click.echo(
                f"  {seg['start']:.1f}-{seg['end']:.1f}s no_speech={seg['no_speech_prob']:.2f} "
                f"logprob={seg['avg_logprob']:.2f} {seg['text']!r}"
            )
    text = transcriber.transcribe(heard["pcm"], heard["sample_rate"])
    click.echo(f"📝 {text or '(nothing intelligible)'}")


@cli.command()
@click.option("-p", "--persona", default="casper", show_default=True, help="Agent to talk with")
@click.option("--wait", default=8.0, show_default=True, help="Seconds to wait for you to speak")
@click.option("--silence", default=1.2, show_default=True, help="Pause that ends your turn")
@click.option(
    "--wake/--no-wake",
    default=False,
    help="Only respond after hearing the wake word (then keep talking freely for a while)",
)
@click.option("--wake-word", help="Wake word to listen for (default: the persona's name)")
def converse(persona: str, wait: float, silence: float, wake: bool, wake_word: str | None) -> None:
    """Talk with an agent through Reachy until you press Ctrl+C or say "stop listening"."""
    from src.portals.reachy.converse import Brain, Conversation
    from src.portals.reachy.stt import Transcriber

    transcriber = Transcriber()
    brain = Brain(persona)
    conversation = Conversation(
        listen=lambda: client.listen(wait=wait, silence=silence),
        transcribe=transcriber.transcribe,
        ask=brain.ask,
        say=lambda text: client.say(text, persona=persona),
        think=lambda: client.emote("curious"),
        wake_word=(wake_word or persona) if wake else None,
    )

    click.echo("⏳ loading speech model...")
    transcriber._load()
    if wake:
        click.echo(f'🎙️  waiting for "{wake_word or persona}". Ctrl+C to stop.')
    else:
        click.echo(f'🎙️  talking with {persona}. Ctrl+C to stop, or say "stop listening".')

    async def session() -> None:
        brain.start()
        try:
            await conversation.run()
        finally:
            await brain.close()

    try:
        _run(session())
    except KeyboardInterrupt:
        click.echo("\n👋 stopped")


@cli.command()
@click.option(
    "--save",
    type=click.Path(dir_okay=False),
    default="reachy_look.jpg",
    show_default=True,
    help="Where to write the photo",
)
def look(save: str) -> None:
    """Take a photo with Reachy's head camera (a test of what the agents can see)."""
    jpeg = _run(client.look())
    with open(save, "wb") as f:
        f.write(jpeg)
    click.echo(f"📷 saved {save} ({len(jpeg) // 1024} KB)")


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
