// Copy, labels and small pure helpers for the immersive studio.
// Business logic never lives here: every figure comes from the engine payload.

export const COPY = {
  ar: {
    lang: 'ar',
    dir: 'rtl',
    brand: 'الهلال الأحمر المصري',
    brandSub: 'مركز عمليات الطوارئ',
    studio: 'مساحة التحليل',
    studioSub: 'استعلام حي على النسخة المنشورة',
    exit: 'خروج',
    exitHint: 'العودة إلى مركز العمليات',
    newChat: 'محادثة جديدة',
    history: 'المحادثات',
    search: 'ابحث في المحادثات',
    loadingHistory: 'جارٍ تحميل السجل…',
    noHistory: 'لا توجد محادثات بعد.',
    noMatch: 'لا يوجد تطابق.',
    close: 'إغلاق',
    heroEyebrow: 'استخبارات تشغيلية',
    heroTitle: 'اسأل بياناتك',
    heroLead: 'مساحة تحليل تفاعلية فوق نسخة البيانات المنشورة. اطرح سؤالك، وسيُبنى التحليل ويُنفَّذ أمامك خطوة بخطوة — دون أرقام مُخمّنة.',
    heroCtaHint: 'اكتب سؤالك أو اختر بداية',
    composerPlaceholder: 'اسأل عن المهام، الأفرع، الخدمات، الاتجاهات…',
    send: 'إرسال',
    stop: 'إيقاف',
    mic: 'تسجيل صوتي',
    micStop: 'إيقاف التسجيل',
    recording: 'جارٍ التسجيل',
    transcribing: 'جارٍ تحويل الصوت إلى نص…',
    reviewVoice: 'راجع النص قبل الإرسال',
    consent: 'أوافق على إرسال الصوت للتحويل الخارجي',
    consentNeeded: 'يلزم إقرار الموافقة قبل التحويل الخارجي.',
    discard: 'تجاهل',
    insertVoice: 'إدراج النص',
    voiceUnavailable: 'تحويل الصوت غير متاح الآن.',
    voiceFailed: 'تعذّر تحويل الصوت. حاول مرة أخرى.',
    emptyRecording: 'التسجيل فارغ.',
    noFemaleVoice: 'لا يوجد صوت نسائي متاح على هذا الجهاز.',
    suggestions: 'ابدأ من هنا',
    capabilities: 'ما يمكن تحليله',
    cap1t: 'تجميعات وترتيب',
    cap1d: 'المهام والخدمات حسب الفرع أو التصنيف أو الفترة.',
    cap2t: 'اتجاهات ومقارنات',
    cap2d: 'تطوّر المؤشر عبر الزمن ومقارنة الفترة السابقة.',
    cap3t: 'تفاصيل قابلة للاستكشاف',
    cap3d: 'اضغط أي صف لفتح السجلات التي تكوّن الرقم.',
    analysis: 'تحليل',
    warnings: 'ملاحظات',
    offline: 'تعذّر الوصول إلى خدمة التحليل.',
    emptyAnswer: 'لم تُرجع هذه الخطة أي صفوف.',
    noData: 'لا توجد بيانات',
    details: 'اضغط صفًا لعرض التفاصيل',
    period: 'الفترة',
    records: 'سجل',
    metric: 'المؤشر',
    dimension: 'البُعد',
    value: 'القيمة',
    submitClarification: 'تأكيد',
    clarification: 'توضيح مطلوب',
    clarificationHint: 'حدّد الحقل والقيمة المطلوبة لإكمال التحليل.',
    clarificationValue: 'القيمة',
    clarificationSending: 'جارٍ التأكيد…',
    clarificationSent: 'تم تأكيد التوضيح.',
    clarificationFailed: 'تعذّر إرسال التأكيد. حاول مرة أخرى.',
    clarificationFieldRequired: 'أدخل القيمة أولًا.',
    exportFailed: 'تعذّر إنشاء ملف CSV. حاول مرة أخرى.',
    voicePermissionDenied: 'الميكروفون غير مسموح. اسمح بالوصول من إعدادات المتصفح ثم أعد المحاولة.',
    voiceNoMicrophone: 'لم يُعثر على ميكروفون متصل.',
    voiceDeviceBusy: 'الميكروفون مستخدم من تطبيق آخر.',
    voiceInsecure: 'التسجيل يحتاج اتصالًا آمنًا (HTTPS) أو localhost.',
    voiceTooShort: 'التسجيل قصير جدًا؛ تحدّث لثانية على الأقل.',
    voiceEmpty: 'لم يُسجَّل أي صوت.',
    voiceReviewHint: 'راجع النص قبل الإدراج. لن يُرسل السؤال تلقائيًا.',
    transcribeFailed: 'تعذّر تحويل الصوت إلى نص.',
    transcribeRetry: 'إعادة التحويل',
    transcribePartial: 'نص المسودة من التسجيل — عدّله ثم أرسله بنفسك.',
    copy: 'نسخ',
    copied: 'تم النسخ',
    edit: 'تعديل السؤال',
    retry: 'إعادة المحاولة',
    regenerate: 'إعادة التحليل',
    export: 'تصدير CSV',
    provenance: 'مصدر البيانات',
    snapshot: 'النسخة',
    rows: 'الصفوف',
    filters: 'الفلاتر',
    sortHint: 'اضغط رأس العمود للترتيب',
    page: 'صفحة',
    of: 'من',
    prev: 'السابق',
    next: 'التالي',
    drillTitle: 'تفاصيل المجموعة',
    drillLoading: 'جارٍ جلب السجلات…',
    drillEmpty: 'لا توجد سجلات مطابقة.',
    drillError: 'تعذّر جلب التفاصيل.',
    drillFilter: 'تصفية اللوحة بهذه القيمة',
    applyFilter: 'تطبيق على اللوحة',
    compare: 'مقارنة بالفترة السابقة',
    up: 'ارتفاع',
    down: 'انخفاض',
    stageAccepted: 'فهم الطلب',
    stageGlossary: 'قراءة المصطلحات',
    stagePlanning: 'بناء الخطة',
    stageStructuring: 'هيكلة الخطة',
    stageValidating: 'التحقق من الحقول',
    stageExecuting: 'تنفيذ التحليل',
    stageComplete: 'إعداد النتيجة',
    stageFailed: 'توقف التحليل',
    thinking: 'يعمل…',
    stopped: 'أُوقف الطلب.',
    stoppedAnswer: 'أوقف المستخدم هذا الطلب قبل اكتماله.',
    network: 'انقطع الاتصال. تحقق من الشبكة ثم أعد المحاولة.',
    loadingConversation: 'جارٍ فتح المحادثة…',
    draftSaved: 'المسودة محفوظة',
    followUps: 'تابع',
    emptyThread: 'لا رسائل في هذه المحادثة.',
    scrollHint: 'مسافة للأسفل',
    keyboardHint: 'Enter للإرسال · Shift+Enter لسطر جديد · Esc للخروج',
    unauthorized: 'انتهت الجلسة. سجّل الدخول من جديد.',
    totalTasks: 'إجمالي المهام',
    insightTotal: 'الإجمالي',
    trend: 'الاتجاه',
    breakdown: 'التفصيل',
    table: 'الجدول',
    chart: 'الرسم',
    showAll: 'عرض كل الصفوف',
    showLess: 'عرض أقل',
  },
  en: {
    lang: 'en',
    dir: 'ltr',
    brand: 'Egyptian Red Crescent',
    brandSub: 'Emergency Operations Center',
    studio: 'Analysis Studio',
    studioSub: 'Live query over the published snapshot',
    exit: 'Exit',
    exitHint: 'Return to operations center',
    newChat: 'New conversation',
    history: 'Conversations',
    search: 'Search conversations',
    loadingHistory: 'Loading history…',
    noHistory: 'No conversations yet.',
    noMatch: 'No match.',
    close: 'Close',
    heroEyebrow: 'Operational intelligence',
    heroTitle: 'Ask your data',
    heroLead: 'An interactive analysis space over the published data snapshot. Ask, and the analysis is planned and executed in front of you — never invented figures.',
    heroCtaHint: 'Type a question or pick a starting point',
    composerPlaceholder: 'Ask about tasks, branches, services, trends…',
    send: 'Send',
    stop: 'Stop',
    mic: 'Voice input',
    micStop: 'Stop recording',
    recording: 'Recording',
    transcribing: 'Transcribing…',
    reviewVoice: 'Review the text before sending',
    consent: 'I consent to external audio transcription',
    consentNeeded: 'Consent is required before external transcription.',
    discard: 'Discard',
    insertVoice: 'Insert text',
    voiceUnavailable: 'Transcription is not available right now.',
    voiceFailed: 'Transcription failed. Try again.',
    emptyRecording: 'The recording is empty.',
    noFemaleVoice: 'No female voice is available on this device.',
    suggestions: 'Start here',
    capabilities: 'What you can analyse',
    cap1t: 'Aggregations and rankings',
    cap1d: 'Tasks and services by branch, classification or period.',
    cap2t: 'Trends and comparisons',
    cap2d: 'Metric movement over time and against the previous period.',
    cap3t: 'Explorable detail',
    cap3d: 'Open any row to see the records behind the number.',
    analysis: 'Analysis',
    warnings: 'Notes',
    offline: 'The analysis service could not be reached.',
    emptyAnswer: 'This plan returned no rows.',
    noData: 'No data',
    details: 'Open a row for details',
    period: 'Period',
    records: 'records',
    metric: 'Metric',
    dimension: 'Dimension',
    value: 'Value',
    submitClarification: 'Confirm',
    clarification: 'Clarification needed',
    clarificationHint: 'Name the field and value to complete the analysis.',
    clarificationValue: 'Value',
    clarificationSending: 'Confirming…',
    clarificationSent: 'Clarification confirmed.',
    clarificationFailed: 'The confirmation could not be sent. Try again.',
    clarificationFieldRequired: 'Enter the value first.',
    exportFailed: 'The CSV file could not be created. Try again.',
    voicePermissionDenied: 'Microphone access is blocked. Allow it in the browser settings, then retry.',
    voiceNoMicrophone: 'No microphone was found on this device.',
    voiceDeviceBusy: 'The microphone is in use by another application.',
    voiceInsecure: 'Recording needs a secure connection (HTTPS) or localhost.',
    voiceTooShort: 'The recording is too short; speak for at least a second.',
    voiceEmpty: 'No audio was recorded.',
    voiceReviewHint: 'Review the text before inserting it. The question is never sent automatically.',
    transcribeFailed: 'The recording could not be transcribed.',
    transcribeRetry: 'Transcribe again',
    transcribePartial: 'Draft text from the recording — edit it, then send it yourself.',
    copy: 'Copy',
    copied: 'Copied',
    edit: 'Edit question',
    retry: 'Retry',
    regenerate: 'Run again',
    export: 'Export CSV',
    provenance: 'Data source',
    snapshot: 'Snapshot',
    rows: 'Rows',
    filters: 'Filters',
    sortHint: 'Click a column header to sort',
    page: 'Page',
    of: 'of',
    prev: 'Previous',
    next: 'Next',
    drillTitle: 'Group details',
    drillLoading: 'Fetching records…',
    drillEmpty: 'No matching records.',
    drillError: 'Details could not be loaded.',
    drillFilter: 'Filter the dashboard by this value',
    applyFilter: 'Apply to dashboard',
    compare: 'Compared with the previous period',
    up: 'up',
    down: 'down',
    stageAccepted: 'Understanding the request',
    stageGlossary: 'Reading definitions',
    stagePlanning: 'Preparing the plan',
    stageStructuring: 'Structuring the plan',
    stageValidating: 'Validating fields',
    stageExecuting: 'Executing the analysis',
    stageComplete: 'Preparing the result',
    stageFailed: 'Analysis stopped',
    thinking: 'Working…',
    stopped: 'Request stopped.',
    stoppedAnswer: 'You stopped this request before it completed.',
    network: 'Connection lost. Check the network and retry.',
    loadingConversation: 'Opening conversation…',
    draftSaved: 'Draft saved',
    followUps: 'Continue',
    emptyThread: 'This conversation has no messages.',
    scrollHint: 'Scroll for more',
    keyboardHint: 'Enter to send · Shift+Enter for a new line · Esc to exit',
    unauthorized: 'Session expired. Sign in again.',
    totalTasks: 'Total tasks',
    insightTotal: 'Total',
    trend: 'Trend',
    breakdown: 'Breakdown',
    table: 'Table',
    chart: 'Chart',
    showAll: 'Show all rows',
    showLess: 'Show fewer',
  },
};

export const DIM_LABELS = {
  ar: {
    branch: 'الفرع',
    activity_classification: 'تصنيف النشاط',
    activity_category: 'تصنيف النشاط',
    activity_type: 'نوع النشاط',
    activity_detail: 'تفاصيل النشاط',
    activity_details: 'تفاصيل النشاط',
    category: 'التصنيف',
    service_category: 'التصنيف',
    event_type: 'نوع الحدث',
    task_date: 'التاريخ',
    date: 'التاريخ',
  },
  en: {
    branch: 'Branch',
    activity_classification: 'Activity classification',
    activity_category: 'Activity classification',
    activity_type: 'Activity type',
    activity_detail: 'Activity details',
    activity_details: 'Activity details',
    category: 'Category',
    service_category: 'Category',
    event_type: 'Event type',
    task_date: 'Date',
    date: 'Date',
  },
};

export const METRIC_LABELS = {
  ar: {
    tasks_count: 'المهام',
    task_count: 'المهام',
    participants_total: 'المشاركون',
    participant_count: 'المشاركون',
    volunteers_total: 'المتطوعون',
    volunteer_count: 'المتطوعون',
    non_volunteers_total: 'غير المتطوعين',
    non_volunteer_count: 'غير المتطوعين',
    service_counts_total: 'أعداد الخدمات',
    service_totals: 'أعداد الخدمات',
    records_total: 'السجلات',
  },
  en: {
    tasks_count: 'Tasks',
    task_count: 'Tasks',
    participants_total: 'Participants',
    participant_count: 'Participants',
    volunteers_total: 'Volunteers',
    volunteer_count: 'Volunteers',
    non_volunteers_total: 'Non-volunteers',
    non_volunteer_count: 'Non-volunteers',
    service_counts_total: 'Service quantities',
    service_totals: 'Service quantities',
    records_total: 'Records',
  },
};

export const STATUS_TEXT = {
  ar: {
    SUCCESS: 'تحليل',
    NO_DATA: 'لا توجد بيانات',
    STALE_DATA: 'ملاحظات',
    SOURCE_UNAVAILABLE: 'المصدر غير متاح',
    PROVIDER_UNAVAILABLE: 'المحرك غير متاح',
    RATE_LIMITED: 'تجاوز الحد',
    DATA_CONFLICT: 'تعارض بيانات',
  },
  en: {
    SUCCESS: 'Analysis',
    NO_DATA: 'No data',
    STALE_DATA: 'Notes',
    SOURCE_UNAVAILABLE: 'Source unavailable',
    PROVIDER_UNAVAILABLE: 'Provider unavailable',
    RATE_LIMITED: 'Rate limited',
    DATA_CONFLICT: 'Data conflict',
  },
};

export const SUGGESTIONS = {
  ar: [
    'عدد المهام حسب الفرع',
    'أعلى 5 فروع من حيث عدد المهام',
    'إجمالي أعداد الخدمات حسب التصنيف',
    'اتجاه المهام خلال آخر 30 يومًا',
  ],
  en: [
    'Tasks by branch',
    'Top 5 branches by tasks',
    'Total service quantities by classification',
    'Task trend over the last 30 days',
  ],
};

const PRESETS = {
  ar: [
    'عدد المهام حسب الفرع',
    'قارن هذه الفترة بالفترة السابقة',
    'اعرض التفاصيل',
  ],
  en: [
    'Break this down by branch',
    'Compare this period with the previous one',
    'Show the details',
  ],
};

export function presetFollowUps(lang) {
  return PRESETS[lang === 'en' ? 'en' : 'ar'];
}

export function dimLabel(key, lang) {
  const table = DIM_LABELS[lang === 'en' ? 'en' : 'ar'];
  return table[key] || String(key || '').replace(/_/g, ' ');
}

export function metricLabel(key, lang) {
  const table = METRIC_LABELS[lang === 'en' ? 'en' : 'ar'];
  return table[key] || String(key || '').replace(/_/g, ' ');
}

// Table columns arrive as raw result keys ("tasks count", "activity_type").
// Resolve them through the catalog vocabulary, then fall back to a readable
// form; never show a raw ``dimension`` or a snake_case identifier.
export function columnLabel(key, lang) {
  const raw = String(key || '');
  const normalized = raw.replace(/\s+/g, '_');
  const suffix = lang === 'en' ? 'en' : 'ar';
  if (DIM_LABELS[suffix][normalized]) return DIM_LABELS[suffix][normalized];
  if (METRIC_LABELS[suffix][normalized]) return METRIC_LABELS[suffix][normalized];
  if (normalized === 'dimension') return lang === 'en' ? 'Field' : 'البُعد';
  return raw.replace(/_/g, ' ');
}

export function relativeStamp(value, lang) {
  if (!value) return '';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '';
  const diff = Date.now() - date.getTime();
  const minutes = Math.round(diff / 60000);
  if (minutes < 1) return lang === 'en' ? 'now' : 'الآن';
  if (minutes < 60) return lang === 'en' ? `${minutes}m` : `${minutes} د`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return lang === 'en' ? `${hours}h` : `${hours} س`;
  const days = Math.round(hours / 24);
  if (days < 30) return lang === 'en' ? `${days}d` : `${days} ي`;
  return date.toLocaleDateString(lang === 'en' ? 'en-GB' : 'ar-EG', { day: 'numeric', month: 'short' });
}

export function formatDuration(ms) {
  const total = Math.max(0, Math.round((ms || 0) / 1000));
  return `${String(Math.floor(total / 60)).padStart(2, '0')}:${String(total % 60).padStart(2, '0')}`;
}

export function looksArabic(text) {
  return /[\u0600-\u06FF]/.test(String(text || ''));
}
