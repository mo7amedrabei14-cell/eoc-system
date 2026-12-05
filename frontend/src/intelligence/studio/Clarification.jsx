import { useCallback, useEffect, useRef, useState } from 'react';
import { motion } from 'framer-motion';
import { dimLabel } from './content';
import { clarificationAnswerText } from '../resultPresentation';
import { EASE } from './motion';
import { IconSpark } from './icons';

// A clarification is not a chat bubble: it names the missing business field,
// explains why it matters, and offers the smallest possible input.
//
// Three invariants, each of which was a real defect:
//
// 1. The answer belongs to one payload. A new clarification replaces the old
//    dimension and value instead of inheriting stale state from the previous
//    one (a dimension that no longer exists cannot be submitted).
// 2. A dimension is optional. The emergency clarification legitimately arrives
//    with no approved candidate dimension; the user's value is still a valid
//    answer, and the backend resolves it against the persisted plan.
// 3. A confirmation is sent once. The component waits for the round trip and
//    locks the form; a double click, Enter, or a re-render cannot resend it.
export default function Clarification({ items, lang, t, onSubmit, disabled, answered = false }) {
  const clarification = Array.isArray(items) ? items[0] : null;
  const candidates = Array.isArray(clarification?.available_dimensions)
    ? clarification.available_dimensions.filter(Boolean)
    : [];
  const selected = candidates.includes(clarification?.selected_dimension)
    ? clarification.selected_dimension
    : candidates[0] || '';

  const signature = clarification
    ? JSON.stringify([
      clarification.question || '',
      clarification.selected_dimension || '',
      candidates,
      clarification.analysis_ids || [],
    ])
    : '';

  const [dimension, setDimension] = useState(selected);
  const [value, setValue] = useState('');
  const [status, setStatus] = useState(answered ? 'sent' : 'idle'); // idle | sending | sent | failed
  const [error, setError] = useState('');
  const signatureRef = useRef(signature);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  // A different clarification starts a clean form; the previous answer is not
  // carried over, and a previous failure cannot re-enable a sent form.
  useEffect(() => {
    if (signatureRef.current === signature) return;
    signatureRef.current = signature;
    setDimension(selected);
    setValue('');
    setStatus(answered ? 'sent' : 'idle');
    setError('');
  }, [answered, selected, signature]);

  const submit = useCallback(async () => {
    const text = String(value || '').trim();
    if (!text || status === 'sending' || status === 'sent' || disabled) {
      if (!text && status === 'idle') setError(t.clarificationFieldRequired || '');
      return;
    }
    // Bare value for the clarification's own dimension; the semantic id only
    // when the user deliberately chose another candidate.
    const answer = clarificationAnswerText(dimension, clarification?.selected_dimension, text);
    setStatus('sending');
    setError('');
    let outcome;
    try {
      outcome = await onSubmit?.(answer);
    } catch {
      outcome = null;
    }
    if (!mountedRef.current) return;
    // `false` means the question was not accepted (network, provider or a
    // stopped request). A new clarification arrives as a different payload and
    // resets the form through the effect above; otherwise the user can retry.
    if (outcome === false || outcome === null) {
      setStatus('failed');
      setError(t.clarificationFailed || '');
      return;
    }
    setStatus('sent');
    setValue('');
  }, [dimension, disabled, lang, onSubmit, status, t, value]);

  if (!clarification) return null;

  const sending = status === 'sending' || disabled && status !== 'sent';
  const sent = status === 'sent';
  const locked = sending || sent;

  return (
    <motion.section
      className="st-clarify"
      initial={false}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.28, ease: EASE }}
      aria-label={t.clarification}
    >
      <div className="st-clarify__mark" aria-hidden="true"><IconSpark size={17} /></div>
      <div className="st-clarify__body">
        <div className="st-clarify__eyebrow">{t.clarification}</div>
        <p className="st-clarify__question">{clarification.question}</p>
        <p className="st-clarify__hint">{clarification.why || t.clarificationHint}</p>

        {candidates.length > 1 ? (
          <div className="st-clarify__dims" role="group" aria-label={t.dimension}>
            {candidates.map((candidate) => (
              <button
                key={candidate}
                type="button"
                className={`st-pill ${dimension === candidate ? 'is-active' : ''}`}
                aria-pressed={dimension === candidate}
                onClick={() => setDimension(candidate)}
                disabled={locked}
              >
                {dimLabel(candidate, lang)}
              </button>
            ))}
          </div>
        ) : candidates.length === 1 ? (
          <div className="st-clarify__field">
            <span>{t.dimension}</span>
            <b>{dimLabel(candidates[0], lang)}</b>
          </div>
        ) : null}

        {!sent ? (
        <div className="st-clarify__row">
          <input
            className="st-clarify__input"
            value={value}
            onChange={(event) => {
              setValue(event.target.value);
              if (status === 'failed') setError('');
            }}
            onKeyDown={(event) => {
              if (event.key === 'Enter' && !event.nativeEvent.isComposing) {
                event.preventDefault();
                submit();
              }
            }}
            placeholder={candidates.length ? t.value : t.clarificationValue || t.value}
            aria-label={t.value}
            aria-invalid={Boolean(error)}
            dir="auto"
            disabled={locked}
            autoFocus
          />
          <button
            type="button"
            className="st-primary"
            onClick={submit}
            disabled={locked || !value.trim()}
          >
            {sending ? (t.clarificationSending || t.transcribing) : t.submitClarification}
          </button>
        </div>
        ) : null}

        {error ? <p className="st-clarify__error" role="alert">{error}</p> : null}
        {sent ? <p className="st-clarify__done" role="status">{t.clarificationSent}</p> : null}
      </div>
    </motion.section>
  );
}
