"""Reachy bridge: runs on the robot and plays what Terrarium sends it.

Terrarium synthesizes speech and posts the audio here, so the robot needs no
API keys. Requests are queued and played one at a time, so several agents can
talk without talking over each other.
"""

import asyncio
import base64
import binascii
import os
import traceback
from contextlib import asynccontextmanager

import click
import uvicorn
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from src.portals.reachy.emotions import EMOTIONS
from src.portals.reachy.local_voice import LocalVoice
from src.portals.reachy.robot import Robot, run_blocking

TOKEN = os.getenv("REACHY_BRIDGE_TOKEN")
HOST = os.getenv("REACHY_BRIDGE_HOST", "127.0.0.1")
PORT = int(os.getenv("REACHY_BRIDGE_PORT", "8770"))
QUEUE_LIMIT = 20
MAX_AUDIO_BYTES = 8_000_000
SETTLE_SECONDS = 0.5  # let the speaker's last sound die away before recording

robot = Robot()
voice = LocalVoice()
queue: asyncio.Queue = asyncio.Queue(maxsize=QUEUE_LIMIT)


class PlayRequest(BaseModel):
    audio_b64: str = Field(min_length=1, description="16-bit signed mono PCM, base64")
    sample_rate: int = Field(default=24000, ge=8000, le=48000)
    emotion: str | None = None


class SayRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    persona: str | None = None
    voice: str | None = Field(
        default=None, description="Installed Piper voice, e.g. en_US-joe-medium"
    )
    emotion: str | None = None


class ListenRequest(BaseModel):
    wait_seconds: float = Field(default=8.0, ge=1, le=30, description="Give up if no one speaks")
    max_seconds: float = Field(default=15.0, ge=2, le=30, description="Longest single utterance")
    silence_seconds: float = Field(default=1.2, ge=0.4, le=3, description="Pause that ends it")


class LookRequest(BaseModel):
    max_width: int = Field(default=960, ge=160, le=1280)


class EmoteRequest(BaseModel):
    emotion: str


def require_token(authorization: str | None = Header(default=None)) -> None:
    if TOKEN and authorization != f"Bearer {TOKEN}":
        raise HTTPException(status_code=401, detail="Invalid token")


def _check_emotion(emotion: str | None) -> None:
    if emotion and emotion not in EMOTIONS:
        raise HTTPException(status_code=422, detail=f"emotion must be one of {EMOTIONS}")


async def _play(job: dict) -> None:
    if job["kind"] == "emote":
        await run_blocking(robot.emote, job["emotion"])
    elif job["kind"] == "say":
        await run_blocking(_speak_locally, job)
    else:
        await run_blocking(robot.speak, job["pcm"], job["sample_rate"], job["emotion"])


def _speak_locally(job: dict) -> None:
    chunks = voice.chunks(job["text"], job["persona"], job["voice"])
    robot.speak_stream(chunks, job["emotion"])


async def _worker() -> None:
    while True:
        job = await queue.get()
        try:
            await _play(job)
        except Exception as e:
            click.secho(f"🔥 Reachy job failed: {e}", fg="red")
        finally:
            if job["kind"] != "emote":
                robot.speech_pending -= 1
            queue.task_done()


@asynccontextmanager
async def lifespan(_: FastAPI):
    await run_blocking(robot.connect)
    try:
        await run_blocking(voice.preload)
    except Exception as e:
        click.secho(f"⚠️  Local voice unavailable: {e}", fg="yellow")
    worker = asyncio.create_task(_worker())
    yield
    worker.cancel()
    await run_blocking(robot.close)


app = FastAPI(title="Reachy bridge", lifespan=lifespan, dependencies=[Depends(require_token)])


def _enqueue(job: dict) -> int:
    try:
        queue.put_nowait(job)
    except asyncio.QueueFull as e:
        raise HTTPException(status_code=429, detail="Reachy is busy; queue is full") from e
    if job["kind"] != "emote":
        robot.speech_pending += 1
    return queue.qsize()


@app.post("/play")
async def play(request: PlayRequest) -> dict:
    _check_emotion(request.emotion)
    try:
        pcm = base64.b64decode(request.audio_b64, validate=True)
    except (binascii.Error, ValueError) as e:
        raise HTTPException(status_code=422, detail="audio_b64 is not valid base64") from e
    if not pcm or len(pcm) % 2 or len(pcm) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=422, detail="audio must be non-empty 16-bit PCM")

    position = _enqueue(
        {"kind": "play", "pcm": pcm, "sample_rate": request.sample_rate, "emotion": request.emotion}
    )
    return {"status": "queued", "position": position}


@app.post("/say")
async def say(request: SayRequest) -> dict:
    _check_emotion(request.emotion)
    if request.voice and not voice.installed(request.voice):
        raise HTTPException(status_code=422, detail=f"voice not installed: {request.voice}")
    position = _enqueue(
        {
            "kind": "say",
            "text": request.text,
            "persona": request.persona,
            "voice": request.voice,
            "emotion": request.emotion,
        }
    )
    chosen = voice.voice_name(request.persona, request.voice)
    return {"status": "queued", "position": position, "voice": chosen}


@app.post("/listen")
async def listen(request: ListenRequest) -> dict:
    """Record one utterance once he has finished speaking, so he never hears himself."""
    if robot.speech_pending:
        await queue.join()
        await asyncio.sleep(SETTLE_SECONDS)  # let the room go quiet after he stops speaking
    try:
        pcm, seconds, interrupted = await run_blocking(
            robot.listen, request.wait_seconds, request.max_seconds, request.silence_seconds
        )
    except Exception as e:
        click.secho(f"🔥 listen failed: {type(e).__name__}: {e}", fg="red")
        traceback.print_exc()
        raise HTTPException(
            status_code=500, detail=f"listen failed: {type(e).__name__}: {e}"
        ) from e
    return {
        "heard": bool(pcm),
        "interrupted": interrupted,
        "audio_b64": base64.b64encode(pcm).decode(),
        "sample_rate": robot.input_rate(),
        "seconds": round(seconds, 2),
    }


@app.post("/look")
async def look(request: LookRequest) -> dict:
    """A photo from the head camera."""
    try:
        jpeg = await run_blocking(robot.look, request.max_width)
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e)) from e
    return {"image_b64": base64.b64encode(jpeg).decode(), "bytes": len(jpeg)}


@app.post("/emote")
async def emote(request: EmoteRequest) -> dict:
    if request.emotion not in EMOTIONS:
        raise HTTPException(status_code=422, detail=f"emotion must be one of {EMOTIONS}")
    return {"status": "queued", "position": _enqueue({"kind": "emote", "emotion": request.emotion})}


@app.get("/health")
async def health() -> dict:
    return {"robot_connected": robot.connected, "dry_run": robot.dry_run, "queued": queue.qsize()}


def main() -> None:
    if not TOKEN and HOST != "127.0.0.1":
        raise SystemExit("REACHY_BRIDGE_TOKEN is required when binding beyond localhost")
    uvicorn.run(app, host=HOST, port=PORT)


if __name__ == "__main__":
    main()
