import test from 'node:test';
import assert from 'node:assert/strict';
import {
  MIN_RECORDING_MS,
  VoiceRecorder,
  formatDuration,
  pickMimeType,
  recorderErrorCode,
} from '../intelligence/voiceRecorder.js';

class FakeTrack {
  constructor() { this.stopped = false; }
  stop() { this.stopped = true; }
}

class FakeStream {
  constructor() { this.track = new FakeTrack(); }
  getTracks() { return [this.track]; }
}

class FakeMediaRecorder {
  static isTypeSupported(type) { return type === 'audio/webm;codecs=opus'; }
  constructor(stream, options = {}) {
    this.stream = stream;
    this.mimeType = options.mimeType || '';
    this.state = 'inactive';
  }
  start() { this.state = 'recording'; }
  stop() {
    this.state = 'inactive';
    this.ondataavailable?.({ data: new Blob(['audio'], { type: this.mimeType || 'audio/webm' }) });
    this.onstop?.();
  }
}

function makeDevices(overrides = {}) {
  return {
    getUserMedia: async () => new FakeStream(),
    ...overrides,
  };
}

test('duration is formatted as m:ss', () => {
  assert.equal(formatDuration(0), '0:00');
  assert.equal(formatDuration(9_000), '0:09');
  assert.equal(formatDuration(75_000), '1:15');
});

test('the first supported container is chosen', () => {
  assert.equal(pickMimeType(FakeMediaRecorder), 'audio/webm;codecs=opus');
  assert.equal(pickMimeType(undefined), '');
  assert.equal(pickMimeType(class { static isTypeSupported() { return false; } }), '');
});

test('microphone failures map to stable UI codes', () => {
  assert.equal(recorderErrorCode({ name: 'NotAllowedError' }), 'permission_denied');
  assert.equal(recorderErrorCode({ name: 'NotFoundError' }), 'no_microphone');
  assert.equal(recorderErrorCode({ name: 'NotReadableError' }), 'device_busy');
  assert.equal(recorderErrorCode({ name: 'SecurityError' }), 'permission_denied');
  assert.equal(recorderErrorCode({ name: 'unsupported' }), 'unsupported');
  assert.equal(recorderErrorCode({ name: 'Whatever' }), 'unknown');
});

test('starting and stopping returns the recorded blob', async () => {
  const recorder = new VoiceRecorder({
    mediaDevices: makeDevices(),
    MediaRecorderImpl: FakeMediaRecorder,
  });
  await recorder.start();
  assert.equal(recorder.isRecording, true);
  // Pretend the clip is long enough for the minimum-duration guard.
  recorder.startedAt = Date.now() - (MIN_RECORDING_MS + 200);

  const outcome = await recorder.stop();
  assert.equal(outcome.cancelled, false);
  assert.equal(outcome.mimeType, 'audio/webm;codecs=opus');
  assert.ok(outcome.blob.size > 0);
  assert.equal(recorder.isRecording, false);
});

test('cancelling releases the microphone and discards audio', async () => {
  const stream = new FakeStream();
  const recorder = new VoiceRecorder({
    mediaDevices: { getUserMedia: async () => stream },
    MediaRecorderImpl: FakeMediaRecorder,
  });
  await recorder.start();
  recorder.cancel();
  assert.equal(stream.track.stopped, true);
  assert.equal(recorder.isRecording, false);
});

test('a permission denial is surfaced, not swallowed', async () => {
  const recorder = new VoiceRecorder({
    mediaDevices: {
      getUserMedia: async () => {
        throw Object.assign(new Error('denied'), { name: 'NotAllowedError' });
      },
    },
    MediaRecorderImpl: FakeMediaRecorder,
  });
  await assert.rejects(recorder.start(), (error) => {
    assert.equal(recorderErrorCode(error), 'permission_denied');
    return true;
  });
});

test('a missing mediaDevices api is reported as an insecure context', async () => {
  const recorder = new VoiceRecorder({
    mediaDevices: undefined,
    MediaRecorderImpl: FakeMediaRecorder,
  });
  await assert.rejects(recorder.start(), (error) => {
    assert.equal(recorderErrorCode(error), 'insecure_context');
    return true;
  });
});

test('a stop without an active recorder rejects instead of hanging', async () => {
  const recorder = new VoiceRecorder({
    mediaDevices: makeDevices(),
    MediaRecorderImpl: FakeMediaRecorder,
  });
  await assert.rejects(recorder.stop());
});
