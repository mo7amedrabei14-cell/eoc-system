import { useCallback, useEffect, useRef, useState } from 'react';
import { motion, useReducedMotion } from 'framer-motion';
import { RISE_SM, SPRING_SOFT } from '../motion/tokens';
import { IconFilter } from './intelIcons';

// EOC dashboards render data figures in Western digits inside the Arabic UI.
function formatNumber(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return '—';
  return new Intl.NumberFormat('en-US').format(Number(value));
}

/**
 * One chart card for every breakdown on the Intelligence Dashboard.
 *
 * The card is a fixed-height frame: the head is fixed, the plot is the only
 * scroll container, and the row list never pushes the card (or the page)
 * taller. Both charts share this component so their geometry, scroll
 * behaviour, keyboard support and scrollbar styling cannot drift apart.
 */
export default function ChartCard({ chart, activeValue, onSelect, onDrill, t, index = 0 }) {
  const reduceMotion = useReducedMotion();
  const plotRef = useRef(null);
  // Remembers the plot's scroll offset at pointer-down so a scroll gesture never
  // registers as a category selection when it ends over a bar.
  const scrollStart = useRef(0);
  const [edges, setEdges] = useState({ top: false, bottom: false });

  const rows = chart.series.filter((item) => Number(item.value) !== 0);
  const max = Math.max(1, ...rows.map((item) => Number(item.value) || 0));
  const showScrollHint = edges.top || edges.bottom;

  const syncEdges = useCallback(() => {
    const plot = plotRef.current;
    if (!plot) return;
    const top = plot.scrollTop > 1;
    const bottom = plot.scrollTop + plot.clientHeight < plot.scrollHeight - 1;
    setEdges((current) => (current.top === top && current.bottom === bottom ? current : { top, bottom }));
  }, []);

  useEffect(() => {
    const plot = plotRef.current;
    if (!plot) return undefined;
    syncEdges();
    plot.addEventListener('scroll', syncEdges, { passive: true });
    const observer = new ResizeObserver(syncEdges);
    observer.observe(plot);
    return () => {
      plot.removeEventListener('scroll', syncEdges);
      observer.disconnect();
    };
  }, [syncEdges, rows.length]);

  const titleId = `intel-chart-${chart.id}-title`;
  const isActive = (value) => activeValue === value;

  return (
    <motion.section
      className="intel-surface intel-chart"
      aria-labelledby={titleId}
      initial={RISE_SM.hidden}
      animate={RISE_SM.show}
      transition={{ ...SPRING_SOFT, delay: 0.1 + index * 0.06 }}
    >
      <div className="intel-chart__head">
        <div className="intel-chart__heading">
          <h4 className="intel-chart__title" id={titleId}>
            <IconFilter />
            {chart.title}
          </h4>
          <p className="intel-chart__meta">
            <span>
              {formatNumber(rows.length)} {t.categories}
            </span>
            {showScrollHint && <span className="intel-chart__hint">{t.scrollHint}</span>}
          </p>
        </div>
        <div className="intel-chart__total">
          {formatNumber(chart.total)}
          <small>{t.total}</small>
        </div>
      </div>

      {rows.length === 0 ? (
        <div className="intel-chart__empty">
          <span className="intel-empty__mark">
            <IconFilter />
          </span>
          <p className="intel-empty__copy">{t.noChart}</p>
        </div>
      ) : (
        <div className="intel-chart__viewport">
          <div
            ref={plotRef}
            className="intel-chart__plot"
            tabIndex={0}
            role="group"
            aria-label={`${chart.title} — ${t.scrollHint}`}
            data-scrollable={showScrollHint ? 'true' : 'false'}
            onPointerDown={(event) => {
              scrollStart.current = event.currentTarget.scrollTop;
            }}
          >
            {rows.map((item, rowIndex) => {
              const ratio = Math.min(1, Math.max(0.02, (Number(item.value) || 0) / max));
              const active = isActive(item.dimension);
              return (
                <div className="intel-bar-row" key={`${chart.id}:${item.dimension}`}>
                <button
                  type="button"
                  className={`intel-bar ${active ? 'is-active' : ''}`}
                  onClick={(event) => {
                    const plot = event.currentTarget.closest('.intel-chart__plot');
                    const moved = plot ? Math.abs(plot.scrollTop - scrollStart.current) : 0;
                    // Pointer clicks after a scroll gesture are ignored;
                    // keyboard activation (detail === 0) always selects.
                    if (event.detail > 0 && moved > 4) return;
                    onDrill?.(chart.metric, chart.dimension, item.dimension);
                  }}
                  aria-label={`${item.dimension}: ${formatNumber(item.value)} — ${t.drillCta}`}
                  title={`${item.dimension}: ${formatNumber(item.value)}`}
                >
                  <span className="intel-bar__label">{item.dimension ?? '—'}</span>
                  <span className="intel-bar__track">
                    <motion.span
                      className="intel-bar__fill"
                      initial={reduceMotion ? false : { scaleX: 0 }}
                      animate={{ scaleX: ratio }}
                      transition={{ ...SPRING_SOFT, delay: 0.12 + Math.min(rowIndex, 10) * 0.04 }}
                    />
                  </span>
                  <span className="intel-bar__value">{formatNumber(item.value)}</span>
                </button>
                <button
                  type="button"
                  className={`intel-bar-filter ${active ? 'is-active' : ''}`}
                  aria-pressed={active}
                  aria-label={`${t.filterAction}: ${item.dimension}`}
                  title={`${t.filterAction}: ${item.dimension}`}
                  onClick={(event) => {
                    event.stopPropagation();
                    const plot = event.currentTarget.closest('.intel-chart__plot');
                    const moved = plot ? Math.abs(plot.scrollTop - scrollStart.current) : 0;
                    if (event.detail > 0 && moved > 4) return;
                    onSelect(chart.dimension, item.dimension);
                  }}
                >
                  <IconFilter />
                </button>
                </div>
              );
            })}
          </div>
          <span
            className="intel-chart__fade intel-chart__fade--top"
            data-visible={edges.top ? 'true' : 'false'}
            aria-hidden="true"
          />
          <span
            className="intel-chart__fade intel-chart__fade--bottom"
            data-visible={edges.bottom ? 'true' : 'false'}
            aria-hidden="true"
          />
        </div>
      )}
    </motion.section>
  );
}
