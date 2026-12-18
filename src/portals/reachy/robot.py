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
        self.speech_pending = 0  # speech queued or playing; listening yields to it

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
            self._mini.media.start_recording()  # stopping it later would flush playback too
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
            self._mini.media.stop_recording()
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

    def listen(self, wait: float, longest: float, silence: float) -> tuple[bytes, float, bool]:
        """Record one utterance as 16-bit mono PCM at the microphone rate.

        Returns (pcm, seconds, interrupted); pcm is empty if nobody spoke. Listening
        gives way as soon as speech is queued, so a reply is never held up by it.
        """
        if self._mini is None:
            click.secho("🎤 [dry] listening", fg="cyan")
            time.sleep(min(wait, 1.0))
            return b"", 0.0, False

        media = self._mini.media
        rate = media.get_input_audio_samplerate()
        with self._lock:
            phases: dict[str, float] = {}
            listener = Listener(
                media, wait, longest, silence, should_stop=lambda: self.speech_pending > 0
            )
            try:
                self._timed(phases, "wake", self._ensure_awake)
                self._timed(phases, "gesture", self._listening_gesture)
                self._timed(phases, "drain", self._drain, media)
                audio = self._timed(phases, "record", listener.record)
            finally:
                self._timed(phases, "rest", self._rest)
            slow = {k: round(v, 1) for k, v in phases.items() if v > 0.7}
            if listener.slowest_read > 0.5:
                slow["slowest_mic_read"] = round(listener.slowest_read, 1)
            if slow:
                click.secho(f"⏱  listen phases (s): {slow}", fg="yellow")

        if audio is None:
            return b"", 0.0, listener.interrupted
        pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16).tobytes()
        return pcm, len(audio) / rate, False

    def look(self, max_width: int = 960) -> bytes:
        """A JPEG of what the head camera sees, scaled down to max_width pixels wide."""
        if self._mini is None:
            raise RuntimeError("camera unavailable in dry-run")
        import cv2

        frame = None
        for _ in range(10):  # the first frames after a quiet spell can be empty
            frame = self._mini.media.get_frame()
            if frame is not None:
                break
            time.sleep(0.2)
        if frame is None:
            raise RuntimeError("the camera returned no image")
        height, width = frame.shape[:2]
        if width > max_width:
            frame = cv2.resize(frame, (max_width, int(height * max_width / width)))
        ok, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
        if not ok:
            raise RuntimeError("could not encode the camera image")
        return jpeg.tobytes()

    def _listening_gesture(self) -> None:
        try:
            self.emote("listening")
        except Exception as e:
            click.secho(f"⚠️  Listening gesture skipped: {e}", fg="yellow")

    @staticmethod
    def _timed(phases: dict[str, float], name: str, fn, *args):
        started = time.monotonic()
        try:
            return fn(*args)
        finally:
            phases[name] = time.monotonic() - started

    @staticmethod
    def _drain(media) -> None:
        """Discard microphone audio that piled up while nobody was listening.

        Backlogged chunks come back instantly; a slower one is live audio, which is kept.
        """
        for _ in range(250):
            started = time.monotonic()
            chunk = media.get_audio_sample()
            if chunk is None or time.monotonic() - started > DRAIN_LIVE_SECONDS:
                return

    def input_rate(self) -> int:
        return self._mini.media.get_input_audio_samplerate() if self._mini else 16000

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


DRAIN_LIVE_SECONDS = 0.008  # a chunk slower than this was waited for, so it is live
MAX_SPEECH_THRESHOLD = 0.03  # speech during calibration must not make the robot deaf
MIN_SPEECH_LEVEL = 0.008  # smoothed RMS above which a chunk counts as speech
NOISE_MARGIN = 4.0  # speech must also exceed the room's noise floor by this factor
START_CHUNKS = 3  # consecutive loud chunks (~50 ms) that begin an utterance
PREROLL_CHUNKS = 25  # ~0.4 s of audio kept from before the utterance starts
LEVEL_SMOOTHING = 0.4


class Listener:
    """Records one utterance from the microphone: waits for speech, stops at silence."""

    def __init__(
        self, media, wait: float, longest: float, silence: float, should_stop=lambda: False
    ) -> None:
        self.media = media
        self.should_stop = should_stop
        self.interrupted = False
        self.slowest_read = 0.0
        self.wait = wait
        self.longest = longest
        self.silence = silence
        self.threshold = MIN_SPEECH_LEVEL
        self.level = 0.0

    def _calibrate(self, seconds: float = 0.3) -> None:
        """Measure the room's noise floor so the speech threshold adapts to it."""
        levels = []
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            chunk = self.media.get_audio_sample()
            if chunk is not None and len(chunk):
                levels.append(float(np.sqrt((chunk.mean(axis=1) ** 2).mean())))
        floor = float(np.median(levels)) if levels else 0.0
        self.threshold = min(MAX_SPEECH_THRESHOLD, max(MIN_SPEECH_LEVEL, floor * NOISE_MARGIN))

    def _is_loud(self, mono: np.ndarray) -> bool:
        rms = float(np.sqrt((mono**2).mean()))
        self.level += LEVEL_SMOOTHING * (rms - self.level)
        return self.level > self.threshold

    def _next_chunk(self) -> np.ndarray | None:
        """The next microphone chunk as mono, or None if none arrived in time."""
        started = time.monotonic()
        chunk = self.media.get_audio_sample()
        self.slowest_read = max(self.slowest_read, time.monotonic() - started)
        return chunk.mean(axis=1) if chunk is not None and len(chunk) else None

    def _wait_for_speech(self) -> list[np.ndarray] | None:
        """Audio from just before speech began, or None if nobody spoke in time."""
        started = time.monotonic()
        preroll: list[np.ndarray] = []
        loud_run = 0
        while time.monotonic() - started <= self.wait:
            if self.should_stop():
                self.interrupted = True
                return None
            mono = self._next_chunk()
            if mono is None:
                continue
            preroll = (preroll + [mono])[-PREROLL_CHUNKS:]
            loud_run = loud_run + 1 if self._is_loud(mono) else 0
            if loud_run >= START_CHUNKS:
                return preroll
        return None

    def _record_until_silence(self, voiced: list[np.ndarray]) -> np.ndarray:
        """Keep recording until a long enough pause, the utterance limit, or queued speech."""
        started = last_voice = time.monotonic()
        while not self.should_stop():
            mono = self._next_chunk()
            if mono is not None:
                voiced.append(mono)
                if self._is_loud(mono):
                    last_voice = time.monotonic()
            now = time.monotonic()
            if now - last_voice > self.silence or now - started > self.longest:
                break
        return np.concatenate(voiced)

    def record(self) -> np.ndarray | None:
        """Mono float audio of one utterance, or None if nobody spoke in time."""
        self._calibrate()
        voiced = self._wait_for_speech()
        return None if voiced is None else self._record_until_silence(voiced)


async def run_blocking(fn, *args):
    """Run a blocking robot call off the event loop."""
    return await asyncio.get_running_loop().run_in_executor(None, fn, *args)
