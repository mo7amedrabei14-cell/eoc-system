import assert from 'node:assert/strict';
import test from 'node:test';
import { clarificationAnswerText } from '../intelligence/resultPresentation.js';

test('confirming the selected dimension sends the bare value the backend already scoped', () => {
  assert.equal(
    clarificationAnswerText('activity_classification', 'activity_classification', 'طارئ'),
    'طارئ'
  );
});

test('choosing another candidate names its semantic id, never a display label', () => {
  assert.equal(
    clarificationAnswerText('activity_type', 'activity_classification', 'طارئ'),
    'activity type: طارئ'
  );
  assert.equal(
    clarificationAnswerText('activity_classification', null, 'طارئ'),
    'activity classification: طارئ'
  );
});

test('an empty value never produces a confirmation payload', () => {
  assert.equal(clarificationAnswerText('activity_type', 'activity_type', '   '), '');
  assert.equal(clarificationAnswerText('activity_type', 'activity_type', null), '');
});
