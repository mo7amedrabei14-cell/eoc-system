// Pure presentation helpers for an analysis answer.
//
// Kept in plain JS so they can be unit tested without a JSX transform. Nothing
// here computes a figure: it only groups, labels and serialises what the engine
// already returned.

const META_KEYS = new Set(['dimension', 'groups', 'rank']);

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
