import React, { useEffect } from 'react';
import './QuestEntrance.css';
import Furigana from '../shared/Furigana';

const COVER_MS = 445;
const REVEAL_MS = 985;

export default function QuestEntrance({ phase, onPhaseEnd }) {
  const duration = phase === 'cover' ? COVER_MS : REVEAL_MS;

  useEffect(() => {
    // 動きが途中で止まったり切られていたりして、終わりの知らせが来なくても先へ進む。
    const fallback = window.setTimeout(onPhaseEnd, duration + 120);
    return () => window.clearTimeout(fallback);
  }, [duration, onPhaseEnd]);

  return (
    <div
      className="quest-entrance"
      data-phase={phase}
      style={{ '--entrance-time': duration + 'ms' }}
      aria-hidden="true"
    >
      <div className="quest-entrance-paper paper-left" />
      <div className="quest-entrance-paper paper-right" onAnimationEnd={onPhaseEnd} />
      <div className="quest-entrance-title">
        <img src="/crest.svg" alt="" draggable="false" />
        <div className="quest-entrance-name"><Furigana>富樫クエスト</Furigana></div>
      </div>
    </div>
  );
}
