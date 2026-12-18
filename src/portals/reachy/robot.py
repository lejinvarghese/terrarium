"""Robot adapter: the only module that touches the Reachy Mini SDK.

Without the SDK installed, or with REACHY_DRY_RUN=1, the adapter logs what it
would do, so the rest of the pipeline can be exercised without hardware.
"""

import asyncio
import os
import threading
import time
from math import radians

import click
import numpy as np


class Robot:
    """Speaks and gestures through a Reachy Mini."""

    def __init__(self) -> None:
        self._mini = None
        self._lock = threading.Lock()
        self.dry_run = os.getenv("REACHY_DRY_RUN") == "1"

    def connect(self) -> None:
        """Connect to the daemon, falling back to dry-run when unavailable."""
        if self.dry_run:
            click.secho("🤖 Reachy dry-run: no hardware will be used", fg="yellow")
            return
        try:
            from reachy_mini import ReachyMini

            mode = os.getenv("REACHY_CONNECTION_MODE")  # "localhost_only" | "network" | unset=auto
            self._mini = ReachyMini(connection_mode=mode) if mode else ReachyMini()
            self._mini.media.start_playing()
            self._ensure_awake()
            click.secho("🤖 Reachy connected", fg="green")
        except Exception as e:
            self._mini = None
            self.dry_run = True
            click.secho(f"⚠️  Reachy unavailable ({e}); running dry", fg="yellow")

    def close(self) -> None:
        if self._mini is None:
            return
        try:
            self._mini.media.stop_playing()
        finally:
            self._mini.__exit__(None, None, None)
            self._mini = None

    @property
    def connected(self) -> bool:
        return self._mini is not None

    def speak(self, pcm: bytes, source_rate: int, emotion: str | None = None) -> None:
        """Play 16-bit mono PCM through the speaker, animating while it plays."""
        self.speak_stream([(pcm, source_rate)], emotion)

    def speak_stream(self, chunks, emotion: str | None = None) -> None:
        """Play (pcm, sample_rate) chunks as they arrive, animating while they play.

        Each chunk is pushed as soon as it is produced, so speech starts after the
        first chunk rather than after the whole utterance is synthesized.
        """
        if self._mini is None:
            total = sum(len(pcm) / 2 / rate for pcm, rate in chunks)
            click.secho(f"🔊 [dry] speaking {total:.1f}s ({emotion or 'neutral'})", fg="cyan")
            time.sleep(min(total, 1.0))
            return

        from scipy.signal import resample

        media = self._mini.media
        target_rate = media.get_output_audio_samplerate()
        channels = media.get_output_channels()

        with self._lock:
            self._ensure_awake()
            if emotion:
                self.emote(emotion)
            stop = threading.Event()
            wiggler = threading.Thread(target=self._wiggle_while, args=(stop,), daemon=True)
            wiggler.start()
            started = time.monotonic()
            queued = 0.0
            try:
                for pcm, rate in chunks:
                    samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
                    resampled = resample(samples, int(len(samples) * target_rate / rate))
                    media.push_audio_sample(
                        np.tile(resampled[:, None], (1, channels)).astype(np.float32)
                    )
                    queued += len(resampled) / target_rate
                remaining = started + queued - time.monotonic()
                if remaining > 0:
                    time.sleep(remaining)
            finally:
                stop.set()
                wiggler.join(timeout=2)
                self._rest()

    def _ensure_awake(self) -> None:
        """Turn the motors on; a robot that booted or slept ignores movement commands."""
        try:
            self._mini.enable_motors()
        except Exception as e:
            click.secho(f"⚠️  Could not enable motors: {e}", fg="yellow")

    def emote(self, emotion: str) -> None:
        """Play a named gesture."""
        if self._mini is None:
            click.secho(f"🎭 [dry] emote {emotion}", fg="cyan")
            return

        self._ensure_awake()

        from reachy_mini.utils import create_head_pose

        mini = self._mini
        gestures = {
            "happy": lambda: self._antennas(mini, 40, 40, 0.3, 2),
            "curious": lambda: mini.goto_target(
                head=create_head_pose(roll=15, degrees=True),
                antennas=np.deg2rad([30, -10]),
                duration=0.6,
            ),
            "nod": lambda: self._repeat_pose(mini, [{"pitch": 15}, {"pitch": -5}], 2),
            "shake": lambda: self._repeat_pose(mini, [{"yaw": 15}, {"yaw": -15}], 2),
            "listening": lambda: mini.goto_target(
                head=create_head_pose(pitch=-8, degrees=True),
                antennas=np.deg2rad([20, 20]),
                duration=0.5,
            ),
            "idle": lambda: self._rest(),
        }
        gestures.get(emotion, gestures["idle"])()

    @staticmethod
    def _antennas(mini, left: float, right: float, duration: float, repeats: int) -> None:
        for _ in range(repeats):
            mini.goto_target(antennas=np.deg2rad([left, right]), duration=duration)
            mini.goto_target(antennas=np.deg2rad([-left, -right]), duration=duration)

    @staticmethod
    def _repeat_pose(mini, poses: list[dict], repeats: int) -> None:
        from reachy_mini.utils import create_head_pose

        for _ in range(repeats):
            for pose in poses:
                mini.goto_target(head=create_head_pose(degrees=True, **pose), duration=0.3)

    def _wiggle_while(self, stop: threading.Event) -> None:
        """Gentle antenna motion while speech plays. Missed moves are skipped.

        Speech synthesis can saturate the robot's CPU, so a motion command may time out;
        the animation is decoration and must never interrupt or fail the speech.
        """
        sign = 1
        while not stop.is_set():
            try:
                self._mini.goto_target(antennas=np.deg2rad([sign * 12, -sign * 12]), duration=0.35)
            except Exception:
                stop.wait(0.3)
            sign = -sign

    def _rest(self) -> None:
        """Return to the neutral pose; a missed move leaves the robot where it is."""
        from reachy_mini.utils import create_head_pose

        try:
            self._mini.goto_target(
                head=create_head_pose(), antennas=[radians(0), radians(0)], duration=0.6
            )
        except Exception as e:
            click.secho(f"⚠️  Could not return to rest pose: {e}", fg="yellow")


async def run_blocking(fn, *args):
    """Run a blocking robot call off the event loop."""
    return await asyncio.get_running_loop().run_in_executor(None, fn, *args)
