// Motion responsibilities, one owner per job:
//   GSAP        → coordinated enter/exit timelines and the hero→thread morph.
//   Framer      → component-level transitions (turns, progress, drawer, results).
//   Lenis       → the conversation scroller only.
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

/** Curtain lift + chrome settle. Returns a promise the route awaits. */
function settle(root) {
  if (!root) return;
  gsap.set(root.querySelectorAll('[data-enter]'), { opacity: 1, x: 0, y: 0, clearProps: 'transform' });
  const curtain = root.querySelector('[data-enter="curtain"]');
  if (curtain) gsap.set(curtain, { opacity: 0, pointerEvents: 'none' });
}

export function playEnter(root) {
  // A hidden tab (background load, automated capture) must not wait for an
  // entrance timeline that the compositor will never advance: show the final
  // layout immediately instead of leaving an empty stage.
  if (!root || prefersReducedMotion() || document.visibilityState === 'hidden') {
    settle(root);
    return Promise.resolve();
  }
  const safety = window.setTimeout(() => settle(root), 2600);
  // A capture or a background switch freezes the compositor mid-timeline.
  // Settle to the final frame so the stage is never left empty.
  const onVisibility = () => {
    if (document.visibilityState === 'hidden') settle(root);
  };
  document.addEventListener('visibilitychange', onVisibility);
  const tl = gsap.timeline({ onComplete: () => document.removeEventListener('visibilitychange', onVisibility) });
  tl.fromTo('[data-enter="curtain"]', { yPercent: 102 }, { yPercent: 0, duration: 0.9, ease: 'power4.inOut' })
    // Readability floor: an interrupted entrance leaves legible text, never
    // an empty stage. Full opacity is reached in well under a second.
    .fromTo('[data-enter="header"]', { y: -18, opacity: 0.4 }, { y: 0, opacity: 1, duration: 0.6, ease: EASE_OUT }, 0.45)
    .fromTo(q(root, '[data-enter="rail"]'), { x: 26, opacity: 0.4 }, { x: 0, opacity: 1, duration: 0.7, ease: EASE_OUT, stagger: 0.05 }, 0.5)
    .fromTo(q(root, '[data-enter="hero"]'), { y: 22, opacity: 0.4 }, { y: 0, opacity: 1, duration: 0.8, ease: EASE_OUT, stagger: 0.08 }, 0.55)
    .fromTo('[data-enter="curtain"]', { opacity: 1 }, { opacity: 0, duration: 0.5, ease: 'power2.out', pointerEvents: 'none' }, 0.95)
    .add(() => window.clearTimeout(safety), 1);
  return tl.then(() => window.clearTimeout(safety));
}

/** Reverse curtain before the route is released. */
export function playExit(root) {
  if (!root || prefersReducedMotion()) return Promise.resolve();
  const tl = gsap.timeline();
  tl.to(q(root, '.st-chrome, .st-hero, .st-thread'), { y: -14, opacity: 0, duration: 0.28, ease: 'power2.in', stagger: 0.03 })
    .fromTo('[data-enter="curtain"]', { yPercent: 100, opacity: 1 }, { yPercent: 0, duration: 0.5, ease: 'power4.inOut' }, 0.12);
  return tl.then();
}

/** Compress the hero away when the first question is committed. */
export function morphHeroOut(heroEl) {
  if (!heroEl || prefersReducedMotion()) return Promise.resolve();
  return gsap.to(heroEl, { opacity: 0, y: -18, scale: 0.985, duration: 0.42, ease: 'power2.inOut' });
}

export function setCurtainVisible(root) {
  const curtain = root?.querySelector('[data-enter="curtain"]');
  if (curtain) gsap.set(curtain, { yPercent: 100, opacity: 1 });
}

export function cleanupGsap(root) {
  if (!root) return;
  gsap.killTweensOf(root.querySelectorAll('*'));
}
