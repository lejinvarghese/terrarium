"""On-robot text-to-speech with Piper: no network, no API key, no quota.

Piper and its voice files live under ~/terrarium-reachy (lib/ and voices/). Voices
load lazily and stay cached, since loading one takes several seconds on the robot.
"""

import os
import threading
from collections.abc import Iterator
from pathlib import Path

VOICE_DIR = Path(os.getenv("REACHY_VOICE_DIR", Path.home() / "terrarium-reachy" / "voices"))
DEFAULT_VOICE = "en_GB-northern_english_male-medium"
PERSONA_VOICES = {
    "casper": DEFAULT_VOICE,
    "cassia": "en_US-amy-medium",
    "pepper": "en_GB-alba-medium",
    "nyx": "en_US-ryan-medium",
    "sage": "en_GB-alba-medium",
    "freya": "en_US-amy-medium",
    "nigella": "en_GB-alba-medium",
    "anya": "en_US-amy-medium",
}


class LocalVoice:
    """Lazily loaded Piper voices, one per persona."""

    def __init__(self) -> None:
        self._voices: dict[str, object] = {}
        self._lock = threading.Lock()

    @staticmethod
    def installed(name: str) -> bool:
        return (VOICE_DIR / f"{name}.onnx").exists()

    @classmethod
    def voice_name(cls, persona: str | None, override: str | None = None) -> str:
        """The voice for a persona, or the explicitly requested one when it is installed."""
        if override and cls.installed(override):
            return override
        name = PERSONA_VOICES.get((persona or "").lower(), DEFAULT_VOICE)
        return name if cls.installed(name) else DEFAULT_VOICE

    def _load(self, name: str):
        with self._lock:
            if name not in self._voices:
                from piper import PiperVoice

                self._voices[name] = PiperVoice.load(str(VOICE_DIR / f"{name}.onnx"))
            return self._voices[name]

    def preload(self) -> None:
        """Load the default voice now so the first reply isn't delayed."""
        self._load(DEFAULT_VOICE)

    def chunks(
        self, text: str, persona: str | None = None, voice_override: str | None = None
    ) -> Iterator[tuple[bytes, int]]:
        """Yield (16-bit mono PCM, sample_rate) one sentence at a time."""
        voice = self._load(self.voice_name(persona, voice_override))
        for chunk in voice.synthesize(text):
            yield chunk.audio_int16_bytes, chunk.sample_rate
