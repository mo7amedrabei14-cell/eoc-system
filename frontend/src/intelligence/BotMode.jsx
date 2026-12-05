import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import { createPortal } from 'react-dom';
import intelligenceApi from './api';
import { SPRING, SPRING_SOFT, EASE_OUT } from '../motion/tokens';
import {
  getSpeechLanguage,
  shouldSpeakResponse,
  speakResponseForInput,
  waitForFemaleVoice,
} from './voiceResponse';
import ConversationResult from './ConversationResult';
import './conversation.css';
import { VoiceRecorder, formatDuration, recorderErrorCode } from './voiceRecorder';
import {
  IconAlert,
  IconArrowDown,
  IconBack,
  IconChat,
  IconCheck,
  IconClock,
  IconClose,
  IconMic,
  IconPlus,
  IconSend,
  IconShield,
  IconSpark,
  IconStop,
  IconVolume,
  IconVolumeOff,
} from './intelIcons';

const T = {
  ar: {
    name: 'محلّل EOC',
    role: 'محلّل بيانات معتمد',
    module: 'مركز الذكاء التحليلي',
    conversationTitle: 'المحادثة',
    ready: 'جاهز للمحادثة',
    recording: 'جارٍ التسجيل',
    transcribing: 'جارٍ تحويل الكلام إلى نص',
    processing: 'جارٍ التحليل',
    speaking: 'المحلّل يتحدث',
    errorState: 'تعذّر إكمال الطلب',
    speakingHint: 'يمكنك إيقاف الصوت أو إعادة تشغيله من الشريط.',
    recordingHint: 'تحدّث الآن ثم اضغط «إيقاف» لمراجعة التسجيل قبل الإرسال.',
    thinkingHint: 'الأرقام تُحسب من النسخة المنشورة، لا تُولَّد.',
    stopSpeech: 'إيقاف الصوت',
    replay: 'إعادة التشغيل',
    exit: 'العودة إلى المؤشرات',
    newConversation: 'محادثة جديدة',
    hint: 'اسأل عن المهام، المشاركين، الخدمات، الفروع أو التطور الشهري. كل رقم من نسخة معتمدة.',
    placeholder: 'اكتب سؤالك… مثال: كم عدد المهام؟',
    followUpPlaceholder: 'اسأل متابعة… مثال: وأعلى ٣ تصنيفات لكل فرع',
    send: 'إرسال',
    thinking: 'جارٍ تحليل الطلب',
    stopSend: 'إيقاف للمراجعة',
    cancelRecording: 'إلغاء التسجيل',
    recordAgain: 'إعادة التسجيل',
    retry: 'إعادة المحاولة',
    mic: 'إدخال صوتي',
    stopMic: 'إيقاف التسجيل ومراجعته',
    audioConsentTitle: 'إرسال التسجيل للتحويل إلى نص؟',
    audioConsentBody: 'سيُرسل التسجيل إلى Groq لتحويله إلى نص. لن يُرسل قبل اختيارك ذلك.',
    transcribeRecording: 'إرسال التسجيل إلى Groq',
    transcribeRecordingLocal: 'تحويل التسجيل إلى نص',
    discardRecording: 'حذف التسجيل',
    transcriptReviewTitle: 'راجع النص قبل إرساله',
    sendTranscript: 'إرسال السؤال الصوتي',
    reviewRecording: 'التسجيل جاهز للمراجعة',
    mute: 'كتم الصوت',
    unmute: 'تشغيل الصوت',
    back: 'العودة للمؤشرات',
    snapshot: 'النسخة',
    clarify: 'للتوضيح',
    unsupportedTitle: 'طلبات غير مدعومة',
    noFemaleVoice: 'لا يتوفر صوت نسائي مناسب لهذه اللغة على هذا الجهاز؛ سيظل الرد النصي ظاهرًا.',
    voiceUnavailable: 'تحويل الكلام إلى نص غير مُهيأ على الخادم؛ يمكنك الكتابة بدلًا منه.',
    permissionDenied: 'لم يُسمح باستخدام الميكروفون. فعّل الإذن من إعدادات المتصفح ثم أعد المحاولة.',
    noMicrophone: 'لم يتم العثور على ميكروفون متصل.',
    deviceBusy: 'الميكروفون مستخدم من تطبيق آخر.',
    insecureContext: 'التسجيل الصوتي يحتاج اتصالًا آمنًا (https أو localhost).',
    unsupportedRecorder: 'هذا المتصفح لا يدعم تسجيل الصوت.',
    emptyRecording: 'لم يُسجَّل أي صوت. حاول مرة أخرى.',
    shortRecording: 'التسجيل قصير جدًا. تحدّث ثم أوقف التسجيل.',
    transcriptionFailed: 'تعذّر تحويل الكلام إلى نص. أعد المحاولة أو اكتب سؤالك.',
    tooLong: 'التسجيل أطول من الحد المسموح.',
    speechFailed: 'تعذّر تشغيل الصوت لهذا الرد.',
    emptyEyebrow: 'محادثة تحليلية',
    emptyTitle: 'اسأل سؤالًا تحليليًا حقيقيًا',
    empty: 'الإجابات تُحسب من البيانات المنشورة فقط، وتعود بالتوضيح بدل التخمين.',
    emptyFoot: 'لا يولّد النموذج SQL: التنفيذ محلي ومقيّد بالمقاييس المعتمدة.',
    heroMic: 'ابدأ بالسؤال صوتيًا',
    heroMicStop: 'أوقف التسجيل وأرسل',
    heroStopPlayback: 'إيقاف قراءة الإجابة',
    heroStates: { idle: 'جاهز للاستماع', listening: 'أستمع إليك', thinking: 'أحلل السؤال', speaking: 'أقرأ الإجابة بصوت' },
    composeNote: 'Enter للإرسال · Shift+Enter لسطر جديد',
    followUpNote: 'السياق محفوظ — تابع سؤالك السابق مباشرة.',
    conversationsTitle: 'المحادثات',
    conversationsHint: 'محادثاتك المحفوظة — اختر واحدة لتكمل من نفس السياق.',
    conversationsEmpty: 'لا توجد محادثات محفوظة بعد — ابدأ بسؤالك الأول.',
    historySearch: 'ابحث في عناوين المحادثات',
    noHistoryMatch: 'لا توجد محادثات بهذا العنوان.',
    conversationsLoading: 'جارٍ تحميل المحادثات…',
    historyError: 'تعذّر فتح المحادثة.',
    followUp: 'متابعة',
    close: 'إغلاق',
    suggestions: [
      'صنّفلي أعلى 3 تصنيف نشاط لكل فرع حسب عدد المهام',
      'ما توزيع الخدمات حسب التصنيف؟',
      'عدد المشاركين حسب الفرع',
    ],
    followUps: [
      'صنّفلي نفس التحليل حسب عدد المشاركين',
      'وأعلى 5 بدل 3',
      'قارنها بالشهر السابق',
    ],
    stages: {
      accepted: 'تم استلام الطلب',
      planning: 'فهم الطلب التحليلي',
      validating: 'التحقق من صلاحية الخطة',
      executing: 'تنفيذ التحليل محليًا',
      preparing: 'تجهيز النتائج والرسوم',
    },
    stageCount: 'اكتمل {completed} من {total}',
    analysisStarted: 'تنفيذ {id}',
    you: 'أنت',
    voiceMessage: 'رسالة صوتية',
    typedMessage: 'رسالة نصية',
    jumpLatest: 'أحدث الرسائل',
    scrollToLatest: 'الانتقال إلى أحدث رسالة',
    transcript: 'نص المحادثة',
    session: 'الجلسة',
    newSession: 'جلسة جديدة',
    executed: 'زمن التنفيذ',
    noChecks: 'لا يوجد بعد',
    noSnapshot: 'بانتظار أول إجابة',
    history: 'السجل',
    statusLabel: 'حالة المحادثة',
  },
  en: {
    name: 'EOC Analyst',
    role: 'Verified data analyst',
    module: 'Intelligence Center',
    conversationTitle: 'Conversation',
    ready: 'Ready',
    recording: 'Recording',
    transcribing: 'Transcribing',
    processing: 'Analyzing',
    speaking: 'Analyst speaking',
    errorState: 'Request could not complete',
    speakingHint: 'You can stop or replay the audio from the bar.',
    recordingHint: 'Speak now, then press “Stop” to review the recording.',
    thinkingHint: 'Figures are computed from the published snapshot, never generated.',
    stopSpeech: 'Stop audio',
    replay: 'Replay',
    exit: 'Back to dashboard',
    newConversation: 'New conversation',
    hint: 'Ask about tasks, participants, services, branches or the monthly trend. Every figure comes from a published snapshot.',
    placeholder: 'Ask a question… e.g. How many tasks?',
    followUpPlaceholder: 'Ask a follow-up… e.g. top 3 per branch',
    send: 'Send',
    thinking: 'Analyzing the request',
    stopSend: 'Stop and review',
    cancelRecording: 'Cancel recording',
    recordAgain: 'Record again',
    retry: 'Retry',
    mic: 'Voice input',
    stopMic: 'Stop and review recording',
    audioConsentTitle: 'Send this recording for transcription?',
    audioConsentBody: 'The recording will be sent to Groq for transcription. It will not be uploaded until you choose this.',
    transcribeRecording: 'Send recording to Groq',
    transcribeRecordingLocal: 'Transcribe recording',
    discardRecording: 'Discard recording',
    transcriptReviewTitle: 'Review the transcript before sending',
    sendTranscript: 'Send voice question',
    reviewRecording: 'Recording ready to review',
    mute: 'Mute',
    unmute: 'Unmute',
    back: 'Back to dashboard',
    snapshot: 'Snapshot',
    clarify: 'Clarification',
    unsupportedTitle: 'Unsupported requests',
    noFemaleVoice: 'No matching female voice is available on this device; the text answer remains visible.',
    voiceUnavailable: 'Speech-to-text is not configured on the server; you can type instead.',
    permissionDenied: 'Microphone permission was denied. Allow it in the browser and try again.',
    noMicrophone: 'No microphone was found.',
    deviceBusy: 'The microphone is in use by another application.',
    insecureContext: 'Recording requires a secure origin (https or localhost).',
    unsupportedRecorder: 'This browser cannot record audio.',
    emptyRecording: 'Nothing was recorded. Try again.',
    shortRecording: 'That recording was too short. Speak, then stop.',
    transcriptionFailed: 'Speech could not be transcribed. Retry or type your question.',
    tooLong: 'The recording is longer than the allowed limit.',
    speechFailed: 'This answer could not be spoken.',
    emptyEyebrow: 'Analytical conversation',
    emptyTitle: 'Ask a real analytical question',
    empty: 'Answers are computed from published data only, and come back for clarification instead of guessing.',
    emptyFoot: 'No SQL is generated: execution is local and restricted to approved metrics.',
    heroMic: 'Ask by voice',
    heroMicStop: 'Stop and send recording',
    heroStopPlayback: 'Stop answer playback',
    heroStates: { idle: 'Ready to listen', listening: 'Listening to you', thinking: 'Analyzing your question', speaking: 'Reading the answer aloud' },
    composeNote: 'Enter to send · Shift+Enter for a new line',
    followUpNote: 'Context is kept — continue from your previous question.',
    conversationsTitle: 'Conversations',
    conversationsHint: 'Your saved conversations — pick one to continue with its context.',
    conversationsEmpty: 'No saved conversations yet — start with your first question.',
    historySearch: 'Search conversation titles',
    noHistoryMatch: 'No conversations match that title.',
    conversationsLoading: 'Loading conversations…',
    historyError: 'The conversation could not be opened.',
    followUp: 'Follow-up',
    close: 'Close',
    suggestions: [
      'Rank the top 3 activity classifications per branch by task count',
      'What is the service distribution by category?',
      'Participants by branch',
    ],
    followUps: [
      'Rank the same analysis by participant count',
      'Top 5 instead of 3',
      'Compare with last month',
    ],
    stages: {
      accepted: 'Request received',
      planning: 'Interpreting the request',
      validating: 'Validating the plan',
      executing: 'Executing locally',
      preparing: 'Preparing results',
    },
    stageCount: '{completed} of {total} complete',
    analysisStarted: 'Running {id}',
    you: 'You',
    voiceMessage: 'Voice message',
    typedMessage: 'Typed message',
    jumpLatest: 'Latest messages',
    scrollToLatest: 'Jump to the latest message',
    transcript: 'Conversation transcript',
    session: 'Session',
    newSession: 'New session',
    executed: 'Execution',
    noChecks: 'None yet',
    noSnapshot: 'Awaiting the first answer',
    history: 'History',
    statusLabel: 'Conversation status',
  },
};

const COMPOSER_MAX_HEIGHT = 168;
const TURN_ENTER = {
  hidden: { opacity: 0, y: 12 },
  show: { opacity: 1, y: 0, transition: SPRING_SOFT },
};
const REDUCED_TURN = {
  hidden: { opacity: 0 },
  show: { opacity: 1, transition: { duration: 0.16 } },
};

const ERROR_COPY = {
  permission_denied: 'permissionDenied',
  no_microphone: 'noMicrophone',
  device_busy: 'deviceBusy',
  insecure_context: 'insecureContext',
  unsupported: 'unsupportedRecorder',
  empty: 'emptyRecording',
  too_short: 'shortRecording',
  aborted: 'emptyRecording',
};

function relativeStamp(value, lang) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '';
  const en = lang === 'en';
  const diff = Math.max(0, Date.now() - date.getTime());
  const minutes = Math.floor(diff / 60000);
  if (minutes < 1) return en ? 'just now' : 'الآن';
  if (minutes < 60) return en ? `${minutes}m ago` : `منذ ${minutes} د`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return en ? `${hours}h ago` : `منذ ${hours} س`;
  const days = Math.floor(hours / 24);
  if (days === 1) return en ? 'yesterday' : 'أمس';
  if (days < 7) return en ? `${days}d ago` : `منذ ${days} ي`;
  return new Intl.DateTimeFormat(en ? 'en-GB' : 'ar-EG', { day: '2-digit', month: '2-digit' }).format(date);
}

function ConversationList({ items, activeId, loadingId, loading, onSelect, t, lang, search, onSearch }) {
  const query = search.trim().toLocaleLowerCase(lang === 'en' ? 'en' : 'ar');
  const matching = items.filter((item) => String(item.title || '').toLocaleLowerCase(lang === 'en' ? 'en' : 'ar').includes(query));
  if (loading && items.length === 0) {
    return <p className="eoc-chat-history__note">{t.conversationsLoading}</p>;
  }
  return (
    <>
      <label className="eoc-chat-history__search">
        <input
          type="search"
          value={search}
          onChange={(event) => onSearch(event.target.value)}
          placeholder={t.historySearch}
          aria-label={t.historySearch}
        />
      </label>
      {items.length === 0 ? <p className="eoc-chat-history__note">{t.conversationsEmpty}</p> : null}
      {items.length > 0 && matching.length === 0 ? <p className="eoc-chat-history__note">{t.noHistoryMatch}</p> : null}
      {matching.length > 0 ? <ul className="eoc-chat-history__list">
      {matching.map((item) => {
        const active = item.conversation_id === activeId;
        const busy = item.conversation_id === loadingId;
        return (
          <li key={item.conversation_id}>
            <button
              type="button"
              className="eoc-chat-history__item"
              data-active={active || undefined}
              aria-current={active ? 'true' : undefined}
              disabled={busy}
              onClick={() => onSelect(item.conversation_id)}
              title={item.title || ''}
            >
              <span className="eoc-chat-history__title">{item.title || '—'}</span>
              <span className="eoc-chat-history__meta">
                {relativeStamp(item.updated_at, lang)}
                {busy ? <span className="eoc-chat-spinner" aria-hidden="true" /> : null}
              </span>
            </button>
          </li>
        );
      })}
      </ul> : null}
    </>
  );
}

function EocConversationHero({ state, level, speaking, processing, recording, progress, reduceMotion, onMic, onStopSpeech, onPrompt, t }) {
  const visualLevel = recording ? Math.max(0, Math.min(1, Number(level) || 0)) : 0;
  return (
    <motion.section
      className="eoc-chat-empty eoc-chat-hero"
      data-state={state}
      style={{ '--voice-level': visualLevel }}
      initial={reduceMotion ? { opacity: 0 } : { opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      transition={SPRING_SOFT}
      aria-label={t.conversationTitle}
    >
      <div className="eoc-chat-hero__visual" aria-hidden="true">
        <span className="eoc-chat-hero__halo eoc-chat-hero__halo--outer" />
        <span className="eoc-chat-hero__halo eoc-chat-hero__halo--inner" />
        <img src="/Egyptian_Red_Crescent.png" alt="" />
        <span className="eoc-chat-hero__state-dot" />
      </div>
      <span className="eoc-chat-empty__eyebrow">{t.emptyEyebrow}</span>
      <h2>{t.emptyTitle}</h2>
      <p className="eoc-chat-hero__state" role="status" aria-live="polite">{t.heroStates[state]}</p>
      <p>{t.empty}</p>
      <div className="eoc-chat-hero__actions">
        <button type="button" className="eoc-chat-primary eoc-chat-hero__mic" onClick={onMic} disabled={processing}>
          {recording ? <IconStop /> : <IconMic />}
          {recording ? t.heroMicStop : t.heroMic}
        </button>
        {speaking ? (
          <button type="button" className="eoc-chat-ghost" onClick={onStopSpeech}>
            <IconStop /> {t.heroStopPlayback}
          </button>
        ) : null}
      </div>
      {processing && progress ? <StageTimeline progress={progress} t={t} /> : null}
      <div className="eoc-chat-empty__prompts">
        {t.suggestions.map((question, index) => (
          <button key={question} type="button" className="eoc-chat-prompt" onClick={() => onPrompt(question)}>
            <span className="eoc-chat-prompt__index" aria-hidden="true">{String(index + 1).padStart(2, '0')}</span>
            <span>{question}</span>
            <IconSend className="eoc-chat-flip" />
          </button>
        ))}
      </div>
      <p className="eoc-chat-empty__foot"><IconShield /> {t.emptyFoot}</p>
    </motion.section>
  );
}

const STAGE_ORDER = ['accepted', 'planning', 'validating', 'executing', 'preparing'];

function stageIndex(progress) {
  const stage = progress?.stage;
  if (!stage) return 0;
  if (stage === 'complete') return STAGE_ORDER.length;
  if (stage === 'analysis_started' || stage === 'analysis_completed') return 3;
  return Math.max(0, STAGE_ORDER.indexOf(stage));
}

function StageTimeline({ progress, t }) {
  const current = stageIndex(progress);
  return (
    <ol className="eoc-chat-stages" aria-live="polite">
      {STAGE_ORDER.map((stage, index) => {
        const done = index < current;
        const active = index === current;
        return (
          <li key={stage} data-done={done || undefined} data-active={active || undefined}>
            <span className="eoc-chat-stages__dot" aria-hidden="true">
              {done ? <IconCheck /> : null}
            </span>
            <span className="eoc-chat-stages__label">{t.stages[stage]}</span>
            {active && progress?.total ? (
              <span className="eoc-chat-stages__count">
                {t.stageCount
                  .replace('{completed}', String(progress.completed || 0))
                  .replace('{total}', String(progress.total))}
              </span>
            ) : null}
          </li>
        );
      })}
    </ol>
  );
}

function RecordingBar({ ms, level, t, onStop, onCancel }) {
  const bars = useMemo(() => [0.35, 0.6, 0.9, 0.55, 0.8, 1, 0.45, 0.7], []);
  return (
    <motion.div
      className="eoc-chat-record"
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: 6, transition: { duration: 0.12 } }}
      transition={SPRING_SOFT}
      role="status"
      aria-live="polite"
    >
      <span className="eoc-chat-record__dot" aria-hidden="true" />
      <strong className="eoc-chat-record__time" dir="ltr">{formatDuration(ms)}</strong>
      <span className="eoc-chat-record__meter" aria-hidden="true">
        {bars.map((height, index) => (
          <span
            key={index}
            style={{
              transform: `scaleY(${Math.max(0.18, (level || 0.25) * height + 0.12)})`,
            }}
          />
        ))}
      </span>
      <span className="eoc-chat-record__label">{t.recording}</span>
      <div className="eoc-chat-record__actions">
        <button type="button" className="eoc-chat-ghost" onClick={onCancel}>
          {t.cancelRecording}
        </button>
        <button type="button" className="eoc-chat-primary" onClick={onStop}>
          <IconSend /> {t.stopSend}
        </button>
      </div>
    </motion.div>
  );
}

export default function BotMode({ lang = 'ar', onBack, active = true }) {
  const t = T[lang === 'en' ? 'en' : 'ar'];
  const reduceMotion = useReducedMotion();

  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState('');
  const [phase, setPhase] = useState('idle');
  const [progress, setProgress] = useState(null);
  const [notice, setNotice] = useState('');
  const [noticeAction, setNoticeAction] = useState(null);
  const [conversationId, setConversationId] = useState(null);
  const [conversations, setConversations] = useState([]);
  const [listLoading, setListLoading] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [historySearch, setHistorySearch] = useState('');
  const [loadingConversation, setLoadingConversation] = useState('');
  const [muted, setMuted] = useState(() => {
    try {
      return localStorage.getItem('intel-muted') === '1';
    } catch {
      return false;
    }
  });
  const [pinned, setPinned] = useState(true);
  const [recordingMs, setRecordingMs] = useState(0);
  const [level, setLevel] = useState(0.2);
  const [drill, setDrill] = useState(null);
  const [voiceCapability, setVoiceCapability] = useState(null);
  const [pendingAudio, setPendingAudio] = useState(null);
  const [voiceTranscriptReady, setVoiceTranscriptReady] = useState(false);
  const [speakingIndex, setSpeakingIndex] = useState(-1);

  const threadRef = useRef(null);
  const inputRef = useRef(null);
  const recorderRef = useRef(null);
  const recordTimerRef = useRef(null);
  const levelTimerRef = useRef(null);
  const requestInFlightRef = useRef(false);
  const conversationIdRef = useRef(null);
  const utteranceRef = useRef(null);
  const lastBlobRef = useRef(null);
  const sendRef = useRef(null);
  const pinnedRef = useRef(true);
  const scrollFrameRef = useRef(0);
  const exitButtonRef = useRef(null);
  const draftsRef = useRef(new Map());
  const activeDrillRef = useRef(null);
  const drillSequenceRef = useRef(0);

  const isRecording = phase === 'recording';
  const isTranscribing = phase === 'transcribing';
  const isProcessing = phase === 'processing';
  const isSpeaking = phase === 'speaking';
  const isComposerLocked = Boolean(pendingAudio) || isProcessing || isTranscribing;
  const voiceReady = Boolean(voiceCapability?.available);
  const voiceRequiresConsent = Boolean(voiceCapability?.requires_external_consent);
  const hasContext = messages.length > 0;
  const lastAnswer = [...messages].reverse().find((message) => message.role === 'bot')?.answer;
  // A multi-analysis answer carries provenance per analysis, not on the wrapper.
  const lastResult = lastAnswer?.provenance
    ? lastAnswer
    : [...(lastAnswer?.analyses || [])]
      .reverse()
      .map((item) => item?.result)
      .find((result) => result?.provenance) || null;
  const lastProvenance = lastResult?.provenance;
  const activeConversation = conversations.find((item) => item.conversation_id === conversationId);

  useEffect(() => {
    conversationIdRef.current = conversationId;
  }, [conversationId]);

  useEffect(() => {
    draftsRef.current.set(conversationId || '__new__', input);
  }, [conversationId, input]);

  useEffect(() => {
    try {
      localStorage.setItem('intel-muted', muted ? '1' : '0');
    } catch {
      // Storage is optional.
    }
  }, [muted]);

  // ── transcript scrolling ──
  const stopScroll = useCallback(() => {
    if (scrollFrameRef.current) {
      window.cancelAnimationFrame(scrollFrameRef.current);
      scrollFrameRef.current = 0;
    }
  }, []);

  const scrollToLatest = useCallback(
    (mode = 'smooth') => {
      const thread = threadRef.current;
      if (!thread) return;
      stopScroll();
      const target = Math.max(0, thread.scrollHeight - thread.clientHeight);
      if (mode === 'auto' || reduceMotion) {
        thread.scrollTop = target;
        return;
      }
      const start = thread.scrollTop;
      const distance = target - start;
      if (Math.abs(distance) < 2) return;
      const startedAt = performance.now();
      const step = (now) => {
        const ratio = Math.min(1, (now - startedAt) / 340);
        thread.scrollTop = start + distance * (1 - (1 - ratio) ** 3);
        scrollFrameRef.current = ratio < 1 ? window.requestAnimationFrame(step) : 0;
      };
      scrollFrameRef.current = window.requestAnimationFrame(step);
    },
    [reduceMotion, stopScroll]
  );

  const syncPinned = useCallback(() => {
    const thread = threadRef.current;
    if (!thread) return;
    const distance = thread.scrollHeight - thread.scrollTop - thread.clientHeight;
    const next = distance < 64;
    pinnedRef.current = next;
    setPinned((current) => (current === next ? current : next));
  }, []);

  useEffect(() => {
    if (!active) return undefined;
    pinnedRef.current = true;
    setPinned(true);
    const frame = window.requestAnimationFrame(() => scrollToLatest('auto'));
    return () => {
      window.cancelAnimationFrame(frame);
      stopScroll();
    };
  }, [active, scrollToLatest, stopScroll]);

  useEffect(() => {
    if (!active) return undefined;
    const frame = window.requestAnimationFrame(() => {
      const last = messages[messages.length - 1];
      if (pinnedRef.current || last?.role === 'user') scrollToLatest('smooth');
    });
    return () => window.cancelAnimationFrame(frame);
  }, [messages, phase, active, scrollToLatest]);

  // ── voice capability ──
  useEffect(() => {
    if (!active) return undefined;
    let alive = true;
    intelligenceApi
      .voiceStatus()
      .then((status) => {
        if (alive) setVoiceCapability(status);
      })
      .catch(() => {
        if (alive) setVoiceCapability({ available: false });
      });
    return () => {
      alive = false;
    };
  }, [active]);

  const refreshConversations = useCallback(async () => {
    setListLoading(true);
    try {
      const data = await intelligenceApi.conversations();
      setConversations(Array.isArray(data?.conversations) ? data.conversations : []);
    } catch {
      // History is secondary; a failed list must never block asking.
    } finally {
      setListLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!active) return;
    refreshConversations();
  }, [active, refreshConversations]);

  useEffect(() => {
    if (!historyOpen) return undefined;
    const media = window.matchMedia('(min-width: 1101px)');
    const onChange = () => { if (media.matches) setHistoryOpen(false); };
    onChange();
    media.addEventListener('change', onChange);
    return () => media.removeEventListener('change', onChange);
  }, [historyOpen]);

  const stopSpeech = useCallback(() => {
    try {
      if ('speechSynthesis' in window) window.speechSynthesis.cancel();
    } catch {
      // No voice channel to stop.
    }
    utteranceRef.current = null;
    setSpeakingIndex(-1);
    setPhase((current) => (current === 'speaking' ? 'idle' : current));
  }, []);

  const speak = useCallback(
    (text, voice, speechLanguage, messageIndex = -1) => {
      if (!text || muted || !('speechSynthesis' in window)) return false;
      try {
        window.speechSynthesis.cancel();
        const utterance = new SpeechSynthesisUtterance(text);
        if (voice) utterance.voice = voice;
        utterance.lang = speechLanguage === 'en' ? 'en-US' : 'ar-EG';
        utterance.rate = speechLanguage === 'en' ? 1 : 0.95;
        utterance.onstart = () => {
          setSpeakingIndex(messageIndex);
          setPhase('speaking');
        };
        utterance.onend = () => {
          if (utteranceRef.current !== utterance) return;
          utteranceRef.current = null;
          setSpeakingIndex(-1);
          setPhase('idle');
        };
        utterance.onerror = (event) => {
          if (utteranceRef.current !== utterance) return;
          utteranceRef.current = null;
          setSpeakingIndex(-1);
          // An intentional stop reports "interrupted"/"canceled"; only a real
          // playback failure deserves a notice.
          const reason = String(event?.error || '');
          if (reason !== 'interrupted' && reason !== 'canceled') {
            setNotice(t.speechFailed);
          }
          setPhase('idle');
        };
        utteranceRef.current = utterance;
        setSpeakingIndex(messageIndex);
        setPhase('speaking');
        window.speechSynthesis.speak(utterance);
        return true;
      } catch {
        setNotice(t.speechFailed);
        setPhase('idle');
        return false;
      }
    },
    [muted, t.speechFailed]
  );

  const replay = useCallback(
    async (message, messageIndex) => {
      const text = message?.answer?.message || message?.content || '';
      if (!text) return;
      stopSpeech();
      const speechLanguage = getSpeechLanguage(text, lang);
      const voice = 'speechSynthesis' in window
        ? await waitForFemaleVoice(window.speechSynthesis, speechLanguage)
        : null;
      if (!voice) {
        setNotice(t.noFemaleVoice);
        return;
      }
      speak(text, voice, speechLanguage, messageIndex);
    },
    [lang, speak, stopSpeech, t.noFemaleVoice]
  );

  const send = async (question, inputMethod = 'text', options = {}) => {
    const text = (question ?? input).trim();
    if (!text || requestInFlightRef.current) return;
    const isRetry = options?.retry === true;
    const speakResponse = shouldSpeakResponse(inputMethod);
    setVoiceTranscriptReady(false);
    lastBlobRef.current = null;
    if (!speakResponse) {
      // Typed messages are text-only: an earlier voice answer must stop.
      stopSpeech();
    }
    requestInFlightRef.current = true;
    setNotice('');
    setNoticeAction(null);
    setDrill(null);
    setProgress({ stage: 'accepted' });
    setInput('');
    if (!isRetry) {
      setMessages((current) => [
        ...current,
        { role: 'user', content: text, inputMethod },
      ]);
    }
    setPhase('processing');
    pinnedRef.current = true;
    setPinned(true);
    try {
      const payload = await intelligenceApi.askStream(
        {
          question: text,
          conversation_id: conversationIdRef.current,
          lang,
        },
        setProgress
      );
      const nextConversationId = payload.conversation_id || conversationIdRef.current;
      conversationIdRef.current = nextConversationId;
      setConversationId(nextConversationId);
      const answer = payload.answer || {};
      setMessages((current) => [
        ...current,
        { role: 'bot', answer, content: answer.message || '', spoken: false, inputMethod },
      ]);
      setProgress(null);
      refreshConversations();

      const responseText = answer.message || '';
      const speechLanguage = getSpeechLanguage(responseText, lang);
      const voice = speakResponse && 'speechSynthesis' in window
        ? await waitForFemaleVoice(window.speechSynthesis, speechLanguage)
        : null;
      if (speakResponse && !voice) setNotice(t.noFemaleVoice);
      const spoken = speakResponseForInput(
        inputMethod,
        responseText,
        (speech) => speak(speech, voice, speechLanguage, messages.length + 1),
        Boolean(voice)
      );
      if (!spoken) setPhase('idle');
    } catch (err) {
      setProgress(null);
      setNotice(err?.message || 'error');
      setMessages((current) => [
        ...current,
        {
          role: 'bot',
          answer: {
            status: 'SOURCE_UNAVAILABLE',
            message: err?.message || 'error',
            metrics: {},
          },
        },
      ]);
      setPhase('error');
    } finally {
      setProgress(null);
      requestInFlightRef.current = false;
    }
  };
  sendRef.current = send;

  // ── recording ──
  const clearRecordingTimers = useCallback(() => {
    window.clearInterval(recordTimerRef.current);
    window.clearInterval(levelTimerRef.current);
    recordTimerRef.current = null;
    levelTimerRef.current = null;
  }, []);

  const startRecording = useCallback(async () => {
    if (requestInFlightRef.current || isRecording) return;
    lastBlobRef.current = null;
    setPendingAudio(null);
    setVoiceTranscriptReady(false);
    stopSpeech();
    setNotice('');
    setNoticeAction(null);
    const recorder = new VoiceRecorder();
    recorderRef.current = recorder;
    try {
      await recorder.start();
    } catch (error) {
      recorderRef.current = null;
      const key = ERROR_COPY[recorderErrorCode(error)] || 'transcriptionFailed';
      setNotice(t[key]);
      setPhase('error');
      return;
    }
    setPhase('recording');
    setRecordingMs(0);
    const startedAt = Date.now();
    recordTimerRef.current = window.setInterval(() => {
      setRecordingMs(Date.now() - startedAt);
    }, 200);
    levelTimerRef.current = window.setInterval(() => {
      const next = recorder.level();
      if (next !== null) setLevel(next);
    }, 120);
  }, [isRecording, stopSpeech, t]);

  const cancelRecording = useCallback(() => {
    clearRecordingTimers();
    recorderRef.current?.cancel();
    recorderRef.current = null;
    lastBlobRef.current = null;
    setPendingAudio(null);
    setVoiceTranscriptReady(false);
    setRecordingMs(0);
    setLevel(0.2);
    setPhase('idle');
  }, [clearRecordingTimers]);

  const submitRecording = useCallback(async () => {
    const recorder = recorderRef.current;
    if (!recorder) return;
    clearRecordingTimers();
      setPhase('transcribing');
    setNotice('');
    try {
      const outcome = await recorder.stop();
      recorderRef.current = null;
      const blob = outcome?.blob;
      if (!blob) {
        setPhase('idle');
        return;
      }
      lastBlobRef.current = blob;
      setPendingAudio({ size: blob.size, type: blob.type });
      setVoiceTranscriptReady(false);
      setPhase('idle');
      setNotice('');
    } catch (error) {
      recorderRef.current = null;
      const code = recorderErrorCode(error);
      if (error?.status === 503) {
        setNotice(t.voiceUnavailable);
        setNoticeAction(null);
      } else if (error?.status === 413) {
        setNotice(t.tooLong);
        setNoticeAction(null);
      } else if (ERROR_COPY[code]) {
        setNotice(t[ERROR_COPY[code]]);
        setNoticeAction(null);
      } else {
        setNotice(t.transcriptionFailed);
        setNoticeAction('retryVoice');
      }
      setPhase('error');
    } finally {
      setRecordingMs(0);
      setLevel(0.2);
    }
  }, [clearRecordingTimers, t]);

  const retryVoice = useCallback(async () => {
    const blob = lastBlobRef.current;
    if (!blob) {
      setNotice(t.emptyRecording);
      return;
    }
    setPhase('transcribing');
    setNotice('');
    setNoticeAction(null);
    try {
      const result = await intelligenceApi.transcribe(blob, {
        language: lang,
        consentExternal: voiceRequiresConsent,
      });
      const text = String(result?.text || '').trim();
      if (!text) {
        setNotice(t.emptyRecording);
        setPhase('error');
        setNoticeAction('retryVoice');
        return;
      }
      setInput(text);
      setPendingAudio(null);
      setVoiceTranscriptReady(true);
      setPhase('idle');
    } catch (error) {
      setNotice(error?.status === 503 ? t.voiceUnavailable : t.transcriptionFailed);
      setNoticeAction(error?.status === 503 ? null : 'retryVoice');
      setPhase('error');
    }
  }, [lang, t, voiceRequiresConsent]);

  const discardPendingAudio = useCallback(() => {
    lastBlobRef.current = null;
    setPendingAudio(null);
    setVoiceTranscriptReady(false);
    setNotice('');
    setNoticeAction(null);
  }, []);

  const toggleMic = useCallback(() => {
    if (isRecording) {
      submitRecording();
      return;
    }
    if (isTranscribing || isProcessing) return;
    if (voiceCapability && !voiceReady) {
      setNotice(t.voiceUnavailable);
      setNoticeAction(null);
      return;
    }
    if (isSpeaking) stopSpeech();
    startRecording();
  }, [isProcessing, isRecording, isSpeaking, isTranscribing, startRecording, stopSpeech, submitRecording, t.voiceUnavailable, voiceCapability, voiceReady]);

  const handleDrill = useCallback(
    async (point) => {
      const analysisId = point?.analysisId || 'A1';
      activeDrillRef.current?.abort();
      const controller = new AbortController();
      activeDrillRef.current = controller;
      const sequence = ++drillSequenceRef.current;
      setDrill({ analysisId, status: 'loading', rows: [], metrics: {} });
      const base = Array.isArray(point?.baseFilters) ? point.baseFilters : [];
      const merged = new Map();
      for (const filter of base) {
        if (filter && filter.field) merged.set(filter.field, { field: filter.field, value: filter.value });
      }
      for (const [field, value] of Object.entries(point?.filters || {})) {
        if (value !== null && value !== undefined) merged.set(field, { field, value });
      }
      try {
        const payload = await intelligenceApi.drilldown({
          metric: point.metric,
          dimension: point.dimension,
          value: point.value,
          filters: [...merged.values()],
          start: point?.baseDateRange?.start || undefined,
          end: point?.baseDateRange?.end || undefined,
          limit: 50,
          lang,
          signal: controller.signal,
        });
        if (controller.signal.aborted || sequence !== drillSequenceRef.current) return;
        setDrill({ ...payload, analysisId, rows: payload?.rows || [], metrics: payload?.metrics || {} });
      } catch (error) {
        if (controller.signal.aborted || sequence !== drillSequenceRef.current || error?.name === 'AbortError') return;
        setDrill({ analysisId, status: 'error', rows: [], metrics: {}, message: error?.message });
      } finally {
        if (sequence === drillSequenceRef.current && !controller.signal.aborted) activeDrillRef.current = null;
      }
    },
    [lang]
  );

  const cancelDrill = useCallback(() => {
    activeDrillRef.current?.abort();
    activeDrillRef.current = null;
    drillSequenceRef.current += 1;
    setDrill(null);
  }, []);

  const openConversation = useCallback(
    async (id) => {
      if (!id || requestInFlightRef.current || id === conversationIdRef.current) return;
      draftsRef.current.set(conversationIdRef.current || '__new__', input);
      activeDrillRef.current?.abort();
      activeDrillRef.current = null;
      drillSequenceRef.current += 1;
      setDrill(null);
      setLoadingConversation(id);
      stopSpeech();
      try {
        const data = await intelligenceApi.conversation(id);
        const stored = Array.isArray(data?.messages) ? data.messages : [];
        const restored = stored.flatMap((message) => {
          if (message.role === 'user') {
            return [{ role: 'user', content: message.content || '', inputMethod: 'text' }];
          }
          const answer = message.result && typeof message.result === 'object'
            ? message.result
            : { status: message.status || 'SUCCESS', message: message.content || '', metrics: {} };
          return [{ role: 'bot', answer, content: message.content || '', inputMethod: 'text' }];
        });
        setMessages(restored);
        lastBlobRef.current = null;
        setPendingAudio(null);
        setVoiceTranscriptReady(false);
        setInput(draftsRef.current.get(id) || '');
        setConversationId(id);
        conversationIdRef.current = id;
        setNotice('');
        setNoticeAction(null);
        setProgress(null);
        setPhase('idle');
        pinnedRef.current = true;
        setPinned(true);
        setHistoryOpen(false);
        window.requestAnimationFrame(() => {
          const thread = threadRef.current;
          const userTurns = thread?.querySelectorAll('.eoc-chat-turn--user');
          const lastUser = userTurns?.[userTurns.length - 1];
          if (thread && lastUser) {
            const offset = lastUser.getBoundingClientRect().top - thread.getBoundingClientRect().top;
            thread.scrollTop = Math.max(0, thread.scrollTop + offset - 14);
            syncPinned();
          } else {
            scrollToLatest('auto');
          }
        });
      } catch (err) {
        setNotice(err?.message || t.historyError);
      } finally {
        setLoadingConversation('');
      }
    },
    [input, scrollToLatest, stopSpeech, syncPinned, t.historyError]
  );

  useEffect(() => {
    const field = inputRef.current;
    if (!field) return;
    field.style.height = 'auto';
    field.style.height = `${Math.min(field.scrollHeight, COMPOSER_MAX_HEIGHT)}px`;
  }, [input]);

  const toggleMute = () => {
    const nextMuted = !muted;
    setMuted(nextMuted);
    if (nextMuted) stopSpeech();
  };

  const clearConversation = () => {
    draftsRef.current.set(conversationIdRef.current || '__new__', input);
    activeDrillRef.current?.abort();
    activeDrillRef.current = null;
    drillSequenceRef.current += 1;
    clearRecordingTimers();
    recorderRef.current?.cancel();
    recorderRef.current = null;
    lastBlobRef.current = null;
    stopSpeech();
    setMessages([]);
    setInput(draftsRef.current.get('__new__') || '');
    setPendingAudio(null);
    setVoiceTranscriptReady(false);
    setConversationId(null);
    conversationIdRef.current = null;
    setHistoryOpen(false);
    setNotice('');
    setNoticeAction(null);
    setDrill(null);
    setProgress(null);
    setPhase('idle');
    pinnedRef.current = true;
    setPinned(true);
  };

  useEffect(() => {
    if (!active) return;
    exitButtonRef.current?.focus();
  }, [active]);

  useEffect(() => {
    if (!active) return undefined;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const closeOnEscape = (event) => {
      if (event.key !== 'Escape') return;
      if (event.defaultPrevented) return;
      if (isRecording) {
        event.preventDefault();
        cancelRecording();
        return;
      }
      if (typeof onBack === 'function') {
        event.preventDefault();
        onBack();
      }
    };
    document.addEventListener('keydown', closeOnEscape);
    return () => {
      document.removeEventListener('keydown', closeOnEscape);
      document.body.style.overflow = previousOverflow;
      window.clearInterval(recordTimerRef.current);
      window.clearInterval(levelTimerRef.current);
      recorderRef.current?.cancel();
      recorderRef.current = null;
      activeDrillRef.current?.abort();
      activeDrillRef.current = null;
      drillSequenceRef.current += 1;
      try {
        window.speechSynthesis?.cancel();
      } catch {
        // Nothing playing.
      }
    };
  }, [active, cancelRecording, isRecording, onBack]);

  const phaseLabel = isRecording
    ? t.recording
    : isTranscribing
      ? t.transcribing
      : pendingAudio
        ? t.reviewRecording
      : isProcessing
        ? t.processing
        : isSpeaking
          ? t.speaking
          : phase === 'error'
            ? t.errorState
            : t.ready;
  const heroState = isRecording
    ? 'listening'
    : isTranscribing || isProcessing
      ? 'thinking'
      : isSpeaking
        ? 'speaking'
        : 'idle';

  const turnVariants = reduceMotion ? REDUCED_TURN : TURN_ENTER;
  const placeholder = hasContext ? t.followUpPlaceholder : t.placeholder;

  return createPortal(
    <AnimatePresence>
      {active && (
        <motion.div
          className="eoc-chat"
          role="dialog"
          aria-modal="true"
          aria-label={t.conversationTitle}
          dir={lang === 'en' ? 'ltr' : 'rtl'}
          data-phase={phase}
          initial={{ opacity: 0 }}
          animate={{ opacity: 1, transition: { duration: 0.18, ease: EASE_OUT } }}
          exit={{ opacity: 0, transition: { duration: 0.14, ease: EASE_OUT } }}
        >
          <div className="eoc-chat__aurora" aria-hidden="true" />

          <div className="eoc-chat__shell">
            <header className="eoc-chat__head">
              <div className="eoc-chat__brand">
                <span className="eoc-chat__mark" aria-hidden="true">
                  <img src="/Egyptian_Red_Crescent.png" alt="" />
                </span>
                <div className="eoc-chat__brand-text">
                  <strong>{t.name}</strong>
                  <span>{t.role}</span>
                </div>
              </div>

              <div className="eoc-chat__title">
                <h1>{activeConversation?.title || t.conversationTitle}</h1>
                <span className="eoc-chat__status" data-phase={phase} role="status" aria-live="polite">
                  <span className="eoc-chat__status-dot" aria-hidden="true" />
                  {phaseLabel}
                </span>
              </div>

              <div className="eoc-chat__actions">
                <button
                  type="button"
                  className="eoc-chat-icon"
                  onClick={() => setHistoryOpen((value) => !value)}
                  aria-label={t.conversationsTitle}
                  aria-expanded={historyOpen}
                  title={t.conversationsTitle}
                >
                  <IconChat />
                </button>
                {isSpeaking ? (
                  <button
                    type="button"
                    className="eoc-chat-icon"
                    onClick={stopSpeech}
                    aria-label={t.stopSpeech}
                    title={t.stopSpeech}
                  >
                    <IconStop />
                  </button>
                ) : (
                  <button
                    type="button"
                    className="eoc-chat-icon"
                    onClick={toggleMute}
                    aria-label={muted ? t.unmute : t.mute}
                    aria-pressed={!muted}
                    title={muted ? t.unmute : t.mute}
                  >
                    {muted ? <IconVolumeOff /> : <IconVolume />}
                  </button>
                )}
                <button
                  type="button"
                  className="eoc-chat-icon"
                  onClick={clearConversation}
                  aria-label={t.newConversation}
                  title={t.newConversation}
                >
                  <IconPlus />
                </button>
                {typeof onBack === 'function' ? (
                  <button
                    ref={exitButtonRef}
                    type="button"
                    className="eoc-chat-icon eoc-chat-icon--back"
                    onClick={onBack}
                    aria-label={t.exit}
                    title={t.exit}
                  >
                    <IconBack className="eoc-chat-flip" />
                    <span>{t.back}</span>
                  </button>
                ) : null}
              </div>
            </header>

            <div className="eoc-chat__body">
              <div
                className="eoc-chat__thread"
                ref={threadRef}
                onScroll={syncPinned}
                aria-live="polite"
                aria-relevant="additions"
                aria-label={t.transcript}
              >
                <div className={`eoc-chat__thread-inner ${messages.length === 0 ? 'is-empty' : ''}`}>
                  {messages.length === 0 ? (
                    <EocConversationHero
                      state={heroState}
                      level={level}
                      speaking={isSpeaking}
                      processing={isProcessing || isTranscribing}
                      recording={isRecording}
                      progress={progress}
                      reduceMotion={reduceMotion}
                      onMic={toggleMic}
                      onStopSpeech={stopSpeech}
                      onPrompt={(question) => send(question)}
                      t={t}
                    />
                  ) : null}

                  {messages.map((message, index) =>
                    message.role === 'user' ? (
                      <motion.div
                        key={`u-${index}`}
                        className="eoc-chat-turn eoc-chat-turn--user"
                        variants={turnVariants}
                        initial="hidden"
                        animate="show"
                        layout={reduceMotion ? undefined : 'position'}
                      >
                        <div className="eoc-chat-user">
                          <div className="eoc-chat-user__bubble">{message.content}</div>
                          <span className="eoc-chat-user__meta">
                            <span>{t.you}</span>
                            <span className="eoc-chat-user__modality" data-voice={message.inputMethod === 'voice' || undefined}>
                              {message.inputMethod === 'voice' ? <IconMic /> : null}
                              {message.inputMethod === 'voice' ? t.voiceMessage : t.typedMessage}
                            </span>
                          </span>
                        </div>
                      </motion.div>
                    ) : (
                      <motion.article
                        key={`b-${index}`}
                        className="eoc-chat-turn eoc-chat-turn--bot"
                        variants={turnVariants}
                        initial="hidden"
                        animate="show"
                        layout={reduceMotion ? undefined : 'position'}
                      >
                        <header className="eoc-chat-turn__head">
                          <span className="eoc-chat-turn__avatar" aria-hidden="true">
                            <IconSpark />
                          </span>
                          <span className="eoc-chat-turn__identity">
                            <strong>{t.name}</strong>
                            <small>{t.role}</small>
                          </span>
                          <span className="eoc-chat-turn__tools">
                            <button
                              type="button"
                              className="eoc-chat-ghost"
                              onClick={() => replay(message, index)}
                              disabled={!message.answer?.message}
                              title={t.replay}
                            >
                              <IconVolume /> {t.replay}
                            </button>
                            {speakingIndex === index ? (
                              <button type="button" className="eoc-chat-ghost" onClick={stopSpeech}>
                                <IconStop /> {t.stopSpeech}
                              </button>
                            ) : null}
                          </span>
                        </header>
                        <div className="eoc-chat-turn__body">
                          <ConversationResult
                            answer={message.answer}
                            lang={lang}
                            drill={drill}
                            onCancelDrill={cancelDrill}
                            onRetry={() => {
                              const previousQuestion = messages
                                .slice(0, index)
                                .reverse()
                                .find((item) => item?.role === 'user')?.content;
                              if (previousQuestion) send(previousQuestion, 'text', { retry: true });
                            }}
                            onClarificationChoice={(value) => {
                              setInput(value);
                              window.requestAnimationFrame(() => inputRef.current?.focus());
                            }}
                            onDrill={(point) =>
                              handleDrill({
                                ...point,
                                baseFilters: message.answer?.plan?.filters || [],
                                baseDateRange: message.answer?.plan?.date_range || {},
                              })
                            }
                          />
                        </div>
                      </motion.article>
                    )
                  )}

                  <AnimatePresence>
                    {isProcessing ? (
                      <motion.article
                        key="thinking"
                        className="eoc-chat-turn eoc-chat-turn--bot"
                        initial={reduceMotion ? { opacity: 0 } : { opacity: 0, y: 8 }}
                        animate={{ opacity: 1, y: 0 }}
                        exit={{ opacity: 0, y: -4, transition: { duration: 0.12 } }}
                        transition={SPRING_SOFT}
                      >
                        <header className="eoc-chat-turn__head">
                          <span className="eoc-chat-turn__avatar" aria-hidden="true">
                            <IconSpark />
                          </span>
                          <span className="eoc-chat-turn__identity">
                            <strong>{t.name}</strong>
                            <small>{t.thinkingHint}</small>
                          </span>
                        </header>
                        <div className="eoc-chat-turn__body">
                          <StageTimeline progress={progress} t={t} />
                        </div>
                      </motion.article>
                    ) : null}
                  </AnimatePresence>
                </div>
              </div>

              <AnimatePresence>
                {!pinned && messages.length > 0 ? (
                  <motion.button
                    type="button"
                    className="eoc-chat-jump"
                    onClick={() => scrollToLatest('smooth')}
                    initial={{ opacity: 0, y: 8 }}
                    animate={{ opacity: 1, y: 0 }}
                    exit={{ opacity: 0, y: 6 }}
                    transition={SPRING}
                    aria-label={t.scrollToLatest}
                    title={t.scrollToLatest}
                  >
                    {t.jumpLatest}
                    <IconArrowDown />
                  </motion.button>
                ) : null}
              </AnimatePresence>
            </div>

            <div className="eoc-chat__compose">
              <AnimatePresence>
                {notice ? (
                  <motion.div
                    className="eoc-chat-notice"
                    role="alert"
                    initial={{ opacity: 0, y: 6 }}
                    animate={{ opacity: 1, y: 0 }}
                    exit={{ opacity: 0, y: 4 }}
                    transition={SPRING_SOFT}
                  >
                    <IconAlert />
                    <span>{notice}</span>
                    {noticeAction === 'retryVoice' && !pendingAudio ? (
                      <button type="button" className="eoc-chat-ghost" onClick={retryVoice}>
                        {t.retry}
                      </button>
                    ) : null}
                    <button
                      type="button"
                      className="eoc-chat-icon eoc-chat-icon--tiny"
                      onClick={() => { setNotice(''); setNoticeAction(null); }}
                      aria-label={t.close}
                    >
                      <IconClose />
                    </button>
                  </motion.div>
                ) : null}
              </AnimatePresence>

              {pendingAudio ? (
                <section
                  className="eoc-chat-voice-panel"
                  aria-label={voiceRequiresConsent ? t.audioConsentTitle : t.reviewRecording}
                >
                  <div className="eoc-chat-voice-panel__copy">
                    <strong>{voiceRequiresConsent ? t.audioConsentTitle : t.reviewRecording}</strong>
                    <span>
                      {voiceRequiresConsent
                        ? t.audioConsentBody
                        : t.transcribeRecordingLocal}
                    </span>
                  </div>
                  <div className="eoc-chat-voice-panel__actions">
                    <button
                      type="button"
                      className="eoc-chat-voice-panel__primary"
                      onClick={retryVoice}
                      disabled={isTranscribing}
                    >
                      {isTranscribing ? t.transcribing : noticeAction === 'retryVoice'
                        ? t.retry
                        : voiceRequiresConsent ? t.transcribeRecording : t.transcribeRecordingLocal}
                    </button>
                    <button
                      type="button"
                      className="eoc-chat-voice-panel__secondary"
                      onClick={discardPendingAudio}
                      disabled={isTranscribing}
                    >
                      {t.discardRecording}
                    </button>
                  </div>
                </section>
              ) : null}

              {voiceTranscriptReady ? (
                <section className="eoc-chat-voice-panel eoc-chat-voice-panel--review" aria-label={t.transcriptReviewTitle}>
                  <div className="eoc-chat-voice-panel__copy">
                    <strong>{t.transcriptReviewTitle}</strong>
                  </div>
                  <button
                    type="button"
                    className="eoc-chat-voice-panel__primary"
                    onClick={() => send(input, 'voice')}
                    disabled={isProcessing || !input.trim()}
                  >
                    {t.sendTranscript}
                  </button>
                </section>
              ) : null}

              <AnimatePresence>
                {isRecording ? (
                  <RecordingBar
                    ms={recordingMs}
                    level={level}
                    t={t}
                    onStop={submitRecording}
                    onCancel={cancelRecording}
                  />
                ) : null}
              </AnimatePresence>

              {hasContext && !isProcessing && !isRecording && !pendingAudio ? (
                <div className="eoc-chat-quick" aria-label={t.followUp}>
                  {t.followUps.map((question) => (
                    <button
                      key={question}
                      type="button"
                      className="eoc-chat-quick__item"
                      onClick={() => send(question)}
                    >
                      {question}
                    </button>
                  ))}
                </div>
              ) : null}

              <div className="eoc-chat-composer">
                <button
                  type="button"
                  className="eoc-chat-composer__mic"
                  data-on={isRecording || undefined}
                  onClick={toggleMic}
                  disabled={isComposerLocked}
                  aria-pressed={isRecording}
                  aria-label={isRecording ? t.stopMic : t.mic}
                  title={isRecording ? t.stopMic : t.mic}
                >
                  {isTranscribing ? (
                    <span className="eoc-chat-spinner" aria-hidden="true" />
                  ) : isRecording ? (
                    <IconStop />
                  ) : (
                    <IconMic />
                  )}
                </button>

                <div className="eoc-chat-composer__field">
                  <textarea
                    ref={inputRef}
                    value={input}
                    placeholder={placeholder}
                    onChange={(event) => setInput(event.target.value)}
                    onKeyDown={(event) => {
                      if (event.key === 'Enter' && !event.shiftKey) {
                        event.preventDefault();
                        send(input, 'text');
                      }
                    }}
                    rows={1}
                    maxLength={2000}
                    disabled={Boolean(pendingAudio) || isProcessing || isTranscribing}
                    aria-label={placeholder}
                  />
                </div>

                <button
                  type="button"
                  className="eoc-chat-composer__send"
                  onClick={() => send(input, 'text')}
                  disabled={Boolean(pendingAudio) || isProcessing || isTranscribing || !input.trim()}
                  aria-label={isProcessing ? t.thinking : t.send}
                  title={isProcessing ? t.thinking : t.send}
                >
                  {isProcessing ? (
                    <span className="eoc-chat-spinner eoc-chat-spinner--light" aria-hidden="true" />
                  ) : (
                    <IconSend className="eoc-chat-flip" />
                  )}
                </button>
              </div>

              <div className="eoc-chat__compose-foot">
                <span>{hasContext ? t.followUpNote : t.composeNote}</span>
                <span className="eoc-chat__facts">
                  {lastProvenance?.snapshot_id ? (
                    <span><IconShield /> {t.snapshot} #{lastProvenance.snapshot_id}</span>
                  ) : (
                    <span><IconClock /> {t.noSnapshot}</span>
                  )}
                  {lastProvenance?.executed_ms !== undefined ? (
                    <span>{t.executed}: {lastProvenance.executed_ms}ms</span>
                  ) : null}
                </span>
              </div>
            </div>
          </div>

          <AnimatePresence>
            {historyOpen ? (
              <motion.div
                className="eoc-chat-drawer"
                role="dialog"
                aria-label={t.conversationsTitle}
                initial={{ opacity: 0, x: lang === 'en' ? 24 : -24 }}
                animate={{ opacity: 1, x: 0 }}
                exit={{ opacity: 0, x: lang === 'en' ? 24 : -24 }}
                transition={SPRING_SOFT}
              >
                <div className="eoc-chat-drawer__head">
                  <strong>{t.conversationsTitle}</strong>
                  <div className="eoc-chat-drawer__actions">
                    <button type="button" className="eoc-chat-ghost" onClick={clearConversation}>
                      <IconPlus /> {t.newConversation}
                    </button>
                    <button
                      type="button"
                      className="eoc-chat-icon"
                      onClick={() => setHistoryOpen(false)}
                      aria-label={t.close}
                    >
                      <IconClose />
                    </button>
                  </div>
                </div>
                <p className="eoc-chat-drawer__hint">{t.conversationsHint}</p>
                <ConversationList
                  items={conversations}
                  activeId={conversationId}
                  loadingId={loadingConversation}
                  loading={listLoading}
                  onSelect={openConversation}
                  t={t}
                  lang={lang}
                  search={historySearch}
                  onSearch={setHistorySearch}
                />
              </motion.div>
            ) : null}
          </AnimatePresence>
        </motion.div>
      )}
    </AnimatePresence>,
    document.body
  );
}
