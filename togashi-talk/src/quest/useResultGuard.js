import { useRef } from 'react';

const GUARD_MS = 400;

// 対戦中の連打が、現れたばかりの結果画面のボタンに当たらないようにする。
export default function useResultGuard() {
  const shownAt = useRef(-Infinity);
  return {
    showResult: () => { shownAt.current = performance.now(); },
    guard: (action) => () => { if (performance.now() - shownAt.current >= GUARD_MS) action(); }
  };
}
