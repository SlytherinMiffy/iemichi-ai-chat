import { useEffect, useRef, useState } from 'react';
import StudyWorksheet from '../verification/StudyWorksheet';
import useDelay from '../shared/useDelay';
import './ChatScreen.css';
import CharacterStage from './CharacterStage';
import ChatVoiceButton from './ChatVoiceButton';
import Composer from './Composer';
import Suggestions from './Suggestions';
import Transcript from './Transcript';
import { bondLevel } from './bond';
import { suggestionsFor } from './topics';
import { canSpeak } from './useChatVoice';

const GREETINGS = [
  '来てくれてうれしいよ。今日は何を話そうか？',
  '白いきつねの話、きみはもう聞いたことがあるかい？',
  'むかしの野々市のことなら、ぼくに聞いてみてな。',
  'ひと休みしたら、いっしょにゲームであそぼうか。'
];
const GREETING_MS = 5000;
const GREETING_BOND = 3;

const SLOW_MS = 10000;
const SLOW = 'もう少しかかりそうだよ。次に聞きたいことを書いて待っていてね。';


// 家通のあいさつ。押すたびにひと言話し、しばらくすると消える。
function useGreeting(onGreet) {
  const [words, setWords] = useState('');
  const timer = useRef(null);
  useEffect(() => () => clearTimeout(timer.current), []);
  function greet() {
    clearTimeout(timer.current);
    const others = GREETINGS.filter(greeting => greeting !== words);
    setWords(others[Math.floor(Math.random() * others.length)]);
    timer.current = setTimeout(() => setWords(''), GREETING_MS);
    onGreet();
  }
  return [words, greet];
}

function StudyTask({ study }) {
  if (!study.scope) return <p className="study-chat-state" role="status">{study.label || '検証資料を読み込んでいます…'}</p>;
  return (
    <details className="study-chat-task">
      <summary>検証の問題と回答用紙</summary>
      <p>{study.label}</p>
      <StudyWorksheet questions={study.scope.questions || []} gradable={study.scope.gradable} />
    </details>
  );
}

export default function ChatScreen({ conversation, playback, playerName, authorOf, study, scene, avatar, onSelectAvatar, compact, historyShown, onToggleHistory, onReset, inert }) {
  const { messages, thinking, ready, failure, progress, shared, bondExp, gainBond } = conversation;
  const [greeting, greet] = useGreeting(() => { playback.stop(); gainBond(GREETING_BOND); });
  const slow = useDelay(thinking, SLOW_MS) && SLOW;
  const latest = messages.at(-1);

  const said = thinking ? [progress, slow].filter(Boolean).join('\n') : latest.sender === 'lord' ? latest.text.replace(/\n{2,}/g, '\n') : '';
  const caption = playerName && messages.length === 1 && !shared && !thinking ? `${playerName}さん、${said}` : said;
  const activity = thinking ? 'thinking' : playback.status?.phase === 'playing' ? 'speaking' : greeting ? 'greeting' : 'idle';

  function submit() {
    if (!study || study.scope) conversation.send();
  }

  // 資料限定の検証では、条件をそろえるために、元の配置のまま質問の例も出さない。
  return (
    <main className={`talk-stage scene-${scene}${study ? '' : ' talk-room'}${historyShown ? '' : ' is-portrait-expanded'}`} inert={inert}>
      <CharacterStage
        bond={bondLevel(bondExp)}
        quote={greeting}
        caption={compact && historyShown ? '' : caption}
        activity={activity}
        avatar={avatar}
        onSelectAvatar={onSelectAvatar}
        mouth={playback.level}
        expanded={!historyShown}
        onToggleView={() => { playback.stop(); onToggleHistory(); }}
        onGreet={greet}
        voiceControl={!historyShown && !thinking && !greeting && canSpeak(latest) && <>
          <ChatVoiceButton message={latest} playback={playback} />
          <small className="chat-voice-credit">AIで作った合成音声</small>
        </>}
      />
      <Transcript conversation={conversation} authorOf={authorOf} avatar={avatar} playback={playback} visible={historyShown} slow={slow} onReset={onReset} />
      <Composer conversation={conversation} onSubmit={submit}>
        {study ? <StudyTask study={study} />
          : !failure && !shared && <Suggestions questions={suggestionsFor(messages)} disabled={!ready} resting={thinking} onAsk={conversation.ask} />}
      </Composer>
    </main>
  );
}
