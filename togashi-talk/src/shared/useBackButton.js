import { useEffect, useRef } from 'react';

const depthInHistory = () => window.history.state?.depth ?? 0;

// ブラウザーやスマホの「戻る」で、アプリから出ずに一つ前の画面へ戻れるようにする。
// depth はいまの画面の深さで、最初の画面が0。onBack は、その深さの画面へ戻したら true を返す。
export default function useBackButton(depth, onBack) {
  const latest = useRef(null);
  latest.current = { depth, onBack };
  const syncing = useRef(false);

  // 画面の中のボタンで移ったときも、「戻る」で行ける先が食い違わないように、履歴の深さをそろえる。
  const sync = useRef(() => {
    const shown = latest.current.depth;
    const extra = depthInHistory() - shown;
    if (extra > 0) {
      syncing.current = true;
      window.history.go(-extra);
    } else {
      for (let next = shown + extra + 1; next <= shown; next += 1) window.history.pushState({ depth: next }, '');
    }
  }).current;

  useEffect(() => {
    if (!syncing.current) sync();
  }, [depth, sync]);

  useEffect(() => {
    function moved() {
      if (syncing.current) {
        syncing.current = false;
        sync();
        return;
      }
      const target = depthInHistory();
      // 「進む」では画面を変えない。戻らなかったときも、履歴をいまの画面に合わせ直す。
      if (target > latest.current.depth || (target < latest.current.depth && !latest.current.onBack(target))) sync();
    }
    window.addEventListener('popstate', moved);
    return () => window.removeEventListener('popstate', moved);
  }, [sync]);
}
