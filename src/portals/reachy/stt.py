"""Speech-to-text on the Terrarium host with faster-whisper: local, free, no audio leaves the house."""

import os
import threading

import click
import numpy as np

STT_MODEL = os.getenv("REACHY_STT_MODEL", "small.en")
STT_DEVICE = os.getenv("REACHY_STT_DEVICE", "auto")  # auto: GPU if it works, else CPU
STT_COMPUTE = os.getenv("REACHY_STT_COMPUTE", "")  # empty: float16 on GPU, int8 on CPU
STT_LANGUAGE = os.getenv("REACHY_STT_LANGUAGE", "en")

NAMES_HINT = "Casper, Cassia, Reachy, Pepper, Nyx, Sage, Freya, Nigella, Anya."  # biases spelling
MAX_NO_SPEECH_PROB = 0.6  # segments Whisper thinks are not speech
MIN_AVG_LOGPROB = -1.0  # segments Whisper is unsure about
# Whisper tends to invent these on near-silence
PHANTOM_PHRASES = {"thank you.", "thanks for watching.", "you", "bye.", "thank you for watching."}


def pcm_to_float(pcm: bytes) -> np.ndarray:
    """16-bit mono PCM bytes to float32 in [-1, 1]."""
    return np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0


def keep_segment(no_speech_prob: float, avg_logprob: float) -> bool:
    return no_speech_prob <= MAX_NO_SPEECH_PROB and avg_logprob >= MIN_AVG_LOGPROB


def is_phantom(text: str) -> bool:
    return text.strip().lower() in PHANTOM_PHRASES


def _device_attempts() -> list[tuple[str, str]]:
    """(device, compute type) pairs to try in order."""
    if STT_DEVICE != "auto":
        return [(STT_DEVICE, STT_COMPUTE or ("float16" if STT_DEVICE == "cuda" else "int8"))]
    return [("cuda", STT_COMPUTE or "float16"), ("cpu", STT_COMPUTE or "int8")]


def _load_checked(model_class, device: str, compute: str):
    """Load the model and prove it runs: a GPU can load yet fail on first use."""
    model = model_class(STT_MODEL, device=device, compute_type=compute)
    list(model.transcribe(np.zeros(8000, dtype=np.float32), language=STT_LANGUAGE)[0])
    click.secho(f"🧠 speech model on {device} ({compute})", dim=True)
    return model


class Transcriber:
    """Lazily loads one Whisper model and transcribes 16 kHz mono utterances."""

    def __init__(self) -> None:
        self._model = None
        self._lock = threading.Lock()

    def _load(self):
        with self._lock:
            if self._model is None:
                from faster_whisper import WhisperModel

                self._model = self._build(WhisperModel)
            return self._model

    @staticmethod
    def _build(model_class):
        """The model on the GPU when one works (checked by a trial run), else on the CPU."""
        attempts = _device_attempts()
        for device, compute in attempts[:-1]:
            try:
                return _load_checked(model_class, device, compute)
            except Exception as e:
                click.secho(f"   {device} unavailable ({str(e)[:80]}); trying the next", dim=True)
        return _load_checked(model_class, *attempts[-1])

    def segments(self, pcm: bytes, sample_rate: int = 16000, vad: bool = True) -> list[dict]:
        """Every segment Whisper produced, with its confidence, before any filtering."""
        if sample_rate != 16000:
            raise ValueError(f"expected 16 kHz audio, got {sample_rate}")
        found, _ = self._load().transcribe(
            pcm_to_float(pcm),
            language=STT_LANGUAGE,
            vad_filter=vad,
            condition_on_previous_text=False,
            beam_size=1,
            initial_prompt=NAMES_HINT,
        )
        return [
            {
                "start": seg.start,
                "end": seg.end,
                "no_speech_prob": seg.no_speech_prob,
                "avg_logprob": seg.avg_logprob,
                "text": seg.text.strip(),
            }
            for seg in found
        ]

    def transcribe(self, pcm: bytes, sample_rate: int = 16000) -> str:
        """Text of what was said, or an empty string if nothing intelligible was heard."""
        text = " ".join(
            seg["text"]
            for seg in self.segments(pcm, sample_rate)
            if keep_segment(seg["no_speech_prob"], seg["avg_logprob"])
        ).strip()
        return "" if is_phantom(text) else text
