import { useRef } from 'react';
import Furigana from '../shared/Furigana';
import useDelay from '../shared/useDelay';
import './Composer.css';
import { LONGEST_QUESTION } from './useConversation';

const COUNT_FROM = 240; // これより長くなったら、残りの文字数を出す。
const DOUBLE_TAP_MS = 800; // 「送信」を続けて押しても、「やめる」にならないようにする時間

// children は、質問の例など、入力欄のすぐ上に出すもの。
export default function Composer({ conversation, onSubmit, children }) {
  const { draft, setDraft, thinking, ready, failure, retry, stop } = conversation;
  const field = useRef(null);
  const stoppable = useDelay(thinking, DOUBLE_TAP_MS);

  function submit() {
    if (!draft.trim()) field.current.focus();
    else if (!thinking) onSubmit();
  }

  function submitOnEnter(event) {
    // 日本語の変換を決めるEnterでは送らない。
    if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing || event.keyCode === 229) return;
    event.preventDefault();
    submit();
  }

  return (
    <footer className="talk-composer">
      {failure && (
        <div className="composer-alert" role="alert">
          <p><Furigana>{failure.message}</Furigana></p>
          {failure.question && <button type="button" className="quiet-button" onClick={retry}><Furigana>もう一度送る</Furigana></button>}
        </div>
      )}
      {children}
      <form onSubmit={(event) => { event.preventDefault(); if (stoppable) stop(); else submit(); }}>
        <div className="question-box">
          {/* 書いた文と同じものを裏に敷き、入力欄の高さを合わせる。 */}
          <div className="question-field" data-value={draft}>
            <textarea ref={field} aria-label="質問" aria-describedby="composer-note" placeholder="家通にメッセージを送る" rows={1} enterKeyHint="send"
              maxLength={LONGEST_QUESTION} value={draft} onChange={(event) => setDraft(event.target.value)} onKeyDown={submitOnEnter} />
          </div>
          <button className="send-question" type="submit" data-stop={stoppable || undefined}>
            {stoppable ? 'やめる' : <><Furigana>送信</Furigana> <span aria-hidden="true">↑</span></>}
          </button>
        </div>
        <p id="composer-note" className="composer-note">
          <span><Furigana>{ready ? 'AIもまちがえるよ。名前や住所は書かないでね。' : '家通につないでいるよ…'}</Furigana></span>
          {draft.length >= COUNT_FROM && <span className="composer-count"><Furigana>{`あと${LONGEST_QUESTION - draft.length}文字`}</Furigana></span>}
        </p>
      </form>
    </footer>
  );
}
