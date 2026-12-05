import { useCallback, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { motion } from 'framer-motion';
import './intelligence.css';
import IntelligenceDashboard from './IntelligenceDashboard';
import OwnerPanel from './OwnerPanel';
import { IconSpark, IconGauge, IconChat, IconSliders } from './intelIcons';
import { SPRING_SNAP, TAB_PAGE } from '../motion/tokens';

const T = {
  ar: {
    center: 'مركز الذكاء التحليلي',
    title: 'الذكاء التحليلي',
    subtitle: 'مؤشرات محسوبة من النسخة المنشورة — بلا أرقام مُخمّنة.',
    dashboard: 'لوحة المؤشرات',
    bot: 'مساحة التحليل',
    settings: 'الإعدادات',
  },
  en: {
    center: 'Intelligence Center',
    title: 'Intelligence',
    subtitle: 'Metrics computed from the published snapshot — no invented figures.',
    dashboard: 'Dashboard',
    bot: 'Analysis Studio',
    settings: 'Settings',
  },
};

const TAB_ICONS = {
  dashboard: IconGauge,
  bot: IconChat,
  settings: IconSliders,
};

export default function IntelligencePage({ lang = 'ar', isOwner = false }) {
  const t = T[lang === 'en' ? 'en' : 'ar'];
  const [tab, setTab] = useState('dashboard');
  const tabRefs = useRef({});
  const navigate = useNavigate();

  // The studio is its own full-screen route: leaving the dashboard shell is a
  // real navigation, not a tab swap. Browser Back returns here.
  const openStudio = useCallback(() => navigate('/studio'), [navigate]);

  const tabs = [
    { id: 'dashboard', label: t.dashboard },
    { id: 'bot', label: t.bot },
    ...(isOwner ? [{ id: 'settings', label: t.settings }] : []),
  ];

  // Roving tabindex: arrows move both focus and selection, Home/End jump.
  const onTabKeyDown = (event, index) => {
    const last = tabs.length - 1;
    let next = null;
    if (event.key === 'ArrowRight' || event.key === 'ArrowDown') next = index === last ? 0 : index + 1;
    else if (event.key === 'ArrowLeft' || event.key === 'ArrowUp') next = index === 0 ? last : index - 1;
    else if (event.key === 'Home') next = 0;
    else if (event.key === 'End') next = last;
    if (next === null) return;
    event.preventDefault();
    const id = tabs[next].id;
    if (id === 'bot') {
      openStudio();
      return;
    }
    setTab(id);
    tabRefs.current[id]?.focus();
  };

  return (
    <div className="intel-shell">
      <div className="intel-head">
        <div className="intel-identity">
          <span className="intel-identity__mark" aria-hidden="true">
            <IconSpark />
          </span>
          <div className="intel-identity__text">
            <div className="intel-identity__title">{t.title}</div>
            <p className="intel-identity__sub">{t.subtitle}</p>
          </div>
        </div>

        <div className="intel-tabs" role="tablist" aria-label={t.center}>
          {tabs.map((item, index) => {
            const Icon = TAB_ICONS[item.id];
            const selected = tab === item.id;
            return (
              <button
                key={item.id}
                ref={(node) => {
                  tabRefs.current[item.id] = node;
                }}
                type="button"
                role="tab"
                id={`intel-tab-${item.id}`}
                aria-selected={selected}
                aria-controls={`intel-panel-${item.id}`}
                tabIndex={selected ? 0 : -1}
                className={`intel-tab ${selected ? 'is-active' : ''}`}
                onClick={() => (item.id === 'bot' ? openStudio() : setTab(item.id))}
                onKeyDown={(event) => onTabKeyDown(event, index)}
              >
                <span className="intel-tab__icon" aria-hidden="true">
                  <Icon />
                </span>
                {item.label}
                {selected && (
                  <motion.span
                    layoutId="intel-tab-indicator"
                    className="intel-tab__indicator"
                    transition={SPRING_SNAP}
                    aria-hidden="true"
                  />
                )}
              </button>
            );
          })}
        </div>
      </div>

      {/* Enter-only transition: a keyed panel always mounts immediately, so a
          rapid tab/overlay switch can never leave an empty tab panel waiting
          for an exit animation that was interrupted. */}
      <motion.div
        key={tab}
        id={`intel-panel-${tab}`}
        role="tabpanel"
        aria-labelledby={`intel-tab-${tab}`}
        initial={TAB_PAGE.initial}
        animate={TAB_PAGE.animate}
      >
        {tab === 'dashboard' && (
          <IntelligenceDashboard lang={lang} onEnterBot={openStudio} />
        )}
        {tab === 'settings' && isOwner && <OwnerPanel lang={lang} />}
      </motion.div>
    </div>
  );
}
