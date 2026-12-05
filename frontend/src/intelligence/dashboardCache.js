// Short-lived client cache for composed dashboard payloads.
//
// A chart click refetches the dashboard with one more filter. The server keeps
// a scoped TTL cache; this keeps the browser from re-requesting the same
// composition when a user toggles a category off and back on, or switches
// between two branches. Entries are keyed by the full request (language,
// filters, window) and never shared across a logout, which clears the store.

const TTL_MS = 20_000;
const MAX_ENTRIES = 24;

const store = new Map();

function normalizeFilter(filter) {
  if (!filter || !filter.field) return '';
  const value = Array.isArray(filter.value)
    ? [...filter.value].map(String).sort().join('/')
    : String(filter.value ?? '');
  return `${filter.field}=${value}`;
}

export function dashboardKey({ lang = 'ar', filters = [], start = '', end = '' } = {}) {
  return JSON.stringify([
    lang,
    [...filters].map(normalizeFilter).sort(),
    start,
    end,
  ]);
}

export function readDashboard(key, now = Date.now()) {
  const entry = store.get(key);
  if (!entry) return null;
  if (now - entry.at > TTL_MS) {
    store.delete(key);
    return null;
  }
  return entry.payload;
}

export function writeDashboard(key, payload, now = Date.now()) {
  if (!payload) return;
  // An unavailable source can recover without any input changing, so it is
  // never cached on the client either.
  if (payload.status === 'SOURCE_UNAVAILABLE') return;
  store.set(key, { at: now, payload });
  while (store.size > MAX_ENTRIES) {
    const oldest = store.keys().next().value;
    store.delete(oldest);
  }
}

export function clearDashboardCache() {
  store.clear();
}

export function dashboardCacheSize() {
  return store.size;
}

export const DASHBOARD_CACHE_TTL_MS = TTL_MS;

/** Append one click→render measurement, keeping a bounded history. */
export function recordInteraction(sample) {
  if (typeof window === 'undefined') return;
  if (!Array.isArray(window.__eocIntelPerf)) window.__eocIntelPerf = [];
  window.__eocIntelPerf.push(sample);
  if (window.__eocIntelPerf.length > 200) window.__eocIntelPerf.shift();
}

/** Summarize measured click-to-paint samples using nearest-rank percentiles. */
export function summarizeInteractions(samples, kind = 'drilldown-click') {
  const values = (Array.isArray(samples) ? samples : [])
    .filter((sample) => sample?.kind === kind && Number.isFinite(sample.ms) && sample.ms >= 0)
    .map((sample) => sample.ms)
    .sort((left, right) => left - right);
  if (values.length === 0) return { count: 0, p50: null, p95: null };
  const percentile = (fraction) => values[Math.max(0, Math.ceil(values.length * fraction) - 1)];
  return { count: values.length, p50: percentile(0.5), p95: percentile(0.95) };
}
