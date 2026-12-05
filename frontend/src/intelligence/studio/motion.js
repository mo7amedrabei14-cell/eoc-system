// Motion responsibilities, one owner per job:
//   GSAP        → coordinated enter/exit timelines and the hero→thread morph.
//   Framer      → component-level transitions (turns, progress, drawer, results).
//   Lenis       → the conversation scroller only.
//
// Every timeline here is fail-open. The stylesheet already renders the final
// layout, so if GSAP throws, the tab is hidden, the user asked for reduced
// motion, or the compositor is paused (a screenshot or an automated capture),
// the stage is settled to its readable final frame instead of staying empty.
import { gsap } from 'gsap';

export const EASE = [0.22, 1, 0.36, 1];
export const EASE_OUT = 'power3.out';

export function prefersReducedMotion() {
  try {
    return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  } catch {
    return false;
  }
}

function q(root, selector) {
  return root ? root.querySelectorAll(selector) : [];
}

function curtainOf(root) {
  return root ? root.querySelector('[data-enter="curtain"]') : null;
}

/** Put every entrance element at its final, readable frame. */
function settle(root) {
  if (!root) return;
  try {
    gsap.killTweensOf(['[data-enter]', '[data-enter="curtain"]']);
    gsap.set(root.querySelectorAll('[data-enter]'), { opacity: 1, x: 0, y: 0, clearProps: 'transform' });
    const curtain = curtainOf(root);
    if (curtain) gsap.set(curtain, { yPercent: 100, opacity: 1, pointerEvents: 'none' });
  } catch {
    // A missing GSAP tween must not hide content: CSS already shows it.
  }
}

/**
 * Entrance. Resolves when the stage is settled, never before.
 * A safety timer plus a visibility listener guarantee the final frame even
 * when the browser throttles or pauses timeline ticks.
 */
export function playEnter(root) {
  if (!root) return Promise.resolve();
  if (prefersReducedMotion() || document.visibilityState === 'hidden') {
    settle(root);
    return Promise.resolve();
  }

  let timer = 0;
  let visibilityListener = null;
  const finish = () => {
    window.clearTimeout(timer);
    if (visibilityListener) document.removeEventListener('visibilitychange', visibilityListener);
    settle(root);
  };
  try {
    timer = window.setTimeout(finish, 2000);
    visibilityListener = () => {
      if (document.visibilityState === 'hidden') finish();
    };
    document.addEventListener('visibilitychange', visibilityListener);

    const tl = gsap.timeline({ onComplete: finish });
    // The curtain is already off-screen; the entrance never depends on it.
    tl.fromTo('[data-enter="header"]', { opacity: 0.9, y: -8 }, { opacity: 1, y: 0, duration: 0.45, ease: EASE_OUT }, 0)
      .fromTo(q(root, '[data-enter="rail"]'), { opacity: 0.9, x: 10 }, { opacity: 1, x: 0, duration: 0.5, ease: EASE_OUT }, 0.05)
      .fromTo(q(root, '[data-enter="hero"]'), { opacity: 0.9, y: 10 }, { opacity: 1, y: 0, duration: 0.55, ease: EASE_OUT, stagger: 0.05 }, 0.08);
    return Promise.resolve(tl).then(finish, finish);
  } catch {
    finish();
    return Promise.resolve();
  }
}

/** Reverse curtain before the route is released. Always resolves. */
export function playExit(root) {
  if (!root || prefersReducedMotion()) return Promise.resolve();
  try {
    const tl = gsap.timeline();
    tl.to(q(root, '.st-chrome, .st-hero, .st-thread, .st-dock'), {
      y: -10,
      opacity: 0,
      duration: 0.24,
      ease: 'power2.in',
      stagger: 0.02,
    }).fromTo(
      '[data-enter="curtain"]',
      { yPercent: 100, opacity: 1 },
      { yPercent: 0, duration: 0.42, ease: 'power4.inOut' },
      0.1
    );
    return Promise.resolve(tl).catch(() => undefined);
  } catch {
    return Promise.resolve();
  }
}

/** Compress the hero away when the first question is committed. */
export function morphHeroOut(heroEl) {
  if (!heroEl || prefersReducedMotion()) return Promise.resolve();
  try {
    return Promise.resolve(
      gsap.to(heroEl, { opacity: 0, y: -14, scale: 0.99, duration: 0.36, ease: 'power2.inOut' })
    ).catch(() => undefined);
  } catch {
    return Promise.resolve();
  }
}

export function setCurtainVisible(root) {
  const curtain = curtainOf(root);
  if (!curtain) return;
  try {
    // Parked below the viewport until an exit actually needs it.
    gsap.set(curtain, { yPercent: 100, opacity: 1, pointerEvents: 'none' });
  } catch {
    // The stylesheet already parks it off-screen.
  }
}

export function cleanupGsap(root) {
  if (!root) return;
  try {
    gsap.killTweensOf(root.querySelectorAll('*'));
  } catch {
    // Nothing to clean.
  }
}
