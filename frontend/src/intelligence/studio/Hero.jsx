import { motion } from 'framer-motion';
import { SUGGESTIONS } from './content';
import { IconShield, IconSpark, IconTrend } from './icons';
import { EASE } from './motion';

function Emblem() {
  return (
    <svg className="st-emblem" viewBox="0 0 64 64" aria-hidden="true" focusable="false">
      <defs>
        <linearGradient id="st-emblem-fill" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="var(--st-accent)" />
          <stop offset="100%" stopColor="var(--st-accent-deep)" />
        </linearGradient>
      </defs>
      <path
        d="M45.4 8.6a24 24 0 1 0 0 46.8 20.5 20.5 0 1 1 0-46.8Z"
        fill="url(#st-emblem-fill)"
      />
      <path d="M31 22.5v19M23 31.5h16" stroke="var(--st-ink)" strokeWidth="2.4" strokeLinecap="round" opacity="0.14" />
    </svg>
  );
}

export default function Hero({ lang, t, onPick }) {
  const suggestions = SUGGESTIONS[lang === 'en' ? 'en' : 'ar'];
  return (
    <div className="st-hero" data-enter="hero">
      <div className="st-hero__identity" data-enter="hero">
        <Emblem />
        <div>
          <div className="st-hero__brand">{t.brand}</div>
          <div className="st-hero__brandsub">{t.brandSub}</div>
        </div>
      </div>

      <p className="st-hero__eyebrow" data-enter="hero">
        <IconSpark size={14} /> {t.heroEyebrow}
      </p>
      <h1 className="st-hero__title" data-enter="hero">{t.heroTitle}</h1>
      <p className="st-hero__lead" data-enter="hero">{t.heroLead}</p>

      <div className="st-hero__suggest" data-enter="hero">
        <span className="st-hero__suggest-label">{t.suggestions}</span>
        <div className="st-hero__suggest-grid">
          {suggestions.map((question, index) => (
            <motion.button
              key={question}
              type="button"
              className="st-suggest"
              onClick={() => onPick(question)}
              initial={{ opacity: 0, y: 12 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.45, delay: 0.12 + index * 0.06, ease: EASE }}
            >
              <span className="st-suggest__index" aria-hidden="true">{String(index + 1).padStart(2, '0')}</span>
              <span>{question}</span>
              <span className="st-suggest__arrow" aria-hidden="true">↗</span>
            </motion.button>
          ))}
        </div>
      </div>

      <div className="st-caps" data-enter="hero">
        <div className="st-cap">
          <IconTrend size={17} />
          <div>
            <b>{t.cap1t}</b>
            <span>{t.cap1d}</span>
          </div>
        </div>
        <div className="st-cap">
          <IconSpark size={17} />
          <div>
            <b>{t.cap2t}</b>
            <span>{t.cap2d}</span>
          </div>
        </div>
        <div className="st-cap">
          <IconShield size={17} />
          <div>
            <b>{t.cap3t}</b>
            <span>{t.cap3d}</span>
          </div>
        </div>
      </div>
    </div>
  );
}
