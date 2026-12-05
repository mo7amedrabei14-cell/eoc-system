import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import './askstudio.css';
import intelligenceApi from './api';
import VoiceRecorder, {
  formatDuration,
  recorderErrorCode,
  MAX_RECORDING_MS,
} from './voiceRecorder';
import {
  fmtNumber,
  groupSeries,
  metricKeysOf,
  saveCsv,
  toCsv,
  toTsv,
} from './resultPresentation';
import {
  getSpeechLanguage,
  shouldSpeakResponse,
  waitForFemaleVoice,
} from './voiceResponse';
import { EASE_OUT, SPRING_SOFT } from '../motion/tokens';

const CONSENT_KEY = 'eoc_intel_voice_consent';

const COPY = {
  ar: {
    dir: 'rtl',
    eyebrow: 'مركز الذكاء التحليلي',
    title: 'اسأل بياناتك',
    lead: 'تحليل تشغيلي محسوب من النسخة المنشورة — أعداد، تقسيمات، ترتيب ومقارنات، دون أي رقم مُخمّن.',
    composer: 'اكتب سؤالك التحليلي…',
    followUp: 'أضف تعديلًا على التحليل الحالي…',
    send: 'تحليل',
    suggestionsTitle: 'جرّب سؤالًا',
    suggestions: [
      'عدد المهام خلال آخر 30 يومًا',
      'عدد المهام حسب الفرع',
      'أعلى 5 فروع من حيث عدد المهام',
      'إجمالي أعداد الخدمات حسب التصنيف',
    ],
    capabilitiesTitle: 'ما يمكن تحليله',
    capabilities: [
      ['العدّ والتجميع', 'مجاميع، متوسطات، حد أدنى وأعلى، ونسب.'],
      ['التقسيم والترتيب', 'حسب الفرع أو التصنيف أو أي حقل معتمد.'],
      ['الفترات والمقارنة', 'شهر، ربع، سنة، ومقارنة بالفترة السابقة.'],
    ],
    history: 'المحادثات',
    newChat: 'محادثة جديدة',
    search: 'ابحث في عناوين المحادثات',
    noHistory: 'لا توجد محادثات محفوظة بعد.',
    noMatch: 'لا نتائج مطابقة.',
    loadingHistory: 'جارٍ تحميل المحادثات…',
    you: 'أنت',
    analysis: 'التحليل',
    thinking: 'جارٍ فهم الطلب…',
    planning: 'بناء خطة التحليل…',
    validating: 'التحقق من الحقول المعتمدة…',
    executing: 'تنفيذ التحليل على البيانات…',
    recording: 'جارٍ التسجيل',
    transcribing: 'جارٍ تحويل الصوت إلى نص…',
    review: 'راجع النص قبل الإرسال',
    mic: 'تسجيل سؤال صوتي',
    stop: 'إيقاف',
    cancel: 'إلغاء',
    sendVoice: 'تحويل إلى نص',
    consent: 'أوافق على إرسال هذا التسجيل إلى خدمة تحويل خارجية مرة واحدة.',
    consentNeeded: 'يلزم تأكيد الموافقة قبل إرسال التسجيل.',
    consentOff: 'لن يُرسل الصوت دون موافقتك.',
    retry: 'إعادة المحاولة',
    discard: 'حذف التسجيل',
    filters: 'الفلاتر',
    period: 'الفترة',
    total: 'الإجمالي',
    details: 'تفاصيل السجلات',
    open: 'عرض',
    records: 'سجلًا',
    noData: 'لا توجد سجلات مطابقة ضمن النطاق المحدد.',
    emptyAnswer: 'لم تُنفّذ أي نتيجة لهذا الطلب.',
    clarification: 'توضيح مطلوب',
    clarificationHint: 'اختر الحقل ثم اكتب القيمة — سيُحفظ الاختيار مع المحادثة.',
    dimension: 'الحقل',
    value: 'القيمة',
    submitClarification: 'تأكيد',
    unsupported: 'غير مدعوم',
    unsupportedHint: 'هذا الجزء خارج القدرات المعتمدة؛ لم تُنفّذ أي نتيجة.',
    source: 'المصدر',
    snapshot: 'النسخة',
    computed: 'زمن التنفيذ',
    warnings: 'ملاحظات',
    voiceReplies: 'الرد الصوتي',
    voiceOn: 'الرد الصوتي مُفعّل للأسئلة الصوتية',
    noFemaleVoice: 'لا يتوفر صوت أنثوي مناسب في هذا المتصفح؛ سيُعرض الرد نصيًا.',
    permission: 'لم يُسمح باستخدام الميكروفون.',
    noMic: 'لا يوجد ميكروفون متاح.',
    unsupportedMic: 'هذا المتصفح لا يدعم تسجيل الصوت.',
    emptyRecording: 'التسجيل فارغ — حاول مرة أخرى.',
    tooShort: 'التسجيل قصير جدًا.',
    voiceUnavailable: 'خدمة تحويل الصوت غير مُهيأة على الخادم. اكتب سؤالك.',
    voiceFailed: 'تعذّر تحويل التسجيل. أعد المحاولة.',
    error: 'تعذّر إكمال الطلب.',
    offline: 'تعذّر الوصول إلى الخادم.',
    close: 'إغلاق',
    drill: 'سجلات هذه الفئة',
    loadingRows: 'جارٍ تحميل السجلات…',
    export: 'تصدير CSV',
    followUps: 'متابعة',
    presetFollowUps: ['قسمها حسب الفرع', 'أعلى 5 فروع', 'قارن بالسنة اللي فاتت'],
    clear: 'مسح',
    today: 'اليوم',
    scopeNote: 'الأرقام من نسخة البيانات المنشورة فقط.',
  },
  en: {
    dir: 'ltr',
    eyebrow: 'Intelligence Center',
    title: 'Ask your data',
    lead: 'Operational analysis computed from the published snapshot — counts, breakdowns, rankings and comparisons, with no invented figures.',
    composer: 'Write your analytical question…',
    followUp: 'Refine the current analysis…',
    send: 'Analyze',
    suggestionsTitle: 'Try a question',
    suggestions: [
      'How many tasks in the last 30 days?',
      'Task count by branch',
      'Top 5 branches by task count',
      'Total service quantities by category',
    ],
    capabilitiesTitle: 'What can be analyzed',
    capabilities: [
      ['Count and aggregate', 'Totals, averages, minimum, maximum and shares.'],
      ['Break down and rank', 'By branch, classification or any approved field.'],
      ['Periods and compare', 'Month, quarter, year, and previous-period comparison.'],
    ],
    history: 'Conversations',
    newChat: 'New conversation',
    search: 'Search conversation titles',
    noHistory: 'No saved conversations yet.',
    noMatch: 'No matching conversations.',
    loadingHistory: 'Loading conversations…',
    you: 'You',
    analysis: 'Analysis',
    thinking: 'Understanding the request…',
    planning: 'Building the analysis plan…',
    validating: 'Checking approved fields…',
    executing: 'Running the analysis…',
    recording: 'Recording',
    transcribing: 'Transcribing audio…',
    review: 'Review the text before sending',
    mic: 'Record a voice question',
    stop: 'Stop',
    cancel: 'Cancel',
    sendVoice: 'Transcribe',
    consent: 'I agree to send this recording to an external transcription service once.',
    consentNeeded: 'Confirm consent before sending the recording.',
    consentOff: 'Audio is never sent without your consent.',
    retry: 'Retry',
    discard: 'Discard recording',
    filters: 'Filters',
    period: 'Period',
    total: 'Total',
    details: 'Record details',
    open: 'Open',
    records: 'records',
    noData: 'No matching records in the selected scope.',
    emptyAnswer: 'No result was executed for this request.',
    clarification: 'Clarification needed',
    clarificationHint: 'Pick the field, then type the value — the choice is stored with the conversation.',
    dimension: 'Field',
    value: 'Value',
    submitClarification: 'Confirm',
    unsupported: 'Unsupported',
    unsupportedHint: 'This part is outside the approved capabilities; nothing was executed.',
    source: 'Source',
    snapshot: 'Snapshot',
    computed: 'Execution',
    warnings: 'Notes',
    voiceReplies: 'Spoken replies',
    voiceOn: 'Spoken replies are on for voice questions',
    noFemaleVoice: 'No suitable female voice in this browser; the reply stays textual.',
    permission: 'Microphone permission was denied.',
    noMic: 'No microphone is available.',
    unsupportedMic: 'This browser cannot record audio.',
    emptyRecording: 'The recording is empty — try again.',
    tooShort: 'The recording is too short.',
    voiceUnavailable: 'Speech-to-text is not configured on the server. Please type your question.',
    voiceFailed: 'The recording could not be transcribed. Try again.',
    error: 'The request could not be completed.',
    offline: 'The server could not be reached.',
    close: 'Close',
    drill: 'Records in this category',
    loadingRows: 'Loading records…',
    export: 'Export CSV',
    followUps: 'Continue',
    presetFollowUps: ['Break it down by branch', 'Top 5 branches', 'Compare with last year'],
    clear: 'Clear',
    today: 'Today',
    scopeNote: 'Figures come from the published data snapshot only.',
  },
};

const DIM_LABELS = {
  ar: {
    branch: 'الفرع',
    activity_classification: 'تصنيف النشاط',
    activity_category: 'تصنيف النشاط',
    activity_type: 'نوع النشاط',
    activity_detail: 'تفاصيل النشاط',
    activity_details: 'تفاصيل النشاط',
    category: 'التصنيف',
    service_category: 'التصنيف',
    event_type: 'نوع الحدث',
    task_date: 'التاريخ',
    date: 'التاريخ',
  },
  en: {
    branch: 'Branch',
    activity_classification: 'Activity classification',
    activity_category: 'Activity classification',
    activity_type: 'Activity type',
    activity_detail: 'Activity details',
    activity_details: 'Activity details',
    category: 'Category',
    service_category: 'Category',
    event_type: 'Event type',
    task_date: 'Date',
    date: 'Date',
  },
};

const METRIC_LABELS = {
  ar: {
    tasks_count: 'المهام',
    task_count: 'المهام',
    participants_total: 'المشاركون',
    participant_count: 'المشاركون',
    volunteers_total: 'المتطوعون',
    volunteer_count: 'المتطوعون',
    non_volunteers_total: 'غير المتطوعين',
    non_volunteer_count: 'غير المتطوعين',
    service_counts_total: 'أعداد الخدمات',
    service_totals: 'أعداد الخدمات',
    records_total: 'السجلات',
  },
  en: {
    tasks_count: 'Tasks',
    task_count: 'Tasks',
    participants_total: 'Participants',
    participant_count: 'Participants',
    volunteers_total: 'Volunteers',
    volunteer_count: 'Volunteers',
    non_volunteers_total: 'Non-volunteers',
    non_volunteer_count: 'Non-volunteers',
    service_counts_total: 'Service quantities',
    service_totals: 'Service quantities',
    records_total: 'Records',
  },
};

const STATUS_TONE = {
  SUCCESS: 'ok',
  STALE_DATA: 'warn',
  NO_DATA: 'muted',
  INSUFFICIENT_DATA: 'muted',
  AMBIGUOUS_REQUEST: 'info',
  UNSUPPORTED_METRIC: 'warn',
  DATA_CONFLICT: 'warn',
  SOURCE_UNAVAILABLE: 'danger',
  PROVIDER_UNAVAILABLE: 'danger',
  RATE_LIMITED: 'danger',
};

const ERROR_KEYS = {
  permission_denied: 'permission',
  no_microphone: 'noMic',
  unsupported: 'unsupportedMic',
  insecure_context: 'unsupportedMic',
  device_busy: 'noMic',
  too_short: 'tooShort',
  empty: 'emptyRecording',
  aborted: 'cancel',
};

function label(dimension, lang) {
  return DIM_LABELS[lang]?.[dimension] || DIM_LABELS.ar[dimension] || String(dimension || '');
}

function metricLabel(metric, lang) {
  return METRIC_LABELS[lang]?.[metric] || METRIC_LABELS.ar[metric] || String(metric || '');
}

function relativeStamp(value, lang) {
  if (!value) return '';
  const stamp = new Date(value);
  if (Number.isNaN(stamp.getTime())) return '';
  const diff = Date.now() - stamp.getTime();
  const minutes = Math.round(diff / 60000);
  if (minutes < 1) return lang === 'en' ? 'just now' : 'الآن';
  if (minutes < 60) return lang === 'en' ? `${minutes}m ago` : `قبل ${minutes} د`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return lang === 'en' ? `${hours}h ago` : `قبل ${hours} س`;
  const days = Math.round(hours / 24);
  return lang === 'en' ? `${days}d ago` : `قبل ${days} ي`;
}

function downloadCsv(name, rows) {
  try {
    const csv = toCsv(rows);
    if (!csv) return;
    saveCsv(csv, name);
    return;
  } catch {
    // Download is a convenience; never break the answer for it.
  }
}

function unusedDownloadCsv(name, rows) {
  try {
    const blob = new Blob(['\ufeff', toTsv(rows)], { type: 'text/csv;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = name;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  } catch {
    // Export is a convenience; a blocked download must not break the page.
  }
}

function Emblem() {
  return (
    <svg viewBox="0 0 48 48" role="img" aria-hidden="true" className="ask-emblem__svg">
      <defs>
        <linearGradient id="ask-emblem-grad" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#0f7a5a" />
          <stop offset="100%" stopColor="#0b4d40" />
        </linearGradient>
      </defs>
      <circle cx="24" cy="24" r="23" fill="url(#ask-emblem-grad)" />
      <path
        d="M23.4 10.5c-5.6 2.3-8.6 6.6-8.6 11.8 0 5.9 4 10.2 9.2 11.6v-6.1c-2.7-1.1-4.4-3.2-4.4-5.8 0-2.9 1.9-5.2 4.8-6.4v-5.1Z"
        fill="#fff"
        opacity="0.96"
      />
      <path
        d="M27.4 12.4v13.4l-2.6-1.9-2.6 1.9V12.4z"
        fill="#fff"
      />
      <path d="M20.6 28.2h6.8v2.6h-6.8z" fill="#fff" />
      <path d="M22.9 24.9h2.2v8.2h-2.2z" fill="#fff" />
    </svg>
  );
}

function StatusPill({ status, t }) {
  const tone = STATUS_TONE[status] || 'muted';
  const text = {
    SUCCESS: t.analysis,
    NO_DATA: t.noData,
    STALE_DATA: t.warnings,
    SOURCE_UNAVAILABLE: t.offline,
    PROVIDER_UNAVAILABLE: t.offline,
    RATE_LIMITED: t.error,
  }[status] || t.analysis;
  return <span className={`ask-pill ask-pill--${tone}`} data-status={status}>{text}</span>;
}

function useVoice() {
  const recorderRef = useRef(null);
  return recorderRef;
}

/* ─────────────────────────── result blocks ─────────────────────────── */

function MetricTiles({ values, lang }) {
  const entries = Object.entries(values || {}).filter(
    ([key, value]) => value !== null && value !== undefined && Number.isFinite(Number(value)) && key !== 'records_total'
  );
  if (!entries.length) return null;
  return (
    <div className="ask-metrics">
      {entries.map(([key, value], index) => (
        <motion.div
          key={key}
          className="ask-metric"
          initial={{ opacity: 0, y: 8 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ ...SPRING_SOFT, delay: 0.04 * index }}
        >
          <span className="ask-metric__value">{fmtNumber(value)}</span>
          <span className="ask-metric__label">{metricLabel(key, lang)}</span>
        </motion.div>
      ))}
    </div>
  );
}

function Ranking({ result, t, onDrill }) {
  const series = Array.isArray(result?.series) ? result.series : [];
  const metrics = metricKeysOf(result).filter((key) => key !== 'records_total');
  const metric = metrics[0];
  if (!series.length || !metric) return null;
  const groups = groupSeries(series);
  const grouped = groups.length > 1 || (groups[0]?.parents?.length || 0) > 0;

  return (
    <div className="ask-ranking">
      {groups.map((group) => {
        const max = Math.max(1, ...group.items.map((row) => Number(row[metric]) || 0));
        return (
          <div className="ask-rank-group" key={JSON.stringify(group.key)}>
            {grouped && group.label ? <div className="ask-rank-group__label">{group.label}</div> : null}
            {group.items.map((row) => {
              const value = Number(row[metric]) || 0;
              const ratio = Math.max(0.02, Math.min(1, value / max));
              return (
                <button
                  type="button"
                  className="ask-rank"
                  key={`${row.dimension}:${row[metric]}`}
                  onClick={() => onDrill?.(row, metric, result)}
                  title={`${row.dimension ?? ''} — ${fmtNumber(value)}`}
                >
                  <span className="ask-rank__name">{row.dimension ?? '—'}</span>
                  <span className="ask-rank__track" aria-hidden="true">
                    <motion.span
                      className="ask-rank__fill"
                      initial={{ scaleX: 0 }}
                      animate={{ scaleX: ratio }}
                      transition={{ duration: 0.5, ease: EASE_OUT }}
                    />
                  </span>
                  <span className="ask-rank__value">{fmtNumber(value)}</span>
                  <span className="ask-rank__open" aria-hidden="true">›</span>
                </button>
              );
            })}
          </div>
        );
      })}
      <p className="ask-hint">{t.details}</p>
    </div>
  );
}

function RowsTable({ rows, lang }) {
  if (!Array.isArray(rows) || !rows.length) return null;
  const columns = [...new Set(rows.flatMap((row) => Object.keys(row || {})))].slice(0, 8);
  return (
    <div className="ask-table-wrap">
      <table className="ask-table">
        <thead>
          <tr>
            {columns.map((key) => (
              <th key={key} scope="col">{label(key, lang)}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.slice(0, 25).map((row, index) => (
            <tr key={index}>
              {columns.map((key) => (
                <td key={key}>{row[key] === null || row[key] === undefined ? '—' : String(row[key])}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function PlanChips({ plan, lang, t }) {
  const filters = Array.isArray(plan?.filters) ? plan.filters : [];
  const start = plan?.date_range?.start;
  const end = plan?.date_range?.end;
  if (!filters.length && !start && !end) return null;
  return (
    <div className="ask-scope">
      {start || end ? (
        <span className="ask-chip">
          <b>{t.period}</b> {start || '…'} → {end || '…'}
        </span>
      ) : null}
      {filters.map((filter) => (
        <span className="ask-chip" key={`${filter.field}:${filter.op}:${String(filter.value)}`}>
          <b>{label(filter.field, lang)}</b>{' '}
          {filter.op === 'not_in' ? '≠' : filter.op === 'in' ? '∈' : '='}{' '}
          {Array.isArray(filter.value) ? filter.value.join('، ') : String(filter.value ?? '—')}
        </span>
      ))}
    </div>
  );
}

function AnalysisResult({ analysis, lang, t, onDrill, onExport }) {
  const result = analysis?.result || {};
  const plan = analysis?.plan || {};
  const status = result.status || 'SUCCESS';
  const rows = Array.isArray(result.rows) ? result.rows : [];
  const metrics = metricKeysOf(result);

  return (
    <section className="ask-result">
      <header className="ask-result__head">
        <StatusPill status={status} t={t} />
        <PlanChips plan={plan} lang={lang} t={t} />
      </header>

      {result.message && status !== 'SUCCESS' ? (
        <p className="ask-result__message">{result.message}</p>
      ) : null}

      <MetricTiles values={result.metrics} lang={lang} />

      <Ranking result={result} t={t} onDrill={onDrill} />
      <RowsTable rows={rows} lang={lang} />

      {!rows.length && !(result.series || []).length && !metrics.length ? (
        <p className="ask-result__empty">{t.emptyAnswer}</p>
      ) : null}

      {result.comparison?.deltas ? (
        <div className="ask-compare">
          {Object.entries(result.comparison.deltas).map(([key, delta]) => (
            <div className="ask-compare__row" key={key}>
              <span>{metricLabel(key, lang)}</span>
              <span>{fmtNumber(delta.current)}</span>
              <span className={delta.absolute >= 0 ? 'is-up' : 'is-down'}>
                {delta.absolute >= 0 ? '+' : ''}{fmtNumber(delta.absolute)}
                {delta.percent !== null && delta.percent !== undefined ? ` · ${fmtNumber(delta.percent)}%` : ''}
              </span>
            </div>
          ))}
        </div>
      ) : null}

      {Array.isArray(result.warnings) && result.warnings.length ? (
        <ul className="ask-warnings">
          {result.warnings.map((warning, index) => <li key={index}>{warning}</li>)}
        </ul>
      ) : null}

      <footer className="ask-result__foot">
        {result.provenance?.snapshot_id ? (
          <span>{t.snapshot}: <code>{String(result.provenance.snapshot_id).slice(0, 12)}</code></span>
        ) : null}
        {Number.isFinite(result.provenance?.executed_ms) ? (
          <span>{t.computed}: {result.provenance.executed_ms} ms</span>
        ) : null}
        {rows.length ? (
          <button type="button" className="ask-link" onClick={() => onExport(rows)}>
            {t.export}
          </button>
        ) : null}
      </footer>
    </section>
  );
}

function ClarificationCard({ details, lang, t, onSubmit, disabled }) {
  const clarification = details?.[0];
  const [dimension, setDimension] = useState(
    clarification?.selected_dimension || clarification?.available_dimensions?.[0] || ''
  );
  const [value, setValue] = useState('');

  if (!clarification) return null;
  const candidates = clarification.available_dimensions?.length
    ? clarification.available_dimensions
    : [dimension].filter(Boolean);

  const submit = () => {
    const text = String(value || '').trim();
    if (!text || !dimension) return;
    onSubmit(`${label(dimension, lang)}: ${text}`);
  };

  return (
    <div className="ask-clarify">
      <div className="ask-clarify__eyebrow">{t.clarification}</div>
      <p className="ask-clarify__question">{clarification.question}</p>
      <p className="ask-clarify__hint">{t.clarificationHint}</p>
      {candidates.length > 1 ? (
        <div className="ask-clarify__dims" role="group" aria-label={t.dimension}>
          {candidates.map((candidate) => (
            <button
              key={candidate}
              type="button"
              className={`ask-chip ask-chip--button ${dimension === candidate ? 'is-active' : ''}`}
              aria-pressed={dimension === candidate}
              onClick={() => setDimension(candidate)}
            >
              {label(candidate, lang)}
            </button>
          ))}
        </div>
      ) : (
        <div className="ask-clarify__selected">
          <b>{t.dimension}:</b> {label(dimension, lang)}
        </div>
      )}
      <div className="ask-clarify__row">
        <input
          className="ask-input"
          value={value}
          onChange={(event) => setValue(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter') {
              event.preventDefault();
              submit();
            }
          }}
          placeholder={t.value}
          aria-label={t.value}
          dir="auto"
          disabled={disabled}
        />
        <button type="button" className="ask-btn ask-btn--primary" onClick={submit} disabled={disabled || !value.trim()}>
          {t.submitClarification}
        </button>
      </div>
    </div>
  );
}

/* ─────────────────────────── conversation rail ─────────────────────────── */

function ConversationRail({ items, activeId, loadingId, loading, search, onSearch, onSelect, onNew, t, open, onClose }) {
  const filtered = useMemo(() => {
    const query = String(search || '').trim().toLowerCase();
    if (!query) return items;
    return items.filter((item) => String(item.title || '').toLowerCase().includes(query));
  }, [items, search]);

  return (
    <aside className={`ask-rail ${open ? 'is-open' : ''}`} aria-label={t.history}>
      <div className="ask-rail__head">
        <span className="ask-rail__title">{t.history}</span>
        <button type="button" className="ask-btn ask-btn--ghost ask-rail__new" onClick={onNew}>
          <span aria-hidden="true">＋</span> {t.newChat}
        </button>
      </div>
      <label className="ask-rail__search">
        <span className="ask-visually-hidden">{t.search}</span>
        <input
          type="search"
          value={search}
          onChange={(event) => onSearch(event.target.value)}
          placeholder={t.search}
          dir="auto"
        />
      </label>
      <div className="ask-rail__list">
        {loading ? <p className="ask-rail__note">{t.loadingHistory}</p> : null}
        {!loading && items.length === 0 ? <p className="ask-rail__note">{t.noHistory}</p> : null}
        {!loading && items.length > 0 && filtered.length === 0 ? (
          <p className="ask-rail__note">{t.noMatch}</p>
        ) : null}
        {filtered.map((item) => (
          <button
            key={item.conversation_id}
            type="button"
            className={`ask-rail__item ${item.conversation_id === activeId ? 'is-active' : ''}`}
            onClick={() => onSelect(item.conversation_id)}
            aria-current={item.conversation_id === activeId ? 'true' : undefined}
          >
            <span className="ask-rail__item-title">{item.title || t.newChat}</span>
            <span className="ask-rail__item-meta">
              {loadingId === item.conversation_id ? '…' : relativeStamp(item.updated_at || item.created_at, t.lang)}
            </span>
          </button>
        ))}
      </div>
      <button type="button" className="ask-rail__close" onClick={onClose} aria-label={t.close}>×</button>
    </aside>
  );
}

/* ─────────────────────────── main page ─────────────────────────── */

export default function AskStudio({ lang = 'ar', active = true, onBack }) {
  const reduceMotion = useReducedMotion();
  const t = useMemo(
    () => ({ ...COPY[lang === 'en' ? 'en' : 'ar'], lang }),
    [lang]
  );
  const dir = t.dir;

  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState('');
  const [phase, setPhase] = useState('idle');
  const [progress, setProgress] = useState(null);
  const [notice, setNotice] = useState('');
  const [conversationId, setConversationId] = useState(null);
  const [conversations, setConversations] = useState([]);
  const [listLoading, setListLoading] = useState(false);
  const [loadingConversation, setLoadingConversation] = useState('');
  const [railOpen, setRailOpen] = useState(false);
  const [search, setSearch] = useState('');
  const [drill, setDrill] = useState(null);
  const [voiceCapability, setVoiceCapability] = useState(null);
  const [pendingAudio, setPendingAudio] = useState(null);
  const [consent, setConsent] = useState(() => {
    try {
      return localStorage.getItem(CONSENT_KEY) === 'true';
    } catch {
      return false;
    }
  });
  const [recordingMs, setRecordingMs] = useState(0);
  const [level, setLevel] = useState(0);
  const [muted, setMuted] = useState(true);
  const [voiceReady, setVoiceReady] = useState(false);

  const recorderRef = useVoice();
  const blobRef = useRef(null);
  const inFlight = useRef(false);
  const scrollRef = useRef(null);
  const inputRef = useRef(null);
  const recordTimer = useRef(null);
  const levelTimer = useRef(null);
  const drillRef = useRef(null);
  const drillSeq = useRef(0);
  const conversationRef = useRef(null);
  const draftRef = useRef(new Map());

  const hasThread = messages.length > 0;
  const isProcessing = phase === 'processing';
  const isRecording = phase === 'recording';
  const isTranscribing = phase === 'transcribing';
  const voiceAvailable = Boolean(voiceCapability?.available);
  const requiresConsent = Boolean(voiceCapability?.requires_external_consent);

  useEffect(() => {
    conversationRef.current = conversationId;
  }, [conversationId]);

  useEffect(() => {
    if (!active) return undefined;
    let alive = true;
    intelligenceApi
      .voiceStatus()
      .then((status) => alive && setVoiceCapability(status))
      .catch(() => alive && setVoiceCapability({ available: false }));
    return () => {
      alive = false;
    };
  }, [active]);

  const refreshConversations = useCallback(async () => {
    setListLoading(true);
    try {
      const data = await intelligenceApi.conversations();
      setConversations(Array.isArray(data?.conversations) ? data.conversations : []);
    } catch {
      // History is secondary; a failed list never blocks asking.
    } finally {
      setListLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!active) return;
    refreshConversations();
  }, [active, refreshConversations]);

  const scrollToEnd = useCallback((behavior = 'smooth') => {
    const node = scrollRef.current;
    if (!node) return;
    node.scrollTo({ top: node.scrollHeight, behavior: reduceMotion ? 'auto' : behavior });
  }, [reduceMotion]);

  useEffect(() => {
    if (!hasThread) return;
    scrollToEnd('smooth');
  }, [messages.length, phase, hasThread, scrollToEnd]);

  useEffect(() => {
    const field = inputRef.current;
    if (!field) return;
    field.style.height = 'auto';
    field.style.height = `${Math.min(field.scrollHeight, 180)}px`;
  }, [input]);

  const stopSpeech = useCallback(() => {
    try {
      window.speechSynthesis?.cancel();
    } catch {
      // Nothing playing.
    }
    setPhase((current) => (current === 'speaking' ? 'idle' : current));
  }, []);

  const speak = useCallback(async (text) => {
    if (!text || !('speechSynthesis' in window)) return;
    const speechLanguage = getSpeechLanguage(text, lang);
    let voice;
    try {
      voice = await waitForFemaleVoice(window.speechSynthesis, speechLanguage);
    } catch {
      voice = null;
    }
    if (!voice) {
      setNotice(t.noFemaleVoice);
      return;
    }
    try {
      const utterance = new SpeechSynthesisUtterance(text);
      utterance.voice = voice;
      utterance.lang = speechLanguage === 'en' ? 'en-US' : 'ar-EG';
      utterance.rate = speechLanguage === 'en' ? 1 : 0.96;
      utterance.onend = () => setPhase((current) => (current === 'speaking' ? 'idle' : current));
      setPhase('speaking');
      window.speechSynthesis.speak(utterance);
    } catch {
      setNotice(t.noFemaleVoice);
    }
  }, [lang, t.noFemaleVoice]);

  const send = useCallback(async (question, inputMethod = 'text') => {
    const text = String(question ?? input).trim();
    if (!text || inFlight.current) return;
    const spokenReply = shouldSpeakResponse(inputMethod);
    inFlight.current = true;
    stopSpeech();
    setNotice('');
    setDrill(null);
    setInput('');
    setProgress({ stage: 'accepted' });
    setPhase('processing');
    setMessages((current) => [...current, { role: 'user', content: text, inputMethod }]);

    try {
      const payload = await intelligenceApi.askStream(
        { question: text, conversation_id: conversationRef.current, lang },
        (event) => setProgress(event)
      );
      const nextId = payload?.conversation_id || conversationRef.current;
      conversationRef.current = nextId;
      setConversationId(nextId);
      const answer = payload?.answer || {};
      setMessages((current) => [
        ...current,
        { role: 'bot', answer, content: answer.message || '', spoken: false },
      ]);
      setProgress(null);
      setPhase('idle');
      refreshConversations();
      if (spokenReply && answer.message) speak(answer.message);
    } catch (error) {
      setProgress(null);
      setPhase('error');
      setNotice(error?.message || t.offline);
      setMessages((current) => [
        ...current,
        {
          role: 'bot',
          answer: { status: 'SOURCE_UNAVAILABLE', message: error?.message || t.offline, metrics: {} },
          content: error?.message || t.offline,
        },
      ]);
    } finally {
      inFlight.current = false;
      window.requestAnimationFrame(() => inputRef.current?.focus());
    }
  }, [input, lang, refreshConversations, speak, stopSpeech, t.offline]);

  const sendRef = useRef(send);
  sendRef.current = send;

  const clearTimers = () => {
    window.clearInterval(recordTimer.current);
    window.clearInterval(levelTimer.current);
    recordTimer.current = null;
    levelTimer.current = null;
  };

  const startRecording = useCallback(async () => {
    if (inFlight.current || isRecording) return;
    setNotice('');
    setPendingAudio(null);
    stopSpeech();
    const recorder = new VoiceRecorder();
    recorderRef.current = recorder;
    try {
      await recorder.start();
    } catch (error) {
      recorderRef.current = null;
      setPhase('idle');
      setNotice(t[ERROR_KEYS[recorderErrorCode(error)] || 'voiceFailed']);
      return;
    }
    setPhase('recording');
    setRecordingMs(0);
    const startedAt = Date.now();
    recordTimer.current = window.setInterval(() => {
      const elapsed = Date.now() - startedAt;
      setRecordingMs(elapsed);
      if (elapsed >= MAX_RECORDING_MS) {
        // Stop at the hard limit instead of silently dropping the device.
        stopRef.current?.();
      }
    }, 200);
    levelTimer.current = window.setInterval(() => {
      const next = recorder.level();
      if (next !== null) setLevel(next);
    }, 120);
  }, [isRecording, recorderRef, stopSpeech, t]);

  const stopRef = useRef(null);

  const cancelRecording = useCallback(() => {
    clearTimers();
    recorderRef.current?.cancel();
    recorderRef.current = null;
    blobRef.current = null;
    setPendingAudio(null);
    setRecordingMs(0);
    setLevel(0);
    setPhase('idle');
  }, [recorderRef]);

  const stopRecording = useCallback(async () => {
    const recorder = recorderRef.current;
    if (!recorder) return;
    clearTimers();
    setPhase('idle');
    try {
      const outcome = await recorder.stop();
      recorderRef.current = null;
      const blob = outcome?.blob;
      if (!blob) return;
      blobRef.current = blob;
      setPendingAudio({ size: blob.size, type: blob.type });
    } catch (error) {
      recorderRef.current = null;
      setNotice(t[ERROR_KEYS[recorderErrorCode(error)] || 'voiceFailed']);
    } finally {
      setRecordingMs(0);
      setLevel(0);
    }
  }, [recorderRef, t]);
  stopRef.current = stopRecording;

  const transcribe = useCallback(async () => {
    const blob = blobRef.current;
    if (!blob) {
      setNotice(t.emptyRecording);
      return;
    }
    if (requiresConsent && !consent) {
      setNotice(t.consentNeeded);
      return;
    }
    setPhase('transcribing');
    setNotice('');
    try {
      const result = await intelligenceApi.transcribe(blob, {
        language: lang,
        consentExternal: requiresConsent,
      });
      const text = String(result?.text || '').trim();
      if (!text) {
        setPhase('idle');
        setNotice(t.emptyRecording);
        return;
      }
      setInput(text);
      setPendingAudio(null);
      blobRef.current = null;
      setVoiceReady(true);
      setPhase('idle');
      window.requestAnimationFrame(() => inputRef.current?.focus());
    } catch (error) {
      setPhase('idle');
      setNotice(error?.status === 503 ? t.voiceUnavailable : t.voiceFailed);
    }
  }, [consent, lang, requiresConsent, t]);

  const toggleMic = () => {
    if (isRecording) {
      stopRecording();
      return;
    }
    if (isProcessing || isTranscribing) return;
    if (!voiceAvailable) {
      setNotice(t.voiceUnavailable);
      return;
    }
    startRecording();
  };

  const toggleConsent = (next) => {
    setConsent(next);
    try {
      localStorage.setItem(CONSENT_KEY, next ? 'true' : 'false');
    } catch {
      // Storage may be blocked; consent still applies to this session.
    }
  };

  const openConversation = useCallback(async (id) => {
    if (!id || inFlight.current || id === conversationRef.current) {
      setRailOpen(false);
      return;
    }
    draftRef.current.set(conversationRef.current || '__new__', input);
    setLoadingConversation(id);
    stopSpeech();
    setDrill(null);
    try {
      const data = await intelligenceApi.conversation(id);
      const stored = Array.isArray(data?.messages) ? data.messages : [];
      const restored = stored.flatMap((message) => {
        if (message.role === 'user') {
          return [{ role: 'user', content: message.content || '', inputMethod: 'text' }];
        }
        const answer = message.result && typeof message.result === 'object'
          ? message.result
          : { status: message.status || 'SUCCESS', message: message.content || '', metrics: {} };
        return [{ role: 'bot', answer, content: message.content || '' }];
      });
      setMessages(restored);
      setConversationId(id);
      conversationRef.current = id;
      setInput(draftRef.current.get(id) || '');
      setNotice('');
      setProgress(null);
      setPhase('idle');
      setRailOpen(false);
    } catch (error) {
      setNotice(error?.message || t.error);
    } finally {
      setLoadingConversation('');
    }
  }, [input, stopSpeech, t.error]);

  const newConversation = useCallback(() => {
    draftRef.current.set(conversationRef.current || '__new__', input);
    stopSpeech();
    setMessages([]);
    setConversationId(null);
    conversationRef.current = null;
    setInput(draftRef.current.get('__new__') || '');
    setPendingAudio(null);
    blobRef.current = null;
    setNotice('');
    setProgress(null);
    setDrill(null);
    setRailOpen(false);
    setPhase('idle');
    window.requestAnimationFrame(() => inputRef.current?.focus());
  }, [input, stopSpeech]);

  const openDrill = useCallback(async (row, metric, result) => {
    if (!row?.dimension) return;
    drillRef.current?.abort();
    const controller = new AbortController();
    drillRef.current = controller;
    const sequence = ++drillSeq.current;
    const plan = result?.plan || {};
    setDrill({ status: 'loading', rows: [], dimension: row.dimension, value: row.dimension, metric });
    const filters = (plan.filters || []).map((item) => ({ field: item.field, value: item.value }));
    try {
      const payload = await intelligenceApi.drilldown({
        metric,
        dimension: plan.dimension || undefined,
        value: row.dimension,
        filters,
        start: plan.date_range?.start || undefined,
        end: plan.date_range?.end || undefined,
        limit: 40,
        lang,
        signal: controller.signal,
      });
      if (controller.signal.aborted || sequence !== drillSeq.current) return;
      setDrill({ ...payload, status: payload?.status || 'SUCCESS', rows: payload?.rows || [], dimension: plan.dimension, value: row.dimension });
    } catch (error) {
      if (controller.signal.aborted || error?.name === 'AbortError') return;
      setDrill({ status: 'error', rows: [], message: error?.message || t.error });
    }
  }, [lang, t.error]);

  const closeDrill = () => {
    drillRef.current?.abort();
    drillRef.current = null;
    drillSeq.current += 1;
    setDrill(null);
  };

  useEffect(() => () => {
    clearTimers();
    recorderRef.current?.cancel();
    drillRef.current?.abort();
    try {
      window.speechSynthesis?.cancel();
    } catch {
      // Nothing playing.
    }
  }, [recorderRef]);

  const stageLabel = isRecording
    ? t.recording
    : isTranscribing
      ? t.transcribing
      : isProcessing
        ? (progress?.stage === 'validating' ? t.validating
          : progress?.stage === 'executing' || progress?.stage === 'analysis_started' ? t.executing
            : progress?.stage === 'planning' ? t.planning : t.thinking)
        : '';

  const followUps = useMemo(() => {
    if (!hasThread) return [];
    const lastBot = [...messages].reverse().find((message) => message.role === 'bot');
    const plan = lastBot?.answer?.plan;
    if (!plan) return t.presetFollowUps.slice(0, 2);
    const selected = [];
    if (!(plan.group_by || []).length) selected.push(t.presetFollowUps[0]);
    if ((plan.group_by || []).length) selected.push(t.presetFollowUps[1]);
    selected.push(t.presetFollowUps[2]);
    return selected.filter(Boolean).slice(0, 3);
  }, [hasThread, messages, t.presetFollowUps]);

  return (
    <div className={`ask-studio ${hasThread ? 'is-thread' : ''}`} dir={dir} lang={lang}>
      <div className="ask-ambient" aria-hidden="true">
        <span className="ask-ambient__orb ask-ambient__orb--a" />
        <span className="ask-ambient__orb ask-ambient__orb--b" />
        <span className="ask-ambient__grid" />
      </div>

      <ConversationRail
        items={conversations}
        activeId={conversationId}
        loadingId={loadingConversation}
        loading={listLoading}
        search={search}
        onSearch={setSearch}
        onSelect={openConversation}
        onNew={newConversation}
        t={t}
        open={railOpen}
        onClose={() => setRailOpen(false)}
      />

      <main className="ask-main">
        <header className="ask-topbar">
          <button
            type="button"
            className="ask-icon-btn ask-topbar__menu"
            onClick={() => setRailOpen((open) => !open)}
            aria-label={t.history}
            aria-expanded={railOpen}
          >
            <span aria-hidden="true">☰</span>
          </button>
          <div className="ask-brand">
            <span className="ask-emblem"><Emblem /></span>
            <span className="ask-brand__text">
              <span className="ask-brand__eyebrow">{t.eyebrow}</span>
              <span className="ask-brand__name">{t.title}</span>
            </span>
          </div>
          <div className="ask-topbar__actions">
            <button
              type="button"
              className={`ask-icon-btn ${muted ? '' : 'is-on'}`}
              onClick={() => {
                const next = !muted;
                setMuted(next);
                if (next) stopSpeech();
              }}
              aria-pressed={!muted}
              title={t.voiceReplies}
              aria-label={t.voiceReplies}
            >
              <span aria-hidden="true">{muted ? '🔇' : '🔊'}</span>
            </button>
            {typeof onBack === 'function' ? (
              <button type="button" className="ask-btn ask-btn--ghost" onClick={onBack}>←</button>
            ) : null}
          </div>
        </header>

        <div className="ask-scroll" ref={scrollRef}>
          <AnimatePresence mode="wait" initial={false}>
            {!hasThread ? (
              <motion.section
                key="hero"
                className="ask-hero"
                initial={{ opacity: 0, y: 12 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: -8 }}
                transition={{ duration: 0.35, ease: EASE_OUT }}
              >
                <div className="ask-hero__badge"><Emblem /> <span>{t.eyebrow}</span></div>
                <h1 className="ask-hero__title">{t.title}</h1>
                <p className="ask-hero__lead">{t.lead}</p>

                <div className="ask-suggest">
                  <span className="ask-suggest__label">{t.suggestionsTitle}</span>
                  <div className="ask-suggest__list">
                    {t.suggestions.map((suggestion) => (
                      <button
                        key={suggestion}
                        type="button"
                        className="ask-suggest__item"
                        onClick={() => sendRef.current(suggestion)}
                      >
                        <span>{suggestion}</span>
                        <span aria-hidden="true">↗</span>
                      </button>
                    ))}
                  </div>
                </div>

                <div className="ask-cards">
                  {t.capabilities.map(([title, body]) => (
                    <div className="ask-card" key={title}>
                      <span className="ask-card__dot" aria-hidden="true" />
                      <h2>{title}</h2>
                      <p>{body}</p>
                    </div>
                  ))}
                </div>
              </motion.section>
            ) : (
              <motion.ol
                key="thread"
                className="ask-thread"
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
              >
                {messages.map((message, index) => {
                  if (message.role === 'user') {
                    return (
                      <motion.li
                        key={`u-${index}`}
                        className="ask-turn ask-turn--user"
                        initial={{ opacity: 0, y: 10 }}
                        animate={{ opacity: 1, y: 0 }}
                        transition={SPRING_SOFT}
                      >
                        <span className="ask-turn__who">{t.you}</span>
                        <p className="ask-turn__text" dir="auto">{message.content}</p>
                      </motion.li>
                    );
                  }
                  const answer = message.answer || {};
                  const details = answer.clarification_details || [];
                  const analyses = Array.isArray(answer.analyses) && answer.analyses.length
                    ? answer.analyses
                    : [{ id: 'A1', plan: answer.plan, result: answer }];
                  const unsupported = answer.status === 'UNSUPPORTED_METRIC' || answer.planner_status === 'unsupported';
                  return (
                    <motion.li
                      key={`b-${index}`}
                      className="ask-turn ask-turn--bot"
                      initial={{ opacity: 0, y: 14 }}
                      animate={{ opacity: 1, y: 0 }}
                      transition={{ ...SPRING_SOFT, delay: 0.03 }}
                    >
                      <div className="ask-turn__head">
                        <span className="ask-turn__who">{t.analysis}</span>
                        {isProcessing && index === messages.length - 1 ? (
                          <span className="ask-pill ask-pill--info">{stageLabel}</span>
                        ) : null}
                      </div>

                      {details.length ? (
                        <ClarificationCard
                          key={`${index}:${details[0]?.question || ''}`}
                          details={details}
                          lang={lang}
                          t={t}
                          disabled={isProcessing}
                          onSubmit={(text) => sendRef.current(text)}
                        />
                      ) : null}

                      {unsupported && !details.length ? (
                        <div className="ask-unsupported">
                          <strong>{t.unsupported}</strong>
                          <p>{answer.message || t.unsupportedHint}</p>
                          {Array.isArray(answer.unsupported_items) && answer.unsupported_items.length ? (
                            <ul>
                              {answer.unsupported_items.map((item, itemIndex) => (
                                <li key={itemIndex}>{item.phrase} · {item.reason_code}</li>
                              ))}
                            </ul>
                          ) : null}
                        </div>
                      ) : null}

                      {!details.length && !unsupported ? (
                        <div className="ask-analyses">
                          {analyses.map((analysis) => (
                            <AnalysisResult
                              key={analysis.id || 'A1'}
                              analysis={analysis}
                              lang={lang}
                              t={t}
                              onDrill={openDrill}
                              onExport={(rows) => downloadCsv(`eoc-analysis-${analysis.id || 'A1'}.csv`, rows)}
                            />
                          ))}
                        </div>
                      ) : null}

                      {answer.message && (details.length || unsupported) ? (
                        <p className="ask-turn__note">{answer.message}</p>
                      ) : null}
                    </motion.li>
                  );
                })}
                {isProcessing ? (
                  <li className="ask-turn ask-turn--bot">
                    <div className="ask-thinking" role="status">
                      <span className="ask-thinking__dots" aria-hidden="true">
                        <i /><i /><i />
                      </span>
                      <span>{stageLabel}</span>
                    </div>
                  </li>
                ) : null}
              </motion.ol>
            )}
          </AnimatePresence>
        </div>

        <div className="ask-dock">
          {notice ? (
            <div className={`ask-notice ${phase === 'error' ? 'is-error' : ''}`} role="status">
              <span>{notice}</span>
              <button type="button" className="ask-link" onClick={() => setNotice('')}>{t.close}</button>
            </div>
          ) : null}

          {followUps.length && hasThread && !pendingAudio ? (
            <div className="ask-followups">
              <span>{t.followUps}</span>
              {followUps.map((item) => (
                <button
                  key={item}
                  type="button"
                  className="ask-chip ask-chip--button"
                  onClick={() => sendRef.current(item)}
                  disabled={isProcessing}
                >
                  {item}
                </button>
              ))}
            </div>
          ) : null}

          {pendingAudio ? (
            <div className="ask-consent">
              <div className="ask-consent__row">
                <span className="ask-consent__title">
                  {requiresConsent ? t.consent : t.review}
                </span>
                <span className="ask-consent__meta">{Math.round(pendingAudio.size / 1024)} KB</span>
              </div>
              {requiresConsent ? (
                <label className="ask-consent__check">
                  <input
                    type="checkbox"
                    checked={consent}
                    onChange={(event) => toggleConsent(event.target.checked)}
                  />
                  <span>{t.consent}</span>
                </label>
              ) : (
                <p className="ask-consent__hint">{t.review}</p>
              )}
              <div className="ask-consent__actions">
                <button type="button" className="ask-btn ask-btn--primary" onClick={transcribe} disabled={isTranscribing}>
                  {isTranscribing ? t.transcribing : t.sendVoice}
                </button>
                <button
                  type="button"
                  className="ask-btn ask-btn--ghost"
                  onClick={() => {
                    blobRef.current = null;
                    setPendingAudio(null);
                  }}
                >
                  {t.discard}
                </button>
              </div>
            </div>
          ) : null}

          {isRecording ? (
            <div className="ask-recorder" role="status">
              <span className="ask-recorder__dot" aria-hidden="true" />
              <span className="ask-recorder__time">{formatDuration(recordingMs)}</span>
              <span className="ask-recorder__wave" aria-hidden="true">
                {Array.from({ length: 18 }).map((_, index) => (
                  <i
                    key={index}
                    style={{ transform: `scaleY(${0.2 + Math.min(1, level * (1 + (index % 5) * 0.25))})` }}
                  />
                ))}
              </span>
              <button type="button" className="ask-btn ask-btn--primary" onClick={stopRecording}>{t.stop}</button>
              <button type="button" className="ask-btn ask-btn--ghost" onClick={cancelRecording}>{t.cancel}</button>
            </div>
          ) : (
            <div className={`ask-composer ${isProcessing ? 'is-busy' : ''}`}>
              <textarea
                ref={inputRef}
                className="ask-composer__input"
                value={input}
                onChange={(event) => {
                  setInput(event.target.value);
                  if (voiceReady) setVoiceReady(false);
                }}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' && !event.shiftKey) {
                    event.preventDefault();
                    sendRef.current(input, voiceReady ? 'voice' : 'text');
                  }
                }}
                placeholder={hasThread ? t.followUp : t.composer}
                rows={1}
                dir="auto"
                aria-label={t.composer}
                disabled={isProcessing}
              />
              <div className="ask-composer__bar">
                <button
                  type="button"
                  className={`ask-mic ${isRecording ? 'is-recording' : ''}`}
                  onClick={toggleMic}
                  aria-label={t.mic}
                  title={voiceAvailable ? t.mic : t.voiceUnavailable}
                  disabled={isProcessing || isTranscribing}
                >
                  <svg viewBox="0 0 24 24" aria-hidden="true">
                    <path d="M12 15a3 3 0 0 0 3-3V6a3 3 0 0 0-6 0v6a3 3 0 0 0 3 3Z" />
                    <path d="M5 11a7 7 0 0 0 14 0M12 18v3" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
                  </svg>
                </button>
                <span className={`ask-composer__state ${voiceReady ? 'is-voice' : ''}`}>
                  {isProcessing ? stageLabel
                    : voiceReady ? t.review
                      : voiceAvailable ? (muted ? t.consentOff : t.voiceOn)
                        : t.voiceUnavailable}
                </span>
                <button
                  type="button"
                  className="ask-send"
                  onClick={() => sendRef.current(input, voiceReady ? 'voice' : 'text')}
                  disabled={!input.trim() || isProcessing}
                >
                  <span>{t.send}</span>
                  <span aria-hidden="true">↑</span>
                </button>
              </div>
            </div>
          )}
          <p className="ask-dock__note">{t.scopeNote}</p>
        </div>
      </main>

      <AnimatePresence>
        {drill ? (
          <motion.aside
            className="ask-drawer"
            initial={{ x: dir === 'rtl' ? '-100%' : '100%' }}
            animate={{ x: 0 }}
            exit={{ x: dir === 'rtl' ? '-100%' : '100%' }}
            transition={{ duration: reduceMotion ? 0 : 0.28, ease: EASE_OUT }}
            role="dialog"
            aria-modal="true"
            aria-label={t.drill}
          >
            <header className="ask-drawer__head">
              <div>
                <div className="ask-drawer__title">{t.drill}</div>
                <div className="ask-drawer__meta">
                  {drill.dimension ? `${label(drill.dimension, lang)}: ${drill.value ?? ''}` : drill.value}
                  {drill.metrics?.records_total !== undefined
                    ? ` · ${fmtNumber(drill.metrics.records_total)} ${t.records}` : ''}
                </div>
              </div>
              <button type="button" className="ask-icon-btn" onClick={closeDrill} aria-label={t.close}>×</button>
            </header>
            <div className="ask-drawer__body">
              {drill.status === 'loading' ? (
                <div className="ask-skeleton" role="status">
                  <span /> <span /> <span /> <span />
                </div>
              ) : null}
              {drill.status !== 'loading' && Array.isArray(drill.rows) && drill.rows.length ? (
                <RowsTable rows={drill.rows} lang={lang} />
              ) : null}
              {drill.status !== 'loading' && (!drill.rows || !drill.rows.length) ? (
                <p className="ask-result__empty">{drill.message || t.noData}</p>
              ) : null}
            </div>
          </motion.aside>
        ) : null}
      </AnimatePresence>
    </div>
  );
}
