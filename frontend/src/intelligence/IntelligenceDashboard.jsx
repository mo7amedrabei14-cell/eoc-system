import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import intelligenceApi from './api';
import DotsBot from './DotsBot';
import AnimatedNumber from '../motion/AnimatedNumber';
import { SPRING, SPRING_SOFT, MODAL_ENTER, SCRIM, RISE } from '../motion/tokens';
import ChartCard from './ChartCard';
import {
  dashboardKey,
  readDashboard,
  writeDashboard,
  recordInteraction,
  summarizeInteractions,
} from './dashboardCache';
import { SegDateField } from '../SegInputs';
import {
  IconTasks,
  IconUsers,
  IconHeart,
  IconUserMinus,
  IconLayers,
  IconSpark,
  IconRefresh,
  IconAlert,
  IconClose,
  IconTable,
  IconClock,
  IconShield,
} from './intelIcons';

const T = {
  ar: {
    loading: 'جارٍ تحميل المؤشرات…',
    retry: 'إعادة المحاولة',
    reset: 'إزالة كل التصفية',
    kpis: 'المؤشرات الرئيسية',
    charts: 'المقارنات',
    noData: 'لا توجد بيانات مطابقة.',
    noChart: 'لا توجد أبعاد مطابقة للتصفية الحالية.',
    snapshot: 'النسخة',
    published: 'نُشرت',
    stale: 'بيانات غير محدثة',
    unavailable: 'لا توجد نسخة منشورة',
    records: 'السجلات المساهمة',
    recordsOf: 'سجلًا مطابقًا',
    close: 'إغلاق',
    drillHint: 'اضغط أي بطاقة لعرض السجلات التي بُنيت عليها.',
    orderHint: 'الترتيب ثابت من اليمين إلى اليسار',
    scrollHint: 'مرِّر داخل الرسم لعرض كل الفئات',
    categories: 'فئة',
    filters: 'التصفية النشطة',
    dateFrom: 'من تاريخ',
    dateTo: 'إلى تاريخ',
    dateRange: 'الفترة الزمنية',
    clearDates: 'مسح',
    serviceNote: 'إجمالي أعداد الخدمات المقدمة — وليس عدد الأشخاص.',
    scope: 'تنطبق عليه',
    drillCta: 'عرض السجلات',
    compose: 'الدخول لوضع المحادثة',
    verified: 'محسوب من نسخة منشورة',
    local: 'مساحة عمل محلية',
    total: 'الإجمالي',
    recordsCount: 'عدد السجلات',
    metric: 'المؤشر',
    openFilters: 'اضغط الفئة لعرض سجلاتها، أو استخدم زر التصفية لإعادة بناء الرسم.',
    filterAction: 'تصفية الرسم حسب هذه الفئة',
    applyFilter: 'تصفية اللوحة بهذه الفئة',
    clientTime: 'زمن الاستجابة',
    serverTime: 'زمن الاستعلام',
    interactionTimings: 'زمن فتح تفاصيل الرسم',
    timingSamples: 'عينة فعلية',
    p50: 'p50',
    p95: 'p95',
    cancel: 'إلغاء الطلب',
    loadingRecords: 'جارٍ تحميل السجلات…',
    dims: {
      branch: 'الفرع',
      service_category: 'تصنيف الخدمة',
      task_code: 'كود المهمة',
      governorate: 'المحافظة',
      date: 'التاريخ',
      task_row_id: 'م',
      event_group: 'المجموعة',
      participants: 'المشاركون',
      volunteers: 'المتطوعون',
      non_volunteers: 'غير المتطوعين',
      level1: 'التصنيف ١',
      level2: 'التصنيف ٢',
      level3: 'التصنيف ٣',
      level4: 'التصنيف ٤',
      level5: 'التصنيف ٥',
      level6: 'التصنيف ٦',
    },
  },
  en: {
    loading: 'Loading metrics…',
    retry: 'Retry',
    reset: 'Clear filters',
    kpis: 'Key metrics',
    charts: 'Comparisons',
    noData: 'No matching data.',
    noChart: 'No dimensions match the current filters.',
    snapshot: 'Snapshot',
    published: 'published',
    stale: 'Stale data',
    unavailable: 'No published snapshot',
    records: 'Contributing records',
    recordsOf: 'matching records',
    close: 'Close',
    drillHint: 'Open any card to see the records behind it.',
    orderHint: 'Fixed right-to-left order',
    scrollHint: 'Scroll inside the chart to see every category',
    categories: 'categories',
    filters: 'Active filters',
    dateFrom: 'From',
    dateTo: 'To',
    dateRange: 'Date range',
    clearDates: 'Clear',
    serviceNote: 'Total recorded service counts — not unique people.',
    scope: 'Applies to',
    drillCta: 'View records',
    compose: 'Enter Bot Mode',
    verified: 'Computed from a published snapshot',
    local: 'Local namespace',
    total: 'Total',
    recordsCount: 'Records',
    metric: 'Metric',
    openFilters: 'Select a category to see its records, or use the filter control to update the chart.',
    filterAction: 'Filter chart by this category',
    applyFilter: 'Filter the dashboard by this category',
    clientTime: 'Response time',
    serverTime: 'Query time',
    interactionTimings: 'Chart detail open time',
    timingSamples: 'observed samples',
    p50: 'p50',
    p95: 'p95',
    cancel: 'Cancel request',
    loadingRecords: 'Loading records…',
    dims: {
      branch: 'Branch',
      service_category: 'Service category',
      task_code: 'Task code',
      governorate: 'Governorate',
      date: 'Date',
      task_row_id: '#',
      event_group: 'Group',
      participants: 'Participants',
      volunteers: 'Volunteers',
      non_volunteers: 'Non-volunteers',
      level1: 'Level 1',
      level2: 'Level 2',
      level3: 'Level 3',
      level4: 'Level 4',
      level5: 'Level 5',
      level6: 'Level 6',
    },
  },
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
};

const STATUS_LABEL = {
  SUCCESS: { ar: 'محسوب', en: 'Verified' },
  STALE_DATA: { ar: 'غير محدث', en: 'Stale' },
  NO_DATA: { ar: 'لا بيانات', en: 'No data' },
  INSUFFICIENT_DATA: { ar: 'بيانات غير كافية', en: 'Insufficient' },
  DATA_CONFLICT: { ar: 'تعارض بيانات', en: 'Conflict' },
  AMBIGUOUS_REQUEST: { ar: 'يحتاج توضيحًا', en: 'Ambiguous' },
  UNSUPPORTED_METRIC: { ar: 'غير معتمد', en: 'Unsupported' },
  SOURCE_UNAVAILABLE: { ar: 'المصدر غير متاح', en: 'Unavailable' },
};

// Tone + icon are existing EOC semantic tokens, one accent family per card.
const KPI_META = {
  tasks_count: { icon: IconTasks, tone: 'var(--accent)' },
  participants_total: { icon: IconUsers, tone: 'var(--ok)' },
  volunteers_total: { icon: IconHeart, tone: 'var(--info)' },
  non_volunteers_total: { icon: IconUserMinus, tone: 'var(--data)' },
  service_counts_total: { icon: IconLayers, tone: 'var(--ai)' },
};

// Presentation order only, read right→left inside the RTL row:
// tasks · volunteers · non-volunteers · participants · services.
// The API order, metric ids, labels and values are untouched — this list never
// feeds a query or a calculation.
const KPI_DISPLAY_ORDER = [
  'tasks_count',
  'volunteers_total',
  'non_volunteers_total',
  'participants_total',
  'service_counts_total',
];

function displayRank(id) {
  const index = KPI_DISPLAY_ORDER.indexOf(id);
  return index === -1 ? KPI_DISPLAY_ORDER.length : index;
}

// EOC dashboards render data figures in Western digits inside the Arabic UI.
function formatNumber(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return '—';
  return new Intl.NumberFormat('en-US').format(Number(value));
}

function nowMs() {
  return typeof performance !== 'undefined' ? performance.now() : Date.now();
}

function formatStamp(value) {
  if (!value) return '';
  return String(value).slice(0, 16).replace('T', ' ');
}

// applied_filters arrive as a field name, sometimes as "field=value".
function humanizeFilter(raw, dims) {
  const [field, ...rest] = String(raw).split('=');
  const value = rest.join('=');
  const label = dims[field] || field;
  return value ? `${label}: ${value}` : label;
}

export default function IntelligenceDashboard({ lang = 'ar', onEnterBot }) {
  const t = T[lang === 'en' ? 'en' : 'ar'];
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [filters, setFilters] = useState([]);
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [drill, setDrill] = useState(null);
  const [drillLoading, setDrillLoading] = useState(false);
  const [interactionSamples, setInteractionSamples] = useState([]);
  const closeRef = useRef(null);
  const activeLoadRef = useRef(null);
  const activeDrillRef = useRef(null);
  const drillSequenceRef = useRef(0);
  const loadSequenceRef = useRef(0);
  // Wall-clock start of a chart interaction, set on click and consumed on the
  // next painted frame. It is the only honest click→render measurement.
  const interactionRef = useRef(0);

  const load = useCallback(
    async (providedController) => {
      const controller = providedController || new AbortController();
      activeLoadRef.current?.abort();
      activeLoadRef.current = controller;
      const sequence = ++loadSequenceRef.current;
      setLoading(true);
      setError('');
      // الفترة: «من» و«إلى» بتواريخ ISO — تُرسل مرتبة (من ≤ إلى) مهما لمس المستخدم
      const start = startDate || '';
      const end = endDate || '';
      const swapped = start && end && start > end;
      const requestWindow = {
        lang,
        filters,
        start: (swapped ? end : start) || '',
        end: (swapped ? start : end) || '',
      };
      // A repeated composition (toggle off, switch back) must not hit the
      // network at all.
      const key = dashboardKey(requestWindow);
      const cached = readDashboard(key);
      if (cached) {
        activeLoadRef.current = null;
        setData(cached);
        setLoading(false);
        return;
      }
      try {
        const payload = await intelligenceApi.dashboard({
          lang,
          filters,
          start: (swapped ? end : start) || undefined,
          end: (swapped ? start : end) || undefined,
          signal: controller.signal,
        });
        if (controller.signal.aborted || sequence !== loadSequenceRef.current) return;
        writeDashboard(key, payload);
        setData(payload);
      } catch (err) {
        if (
          controller.signal.aborted
          || sequence !== loadSequenceRef.current
          || err?.name === 'AbortError'
        ) return;
        setError(err.message || 'error');
      } finally {
        if (sequence === loadSequenceRef.current && !controller.signal.aborted) {
          activeLoadRef.current = null;
          setLoading(false);
        }
      }
    },
    [lang, filters, startDate, endDate]
  );

  useEffect(() => {
    const controller = new AbortController();
    const frame = window.requestAnimationFrame(() => {
      if (!controller.signal.aborted) load(controller);
    });
    return () => {
      window.cancelAnimationFrame(frame);
      controller.abort();
      if (activeLoadRef.current === controller) activeLoadRef.current = null;
    };
  }, [load]);

  // Measure click → painted chart. The sample is taken on the frame after the
  // new payload is committed, so it includes React's render and the browser's
  // paint rather than just the network round trip.
  useEffect(() => {
    const startedAt = interactionRef.current;
    if (!startedAt || !data) return undefined;
    const frame = window.requestAnimationFrame(() => {
      interactionRef.current = 0;
      const now = typeof performance !== 'undefined' ? performance.now() : Date.now();
      recordInteraction({
        kind: 'filter-change',
        ms: Math.round(now - startedAt),
        cache: data?.performance?.cache || 'unknown',
        status: data?.status,
        at: Date.now(),
      });
    });
    return () => window.cancelAnimationFrame(frame);
  }, [data]);

  useEffect(() => () => {
    activeDrillRef.current?.abort();
  }, []);

  const closeDrill = useCallback(() => {
    activeDrillRef.current?.abort();
    activeDrillRef.current = null;
    drillSequenceRef.current += 1;
    setDrill(null);
    setDrillLoading(false);
  }, []);

  useEffect(() => {
    if (!drill || drill.status === 'loading' || !Number.isFinite(drill._interaction_started_at)) return undefined;
    const frame = window.requestAnimationFrame(() => {
      const now = nowMs();
      const sample = {
        kind: 'drilldown-click',
        ms: Math.max(0, Math.round(now - drill._interaction_started_at)),
        server_ms: Number.isFinite(drill.provenance?.executed_ms) ? drill.provenance.executed_ms : null,
        status: drill.status,
        at: Date.now(),
      };
      recordInteraction(sample);
      setInteractionSamples((samples) => [...samples, sample].slice(-200));
    });
    return () => window.cancelAnimationFrame(frame);
  }, [drill]);

  // Dialog: Escape closes, focus moves to the close control, and the page
  // behind the scrim does not scroll.
  useEffect(() => {
    if (!drill) return undefined;
    const onKeyDown = (event) => {
      if (event.key === 'Escape') closeDrill();
    };
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    window.addEventListener('keydown', onKeyDown);
    const focusTimer = window.setTimeout(() => closeRef.current?.focus(), 20);
    return () => {
      window.clearTimeout(focusTimer);
      window.removeEventListener('keydown', onKeyDown);
      document.body.style.overflow = previousOverflow;
    };
  }, [drill, closeDrill]);

  const toggleFilter = (field, value) => {
    if (value === null || value === undefined || value === '') return;
    interactionRef.current = nowMs();
    setFilters((current) => {
      const exists = current.some((f) => f.field === field && f.value === value);
      if (exists) return current.filter((f) => !(f.field === field && f.value === value));
      return [...current.filter((f) => f.field !== field), { field, value }];
    });
  };

  const openDrill = async (metricId, dimension = null, value = null) => {
    activeDrillRef.current?.abort();
    const controller = new AbortController();
    activeDrillRef.current = controller;
    const sequence = ++drillSequenceRef.current;
    const startedAt = nowMs();
    const selectedStart = startDate || '';
    const selectedEnd = endDate || '';
    const swapped = selectedStart && selectedEnd && selectedStart > selectedEnd;
    const selection = {
      metric: metricId,
      dimension,
      value,
      filters: [...filters],
      start: (swapped ? selectedEnd : selectedStart) || '',
      end: (swapped ? selectedStart : selectedEnd) || '',
    };
    setDrill({ ...selection, status: 'loading', rows: [], metrics: {}, _interaction_started_at: startedAt });
    setDrillLoading(true);
    try {
      const payload = await intelligenceApi.drilldown({
        metric: metricId,
        dimension: dimension || undefined,
        value: value ?? undefined,
        filters,
        start: selection.start || undefined,
        end: selection.end || undefined,
        limit: 25,
        lang,
        signal: controller.signal,
      });
      if (controller.signal.aborted || sequence !== drillSequenceRef.current) return;
      setDrill({
        ...payload,
        ...selection,
        _interaction_started_at: startedAt,
        _client_round_trip_ms: Math.max(0, Math.round(nowMs() - startedAt)),
      });
    } catch (err) {
      if (controller.signal.aborted || sequence !== drillSequenceRef.current || err?.name === 'AbortError') return;
      setDrill({
        ...selection,
        status: 'SOURCE_UNAVAILABLE',
        rows: [],
        message: err.message,
        _interaction_started_at: startedAt,
        _client_round_trip_ms: Math.max(0, Math.round(nowMs() - startedAt)),
      });
    } finally {
      if (sequence === drillSequenceRef.current && !controller.signal.aborted) {
        activeDrillRef.current = null;
        setDrillLoading(false);
      }
    }
  };

  const interactionSummary = useMemo(
    () => summarizeInteractions(interactionSamples, 'drilldown-click'),
    [interactionSamples],
  );
  const drillColumns = [...new Set((drill?.rows || []).flatMap((row) => Object.keys(row || {})))];

  const snapshotLine = useMemo(() => {
    const snapshot = data?.snapshot;
    if (!snapshot || !snapshot.snapshot_id) return null;
    const parts = [`${t.snapshot} #${snapshot.snapshot_id}`];
    if (snapshot.published_at) parts.push(`${t.published}: ${formatStamp(snapshot.published_at)}`);
    return parts.join(' · ');
  }, [data, t]);

  if (loading && !data) {
    return (
      <div className="intel-dashboard">
        <div className="intel-surface intel-surface--pad">
          <div className="flex items-center gap-3">
            <DotsBot state="processing" lang={lang} />
          </div>
          <div className="intel-skeleton-stack mt-3" aria-hidden="true">
            <span className="intel-skeleton" style={{ width: '42%' }} />
            <span className="intel-skeleton" style={{ width: '68%' }} />
          </div>
        </div>
        <div className="intel-kpi-row" aria-hidden="true">
          {Array.from({ length: 5 }).map((_, index) => (
            <div key={index} className="intel-surface" style={{ minHeight: '8.25rem', padding: '0.85rem' }}>
              <span className="intel-skeleton" style={{ width: '38%', height: '2rem', borderRadius: '0.7rem' }} />
              <span className="intel-skeleton" style={{ width: '70%', marginTop: '0.7rem' }} />
              <span className="intel-skeleton" style={{ width: '45%', marginTop: '0.45rem' }} />
            </div>
          ))}
        </div>
        <p className="sr-only" role="status">{t.loading}</p>
      </div>
    );
  }

  if (error && !data) {
    return (
      <div className="intel-dashboard">
        <div className="intel-surface intel-surface--pad">
          <div className="intel-empty" role="alert">
            <span className="intel-empty__mark" style={{ color: 'var(--accent)', background: 'var(--danger-soft)' }}>
              <IconAlert />
            </span>
            <div className="intel-empty__title">{lang === 'en' ? 'Could not load the metrics' : 'تعذّر تحميل المؤشرات'}</div>
            <p className="intel-empty__copy">{error}</p>
            <button type="button" className="btn btn-ghost" onClick={() => load()}>
              <IconRefresh />
              {t.retry}
            </button>
          </div>
        </div>
      </div>
    );
  }

  const status = data?.status || 'SUCCESS';
  const statusTone = STATUS_TONE[status] || 'info';
  const statusLabel = STATUS_LABEL[status]?.[lang === 'en' ? 'en' : 'ar'] || status;
  const kpis = data?.kpis || [];
  // Copy, then order for display. Values, labels and ids stay exactly as the
  // published snapshot returned them.
  const orderedKpis = [...kpis].sort((a, b) => displayRank(a.id) - displayRank(b.id));
  const charts = data?.charts || [];
  const unavailable = status === 'SOURCE_UNAVAILABLE';
  const drillKpi = drill ? kpis.find((kpi) => kpi.id === drill.metric) : null;

  return (
    <div className="intel-dashboard">
      {/* ── Snapshot band ───────────────────────────────────────────────── */}
      <div className="intel-band">
        <div className="intel-band__main">
          <span className={`intel-pill intel-pill--${statusTone}`}>
            <span className="intel-dot-live" aria-hidden="true" style={{ background: 'currentColor', boxShadow: 'none' }} />
            {statusLabel}
          </span>
          <div className="intel-band__facts">
            {snapshotLine ? <span>{snapshotLine}</span> : <span>{t.unavailable}</span>}
            {data?.engine?.degraded && (
              <span className="intel-pill intel-pill--neutral" title={data?.engine?.reason || ''}>
                {t.local}
              </span>
            )}
            <span className="inline-flex items-center gap-1.5">
              <IconShield />
              {t.verified}
            </span>
          </div>
        </div>

        <div className="intel-band__actions">
          <div className="intel-dates" role="group" aria-label={t.dateRange}>
            <div className="intel-field intel-field--date">
              <label htmlFor="intel-date-from">{t.dateFrom}</label>
              <SegDateField
                id="intel-date-from"
                className="field intel-date"
                value={startDate}
                max={endDate || undefined}
                onChange={(event) => {
                  const value = event.target.value;
                  // يبقى المدى مرتبًا: لو تجاوز «من» حد «إلى» نتبادل القيمتين
                  if (value && endDate && value > endDate) {
                    setStartDate(endDate);
                    setEndDate(value);
                  } else {
                    setStartDate(value);
                  }
                }}
              />
            </div>
            <span className="intel-dates__dash" aria-hidden="true">—</span>
            <div className="intel-field intel-field--date">
              <label htmlFor="intel-date-to">{t.dateTo}</label>
              <SegDateField
                id="intel-date-to"
                className="field intel-date"
                value={endDate}
                onChange={(event) => {
                  const value = event.target.value;
                  // يبقى المدى مرتبًا: لو سبق «إلى» حد «من» نتبادل القيمتين
                  if (value && startDate && value < startDate) {
                    setEndDate(startDate);
                    setStartDate(value);
                  } else {
                    setEndDate(value);
                  }
                }}
              />
            </div>
            {(startDate || endDate) ? (
              <button
                type="button"
                className="intel-dates__clear"
                onClick={() => { setStartDate(''); setEndDate(''); }}
              >
                {t.clearDates}
              </button>
            ) : null}
          </div>
          {typeof onEnterBot === 'function' && (
            <button type="button" className="btn btn-primary" onClick={onEnterBot}>
              <IconSpark />
              {t.compose}
            </button>
          )}
        </div>

        {unavailable && (
          <div className="intel-banner intel-banner--danger" style={{ flexBasis: '100%' }} role="alert">
            <IconAlert />
            <span>{data?.message || t.unavailable}</span>
          </div>
        )}
        {status === 'STALE_DATA' && (
          <div className="intel-banner intel-banner--warn" style={{ flexBasis: '100%' }} role="status">
            <IconClock />
            <span>{data?.message || t.stale}</span>
          </div>
        )}

        {filters.length > 0 && (
          <div className="intel-filters" style={{ flexBasis: '100%' }}>
            <span className="intel-section__meta" style={{ fontWeight: 800 }}>{t.filters}:</span>
            <AnimatePresence initial={false} mode="popLayout">
              {filters.map((filter) => (
                <motion.span
                  key={`${filter.field}:${filter.value}`}
                  layout
                  initial={{ opacity: 0, scale: 0.9 }}
                  animate={{ opacity: 1, scale: 1 }}
                  exit={{ opacity: 0, scale: 0.9 }}
                  transition={SPRING}
                  className="intel-chip"
                >
                  {filter.value}
                  <button
                    type="button"
                    className="intel-chip__remove"
                    aria-label={`${t.reset} ${filter.value}`}
                    onClick={() => toggleFilter(filter.field, filter.value)}
                  >
                    <IconClose />
                  </button>
                </motion.span>
              ))}
            </AnimatePresence>
            <button type="button" className="btn btn-ghost" style={{ height: '1.9rem', padding: '0 0.7rem' }} onClick={() => setFilters([])}>
              {t.reset}
            </button>
          </div>
        )}
      </div>

      {/* ── KPIs ────────────────────────────────────────────────────────── */}
      <section aria-labelledby="intel-kpi-heading">
        <div className="intel-section">
          <h3 className="intel-section__title" id="intel-kpi-heading">{t.kpis}</h3>
          <span className="intel-section__meta">{t.orderHint}</span>
        </div>
        <div className="intel-kpi-row">
          {orderedKpis.map((kpi, index) => {
            const meta = KPI_META[kpi.id] || { icon: IconSpark, tone: 'var(--accent)' };
            const Icon = meta.icon;
            const applied = Array.isArray(kpi.applied_filters) ? kpi.applied_filters : [];
            return (
              <motion.button
                key={kpi.id}
                type="button"
                className="intel-kpi"
                style={{ '--tone': meta.tone }}
                onClick={() => openDrill(kpi.id)}
                aria-label={`${kpi.label}: ${formatNumber(kpi.value)} — ${t.records}`}
                initial={RISE.hidden}
                animate={RISE.show}
                transition={{ ...SPRING_SOFT, delay: index * 0.045 }}
                whileHover={{ y: -3 }}
                whileTap={{ scale: 0.995 }}
              >
                <span className="intel-kpi__top">
                  <span className="intel-kpi__badge" aria-hidden="true">
                    <Icon />
                  </span>
                </span>
                <span className="intel-kpi__label">{kpi.label}</span>
                <span className="intel-kpi__value">
                  <AnimatedNumber value={Number(kpi.value) || 0} />
                </span>
                <span className="intel-kpi__hint">
                  {applied.length
                    ? `${t.scope}: ${applied.map((entry) => humanizeFilter(entry, t.dims)).join('، ')}`
                    : t.drillCta}
                </span>
              </motion.button>
            );
          })}
        </div>
        <p className="intel-section__meta mt-1.5">{t.serviceNote}</p>
      </section>

      {/* ── Charts ──────────────────────────────────────────────────────── */}
      <section aria-labelledby="intel-chart-heading">
        <div className="intel-section">
          <h3 className="intel-section__title" id="intel-chart-heading">{t.charts}</h3>
          <span className="intel-section__meta">{t.openFilters}</span>
        </div>
        <div className="intel-charts">
          {charts.map((chart, chartIndex) => (
            <ChartCard
              key={chart.id}
              chart={chart}
              index={chartIndex}
              t={t}
              activeValue={filters.find((filter) => filter.field === chart.dimension)?.value}
              onDrill={openDrill}
            />
          ))}
        </div>
        {interactionSummary.count > 0 && (
          <p className="intel-interaction-timing" role="status">
            {t.interactionTimings}: {t.p50} <strong>{interactionSummary.p50} ms</strong> · {t.p95}{' '}
            <strong>{interactionSummary.p95} ms</strong> · {interactionSummary.count} {t.timingSamples}
          </p>
        )}
      </section>

      {/* ── Drill-down dialog ───────────────────────────────────────────── */}
      <AnimatePresence>
        {drill && (
          <motion.div
            className="intel-overlay"
            variants={SCRIM}
            initial="initial"
            animate="animate"
            exit="exit"
            onClick={closeDrill}
            role="presentation"
          >
            <motion.div
              className="intel-dialog"
              variants={MODAL_ENTER}
              initial="initial"
              animate="animate"
              exit="exit"
              role="dialog"
              aria-modal="true"
              aria-labelledby="intel-drill-title"
              onClick={(event) => event.stopPropagation()}
            >
              <div className="intel-dialog__head">
                <div className="min-w-0">
                  <div className="intel-dialog__title" id="intel-drill-title">
                    {t.records}
                  </div>
                  <div className="intel-dialog__meta">
                    {drillKpi?.label || drill.metric}
                    {drill.dimension && drill.value !== null && drill.value !== undefined && (
                      <> · {t.dims[drill.dimension] || drill.dimension}: {drill.value}</>
                    )}
                    {drill.metrics?.records_total !== undefined && (
                      <> · {formatNumber(drill.metrics.records_total)} {t.recordsOf}</>
                    )}
                    {Array.isArray(drill.filters) && drill.filters.length > 0 && (
                      <> · {drill.filters.map((filter) => filter.value).join('، ')}</>
                    )}
                    {(drill.start || drill.end) && <> · {drill.start || '…'} — {drill.end || '…'}</>}
                  </div>
                </div>
                {!drillLoading && drill.dimension && drill.value !== null && drill.value !== undefined && (
                  <button
                    type="button"
                    className="btn btn-ghost"
                    onClick={() => {
                      toggleFilter(drill.dimension, drill.value);
                      closeDrill();
                    }}
                  >
                    {t.applyFilter}
                  </button>
                )}
                {drillLoading && (
                  <button type="button" className="btn btn-ghost" onClick={closeDrill}>
                    {t.cancel}
                  </button>
                )}
                <button
                  ref={closeRef}
                  type="button"
                  className="icon-btn"
                  onClick={closeDrill}
                  aria-label={t.close}
                  title={t.close}
                >
                  <IconClose />
                </button>
              </div>

              <div className="intel-dialog__body">
                {!drillLoading && (Number.isFinite(drill._client_round_trip_ms) || Number.isFinite(drill.provenance?.executed_ms)) && (
                  <div className="intel-drill-timing" aria-label={t.interactionTimings}>
                    {Number.isFinite(drill._client_round_trip_ms) && (
                      <span>{t.clientTime}: <strong>{drill._client_round_trip_ms} ms</strong></span>
                    )}
                    {Number.isFinite(drill.provenance?.executed_ms) && (
                      <span>{t.serverTime}: <strong>{drill.provenance.executed_ms} ms</strong></span>
                    )}
                  </div>
                )}
                {drillLoading && (
                  <div className="intel-skeleton-stack" role="status" aria-label={t.loadingRecords}>
                    {Array.from({ length: 5 }).map((_, index) => (
                      <span key={index} className="intel-skeleton" style={{ width: `${88 - index * 9}%` }} />
                    ))}
                  </div>
                )}

                {!drillLoading && Array.isArray(drill.rows) && drill.rows.length > 0 && (
                  <div className="intel-table-wrap">
                    <table className="intel-table">
                      <thead>
                        <tr>
                          {drillColumns.map((key) => (
                            <th key={key} scope="col">{t.dims[key] || key}</th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {drill.rows.map((row, index) => (
                          <tr key={index}>
                            {drillColumns.map((key) => (
                              <td key={key}>
                                {row[key] === null || row[key] === undefined ? '—' : String(row[key])}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}

                {!drillLoading && (!drill.rows || drill.rows.length === 0) && (
                  <div className="intel-empty">
                    <span className="intel-empty__mark"><IconTable /></span>
                    <p className="intel-empty__copy">{drill.message || t.noData}</p>
                  </div>
                )}
              </div>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
