import { useMemo, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { displayMetrics, fmtNumber, groupSeries, metricKeysOf, toTsv } from '../resultPresentation';
import { dimLabel, metricLabel } from './content';
import { EASE } from './motion';
import { IconChevron, IconDownload, IconTable, IconTrend } from './icons';

const STATUS_TONE = {
  SUCCESS: 'ok',
  NO_DATA: 'muted',
  STALE_DATA: 'warn',
  SOURCE_UNAVAILABLE: 'danger',
  PROVIDER_UNAVAILABLE: 'danger',
  RATE_LIMITED: 'danger',
  DATA_CONFLICT: 'warn',
};

function StatusPill({ status, t, lang }) {
  const tone = STATUS_TONE[status] || 'muted';
  const text = (lang === 'en'
    ? { SUCCESS: 'Analysis', NO_DATA: 'No data', STALE_DATA: 'Notes', SOURCE_UNAVAILABLE: 'Source unavailable', PROVIDER_UNAVAILABLE: 'Provider unavailable', RATE_LIMITED: 'Rate limited', DATA_CONFLICT: 'Data conflict' }
    : { SUCCESS: 'تحليل', NO_DATA: 'لا توجد بيانات', STALE_DATA: 'ملاحظات', SOURCE_UNAVAILABLE: 'المصدر غير متاح', PROVIDER_UNAVAILABLE: 'المحرك غير متاح', RATE_LIMITED: 'تجاوز الحد', DATA_CONFLICT: 'تعارض بيانات' })[status] || status;
  return (
    <span className={`st-status st-status--${tone}`} data-status={status}>
      <span className="st-status__dot" aria-hidden="true" />
      {text || t.analysis}
    </span>
  );
}

function PlanChips({ plan, lang, t }) {
  const filters = Array.isArray(plan?.filters) ? plan.filters : [];
  const start = plan?.date_range?.start;
  const end = plan?.date_range?.end;
  if (!filters.length && !start && !end) return null;
  return (
    <div className="st-chips">
      {start || end ? (
        <span className="st-chip">
          <b>{t.period}</b> <span dir="ltr">{start || '…'} → {end || '…'}</span>
        </span>
      ) : null}
      {filters.map((filter) => (
        <span className="st-chip" key={`${filter.field}:${filter.op}:${String(filter.value)}`}>
          <b>{dimLabel(filter.field, lang)}</b>
          {filter.op === 'not_in' ? ' ≠ ' : filter.op === 'in' ? ' ∈ ' : ' = '}
          {Array.isArray(filter.value) ? filter.value.join('، ') : String(filter.value ?? '—')}
        </span>
      ))}
    </div>
  );
}

function MiniLine({ points, label }) {
  const values = points.map((point) => Number(point.value) || 0);
  const max = Math.max(1, ...values);
  const width = 640;
  const height = 190;
  const padX = 12;
  const padY = 18;
  const stepX = points.length > 1 ? (width - padX * 2) / (points.length - 1) : 0;
  const coords = values.map((value, index) => [
    padX + index * stepX,
    height - padY - (value / max) * (height - padY * 2),
  ]);
  const path = coords.map(([x, y], index) => `${index === 0 ? 'M' : 'L'}${x.toFixed(1)},${y.toFixed(1)}`).join(' ');
  const area = `${path} L${coords.at(-1)[0].toFixed(1)},${height - padY} L${coords[0][0].toFixed(1)},${height - padY} Z`;
  return (
    <figure className="st-chart">
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={label} preserveAspectRatio="none">
        <defs>
          <linearGradient id="st-area" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="var(--st-accent)" stopOpacity="0.34" />
            <stop offset="100%" stopColor="var(--st-accent)" stopOpacity="0" />
          </linearGradient>
        </defs>
        <path d={area} fill="url(#st-area)" />
        <path d={path} fill="none" stroke="var(--st-accent)" strokeWidth="2.4" strokeLinejoin="round" />
        {coords.map(([x, y], index) => (
          <circle key={index} cx={x} cy={y} r={index === coords.length - 1 ? 4 : 2.4} fill="var(--st-accent)" />
        ))}
      </svg>
      <figcaption>
        <span>{points[0]?.label}</span>
        <span>{points.at(-1)?.label}</span>
      </figcaption>
    </figure>
  );
}

function Bars({ analysis, lang, onDrill }) {
  const result = analysis.result || {};
  const series = Array.isArray(result.series) ? result.series : [];
  const metrics = metricKeysOf(result).filter((key) => key !== 'records_total');
  const metric = metrics[0];
  if (!series.length || !metric) return null;
  const groups = groupSeries(series);
  const max = Math.max(1, ...series.map((row) => Number(row[metric]) || 0));

  return (
    <div className="st-bars">
      {groups.map((group) => (
        <div className="st-bars__group" key={JSON.stringify(group.key)}>
          {group.label ? <div className="st-bars__group-label">{group.label}</div> : null}
          {group.items.map((row, index) => {
            const value = Number(row[metric]) || 0;
            const ratio = Math.max(0.015, Math.min(1, value / max));
            return (
              <motion.button
                type="button"
                key={`${row.dimension}:${index}`}
                className="st-bar"
                onClick={() => onDrill?.(row, metric, result)}
                initial={{ opacity: 0, x: 14 }}
                animate={{ opacity: 1, x: 0 }}
                transition={{ duration: 0.35, delay: Math.min(0.3, index * 0.03), ease: EASE }}
                title={lang === 'en' ? 'Open records' : 'عرض السجلات'}
              >
                <span className="st-bar__name">{row.dimension ?? '—'}</span>
                <span className="st-bar__track" aria-hidden="true">
                  <motion.span
                    className="st-bar__fill"
                    initial={{ scaleX: 0 }}
                    animate={{ scaleX: ratio }}
                    transition={{ duration: 0.55, delay: 0.05 + Math.min(0.25, index * 0.02), ease: EASE }}
                    style={{ transformOrigin: '100% 50%' }}
                  />
                </span>
                <span className="st-bar__value">{fmtNumber(value)}</span>
                <IconChevron size={14} />
              </motion.button>
            );
          })}
        </div>
      ))}
    </div>
  );
}

function Comparison({ comparison, lang, t }) {
  const deltas = comparison && typeof comparison.deltas === 'object' ? comparison.deltas : null;
  if (!deltas || !Object.keys(deltas).length) return null;
  return (
    <div className="st-compare">
      <div className="st-compare__head">{t.compare}</div>
      {Object.entries(deltas).map(([key, delta]) => {
        const up = (delta.absolute ?? 0) >= 0;
        return (
          <div className="st-compare__row" key={key}>
            <span className="st-compare__metric">{metricLabel(key, lang)}</span>
            <span>{fmtNumber(delta.current)}</span>
            <span className={up ? 'is-up' : 'is-down'}>
              {up ? '▲' : '▼'} {fmtNumber(Math.abs(delta.absolute))}
              {delta.percent !== null && delta.percent !== undefined ? ` · ${fmtNumber(delta.percent)}%` : ''}
            </span>
          </div>
        );
      })}
    </div>
  );
}

function RowsTable({ result, lang, t }) {
  const rows = Array.isArray(result.rows) ? result.rows : [];
  const [sort, setSort] = useState({ key: null, dir: 1 });
  const [page, setPage] = useState(0);
  const pageSize = 10;
  const columns = useMemo(() => {
    const keys = new Set();
    rows.forEach((row) => Object.keys(row || {}).forEach((key) => keys.add(key)));
    return [...keys].filter((key) => key !== 'groups').slice(0, 7);
  }, [rows]);

  const sorted = useMemo(() => {
    if (!sort.key) return rows;
    return [...rows].sort((a, b) => {
      const left = a?.[sort.key];
      const right = b?.[sort.key];
      if (typeof left === 'number' && typeof right === 'number') return (left - right) * sort.dir;
      return String(left ?? '').localeCompare(String(right ?? ''), lang === 'en' ? 'en' : 'ar') * sort.dir;
    });
  }, [lang, rows, sort]);

  if (!rows.length || !columns.length) return null;
  const pages = Math.max(1, Math.ceil(sorted.length / pageSize));
  const safePage = Math.min(page, pages - 1);
  const visible = sorted.slice(safePage * pageSize, safePage * pageSize + pageSize);

  return (
    <div className="st-table">
      <div className="st-table__scroll" data-lenis-prevent tabIndex={0} role="region" aria-label={t.table}>
        <table>
          <thead>
            <tr>
              {columns.map((column) => (
                <th key={column} scope="col" aria-sort={sort.key === column ? (sort.dir === 1 ? 'ascending' : 'descending') : 'none'}>
                  <button
                    type="button"
                    onClick={() => setSort((current) => ({ key: column, dir: current.key === column ? -current.dir : 1 }))}
                  >
                    {dimLabel(column, lang) === column ? column : dimLabel(column, lang)}
                    {sort.key === column ? <span aria-hidden="true">{sort.dir === 1 ? ' ↑' : ' ↓'}</span> : null}
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {visible.map((row, index) => (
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
      <div className="st-table__foot">
        <span>{`${sorted.length} ${t.rows}`}</span>
        {pages > 1 ? (
          <div className="st-pager">
            <button type="button" onClick={() => setPage(Math.max(0, safePage - 1))} disabled={safePage === 0}>{t.prev}</button>
            <span>{t.page} {safePage + 1} {t.of} {pages}</span>
            <button type="button" onClick={() => setPage(Math.min(pages - 1, safePage + 1))} disabled={safePage >= pages - 1}>{t.next}</button>
          </div>
        ) : null}
        <span className="st-table__hint">{t.sortHint}</span>
      </div>
    </div>
  );
}

function Provenance({ result, lang, t }) {
  const provenance = result.provenance;
  const snapshot = result.snapshot || provenance?.snapshot;
  const plan = result.plan || {};
  if (!provenance && !snapshot && !plan.dataset) return null;
  return (
    <details className="st-prov">
      <summary>{t.provenance}</summary>
      <dl>
        {snapshot?.snapshot_id || snapshot?.id ? (
          <>
            <dt>{t.snapshot}</dt>
            <dd dir="ltr">{snapshot.snapshot_id || snapshot.id}</dd>
          </>
        ) : null}
        {plan.dataset ? (
          <>
            <dt>Dataset</dt>
            <dd dir="ltr">{plan.dataset}</dd>
          </>
        ) : null}
        {provenance?.snapshot_at || snapshot?.published_at ? (
          <>
            <dt>{t.period}</dt>
            <dd dir="ltr">{provenance?.snapshot_at || snapshot?.published_at}</dd>
          </>
        ) : null}
        {provenance?.rows_scanned !== undefined ? (
          <>
            <dt>{t.rows}</dt>
            <dd>{fmtNumber(provenance.rows_scanned)}</dd>
          </>
        ) : null}
        {provenance?.sql_ms !== undefined ? (
          <>
            <dt>SQL</dt>
            <dd>{fmtNumber(provenance.sql_ms)} ms</dd>
          </>
        ) : null}
      </dl>
    </details>
  );
}

export default function ResultView({ analysis, lang, t, onDrill, onExport }) {
  const result = analysis?.result || {};
  const plan = analysis?.plan || {};
  const status = result.status || 'SUCCESS';
  const metrics = displayMetrics(result, (key) => metricLabel(key, lang));
  const hasSeries = Array.isArray(result.series) && result.series.length > 0;
  const isTrend = plan.intent === 'TREND' || result.visualization === 'line';
  const [mode, setMode] = useState(isTrend ? 'chart' : hasSeries ? 'chart' : 'table');
  const trendPoints = isTrend && hasSeries
    ? result.series.map((row) => ({
      label: row.dimension ?? row.date ?? '',
      value: row[metricKeysOf(result).find((key) => key !== 'records_total') || 'value'] ?? 0,
    }))
    : [];

  const exportRows = Array.isArray(result.rows) && result.rows.length ? result.rows : result.series || [];
  const exportCsv = () => {
    const tsv = toTsv(exportRows);
    if (!tsv) return;
    const blob = new Blob([tsv], { type: 'text/tab-separated-values;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `eoc-analysis-${Date.now()}.tsv`;
    link.click();
    URL.revokeObjectURL(url);
    onExport?.();
  };

  return (
    <section className="st-result">
      <header className="st-result__head">
        <StatusPill status={status} t={t} lang={lang} />
        <PlanChips plan={plan} lang={lang} t={t} />
      </header>

      {result.message && status !== 'SUCCESS' ? <p className="st-result__message">{result.message}</p> : null}

      {metrics.length ? (
        <div className={`st-kpis ${metrics.length === 1 ? 'is-single' : ''}`}>
          {metrics.map((entry) => (
            <div className="st-kpi" key={entry.key}>
              <span className="st-kpi__label">{entry.label}</span>
              <span className="st-kpi__value">{fmtNumber(entry.value)}</span>
              {metrics.length === 1 ? <span className="st-kpi__unit">{result.plan?.dimension ? dimLabel(result.plan.dimension, lang) : ''}</span> : null}
            </div>
          ))}
        </div>
      ) : null}

      {hasSeries || (result.rows || []).length ? (
        <div className="st-result__toolbar">
          <div className="st-seg" role="tablist" aria-label={t.analysis}>
            <button type="button" role="tab" aria-selected={mode === 'chart'} className={mode === 'chart' ? 'is-active' : ''} onClick={() => setMode('chart')}>
              <IconTrend size={15} /> {t.chart}
            </button>
            <button type="button" role="tab" aria-selected={mode === 'table'} className={mode === 'table' ? 'is-active' : ''} onClick={() => setMode('table')}>
              <IconTable size={15} /> {t.table}
            </button>
          </div>
          {exportRows.length ? (
            <button type="button" className="st-ghost" onClick={exportCsv}>
              <IconDownload size={15} /> {t.export}
            </button>
          ) : null}
        </div>
      ) : null}

      <AnimatePresence mode="wait" initial={false}>
        <motion.div
          key={mode}
          initial={{ opacity: 0, y: 8 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -6 }}
          transition={{ duration: 0.24, ease: EASE }}
          className="st-result__body"
        >
          {mode === 'chart' && isTrend && trendPoints.length ? (
            <MiniLine points={trendPoints} label={t.trend} />
          ) : null}
          {mode === 'chart' && !isTrend ? <Bars analysis={analysis} lang={lang} onDrill={onDrill} /> : null}
          {mode === 'table' ? <RowsTable result={result} lang={lang} t={t} /> : null}
        </motion.div>
      </AnimatePresence>

      {!hasSeries && !metrics.length && !(result.rows || []).length ? (
        <p className="st-result__empty">{result.message || t.emptyAnswer}</p>
      ) : null}

      <Comparison comparison={result.comparison} lang={lang} t={t} />

      {Array.isArray(result.warnings) && result.warnings.length ? (
        <ul className="st-warnings">
          {result.warnings.map((warning, index) => <li key={index}>{warning}</li>)}
        </ul>
      ) : null}

      <Provenance result={result} lang={lang} t={t} />
      {hasSeries ? <p className="st-hint">{t.details}</p> : null}
    </section>
  );
}
