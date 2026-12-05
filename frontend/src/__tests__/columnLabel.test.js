import assert from 'node:assert/strict';
import test from 'node:test';
import { columnLabel } from '../intelligence/studio/content.js';

test('metric columns from result rows get their Arabic label', () => {
  assert.equal(columnLabel('tasks count', 'ar'), 'المهام');
  assert.equal(columnLabel('tasks_count', 'ar'), 'المهام');
  assert.equal(columnLabel('tasks count', 'en'), 'Tasks');
});

test('dimension columns use the catalog label, and the generic field is named', () => {
  assert.equal(columnLabel('activity_classification', 'ar'), 'تصنيف النشاط');
  assert.equal(columnLabel('dimension', 'ar'), 'البُعد');
  assert.equal(columnLabel('dimension', 'en'), 'Field');
});

test('an unknown column is made readable, never left as an identifier', () => {
  assert.equal(columnLabel('some_new_field', 'en'), 'some new field');
});
