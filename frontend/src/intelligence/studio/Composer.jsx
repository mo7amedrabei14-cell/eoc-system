import { useEffect } from 'react';
import { IconSend, IconStop } from './icons';

/**
 * The composer accepts typed questions only.
 *
 * There is no microphone control: the Intelligence Center has no speech
 * capability, because transcription could only be performed by a remote service
 * and audio must never leave the installation. Keeping a disabled button would
 * still imply the feature exists.
 */
export default function Composer({
  value,
  onChange,
  onSend,
  onStop,
  busy,
  t,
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

  const empty = !String(value || '').trim();

  return (
    <div className="st-composer-wrap">
      {!hideFollowUps && followUps?.length ? (
        <div className="st-followups" role="group" aria-label={t.followUps}>
          {followUps.map((item) => (
            <button
              key={item}
              type="button"
              className="st-followup"
              onClick={() => onFollowUp(item)}
              disabled={busy}
            >
              {item}
            </button>
          ))}
        </div>
      ) : null}

      <div className="st-composer" data-state={busy ? 'busy' : empty ? 'empty' : 'ready'}>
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
            placeholder={t.composerPlaceholder}
            rows={1}
            dir="auto"
            aria-label={t.composerPlaceholder}
            aria-describedby="st-composer-hint"
            data-lenis-prevent
          />
          <span className="st-composer__counter" aria-hidden="true">
            {String(value || '').length}
          </span>
        </div>

        <div className="st-composer__actions">
          {busy ? (
            <button
              type="button"
              className="st-send is-stop"
              onClick={onStop}
              aria-label={t.stop}
              title={t.stop}
            >
              <IconStop size={17} />
            </button>
          ) : (
            <button
              type="button"
              className="st-send"
              onClick={submit}
              disabled={empty}
              aria-label={t.send}
              title={t.send}
            >
              <IconSend size={17} />
            </button>
          )}
        </div>
      </div>
      <p className="st-composer__hint" id="st-composer-hint">
        {t.keyboardHint}
      </p>
    </div>
  );
}
