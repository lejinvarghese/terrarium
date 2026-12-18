"""Tests for the Reachy bridge (robot side) and client (Terrarium side), in dry-run."""

import base64
import os

os.environ["REACHY_DRY_RUN"] = "1"
os.environ.pop("REACHY_BRIDGE_TOKEN", None)

from fastapi.testclient import TestClient  # noqa: E402

from src.portals.reachy import bridge, speech  # noqa: E402

SILENCE = base64.b64encode(b"\x00\x00" * 2400).decode()


def test_clean_strips_markdown_links_and_emoji():
    text = "**Good morning!** ☀️ See [the plan](https://x.io/p) or https://y.io\n- first\n- second"
    assert speech.clean_for_speech(text) == "Good morning! See the plan or first second"


def test_clean_drops_code_blocks():
    assert speech.clean_for_speech("Run this:\n```\nrm -rf /\n```\nDone.") == "Run this: Done."


def test_clean_truncates_at_sentence_boundary():
    cleaned = speech.clean_for_speech("One sentence here. " * 10, max_chars=60)
    assert cleaned.endswith(".") and len(cleaned) <= 60


def test_voice_for_known_and_unknown_persona():
    assert speech.voice_for("Cassia", "gemini") == "Kore"
    assert speech.voice_for("Cassia", "openai") == "shimmer"
    assert speech.voice_for("nobody", "gemini") == speech.DEFAULT_VOICES["gemini"]
    assert speech.voice_for(None, "openai") == speech.DEFAULT_VOICES["openai"]


def test_provider_defaults_to_local_piper(monkeypatch):
    monkeypatch.delenv("REACHY_TTS_PROVIDER", raising=False)
    assert speech.provider() == "piper"
    monkeypatch.setenv("REACHY_TTS_PROVIDER", "gemini")
    assert speech.provider() == "gemini"
    monkeypatch.setenv("REACHY_TTS_PROVIDER", "nonsense")
    assert speech.provider() == "piper"


def test_local_voice_falls_back_to_default_when_file_missing(tmp_path, monkeypatch):
    from src.portals.reachy import local_voice

    monkeypatch.setattr(local_voice, "VOICE_DIR", tmp_path)
    assert local_voice.LocalVoice.voice_name("cassia") == local_voice.DEFAULT_VOICE
    (tmp_path / "en_US-amy-medium.onnx").touch()
    assert local_voice.LocalVoice.voice_name("cassia") == "en_US-amy-medium"


def test_play_validates_and_queues():
    with TestClient(bridge.app) as client:
        ok = client.post("/play", json={"audio_b64": SILENCE, "emotion": "happy"})
        assert ok.status_code == 200 and ok.json()["status"] == "queued"

        assert client.post("/play", json={"audio_b64": "!!!"}).status_code == 422
        odd = base64.b64encode(b"\x00\x00\x00").decode()
        assert client.post("/play", json={"audio_b64": odd}).status_code == 422
        assert client.post("/play", json={"audio_b64": SILENCE, "emotion": "x"}).status_code == 422
        say = client.post("/say", json={"text": "Hi there", "persona": "cassia", "emotion": "nod"})
        assert say.status_code == 200 and say.json()["status"] == "queued"
        assert client.post("/say", json={"text": "Hi", "emotion": "x"}).status_code == 422
        assert client.post("/emote", json={"emotion": "nod"}).status_code == 200
        assert client.post("/emote", json={"emotion": "explode"}).status_code == 422

        health = client.get("/health").json()
        assert health["dry_run"] is True and health["robot_connected"] is False


def test_token_enforced(monkeypatch):
    monkeypatch.setattr(bridge, "TOKEN", "secret")
    with TestClient(bridge.app) as client:
        assert client.get("/health").status_code == 401
        assert client.get("/health", headers={"Authorization": "Bearer secret"}).status_code == 200
