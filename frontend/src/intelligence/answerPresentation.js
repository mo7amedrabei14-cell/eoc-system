export function getAnalysisSections(answer) {
  if (!Array.isArray(answer?.analyses)) return [];
  return answer.analyses.map((analysis) => ({
    id: analysis.id,
    intent: analysis.intent,
    plan: analysis.plan,
    result: analysis.result || null,
  }));
}

export function getClarificationQuestions(clarifications) {
  if (!Array.isArray(clarifications)) return [];
  return clarifications
    .map((item) => (typeof item === 'string' ? item : item?.question))
    .filter((question) => typeof question === 'string' && question.length > 0);
}
