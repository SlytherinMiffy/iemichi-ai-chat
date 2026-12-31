import React, { useEffect, useRef, useState } from 'react';
import Dialog from '../shared/Dialog';
import Furigana from '../shared/Furigana';
import useDelay from '../shared/useDelay';
import { firstProfileId, normalizeName, profileKey, readStored, writeStored } from '../profile/profiles';
import { GAMES, gameName } from './games';
import './QuestRankings.css';

const endpoint = '/api/quest/rankings';
const bestKey = 'togashi-quest-best';
const nameKey = 'togashi-quest-name';
const KAGA_CLEAR = 22;
const TOP = 20; // サーバーが返す人数
const UNREACHABLE = 'ランキングにつながりませんでした。少し待ってから、もう一度試してください。';
const ORDER = {
  kaga: 'たおした敵の数が多い順です。22人全員をたおすとクリアで、速いほど上になります。',
  tactics: '少ないターンで勝った順です。',
  slash: '合図から押すまでの時間が短い順です。'
};

const beats = (result, old) => !old || (result.score === old.score
  ? result.tiebreak < old.tiebreak
  : result.game === 'kaga' ? result.score > old.score : result.score < old.score);

// このブラウザーに残す自己ベスト。record は記録を渡すと、自己ベストを更新したかどうかを返す。
export function useLocalQuestBest(profileId) {
  const key = profileKey(bestKey, profileId);
  const [best, setBest] = useState(() => readStored(key, {}));
  const latest = useRef(best);

  function record(result) {
    if (!beats(result, latest.current[result.game])) return false;
    latest.current = { ...latest.current, [result.game]: result };
    setBest(latest.current);
    writeStored(key, latest.current);
    return true;
  }
  return [best, record];
}

function seconds(ms) {
  const minutes = Math.floor(ms / 60000);
  return (minutes ? minutes + '分' : '') + ((ms % 60000) / 1000).toFixed(3) + '秒';
}

export function formatScore(game, score, tiebreak) {
  if (game === 'kaga') return score === KAGA_CLEAR ? 'クリア ' + seconds(tiebreak) : score + '人撃破';
  return game === 'tactics' ? score + 'ターン' : seconds(score);
}

async function requestRankings(profile, query, options) {
  let response;
  let payload;
  try {
    response = await fetch(endpoint + query, {
      ...options,
      headers: { ...options.headers, ...(profile && profile.id !== firstProfileId && { 'X-Quest-Profile': profile.id }) }
    });
    payload = await response.json();
  } catch (failure) {
    if (failure.name === 'AbortError') throw failure;
    throw new Error(UNREACHABLE);
  }
  if (!response.ok) throw new Error(payload.message || UNREACHABLE);
  return payload;
}

export function QuestRanking({ game, onGame, best, onPlay, onRegister, profile }) {
  const [entries, setEntries] = useState(null);
  const [error, setError] = useState('');
  const [version, setVersion] = useState(0);
  const slow = useDelay(!entries && !error, 400);

  useEffect(() => {
    const controller = new AbortController();
    setEntries(null);
    setError('');
    requestRankings(profile, '?game=' + game, { signal: controller.signal })
      .then((payload) => { if (!controller.signal.aborted) setEntries(payload.entries); })
      .catch((failure) => { if (!controller.signal.aborted) setError(failure.message); });
    return () => controller.abort();
  }, [game, profile, version]);

  const reload = () => setVersion((value) => value + 1);
  const mine = entries?.find((entry) => entry.mine);
  const own = best ?? mine;
  const posted = mine && own && mine.score === own.score && mine.tiebreak === own.tiebreak;

  return (
    <section className="quest-page" aria-labelledby="ranking-title">
      <div className="quest-page-scroll">
        <div className="quest-page-content">
          <div className="ranking-top">
            <h2 id="ranking-title">ランキング</h2>
            <button className="quiet-button" type="button" aria-label="ランキングを更新" onClick={reload}><Furigana>更新</Furigana></button>
          </div>
          <div className="ranking-games" role="group" aria-label="ゲーム">
            {GAMES.map(({ id, name, lines }) => (
              <button key={id} type="button" aria-label={name} aria-pressed={id === game} onClick={() => onGame(id)}>
                {lines.map((line) => <span key={line} className="phrase"><Furigana>{line}</Furigana></span>)}
              </button>
            ))}
          </div>

          <section className="ranking-own" aria-labelledby="ranking-own-title">
            <h3 id="ranking-own-title">{profile && <><bdi>{profile.name}</bdi>の</>}<Furigana>自己ベスト</Furigana></h3>
            {own ? <strong><Furigana>{formatScore(game, own.score, own.tiebreak)}</Furigana></strong> : <p><Furigana>まだ記録がありません。</Furigana></p>}
            {!own ? entries && (
              <button className="game-btn primary" type="button" aria-label={gameName(game) + 'をプレイ'} onClick={() => onPlay(game)}>プレイ</button>
            ) : posted ? (
              <p className="ranking-place"><Furigana>{`いま${mine.rank}位`}</Furigana></p>
            ) : entries && (
              <button className="game-btn primary" type="button" aria-label="ランキングに登録" onClick={() => onRegister(own)}><Furigana>ランキングに登録</Furigana></button>
            )}
          </section>

          {error ? (
            <div className="ranking-message" role="alert">
              <p><Furigana>{error}</Furigana></p>
              <button className="game-btn" type="button" aria-label="もう一度読み込む" onClick={reload}><Furigana>もう一度読み込む</Furigana></button>
            </div>
          ) : !entries ? (
            <p className="ranking-message" role="status">{slow && <Furigana>ランキングを読み込んでいます…</Furigana>}</p>
          ) : entries.length ? (
            <>
              <table className="ranking-table">
                <caption><Furigana>{ORDER[game]}</Furigana></caption>
                <thead><tr><th scope="col"><Furigana>順位</Furigana></th><th scope="col"><Furigana>名前</Furigana></th><th scope="col"><Furigana>記録</Furigana></th></tr></thead>
                <tbody>
                  {entries.map(({ rank, name, score, tiebreak, mine: isMine }, index) => (
                    <tr key={index} className={isMine ? 'is-mine' : undefined}>
                      <td>{rank}</td>
                      <td className="ranking-name"><bdi>{name}</bdi>{isMine && <span className="ranking-you">あなた</span>}</td>
                      <td><Furigana>{formatScore(game, score, tiebreak)}</Furigana></td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {entries.length === TOP && <p className="ranking-rule"><Furigana>{`上位${TOP}人までのせています。`}</Furigana></p>}
            </>
          ) : (
            <>
              <p className="ranking-message"><Furigana>まだだれも登録していません。最初の記録を残しましょう。</Furigana></p>
              <p className="ranking-rule"><Furigana>{ORDER[game]}</Furigana></p>
            </>
          )}
        </div>
      </div>
    </section>
  );
}

// ゲームが終わったあとに出す、自己ベストの帯。登録するのは、今回の記録ではなく自己ベスト。
export function QuestScoreBar({ best, improved, onRegister }) {
  return (
    <footer className="quest-score-bar">
      <p><Furigana>{improved ? '自己ベスト更新！' : '自己ベスト'}</Furigana> <strong><Furigana>{formatScore(best.game, best.score, best.tiebreak)}</Furigana></strong></p>
      <button type="button" className="quiet-button" aria-label="ランキングに登録" onClick={onRegister}><Furigana>ランキングに登録</Furigana></button>
    </footer>
  );
}

export function QuestScoreDialog({ result, onClose, onView, profile }) {
  const input = useRef(null);
  const [name, setName] = useState(() => profile?.name ?? readStored(nameKey, ''));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [saved, setSaved] = useState('');

  async function submit(event) {
    event.preventDefault();
    if (saving) return;
    const displayName = normalizeName(name);
    if (!displayName) {
      setError('のせる名前を、20文字以内で入力してください。');
      input.current?.focus();
      return;
    }
    setSaving(true);
    setError('');
    try {
      const { improved } = await requestRankings(profile, '', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ...result, name: displayName })
      });
      if (!profile) writeStored(nameKey, displayName);
      setSaved(improved ? 'ランキングに登録しました。' : '前に登録した記録が、そのまま残っています。');
    } catch (failure) {
      setError(failure.message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <Dialog title="ランキングに登録" onClose={onClose}>
      <p className="ranking-result"><span><Furigana>{gameName(result.game)}</Furigana></span> <strong><Furigana>{formatScore(result.game, result.score, result.tiebreak)}</Furigana></strong></p>
      {saved ? (
        <>
          <p role="status"><Furigana>{saved}</Furigana></p>
          <button className="game-btn primary" type="button" aria-label="ランキングを見る" onClick={onView}><Furigana>ランキングを見る</Furigana></button>
        </>
      ) : (
        <form className="ranking-form" onSubmit={submit} noValidate>
          {profile ? <p>「<bdi>{profile.name}</bdi>」<Furigana>の名前でのせます。名前と記録は、ランキングを開いた人みんなに見えます。</Furigana></p> : (
            <>
              <label htmlFor="ranking-name"><Furigana>のせる名前</Furigana></label>
              <input ref={input} id="ranking-name" type="text" aria-label="のせる名前" aria-describedby="ranking-name-note" aria-invalid={Boolean(error)}
                autoComplete="nickname" data-autofocus value={name} onChange={(event) => { setName(event.target.value); setError(''); }} />
              <p id="ranking-name-note"><Furigana>名前と記録は、ランキングを開いた人みんなに見えます。本名は書かないでください。</Furigana></p>
            </>
          )}
          {error && <p className="ranking-error" role="alert"><Furigana>{error}</Furigana></p>}
          <button className="game-btn primary" type="submit" aria-label="登録する" aria-disabled={saving} data-autofocus={profile ? '' : undefined}>
            <Furigana>{saving ? '登録しています…' : '登録する'}</Furigana>
          </button>
        </form>
      )}
    </Dialog>
  );
}
