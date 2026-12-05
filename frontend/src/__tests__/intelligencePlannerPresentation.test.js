import test from 'node:test';
import assert from 'node:assert/strict';
import {
  getAnalysisSections,
  getClarificationQuestions,
} from '../intelligence/answerPresentation.js';

test('planner presentation preserves every analysis and its result independently', () => {
  const first = { metrics: { tasks_count: 7 }, series: [] };
  const second = { metrics: { service_counts_total: 12 }, series: [] };
  const sections = getAnalysisSections({
    analyses: [
      { id: 'A1', intent: 'aggregate', result: first },
      { id: 'A2', intent: 'rank', result: second },
    ],
  });

  assert.deepEqual(sections.map(({ id, intent }) => [id, intent]), [
    ['A1', 'aggregate'],
    ['A2', 'rank'],
  ]);
  assert.equal(sections[0].result, first);
  assert.equal(sections[1].result, second);
});

test('planner presentation handles unexecuted analyses and structured clarifications', () => {
  const sections = getAnalysisSections({
    analyses: [{ id: 'A1', intent: 'aggregate', result: null }],
  });
  assert.equal(sections[0].result, null);
  assert.deepEqual(
    getClarificationQuestions([
      { analysis_ids: ['A1'], question: 'ما التعريف المعتمد؟' },
      'حدّد الفترة.',
      { analysis_ids: [], question: '' },
    ]),
    ['ما التعريف المعتمد؟', 'حدّد الفترة.']
  );
});
