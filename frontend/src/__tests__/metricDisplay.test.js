import test from 'node:test';
import assert from 'node:assert/strict';
import { displayMetrics } from '../intelligence/resultPresentation.js';

const labels = {
  tasks_count: 'المهام',
  task_count: 'المهام',
  participants_total: 'المشاركون',
  records_total: 'السجلات',
};

test('one figure is rendered once even when two metric ids share a label', () => {
  // Regression: the studio showed 41,788 twice because `tasks_count` and its
  // alias were both present in result.metrics and both titled "المهام".
  const metrics = displayMetrics(
    { metrics: { tasks_count: 41788, task_count: 41788 } },
    (key) => labels[key] || key
  );
  assert.equal(metrics.length, 1);
  assert.equal(metrics[0].value, 41788);
});

test('distinct metrics with different figures are all kept in order', () => {
  const metrics = displayMetrics(
    { metrics: { tasks_count: 41788, participants_total: 1200, records_total: 41788 } },
    (key) => labels[key] || key
  );
  assert.deepEqual(metrics.map((item) => item.key), ['tasks_count', 'participants_total']);
});

test('non numeric and empty values are not displayed', () => {
  const metrics = displayMetrics(
    { metrics: { tasks_count: null, participants_total: 'n/a', volunteers_total: 5 } },
    (key) => labels[key] || key
  );
  assert.deepEqual(metrics.map((item) => item.key), ['volunteers_total']);
});
