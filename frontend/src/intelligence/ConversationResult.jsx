import { useMemo, useState } from 'react';
import { motion } from 'framer-motion';
import { SPRING_SOFT } from '../motion/tokens';
import {
  IconAlert,
  IconCheck,
  IconClock,
  IconFilter,
  IconShield,
  IconTable,
} from './intelIcons';
import { fmtNumber, groupSeries, metricKeysOf, toTsv } from './resultPresentation';

const COPY = {
  ar: {
    verified: 'محسوب',
    snapshot: 'النسخة',
    executed: 'زمن التنفيذ',
    checks: 'عمليات تحقق',
    clarifications: 'للتوضيح',
    retry: 'إعادة المحاولة',
    chooseDimension: 'اختيار البُعد',
    pendingContext: '\u0633\u064a\u0627\u0642 \u0627\u0644\u062a\u062d\u0644\u064a\u0644 \u0627\u0644\u0645\u062d\u0641\u0648\u0638',
    period: '\u0627\u0644\u0641\u062a\u0631\u0629',
    sorting: '\u0627\u0644\u062a\u0631\u062a\u064a\u0628',
    ascending: '\u062a\u0635\u0627\u0639\u062f\u064a',
    descending: '\u062a\u0646\u0627\u0632\u0644\u064a',
    unsupported: 'طلبات غير مدعومة',
    notExecuted: 'لم يُنفَّذ هذا التحليل.',
    noFigures: 'لم تُرجع النسخة أرقامًا لهذا السؤال.',
    filters: 'التصفية',
    metrics: 'المقاييس',
    dimension: 'البُعد',
    group: 'المجموعة',
    rank: 'الترتيب',
    rows: 'الصفوف',
    showRows: 'عرض الصفوف',
    hideRows: 'إخفاء الصفوف',
    copy: 'نسخ',
    copied: 'تم النسخ',
    export: 'تنزيل CSV',
    drill: 'عرض السجلات',
    drillTitle: 'السجلات المطابقة',
    drillLoading: 'جارٍ تحميل السجلات…',
    cancelDrill: 'إلغاء',
    drillEmpty: 'لا توجد سجلات مطابقة لهذه النقطة.',
    close: 'إغلاق',
    topN: 'أعلى {n} داخل كل مجموعة',
    warning: 'ملاحظات',
    analysis: 'تحليل',
    result: 'النتيجة',
  },
  en: {
    verified: 'Verified',
    snapshot: 'Snapshot',
    executed: 'Execution',
    checks: 'verification checks',
    clarifications: 'Clarification',
    retry: 'Retry',
    chooseDimension: 'Choose a dimension',
    pendingContext: 'Saved analysis context',
    period: 'Period',
    sorting: 'Sort',
    ascending: 'ascending',
    descending: 'descending',
    unsupported: 'Unsupported requests',
    notExecuted: 'This analysis was not executed.',
    noFigures: 'The snapshot returned no figures for this question.',
    filters: 'Filters',
    metrics: 'Metrics',
    dimension: 'Dimension',
    group: 'Group',
    rank: 'Rank',
    rows: 'Rows',
    showRows: 'Show rows',
    hideRows: 'Hide rows',
    copy: 'Copy',
    copied: 'Copied',
    export: 'Download CSV',
    drill: 'Show records',
    drillTitle: 'Matching records',
    drillLoading: 'Loading records…',
    cancelDrill: 'Cancel',
    drillEmpty: 'No records match this point.',
    close: 'Close',
    topN: 'Top {n} inside every group',
    warning: 'Notes',
    analysis: 'Analysis',
    result: 'Result',
  },
};

const DIMENSION_LABELS = {
  activity_classification: { ar: '\u062a\u0635\u0646\u064a\u0641 \u0627\u0644\u0646\u0634\u0627\u0637', en: 'Activity classification' },
  activity_type: { ar: '\u0646\u0648\u0639 \u0627\u0644\u0646\u0634\u0627\u0637', en: 'Activity type' },
  activity_details: { ar: '\u062a\u0641\u0627\u0635\u064a\u0644 \u0627\u0644\u0646\u0634\u0627\u0637', en: 'Activity details' },
  branch: { ar: '\u0627\u0644\u0641\u0631\u0639', en: 'Branch' },
  category: { ar: '\u0627\u0644\u062a\u0635\u0646\u064a\u0641', en: 'Category' },
  event_type: { ar: '\u0646\u0648\u0639 \u0627\u0644\u062d\u062f\u062b', en: 'Event type' },
};

function dimensionLabel(id, lang) {
  return DIMENSION_LABELS[id]?.[lang === 'en' ? 'en' : 'ar'] || String(id || '').replaceAll('_', ' ');
}

function ClarificationChoices({ clarifications, lang, onChoose, t }) {
  if (typeof onChoose !== 'function') return null;
  const dimensions = [...new Set(
    clarifications
      .filter((item) => item?.expected_type === 'categorical_dimension_value')
      .flatMap((item) => Array.isArray(item?.available_dimensions) ? item.available_dimensions : [])
  )];
  if (!dimensions.length) return null;
  return (
    <div className="eoc-chat-clarification-choices" aria-label={t.chooseDimension}>
      {dimensions.map((id) => (
        <button
          key={id}
          type="button"
          className="eoc-chat-ghost"
          onClick={() => onChoose(`${dimensionLabel(id, lang)}: `)}
        >
          {dimensionLabel(id, lang)}
        </button>
      ))}
    </div>
  );
}

const METRIC_LABELS = {
  task_count: { ar: '\u0639\u062f\u062f \u0627\u0644\u0645\u0647\u0627\u0645', en: 'Task count' },
  participant_count: { ar: '\u0639\u062f\u062f \u0627\u0644\u0645\u0634\u0627\u0631\u0643\u064a\u0646', en: 'Participants' },
  volunteer_count: { ar: '\u0639\u062f\u062f \u0627\u0644\u0645\u062a\u0637\u0648\u0639\u064a\u0646', en: 'Volunteers' },
  non_volunteer_count: { ar: '\u063a\u064a\u0631 \u0627\u0644\u0645\u062a\u0637\u0648\u0639\u064a\u0646', en: 'Non-volunteers' },
  service_totals: { ar: '\u0625\u062c\u0645\u0627\u0644\u064a \u0627\u0644\u062e\u062f\u0645\u0627\u062a', en: 'Service totals' },
};

function metricLabel(id, lang) {
  return METRIC_LABELS[id]?.[lang === 'en' ? 'en' : 'ar'] || String(id || '').replaceAll('_', ' ');
}

function PendingContext({ plan, lang, t }) {
  const analyses = Array.isArray(plan?.analyses) ? plan.analyses : [];
  if (!analyses.length) return null;
  return (
    <section className="eoc-chat-pending-context" aria-label={t.pendingContext}>
      <strong>{t.pendingContext}</strong>
      {analyses.map((analysis, index) => {
        const metrics = (analysis.metrics || []).map((id) => metricLabel(id, lang));
        const groups = (analysis.group_by || []).map((id) => dimensionLabel(id, lang));
        const facts = [];
        if (metrics.length) facts.push(`${t.metrics}: ${metrics.join(', ')}`);
        if (groups.length) facts.push(`${t.group}: ${groups.join(' / ')}`);
        for (const filter of analysis.filters || []) {
          if (filter.operator === 'between') {
            facts.push(`${t.period}: ${filter.start} – ${filter.end}`);
          } else {
            facts.push(`${dimensionLabel(filter.dimension, lang)}: ${(filter.values || []).join(', ')}`);
          }
        }
        if (analysis.top_n) facts.push(`${t.topN.replace('{n}', String(analysis.top_n))}`);
        if (analysis.sort) {
          const direction = analysis.sort.direction === 'asc' ? t.ascending : t.descending;
          facts.push(`${t.sorting}: ${metricLabel(analysis.sort.metric, lang)} (${direction})`);
        }
        return (
          <div className="eoc-chat-pending-context__analysis" key={analysis.id || index}>
            {analyses.length > 1 ? <b>{t.analysis} {index + 1}</b> : null}
            <span>{facts.join(' · ')}</span>
          </div>
        );
      })}
    </section>
  );
}

const STATUS_LABEL = {
  SUCCESS: { ar: 'محسوب', en: 'Verified' },
  STALE_DATA: { ar: 'غير محدّث', en: 'Stale' },
  NO_DATA: { ar: 'لا بيانات', en: 'No data' },
  INSUFFICIENT_DATA: { ar: 'بيانات غير كافية', en: 'Insufficient' },
  DATA_CONFLICT: { ar: 'تعارض بيانات', en: 'Conflict' },
  AMBIGUOUS_REQUEST: { ar: 'يحتاج توضيحًا', en: 'Needs clarity' },
  UNSUPPORTED_METRIC: { ar: 'غير معتمد', en: 'Unsupported' },
  SOURCE_UNAVAILABLE: { ar: 'المصدر غير متاح', en: 'Unavailable' },
  PROVIDER_UNAVAILABLE: { ar: '\u062e\u062f\u0645\u0629 \u063a\u064a\u0631 \u0645\u062a\u0627\u062d\u0629', en: 'Planning unavailable' },
};

const STATUS_TONE = {
  SUCCESS: 'ok',
  STALE_DATA: 'warn',
  NO_DATA: 'warn',
  INSUFFICIENT_DATA: 'warn',
  DATA_CONFLICT: 'warn',
  AMBIGUOUS_REQUEST: 'info',
  UNSUPPORTED_METRIC: 'danger',
  SOURCE_UNAVAILABLE: 'danger',
  PROVIDER_UNAVAILABLE: 'warn',
};

function downloadCsv(name, rows) {
  const tsv = toTsv(rows);
  if (!tsv) return;
  const csv = tsv
    .split('\n')
    .map((line) => line.split('\t').map((cell) => `"${cell.replace(/"/g, '""')}"`).join(','))
    .join('\r\n');
  try {
    const blob = new Blob([`\ufeff${csv}`], { type: 'text/csv;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = name;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  } catch {
    // Download is a convenience; never break the answer for it.
  }
}

function StatusPill({ status, lang }) {
  const tone = STATUS_TONE[status] || 'info';
  const label = STATUS_LABEL[status]?.[lang === 'en' ? 'en' : 'ar'] || status || '—';
  return <span className={`eoc-chat-pill eoc-chat-pill--${tone}`}>{label}</span>;
}

function MetricTiles({ result, keys }) {
  if (!keys.length) return null;
  const labels = result?.provenance?.metrics || [];
  return (
    <div className="eoc-chat-metrics">
      {keys.map((key) => {
        const meta = labels.find((item) => item?.id === key);
        return (
          <div className="eoc-chat-metric" key={key}>
            <span className="eoc-chat-metric__label">
              {meta?.label?.ar || meta?.label?.en || key}
            </span>
            <strong className="eoc-chat-metric__value" dir="ltr">
              {fmtNumber(result?.metrics?.[key])}
            </strong>
          </div>
        );
      })}
    </div>
  );
}

function BarList({ rows, metric, dimension, t, onDrill, groupFilters }) {
  const max = Math.max(1, ...rows.map((row) => Math.abs(Number(row?.[metric]) || 0)));
  return (
    <ol className="eoc-chat-bars">
      {rows.map((row, index) => {
        const value = Number(row?.[metric]) || 0;
        const ratio = Math.min(1, Math.max(0.02, Math.abs(value) / max));
        return (
          <li key={`${dimension ?? 'row'}:${index}`}>
            <button
              type="button"
              className="eoc-chat-bar"
              onClick={() =>
                                onDrill?.({
                  metric,
                  dimension,
                  value: row?.dimension,
                  filters: groupFilters || {},
                })
              }
              title={t.drill}
            >
              <span className="eoc-chat-bar__rank" aria-hidden="true">
                {row?.rank ? String(row.rank).padStart(2, '0') : String(index + 1).padStart(2, '0')}
              </span>
              <span className="eoc-chat-bar__label">{row?.dimension ?? '—'}</span>
              <span className="eoc-chat-bar__track" aria-hidden="true">
                <motion.span
                  className="eoc-chat-bar__fill"
                  initial={{ scaleX: 0 }}
                  animate={{ scaleX: ratio }}
                  transition={{ ...SPRING_SOFT, delay: 0.04 + Math.min(index, 8) * 0.03 }}
                />
              </span>
              <span className="eoc-chat-bar__value" dir="ltr">{fmtNumber(value)}</span>
            </button>
          </li>
        );
      })}
    </ol>
  );
}

function RowsTable({ rows, t }) {
  const [copied, setCopied] = useState(false);
  if (!Array.isArray(rows) || rows.length === 0) return null;
  const columns = [...new Set(rows.flatMap((row) => Object.keys(row || {})))];
  const copy = async () => {
    const tsv = toTsv(rows);
    const done = () => {
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    };
    try {
      if (navigator?.clipboard?.writeText) {
        await navigator.clipboard.writeText(tsv);
        done();
      }
    } catch {
      // Clipboard permission denied: the export button still works.
    }
  };
  return (
    <div className="eoc-chat-rows">
      <div className="eoc-chat-rows__actions">
        <button type="button" className="eoc-chat-ghost" onClick={copy}>
          {copied ? <IconCheck /> : <IconTable />}
          {copied ? t.copied : t.copy}
        </button>
        <button
          type="button"
          className="eoc-chat-ghost"
          onClick={() => downloadCsv('eoc-analysis.csv', rows)}
        >
          {t.export}
        </button>
      </div>
      <div className="eoc-chat-table-wrap">
        <table className="eoc-chat-table">
          <thead>
            <tr>
              {columns.map((column) => (
                <th key={column} scope="col">
                  {column === 'dimension' ? t.dimension : column === 'rank' ? t.rank : column}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={index}>
                {columns.map((column) => (
                  <td key={column} dir={typeof row[column] === 'number' ? 'ltr' : undefined}>
                    {typeof row[column] === 'number' ? fmtNumber(row[column]) : (row[column] ?? '—')}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function Provenance({ result, t }) {
  const provenance = result?.provenance;
  if (!provenance) return null;
  const filters = (provenance.filters_applied || [])
    .map((item) => `${item.field}=${Array.isArray(item.value) ? item.value.join('/') : item.value}`)
    .join('، ');
  return (
    <div className="eoc-chat-prov">
      {provenance.snapshot_id ? (
        <span>
          <IconShield />
          {t.snapshot} #{provenance.snapshot_id}
        </span>
      ) : null}
      {provenance.executed_ms !== undefined ? (
        <span>
          <IconClock />
          {t.executed}: {provenance.executed_ms}ms
        </span>
      ) : null}
      {provenance.verification?.checks ? (
        <span>
          <IconCheck />
          {provenance.verification.checks} {t.checks}
        </span>
      ) : null}
      <span>
        <IconFilter />
        {t.filters}: {filters || '—'}
      </span>
      {provenance.live_tables?.length ? (
        <span className="eoc-chat-prov__live">{provenance.live_tables.join('، ')}</span>
      ) : null}
    </div>
  );
}

export function ResultBody({ result, lang, t, onDrill }) {
  const series = Array.isArray(result?.series) ? result.series : [];
  const rows = Array.isArray(result?.rows) ? result.rows : [];
  const metrics = metricKeysOf(result);
  const chartMetric = metrics[0];
  const groupBy = Array.isArray(result?.plan?.group_by) ? result.plan.group_by : [];
  const childDimension = groupBy.length
    ? groupBy[groupBy.length - 1]
    : (result?.plan?.dimension || 'dimension');
  const groups = useMemo(() => groupSeries(Array.isArray(result?.series) ? result.series : []), [result]);
  const partitioned = groups.length > 0 && groups[0].values.length > 0;
  const [showRows, setShowRows] = useState(false);
  const displayedRows = rows.slice(0, 200);

  return (
    <div className="eoc-chat-result">
      <header className="eoc-chat-result__head">
        <StatusPill status={result?.status} lang={lang} />
        <span className="eoc-chat-result__hint">
          {result?.plan?.top_n
            ? t.topN.replace('{n}', String(result.plan.top_n))
            : result?.plan?.intent || ''}
        </span>
      </header>

      {result?.message ? <p className="eoc-chat-result__message">{result.message}</p> : null}

      <MetricTiles result={result} keys={metrics} />

      {series.length > 0 && chartMetric ? (
        partitioned ? (
          <div className="eoc-chat-groups">
            {groups.map((group) => (
              <section className="eoc-chat-group" key={group.label || 'all'}>
                <h5 className="eoc-chat-group__title">
                  <span>{group.parents.length ? t.group : t.result}</span>
                  <strong>{group.label}</strong>
                  <em>{group.items.length}</em>
                </h5>
                <BarList
                  rows={group.items}
                  metric={chartMetric}
                  dimension={childDimension}
                  t={t}
                  onDrill={onDrill}
                  groupFilters={Object.fromEntries(group.parents.map((key, i) => [key, group.values[i]]))}
                />
              </section>
            ))}
          </div>
        ) : (
          <BarList
            rows={groups[0].items}
            metric={chartMetric}
            dimension={childDimension}
            t={t}
            onDrill={onDrill}
          />
        )
      ) : null}

      {!series.length && !metrics.length && result?.status === 'SUCCESS' ? (
        <p className="eoc-chat-result__empty">{t.noFigures}</p>
      ) : null}

      {displayedRows.length > 0 ? (
        <>
          <button
            type="button"
            className="eoc-chat-ghost eoc-chat-rows-toggle"
            aria-expanded={showRows}
            onClick={() => setShowRows((value) => !value)}
          >
            {showRows ? t.hideRows : t.showRows}
            <span className="eoc-chat-count">{displayedRows.length}</span>
          </button>
          {showRows ? <RowsTable rows={displayedRows} t={t} /> : null}
        </>
      ) : null}

      <Provenance result={result} t={t} />
    </div>
  );
}

function DrillSheet({ drill, t, onCancel }) {
  if (!drill) return null;
  const rows = Array.isArray(drill.rows) ? drill.rows.slice(0, 100) : [];
  return (
    <div className="eoc-chat-drill" role="region" aria-label={t.drillTitle}>
      <div className="eoc-chat-drill__head">
        <strong>{t.drillTitle}</strong>
        <span className="eoc-chat-drill__head-actions">
          {drill.metrics?.records_total !== undefined ? fmtNumber(drill.metrics.records_total) : ''}
          {drill.status === 'loading' && typeof onCancel === 'function' ? (
            <button type="button" className="eoc-chat-ghost" onClick={onCancel}>{t.cancelDrill}</button>
          ) : null}
        </span>
      </div>
      {drill.status === 'loading' ? <p className="eoc-chat-drill__note">{t.drillLoading}</p> : null}
      {drill.status !== 'loading' && rows.length === 0 ? (
        <p className="eoc-chat-drill__note">{t.drillEmpty}</p>
      ) : null}
      {rows.length > 0 ? <RowsTable rows={rows} t={t} /> : null}
    </div>
  );
}

/**
 * One assistant turn.
 *
 * A multi-analysis answer keeps every analysis in its own numbered section; a
 * single answer renders directly. Nothing is summarised away, and nothing is
 * invented for a section that was never executed.
 */
export default function ConversationResult({ answer, lang = 'ar', onDrill, onRetry, onClarificationChoice, onCancelDrill, drill }) {
  const t = COPY[lang === 'en' ? 'en' : 'ar'];
  if (!answer) return null;

  const analyses = Array.isArray(answer.analyses) ? answer.analyses : [];
  const clarifications = Array.isArray(answer.clarification_details)
    ? answer.clarification_details
    : Array.isArray(answer.clarifications)
      ? answer.clarifications
      : [];
  const unsupported = Array.isArray(answer.unsupported_items) ? answer.unsupported_items : [];
  const questions = [...new Set(clarifications
    .map((item) => (typeof item === 'string' ? item : item?.question))
    .filter((item) => typeof item === 'string' && item.trim() && item.trim() !== answer.message?.trim()))];

  if (analyses.length > 1 || (analyses.length === 1 && !analyses[0]?.result)) {
    return (
      <div className="eoc-chat-multi">
        <header className="eoc-chat-result__head">
          <StatusPill status={answer.status} lang={lang} />
          <span className="eoc-chat-result__hint">
            {analyses.length} {analyses.length === 1 ? t.analysis : `${t.analysis}`}
          </span>
        </header>
        {answer.message ? <p className="eoc-chat-result__message">{answer.message}</p> : null}
        {answer.planner_status === 'clarification_needed' || answer.retryable ? (
          <PendingContext plan={answer.plan || answer.planner_plan} lang={lang} t={t} />
        ) : null}
        {answer.retryable && typeof onRetry === 'function' ? (
          <button type="button" className="eoc-chat-ghost" onClick={onRetry}>{t.retry}</button>
        ) : null}
        <ClarificationChoices
          clarifications={clarifications}
          lang={lang}
          onChoose={onClarificationChoice}
          t={t}
        />

        <div className="eoc-chat-multi__grid">
          {analyses.map((item, index) => (
            <section className="eoc-chat-analysis" key={item.id || index}>
              <header className="eoc-chat-analysis__head">
                <span className="eoc-chat-analysis__index">{String(index + 1).padStart(2, '0')}</span>
                <span className="eoc-chat-analysis__title">
                  {item.id ? `${item.id} · ` : ''}{item.intent || t.analysis}
                </span>
              </header>
              {item.result ? (
                <ResultBody
                  result={item.result}
                  lang={lang}
                  t={t}
                  onDrill={(point) => onDrill?.({ ...point, analysisId: item.id })}
                />
              ) : (
                <p className="eoc-chat-result__empty">{t.notExecuted}</p>
              )}
              {drill?.analysisId === item.id ? <DrillSheet drill={drill} t={t} onCancel={onCancelDrill} /> : null}
            </section>
          ))}
        </div>

        {questions.length > 0 ? (
          <div className="eoc-chat-note eoc-chat-note--info">
            <span className="eoc-chat-note__title">{t.clarifications}</span>
            <ul>{questions.map((question, index) => <li key={index}>{question}</li>)}</ul>
          </div>
        ) : null}
        {unsupported.length > 0 ? (
          <div className="eoc-chat-note eoc-chat-note--danger">
            <span className="eoc-chat-note__title">{t.unsupported}</span>
            <ul>
              {unsupported.map((item, index) => (
                <li key={index}>{item.phrase || item.reason_code || String(item)}</li>
              ))}
            </ul>
          </div>
        ) : null}
      </div>
    );
  }

  return (
    <div className="eoc-chat-single">
      <ResultBody
        result={answer}
        lang={lang}
        t={t}
        onDrill={(point) => onDrill?.({ ...point, analysisId: 'A1' })}
      />
      {answer.planner_status === 'clarification_needed' || answer.retryable ? (
        <PendingContext plan={answer.plan || answer.planner_plan} lang={lang} t={t} />
      ) : null}
      {answer.retryable && typeof onRetry === 'function' ? (
        <button type="button" className="eoc-chat-ghost" onClick={onRetry}>{t.retry}</button>
      ) : null}
      <ClarificationChoices
        clarifications={clarifications}
        lang={lang}
        onChoose={onClarificationChoice}
        t={t}
      />
      {drill?.analysisId === 'A1' ? <DrillSheet drill={drill} t={t} onCancel={onCancelDrill} /> : null}
      {questions.length > 0 ? (
        <div className="eoc-chat-note eoc-chat-note--info">
          <span className="eoc-chat-note__title">{t.clarifications}</span>
          <ul>{questions.map((question, index) => <li key={index}>{question}</li>)}</ul>
        </div>
      ) : null}
      {unsupported.length > 0 ? (
        <div className="eoc-chat-note eoc-chat-note--danger">
          <span className="eoc-chat-note__title">{t.unsupported}</span>
          <ul>
            {unsupported.map((item, index) => (
              <li key={index}>{item.phrase || item.reason_code || String(item)}</li>
            ))}
          </ul>
        </div>
      ) : null}
      {Array.isArray(answer.warnings) && answer.warnings.length > 0 ? (
        <div className="eoc-chat-note eoc-chat-note--warn">
          <span className="eoc-chat-note__title">
            <IconAlert /> {t.warning}
          </span>
          <ul>{answer.warnings.map((item, index) => <li key={index}>{item}</li>)}</ul>
        </div>
      ) : null}
    </div>
  );
}

