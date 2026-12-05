// Full-screen route for the analysis studio.
// It deliberately lives outside the dashboard shell: no sidebar, header or page
// padding exists here. Authentication is the same token the dashboard stores;
// permissions stay enforced by the API. Leaving the route restores the page for
// the user and returns them to the Intelligence module.
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { Navigate, useNavigate } from 'react-router-dom';
import { MotionConfig } from 'framer-motion';
import StudioShell from './StudioShell';
import { cleanupGsap, playEnter, playExit, prefersReducedMotion, setCurtainVisible } from './motion';
import { canUseStudio, readSession } from './auth';
import eocMark from '../../logo1.jpg.png';
import './studio.css';

export default function StudioRoute() {
  const navigate = useNavigate();
  const rootRef = useRef(null);
  const leaving = useRef(false);
  // Checked once on mount: the same stored session and role the dashboard reads.
  const [access] = useState(() => {
    const session = readSession();
    return session && canUseStudio(session.user) ? 'granted' : 'denied';
  });

  const exit = useCallback(async () => {
    if (leaving.current) return;
    leaving.current = true;
    await playExit(rootRef.current);
    try {
      sessionStorage.setItem('eoc_return_to_intel', '1');
    } catch {
      // Nothing to restore if storage is blocked.
    }
    navigate('/dashboard', { replace: true });
  }, [navigate]);

  // Scroll locking: the experience owns the viewport while it is mounted.
  useLayoutEffect(() => {
    const { body, documentElement } = document;
    const previous = {
      bodyOverflow: body.style.overflow,
      htmlOverflow: documentElement.style.overflow,
      bodyOverscroll: body.style.overscrollBehavior,
    };
    body.style.overflow = 'hidden';
    documentElement.style.overflow = 'hidden';
    body.style.overscrollBehavior = 'none';
    return () => {
      body.style.overflow = previous.bodyOverflow;
      documentElement.style.overflow = previous.htmlOverflow;
      body.style.overscrollBehavior = previous.bodyOverscroll;
    };
  }, []);

  useLayoutEffect(() => {
    setCurtainVisible(rootRef.current);
    playEnter(rootRef.current);
    return () => cleanupGsap(rootRef.current);
  }, []);

  useEffect(() => {
    const onKey = (event) => {
      if (event.key !== 'Escape' || event.defaultPrevented) return;
      if (document.querySelector('.st-drawer, .st-rail-sheet')) return;
      const active = document.activeElement;
      if (active && active.closest('textarea, input')) {
        active.blur();
        return;
      }
      exit();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [exit]);

  // Focus restoration: entering focuses the composer; on unmount the dashboard
  // gets focus back on its main region when it exists.
  useEffect(() => () => {
    const target = document.querySelector('#main-scroll-container h1, #main-scroll-container');
    if (target && target.focus) {
      target.setAttribute('tabindex', target.getAttribute('tabindex') || '-1');
      target.focus({ preventScroll: true });
    }
  }, []);

  if (access === 'denied') return <Navigate to="/dashboard" replace />;

  return (
    <MotionConfig reducedMotion="user">
      <div className="st-viewport">
        <StudioShell lang="ar" onExit={exit} rootRef={rootRef} />
        <div className="st-curtain" data-enter="curtain" aria-hidden="true">
          <img className="st-curtain__mark" src={eocMark} alt="" width="56" height="56" />
          <span className="st-curtain__text">EOC</span>
        </div>
      </div>
    </MotionConfig>
  );
}
