"""Server-side voice transcription.

The browser can record audio reliably through ``MediaRecorder``, but the Web
Speech API it exposes is a network service that is frequently unavailable in
embedded Chromium builds. Recording therefore stays a browser capability while
transcription is delegated to a provider the installation already has.

Two invariants:

* Audio exists only in memory for the duration of one request. It is never
  written to the namespace, logged, cached, or attached to an audit entry.
* Nothing is invented. If no provider is configured the request is refused with
  an explicit, user-visible reason, and the UI keeps the text path working.

The default provider is the Groq account already configured for planning; it is
only used when its key is present.
"""

from __future__ import annotations

import os

import requests

from intelligence.errors import IntelligenceError

GROQ_ENDPOINT = "https://api.groq.com/openai/v1/audio/transcriptions"

# Content types a browser MediaRecorder or an audio file upload may produce.
ALLOWED_AUDIO_TYPES = frozenset(
    {
        "audio/webm",
        "audio/ogg",
        "audio/wav",
        "audio/x-wav",
        "audio/mpeg",
        "audio/mp4",
        "audio/m4a",
        "audio/x-m4a",
        "audio/aac",
        "audio/flac",
    }
)

# Whisper accepts an ISO-639-1 language hint. Narrowing it is what makes an
# Egyptian-Arabic recording come back as Arabic instead of a best guess.
_LANGUAGE_HINTS = {
    "ar": "ar",
    "ar-eg": "ar",
    "ar-sa": "ar",
    "en": "en",
    "en-us": "en",
    "en-gb": "en",
}


class VoiceUnavailableError(IntelligenceError):
    code = "VOICE_TRANSCRIPTION_UNAVAILABLE"
    http_status = 503


class VoiceInputError(IntelligenceError):
    code = "VOICE_INPUT_INVALID"
    http_status = 422


def _api_key(settings=None) -> str:
    """Resolve the same Groq credential the settings module reports.

    ``INTELLIGENCE_LLM_API_KEY`` belongs to the LLM provider (Gemini by default
    when no provider is set), so it is only a Groq key when Groq is explicitly
    selected. Using the shared resolver prevents the UI from reporting voice as
    available while this call would send the key to the wrong provider.
    """
    from intelligence.settings import groq_api_key

    return groq_api_key() or (os.getenv("GROQ_API_KEY") or "").strip()


def language_hint(language: str | None) -> str:
    value = (language or "ar").strip().lower()
    return _LANGUAGE_HINTS.get(value, "ar" if value.startswith("ar") else "en")


def transcribe(
    settings,
    *,
    data: bytes,
    content_type: str = "audio/webm",
    language: str = "ar",
    filename: str = "recording.webm",
) -> dict:
    """Transcribe one recorded clip. Raises a typed error on any failure."""
    if not data:
        raise VoiceInputError("لم يتم تسجيل أي صوت." if language != "en" else "No audio was recorded.")

    max_bytes = int(getattr(settings, "voice_max_audio_bytes", 8 * 1024 * 1024))
    if len(data) > max_bytes:
        raise VoiceInputError(
            "التسجيل أطول من الحد المسموح." if language != "en" else "The recording exceeds the size limit."
        )

    mime = (content_type or "").split(";")[0].strip().lower()
    if mime not in ALLOWED_AUDIO_TYPES:
        raise VoiceInputError(
            "صيغة الصوت غير مدعومة." if language != "en" else "Unsupported audio format."
        )

    status = settings.voice_transcription_status()
    if not status.get("available"):
        raise VoiceUnavailableError(
            "تحويل الكلام إلى نص غير مُهيأ على الخادم. اكتب سؤالك أو اضبط مزوّد التحويل."
            if language != "en"
            else "Speech-to-text is not configured on the server. Type your question or configure a provider."
        )

    key = _api_key(settings)
    if not key:
        raise VoiceUnavailableError(
            "مفتاح مزوّد تحويل الكلام غير متاح."
            if language != "en"
            else "The speech-to-text provider key is not available."
        )

    timeout = min(float(getattr(settings, "llm_timeout_s", 20.0)) * 2.5, 90.0)
    try:
        response = requests.post(
            GROQ_ENDPOINT,
            headers={"Authorization": f"Bearer {key}"},
            files={"file": (filename or "recording.webm", data, mime)},
            data={
                "model": status.get("model") or "whisper-large-v3",
                "language": language_hint(language),
                "response_format": "json",
                "temperature": "0",
            },
            timeout=timeout,
        )
    except Exception as exc:  # noqa: BLE001 - network failures must not leak detail
        raise VoiceUnavailableError(
            "تعذّر الوصول إلى خدمة تحويل الكلام."
            if language != "en"
            else "The speech-to-text service could not be reached."
        ) from exc

    if response.status_code != 200:
        # The provider's body may contain the key or customer audio metadata;
        # only the status code is surfaced (and it is not logged here).
        raise VoiceUnavailableError(
            "رفض مزوّد تحويل الكلام الطلب."
            if language != "en"
            else "The speech-to-text provider rejected the request."
        )

    try:
        payload = response.json()
    except ValueError as exc:
        raise VoiceUnavailableError(
            "استجابة غير صالحة من مزوّد تحويل الكلام."
            if language != "en"
            else "The speech-to-text provider returned an invalid response."
        ) from exc

    text = str((payload or {}).get("text") or "").strip()
    if not text:
        raise VoiceInputError(
            "لم يُفهم أي كلام في التسجيل. أعد التسجيل."
            if language != "en"
            else "No speech was recognized in the recording. Please record again."
        )

    return {
        "text": text[:2000],
        "language": language_hint(language),
        "provider": status.get("provider"),
        "model": status.get("model"),
    }


__all__ = [
    "ALLOWED_AUDIO_TYPES",
    "VoiceInputError",
    "VoiceUnavailableError",
    "language_hint",
    "transcribe",
]
