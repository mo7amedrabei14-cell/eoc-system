"""Voice transcription adapter tests.

The adapter is exercised without any network access: the provider call is
replaced, so these tests pin the contract (types, size, language hint, error
mapping) rather than the provider's behaviour.
"""

from __future__ import annotations

import pytest

from intelligence import voice
from intelligence.voice import (
    VoiceInputError,
    VoiceUnavailableError,
    language_hint,
    transcribe,
)


class _Response:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self._payload = payload if payload is not None else {"text": "كم عدد المهام؟"}

    def json(self):
        return self._payload


def _enable(monkeypatch, settings):
    monkeypatch.setattr(settings, "voice_transcription_provider", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setenv("INTELLIGENCE_LLM_API_KEY", "")


def test_language_hint_maps_egyptian_arabic(monkeypatch, settings):
    assert language_hint("ar-EG") == "ar"
    assert language_hint("en-US") == "en"
    assert language_hint("ar") == "ar"


def test_empty_recording_is_rejected_before_any_provider_call(monkeypatch, settings):
    _enable(monkeypatch, settings)
    with pytest.raises(VoiceInputError):
        transcribe(settings, data=b"", content_type="audio/webm")


def test_unsupported_container_is_rejected(monkeypatch, settings):
    _enable(monkeypatch, settings)
    with pytest.raises(VoiceInputError):
        transcribe(settings, data=b"12345", content_type="application/pdf")


def test_oversized_recording_is_rejected(monkeypatch, settings):
    _enable(monkeypatch, settings)
    monkeypatch.setattr(settings, "voice_max_audio_bytes", 4)
    with pytest.raises(VoiceInputError):
        transcribe(settings, data=b"12345", content_type="audio/webm")


def test_disabled_provider_reports_rather_than_guessing(monkeypatch, settings):
    monkeypatch.setattr(settings, "voice_transcription_provider", "disabled")
    with pytest.raises(VoiceUnavailableError):
        transcribe(settings, data=b"12345", content_type="audio/webm")


def test_successful_transcription_returns_trimmed_text(monkeypatch, settings):
    _enable(monkeypatch, settings)
    captured = {}

    def fake_post(url, **kwargs):
        captured["url"] = url
        captured["data"] = kwargs.get("data")
        captured["files"] = kwargs.get("files")
        return _Response(200, {"text": "  عدد المهام حسب الفرع  "})

    monkeypatch.setattr(voice.requests, "post", fake_post)
    result = transcribe(
        settings, data=b"audio-bytes", content_type="audio/webm;codecs=opus", language="ar-EG"
    )

    assert result["text"] == "عدد المهام حسب الفرع"
    assert result["language"] == "ar"
    assert captured["data"]["language"] == "ar"
    assert captured["files"]["file"][2] == "audio/webm"


def test_provider_rejection_is_reported_without_leaking_body(monkeypatch, settings):
    _enable(monkeypatch, settings)
    monkeypatch.setattr(
        voice.requests, "post", lambda *a, **k: _Response(401, {"error": "secret detail"})
    )
    with pytest.raises(VoiceUnavailableError) as excinfo:
        transcribe(settings, data=b"audio", content_type="audio/webm")
    assert "secret detail" not in str(excinfo.value)


def test_empty_transcript_is_an_input_error(monkeypatch, settings):
    _enable(monkeypatch, settings)
    monkeypatch.setattr(voice.requests, "post", lambda *a, **k: _Response(200, {"text": "   "}))
    with pytest.raises(VoiceInputError):
        transcribe(settings, data=b"audio", content_type="audio/webm")


def test_network_failure_is_a_typed_error(monkeypatch, settings):
    _enable(monkeypatch, settings)

    def boom(*args, **kwargs):
        raise OSError("no route to host")

    monkeypatch.setattr(voice.requests, "post", boom)
    with pytest.raises(VoiceUnavailableError):
        transcribe(settings, data=b"audio", content_type="audio/webm")


def test_transcription_result_carries_no_audio(monkeypatch, settings):
    _enable(monkeypatch, settings)
    monkeypatch.setattr(voice.requests, "post", lambda *a, **k: _Response(200, {"text": "نص"}))
    result = transcribe(settings, data=b"unique-audio-marker", content_type="audio/webm")

    # The adapter returns transcribed text only: no bytes, no file path, and no
    # metadata that could be replayed as audio.
    assert set(result) == {"text", "language", "provider", "model"}
    assert "unique-audio-marker" not in str(result)
