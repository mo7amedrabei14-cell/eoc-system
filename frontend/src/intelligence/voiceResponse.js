const FEMALE_VOICE_MARKERS = /\b(female|woman|salma|hoda|zira|aria|jenny|samantha|victoria|karen|susan|emma|natasha|ava|joanna|sara|linda)\b/i;
const NATURAL_VOICE_MARKERS = /\b(natural|neural|online|premium)\b/i;

export function shouldSpeakResponse(inputMethod) {
  return inputMethod === 'voice';
}

export function getSpeechLanguage(text, fallbackLanguage = 'ar') {
  if (/[\u0600-\u06FF]/.test(String(text || ''))) return 'ar';
  if (/[A-Za-z]/.test(String(text || ''))) return 'en';
  return fallbackLanguage === 'en' ? 'en' : 'ar';
}

export function speakResponseForInput(inputMethod, text, speak, voiceAvailable = true) {
  if (
    !shouldSpeakResponse(inputMethod)
    || !text
    || !voiceAvailable
    || typeof speak !== 'function'
  ) return false;
  return Boolean(speak(text));
}

export function selectPreferredFemaleVoice(voices, language) {
  if (language !== 'ar' && language !== 'en') return null;
  const isArabic = language === 'ar';
  const matching = (Array.isArray(voices) ? voices : [])
    .filter((voice) => {
      const locale = String(voice?.lang || '').toLowerCase();
      return isArabic ? locale.startsWith('ar') : locale.startsWith('en');
    })
    .filter((voice) => (
      String(voice?.gender || '').toLowerCase() === 'female'
      || FEMALE_VOICE_MARKERS.test(String(voice?.name || ''))
    ))
    .map((voice, index) => {
      const locale = String(voice.lang || '').toLowerCase();
      const localeScore = isArabic
        ? (locale === 'ar-eg' ? 3 : 1)
        : (locale === 'en-us' ? 3 : locale === 'en-gb' ? 2 : 1);
      const naturalScore = NATURAL_VOICE_MARKERS.test(String(voice.name || ''))
        ? (isArabic ? 5 : 20)
        : 0;
      return { voice, index, score: localeScore * 10 + naturalScore };
    })
    .sort((left, right) => (right.score - left.score) || (left.index - right.index));

  return matching[0]?.voice || null;
}

export function waitForFemaleVoice(synthesis, language, timeoutMs = 1200) {
  if (!synthesis || typeof synthesis.getVoices !== 'function') {
    return Promise.resolve(null);
  }
  const choose = () => selectPreferredFemaleVoice(synthesis.getVoices(), language);
  const available = choose();
  if (available) return Promise.resolve(available);

  return new Promise((resolve) => {
    let settled = false;
    let timer;
    let assignedHandler = null;
    const previousHandler = synthesis.onvoiceschanged;
    const cleanup = () => {
      clearTimeout(timer);
      if (typeof synthesis.removeEventListener === 'function') {
        synthesis.removeEventListener('voiceschanged', onVoicesChanged);
      } else if (synthesis.onvoiceschanged === assignedHandler) {
        synthesis.onvoiceschanged = previousHandler || null;
      }
    };
    const finish = (voice) => {
      if (settled) return;
      settled = true;
      cleanup();
      resolve(voice || null);
    };
    const onVoicesChanged = () => {
      const voice = choose();
      if (voice) finish(voice);
    };

    if (typeof synthesis.addEventListener === 'function') {
      synthesis.addEventListener('voiceschanged', onVoicesChanged);
    } else {
      assignedHandler = (event) => {
        if (typeof previousHandler === 'function') previousHandler.call(synthesis, event);
        onVoicesChanged();
      };
      synthesis.onvoiceschanged = assignedHandler;
    }
    timer = setTimeout(() => finish(choose()), Math.max(0, timeoutMs));
    onVoicesChanged();
  });
}
