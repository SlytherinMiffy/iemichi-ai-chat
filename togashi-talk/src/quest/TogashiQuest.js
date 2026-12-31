import React, { useEffect, useRef, useState } from 'react';
import './TogashiQuest.css';
import Dialog from '../shared/Dialog';
import Furigana from '../shared/Furigana';
import { firstProfileId } from '../profile/profiles';
import { GAMES, gameName } from './games';
import { formatScore, QuestRanking, QuestScoreBar, QuestScoreDialog, useLocalQuestBest } from './QuestRankings';
import { CloudMass, GoldLeaf, Moon, StairCloud, Triad } from './QuestArt';
import QuestGuide, { GuideSteps } from './QuestGuide';
import Phrases from './Phrases';
import SlashGame from './SlashGame';
import TacticsGame from './TacticsGame';
import kagaField from '../assets/quest/kinpaku.svg';
import susuki from '../assets/quest/susuki.svg';

const KAGA_CLEAR_SCORE = 22;
const MAX_CLEAR_TIME_MS = 86_400_000;
const kagaPath = process.env.PUBLIC_URL + '/kaga-no-jin/index.html';

// ゲーム選択の屏風。一扇に一つずつ、ゲームの世界を描く。
// ART は扇いっぱいの地の絵、MOTIF は金雲や題字に隠れない場所に置く絵。
const PANEL_ART = {
  kaga: <img className="panel-field" src={kagaField} alt="" draggable="false" />,
  slash: <img className="panel-grass" src={susuki} alt="" draggable="false" />
};
const PANEL_MOTIF = { tactics: <Triad />, slash: <Moon cut /> };
// 対戦の途中でも、見出しの「遊び方」から決まりを見直せるゲーム。居合は、始める前の画面に全部書いてある。
const HAS_HELP = ['kaga', 'tactics'];

function validKagaResult({ score, tiebreak }) {
  return Number.isInteger(score) && score >= 0 && score <= KAGA_CLEAR_SCORE
    && (score === KAGA_CLEAR_SCORE ? Number.isInteger(tiebreak) && tiebreak >= 1 && tiebreak <= MAX_CLEAR_TIME_MS : tiebreak === 0);
}

function QuestMenu({ best, onOpen }) {
  return (
    <section className="quest-picker" aria-label="ゲーム一覧">
      <ul className="byobu">
        {GAMES.map(({ id, name, type, description }, index) => (
          <li className={`byobu-panel byobu-panel--${id}`} key={id}>
            <div className="panel-face">
              <div className="panel-art" aria-hidden="true">{PANEL_ART[id]}</div>
              {PANEL_MOTIF[id] && <div className="panel-motif" aria-hidden="true">{PANEL_MOTIF[id]}</div>}
              <StairCloud rises={index % 2 ? 'left' : 'right'} />
              <CloudMass />
              <div className="panel-copy">
                <p className="game-kind"><Furigana>{type}</Furigana></p>
                <p className="game-card-description" id={`game-${id}-description`}><Phrases>{description}</Phrases></p>
                {best[id] && <p className="quest-game-best">
                  <Furigana>自己ベスト</Furigana>{' '}
                  <strong><Furigana>{formatScore(id, best[id].score, best[id].tiebreak)}</Furigana></strong>
                </p>}
                <div className="quest-buttons">
                  <button type="button" className="game-btn primary quest-play-button" id={`quest-play-${id}`} aria-label={name + 'をプレイ'}
                    disabled={id === 'kaga' && process.env.REACT_APP_ENABLE_KAGA !== 'true'} aria-describedby={`game-${id}-description`} onClick={(event) => onOpen(id, event)}>
                    {id === 'kaga' && process.env.REACT_APP_ENABLE_KAGA !== 'true' ? '素材未収録' : 'プレイ'}
                  </button>
                  <button type="button" className="game-btn" id={`quest-guide-${id}`} aria-label={name + 'の遊び方'}
                    onClick={(event) => onOpen('guide-' + id, event)}>
                    <Furigana>遊び方</Furigana>
                  </button>
                </div>
              </div>
              <h2 className="quest-plate"><Furigana>{name}</Furigana></h2>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

// gameMode は menu・ranking・guide-ゲーム・ゲームのどれか。onPlaying には、途中でやめると消える対戦の最中かどうかを伝える。
// covered は、上に確認の小窓が出ているかどうか。
export default function TogashiQuest({ gameMode, onSelectGame, inert = false, covered = false, onBond, onReport, onPlaying, profile, portrait }) {
  // いま終わった対戦。次の対戦を始めるか、画面を移ると消える。
  const [result, setResult] = useState(null);
  const [best, recordBest] = useLocalQuestBest(profile?.id);
  const [rankingGame, setRankingGame] = useState('kaga');
  const [rankingRevision, setRankingRevision] = useState(0);
  const [registering, setRegistering] = useState(null);
  const [helping, setHelping] = useState(false);
  const [battling, setBattling] = useState(false); // 加賀の陣の合戦の最中かどうか
  const gameFrame = useRef(null);
  const heading = useRef(null);
  const guideHeading = useRef(null);
  const menuControl = useRef(null);
  const guide = GAMES.find(({ id }) => gameMode === 'guide-' + id)?.id;

  // 加賀の陣の合戦を止める。合戦の外（見出しやメニュー）を押したときと、上に小窓が開いたときに送る。
  const pauseBattle = useRef(() => gameFrame.current?.contentWindow?.postMessage({ type: 'togashi-kaga-pause' }, window.location.origin)).current;
  const finish = useRef((record) => setResult(record && { game: record.game, improved: recordBest(record) })).current;

  useEffect(() => {
    setResult(null);
    setHelping(false);
    if (gameMode !== 'kaga') return undefined;
    function receive({ origin, source, data }) {
      if (origin !== window.location.origin || source !== gameFrame.current?.contentWindow) return;
      if (data?.type === 'togashi-kaga-start') finish(null);
      if (data?.type === 'togashi-kaga-result' && validKagaResult(data)) finish({ game: 'kaga', score: data.score, tiebreak: data.tiebreak });
      if (/^togashi-kaga-(start|result|title)$/.test(data?.type)) {
        onPlaying(data.type === 'togashi-kaga-start');
        setBattling(data.type === 'togashi-kaga-start');
      }
    }
    window.addEventListener('message', receive);
    window.addEventListener('pointerdown', pauseBattle, true);
    return () => {
      window.removeEventListener('message', receive);
      window.removeEventListener('pointerdown', pauseBattle, true);
      onPlaying(false);
      setBattling(false);
    };
  }, [gameMode, finish, onPlaying, pauseBattle]);

  useEffect(() => {
    if (covered) pauseBattle();
  }, [covered, pauseBattle]);

  useEffect(() => {
    if (inert) return;
    if (gameMode === 'menu' && menuControl.current) {
      const control = document.getElementById(menuControl.current);
      menuControl.current = null;
      if (control) {
        control.focus();
        return;
      }
    }
    (guide ? guideHeading : heading).current?.focus({ preventScroll: true });
  }, [gameMode, guide, inert]);

  function viewRanking(id) {
    setRankingGame(id);
    setRankingRevision((value) => value + 1);
    setRegistering(null);
    onSelectGame('ranking');
  }

  // 一覧から開いた画面から戻ったときは、押したボタンにフォーカスを返す。
  function openFromMenu(mode, event) {
    menuControl.current = event.currentTarget.id;
    if (mode === 'ranking') viewRanking(rankingGame);
    else onSelectGame(mode);
  }

  const kagaSrc = profile && profile.id !== firstProfileId ? `${kagaPath}?profile=${profile.id}` : kagaPath;
  const minigame = { portrait, onBond, onReport, onResult: finish };

  return (
    <main className={`quest${gameMode === 'menu' ? ' quest-menu' : ''}${battling ? ' is-battling' : ''}`} aria-labelledby="quest-heading" inert={inert}>
      <GoldLeaf />
      <header className="quest-page-heading">
        <div className="quest-title">
          <h1 id="quest-heading" ref={heading} tabIndex={-1}><Furigana>富樫クエスト</Furigana></h1>
          {profile && <p className="quest-player">プレイヤー <bdi>{profile.name}</bdi></p>}
        </div>
        <div className="quest-heading-buttons">
          {HAS_HELP.includes(gameMode) && !result && (
            <button type="button" className="quiet-button" aria-label="遊び方" onClick={() => setHelping(true)}><Furigana>遊び方</Furigana></button>
          )}
          {gameMode === 'menu' ? (
            <button type="button" className="quiet-button" id="quest-menu-ranking" onClick={(event) => openFromMenu('ranking', event)}>ランキング</button>
          ) : (
            <button type="button" className="quiet-button" aria-label="クエスト一覧" onClick={() => onSelectGame('menu')}>
              <span aria-hidden="true">‹ </span><span className="quest-back-name">クエスト</span><Furigana>一覧</Furigana>
            </button>
          )}
        </div>
      </header>

      {gameMode === 'menu' ? <QuestMenu best={best} onOpen={openFromMenu} />
        : gameMode === 'ranking' ? (
          <QuestRanking key={rankingRevision} game={rankingGame} onGame={setRankingGame} best={best[rankingGame]}
            onPlay={onSelectGame} onRegister={setRegistering} profile={profile} />
        ) : guide ? <QuestGuide game={guide} portrait={portrait} headingRef={guideHeading} onPlay={() => onSelectGame(guide)} />
          : gameMode === 'kaga' ? <iframe ref={gameFrame} title="加賀の陣" src={kagaSrc} />
            : gameMode === 'tactics' ? <TacticsGame {...minigame} playerName={profile?.name} onPlaying={onPlaying} />
              : <SlashGame {...minigame} />}

      {result && best[result.game] && (
        <QuestScoreBar best={best[result.game]} improved={result.improved} onRegister={() => setRegistering(best[result.game])} />
      )}
      {registering && (
        <QuestScoreDialog result={registering} onClose={() => setRegistering(null)} onView={() => viewRanking(registering.game)} profile={profile} />
      )}
      {helping && HAS_HELP.includes(gameMode) && (
        <Dialog title={gameName(gameMode) + 'の遊び方'} onClose={() => setHelping(false)}><GuideSteps game={gameMode} portrait={portrait} /></Dialog>
      )}
    </main>
  );
}
