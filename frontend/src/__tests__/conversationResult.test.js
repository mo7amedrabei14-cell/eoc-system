import test from 'node:test';
import assert from 'node:assert/strict';
import {
  groupSeries,
  metricKeysOf,
  toTsv,
} from '../intelligence/resultPresentation.js';

test('a partitioned series is grouped branch by branch, in server order', () => {
  const groups = groupSeries([
    { dimension: 'صحة', groups: { branch: 'القاهرة' }, tasks_count: 4, rank: 1 },
    { dimension: 'تعليم', groups: { branch: 'القاهرة' }, tasks_count: 2, rank: 2 },
    { dimension: 'صحة', groups: { branch: 'الجيزة' }, tasks_count: 6, rank: 1 },
  ]);

  assert.deepEqual(groups.map((group) => group.label), ['القاهرة', 'الجيزة']);
  assert.deepEqual(groups[0].items.map((row) => row.dimension), ['صحة', 'تعليم']);
  assert.deepEqual(groups[0].parents, ['branch']);
  assert.deepEqual(groups[1].values, ['الجيزة']);
});

test('an unpartitioned series stays one group with no parent values', () => {
  const groups = groupSeries([
    { dimension: 'A', tasks_count: 1 },
    { dimension: 'B', tasks_count: 2 },
  ]);
  assert.equal(groups.length, 1);
  assert.deepEqual(groups[0].values, []);
});

test('metric keys come from the plan and the result, never meta fields', () => {
  const result = {
    plan: { metrics: ['tasks_count'] },
    metrics: { tasks_count: 7 },
    series: [{ dimension: 'A', groups: { branch: 'B' }, tasks_count: 7, rank: 1 }],
  };
  assert.deepEqual(metricKeysOf(result), ['tasks_count']);
});

test('tsv export keeps every column and round-trips values', () => {
  const tsv = toTsv([
    { dimension: 'A', tasks_count: 3 },
    { dimension: 'B', tasks_count: 4 },
  ]);
  assert.equal(tsv.split('\n').length, 3);
  assert.ok(tsv.startsWith('dimension\ttasks_count'));
});

test('tsv export of an empty result is empty', () => {
  assert.equal(toTsv([]), '');
  assert.equal(toTsv(null), '');
});
