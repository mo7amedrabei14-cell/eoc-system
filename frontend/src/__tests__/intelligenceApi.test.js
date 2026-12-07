import test from 'node:test';
import assert from 'node:assert/strict';
import { intelligenceApi } from '../intelligence/api.js';

test('dashboard forwards AbortSignal to the request', async () => {
  const originalFetch = globalThis.fetch;
  const controller = new AbortController();
  let requestOptions;
  globalThis.fetch = async (_url, options) => {
    requestOptions = options;
    return {
      ok: true,
      text: async () => JSON.stringify({ status: 'SUCCESS' }),
    };
  };

  try {
    await intelligenceApi.dashboard({ lang: 'en', signal: controller.signal });
    assert.equal(requestOptions.signal, controller.signal);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test('drilldown forwards AbortSignal without serializing it into the request body', async () => {
  const originalFetch = globalThis.fetch;
  const controller = new AbortController();
  let requestOptions;
  globalThis.fetch = async (_url, options) => {
    requestOptions = options;
    return { ok: true, text: async () => JSON.stringify({ status: 'SUCCESS' }) };
  };

  try {
    await intelligenceApi.drilldown({
      metric: 'tasks_count',
      dimension: 'branch',
      value: 'Cairo',
      start: '2026-11-01',
      end: '2026-11-30',
      signal: controller.signal,
    });
    assert.equal(requestOptions.signal, controller.signal);
    assert.deepEqual(JSON.parse(requestOptions.body), {
      metric: 'tasks_count', dimension: 'branch', value: 'Cairo',
      start: '2026-11-01', end: '2026-11-30',
    });
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test('askStream reports progress and resolves only with the complete answer', async () => {
  const originalFetch = globalThis.fetch;
  const progress = [];
  const encoder = new TextEncoder();
  globalThis.fetch = async () => new Response(
    new ReadableStream({
      start(controller) {
        controller.enqueue(encoder.encode(
          'data: {"type":"progress","stage":"analysis_completed","completed":1,"total":1}\n\n'
        ));
        controller.enqueue(encoder.encode(
          'data: {"type":"complete","result":{"answer":{"planner_status":"ready"}}}\n\n'
        ));
        controller.close();
      },
    }),
    { status: 200, headers: { 'Content-Type': 'text/event-stream' } }
  );

  try {
    const result = await intelligenceApi.askStream({ question: 'How many tasks?' }, (event) => {
      progress.push(event);
    });
    assert.deepEqual(progress.map((event) => event.stage), ['analysis_completed']);
    assert.equal(result.answer.planner_status, 'ready');
  } finally {
    globalThis.fetch = originalFetch;
  }
});

// Speech input was removed with the external transcription service. The client
// must not expose it at all, not even as a disabled capability.
test('the intelligence client exposes no speech capability', () => {
  assert.equal(intelligenceApi.transcribe, undefined);
  assert.equal(intelligenceApi.voiceStatus, undefined);
});
