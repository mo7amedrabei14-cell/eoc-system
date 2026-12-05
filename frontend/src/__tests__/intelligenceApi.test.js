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

test('audio transcription sends external consent only after it is requested', async () => {
  const originalFetch = globalThis.fetch;
  const requests = [];
  globalThis.fetch = async (_url, options) => {
    requests.push(options);
    return { ok: true, text: async () => JSON.stringify({ text: 'question' }) };
  };

  try {
    const recording = new Blob(['audio'], { type: 'audio/webm' });
    await intelligenceApi.transcribe(recording, { language: 'ar' });
    await intelligenceApi.transcribe(recording, { language: 'ar', consentExternal: true });
    assert.equal(requests[0].headers['X-Voice-External-Consent'], undefined);
    assert.equal(requests[1].headers['X-Voice-External-Consent'], 'true');
  } finally {
    globalThis.fetch = originalFetch;
  }
});
