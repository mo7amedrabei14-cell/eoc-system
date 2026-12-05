import test from 'node:test';
import assert from 'node:assert/strict';
import {
  DASHBOARD_CACHE_TTL_MS,
  clearDashboardCache,
  dashboardCacheSize,
  dashboardKey,
  readDashboard,
  summarizeInteractions,
  writeDashboard,
} from '../intelligence/dashboardCache.js';

const payload = { status: 'SUCCESS', kpis: [], charts: [] };

test('key is independent of filter ordering', () => {
  const first = dashboardKey({
    lang: 'ar',
    filters: [{ field: 'branch', value: 'A' }, { field: 'activity_category', value: 'B' }],
  });
  const second = dashboardKey({
    lang: 'ar',
    filters: [{ field: 'activity_category', value: 'B' }, { field: 'branch', value: 'A' }],
  });
  assert.equal(first, second);
});

test('key changes with language, filters and the date window', () => {
  const base = dashboardKey({ lang: 'ar', filters: [] });
  assert.notEqual(base, dashboardKey({ lang: 'en', filters: [] }));
  assert.notEqual(base, dashboardKey({ lang: 'ar', filters: [{ field: 'branch', value: 'A' }] }));
  assert.notEqual(base, dashboardKey({ lang: 'ar', filters: [], start: '2026-01-01' }));
});

test('a written payload is readable and expires at the ttl', () => {
  clearDashboardCache();
  const key = dashboardKey({ filters: [{ field: 'branch', value: 'A' }] });
  writeDashboard(key, payload, 1000);
  assert.equal(readDashboard(key, 1000 + DASHBOARD_CACHE_TTL_MS - 1), payload);
  assert.equal(readDashboard(key, 1000 + DASHBOARD_CACHE_TTL_MS + 1), null);
  assert.equal(dashboardCacheSize(), 0);
});

test('an unavailable source is never cached', () => {
  clearDashboardCache();
  const key = dashboardKey({});
  writeDashboard(key, { status: 'SOURCE_UNAVAILABLE' });
  assert.equal(readDashboard(key), null);
});

test('the store stays bounded', () => {
  clearDashboardCache();
  for (let index = 0; index < 40; index += 1) {
    writeDashboard(dashboardKey({ filters: [{ field: 'branch', value: String(index) }] }), payload);
  }
  assert.ok(dashboardCacheSize() <= 24);
});

test('clearing on sign-out empties the store', () => {
  writeDashboard(dashboardKey({}), payload);
  clearDashboardCache();
  assert.equal(dashboardCacheSize(), 0);
});

test('interaction p50 and p95 use measured samples only', () => {
  const samples = [
    { kind: 'drilldown-click', ms: 10 },
    { kind: 'drilldown-click', ms: 20 },
    { kind: 'drilldown-click', ms: 30 },
    { kind: 'drilldown-click', ms: 40 },
    { kind: 'drilldown-click', ms: 50 },
    { kind: 'filter-change', ms: 999 },
    { kind: 'drilldown-click', ms: -1 },
  ];
  assert.deepEqual(summarizeInteractions(samples), { count: 5, p50: 30, p95: 50 });
  assert.deepEqual(summarizeInteractions([]), { count: 0, p50: null, p95: null });
});
