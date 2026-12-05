import { motion } from 'framer-motion';

/**
 * The bot identity. One dot per real state — nothing animates unless the engine
 * is actually in that state:
 *   idle        still, dim
 *   listening   one dot pulsing (microphone is active)
 *   processing  dots cycling while the request is in flight
 *   responding  dots spreading while the answer renders
 *   error       dots collapse to a warning tint
 */
const STATE_COPY = {
  idle: { ar: 'جاهز', en: 'Idle' },
  listening: { ar: 'أستمع…', en: 'Listening' },
  processing: { ar: 'أحسب من النسخة المعتمدة…', en: 'Computing from the snapshot…' },
  responding: { ar: 'أعرض النتيجة', en: 'Responding' },
  error: { ar: 'تعذّر إكمال الطلب', en: 'Request failed' },
};

const DOT_COUNT = 4;

export default function DotsBot({ state = 'idle', lang = 'ar', size = 8, showLabel = true }) {
  const active = state === 'processing' || state === 'responding';
  const tone =
    state === 'error' ? 'var(--accent)' : state === 'listening' ? 'var(--ok)' : 'var(--ai)';

  return (
    <span
      className="inline-flex items-center gap-2"
      role="status"
      aria-live="polite"
      aria-label={STATE_COPY[state]?.[lang] || STATE_COPY.idle[lang]}
    >
      <span className="intel-dots" aria-hidden="true">
        {Array.from({ length: DOT_COUNT }).map((_, index) => (
          <motion.span
            key={index}
            className="intel-dot"
            style={{ background: tone, width: size, height: size, opacity: state === 'idle' ? 0.45 : 1 }}
            animate={
              state === 'listening' && index === 0
                ? { scale: [1, 1.5, 1], opacity: [1, 0.4, 1] }
                : active
                  ? { y: [0, -3, 0], opacity: [0.55, 1, 0.55] }
                  : state === 'error'
                    ? { scale: 0.7 }
                    : { scale: 1 }
            }
            transition={
              state === 'listening' && index === 0
                ? { duration: 1.1, repeat: Infinity, ease: 'easeInOut' }
                : active
                  ? { duration: 0.9, repeat: Infinity, delay: index * 0.12, ease: 'easeInOut' }
                  : { duration: 0.2 }
            }
          />
        ))}
      </span>
      {showLabel && (
        <span className="text-[max(0.6875rem,9.5px)] font-bold text-[var(--muted)]">
          {STATE_COPY[state]?.[lang] || STATE_COPY.idle[lang]}
        </span>
      )}
    </span>
  );
}

export { STATE_COPY };
