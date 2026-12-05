// Voice capture for the studio: record locally, then transcribe only after the
// user consents and reviews. Nothing here auto-sends a question.
import { useCallback, useEffect, useRef, useState } from 'react';
import VoiceRecorder, { MAX_RECORDING_MS } from '../voiceRecorder';
import { intelligenceApi } from '../api';
import { getSpeechLanguage, waitForFemaleVoice } from '../voiceResponse';
import { formatDuration } from './content';

const CONSENT_KEY = 'eoc_intel_voice_consent';

export default function useVoice({ lang, t, onText, onNotice }) {
  const [capability, setCapability] = useState(null);
  const [mode, setMode] = useState('idle'); // idle | recording | reviewing | transcribing
  const [elapsed, setElapsed] = useState(0);
  const [level, setLevel] = useState(0);
  const [pending, setPending] = useState(null);
  const [consent, setConsentState] = useState(() => {
    try {
      return localStorage.getItem(CONSENT_KEY) === 'true';
    } catch {
      return false;
    }
  });
  const recorderRef = useRef(null);
  const blobRef = useRef(null);
  const tickRef = useRef(null);
  const levelRef = useRef(null);

  useEffect(() => {
    let alive = true;
    intelligenceApi
      .voiceStatus()
      .then((status) => alive && setCapability(status))
      .catch(() => alive && setCapability({ available: false }));
    return () => {
      alive = false;
    };
  }, []);

  const clearTimers = useCallback(() => {
    window.clearInterval(tickRef.current);
    window.clearInterval(levelRef.current);
    tickRef.current = null;
    levelRef.current = null;
  }, []);

  const setConsent = useCallback((next) => {
    setConsentState(next);
    try {
      localStorage.setItem(CONSENT_KEY, next ? 'true' : 'false');
    } catch {
      // Storage may be blocked; consent still applies to this session.
    }
  }, []);

  const stopRecording = useCallback(async () => {
    const recorder = recorderRef.current;
    if (!recorder) return;
    clearTimers();
    try {
      const outcome = await recorder.stop();
      recorderRef.current = null;
      if (!outcome?.blob) return;
      blobRef.current = outcome.blob;
      setPending({ size: outcome.blob.size, durationMs: outcome.durationMs });
      setMode('reviewing');
    } catch (error) {
      recorderRef.current = null;
      setMode('idle');
      onNotice?.(error?.name === 'too_short' ? (lang === 'en' ? 'Recording too short.' : 'التسجيل قصير جدًا.') : t.emptyRecording);
    } finally {
      setElapsed(0);
      setLevel(0);
    }
  }, [clearTimers, lang, onNotice, t.emptyRecording]);

  const stopRef = useRef(stopRecording);
  stopRef.current = stopRecording;

  const start = useCallback(async () => {
    if (mode === 'recording') return;
    onNotice?.('');
    const recorder = new VoiceRecorder();
    recorderRef.current = recorder;
    try {
      await recorder.start();
    } catch {
      recorderRef.current = null;
      setMode('idle');
      onNotice?.(t.voiceUnavailable);
      return;
    }
    setMode('recording');
    setElapsed(0);
    const startedAt = Date.now();
    tickRef.current = window.setInterval(() => {
      const ms = Date.now() - startedAt;
      setElapsed(ms);
      if (ms >= MAX_RECORDING_MS) stopRef.current?.();
    }, 200);
    levelRef.current = window.setInterval(() => {
      const next = recorder.level();
      if (next !== null) setLevel(next);
    }, 120);
  }, [mode, onNotice, t.voiceUnavailable]);

  const cancel = useCallback(() => {
    clearTimers();
    recorderRef.current?.cancel();
    recorderRef.current = null;
    blobRef.current = null;
    setPending(null);
    setElapsed(0);
    setLevel(0);
    setMode('idle');
  }, [clearTimers]);

  const transcribe = useCallback(async () => {
    const blob = blobRef.current;
    if (!blob) return;
    if (capability?.requires_external_consent && !consent) {
      onNotice?.(t.consentNeeded);
      return;
    }
    setMode('transcribing');
    onNotice?.('');
    try {
      const result = await intelligenceApi.transcribe(blob, {
        language: lang,
        consentExternal: Boolean(capability?.requires_external_consent),
      });
      const text = String(result?.text || '').trim();
      if (!text) {
        setMode('idle');
        onNotice?.(t.emptyRecording);
        return;
      }
      onText?.(text);
      blobRef.current = null;
      setPending(null);
      setMode('idle');
    } catch (error) {
      setMode('reviewing');
      onNotice?.(error?.status === 503 ? t.voiceUnavailable : t.voiceFailed);
    }
  }, [capability, consent, lang, onNotice, onText, t]);

  const speak = useCallback(async (text) => {
    if (!text || !('speechSynthesis' in window)) return;
    const speechLanguage = getSpeechLanguage(text, lang);
    let voice;
    try {
      voice = await waitForFemaleVoice(window.speechSynthesis, speechLanguage);
    } catch {
      voice = null;
    }
    if (!voice) {
      onNotice?.(t.noFemaleVoice);
      return;
    }
    try {
      const utterance = new SpeechSynthesisUtterance(text);
      utterance.voice = voice;
      utterance.lang = speechLanguage === 'en' ? 'en-US' : 'ar-EG';
      utterance.rate = speechLanguage === 'en' ? 1 : 0.96;
      window.speechSynthesis.speak(utterance);
    } catch {
      onNotice?.(t.noFemaleVoice);
    }
  }, [lang, onNotice, t.noFemaleVoice]);

  const stopSpeaking = useCallback(() => {
    try {
      window.speechSynthesis?.cancel();
    } catch {
      // Nothing playing.
    }
  }, []);

  useEffect(() => () => {
    clearTimers();
    recorderRef.current?.cancel();
    try {
      window.speechSynthesis?.cancel();
    } catch {
      // Nothing playing.
    }
  }, [clearTimers]);

  return {
    capability,
    available: Boolean(capability?.available),
    requiresConsent: Boolean(capability?.requires_external_consent),
    mode,
    elapsed,
    elapsedLabel: formatDuration(elapsed),
    level,
    pending,
    consent,
    setConsent,
    start,
    stop: stopRecording,
    cancel,
    transcribe,
    speak,
    stopSpeaking,
  };
}
