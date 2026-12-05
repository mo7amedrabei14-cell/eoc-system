// Client for /api/intelligence. Uses the same token storage as the rest of the
// dashboard (sessionStorage first, then localStorage).
import BASE from '../apiBase.js';

const PREFIX = '/api/intelligence';

function accessToken() {
  try {
    return sessionStorage.getItem('access_token') || localStorage.getItem('access_token') || '';
  } catch {
    return '';
  }
}

export class ApiError extends Error {
  constructor(status, payload) {
    const detail = payload && payload.detail;
    const message =
      (detail && (detail.message || detail.code)) ||
      (typeof detail === 'string' ? detail : '') ||
      `HTTP ${status}`;
    super(message);
    this.status = status;
    this.code = detail && detail.code;
    this.payload = payload;
  }
}

async function request(path, { method = 'GET', body, signal } = {}) {
  const headers = { Accept: 'application/json' };
  const token = accessToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers['Content-Type'] = 'application/json';

  const response = await fetch(`${BASE}${PREFIX}${path}`, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
    signal,
  });

  const text = await response.text();
  let payload = null;
  if (text) {
    try {
      payload = JSON.parse(text);
    } catch {
      payload = { detail: text };
    }
  }
  if (!response.ok) throw new ApiError(response.status, payload);
  return payload;
}

async function askStream(payload, onProgress, { signal } = {}) {
  const headers = {
    Accept: 'text/event-stream',
    'Content-Type': 'application/json',
  };
  const token = accessToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  const response = await fetch(`${BASE}${PREFIX}/ask/stream`, {
    method: 'POST',
    headers,
    body: JSON.stringify(payload),
    signal,
  });
  if (!response.ok) {
    const text = await response.text();
    let responsePayload;
    try {
      responsePayload = text ? JSON.parse(text) : null;
    } catch {
      responsePayload = { detail: text };
    }
    throw new ApiError(response.status, responsePayload);
  }
  if (!response.body?.getReader) {
    throw new Error('Streaming responses are not supported by this browser.');
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  let result = null;
  const consume = (frame) => {
    const data = frame
      .split(/\r?\n/)
      .filter((line) => line.startsWith('data:'))
      .map((line) => line.slice(5).trimStart())
      .join('\n');
    if (!data) return;
    const event = JSON.parse(data);
    if (event.type === 'progress') onProgress?.(event);
    else if (event.type === 'error') {
      throw new ApiError(event.status || 500, { detail: event.detail });
    } else if (event.type === 'complete') result = event.result;
  };

  try {
    while (true) {
      const { value, done } = await reader.read();
      buffer = (buffer + decoder.decode(value || new Uint8Array(), { stream: !done }))
        .replace(/\r\n/g, '\n')
        .replace(/\r/g, '\n');
      let boundary = buffer.indexOf('\n\n');
      while (boundary !== -1) {
        consume(buffer.slice(0, boundary).replace(/\r$/, ''));
        buffer = buffer.slice(boundary + 2);
        boundary = buffer.indexOf('\n\n');
      }
      if (done) break;
    }
    if (buffer.trim()) consume(buffer);
  } finally {
    reader.releaseLock();
  }
  if (result === null) throw new Error('The streaming response ended without a final answer.');
  return result;
}

async function transcribeAudio(blob, { language = 'ar', signal, consentExternal = false } = {}) {
  const headers = {
    Accept: 'application/json',
    'Content-Type': (blob && blob.type) || 'audio/webm',
  };
  const token = accessToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  if (consentExternal) headers['X-Voice-External-Consent'] = 'true';
  const response = await fetch(
    `${BASE}${PREFIX}/voice/transcribe?language=${encodeURIComponent(language)}`,
    { method: 'POST', headers, body: blob, signal }
  );
  const text = await response.text();
  let payload = null;
  if (text) {
    try {
      payload = JSON.parse(text);
    } catch {
      payload = { detail: text };
    }
  }
  if (!response.ok) throw new ApiError(response.status, payload);
  return payload;
}

export const intelligenceApi = {
  status: () => request('/status'),
  voiceStatus: () => request('/voice/status'),
  transcribe: transcribeAudio,
  catalog: (lang = 'ar') => request(`/catalog?lang=${lang}`),
  dashboard: (params) => {
    const search = new URLSearchParams();
    if (params?.lang) search.set('lang', params.lang);
    if (params?.preset) search.set('preset', params.preset);
    if (params?.start) search.set('start', params.start);
    if (params?.end) search.set('end', params.end);
    (params?.filters || []).forEach((filter) => {
      if (filter && filter.field && filter.value !== undefined && filter.value !== null) {
        search.append('filter', `${filter.field}=${filter.value}`);
      }
    });
    const query = search.toString();
    return request(`/dashboard${query ? `?${query}` : ''}`, { signal: params?.signal });
  },
  ask: (payload) => request('/ask', { method: 'POST', body: payload }),
  askStream,
  drilldown: (payload = {}) => {
    const { signal, ...body } = payload;
    return request('/drilldown', { method: 'POST', body, signal });
  },
  conversations: () => request('/conversations'),
  conversation: (id) => request(`/conversations/${encodeURIComponent(id)}`),

  owner: {
    overview: () => request('/owner/overview'),
    setSource: (payload) => request('/owner/source', { method: 'POST', body: payload }),
    tabs: (spreadsheetId) =>
      request('/owner/tabs', {
        method: 'POST',
        body: spreadsheetId ? { spreadsheet_id: spreadsheetId } : {},
      }),
    // Owner-only read-only Drive metadata: files the connected grant can see.
    spreadsheets: ({ q = '', pageToken = '' } = {}) => {
      const search = new URLSearchParams();
      if (q) search.set('q', q);
      if (pageToken) search.set('page_token', pageToken);
      const query = search.toString();
      return request(`/owner/google/spreadsheets${query ? `?${query}` : ''}`);
    },
    sync: () => request('/owner/sync', { method: 'POST' }),
    history: () => request('/owner/history'),
    quality: () => request('/owner/quality'),
    audit: () => request('/owner/audit'),
    metrics: () => request('/owner/metrics'),
    glossary: () => request('/owner/glossary'),
    glossaryRevisions: (id) => request(`/owner/glossary/${encodeURIComponent(id)}/revisions`),
    saveGlossaryDefinition: (payload) => request('/owner/glossary', { method: 'POST', body: payload }),
    toggleMetric: (id, enabled, note = '') =>
      request(`/owner/metrics/${encodeURIComponent(id)}`, {
        method: 'POST',
        body: { enabled, note },
      }),
    authorizeUrl: () => request('/owner/google/authorize-url'),
    discovery: (schema = '') =>
      request(`/owner/discovery${schema ? `?schema=${encodeURIComponent(schema)}` : ''}`),
  },
};

export default intelligenceApi;
