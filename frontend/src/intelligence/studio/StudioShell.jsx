import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import Lenis from 'lenis';
import 'lenis/dist/lenis.css';
import { COPY } from './content';
import useAskSession from './useAskSession';
import useVoice from './useVoice';
import HistoryRail from './HistoryRail';
import Hero from './Hero';
import Thread from './Thread';
import Composer from './Composer';
import Drilldown from './Drilldown';
import { IconExit, IconMenu } from './icons';
import eocMark from '../../logo1.jpg.png';

export default function StudioShell({ lang: initialLang = 'ar', onExit, rootRef }) {
  const [lang, setLang] = useState(initialLang === 'en' ? 'en' : 'ar');
  const t = useMemo(() => COPY[lang], [lang]);
  const [input, setInput] = useState('');
  const [railOpen, setRailOpen] = useState(false);
  const [fatal, setFatal] = useState('');

  const session = useAskSession({
    lang,
    t,
    onFatal: (message) => {
      setFatal(message);
      window.setTimeout(() => onExit?.(), 1400);
    },
  });
  const voice = useVoice({ lang, t, onText: setInput, onNotice: session.setNotice });
  const inputRef = useRef(null);
  const scrollerRef = useRef(null);
  const lenisRef = useRef(null);
  const draftsRef = useRef(new Map());

  const draftKey = session.conversationId || '__new__';

  // Restore the draft that belongs to the conversation being shown.
  useEffect(() => {
    setInput(draftsRef.current.get(draftKey) || '');
  }, [draftKey]);

  const changeInput = useCallback((value) => {
    setInput(value);
    draftsRef.current.set(draftKey, value);
  }, [draftKey]);

  // Returns the ask promise so an inline confirmation can tell whether the
  // round trip was accepted instead of assuming it was.
  const send = useCallback((text, options) => {
    const question = String(text || '').trim();
    if (!question) return Promise.resolve(false);
    const pending = session.ask(question, options);
    setInput('');
    draftsRef.current.set(draftKey, '');
    voice.stopSpeaking();
    return pending;
  }, [draftKey, session, voice]);

  const openConversation = useCallback((id) => {
    setRailOpen(false);
    session.openConversation(id);
  }, [session]);

  const newConversation = useCallback(() => {
    setRailOpen(false);
    session.newConversation();
    setInput('');
  }, [session]);

  // Lenis owns the conversation scroller only. Textarea, tables and the drawer
  // opt out with data-lenis-prevent so they keep native scrolling and keyboard
  // access.
  useEffect(() => {
    const node = scrollerRef.current;
    if (!node) return undefined;
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return undefined;
    const lenis = new Lenis({
      wrapper: node,
      content: node.firstElementChild || node,
      smoothWheel: true,
      syncTouch: false,
      lerp: 0.12,
      wheelMultiplier: 1,
    });
    lenisRef.current = lenis;
    let frame = 0;
    const raf = (time) => {
      lenis.raf(time);
      frame = window.requestAnimationFrame(raf);
    };
    frame = window.requestAnimationFrame(raf);
    return () => {
      window.cancelAnimationFrame(frame);
      lenis.destroy();
      lenisRef.current = null;
    };
  }, [session.messages.length > 0]);

  useEffect(() => {
    inputRef.current?.focus({ preventScroll: true });
  }, []);

  const hasThread = session.messages.length > 0;

  return (
    <div
      className="st-root"
      dir={t.dir}
      lang={lang}
      ref={rootRef}
      data-phase={session.phase}
      data-messages={session.messages.length}
    >
      <div className="st-atmosphere" aria-hidden="true">
        <span className="st-atmosphere__glow" />
        <span className="st-atmosphere__grid" />
        <span className="st-atmosphere__grain" />
      </div>

      <header className="st-header st-chrome" data-enter="header">
        <div className="st-header__left">
          <button
            type="button"
            className="st-iconbtn st-header__menu"
            onClick={() => setRailOpen(true)}
            aria-label={t.history}
          >
            <IconMenu size={18} />
          </button>
          <img className="st-header__mark" src={eocMark} alt="" width="36" height="36" aria-hidden="true" />
          <div className="st-header__ident">
            <span className="st-header__brand">{t.brand} — {t.brandSub}</span>
            <span className="st-header__crumb">
              <b>{t.studio}</b>
              <i aria-hidden="true">/</i>
              <span className="st-header__sub">{t.studioSub}</span>
            </span>
          </div>
        </div>

        <div className="st-header__right">
          <span className="st-live" title={t.studioSub}>
            <span className="st-live__dot" aria-hidden="true" />
            {lang === 'en' ? 'Live snapshot' : 'نسخة منشورة'}
          </span>
          <button
            type="button"
            className="st-lang"
            onClick={() => setLang((current) => (current === 'ar' ? 'en' : 'ar'))}
            aria-label={lang === 'en' ? 'العربية' : 'English'}
          >
            {lang === 'en' ? 'AR' : 'EN'}
          </button>
          <button type="button" className="st-exit" onClick={() => onExit?.()} title={t.exitHint}>
            <IconExit size={16} />
            <span>{t.exit}</span>
          </button>
        </div>
      </header>

      <HistoryRail
        items={session.conversations}
        activeId={session.conversationId}
        opening={session.opening}
        loading={session.listLoading && !session.conversations.length}
        search={session.search}
        onSearch={session.setSearch}
        onSelect={openConversation}
        onNew={newConversation}
        open={railOpen}
        onClose={() => setRailOpen(false)}
        t={t}
        onExit={() => onExit?.()}
      />

      <main className="st-stage">
        {/* The stage renders exactly one state. A CSS entrance animates it; no
            exit animation can ever gate or hide the thread. */}
        {hasThread ? (
          <div className="st-stage__thread">
            <Thread
              messages={session.messages}
              lang={lang}
              t={t}
              busy={session.busy}
              stage={session.stage}
              notice={session.notice}
              scrollTick={session.scrollTick}
              scrollerRef={scrollerRef}
              lenisRef={lenisRef}
              onEdit={session.editQuestion}
              onRetry={session.retry}
              onSubmitClarification={(text) => send(text, { inputMethod: 'clarification' })}
              onDrill={session.openDrill}
              onExport={() => session.setNotice('')}
              onOpenHistory={() => setRailOpen(true)}
            />
          </div>
        ) : (
          <div className="st-stage__hero">
            <Hero lang={lang} t={t} onPick={(question) => send(question)} />
          </div>
        )}

        <div className="st-dock">
          {fatal ? <p className="st-fatal" role="alert">{fatal}</p> : null}
          {!fatal ? (
            <Composer
              value={input}
              onChange={changeInput}
              onSend={(text) => send(text, { inputMethod: 'text' })}
              onStop={session.stop}
              busy={session.busy}
              voice={voice}
              t={t}
              lang={lang}
              inputRef={inputRef}
              followUps={hasThread ? session.followUps : []}
              onFollowUp={(text) => send(text, { inputMethod: 'followup' })}
              hideFollowUps={!hasThread}
            />
          ) : null}
        </div>
      </main>

      <Drilldown drill={session.drill} lang={lang} t={t} onClose={session.closeDrill} />
    </div>
  );
}
