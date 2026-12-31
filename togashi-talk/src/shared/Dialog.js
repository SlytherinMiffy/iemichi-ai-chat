import { useEffect, useId, useRef } from 'react';
import Furigana from './Furigana';
import './Dialog.css';

// 画面の上に開く小窓。Escapeキー、外側、「閉じる」で閉じ、開いたボタンにフォーカスが戻る。
// 開いたときは data-autofocus の付いた部品、なければ最初のボタンにフォーカスする。
export default function Dialog({ title, onClose, closeButton = true, children }) {
  const titleId = useId();
  const box = useRef(null);
  const pressedOutside = useRef(false); // 中の文字を選んだまま外で指を離しても、閉じない。

  useEffect(() => {
    const node = box.current;
    if (node.open) return;
    node.showModal();
    node.querySelector('[data-autofocus]')?.focus();
  }, []);

  const close = () => box.current.close();
  return (
    <dialog ref={box} className="dialog" aria-labelledby={titleId} onClose={onClose}
      onPointerDown={(event) => { pressedOutside.current = event.target === box.current; }}
      onClick={(event) => { if (event.target === box.current && pressedOutside.current) close(); }}>
      <div className="dialog-body">
        <div className="dialog-top">
          <h2 id={titleId}><Furigana>{title}</Furigana></h2>
          {closeButton && <button type="button" className="quiet-button" onClick={close}><Furigana>閉じる</Furigana></button>}
        </div>
        {children}
      </div>
    </dialog>
  );
}

// 取り消せない操作の前に確かめる。action は「何が起きるか」が分かる言葉にする。
export function ConfirmDialog({ title, action, keep = 'やめておく', onConfirm, onClose, children }) {
  return (
    <Dialog title={title} onClose={onClose} closeButton={false}>
      <p><Furigana>{children}</Furigana></p>
      <div className="dialog-actions">
        <button type="button" className="quiet-button" data-autofocus onClick={(event) => event.currentTarget.closest('dialog').close()}><Furigana>{keep}</Furigana></button>
        <button type="button" className="quiet-button strong-button" onClick={(event) => { event.currentTarget.closest('dialog').close(); onConfirm(); }}><Furigana>{action}</Furigana></button>
      </div>
    </Dialog>
  );
}
