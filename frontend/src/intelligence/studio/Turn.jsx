import { useState } from 'react';
import { motion } from 'framer-motion';
import ResultView from './ResultView';
import Clarification from './Clarification';
import { IconCopy, IconEdit, IconRetry } from './icons';
import { EASE } from './motion';

function CopyButton({ text, t }) {
  const [copied, setCopied] = useState(false);
  if (!text) return null;
  return (
    <button
      type="button"
      className="st-turn__action"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          setCopied(true);
          window.setTimeout(() => setCopied(false), 1600);
        } catch {
          setCopied(false);
        }
      }}
    >
      <IconCopy size={14} /> {copied ? t.copied : t.copy}
    </button>
  );
}

export default function Turn({ message, index, lang, t, busy, onEdit, onRetry, onSubmitClarification, onDrill, onExport }) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(message.content || '');

  if (message.role === 'system') {
    return (
      <motion.div className="st-system" initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.25, ease: EASE }} role="status">
        <span>{message.content}</span>
        {message.retryQuestion ? (
          <button type="button" className="st-turn__action" onClick={() => onRetry(message.retryQuestion)} disabled={busy}>
            <IconRetry size={14} /> {t.retry}
          </button>
        ) : null}
      </motion.div>
    );
  }

  if (message.role === 'user') {
    return (
      <motion.div
        className="st-question"
        initial={{ opacity: 0, y: 10 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.3, ease: EASE }}
      >
        <div className="st-question__mark" aria-hidden="true">{String(index + 1).padStart(2, '0')}</div>
        <div className="st-question__body">
          {editing ? (
            <div className="st-question__edit">
              <textarea
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                rows={2}
                dir="auto"
                autoFocus
                data-lenis-prevent
              />
              <div className="st-question__editrow">
                <button
                  type="button"
                  className="st-primary"
                  disabled={!draft.trim() || busy}
                  onClick={() => {
                    setEditing(false);
                    onEdit(message.id, draft.trim(), index);
                  }}
                >
                  {t.reanalyze || t.send}
                </button>
                <button type="button" className="st-ghost" onClick={() => { setEditing(false); setDraft(message.content); }}>
                  {t.close}
                </button>
              </div>
            </div>
          ) : (
            <p className="st-question__text" dir="auto">{message.content}</p>
          )}
          {!editing ? (
            <div className="st-turn__actions">
              <CopyButton text={message.content} t={t} />
              <button type="button" className="st-turn__action" onClick={() => setEditing(true)} disabled={busy}>
                <IconEdit size={14} /> {t.edit}
              </button>
            </div>
          ) : null}
        </div>
      </motion.div>
    );
  }

  const answer = message.answer || {};
  const analyses = Array.isArray(answer.analyses) ? answer.analyses : [];
  const clarifications = Array.isArray(answer.clarifications) ? answer.clarifications : [];
  const summary = answer.message || message.content || '';

  return (
    <motion.div
      className="st-answer"
      initial={{ opacity: 0, y: 14 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.36, ease: EASE }}
    >
      <div className="st-answer__head">
        <span className="st-answer__mark" aria-hidden="true">◈</span>
        <span className="st-answer__title">{t.analysis}</span>
        <div className="st-turn__actions st-turn__actions--inline">
          {summary ? <CopyButton text={summary} t={t} /> : null}
          {message.retryQuestion ? (
            <button type="button" className="st-turn__action" onClick={() => onRetry(message.retryQuestion)} disabled={busy}>
              <IconRetry size={14} /> {t.retry}
            </button>
          ) : null}
        </div>
      </div>

      {analyses.map((analysis) => (
        <ResultView
          key={analysis.id}
          analysis={analysis}
          lang={lang}
          t={t}
          onDrill={onDrill}
          onExport={onExport}
        />
      ))}

      {clarifications.length ? (
        <Clarification items={clarifications} lang={lang} t={t} disabled={busy} onSubmit={onSubmitClarification} />
      ) : null}

      {!analyses.length && !clarifications.length ? (
        <p className="st-answer__text" dir="auto">{summary || t.emptyAnswer}</p>
      ) : null}
    </motion.div>
  );
}
