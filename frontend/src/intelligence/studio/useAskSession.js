// Conversation state and API orchestration for the studio.
// UI components read this hook; they never call the API themselves.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { intelligenceApi } from '../api';
import { presetFollowUps } from './content';

const DRAFT_KEY = 'eoc_studio_draft';
let seq = 0;
const nextId = () => `m${Date.now().toString(36)}${(seq += 1).toString(36)}`;

function readDraft() {
  try {
    return localStorage.getItem(DRAFT_KEY) || '';
  } catch {
    return '';
  }
}

function saveDraft(value) {
  try {
    if (value) localStorage.setItem(DRAFT_KEY, value);
    else localStorage.removeItem(DRAFT_KEY);
  } catch {
    // Draft persistence is best effort.
  }
}

export default function useAskSession({ lang, t, onFatal }) {
  const [messages, setMessages] = useState([]);
  const [conversationId, setConversationId] = useState(null);
  const [conversations, setConversations] = useState([]);
  const [listLoading, setListLoading] = useState(false);
  const [opening, setOpening] = useState('');
  const [search, setSearch] = useState('');
  const [phase, setPhase] = useState('idle'); // idle | thinking | error
  const [stage, setStage] = useState(null);
  const [notice, setNotice] = useState('');
  const [scrollTick, setScrollTick] = useState(0);

  const conversationRef = useRef(null);
  const abortRef = useRef(null);
  const draftsRef = useRef(new Map());
  const drillRef = useRef(null);
  const drillSeq = useRef(0);
  const [drill, setDrill] = useState(null);

  useEffect(() => {
    conversationRef.current = conversationId;
  }, [conversationId]);

  const bumpScroll = useCallback(() => setScrollTick((value) => value + 1), []);

  const refreshConversations = useCallback(async () => {
    setListLoading(true);
    try {
      const data = await intelligenceApi.conversations();
      setConversations(Array.isArray(data?.conversations) ? data.conversations : []);
    } catch {
      // History is secondary; a failed list never blocks asking.
    } finally {
      setListLoading(false);
    }
  }, []);

  useEffect(() => {
    refreshConversations();
  }, [refreshConversations]);

  const fail = useCallback((error) => {
    if (error?.status === 401) {
      onFatal?.(t.unauthorized);
      return true;
    }
    return false;
  }, [onFatal, t.unauthorized]);

  const ask = useCallback(async (question, { inputMethod = 'text', appendUser = true } = {}) => {
    const text = String(question ?? '').trim();
    if (!text || abortRef.current) return;
    const controller = new AbortController();
    abortRef.current = controller;
    setNotice('');
    setDrill(null);
    setStage({ stage: 'accepted' });
    setPhase('thinking');
    if (appendUser) {
      setMessages((current) => [...current, { id: nextId(), role: 'user', content: text, inputMethod }]);
    }
    bumpScroll();

    try {
      const payload = await intelligenceApi.askStream(
        { question: text, conversation_id: conversationRef.current, lang },
        (event) => setStage(event),
        { signal: controller.signal }
      );
      const answer = payload?.answer || {};
      const id = payload?.conversation_id || conversationRef.current;
      conversationRef.current = id;
      setConversationId(id);
      setMessages((current) => [
        ...current,
        { id: nextId(), role: 'bot', answer, content: answer.message || '' },
      ]);
      setStage(null);
      setPhase('idle');
      bumpScroll();
      refreshConversations();
      return answer;
    } catch (error) {
      if (controller.signal.aborted || error?.name === 'AbortError') {
        setMessages((current) => [
          ...current,
          { id: nextId(), role: 'system', content: t.stoppedAnswer, retryQuestion: text },
        ]);
        setStage(null);
        setPhase('idle');
        return null;
      }
      if (fail(error)) return null;
      setStage(null);
      setPhase('error');
      setNotice(error?.message || t.network);
      setMessages((current) => [
        ...current,
        {
          id: nextId(),
          role: 'bot',
          answer: { status: 'SOURCE_UNAVAILABLE', message: error?.message || t.network, metrics: {} },
          content: error?.message || t.network,
          error: true,
          retryQuestion: text,
        },
      ]);
      return null;
    } finally {
      abortRef.current = null;
    }
  }, [bumpScroll, fail, lang, refreshConversations, t.network, t.stoppedAnswer]);

  const stop = useCallback(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    setStage(null);
    setPhase('idle');
    setNotice(t.stopped);
  }, [t.stopped]);

  const retry = useCallback((question) => {
    if (abortRef.current) return;
    setMessages((current) => current.filter((message) => !(message.role === 'system' && message.retryQuestion === question)));
    ask(question, { appendUser: false });
  }, [ask]);

  const editQuestion = useCallback((messageId, question, index) => {
    if (abortRef.current) return;
    setMessages((current) => current.slice(0, index));
    ask(question, { appendUser: true });
  }, [ask]);

  const openConversation = useCallback(async (id) => {
    if (!id || abortRef.current || id === conversationRef.current) return;
    draftsRef.current.set(conversationRef.current || '__new__', '');
    setOpening(id);
    setDrill(null);
    setNotice('');
    try {
      const data = await intelligenceApi.conversation(id);
      const stored = Array.isArray(data?.messages) ? data.messages : [];
      const restored = stored.flatMap((message) => {
        if (message.role === 'user') {
          return [{ id: nextId(), role: 'user', content: message.content || '', inputMethod: 'text' }];
        }
        const answer = message.result && typeof message.result === 'object'
          ? message.result
          : { status: message.status || 'SUCCESS', message: message.content || '', metrics: {} };
        return [{ id: nextId(), role: 'bot', answer, content: message.content || '' }];
      });
      setMessages(restored);
      setConversationId(id);
      conversationRef.current = id;
      setStage(null);
      setPhase('idle');
      bumpScroll();
    } catch (error) {
      if (fail(error)) return;
      setNotice(error?.message || t.offline);
    } finally {
      setOpening('');
    }
  }, [bumpScroll, fail, t.offline]);

  const newConversation = useCallback(() => {
    if (abortRef.current) abortRef.current.abort();
    abortRef.current = null;
    setMessages([]);
    setConversationId(null);
    conversationRef.current = null;
    setStage(null);
    setPhase('idle');
    setNotice('');
    setDrill(null);
  }, []);

  const openDrill = useCallback(async (row, metric, result) => {
    if (!row?.dimension) return;
    drillRef.current?.abort();
    const controller = new AbortController();
    drillRef.current = controller;
    const sequence = ++drillSeq.current;
    const plan = result?.plan || {};
    setDrill({ status: 'loading', rows: [], dimension: row.dimension, value: row.dimension, metric, plan });
    const filters = (plan.filters || []).map((item) => ({ field: item.field, value: item.value }));
    try {
      const payload = await intelligenceApi.drilldown({
        metric,
        dimension: plan.dimension || undefined,
        value: row.dimension,
        filters,
        start: plan.date_range?.start || undefined,
        end: plan.date_range?.end || undefined,
        limit: 40,
        lang,
        signal: controller.signal,
      });
      if (controller.signal.aborted || sequence !== drillSeq.current) return;
      setDrill({
        ...payload,
        status: payload?.status || 'SUCCESS',
        rows: payload?.rows || [],
        dimension: plan.dimension,
        value: row.dimension,
        metric,
        plan,
      });
    } catch (error) {
      if (controller.signal.aborted || error?.name === 'AbortError') return;
      setDrill({ status: 'error', rows: [], message: error?.message || t.drillError, plan });
    }
  }, [lang, t.drillError]);

  const closeDrill = useCallback(() => {
    drillRef.current?.abort();
    drillRef.current = null;
    drillSeq.current += 1;
    setDrill(null);
  }, []);

  useEffect(() => () => {
    drillRef.current?.abort();
    abortRef.current?.abort();
  }, []);

  const followUps = useMemo(() => {
    if (!messages.length) return [];
    const lastBot = [...messages].reverse().find((message) => message.role === 'bot' && message.answer);
    const plan = lastBot?.answer?.plan;
    const presets = presetFollowUps(lang);
    if (!plan) return presets.slice(0, 2);
    const selected = [];
    if (!(plan.group_by || []).length) selected.push(presets[0]);
    if ((plan.group_by || []).length) selected.push(presets[1]);
    selected.push(presets[2]);
    return selected.filter(Boolean).slice(0, 3);
  }, [lang, messages]);

  return {
    messages,
    conversationId,
    conversations,
    listLoading,
    opening,
    search,
    setSearch,
    phase,
    stage,
    notice,
    setNotice,
    drill,
    scrollTick,
    followUps,
    busy: phase === 'thinking',
    ask,
    stop,
    retry,
    editQuestion,
    openConversation,
    newConversation,
    refreshConversations,
    openDrill,
    closeDrill,
    readDraft,
    saveDraft,
  };
}
