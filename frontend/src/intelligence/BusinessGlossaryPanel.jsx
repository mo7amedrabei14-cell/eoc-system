import { useCallback, useEffect, useMemo, useState } from 'react';
import intelligenceApi from './api';

const DIMENSION_TO_PUBLIC = {
  activity_category: 'activity_classification',
  activity_detail: 'activity_details',
  service_category: 'category',
  date: 'task_date',
};

const COPY = {
  ar: {
    title: 'قاموس الأعمال المعتمد',
    note: 'كل تعريف هنا يعتمده مالك مساحة العمل ويُحفظ مع سجل مراجعاته.',
    dataset: 'مجموعة البيانات', dimension: 'البُعد المعتمد', value: 'القيمة الدقيقة في البيانات',
    phrase: 'العبارة الأساسية', aliases: 'عبارات بديلة (افصل بينها بفاصلة)', language: 'اللغة',
    active: 'مفعّل للاستخدام في التحليل', save: 'اعتماد وحفظ', update: 'اعتماد المراجعة',
    cancel: 'إلغاء التعديل', empty: 'لا توجد تعريفات معتمدة بعد.', loading: 'جارٍ تحميل القاموس…',
    loadError: 'تعذّر تحميل قاموس الأعمال.', saveError: 'تعذّر حفظ التعريف.',
    saved: 'تم حفظ التعريف واعتماده في مساحة العمل.', status: 'الحالة', revision: 'المراجعة',
    approver: 'اعتمد بواسطة', actions: 'الإجراءات', edit: 'تعديل', history: 'سجل المراجعات',
    current: 'نشط', inactive: 'متوقف', noDimensions: 'لا توجد أبعاد تصنيفية لهذه المجموعة.',
  },
  en: {
    title: 'Approved business glossary',
    note: 'Each definition is approved by a workspace owner and saved with its revision history.',
    dataset: 'Source dataset', dimension: 'Canonical dimension', value: 'Exact data value',
    phrase: 'Canonical phrase', aliases: 'Aliases (comma separated)', language: 'Language',
    active: 'Active for analysis', save: 'Approve and save', update: 'Approve revision',
    cancel: 'Cancel edit', empty: 'No approved definitions yet.', loading: 'Loading glossary…',
    loadError: 'Could not load the business glossary.', saveError: 'Could not save the definition.',
    saved: 'Definition saved and approved for this workspace.', status: 'Status', revision: 'Revision',
    approver: 'Approved by', actions: 'Actions', edit: 'Edit', history: 'Revision history',
    current: 'Active', inactive: 'Inactive', noDimensions: 'No categorical dimensions in this dataset.',
  },
};

const EMPTY = {
  entry_id: '', source_dataset: 'tasks', canonical_dimension: '', canonical_value: '',
  canonical_phrase: '', aliases: '', language: 'ar', is_active: true,
};

function publicDimension(id) {
  return DIMENSION_TO_PUBLIC[id] || id;
}

export default function BusinessGlossaryPanel({ lang = 'ar' }) {
  const t = COPY[lang === 'en' ? 'en' : 'ar'];
  const [catalog, setCatalog] = useState(null);
  const [definitions, setDefinitions] = useState([]);
  const [form, setForm] = useState(EMPTY);
  const [busy, setBusy] = useState('load');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [history, setHistory] = useState(null);

  const load = useCallback(async () => {
    try {
      const [nextCatalog, nextGlossary] = await Promise.all([
        intelligenceApi.catalog(lang),
        intelligenceApi.owner.glossary(),
      ]);
      setError('');
      setCatalog(nextCatalog);
      setDefinitions(Array.isArray(nextGlossary?.definitions) ? nextGlossary.definitions : []);
    } catch (err) {
      setError(err?.message || t.loadError);
    } finally {
      setBusy('');
    }
  }, [lang, t.loadError]);

  useEffect(() => {
    let mounted = true;
    Promise.resolve().then(() => {
      if (mounted) return load();
      return undefined;
    });
    return () => { mounted = false; };
  }, [load]);

  const dimensions = useMemo(() => (
    (catalog?.dimensions || [])
      .filter((item) => item.kind === 'categorical' && item.dataset === form.source_dataset)
      .map((item) => ({ ...item, public_id: publicDimension(item.id) }))
  ), [catalog, form.source_dataset]);

  const setField = (name, value) => setForm((current) => ({ ...current, [name]: value }));

  const edit = (item) => {
    setHistory(null);
    setError('');
    setNotice('');
    setForm({
      entry_id: item.entry_id,
      source_dataset: item.source_dataset,
      canonical_dimension: item.canonical_dimension,
      canonical_value: item.canonical_value,
      canonical_phrase: item.canonical_phrase,
      aliases: (item.aliases || []).join(', '),
      language: item.language || 'ar',
      is_active: Boolean(item.is_active),
    });
  };

  const save = async (event) => {
    event.preventDefault();
    if (busy) return;
    setBusy('save');
    setError('');
    setNotice('');
    try {
      await intelligenceApi.owner.saveGlossaryDefinition({
        ...(form.entry_id ? { entry_id: form.entry_id } : {}),
        source_dataset: form.source_dataset,
        canonical_dimension: form.canonical_dimension,
        canonical_value: form.canonical_value.trim(),
        canonical_phrase: form.canonical_phrase.trim(),
        aliases: form.aliases.split(/[،,]/).map((value) => value.trim()).filter(Boolean),
        language: form.language,
        is_active: Boolean(form.is_active),
      });
      setForm(EMPTY);
      setNotice(t.saved);
      await load();
    } catch (err) {
      setError(err?.message || t.saveError);
    } finally {
      setBusy('');
    }
  };

  const showHistory = async (item) => {
    setHistory({ entry_id: item.entry_id, loading: true, revisions: [] });
    try {
      const response = await intelligenceApi.owner.glossaryRevisions(item.entry_id);
      setHistory({ entry_id: item.entry_id, loading: false, revisions: response.revisions || [] });
    } catch (err) {
      setHistory({ entry_id: item.entry_id, loading: false, error: err?.message || t.loadError, revisions: [] });
    }
  };

  const datasets = [...new Set((catalog?.dimensions || []).map((item) => item.dataset).filter(Boolean))];

  return (
    <div className="intel-glossary-stack" dir={lang === 'ar' ? 'rtl' : 'ltr'}>
      <section className="intel-surface intel-surface--pad">
        <header className="intel-section">
          <div>
            <h2 className="intel-section__title">{t.title}</h2>
            <p className="intel-glossary-note">{t.note}</p>
          </div>
          <span className="intel-pill intel-pill--info">{t.revision}</span>
        </header>

        <form className="intel-glossary-form" onSubmit={save}>
          <label>
            <span>{t.dataset}</span>
            <select value={form.source_dataset} onChange={(event) => setForm((current) => ({ ...current, source_dataset: event.target.value, canonical_dimension: '' }))} required>
              {datasets.map((dataset) => <option key={dataset} value={dataset}>{dataset}</option>)}
            </select>
          </label>
          <label>
            <span>{t.dimension}</span>
            <select value={form.canonical_dimension} onChange={(event) => setField('canonical_dimension', event.target.value)} required>
              <option value="">—</option>
              {dimensions.map((item) => <option key={item.public_id} value={item.public_id}>{item.label || item.public_id} · {item.public_id}</option>)}
            </select>
            {!dimensions.length ? <small>{t.noDimensions}</small> : null}
          </label>
          <label>
            <span>{t.value}</span>
            <input value={form.canonical_value} onChange={(event) => setField('canonical_value', event.target.value)} maxLength={200} required />
          </label>
          <label>
            <span>{t.phrase}</span>
            <input value={form.canonical_phrase} onChange={(event) => setField('canonical_phrase', event.target.value)} maxLength={200} required />
          </label>
          <label className="intel-glossary-form__wide">
            <span>{t.aliases}</span>
            <input value={form.aliases} onChange={(event) => setField('aliases', event.target.value)} maxLength={1200} />
          </label>
          <label>
            <span>{t.language}</span>
            <select value={form.language} onChange={(event) => setField('language', event.target.value)}>
              <option value="ar">العربية · ar</option>
              <option value="en">English · en</option>
            </select>
          </label>
          <label className="intel-glossary-check">
            <input type="checkbox" checked={form.is_active} onChange={(event) => setField('is_active', event.target.checked)} />
            <span>{t.active}</span>
          </label>
          <div className="intel-glossary-form__actions intel-glossary-form__wide">
            <button type="submit" className="btn btn-primary" disabled={Boolean(busy) || !form.canonical_dimension}>
              {busy === 'save' ? '…' : form.entry_id ? t.update : t.save}
            </button>
            {form.entry_id ? <button type="button" className="btn btn-ghost" onClick={() => setForm(EMPTY)}>{t.cancel}</button> : null}
          </div>
        </form>
        {error ? <div className="intel-banner intel-banner--danger" role="alert">{error}</div> : null}
        {notice ? <div className="intel-banner intel-banner--info" role="status">{notice}</div> : null}
      </section>

      <section className="intel-surface intel-surface--pad">
        <div className="intel-section">
          <h3 className="intel-section__title">{t.title}</h3>
          <button type="button" className="btn btn-ghost" onClick={load} disabled={Boolean(busy)}>{t.revision}</button>
        </div>
        {busy === 'load' ? <p className="intel-empty__copy">{t.loading}</p> : definitions.length === 0 ? (
          <div className="intel-empty"><p className="intel-empty__copy">{t.empty}</p></div>
        ) : (
          <div className="intel-table-wrap">
            <table className="intel-table">
              <thead><tr><th>{t.phrase}</th><th>{t.value}</th><th>{t.dimension}</th><th>{t.status}</th><th>{t.revision}</th><th>{t.approver}</th><th>{t.actions}</th></tr></thead>
              <tbody>
                {definitions.map((item) => (
                  <tr key={item.entry_id}>
                    <td>{item.canonical_phrase}<small className="intel-glossary-aliases">{(item.aliases || []).join('، ')}</small></td>
                    <td dir="auto">{item.canonical_value}</td>
                    <td dir="ltr">{item.source_dataset} · {item.canonical_dimension}</td>
                    <td><span className={`intel-pill ${item.is_active ? 'intel-pill--ok' : 'intel-pill--neutral'}`}>{item.is_active ? t.current : t.inactive}</span></td>
                    <td>{item.revision}</td>
                    <td>{item.approved_by || '—'}</td>
                    <td className="intel-glossary-row-actions">
                      <button type="button" className="btn btn-ghost" onClick={() => edit(item)}>{t.edit}</button>
                      <button type="button" className="btn btn-ghost" onClick={() => showHistory(item)}>{t.history}</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {history ? (
          <div className="intel-glossary-history" role="status">
            <strong>{t.history}</strong>
            {history.loading ? <span>…</span> : history.error ? <span>{history.error}</span> : (
              <span>{history.revisions.map((item) => `#${item.revision} · ${item.approved_by} · ${String(item.created_at || '').slice(0, 16)}`).join('  /  ')}</span>
            )}
          </div>
        ) : null}
      </section>
    </div>
  );
}
