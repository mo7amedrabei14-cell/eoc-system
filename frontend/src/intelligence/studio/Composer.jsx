import { useEffect } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { IconMic, IconRetry, IconSend, IconStop } from './icons';
import { EASE } from './motion';

export default function Composer({
  value,
  onChange,
  onSend,
  onStop,
  busy,
  voice,
  t,
  lang,
  inputRef,
  followUps,
  onFollowUp,
  hideFollowUps,
}) {
  useEffect(() => {
    const field = inputRef.current;
    if (!field) return;
    field.style.height = 'auto';
    field.style.height = `${Math.min(field.scrollHeight, 168)}px`;
  }, [inputRef, value]);

  const submit = () => {
    const text = String(value || '').trim();
    if (!text || busy) return;
    onSend(text);
  };

  const recording = voice.mode === 'recording';
  const reviewing = voice.mode === 'reviewing';
  const transcribing = voice.mode === 'transcribing';
  const consentBlocked = voice.requiresConsent && !voice.consent;

  return (
    <div className="st-composer-wrap">
      {!hideFollowUps && followUps?.length ? (
        <div className="st-followups" role="group" aria-label={t.followUps}>
          {followUps.map((item) => (
            <button key={item} type="button" className="st-followup" onClick={() => onFollowUp(item)} disabled={busy}>
              {item}
            </button>
          ))}
        </div>
      ) : null}

      <AnimatePresence initial={false}>
        {reviewing ? (
          <motion.div
            className="st-voicereview"
            initial={false}
            animate={{ opacity: 1, height: 'auto' }}
            exit={{ opacity: 0, height: 0 }}
            transition={{ duration: 0.22, ease: EASE }}
          >
            <div className="st-voicereview__head">
              <span className="st-voicereview__dot" aria-hidden="true" />
              {t.reviewVoice}
              {voice.pending?.durationMs ? (
                <span className="st-voicereview__meta" dir="ltr">{voice.pendingLabel}</span>
              ) : null}
            </div>
            <p className="st-clarify__hint">{t.voiceReviewHint}</p>
            {voice.requiresConsent ? (
              <label className="st-consent">
                <input
                  type="checkbox"
                  checked={voice.consent}
                  onChange={(event) => voice.setConsent(event.target.checked)}
                />
                <span>{t.consent}</span>
              </label>
            ) : null}
            {voice.error ? <p className="st-clarify__error" role="alert">{voice.error}</p> : null}
            <div className="st-voicereview__row">
              <button
                type="button"
                className="st-primary"
                onClick={voice.transcribe}
                disabled={transcribing || consentBlocked}
              >
                {transcribing ? t.transcribing : t.insertVoice}
              </button>
              {voice.error ? (
                <button type="button" className="st-ghost" onClick={voice.retry} disabled={transcribing || consentBlocked}>
                  <IconRetry size={14} /> {t.transcribeRetry || t.retry}
                </button>
              ) : null}
              <button type="button" className="st-ghost" onClick={voice.cancel} disabled={transcribing}>
                {t.discard}
              </button>
            </div>
          </motion.div>
        ) : null}
      </AnimatePresence>

      {voice.error && !reviewing ? (
        <p className="st-clarify__error" role="alert">{voice.error}</p>
      ) : null}

      <div className={`st-composer ${recording ? 'is-recording' : ''}`}>
        <div className="st-composer__field">
          <textarea
            ref={inputRef}
            value={value}
            onChange={(event) => onChange(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
                event.preventDefault();
                submit();
              }
            }}
            placeholder={recording ? t.recording : t.composerPlaceholder}
            rows={1}
            dir="auto"
            aria-label={t.composerPlaceholder}
            disabled={recording || transcribing}
            data-lenis-prevent
          />
          {recording ? (
            <div className="st-live" role="status" aria-live="polite">
              <span className="st-live__timer" dir="ltr">{voice.elapsedLabel}</span>
              <span className="st-live__meter" aria-hidden="true">
                {Array.from({ length: 16 }).map((_, index) => (
                  <motion.i
                    key={index}
                    initial={false}
                    animate={{ scaleY: 0.25 + Math.min(1, voice.level * 2.4) * ((index % 5) / 4 + 0.35) }}
                    transition={{ duration: 0.14, ease: 'linear' }}
                  />
                ))}
              </span>
              <span className="st-live__label">{t.recording}</span>
            </div>
          ) : null}
        </div>

        <div className="st-composer__actions">
          <button
            type="button"
            className={`st-iconbtn ${recording ? 'is-live' : ''}`}
            onClick={() => (recording ? voice.stop() : voice.start())}
            disabled={busy || transcribing || !voice.available}
            aria-label={recording ? t.micStop : t.mic}
            title={voice.available ? (recording ? t.micStop : t.mic) : t.voiceUnavailable}
          >
            <IconMic size={18} />
          </button>
          {busy ? (
            <button type="button" className="st-send is-stop" onClick={onStop} aria-label={t.stop} title={t.stop}>
              <IconStop size={17} />
            </button>
          ) : (
            <button
              type="button"
              className="st-send"
              onClick={submit}
              disabled={!String(value || '').trim() || recording || transcribing}
              aria-label={t.send}
              title={t.send}
            >
              <IconSend size={17} />
            </button>
          )}
        </div>
      </div>
      <p className="st-composer__hint">{t.keyboardHint}</p>
    </div>
  );
}
