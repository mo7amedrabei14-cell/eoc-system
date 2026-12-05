// Microphone recording that does not depend on the Web Speech API.
//
// The old flow relied on `webkitSpeechRecognition`, which in embedded Chromium
// performs recognition on a remote service that is frequently unreachable: the
// control appeared to start, then failed with a network error. Recording is a
// local capability, so this module captures audio with MediaRecorder and leaves
// transcription to the server. Nothing here touches the network.

export const MAX_RECORDING_MS = 90_000;
export const MIN_RECORDING_MS = 300;

const PREFERRED_TYPES = [
  'audio/webm;codecs=opus',
  'audio/webm',
  'audio/ogg;codecs=opus',
  'audio/mp4',
];

/** First container the current browser can actually encode. */
export function pickMimeType(MediaRecorderImpl) {
  if (!MediaRecorderImpl || typeof MediaRecorderImpl.isTypeSupported !== 'function') {
    return '';
  }
  return PREFERRED_TYPES.find((type) => MediaRecorderImpl.isTypeSupported(type)) || '';
}

/** `m:ss` for the recording timer. */
export function formatDuration(milliseconds) {
  const total = Math.max(0, Math.floor((Number(milliseconds) || 0) / 1000));
  const minutes = Math.floor(total / 60);
  const seconds = total % 60;
  return `${minutes}:${String(seconds).padStart(2, '0')}`;
}

/** Stable codes the UI translates, instead of raw DOMException names. */
export function recorderErrorCode(error) {
  const name = String(error?.name || error?.code || '');
  if (name === 'NotAllowedError' || name === 'SecurityError' || name === 'PermissionDeniedError') {
    return 'permission_denied';
  }
  if (name === 'NotFoundError' || name === 'DevicesNotFoundError' || name === 'OverconstrainedError') {
    return 'no_microphone';
  }
  if (name === 'NotReadableError' || name === 'TrackStartError') return 'device_busy';
  if (name === 'AbortError') return 'aborted';
  if (name === 'insecure_context') return 'insecure_context';
  if (name === 'unsupported') return 'unsupported';
  return 'unknown';
}

/**
 * One press-to-talk session.
 *
 * `start()` resolves once the device is capturing; `stop()` resolves with the
 * recorded Blob (or rejects with a recorder error code). `cancel()` discards the
 * audio and always releases the device.
 */
export class VoiceRecorder {
  constructor({ mediaDevices, MediaRecorderImpl, AudioContextImpl, mimeType = '' } = {}) {
    this.mediaDevices = mediaDevices
      ?? (typeof navigator !== 'undefined' ? navigator.mediaDevices : undefined);
    this.MediaRecorderImpl = MediaRecorderImpl
      ?? (typeof window !== 'undefined' ? window.MediaRecorder : undefined);
    this.AudioContextImpl = AudioContextImpl
      ?? (typeof window !== 'undefined' ? window.AudioContext || window.webkitAudioContext : undefined);
    this.preferredType = mimeType;

    this.stream = null;
    this.recorder = null;
    this.chunks = [];
    this.startedAt = 0;
    this.mimeType = '';
    this.cancelled = false;
    this._stopPromise = null;
    this._analyser = null;
    this._audioContext = null;
  }

  get isRecording() {
    return Boolean(this.recorder) && this.recorder.state === 'recording';
  }

  get elapsedMs() {
    return this.startedAt ? Date.now() - this.startedAt : 0;
  }

  async start() {
    if (!this.mediaDevices || typeof this.mediaDevices.getUserMedia !== 'function') {
      throw Object.assign(new Error('microphone unavailable'), { name: 'insecure_context' });
    }
    if (typeof this.MediaRecorderImpl !== 'function' && typeof this.MediaRecorderImpl !== 'object') {
      throw Object.assign(new Error('recorder unavailable'), { name: 'unsupported' });
    }
    this.cancelled = false;
    this.chunks = [];
    this.stream = await this.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 },
      video: false,
    });

    const type = this.preferredType || pickMimeType(this.MediaRecorderImpl);
    this.mimeType = type || 'audio/webm';
    this.recorder = type
      ? new this.MediaRecorderImpl(this.stream, { mimeType: type })
      : new this.MediaRecorderImpl(this.stream);

    this.recorder.ondataavailable = (event) => {
      if (event?.data && event.data.size > 0) this.chunks.push(event.data);
    };
    this.recorder.start(250);
    this.startedAt = Date.now();
    this._attachMeter();
    return { mimeType: this.mimeType };
  }

  /** Current input level (0..1) for the live meter; null when unavailable. */
  level() {
    if (!this._analyser) return null;
    const buffer = new Uint8Array(this._analyser.frequencyBinCount);
    this._analyser.getByteTimeDomainData(buffer);
    let peak = 0;
    for (let index = 0; index < buffer.length; index += 1) {
      peak = Math.max(peak, Math.abs(buffer[index] - 128) / 128);
    }
    return Math.min(1, peak);
  }

  stop() {
    if (!this.recorder) {
      return Promise.reject(Object.assign(new Error('not recording'), { name: 'AbortError' }));
    }
    if (this._stopPromise) return this._stopPromise;
    const recorder = this.recorder;
    const chunks = this.chunks;
    const type = this.mimeType;

    this._stopPromise = new Promise((resolve, reject) => {
      const finish = () => {
        // Read the clock before releasing the session: release clears it.
        const durationMs = this.elapsedMs;
        this._release();
        if (this.cancelled) {
          resolve({ blob: null, durationMs, cancelled: true });
          return;
        }
        const blob = new Blob(chunks, { type });
        if (!blob.size) {
          reject(Object.assign(new Error('empty recording'), { name: 'empty' }));
          return;
        }
        if (durationMs < MIN_RECORDING_MS) {
          reject(Object.assign(new Error('recording too short'), { name: 'too_short' }));
          return;
        }
        resolve({ blob, durationMs, cancelled: false, mimeType: type });
      };
      try {
        recorder.onstop = finish;
        recorder.stop();
      } catch {
        finish();
      }
    });
    return this._stopPromise;
  }

  cancel() {
    this.cancelled = true;
    this.chunks = [];
    try {
      if (this.recorder && this.recorder.state !== 'inactive') this.recorder.stop();
    } catch {
      // Nothing to stop.
    }
    this._release();
  }

  _attachMeter() {
    try {
      if (!this.AudioContextImpl || !this.stream) return;
      this._audioContext = new this.AudioContextImpl();
      const source = this._audioContext.createMediaStreamSource(this.stream);
      this._analyser = this._audioContext.createAnalyser();
      this._analyser.fftSize = 512;
      source.connect(this._analyser);
    } catch {
      this._analyser = null;
    }
  }

  _release() {
    this.recorder = null;
    this.startedAt = 0;
    this._stopPromise = null;
    try {
      this._audioContext?.close?.();
    } catch {
      // Already closed.
    }
    this._audioContext = null;
    this._analyser = null;
    try {
      this.stream?.getTracks?.().forEach((track) => track.stop());
    } catch {
      // Track already ended.
    }
    this.stream = null;
  }
}

export default VoiceRecorder;
