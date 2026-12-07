import { useEffect, useRef, useState } from 'react';
import { motion } from 'framer-motion';
import { IconCheck } from './icons';
import { EASE } from './motion';

// Only stages the backend actually emits are shown. `accepted` is the client
// hand-off, everything else comes from the SSE progress event's `stage` field.
const STEPS = [
  { id: 'understand', stages: ['accepted', 'business_glossary_lookup'], key: 'stageAccepted' },
  { id: 'plan', stages: ['planning', 'structured_plan_validation'], key: 'stagePlanning' },
  { id: 'validate', stages: ['validating'], key: 'stageValidating' },
  { id: 'execute', stages: ['executing', 'not_executed'], key: 'stageExecuting' },
  { id: 'complete', stages: ['complete'], key: 'stageComplete' },
];

function stepIndex(stageName) {
  const found = STEPS.findIndex((step) => step.stages.includes(stageName));
  return found === -1 ? 0 : found;
}

export default function ProgressTrail({ stage, t }) {
  const [elapsed, setElapsed] = useState(0);
  // The clock is read in an effect, never during render, so a re-render cannot
  // move the start time.
  const startedAt = useRef(0);
  const active = stepIndex(stage?.stage);
  const failed = stage?.stage === 'not_executed' || stage?.status === 'FAILED';

  useEffect(() => {
    startedAt.current = Date.now();
    const timer = window.setInterval(() => setElapsed(Date.now() - startedAt.current), 250);
    return () => window.clearInterval(timer);
  }, []);

  const progress = ((active + (stage?.stage === 'complete' ? 1 : 0.45)) / STEPS.length) * 100;
  const execution = stage?.total ? ` ${stage.completed ?? 0}/${stage.total}` : '';

  return (
    <div className="st-progress" role="status" aria-live="polite">
      <div className="st-progress__top">
        <span className="st-progress__label">
          <span className="st-pulse" aria-hidden="true" />
          {failed ? t.stageFailed : t[STEPS[active].key]}
          {stage?.stage === 'executing' ? execution : ''}
        </span>
        <span className="st-progress__time">{(elapsed / 1000).toFixed(1)}s</span>
      </div>
      <div className="st-progress__track" aria-hidden="true">
        <motion.span
          className={`st-progress__fill ${failed ? 'is-failed' : ''}`}
          initial={false}
          animate={{ scaleX: Math.max(0.04, Math.min(1, progress / 100)) }}
          transition={{ duration: 0.6, ease: EASE }}
          style={{ transformOrigin: '0% 50%' }}
        />
      </div>
      <ol className="st-progress__steps">
        {STEPS.map((step, index) => {
          const done = index < active || stage?.stage === 'complete';
          const current = index === active && stage?.stage !== 'complete';
          return (
            <li key={step.id} className={`${done ? 'is-done' : ''} ${current ? 'is-current' : ''}`}>
              <span className="st-progress__dot" aria-hidden="true">
                {done ? <IconCheck size={11} /> : null}
              </span>
              {t[step.key]}
            </li>
          );
        })}
      </ol>
    </div>
  );
}
