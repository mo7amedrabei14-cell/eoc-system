import { useEffect, useRef } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { fmtNumber } from '../resultPresentation';
import { dimLabel } from './content';
import { IconClose } from './icons';
import { EASE } from './motion';

const HIDDEN = new Set(['groups', 'rank']);

export default function Drilldown({ drill, lang, t, onClose }) {
  const panelRef = useRef(null);
  const open = Boolean(drill);

  useEffect(() => {
    if (!open) return undefined;
    const previous = document.activeElement;
    panelRef.current?.focus();
    const onKey = (event) => {
      if (event.key === 'Escape') {
        event.stopPropagation();
        onClose();
      }
    };
    window.addEventListener('keydown', onKey, true);
    return () => {
      window.removeEventListener('keydown', onKey, true);
      if (previous && previous.focus) previous.focus();
    };
  }, [open, onClose]);

  const rows = Array.isArray(drill?.rows) ? drill.rows : [];
  const columns = rows.length
    ? [...new Set(rows.flatMap((row) => Object.keys(row || {})))].filter((key) => !HIDDEN.has(key)).slice(0, 8)
    : [];

  return (
    <AnimatePresence>
      {open ? (
        <motion.div
          className="st-drawer"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.2 }}
        >
          <button type="button" className="st-drawer__scrim" aria-label={t.close} onClick={onClose} />
          <motion.aside
            className="st-drawer__panel"
            role="dialog"
            aria-modal="true"
            aria-label={t.drillTitle}
            tabIndex={-1}
            ref={panelRef}
            initial={{ x: '100%' }}
            animate={{ x: 0 }}
            exit={{ x: '100%' }}
            transition={{ duration: 0.38, ease: EASE }}
            data-lenis-prevent
          >
            <header className="st-drawer__head">
              <div>
                <div className="st-drawer__eyebrow">{t.drillTitle}</div>
                <h2 className="st-drawer__title">
                  {dimLabel(drill?.dimension, lang)}: {drill?.value}
                </h2>
                {drill?.metrics?.records_total !== undefined ? (
                  <p className="st-drawer__sub">
                    {fmtNumber(drill.metrics.records_total)} {t.records}
                  </p>
                ) : null}
              </div>
              <button type="button" className="st-iconbtn" onClick={onClose} aria-label={t.close}>
                <IconClose size={18} />
              </button>
            </header>

            <div className="st-drawer__body">
              {drill?.status === 'loading' ? (
                <p className="st-drawer__state">{t.drillLoading}</p>
              ) : drill?.status === 'error' ? (
                <p className="st-drawer__state is-error">{drill.message || t.drillError}</p>
              ) : !rows.length ? (
                <p className="st-drawer__state">{t.drillEmpty}</p>
              ) : (
                <div className="st-drawer__table">
                  <table>
                    <thead>
                      <tr>
                        {columns.map((column) => (
                          <th key={column} scope="col">{dimLabel(column, lang) === column ? column : dimLabel(column, lang)}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {rows.map((row, index) => (
                        <tr key={index}>
                          {columns.map((column) => (
                            <td key={column}>
                              {row[column] === null || row[column] === undefined
                                ? '—'
                                : typeof row[column] === 'number'
                                  ? fmtNumber(row[column])
                                  : String(row[column])}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </motion.aside>
        </motion.div>
      ) : null}
    </AnimatePresence>
  );
}
