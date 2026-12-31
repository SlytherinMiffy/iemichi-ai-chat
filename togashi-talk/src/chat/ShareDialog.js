import { useState } from 'react';
import Dialog from '../shared/Dialog';
import Furigana from '../shared/Furigana';
import { shareUrl } from './shareLink';

const onThisComputer = () => ['localhost', '127.0.0.1', '[::1]'].includes(window.location.hostname);

export default function ShareDialog({ messages, bondExp, authorOf, onClose }) {
  const [withQuestions, setWithQuestions] = useState(false);
  const [feedback, setFeedback] = useState('');
  const shared = messages.filter(({ sender }) => withQuestions || sender === 'lord').map((message) => ({
    id: message.id, sender: message.sender, ...(message.sender === 'user' && { author: authorOf(message) }),
    text: message.text, time: message.time
  }));
  const url = shareUrl(shared, bondExp);
  const text = shared.map(({ sender, author, text: said }) => `${sender === 'lord' ? '富樫家通' : author}　${said}`).join('\n\n');

  async function copy(content, done) {
    try {
      await navigator.clipboard.writeText(content);
      setFeedback(done);
    } catch {
      setFeedback('コピーできませんでした。欄の文字を選んでコピーしてください。');
    }
  }

  return (
    <Dialog title="会話を共有" onClose={onClose}>
      <label className="share-choice"><input type="checkbox" checked={withQuestions} onChange={(event) => { setWithQuestions(event.target.checked); setFeedback(''); }} /> <span><Furigana>自分の質問も含める</Furigana></span></label>
      <div className="share-preview" tabIndex={0} aria-label="共有する文章"><Furigana>{text}</Furigana></div>
      <label><Furigana>共有URL</Furigana><input type="text" readOnly value={url} onFocus={(event) => event.target.select()} /></label>
      <div className="dialog-actions">
        <button type="button" className="quiet-button" onClick={() => copy(url, '共有URLをコピーしました。')}>URLをコピー</button>
        <button type="button" className="quiet-button" onClick={() => copy(text, '対話録をコピーしました。')}><Furigana>文章をコピー</Furigana></button>
        {!onThisComputer() && <>
          <a className="quiet-button" href={`https://twitter.com/intent/tweet?url=${encodeURIComponent(url)}`} target="_blank" rel="noopener noreferrer"><span><Furigana>Xで共有</Furigana></span></a>
          <a className="quiet-button" href={`https://social-plugins.line.me/lineit/share?url=${encodeURIComponent(url)}`} target="_blank" rel="noopener noreferrer"><span><Furigana>LINEで共有</Furigana></span></a>
        </>}
      </div>
      {feedback && <p role="status"><Furigana>{feedback}</Furigana></p>}
    </Dialog>
  );
}
