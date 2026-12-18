"""Client for the Reachy bridge, shared by the MCP server and the Telegram portal."""

import base64
import os

import click
import httpx
from dotenv import load_dotenv

from src.portals.reachy import speech

load_dotenv()

DEFAULT_URL = "http://127.0.0.1:8770"


class ReachyError(RuntimeError):
    """The bridge was unreachable or rejected the request."""


def _config() -> tuple[str, dict[str, str]]:
    base_url = os.getenv("REACHY_BRIDGE_URL", DEFAULT_URL).rstrip("/")
    token = os.getenv("REACHY_BRIDGE_TOKEN")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return base_url, headers


async def _post(path: str, payload: dict) -> dict:
    base_url, headers = _config()
    try:
        async with httpx.AsyncClient(timeout=60) as client:
            response = await client.post(f"{base_url}{path}", json=payload, headers=headers)
        response.raise_for_status()
        return response.json()
    except httpx.HTTPStatusError as e:
        raise ReachyError(f"Reachy bridge rejected the request: {e.response.text}") from e
    except httpx.HTTPError as e:
        raise ReachyError(f"Reachy bridge unreachable at {base_url}: {e}") from e


async def say(
    text: str,
    persona: str | None = None,
    emotion: str | None = None,
    voice: str | None = None,
) -> dict:
    """Speak text on the robot. Returns once the bridge has accepted it.

    The default voice is synthesized on the robot itself. With a cloud provider
    configured, speech is synthesized here and sent as audio; if that fails, the
    robot's own voice is used instead so the message is still heard.
    """
    spoken = speech.clean_for_speech(text)
    if not spoken:
        raise ReachyError("Nothing speakable in text")

    if speech.provider() != "piper" and not voice:
        try:
            pcm = await speech.synthesize(spoken, persona)
            result = await _post(
                "/play",
                {
                    "audio_b64": base64.b64encode(pcm).decode(),
                    "sample_rate": speech.TTS_SAMPLE_RATE,
                    "emotion": emotion,
                },
            )
            return {**result, "spoken_text": spoken}
        except (httpx.HTTPError, RuntimeError) as e:
            click.secho(
                f"⚠️  Cloud voice failed ({e or type(e).__name__}); using local voice", fg="yellow"
            )

    result = await _post(
        "/say", {"text": spoken, "persona": persona, "emotion": emotion, "voice": voice}
    )
    return {**result, "spoken_text": spoken}


async def emote(emotion: str) -> dict:
    """Queue a gesture on the robot."""
    return await _post("/emote", {"emotion": emotion})


async def health() -> dict:
    """Bridge and robot status."""
    base_url, headers = _config()
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            response = await client.get(f"{base_url}/health", headers=headers)
        response.raise_for_status()
        return response.json()
    except httpx.HTTPError as e:
        raise ReachyError(f"Reachy bridge unreachable at {base_url}: {e}") from e
