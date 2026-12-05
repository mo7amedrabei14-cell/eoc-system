import { useEffect } from 'react';
import Turn from './Turn';
import ProgressTrail from './ProgressTrail';
import { IconRetry } from './icons';

export default function Thread({
  messages,
  lang,
  t,
  busy,
  stage,
  notice,
  scrollTick,
  scrollerRef,
  lenisRef,
  onEdit,
  onRetry,
  onSubmitClarification,
  onDrill,
  onExport,
  onOpenHistory,
}) {
  useEffect(() => {
    const node = scrollerRef.current;
    if (!node) return;
    const top = node.scrollHeight;
    if (lenisRef?.current) lenisRef.current.scrollTo(top, { duration: 0.7, easing: (value) => 1 - (1 - value) ** 3 });
    else node.scrollTo({ top, behavior: 'smooth' });
  }, [lenisRef, messages.length, scrollTick, scrollerRef, stage?.stage]);

  return (
    <div className="st-thread" ref={scrollerRef} id="st-thread" tabIndex={-1}>
      <div className="st-thread__inner">
        <div className="st-thread__top">
          <button type="button" className="st-ghost st-thread__history" onClick={onOpenHistory}>
            {t.history}
          </button>
        </div>

        {messages.map((message, index) => (
          <Turn
            key={message.id}
            message={message}
            index={index}
            answered={messages.slice(index + 1).some((later) => later.role === 'user')}
            lang={lang}
            t={t}
            busy={busy}
            onEdit={onEdit}
            onRetry={onRetry}
            onSubmitClarification={onSubmitClarification}
            onDrill={onDrill}
            onExport={onExport}
          />
        ))}

        {busy ? <ProgressTrail stage={stage} t={t} /> : null}

        {notice ? (
          <div className="st-notice" role="alert">
            <span>{notice}</span>
            {messages.at(-1)?.retryQuestion ? (
              <button type="button" className="st-turn__action" onClick={() => onRetry(messages.at(-1).retryQuestion)} disabled={busy}>
                <IconRetry size={14} /> {t.retry}
              </button>
            ) : null}
          </div>
        ) : null}

        {!messages.length ? <div className="st-thread__empty">{t.emptyThread}</div> : null}
        <div className="st-thread__pad" aria-hidden="true" />
      </div>
    </div>
  );
}
