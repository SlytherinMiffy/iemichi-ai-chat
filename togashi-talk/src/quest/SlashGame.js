import React, { useEffect, useRef, useState } from 'react';
import Furigana from '../shared/Furigana';
import Phrases from './Phrases';
import { CloudMass, Moon } from './QuestArt';
import useResultGuard from './useResultGuard';
import susuki from '../assets/quest/susuki.svg';
import './SlashGame.css';

const RANKS = [
  { under: 230, rank: 'すごい速さ！', comment: 'すごい！ ぼくがびっくりするくらい早かったよ。', bond: 25 },
  { under: 290, rank: 'すばやい！', comment: '早かったな！ 合図をよく見ていたね。', bond: 18 },
  { under: 380, rank: 'いいタイミング！', short: 'いい感じ！', comment: 'いいタイミング！ つぎはもっと早く押せるかな？', bond: 12 },
  { under: Infinity, rank: '合図を見つけた！', short: '見つけた！', comment: 'できたな！ もう一回やると、今より早く押せるかも。', bond: 8 }
];
const FOUL = { rank: 'フライング', comment: 'おしい！ つぎは「いまだ！」が出るまで待ってみてな。', bond: 0 };
const SCALE_FROM = 150;
const SCALE_TO = 450;

// 「はじめる」を続けて2回押しても、フライングにしない時間。合図は早くても1.8秒後に出る。
const SETTLE_MS = 400;

const evaluate = (ms) => RANKS.find(({ under }) => ms < under);

function TimeScale({ ms }) {
  const at = (Math.min(Math.max(ms, SCALE_FROM), SCALE_TO) - SCALE_FROM) / (SCALE_TO - SCALE_FROM) * 100;
  const reached = evaluate(ms);
  return (
    <div className="time-scale" aria-hidden="true">
      <span className="time-mark" style={{ left: `${at}%` }} />
      <ol>
        {RANKS.map((entry, index) => (
          <li key={entry.rank} className={entry === reached ? 'is-reached' : undefined}
            style={{ flexGrow: Math.min(entry.under, SCALE_TO) - (RANKS[index - 1]?.under ?? SCALE_FROM) }}>
            <Furigana>{entry.short ?? entry.rank}</Furigana>
          </li>
        ))}
      </ol>
    </div>
  );
}

export default function SlashGame({ portrait, onResult, onBond, onReport }) {
  // ready → waiting → strike → cut（記録あり）または foul
  const [phase, setPhase] = useState('ready');
  const [ms, setMs] = useState(null);
  const timer = useRef(null);
  const startedAt = useRef(0);
  const shownAt = useRef(0);
  const { showResult, guard } = useResultGuard();
  const targetRef = useRef(null);
  const armed = phase === 'waiting' || phase === 'strike';
  const ended = phase === 'cut' || phase === 'foul';

  useEffect(() => () => clearTimeout(timer.current), []);
  useEffect(() => { if (phase === 'waiting') targetRef.current?.focus({ preventScroll: true }); }, [phase]);

  function start() {
    onResult(null);
    setMs(null);
    setPhase('waiting');
    startedAt.current = performance.now();
    timer.current = setTimeout(() => {
      setPhase('strike');
      shownAt.current = performance.now();
    }, Math.floor(Math.random() * 2000) + 1800);
  }

  function strike() {
    const pressedAt = performance.now();
    if (pressedAt - startedAt.current < SETTLE_MS) return;
    showResult();
    if (phase === 'waiting') {
      clearTimeout(timer.current);
      setPhase('foul');
      return;
    }
    const time = Math.round(pressedAt - shownAt.current);
    setMs(time);
    setPhase('cut');
    onBond(evaluate(time).bond);
    onResult({ game: 'slash', score: time, tiebreak: 0 });
  }

  function strikeByKey(event) {
    if (event.repeat || (event.key !== ' ' && event.key !== 'Enter')) return;
    event.preventDefault();
    strike();
  }

  const outcome = phase === 'foul' ? FOUL : phase === 'cut' ? evaluate(ms) : null;
  return (
    <section className="slash" data-phase={phase} aria-labelledby="slash-title">
      <div className="slash-stage">
        <div className="slash-scene" aria-hidden="true">
          <Moon cut={phase === 'cut'} />
          <img className="slash-rival" src={portrait} alt="" draggable="false" />
          <img className="slash-grass" src={susuki} alt="" draggable="false" />
        </div>
        <h2 className={phase === 'ready' ? 'quest-plate slash-title' : 'quest-sr'} id="slash-title"><Furigana>刹那の居合勝負</Furigana></h2>

        {armed && (
          // 指を離したときではなく、押した瞬間に判定する。click は、読み上げソフトなどから押されたときのために残す。
          <button ref={targetRef} type="button" className="slash-target" onClick={strike} onKeyDown={strikeByKey}
            onPointerDown={(event) => { if (event.button === 0) strike(); }}>
            <strong>{phase === 'strike' ? 'いまだ！' : <Furigana>構え</Furigana>}</strong>
            <span><Furigana>{phase === 'strike' ? '今すぐ押す' : '合図が出るまで待つ'}</Furigana></span>
          </button>
        )}

        {phase === 'ready' && (
          <div className="slash-note">
            <CloudMass />
            <p><Phrases>「いまだ！」の合図が出たら、画面をすばやく押してください。</Phrases></p>
            <button type="button" className="game-btn primary slash-start" onClick={start}>はじめる</button>
          </div>
        )}

        {ended && (
          <div className="slash-note slash-outcome">
            <CloudMass />
            <div role="status">
              <p className="slash-rank"><Furigana>{outcome.rank}</Furigana></p>
              {phase === 'cut' && <p className="slash-time">{(ms / 1000).toFixed(3)}<small><Furigana>秒</Furigana></small></p>}
            </div>
            {phase === 'cut' && <TimeScale ms={ms} />}
            <p><strong><Furigana>家通</Furigana></strong><Phrases>{`「${outcome.comment}」`}</Phrases></p>
            {outcome.bond > 0 && <p className="slash-facts"><Furigana>{`親愛度 +${outcome.bond}`}</Furigana></p>}
            <div className="quest-buttons">
              <button type="button" className="game-btn primary" onClick={guard(start)}><Furigana>もう一度対戦</Furigana></button>
              <button type="button" className="game-btn" onClick={guard(() => onReport(phase === 'foul'
                ? '居合の手合わせでフライングしてしまった……！'
                : `居合の手合わせで【${ms / 1000}秒 (${outcome.rank})】を記録した！`))}><Furigana>結果を家通に伝える</Furigana></button>
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
