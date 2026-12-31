import React, { useEffect, useRef, useState } from 'react';
import Furigana from '../shared/Furigana';
import Phrases from './Phrases';
import { Mon, Troops } from './QuestArt';
import useResultGuard from './useResultGuard';
import './TacticsGame.css';

const FULL_HP = 30;
const CLASH_MS = 1200;

// 騎馬は弓に、弓は槍に、槍は騎馬に勝つ。win は勝ったときに減らす体力、draw は同じ手のときに双方が減る体力。
const UNITS = {
  horse: { name: '騎馬', beats: 'bow', win: 14, draw: 6 },
  spear: { name: '槍', beats: 'horse', win: 11, draw: 5 },
  bow: { name: '弓', beats: 'spear', win: 12, draw: 6 }
};
const KINDS = Object.keys(UNITS);
// 負けたときに自分が減らす体力。勝ったときに相手が減らす体力とは対にならない。
const LOSS = { horse: 10, spear: 12, bow: 14 };
const weakTo = (kind) => KINDS.find((other) => UNITS[other].beats === kind);

const SPECIALS = {
  ambush: { name: '奇襲', note: '必ず8減らす' },
  heal: { name: '回復', note: '10回復、4減る' }
};

const HINTS = {
  horse: ['騎馬の足音が聞こえるよ。', '騎馬かな？ ほかの手かも。'],
  spear: ['槍を持ったチームが見えるよ。', '槍かな？ ほかの手かも。'],
  bow: ['弓を持ったチームが見えるよ。', '弓かな？ ほかの手かも。']
};

function nextIntent() {
  const move = KINDS[Math.floor(Math.random() * KINDS.length)];
  const bluff = Math.random() < 0.25;
  const others = KINDS.filter((kind) => kind !== move);
  const shown = bluff ? others[Math.floor(Math.random() * others.length)] : move;
  return { move, hint: HINTS[shown][bluff ? 1 : 0] };
}

export function resolveTurn(card, enemy) {
  if (card === 'ambush') return { toLord: 8, toPlayer: 0, heal: 0, log: '奇襲が決まった！ 家通の体力が8減った。' };
  if (card === 'heal') return { toLord: 0, toPlayer: 4, heal: 10, log: '回復した！ でも、家通の攻撃で4減った。' };
  const mine = UNITS[card];
  const theirs = UNITS[enemy];
  if (card === enemy) {
    return { toLord: mine.draw, toPlayer: mine.draw, heal: 0, log: `どちらも${mine.name}！ 双方の体力が${mine.draw}減った。` };
  }
  return mine.beats === enemy
    ? { toLord: mine.win, toPlayer: 0, heal: 0, log: `${mine.name}は${theirs.name}に強い！ 家通の体力が${mine.win}減った。` }
    : { toLord: 0, toPlayer: LOSS[card], heal: 0, log: `${mine.name}は${theirs.name}に弱い。自分の体力が${LOSS[card]}減った。` };
}

const newBattle = () => ({
  playerHp: FULL_HP, lordHp: FULL_HP, turn: 1, ambush: 2, heal: 1, winner: null, clash: null,
  log: '家通の動きがヒントです。カードを選んでください。', intent: nextIntent()
});

function CampLabel({ name, hp }) {
  return (
    <p className="camp-label">
      <span className="camp-name">{name}</span>
      <span className="camp-hp"><small><Furigana>体力</Furigana></small> <strong>{hp}</strong> / {FULL_HP}</span>
    </p>
  );
}

function Token({ side, kind, change, lost, empty }) {
  return (
    <div className={`token token--${side}${kind ? ' is-open' : ''}${lost ? ' is-lost' : ''}`}>
      <div className="token-face">{kind ? <Mon kind={kind} /> : <span>{empty}</span>}</div>
      <span className="token-change">{change ? `${change > 0 ? '+' : '−'}${Math.abs(change)}` : ''}</span>
    </div>
  );
}

export default function TacticsGame({ portrait, playerName, onResult, onBond, onReport, onPlaying }) {
  const [battle, setBattle] = useState(newBattle);
  const [busy, setBusy] = useState(false);
  const timer = useRef(null);
  const resultRef = useRef(null);
  const { showResult, guard } = useResultGuard();
  const { playerHp, lordHp, turn, winner, clash, intent } = battle;
  const left = { ambush: battle.ambush, heal: battle.heal };
  const playing = !winner && (busy || turn > 1);

  useEffect(() => () => clearTimeout(timer.current), []);
  useEffect(() => {
    onPlaying(playing);
    return () => onPlaying(false);
  }, [onPlaying, playing]);
  useEffect(() => { if (winner) resultRef.current?.focus({ preventScroll: true }); }, [winner]);

  // 特別な手が使えないときの理由。使えるときは undefined。
  function blocked(card) {
    if (left[card] === 0) return '使いきった';
    if (card === 'heal' && playerHp >= FULL_HP) return '体力が満タン';
    return undefined;
  }

  function play(card) {
    if (busy || winner || blocked(card)) return;
    const { toLord, toPlayer, heal, log } = resolveTurn(card, intent.move);
    const nextLord = Math.max(lordHp - toLord, 0);
    const nextPlayer = Math.max(Math.min(playerHp + heal, FULL_HP) - toPlayer, 0);
    setBusy(true);
    setBattle({
      ...battle, log, lordHp: nextLord, playerHp: nextPlayer,
      ...(card in left && { [card]: left[card] - 1 }),
      // 攻撃は、カードと同じ数字を出す（残りの体力より大きくても、そのまま）。
      clash: { card, enemy: intent.move, player: heal ? nextPlayer - playerHp : -toPlayer, lord: -toLord,
        loser: card === 'heal' || toLord === toPlayer ? null : toLord > toPlayer ? 'lord' : 'player' }
    });
    // 出した手と減った旗を見てから、次のターンへ移る。
    timer.current = setTimeout(() => {
      setBusy(false);
      if (nextLord <= 0 || nextPlayer <= 0) showResult();
      if (nextLord <= 0) {
        setBattle((now) => ({ ...now, winner: 'player' }));
        onBond(35);
        onResult({ game: 'tactics', score: turn, tiebreak: 0 });
      } else if (nextPlayer <= 0) {
        setBattle((now) => ({ ...now, winner: 'lord' }));
        onBond(12);
      } else {
        setBattle((now) => ({ ...now, turn: now.turn + 1, intent: nextIntent(), clash: null }));
      }
    }, CLASH_MS);
  }

  function restart() {
    onResult(null);
    setBattle(newBattle());
  }

  const won = winner === 'player';
  return (
    <section className="tactics" aria-labelledby="tactics-title">
      <div className="tactics-field"><div className="tactics-ground">
        <h2 className="quest-plate tactics-title" id="tactics-title"><Furigana>知略タクティクス</Furigana></h2>

        <div className="camp camp--mine">
          <CampLabel name={<>{playerName && <bdi>{playerName}</bdi>}<span><Furigana>{playerName ? 'の陣営' : '自分の陣営'}</Furigana></span></>} hp={playerHp} />
          <Troops side="mine" hp={playerHp} of={FULL_HP} />
        </div>

        <div className="river">
          <p className="tactics-turn"><Furigana>{`${turn}ターン目`}</Furigana></p>
          <div className="tokens" aria-hidden="true">
            <Token side="mine" kind={clash?.card} change={clash?.player} lost={clash?.loser === 'player'}
              empty={<><Furigana>自分</Furigana><span className="token-more"><Furigana>の手</Furigana></span></>} />
            <Token side="lord" kind={clash?.enemy} change={clash?.lord} lost={clash?.loser === 'lord'} empty="？" />
          </div>
          <p className="tactics-log" role="status"><Phrases>{battle.log}</Phrases></p>
        </div>

        <div className="camp camp--lord">
          <img src={portrait} alt="富樫家通" draggable="false" />
          {!winner && <p className="lord-hint"><span className="quest-sr">家通の動き</span><Phrases>{intent.hint}</Phrases></p>}
          <CampLabel name={<Furigana>家通の陣営</Furigana>} hp={lordHp} />
          <Troops side="lord" hp={lordHp} of={FULL_HP} />
        </div>
      </div></div>

      {winner ? (
        <div className="tactics-hand tactics-result">
          <h3 ref={resultRef} tabIndex={-1}><Furigana>{won ? '勝利' : '家通の勝利'}</Furigana></h3>
          <p><Phrases>{won ? 'やるなあ！ きみの作戦にすっかりやられたよ。' : 'いい勝負だったな。つぎはちがうカードも試してみよう。'}</Phrases>
            <span className="tactics-facts"><span><Furigana>{`${turn}ターンで決着`}</Furigana></span> <span><Furigana>{won ? '親愛度 +35' : '親愛度 +12'}</Furigana></span></span></p>
          <div className="quest-buttons">
            <button type="button" className="game-btn on-dark primary" onClick={guard(restart)}><Furigana>もう一度対戦</Furigana></button>
            <button type="button" className="game-btn on-dark" onClick={guard(() => onReport(won
              ? `知略タクティクス合戦で家通公の軍勢を第${turn}ターンで見事撃破した！`
              : '知略タクティクス合戦で家通公と激闘を繰り広げたが、惜しくも敗れた……！'))}><Furigana>結果を家通に伝える</Furigana></button>
          </div>
        </div>
      ) : (
        <div className="tactics-hand" data-busy={busy || undefined}>
          <div className="unit-cards">
            {KINDS.map((kind) => {
              const { name, beats, win } = UNITS[kind];
              const strong = UNITS[beats].name;
              const weak = UNITS[weakTo(kind)].name;
              return (
                <button type="button" className="unit-card" key={kind} aria-disabled={busy} onClick={() => play(kind)}
                  aria-label={`${name} ${strong}に強い（${win}減らす） ${weak}に弱い（${LOSS[kind]}減る）`}>
                  <Mon kind={kind} />
                  <span className="unit-name"><Furigana>{name}</Furigana></span>
                  <span className="unit-odds">
                    <span className="is-win"><Furigana>{strong}</Furigana><span className="odds-word"><Furigana>に強い</Furigana></span> <b>{win}</b></span>
                    <span className="is-loss"><Furigana>{weak}</Furigana><span className="odds-word"><Furigana>に弱い</Furigana></span> <b>−{LOSS[kind]}</b></span>
                  </span>
                </button>
              );
            })}
          </div>
          <div className="special-cards">
            {Object.entries(SPECIALS).map(([kind, { name, note }]) => (
              <button type="button" className="special-card" key={kind} aria-disabled={busy} disabled={Boolean(blocked(kind))} onClick={() => play(kind)}>
                <Mon kind={kind} />
                <span><strong><Furigana>{name}</Furigana></strong> <small><Furigana>{`あと${left[kind]}回`}</Furigana></small>
                  <span className="special-note"><Furigana>{blocked(kind) ?? note}</Furigana></span></span>
              </button>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}
