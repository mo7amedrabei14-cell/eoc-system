// Pure presentation helpers for an analysis answer.
//
// Kept in plain JS so they can be unit tested without a JSX transform. Nothing
// here computes a figure: it only groups, labels and serialises what the engine
// already returned.

const META_KEYS = new Set(['dimension', 'groups', 'rank']);

export const CSV_MIME = 'text/csv;charset=utf-8';

export function fmtNumber(value) {
  if (value === null || value === undefined || value === '') return '—';
  if (typeof value === 'number' && Number.isFinite(value)) {
    return new Intl.NumberFormat('en-US', { maximumFractionDigits: 2 }).format(value);
  }
  return String(value);
}

export function metricKeysOf(result) {
  const declared = Array.isArray(result?.plan?.metrics) ? result.plan.metrics : [];
  const series = Array.isArray(result?.series) ? result.series : [];
  const fromSeries = series.length
    ? Object.keys(series[0]).filter(
      (key) => !META_KEYS.has(key) && typeof series[0][key] === 'number'
    )
    : [];
  const fromMetrics = Object.keys(result?.metrics || {});
  const merged = [...new Set([...declared, ...fromSeries, ...fromMetrics])];
  return merged.filter(
    (key) => fromSeries.includes(key) || fromMetrics.includes(key) || declared.includes(key)
  );
}

/**
 * Groups a partitioned series by every parent dimension.
 *
 * `[{groups:{branch:'A'}, dimension:'x'}, …]` becomes
 * `[{values:['A'], label:'A', items:[…]}, …]` in server order, so a Top-N per
 * branch renders branch by branch instead of as one global ranking.
 */
export function groupSeries(series) {
  const rows = Array.isArray(series) ? series : [];
  const groups = [];
  const index = new Map();
  for (const row of rows) {
    const parents = row?.groups && typeof row.groups === 'object'
      ? Object.keys(row.groups)
      : [];
    const values = parents.map((key) => row.groups[key]);
    const key = JSON.stringify(values);
    if (!index.has(key)) {
      index.set(key, {
        key: values,
        parents,
        values,
        label: values.length ? values.join(' · ') : '',
        items: [],
      });
      groups.push(index.get(key));
    }
    index.get(key).items.push(row);
  }
  return groups;
}

/**
 * Metric values that may be shown as KPI tiles.
 *
 * Two registry ids can carry the same human label (for example `task_count`
 * and `tasks_count`); rendering both produced two identical tiles for one
 * figure. Tiles are therefore de-duplicated by their *displayed* label and
 * value, and `records_total` stays out of the KPI row.
 */
export function displayMetrics(result, labelFor = (key) => key) {
  const metrics = result && typeof result.metrics === 'object' ? result.metrics : {};
  const entries = Object.entries(metrics)
    .filter(([key, value]) => key !== 'records_total' && value !== null && value !== undefined && Number.isFinite(Number(value)))
    .map(([key, value]) => ({ key, value: Number(value), label: labelFor(key) }));
  const seen = new Set();
  const unique = [];
  for (const entry of entries) {
    const signature = `${entry.label}\u0000${entry.value}`;
    if (seen.has(signature)) continue;
    seen.add(signature);
    unique.push(entry);
  }
  return unique;
}

/**
 * One CSV field, RFC 4180 encoded.
 *
 * Commas, quotes and newlines are the reason a plain join breaks columns: a
 * value with a comma is quoted, an embedded quote is doubled, and a value with a
 * line break stays inside one quoted field. Objects are serialised rather than
 * rendered as `[object Object]`, and a null or undefined value is an empty
 * field, consistently for every row.
 */
export function csvCell(value) {
  if (value === null || value === undefined) return '';
  const text = typeof value === 'object' ? JSON.stringify(value) : String(value);
  return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

/**
 * A complete CSV document (without the BOM, which belongs to the download).
 *
 * `labelFor` only renames the header of a column; it never changes a value,
 * so the file carries exactly the figures and Arabic text on screen.
 */
export function toCsv(rows, labelFor = (column) => column) {
  if (!Array.isArray(rows) || rows.length === 0) return '';
  const columns = [...new Set(rows.flatMap((row) => Object.keys(row || {})))];
  if (!columns.length) return '';
  const header = columns.map((column) => csvCell(labelFor(column))).join(',');
  const body = rows.map((row) => columns.map((column) => csvCell(row?.[column])).join(','));
  return [header, ...body].join('\r\n');
}

/** A safe `.csv` filename: no path separators, no query punctuation. */
export function csvFilename(prefix = 'eoc-analysis', question = '', stamp = Date.now()) {
  const slug = String(question || '')
    .trim()
    .toLowerCase()
    .replace(/[\\/:*?"<>|]+/g, ' ')
    .replace(/\s+/g, '-')
    .slice(0, 48)
    .replace(/^-+|-+$/g, '');
  return `${prefix}${slug ? `-${slug}` : ''}-${stamp}.csv`;
}

/**
 * Download a CSV document.
 *
 * The order matters: the URL is created, the anchor is attached and clicked,
 * then removed, and the URL is revoked on a later task. Revoking immediately
 * after `click()` can cancel the download in some browsers, while never
 * revoking leaks the blob for the life of the document.
 */
export function saveCsv(csv, filename) {
  if (!csv || typeof document === 'undefined') return false;
  const blob = new Blob(['\ufeff', csv], { type: CSV_MIME });
  const url = URL.createObjectURL(blob);
  try {
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    link.rel = 'noopener';
    link.style.display = 'none';
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 4000);
    return true;
  } catch {
    URL.revokeObjectURL(url);
    return false;
  }
}

/**
 * The text a confirmation sends for a structured clarification.
 *
 * When the user keeps the clarification's own selected dimension, the backend
 * already has it and the bare value is the precise answer. A different candidate
 * is named by its semantic id (underscores as spaces), which the resolver
 * accepts — never a display label, which can differ from the approved catalog
 * label and force the same question twice.
 */
export function clarificationAnswerText(dimension, selectedDimension, value) {
  const text = String(value ?? '').trim();
  if (!text) return '';
  const key = String(dimension || '');
  if (!key || key === selectedDimension) return text;
  return `${key.replace(/_/g, ' ')}: ${text}`;
}

/**
 * The clarification objects an answer actually carries.
 *
 * The engine returns `clarification_details` (structured: question, expected
 * type, candidate dimensions, selected dimension) and, for compatibility,
 * `clarifications` as plain question strings. The UI must prefer the structured
 * list; reading the string list produced an empty card with a button that could
 * never be enabled.
 */
export function clarificationItems(answer) {
  const details = Array.isArray(answer?.clarification_details)
    ? answer.clarification_details
    : [];
  const legacy = Array.isArray(answer?.clarifications) ? answer.clarifications : [];
  const source = details.length ? details : legacy;
  return source
    .map((item) => (typeof item === 'string' ? { question: item } : item))
    .filter(
      (item) =>
        item
        && typeof item === 'object'
        && typeof item.question === 'string'
        && item.question.trim()
    );
}

export function toTsv(rows) {
  if (!Array.isArray(rows) || rows.length === 0) return '';
  const columns = [...new Set(rows.flatMap((row) => Object.keys(row || {})))];
  const flat = (row, column) => {
    const value = row?.[column];
    if (value && typeof value === 'object') return JSON.stringify(value);
    return value === null || value === undefined ? '' : String(value);
  };
  return [
    columns.join('\t'),
    ...rows.map((row) => columns.map((column) => flat(row, column)).join('\t')),
  ].join('\n');
}
