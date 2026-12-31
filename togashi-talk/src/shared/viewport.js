import { useEffect, useState } from 'react';

const matches = query => Boolean(window.matchMedia?.(query).matches);

export const prefersReducedMotion = () => matches('(prefers-reduced-motion: reduce)');
export const allowsMotion = () => matches('(prefers-reduced-motion: no-preference)');
// 指で操作する端末か。加賀の陣（game.js）と同じ条件で見分ける。
export const usesTouch = () => matches('(pointer: coarse)') && navigator.maxTouchPoints > 0;

// 家通と会話を縦に並べる幅（px）。CSSの @media (max-width: 700px) とそろえる。
const COMPACT_WIDTH = 700;

export function useCompactLayout() {
  const [compact, setCompact] = useState(() => window.innerWidth <= COMPACT_WIDTH);
  useEffect(() => {
    const screen = window.matchMedia?.(`(max-width: ${COMPACT_WIDTH}px)`);
    const update = () => setCompact(screen.matches);
    screen?.addEventListener?.('change', update);
    return () => screen?.removeEventListener?.('change', update);
  }, []);
  return compact;
}

const SHORT_HEIGHT = 520;
const KEYBOARD_HEIGHT = 150; // 画面がこれより多く隠れていたら、文字を入力するキーボードが出ているものとする（px）。

// スマホで文字を入力するときなど、キーボードで隠れていない高さに画面を合わせる。
export function useVisibleHeight(ref) {
  useEffect(() => {
    const viewport = window.visualViewport;
    const root = ref.current;
    if (!viewport || !root) return undefined;
    const fit = () => {
      if (viewport.scale !== 1) return;
      root.style.setProperty('--visible-height', `${Math.round(viewport.height)}px`);
      root.toggleAttribute('data-short-viewport', viewport.height < SHORT_HEIGHT);
      root.toggleAttribute('data-keyboard', document.documentElement.clientHeight - viewport.height > KEYBOARD_HEIGHT);
    };
    fit();
    viewport.addEventListener('resize', fit);
    return () => viewport.removeEventListener('resize', fit);
  }, [ref]);
}
