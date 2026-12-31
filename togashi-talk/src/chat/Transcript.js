import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import Furigana from '../shared/Furigana';
import { prefersReducedMotion } from '../shared/viewport';
import { standingImage } from './avatars/AvatarView';
import ChatVoiceButton from './ChatVoiceButton';
import RagEvidence from './RagEvidence';
import WaitingDots from './WaitingDots';
import { canSpeak } from './useChatVoice';

const NEAR_BOTTOM = 60; // いちばん下からこれだけ離れるまでは、下を見ているものとする（px）。

function Portrait({ avatar }) {
  return <div className="talk-avatar" aria-hidden="true"><img src={standingImage(avatar)} alt="" /></div>;
}

function Message({ message, author, avatar, playback }) {
  const { sender, text, time, rag } = message;
  return (
    <article className={`talk-message message-${sender}`}>
      {sender === 'lord' && <Portrait avatar={avatar} />}
      <div className="talk-message-body">
        <div className="talk-author">
          <span>{sender === 'lord' ? <Furigana>家通</Furigana> : <bdi>{author}</bdi>}</span>
          {time && <span className="talk-time">{time}</span>}
        </div>
        <div className="talk-bubble"><Furigana>{text}</Furigana></div>
        {canSpeak(message) && <ChatVoiceButton message={message} playback={playback} />}
        <RagEvidence result={rag} />
      </div>
    </article>
  );
}

// 新しい発言に合わせて下へ送る。上を読み返している間は動かさず、返事が届いたことだけを知らせる。
function useFollowing(messages, thinking, visible) {
  const scroller = useRef(null);
  const content = useRef(null);
  const following = useRef('end'); // 'end'＝いちばん下、'start'＝長い発言の書き出し、''＝上を読み返している
  const lastTop = useRef(0);
  const [unread, setUnread] = useState(false);

  const slideTo = (top) => scroller.current.scrollTo?.({ top, behavior: prefersReducedMotion() ? 'instant' : 'smooth' });

  function showLatest() {
    const box = scroller.current;
    const latest = box.querySelector('.talk-messages > :last-child');
    // 画面に収まらない返事は、書き出しが見える所で止める。
    const tall = messages.at(-1).sender === 'lord' && !thinking && latest.offsetHeight > box.clientHeight - 35;
    const start = box.scrollTop + latest.getBoundingClientRect().top - box.getBoundingClientRect().top - 15;
    slideTo(messages.length === 1 ? 0 : tall ? start : box.scrollHeight);
    following.current = messages.length === 1 || tall ? 'start' : 'end';
    setUnread(false);
  }

  function watchScroll() {
    const { scrollTop, scrollHeight, clientHeight } = scroller.current;
    if (scrollHeight - scrollTop - clientHeight < NEAR_BOTTOM) {
      following.current = 'end';
      setUnread(false);
    } else if (scrollTop < lastTop.current) following.current = '';
    lastTop.current = scrollTop;
  }

  useEffect(() => {
    if (!visible) return;
    if (following.current || messages.at(-1).sender === 'user') showLatest();
    else if (!thinking) setUnread(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- 発言が増えたときと、会話を開いたときだけ送る。
  }, [visible, messages, thinking]);

  // ふりがなが遅れて付いたり、キーボードで欄が縮んだりしても、いちばん下を見ている人には下を見せ続ける。
  // 画面を離れるとき、欄が消えるのと同時に見張りをやめるよう、useLayoutEffect を使う。
  useLayoutEffect(() => {
    if (!visible || !window.ResizeObserver) return undefined;
    const openedSources = () => content.current.querySelectorAll('details[open]').length;
    let opened = openedSources();
    const resized = new ResizeObserver(() => {
      const before = opened;
      opened = openedSources();
      if (opened > before) following.current = ''; // 開いた資料を読むので、動かさない。
      else if (following.current === 'end') slideTo(scroller.current.scrollHeight);
    });
    resized.observe(content.current);
    resized.observe(scroller.current);
    return () => resized.disconnect();
  }, [visible]);

  return { scroller, content, watchScroll, unread, showLatest };
}

export default function Transcript({ conversation, authorOf, avatar, playback, visible, slow, onReset }) {
  const { messages, thinking, progress, shared } = conversation;
  const { scroller, content, watchScroll, unread, showLatest } = useFollowing(messages, thinking, visible);

  return (
    <section id="conversation-panel" className="talk-panel" aria-labelledby="conversation-title" hidden={!visible}>
      <header className="talk-heading">
        <h2 id="conversation-title"><Furigana>会話</Furigana></h2>
      </header>

      {shared && (
        <div className="shared-chat-banner">
          <span><Furigana>共有された会話</Furigana></span>
          <button type="button" className="quiet-button" onClick={onReset}><Furigana>新しい会話を始める</Furigana></button>
        </div>
      )}

      <div className="talk-transcript" ref={scroller} onScroll={watchScroll}>
        <div ref={content}>
          <div className="talk-messages" role="log" aria-label="会話">
            {messages.map((message) => <Message key={message.id} message={message} author={authorOf(message)} avatar={avatar} playback={playback} />)}
          </div>

          {thinking && (
            <div className="talk-message message-lord">
              <Portrait avatar={avatar} />
              <div className="talk-waiting" role="status">
                <span><Furigana>{progress}</Furigana></span>
                <WaitingDots />
                {slow && <p><Furigana>{slow}</Furigana></p>}
              </div>
            </div>
          )}
        </div>
      </div>
      {unread && <button type="button" className="quiet-button talk-unread" onClick={showLatest}><Furigana>新しい返事を見る</Furigana> <span aria-hidden="true">↓</span></button>}
    </section>
  );
}
