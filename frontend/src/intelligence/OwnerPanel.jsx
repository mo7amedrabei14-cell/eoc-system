import { useCallback, useEffect, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import intelligenceApi from './api';
import './intelligenceFields.css';
import { SPRING_SNAP, TAB_PAGE } from '../motion/tokens';
import EocSelect from '../components/EocSelect';
import BusinessGlossaryPanel from './BusinessGlossaryPanel';
import {
  IconRefresh,
  IconDatabase,
  IconShield,
  IconCheck,
  IconAlert,
  IconTable,
  IconSliders,
  IconLayers,
  IconField,
} from './intelIcons';

const T = {
  ar: {
    title: 'إعدادات المالك',
    setup: 'قائمة التجهيز',
    engine: 'قاعدة البيانات',
    degraded: 'مساحة عمل محلية',
    snapshot: 'النسخة المنشورة',
    none: 'لا توجد',
    source: 'مصدر البيانات',
    kind: 'نوع المصدر',
    sheetId: 'معرّف جدول Google',
    tab: 'اسم التبويب',
    path: 'مسار الملف (وضع محلي)',
    apiKey: 'مفتاح API (للجداول العامة)',
    save: 'حفظ المصدر',
    saving: 'جارٍ حفظ المصدر…',
    saved: 'تم حفظ المصدر وإغلاق قوائم الاختيار.',
    connect: 'ربط Google',
    tabs: 'قراءة التبويبات',
    sync: 'مزامنة الآن',
    syncing: 'جارٍ المزامنة…',
    history: 'سجل المزامنة',
    quality: 'جودة البيانات',
    audit: 'سجل النظام',
    metrics: 'المقاييس',
    enabled: 'مفعّل',
    saveOk: 'تم الحفظ.',
    syncDone: 'انتهت المزامنة.',
    tabsFound: 'التبويبات المتاحة',
    findings: 'ملاحظات',
    noFindings: 'لا توجد ملاحظات على النسخة الحالية.',
    published: 'نُشرت',
    status: 'الحالة',
    rows: 'الصفوف',
    actions: 'الإجراء',
    at: 'الوقت',
    loadError: 'تعذّر تحميل الإعدادات.',
    refresh: 'تحديث',
    user: 'المستخدم',
    error: 'الخطأ',
    sections: { source: 'المصدر والمزامنة', quality: 'الجودة والمقاييس', audit: 'سجل النظام', glossary: 'قاموس الأعمال' },
    metricNote: 'المقاييس المفعّلة فقط تدخل التحليلات.',
    sourceHint: 'غيّر المصدر ثم أعد المزامنة لإنشاء نسخة جديدة.',
    consent: 'أكمل الموافقة في التبويب الجديد ثم حدّث الصفحة.',
    open: 'فتح',
    googleConnected: 'بيانات اعتماد Google محفوظة',
    googleNotConnected: 'لم تُحفظ بيانات اعتماد Google',
    googleOperationalNote: 'حفظ الاعتماد لا يثبت أن الاتصال ما زال صالحًا أو أن المصدر يعمل.',
    nluDiagnostics: 'تشخيص المحلل اللغوي الحتمي',
    nluEngine: 'المحرك',
    nluOffline: 'يعمل دون شبكة',
    nluExternalAi: 'خدمات ذكاء خارجية',
    nluLastParse: 'آخر تحليل',
    nluOutcome: 'النتيجة',
    nluIntent: 'نوع التحليل',
    nluLatency: 'زمن التحليل',
    nluCatalog: 'إصدار الكتالوج',
    nluNoParse: 'لا يوجد تحليل بعد',
    nluYes: 'نعم',
    nluNo: 'لا',
    fields: 'الحقول الدلالية',
    fieldsIntro:
      'الحقول المكتشفة من المصدر تبدأ كمسودة. لا يصبح أي حقل بعدًا أو مقياسًا إلا باعتماد المالك، وقرارك يبقى محفوظًا بعد كل مزامنة.',
    fieldsEmpty: 'لم يُكتشف أي حقل إضافي في النسخة المنشورة.',
    fieldStatus: 'الحالة',
    fieldKind: 'النوع المكتشف',
    fieldDistinct: 'قيم مختلفة',
    fieldCoverage: 'التغطية',
    fieldRole: 'الدور الدلالي',
    fieldAgg: 'عملية التجميع',
    fieldLabelAr: 'التسمية العربية',
    fieldLabelEn: 'التسمية الإنجليزية',
    fieldAliases: 'الأسماء البديلة (مفصولة بفاصلة)',
    fieldNote: 'ملاحظة المراجعة',
    fieldAvailable: 'متاح في الأسئلة',
    fieldUnavailable: 'غير متاح للتحليل',
    fieldDiscovered: 'مكتشف',
    approve: 'اعتماد',
    reject: 'رفض',
    needsReview: 'يحتاج مراجعة',
    saveDecision: 'حفظ القرار',
    roleDimension: 'بعد (تجميع/تصفية)',
    roleMetric: 'مقياس (رقم)',
    roleNone: 'بلا دور',
    aggNone: 'بلا تجميع',
    fieldsLoaded: 'تم تحميل الحقول المكتشفة.',
    fieldsSaveFailed: 'لم يُحفظ القرار.',
    pickSheet: 'اختيار جدول من Drive',
    loadingSheets: 'جارٍ تحميل الجداول…',
    sheetSearch: 'بحث بالاسم',
    sheetSearchPlaceholder: 'اسم الجدول…',
    noSheets: 'لا توجد جداول مطابقة.',
    sheetsHint: 'قراءة فقط لبيانات Drive الوصفية — لا تعديل على الملفات.',
    selected: 'المحدد',
    headers: 'الرؤوس',
    headersEmpty: 'لا رؤوس مقروءة.',
    tabsHint: 'اختر تبويبًا أو أكثر؛ الأول هو التبويب الأساسي للمزامنة.',
  },
  en: {
    title: 'Owner settings',
    setup: 'Setup checklist',
    engine: 'Database',
    degraded: 'Local namespace',
    snapshot: 'Published snapshot',
    none: 'None',
    source: 'Data source',
    kind: 'Source kind',
    sheetId: 'Google spreadsheet id',
    tab: 'Tab name',
    path: 'File path (local mode)',
    apiKey: 'API key (public sheets)',
    save: 'Save source',
    saving: 'Saving source…',
    saved: 'Source saved; selection lists closed.',
    connect: 'Connect Google',
    tabs: 'Read tabs',
    sync: 'Sync now',
    syncing: 'Syncing…',
    history: 'Sync history',
    quality: 'Data quality',
    audit: 'Audit log',
    metrics: 'Metrics',
    enabled: 'Enabled',
    saveOk: 'Saved.',
    syncDone: 'Sync finished.',
    tabsFound: 'Available tabs',
    findings: 'findings',
    noFindings: 'No findings on the current snapshot.',
    published: 'published',
    status: 'Status',
    rows: 'Rows',
    actions: 'Action',
    at: 'When',
    loadError: 'Could not load settings.',
    refresh: 'Refresh',
    user: 'User',
    error: 'Error',
    sections: { source: 'Source & sync', quality: 'Quality & metrics', audit: 'Audit log', glossary: 'Business glossary' },
    metricNote: 'Only enabled metrics feed the analytics.',
    sourceHint: 'Change the source, then sync again to create a new snapshot.',
    consent: 'Complete consent in the new tab, then refresh.',
    open: 'Open',
    googleConnected: 'Google credentials stored',
    googleNotConnected: 'Google credentials not stored',
    googleOperationalNote: 'Stored credentials do not confirm that access is still valid or the source is operational.',
    nluDiagnostics: 'Deterministic parser diagnostics',
    nluEngine: 'Engine',
    nluOffline: 'Runs without a network',
    nluExternalAi: 'External AI services',
    nluLastParse: 'Last parse',
    nluOutcome: 'Outcome',
    nluIntent: 'Analysis type',
    nluLatency: 'Parse time',
    nluCatalog: 'Catalog version',
    nluNoParse: 'No parse yet',
    nluYes: 'Yes',
    nluNo: 'No',
    fields: 'Semantic fields',
    fieldsIntro:
      'Columns discovered in the source start as drafts. Nothing becomes a dimension or a measure without an Owner decision, and the decision survives every refresh.',
    fieldsEmpty: 'No extra fields were discovered in the published snapshot.',
    fieldStatus: 'Status',
    fieldKind: 'Discovered type',
    fieldDistinct: 'Distinct values',
    fieldCoverage: 'Coverage',
    fieldRole: 'Semantic role',
    fieldAgg: 'Aggregation',
    fieldLabelAr: 'Arabic label',
    fieldLabelEn: 'English label',
    fieldAliases: 'Aliases (comma separated)',
    fieldNote: 'Review note',
    fieldAvailable: 'Available in questions',
    fieldUnavailable: 'Not available for analysis',
    fieldDiscovered: 'Discovered',
    approve: 'Approve',
    reject: 'Reject',
    needsReview: 'Needs review',
    saveDecision: 'Save decision',
    roleDimension: 'Dimension (group/filter)',
    roleMetric: 'Measure (number)',
    roleNone: 'No role',
    aggNone: 'No aggregation',
    fieldsLoaded: 'Discovered fields loaded.',
    fieldsSaveFailed: 'The decision was not saved.',
    pickSheet: 'Choose a spreadsheet from Drive',
    loadingSheets: 'Loading spreadsheets…',
    sheetSearch: 'Search by name',
    sheetSearchPlaceholder: 'Spreadsheet name…',
    noSheets: 'No matching spreadsheets.',
    sheetsHint: 'Read-only Drive metadata — files are never modified.',
    selected: 'Selected',
    headers: 'Headers',
    headersEmpty: 'No readable headers.',
    tabsHint: 'Pick one or more tabs; the first is the sync tab.',
  },
};

const SECTIONS = [
  { id: 'source', icon: IconDatabase },
  { id: 'fields', icon: IconField },
  { id: 'quality', icon: IconLayers },
  { id: 'audit', icon: IconTable },
  { id: 'glossary', icon: IconSliders },
];

export default function OwnerPanel({ lang = 'ar' }) {
  const t = T[lang === 'en' ? 'en' : 'ar'];
  const [section, setSection] = useState('source');
  const [overview, setOverview] = useState(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState('');
  const [tabs, setTabs] = useState(null);
  const [sheets, setSheets] = useState(null);
  const [sheetPickerOpen, setSheetPickerOpen] = useState(false);
  const [sheetQuery, setSheetQuery] = useState('');
  const sheetPickerRef = useRef(null);
  const savingRef = useRef(false);
  const sheetsRequestRef = useRef(0);
  const tabsRequestRef = useRef(0);
  const [form, setForm] = useState({
    kind: 'google_sheets',
    spreadsheet_id: '',
    tab: '',
    required_tabs: [],
    path: '',
    api_key: '',
  });

  // ── semantic field governance ──
  const [fields, setFields] = useState(null);
  const [fieldBusy, setFieldBusy] = useState('');
  const [fieldDraft, setFieldDraft] = useState({});

  const loadFields = useCallback(async () => {
    try {
      const payload = await intelligenceApi.owner.fields();
      setFields(payload);
      setError('');
    } catch (err) {
      setError(err.message || t.loadError);
    }
  }, [t.loadError]);

  useEffect(() => {
    if (section !== 'fields' || fields !== null) return undefined;
    let active = true;
    intelligenceApi.owner
      .fields()
      .then((payload) => {
        if (active) setFields(payload);
      })
      .catch((err) => {
        if (active) setError(err.message || t.loadError);
      });
    return () => {
      active = false;
    };
  }, [fields, section, t.loadError]);

  const draftFor = (field) => ({
    status: field.status,
    role: field.role || '',
    aggregation: field.aggregation || '',
    label_ar: field.label_ar || '',
    label_en: field.label_en || '',
    unit: field.unit || '',
    aliases: Array.isArray(field.aliases) ? field.aliases.join('، ') : '',
    review_note: field.review_note || '',
    ...(fieldDraft[field.field_id] || {}),
  });

  const editDraft = (field, changes) =>
    setFieldDraft((current) => ({
      ...current,
      [field.field_id]: { ...draftFor(field), ...changes },
    }));

  const saveField = async (field) => {
    const draft = draftFor(field);
    setFieldBusy(field.field_id);
    try {
      await intelligenceApi.owner.updateField(field.field_id, {
        status: draft.status,
        role: draft.role,
        aggregation: draft.aggregation,
        label_ar: draft.label_ar,
        label_en: draft.label_en,
        unit: draft.unit,
        aliases: draft.aliases.split(/[،,\n]/).map((item) => item.trim()).filter(Boolean),
        review_note: draft.review_note,
      });
      setNotice(t.fieldsLoaded);
      setFieldDraft((current) => {
        const next = { ...current };
        delete next[field.field_id];
        return next;
      });
      await loadFields();
    } catch (err) {
      setError(err.message || t.fieldsSaveFailed);
    } finally {
      setFieldBusy('');
    }
  };

  const applyOverview = useCallback((payload) => {
    setOverview(payload);
    const source = payload.source;
    if (source) {
      setForm((current) => ({
        ...current,
        kind: source.kind || current.kind,
        spreadsheet_id: source.config?.spreadsheet_id || '',
        tab: source.config?.tab || '',
        required_tabs: source.config?.required_tabs || [],
        path: source.config?.path || '',
      }));
    }
  }, []);

  const load = useCallback(async () => {
    try {
      const payload = await intelligenceApi.owner.overview();
      setError('');
      applyOverview(payload);
    } catch (err) {
      setError(err.message || t.loadError);
    }
  }, [applyOverview, t.loadError]);

  useEffect(() => {
    let active = true;
    intelligenceApi.owner.overview().then((payload) => {
      if (!active) return;
      setError('');
      applyOverview(payload);
    }).catch((err) => {
      if (active) setError(err.message || t.loadError);
    });
    return () => {
      active = false;
    };
  }, [applyOverview, t.loadError]);

  useEffect(() => {
    if (!sheetPickerOpen) return undefined;
    const closeOnOutsidePointer = (event) => {
      if (!sheetPickerRef.current?.contains(event.target)) setSheetPickerOpen(false);
    };
    const closeOnEscape = (event) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        setSheetPickerOpen(false);
      }
    };
    document.addEventListener('pointerdown', closeOnOutsidePointer, true);
    document.addEventListener('keydown', closeOnEscape);
    return () => {
      document.removeEventListener('pointerdown', closeOnOutsidePointer, true);
      document.removeEventListener('keydown', closeOnEscape);
    };
  }, [sheetPickerOpen]);

  const saveSource = async () => {
    if (savingRef.current) return;
    savingRef.current = true;
    setBusy('save');
    setNotice('');
    setError('');
    try {
      const body =
        form.kind === 'file'
          ? { kind: 'file', path: form.path.trim(), tab: form.tab.trim() }
          : {
              kind: 'google_sheets',
              spreadsheet_id: form.spreadsheet_id.trim(),
              tab: form.tab.trim(),
              required_tabs: form.required_tabs || [],
              ...(form.api_key.trim() ? { api_key: form.api_key.trim() } : {}),
            };
      await intelligenceApi.owner.setSource(body);
      setSheets(null);
      setTabs(null);
      setSheetPickerOpen(false);
      setNotice(t.saved);
      await load();
    } catch (err) {
      setError(err.message || 'error');
    } finally {
      savingRef.current = false;
      setBusy('');
    }
  };

  const connectGoogle = async () => {
    setBusy('google');
    setError('');
    try {
      const payload = await intelligenceApi.owner.authorizeUrl();
      window.open(payload.url, '_blank', 'noopener,noreferrer');
      setNotice(t.consent);
    } catch (err) {
      setError(err.message || 'error');
    } finally {
      setBusy('');
    }
  };

  const readTabs = async () => {
    const requestId = ++tabsRequestRef.current;
    const spreadsheetId = form.spreadsheet_id.trim();
    setBusy('tabs');
    setError('');
    setTabs(null);
    try {
      // Inspect the selected spreadsheet before it is saved.
      const payload = await intelligenceApi.owner.tabs(spreadsheetId || undefined);
      if (requestId === tabsRequestRef.current) setTabs(payload.tabs || []);
    } catch (err) {
      if (requestId === tabsRequestRef.current) setError(err.message || 'error');
    } finally {
      if (requestId === tabsRequestRef.current) setBusy('');
    }
  };

  const loadSpreadsheets = async (query = sheetQuery) => {
    const requestId = ++sheetsRequestRef.current;
    setBusy('sheets');
    setError('');
    setSheets(null);
    try {
      const payload = await intelligenceApi.owner.spreadsheets({ q: query.trim() });
      if (requestId === sheetsRequestRef.current) setSheets(payload.files || []);
    } catch (err) {
      if (requestId === sheetsRequestRef.current) {
        setSheets(null);
        setError(err.message || 'error');
      }
    } finally {
      if (requestId === sheetsRequestRef.current) setBusy('');
    }
  };

  const selectSpreadsheet = (id) => {
    setSheetPickerOpen(false);
    if (!id || id === form.spreadsheet_id) return;
    // A different file means its tabs no longer apply.
    tabsRequestRef.current += 1;
    sheetsRequestRef.current += 1;
    setTabs(null);
    setBusy('');
    setForm((current) => ({ ...current, spreadsheet_id: id, tab: '', required_tabs: [] }));
  };

  const toggleTab = (name) => {
    setForm((current) => {
      const selected = current.required_tabs || [];
      const next = selected.includes(name)
        ? selected.filter((item) => item !== name)
        : [...selected, name];
      return { ...current, required_tabs: next, tab: next[0] || '' };
    });
  };

  const runSync = async () => {
    setBusy('sync');
    setNotice('');
    setError('');
    try {
      const outcome = await intelligenceApi.owner.sync();
      setNotice(outcome.ok ? `${t.syncDone} #${outcome.snapshot_id}` : `${outcome.message} (${outcome.error_code})`);
      await load();
    } catch (err) {
      setError(err.message || 'error');
    } finally {
      setBusy('');
    }
  };

  const toggleMetric = async (metricId, enabled) => {
    try {
      await intelligenceApi.owner.toggleMetric(metricId, enabled);
      await load();
    } catch (err) {
      setError(err.message || 'error');
    }
  };

  if (!overview && !error) {
    return (
      <div className="intel-owner">
        <div className="intel-surface intel-surface--pad">
          <div className="intel-skeleton-stack" role="status" aria-label={t.title}>
            <span className="intel-skeleton" style={{ width: '30%', height: '1.6rem' }} />
            <span className="intel-skeleton" style={{ width: '58%' }} />
            <span className="intel-skeleton" style={{ width: '72%' }} />
          </div>
        </div>
      </div>
    );
  }

  if (error && !overview) {
    return (
      <div className="intel-owner">
        <div className="intel-surface intel-surface--pad">
          <div className="intel-empty" role="alert">
            <span className="intel-empty__mark" style={{ color: 'var(--accent)', background: 'var(--danger-soft)' }}>
              <IconAlert />
            </span>
            <div className="intel-empty__title">{t.title}</div>
            <p className="intel-empty__copy">{error}</p>
            <button type="button" className="btn btn-ghost" onClick={load}>
              <IconRefresh />
              {t.refresh}
            </button>
          </div>
        </div>
      </div>
    );
  }

  const snapshot = overview?.snapshot || {};
  const quality = overview?.quality || {};
  const setup = overview?.setup || [];
  const googleCredentialStored = overview?.source?.kind === 'google_sheets' && Boolean(overview?.source?.has_secret);
  const analyzer = overview?.nlu || {};
  const lastParse = analyzer.last_parse || {};
  const selectedTabs = form.required_tabs || [];

  return (
    <div className="intel-owner">
      <div className="intel-band">
        <div className="intel-band__main">
          <span className="intel-pill intel-pill--info">
            <IconDatabase />
            {t.engine}: {overview?.engine?.engine}
          </span>
          {overview?.engine?.degraded && (
            <span className="intel-pill intel-pill--warn">{t.degraded}</span>
          )}
          <span className={`intel-pill ${snapshot.snapshot_id ? 'intel-pill--ok' : 'intel-pill--neutral'}`}>
            <IconShield />
            {t.snapshot}: {snapshot.snapshot_id ? `#${snapshot.snapshot_id}` : t.none}
          </span>
          {snapshot.published_at && (
            <span className="intel-section__meta">
              {t.published}: {String(snapshot.published_at).slice(0, 16).replace('T', ' ')}
            </span>
          )}
        </div>
        <div className="intel-band__actions">
          <button type="button" className="btn btn-ghost" onClick={load} aria-label={t.refresh}>
            <IconRefresh />
            {t.refresh}
          </button>
          <button type="button" className="btn btn-primary" onClick={runSync} disabled={busy === 'sync'}>
            <IconRefresh />
            {busy === 'sync' ? t.syncing : t.sync}
          </button>
        </div>
      </div>

      <div className="intel-tabs" role="tablist" aria-label={t.title}>
        {SECTIONS.map((item) => {
          const Icon = item.icon;
          const selected = section === item.id;
          return (
            <button
              key={item.id}
              type="button"
              role="tab"
              id={`intel-owner-tab-${item.id}`}
              aria-selected={selected}
              aria-controls={`intel-owner-panel-${item.id}`}
              tabIndex={selected ? 0 : -1}
              className={`intel-tab ${selected ? 'is-active' : ''}`}
              onClick={() => setSection(item.id)}
            >
              <span className="intel-tab__icon" aria-hidden="true"><Icon /></span>
              {t.sections[item.id]}
              {selected && (
                <motion.span layoutId="intel-owner-tab-indicator" className="intel-tab__indicator" transition={SPRING_SNAP} aria-hidden="true" />
              )}
            </button>
          );
        })}
      </div>

      <AnimatePresence>
        {notice && (
          <motion.div
            className="intel-banner intel-banner--info"
            initial={{ opacity: 0, y: -6 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0 }}
            role="status"
          >
            <IconCheck />
            <span>{notice}</span>
          </motion.div>
        )}
      </AnimatePresence>

      {error && (
        <div className="intel-banner intel-banner--danger" role="alert">
          <IconAlert />
          <span>{error}</span>
        </div>
      )}

      <AnimatePresence mode="wait" initial={false}>
        <motion.div
          key={section}
          id={`intel-owner-panel-${section}`}
          role="tabpanel"
          aria-labelledby={`intel-owner-tab-${section}`}
          initial={TAB_PAGE.initial}
          animate={TAB_PAGE.animate}
          exit={TAB_PAGE.exit}
        >
          {section === 'source' && (
            <div className="flex flex-col gap-3">
              <div className="intel-grid-2">
                <div className="intel-surface intel-surface--pad">
                  <div className="intel-section__title">{t.setup}</div>
                  <ul className="intel-checklist mt-2.5">
                    {setup.map((item) => (
                      <li key={item.id}>
                        <span className={`intel-checklist__mark ${item.done ? 'is-done' : 'is-todo'}`}>
                          {item.done ? <IconCheck /> : <IconAlert />}
                        </span>
                        <span>
                          {item.label}
                          {item.detail && <small>{item.detail}</small>}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>

                <div className="intel-surface intel-surface--pad">
                  <div className="intel-section__title">{t.source}</div>
                  <p className="intel-section__meta mt-1 mb-2.5">{t.sourceHint}</p>

                  <div className="intel-field">
                    <label htmlFor="intel-kind">{t.kind}</label>
                    <EocSelect
                      id="intel-kind"
                      variant="field"
                      searchable={false}
                      value={form.kind}
                      onChange={(e) => {
                        setSheetPickerOpen(false);
                        setSheets(null);
                        setTabs(null);
                        tabsRequestRef.current += 1;
                        setForm((current) => ({ ...current, kind: e.target.value }));
                      }}
                    >
                      <option value="google_sheets">Google Sheets</option>
                      <option value="file">Local file (CSV/XLSX)</option>
                    </EocSelect>
                  </div>

                  {form.kind === 'google_sheets' ? (
                    <div className="mt-2.5">
                      <span className={`intel-pill ${googleCredentialStored ? 'intel-pill--info' : 'intel-pill--warn'}`}>
                        {googleCredentialStored ? <IconCheck /> : <IconAlert />}
                        {googleCredentialStored ? t.googleConnected : t.googleNotConnected}
                      </span>
                      <p className="intel-section__meta mt-1">{t.googleOperationalNote}</p>

                      <div className="intel-field mt-2.5">
                        <label htmlFor="intel-sheet">{t.sheetId}</label>
                        <input
                          id="intel-sheet"
                          className="field"
                          value={form.spreadsheet_id}
                          onChange={(e) => {
                            tabsRequestRef.current += 1;
                            setTabs(null);
                            setSheetPickerOpen(false);
                            setBusy('');
                            setForm((current) => ({
                              ...current,
                              spreadsheet_id: e.target.value,
                              tab: '',
                              required_tabs: [],
                            }));
                          }}
                          placeholder="—"
                          dir="ltr"
                          spellCheck={false}
                        />
                      </div>

                      {sheetPickerOpen && (
                        <div
                          id="intel-sheet-picker"
                          ref={sheetPickerRef}
                          className="intel-picker"
                          role="group"
                          aria-label={t.pickSheet}
                        >
                          <div className="intel-field">
                            <label htmlFor="intel-sheet-search">{t.sheetSearch}</label>
                            <div className="flex gap-1.5">
                              <input
                                id="intel-sheet-search"
                                className="field"
                                value={sheetQuery}
                                onChange={(e) => {
                                  sheetsRequestRef.current += 1;
                                  setSheets(null);
                                  setBusy('');
                                  setSheetQuery(e.target.value);
                                }}
                                onKeyDown={(e) => {
                                  if (e.key === 'Enter') {
                                    e.preventDefault();
                                    loadSpreadsheets();
                                  }
                                }}
                                placeholder={t.sheetSearchPlaceholder}
                              />
                              <button
                                type="button"
                                className="btn btn-ghost"
                                onClick={() => loadSpreadsheets()}
                                disabled={busy === 'sheets'}
                                aria-label={busy === 'sheets' ? t.loadingSheets : t.refresh}
                              >
                                <IconRefresh />
                              </button>
                            </div>
                          </div>
                          <p className="intel-section__meta mt-1.5">{t.sheetsHint}</p>
                          <ul className="intel-picker__list">
                            {busy === 'sheets' && (
                              <li className="intel-section__meta" role="status">{t.loadingSheets}</li>
                            )}
                            {sheets?.length === 0 && (
                              <li className="intel-section__meta">{t.noSheets}</li>
                            )}
                            {(sheets || []).map((file) => {
                              const active = form.spreadsheet_id === file.id;
                              return (
                                <li key={file.id}>
                                  <button
                                    type="button"
                                    className={`intel-picker__item ${active ? 'is-active' : ''}`}
                                    aria-pressed={active}
                                    onClick={() => selectSpreadsheet(file.id)}
                                  >
                                    <span className="intel-picker__name">{file.name || file.id}</span>
                                    <span className="intel-picker__meta">
                                      {file.modified_time ? file.modified_time.slice(0, 10) : ''}
                                    </span>
                                    {active && <IconCheck />}
                                  </button>
                                </li>
                              );
                            })}
                          </ul>
                        </div>
                      )}
                      <div className="intel-field">
                        <label htmlFor="intel-tab">{t.tab}</label>
                        <input
                          id="intel-tab"
                          className="field"
                          value={form.tab}
                          onChange={(e) => setForm({ ...form, tab: e.target.value })}
                          placeholder="Final EOC"
                        />
                      </div>
                      <div className="intel-field">
                        <label htmlFor="intel-key">{t.apiKey}</label>
                        <input
                          id="intel-key"
                          className="field"
                          type="password"
                          value={form.api_key}
                          onChange={(e) => setForm({ ...form, api_key: e.target.value })}
                          autoComplete="off"
                          dir="ltr"
                        />
                      </div>
                      <div className="flex flex-wrap gap-2 mt-2.5">
                        <button type="button" className="btn btn-ghost" onClick={connectGoogle} disabled={busy === 'google'}>
                          {t.connect}
                        </button>
                        <button
                          type="button"
                          className="btn btn-ghost"
                          onClick={() => {
                            if (sheetPickerOpen) {
                              setSheetPickerOpen(false);
                              return;
                            }
                            setSheetPickerOpen(true);
                            loadSpreadsheets();
                          }}
                          disabled={!googleCredentialStored || busy === 'sheets'}
                          aria-expanded={sheetPickerOpen}
                          aria-controls={sheetPickerOpen ? 'intel-sheet-picker' : undefined}
                        >
                          {busy === 'sheets' ? t.loadingSheets : t.pickSheet}
                        </button>
                        <button type="button" className="btn btn-ghost" onClick={readTabs} disabled={busy === 'tabs'}>
                          <IconTable />
                          {t.tabs}
                        </button>
                      </div>
                    </div>
                  ) : (
                    <div className="mt-2.5">
                      <div className="intel-field">
                        <label htmlFor="intel-path">{t.path}</label>
                        <input
                          id="intel-path"
                          className="field"
                          value={form.path}
                          onChange={(e) => setForm({ ...form, path: e.target.value })}
                          dir="ltr"
                          spellCheck={false}
                        />
                      </div>
                      <div className="intel-field">
                        <label htmlFor="intel-tab2">{t.tab}</label>
                        <input
                          id="intel-tab2"
                          className="field"
                          value={form.tab}
                          onChange={(e) => setForm({ ...form, tab: e.target.value })}
                        />
                      </div>
                    </div>
                  )}

                  <button
                    type="button"
                    className="btn btn-primary mt-3"
                    onClick={saveSource}
                    disabled={busy === 'save'}
                    aria-busy={busy === 'save'}
                  >
                    {busy === 'save' ? <span className="intel-spinner" aria-hidden="true" /> : <IconSliders />}
                    {busy === 'save' ? t.saving : t.save}
                  </button>

                  {tabs && (
                    <div className="mt-3">
                      <div className="intel-section__meta" style={{ fontWeight: 800 }}>{t.tabsFound}</div>
                      <p className="intel-section__meta mt-1">{t.tabsHint}</p>
                      <ul className="intel-tabpick-list">
                        {tabs.length === 0 && (
                          <li className="intel-section__meta">—</li>
                        )}
                        {tabs.map((tab) => {
                          const checked = selectedTabs.includes(tab.name);
                          return (
                            <li key={tab.name} className={`intel-tabpick ${checked ? 'is-active' : ''}`}>
                              <label className="intel-tabpick__head">
                                <input
                                  type="checkbox"
                                  checked={checked}
                                  onChange={() => toggleTab(tab.name)}
                                />
                                <span className="intel-tabpick__name">{tab.name}</span>
                                <span className="intel-picker__meta">{tab.row_count}</span>
                              </label>
                              <details className="intel-tabpick__headers">
                                <summary>
                                  {t.headers} ({tab.headers.length})
                                </summary>
                                {tab.headers.length === 0 ? (
                                  <p className="intel-section__meta">{t.headersEmpty}</p>
                                ) : (
                                  <ol dir="ltr">
                                    {tab.headers.map((header, index) => (
                                      // Headers repeat by design (category/count pairs).
                                      <li key={`${tab.name}:${index}`}>{header || '—'}</li>
                                    ))}
                                  </ol>
                                )}
                              </details>
                            </li>
                          );
                        })}
                      </ul>
                    </div>
                  )}
                </div>
              </div>

              <div className="intel-surface intel-surface--pad">
                <div className="intel-section">
                  <div className="intel-section__title">{t.history}</div>
                  <span className="intel-section__meta">
                    {overview?.history?.length ? `${overview.history.length}` : t.none}
                  </span>
                </div>
                {!overview?.history?.length ? (
                  <div className="intel-empty">
                    <span className="intel-empty__mark"><IconDatabase /></span>
                    <p className="intel-empty__copy">{t.none}</p>
                  </div>
                ) : (
                  <div className="intel-table-wrap">
                    <table className="intel-table">
                      <thead>
                        <tr>
                          <th scope="col">#</th>
                          <th scope="col">{t.status}</th>
                          <th scope="col">{t.published}</th>
                          <th scope="col">{t.rows}</th>
                          <th scope="col">{t.error}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {overview.history.map((row) => (
                          <tr key={row.snapshot_id}>
                            <td>{row.snapshot_id}</td>
                            <td>
                              <span className={`intel-pill ${row.is_published ? 'intel-pill--ok' : 'intel-pill--neutral'}`}>
                                {row.status}
                                {row.is_published ? ' ✓' : ''}
                              </span>
                            </td>
                            <td>{row.published_at ? String(row.published_at).slice(0, 16).replace('T', ' ') : '—'}</td>
                            <td>{row.row_counts?.tasks ?? '—'}</td>
                            <td>{row.error_code || '—'}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
              {/* The analyzer is a deterministic parser. There is no provider,
                  model or token budget to report, and the panel says so instead
                  of advertising a capability the product does not have. */}
              <div className="intel-surface intel-surface--pad">
                <div className="intel-section">
                  <div className="intel-section__title">{t.nluDiagnostics}</div>
                  <span className="intel-pill intel-pill--ok">{t.nluEngine}</span>
                </div>
                <div className="intel-quality-row">
                  <span>{t.nluEngine}</span>
                  <strong dir="ltr">{analyzer.engine || 'deterministic-nlu'}</strong>
                </div>
                <div className="intel-quality-row">
                  <span>{t.nluOffline}</span>
                  <span>{analyzer.offline_capable === false ? t.nluNo : t.nluYes}</span>
                </div>
                <div className="intel-quality-row">
                  <span>{t.nluExternalAi}</span>
                  <span>{analyzer.external_ai_used ? t.nluYes : t.nluNo}</span>
                </div>
                <div className="intel-quality-row">
                  <span>{t.nluLastParse}</span>
                  <span>{lastParse.outcome ? `${lastParse.outcome} · ${lastParse.intent || ''}` : t.nluNoParse}</span>
                </div>
                <div className="intel-quality-row">
                  <span>{t.nluLatency}</span>
                  <span dir="ltr">{lastParse.elapsed_ms == null ? '—' : `${lastParse.elapsed_ms}ms`}</span>
                </div>
                <div className="intel-quality-row">
                  <span>{t.nluCatalog}</span>
                  <span dir="ltr">{lastParse.catalog_version == null ? '—' : lastParse.catalog_version}</span>
                </div>
              </div>
            </div>
          )}

          {section === 'fields' && (
            <div className="intel-surface intel-surface--pad">
              <div className="intel-section">
                <div className="intel-section__title">{t.fields}</div>
                <div className="intel-band__actions">
                  <span className="intel-section__meta">{fields?.fields?.length || 0}</span>
                  <button type="button" className="btn btn-ghost" onClick={loadFields}>
                    <IconRefresh />
                    {t.refresh}
                  </button>
                </div>
              </div>
              <p className="intel-section__meta">{t.fieldsIntro}</p>
              {!fields?.fields?.length ? (
                <p className="intel-empty__copy">{t.fieldsEmpty}</p>
              ) : (
                <div className="intel-fields">
                  {fields.fields.map((field) => {
                    const draft = draftFor(field);
                    const busy = fieldBusy === field.field_id;
                    return (
                      <article key={field.field_id} className="intel-fields__card" data-status={field.status}>
                        <header className="intel-fields__head">
                          <div className="intel-fields__ident">
                            <strong>{field.label_ar || field.header}</strong>
                            <code dir="ltr">{field.field_id}</code>
                          </div>
                          <div className="intel-fields__badges">
                            <span className={`intel-pill ${field.status === 'approved' ? 'intel-pill--ok' : field.status === 'rejected' ? 'intel-pill--warn' : 'intel-pill--neutral'}`}>
                              {field.status}
                            </span>
                            <span className={`intel-pill ${field.available_for_analysis ? 'intel-pill--ok' : 'intel-pill--neutral'}`}>
                              {field.available_for_analysis ? t.fieldAvailable : t.fieldUnavailable}
                            </span>
                          </div>
                        </header>

                        <dl className="intel-fields__meta">
                          <div><dt>{t.fieldKind}</dt><dd dir="ltr">{field.kind}</dd></div>
                          <div><dt>{t.fieldDistinct}</dt><dd dir="ltr">{field.distinct_count}</dd></div>
                          <div><dt>{t.fieldCoverage}</dt><dd dir="ltr">{Math.round((field.coverage || 0) * 100)}%</dd></div>
                          <div><dt>{t.fieldDiscovered}</dt><dd dir="ltr">{field.rows}</dd></div>
                        </dl>

                        <div className="intel-fields__form">
                          <label>
                            <span>{t.fieldStatus}</span>
                            <select
                              className="intel-fields__control"
                              value={draft.status}
                              onChange={(event) => editDraft(field, { status: event.target.value })}
                            >
                              {(fields.allowed?.statuses || [field.status]).map((value) => (
                                <option key={value} value={value}>{value}</option>
                              ))}
                            </select>
                          </label>
                          <label>
                            <span>{t.fieldRole}</span>
                            <select
                              className="intel-fields__control"
                              value={draft.role}
                              onChange={(event) => editDraft(field, { role: event.target.value })}
                            >
                              <option value="">{t.roleNone}</option>
                              <option value="dimension">{t.roleDimension}</option>
                              <option value="metric">{t.roleMetric}</option>
                            </select>
                          </label>
                          <label>
                            <span>{t.fieldAgg}</span>
                            <select
                              className="intel-fields__control"
                              value={draft.aggregation}
                              onChange={(event) => editDraft(field, { aggregation: event.target.value })}
                            >
                              <option value="">{t.aggNone}</option>
                              {(fields.allowed?.aggregations || []).map((value) => (
                                <option key={value} value={value}>{value}</option>
                              ))}
                            </select>
                          </label>
                          <label>
                            <span>{t.fieldLabelAr}</span>
                            <input
                              className="intel-fields__control"
                              value={draft.label_ar}
                              maxLength={80}
                              onChange={(event) => editDraft(field, { label_ar: event.target.value })}
                            />
                          </label>
                          <label>
                            <span>{t.fieldLabelEn}</span>
                            <input
                              className="intel-fields__control"
                              dir="ltr"
                              value={draft.label_en}
                              maxLength={80}
                              onChange={(event) => editDraft(field, { label_en: event.target.value })}
                            />
                          </label>
                          <label>
                            <span>{t.fieldAliases}</span>
                            <input
                              className="intel-fields__control"
                              value={draft.aliases}
                              onChange={(event) => editDraft(field, { aliases: event.target.value })}
                            />
                          </label>
                          <label className="intel-fields__wide">
                            <span>{t.fieldNote}</span>
                            <input
                              className="intel-fields__control"
                              value={draft.review_note}
                              maxLength={240}
                              onChange={(event) => editDraft(field, { review_note: event.target.value })}
                            />
                          </label>
                        </div>

                        <footer className="intel-fields__actions">
                          <button
                            type="button"
                            className="btn btn-ghost"
                            disabled={busy}
                            onClick={() => editDraft(field, { status: 'approved', role: draft.role || 'dimension' })}
                          >
                            <IconCheck />
                            {t.approve}
                          </button>
                          <button
                            type="button"
                            className="btn btn-ghost"
                            disabled={busy}
                            onClick={() => editDraft(field, { status: 'rejected' })}
                          >
                            <IconAlert />
                            {t.reject}
                          </button>
                          <button
                            type="button"
                            className="btn btn-primary"
                            disabled={busy}
                            onClick={() => saveField(field)}
                          >
                            {busy ? t.saving : t.saveDecision}
                          </button>
                          {field.reviewed_by ? (
                            <span className="intel-section__meta">
                              {field.reviewed_by} · {String(field.reviewed_at).slice(0, 16).replace('T', ' ')}
                            </span>
                          ) : null}
                        </footer>
                      </article>
                    );
                  })}
                </div>
              )}
            </div>
          )}

          {section === 'quality' && (
            <div className="intel-grid-2">
              <div className="intel-surface intel-surface--pad">
                <div className="intel-section">
                  <div className="intel-section__title">{t.quality}</div>
                  <span className="intel-section__meta">{t.published}</span>
                </div>
                {!quality.by_code?.length ? (
                  <div className="intel-empty">
                    <span className="intel-empty__mark" style={{ color: 'var(--ok)', background: 'var(--ok-soft)' }}>
                      <IconCheck />
                    </span>
                    <p className="intel-empty__copy">{t.noFindings}</p>
                  </div>
                ) : (
                  <div>
                    {quality.by_code.map((item) => (
                      <div key={item.code} className="intel-quality-row">
                        <code dir="ltr">{item.code}</code>
                        <span className="intel-pill intel-pill--warn">{item.count} {t.findings}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className="intel-surface intel-surface--pad">
                <div className="intel-section">
                  <div className="intel-section__title">{t.metrics}</div>
                  <span className="intel-section__meta">{t.metricNote}</span>
                </div>
                <div className="intel-metric-list">
                  {(overview?.metrics || []).map((metric) => (
                    <div key={metric.id} className="intel-metric-row">
                      <span className="intel-metric-row__label">{metric.label_ar}</span>
                      <label className="intel-switch">
                        <input
                          type="checkbox"
                          checked={Boolean(metric.enabled)}
                          onChange={(event) => toggleMetric(metric.id, event.target.checked)}
                        />
                        {t.enabled}
                      </label>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}

          {section === 'audit' && (
            <div className="intel-surface intel-surface--pad">
              <div className="intel-section">
                <div className="intel-section__title">{t.audit}</div>
                <span className="intel-section__meta">
                  {overview?.audit?.length ? `${Math.min(overview.audit.length, 25)}` : t.none}
                </span>
              </div>
              {!overview?.audit?.length ? (
                <div className="intel-empty">
                  <span className="intel-empty__mark"><IconShield /></span>
                  <p className="intel-empty__copy">{t.none}</p>
                </div>
              ) : (
                <div className="intel-table-wrap">
                  <table className="intel-table">
                    <thead>
                      <tr>
                        <th scope="col">{t.actions}</th>
                        <th scope="col">{t.status}</th>
                        <th scope="col">{t.user}</th>
                        <th scope="col">{t.at}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {overview.audit.slice(0, 25).map((entry) => (
                        <tr key={entry.audit_id}>
                          <td>{entry.action}</td>
                          <td>
                            <span className={`intel-pill ${entry.outcome === 'SUCCESS' ? 'intel-pill--ok' : 'intel-pill--neutral'}`}>
                              {entry.outcome}
                            </span>
                          </td>
                          <td>{entry.user_key || '—'}</td>
                          <td>{String(entry.at || '').slice(0, 16).replace('T', ' ')}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}
          {section === 'glossary' && <BusinessGlossaryPanel lang={lang} />}
        </motion.div>
      </AnimatePresence>
    </div>
  );
}
