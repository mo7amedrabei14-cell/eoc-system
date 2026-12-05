import { useState } from 'react';
import { motion } from 'framer-motion';
import { dimLabel } from './content';
import { EASE } from './motion';
import { IconSpark } from './icons';

// A clarification is not a chat bubble: it names the missing field, explains why
// it matters, and offers the smallest possible input to resolve it.
export default function Clarification({ items, lang, t, onSubmit, disabled }) {
  const clarification = Array.isArray(items) ? items[0] : null;
  const [dimension, setDimension] = useState(
    clarification?.selected_dimension || clarification?.available_dimensions?.[0] || ''
  );
  const [value, setValue] = useState('');

  if (!clarification) return null;
  const candidates = clarification.available_dimensions?.length
    ? clarification.available_dimensions
    : [dimension].filter(Boolean);

  const submit = () => {
    const text = String(value || '').trim();
    if (!text || !dimension) return;
    onSubmit(`${dimLabel(dimension, lang)}: ${text}`);
    setValue('');
  };

  return (
    <motion.div
      className="st-clarify"
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.32, ease: EASE }}
    >
      <div className="st-clarify__mark" aria-hidden="true"><IconSpark size={18} /></div>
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
              >
                {dimLabel(candidate, lang)}
              </button>
            ))}
          </div>
        ) : (
          <div className="st-clarify__field">
            <span>{t.dimension}</span>
            <b>{dimLabel(dimension, lang)}</b>
          </div>
        )}
        <div className="st-clarify__row">
          <input
            className="st-clarify__input"
            value={value}
            onChange={(event) => setValue(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Enter') {
                event.preventDefault();
                submit();
              }
            }}
            placeholder={t.value}
            aria-label={t.value}
            dir="auto"
            disabled={disabled}
            autoFocus
          />
          <button type="button" className="st-primary" onClick={submit} disabled={disabled || !value.trim()}>
            {t.submitClarification}
          </button>
        </div>
      </div>
    </motion.div>
  );
}
