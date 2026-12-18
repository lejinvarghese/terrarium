"""Text preparation and synthesis for speaking through Reachy Mini."""

import base64
import os
import re

import httpx

OPENAI_TTS_URL = "https://api.openai.com/v1/audio/speech"
GEMINI_TTS_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
OPENAI_MODEL = "gpt-4o-mini-tts"
GEMINI_MODEL = "gemini-2.5-flash-preview-tts"
# Both providers return raw PCM: 24 kHz, 16-bit signed, mono, little-endian
TTS_SAMPLE_RATE = 24000
TTS_TIMEOUT = float(os.getenv("REACHY_TTS_TIMEOUT", "45"))
MAX_SPOKEN_CHARS = int(os.getenv("REACHY_MAX_SPOKEN_CHARS", "600"))

OPENAI_VOICES = {
    "casper": "ash",
    "cassia": "shimmer",
    "pepper": "coral",
    "nyx": "echo",
    "sage": "sage",
    "freya": "nova",
    "nigella": "fable",
    "anya": "ballad",
}
GEMINI_VOICES = {
    "casper": "Puck",
    "cassia": "Kore",
    "pepper": "Zephyr",
    "nyx": "Charon",
    "sage": "Sulafat",
    "freya": "Fenrir",
    "nigella": "Leda",
    "anya": "Aoede",
}
DEFAULT_VOICES = {"gemini": "Kore", "openai": "alloy"}

_CODE_BLOCK = re.compile(r"```.*?```", re.DOTALL)
_MD_LINK = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_URL = re.compile(r"https?://\S+")
_MD_MARKS = re.compile(r"[*_`#>~]+")
_BULLET = re.compile(r"^\s*[-•]\s+", re.MULTILINE)
_EMOJI = re.compile("[\U0001f300-\U0001faff\U00002600-\U000027bf\U0001f000-\U0001f2ff️‍]")


def clean_for_speech(text: str, max_chars: int = MAX_SPOKEN_CHARS) -> str:
    """Strip markdown, links, code and emoji so the text reads naturally aloud.

    Long text is cut at the last sentence boundary within max_chars.
    """
    text = _CODE_BLOCK.sub(" ", text)
    text = _MD_LINK.sub(r"\1", text)
    text = _URL.sub("", text)
    text = _BULLET.sub("", text)
    text = _MD_MARKS.sub("", text)
    text = _EMOJI.sub("", text)
    text = re.sub(r"\s+", " ", text).strip()

    if len(text) <= max_chars:
        return text

    clipped = text[:max_chars]
    boundary = max(clipped.rfind(". "), clipped.rfind("! "), clipped.rfind("? "))
    return clipped[: boundary + 1] if boundary > max_chars // 2 else clipped.rstrip() + "…"


def provider() -> str:
    """TTS provider: "piper" (on-robot, the default), "gemini" or "openai"."""
    chosen = os.getenv("REACHY_TTS_PROVIDER", "piper").lower()
    return chosen if chosen in ("piper", *DEFAULT_VOICES) else "piper"


def voice_for(persona: str | None, tts_provider: str | None = None) -> str:
    """Voice assigned to a persona for the given (or active) provider."""
    active = tts_provider or provider()
    if active == "piper":
        active = "gemini" if os.getenv("GEMINI_API_KEY") else "openai"
    voices = GEMINI_VOICES if active == "gemini" else OPENAI_VOICES
    return voices.get((persona or "").lower(), DEFAULT_VOICES[active])


def _raise_for_status(response: httpx.Response, name: str) -> None:
    """Raise with the provider's own error message, which says why a request failed."""
    if response.is_success:
        return
    try:
        detail = response.json()["error"]["message"]
    except (ValueError, KeyError, TypeError):
        detail = response.text
    if response.status_code == 429:
        raise RuntimeError(f"{name} rate limit or quota reached; try again shortly")
    raise RuntimeError(f"{name} TTS failed ({response.status_code}): {detail[:200]}")


async def _synthesize_gemini(text: str, persona: str | None) -> bytes:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not set")

    model = os.getenv("REACHY_TTS_MODEL", GEMINI_MODEL)
    # Gemini answers short text as a prompt unless told to read it verbatim
    prompt = f"Read the following aloud exactly as written, in a warm, natural voice:\n\n{text}"
    async with httpx.AsyncClient(timeout=TTS_TIMEOUT) as client:
        response = await client.post(
            GEMINI_TTS_URL.format(model=model),
            headers={"x-goog-api-key": api_key},
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {
                    "responseModalities": ["AUDIO"],
                    "speechConfig": {
                        "voiceConfig": {
                            "prebuiltVoiceConfig": {"voiceName": voice_for(persona, "gemini")}
                        }
                    },
                },
            },
        )
    _raise_for_status(response, "Gemini")
    try:
        part = response.json()["candidates"][0]["content"]["parts"][0]["inlineData"]
        return base64.b64decode(part["data"])
    except (KeyError, IndexError, TypeError) as e:
        raise RuntimeError("Gemini TTS returned no audio") from e


async def _synthesize_openai(text: str, persona: str | None) -> bytes:
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is not set")

    async with httpx.AsyncClient(timeout=TTS_TIMEOUT) as client:
        response = await client.post(
            OPENAI_TTS_URL,
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": os.getenv("REACHY_TTS_MODEL", OPENAI_MODEL),
                "voice": voice_for(persona, "openai"),
                "input": text,
                "response_format": "pcm",
            },
        )
    _raise_for_status(response, "OpenAI")
    return response.content


async def synthesize(text: str, persona: str | None = None) -> bytes:
    """Synthesize text to raw PCM (24 kHz, 16-bit, mono) with the active provider.

    A request that times out is retried once; providers occasionally stall.
    """
    name = provider()
    backend = _synthesize_gemini if name == "gemini" else _synthesize_openai
    for attempt in (1, 2):
        try:
            return await backend(text, persona)
        except httpx.TimeoutException as e:
            if attempt == 2:
                raise RuntimeError(
                    f"{name.title()} TTS timed out twice ({TTS_TIMEOUT:.0f}s each)"
                ) from e
    raise AssertionError("unreachable")
