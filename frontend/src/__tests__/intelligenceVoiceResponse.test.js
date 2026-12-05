import test from 'node:test';
import assert from 'node:assert/strict';
import {
  getSpeechLanguage,
  selectPreferredFemaleVoice,
  speakResponseForInput,
  shouldSpeakResponse,
  waitForFemaleVoice,
} from '../intelligence/voiceResponse.js';

test('typed messages never request speech and voice messages do', () => {
  assert.equal(shouldSpeakResponse('text'), false);
  assert.equal(shouldSpeakResponse(undefined), false);
  assert.equal(shouldSpeakResponse('voice'), true);
});

test('speech locale follows the response text for English and Egyptian Arabic', () => {
  assert.equal(getSpeechLanguage('Task count is 4', 'ar'), 'en');
  assert.equal(getSpeechLanguage('عدد المهام ٤', 'en'), 'ar');
  assert.equal(getSpeechLanguage('42', 'en'), 'en');
});

test('typed responses never invoke TTS; voice requires a matching female voice', () => {
  const spoken = [];
  const speak = (text) => {
    spoken.push(text);
    return true;
  };

  assert.equal(speakResponseForInput('text', 'typed answer', speak, true), false);
  assert.deepEqual(spoken, []);
  assert.equal(speakResponseForInput('voice', 'unavailable Arabic voice', speak, false), false);
  assert.deepEqual(spoken, []);
  assert.equal(speakResponseForInput('voice', 'spoken answer', speak, true), true);
  assert.deepEqual(spoken, ['spoken answer']);
});

test('voice preference selects natural Egyptian Arabic and female English voices', () => {
  const voices = [
    { name: 'Microsoft David Desktop', lang: 'en-US', gender: 'male' },
    { name: 'Microsoft Zira Desktop', lang: 'en-US', gender: 'female' },
    { name: 'Microsoft Jenny Online (Natural)', lang: 'en-US' },
    { name: 'Microsoft Salma Online (Natural)', lang: 'ar-EG' },
    { name: 'Arabic Male', lang: 'ar-EG', gender: 'male' },
  ];

  assert.equal(selectPreferredFemaleVoice(voices, 'ar')?.name, 'Microsoft Salma Online (Natural)');
  assert.equal(selectPreferredFemaleVoice(voices, 'en')?.name, 'Microsoft Jenny Online (Natural)');
  assert.equal(selectPreferredFemaleVoice(voices, 'fr'), null);
});

test('does not select a known male voice when no female voice is available', () => {
  assert.equal(
    selectPreferredFemaleVoice([{ name: 'Arabic Male', lang: 'ar-EG', gender: 'male' }], 'ar'),
    null
  );
});

test('waits for delayed browser voices and never resolves a male fallback', async () => {
  let voices = [];
  const handlers = new Map();
  const synthesis = {
    getVoices: () => voices,
    addEventListener: (name, handler) => handlers.set(name, handler),
    removeEventListener: (name) => handlers.delete(name),
  };
  const pending = waitForFemaleVoice(synthesis, 'ar', 100);
  voices = [{ name: 'Microsoft Hoda', lang: 'ar-EG' }];
  handlers.get('voiceschanged')();
  assert.equal((await pending)?.name, 'Microsoft Hoda');
  assert.equal(handlers.has('voiceschanged'), false);

  const unavailable = await waitForFemaleVoice(
    {
      getVoices: () => [{ name: 'Arabic Male', lang: 'ar-EG', gender: 'male' }],
    },
    'ar',
    1
  );
  assert.equal(unavailable, null);
});
