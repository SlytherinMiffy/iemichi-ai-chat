import { useEffect, useId, useRef, useState } from 'react';
import Furigana from './Furigana';
import './Menu.css';

// ボタンを押すと下に開く一覧。外側、Escapeキー、ほかの部品への移動で閉じる。
// 中のボタンを押したときも閉じる。続けて使う部品には data-keep-open を付ける。
export default function Menu({ label, children }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const root = useRef(null);
  const button = useRef(null);

  useEffect(() => {
    if (!open) return undefined;
    const close = () => setOpen(false);
    const outside = (event) => { if (!root.current.contains(event.target)) close(); };
    document.addEventListener('pointerdown', outside);
    window.addEventListener('blur', close); // ゲーム（iframe）を押したとき
    return () => {
      document.removeEventListener('pointerdown', outside);
      window.removeEventListener('blur', close);
    };
  }, [open]);

  function closeAndReturn() {
    setOpen(false);
    button.current.focus();
  }

  return (
    <div className="menu" ref={root}
      onKeyDown={(event) => { if (event.key === 'Escape' && open) closeAndReturn(); }}
      onBlur={({ relatedTarget }) => { if (relatedTarget && !root.current.contains(relatedTarget)) setOpen(false); }}>
      <button ref={button} type="button" className="quiet-button menu-button" aria-expanded={open} aria-controls={id} onClick={() => setOpen(!open)}>
        <span><Furigana>{label}</Furigana></span>
      </button>
      {/* 選んだ小窓を閉じたときに戻ってこられるように、先にこのボタンへフォーカスを移す。 */}
      <div id={id} className="menu-panel" hidden={!open}
        onClickCapture={({ target }) => { if (target.closest('button') && !target.closest('[data-keep-open]')) closeAndReturn(); }}>
        {children}
      </div>
    </div>
  );
}
