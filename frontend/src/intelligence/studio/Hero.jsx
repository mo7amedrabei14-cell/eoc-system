import { SUGGESTIONS } from './content';
import { IconShield, IconSpark, IconTrend } from './icons';
import crescent from '../../logo2.jpg.png';

// The hero carries the organization's approved emblem. It is never redrawn,
// recoloured or approximated: the uploaded asset is displayed at its own aspect
// ratio inside a circular frame, which is presentation, not a new emblem.
export default function Hero({ lang, t, onPick }) {
  const suggestions = SUGGESTIONS[lang === 'en' ? 'en' : 'ar'];
  const capabilities = [
    { Icon: IconTrend, title: t.cap1t, text: t.cap1d },
    { Icon: IconSpark, title: t.cap2t, text: t.cap2d },
    { Icon: IconShield, title: t.cap3t, text: t.cap3d },
  ];

  return (
    <div className="st-hero">
      <div className="st-hero__main" data-enter="hero">
        <div className="st-hero__identity">
          <img className="st-hero__seal" src={crescent} alt={t.brand} width="42" height="42" />
          <div>
            <div className="st-hero__brand">{t.brand}</div>
            <div className="st-hero__brandsub">{t.brandSub}</div>
          </div>
        </div>

        <p className="st-hero__eyebrow">
          <IconSpark size={13} /> {t.heroEyebrow}
        </p>
        <h1 className="st-hero__title">{t.heroTitle}</h1>
        <p className="st-hero__lead">{t.heroLead}</p>
      </div>

      <aside className="st-hero__aside" data-enter="hero" aria-label={t.capabilities}>
        <span className="st-hero__suggest-label">{t.capabilities}</span>
        <ol className="st-caps">
          {capabilities.map(({ Icon, title, text }) => (
            <li className="st-cap" key={title}>
              <Icon size={16} />
              <div>
                <b>{title}</b>
                <span>{text}</span>
              </div>
            </li>
          ))}
        </ol>
      </aside>

      <div className="st-hero__suggest" data-enter="hero">
        <span className="st-hero__suggest-label">{t.suggestions}</span>
        <div className="st-hero__suggest-grid">
          {suggestions.map((question, index) => (
            <button
              key={question}
              type="button"
              className="st-suggest"
              onClick={() => onPick(question)}
            >
              <span className="st-suggest__index" aria-hidden="true">{String(index + 1).padStart(2, '0')}</span>
              <span>{question}</span>
              <span className="st-suggest__arrow" aria-hidden="true">↗</span>
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
