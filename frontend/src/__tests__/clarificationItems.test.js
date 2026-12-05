import assert from 'node:assert/strict';
import test from 'node:test';
import { clarificationAnswerText, clarificationItems } from '../intelligence/resultPresentation.js';

test('structured clarification_details win over the legacy string list', () => {
  const answer = {
    clarifications: ['Which field?'],
    clarification_details: [
      {
        question: 'Which field?',
        expected_type: 'categorical_dimension_value',
        available_dimensions: ['activity_type', 'activity_classification'],
        selected_dimension: 'activity_classification',
      },
    ],
  };
  const items = clarificationItems(answer);
  assert.equal(items.length, 1);
  assert.equal(items[0].question, 'Which field?');
  assert.deepEqual(items[0].available_dimensions, ['activity_type', 'activity_classification']);
});

test('a string-only clarification is normalised to a question object', () => {
  assert.deepEqual(clarificationItems({ clarifications: ['Name the field.'] }), [
    { question: 'Name the field.' },
  ]);
});

test('empty, blank and malformed entries never render an empty confirmation card', () => {
  assert.deepEqual(clarificationItems({}), []);
  assert.deepEqual(clarificationItems(null), []);
  assert.deepEqual(clarificationItems({ clarification_details: [{ question: '   ' }] }), []);
  assert.deepEqual(clarificationItems({ clarifications: [null, 42, { question: '' }] }), []);
});
