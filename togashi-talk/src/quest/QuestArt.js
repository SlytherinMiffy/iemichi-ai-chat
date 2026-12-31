import React from 'react';
import kinpaku from '../assets/quest/kinpaku.svg';

// 絵はすべて図形で描く。金地の柄は GoldLeaf を一度置き、各雲から参照する。
export function GoldLeaf() {
  return (
    <svg className="quest-defs" width="0" height="0" aria-hidden="true">
      <defs>
        <pattern id="quest-kinpaku" width="420" height="420" patternUnits="userSpaceOnUse">
          <rect width="420" height="420" fill="#dbb86c" />
          <image href={kinpaku} width="420" height="420" />
        </pattern>
      </defs>
    </svg>
  );
}

const STAIRS = 'M0 0H-134a16 16 0 0 0 0 32H-254a16 16 0 0 0 0 32H-364a16 16 0 0 0 0 32H-3000V3000H0z';

// 屏風の扇の下にかかる金雲。片側へ段々に高くなる。
export function StairCloud({ rises }) {
  return (
    <svg className={`kinun kinun--${rises}`} aria-hidden="true">
      <svg x={rises === 'right' ? '100%' : '0'} overflow="visible"><path fill="url(#quest-kinpaku)" d={STAIRS} /></svg>
    </svg>
  );
}

const ROWS = [150, 262, 400, 470, 560, 520, 590, 540, 604, 560, 596, 530, 600, 570, 590, 545, 600, 560, 590, 540];
const MASS = `M-900 0${ROWS.map((x) => `H${x}a16 16 0 0 1 0 32`).join('')}V3000H-900z`;

// 画面の左下からわく金雲。大きさは CSS の幅で決まる。
export function CloudMass() {
  return <svg className="kinun kinun--mass" viewBox="0 0 600 640" aria-hidden="true"><path fill="url(#quest-kinpaku)" d={MASS} /></svg>;
}

// 兵種と特別な手の紋。地の色は --mon-ground で変える。
const MON = {
  horse: <>
    <path fill="currentColor" d="M34 88c-1-15 4-24 12-32-6 2-13 3-18 7-4 3-9 1-11-3-1-3 0-6 3-9l15-19c2-6 6-11 12-14l3-9 6 8c17 3 27 17 27 38 0 13-3 24-6 33z" />
    <circle className="mon-ground" cx="45" cy="37" r="2.6" />
    <path className="mon-cut" d="M27 60c6-3 12-4 18-4M36 32c2 9 4 16 12 24M66 30l-9 5M72 42l-11 4M74 56l-12 2M74 70h-12" />
  </>,
  spear: <>
    <path fill="currentColor" d="M47.8 34h4.4v58h-4.4zM50 4c5 8 7 15 6 22l-3 5h-6l-3-5c-1-7 1-14 6-22zM44 32h12v4H44z" />
    <path className="mon-tassel" d="M45 37h10l3 15-4-3-4 5-4-5-4 3z" />
  </>,
  bow: <>
    <g fill="none" stroke="currentColor">
      <path d="M62 9C28 22 24 66 58 92" strokeWidth="5" strokeLinecap="round" />
      <path d="M62 9 58 92" strokeWidth="1.6" />
      <path d="M14 53h70" strokeWidth="3" />
    </g>
    <path fill="currentColor" d="M6 53l14-6v12zM74 53l6-8h12l-6 8 6 8H80z" />
  </>,
  ambush: <>
    <path fill="currentColor" d="M50 8c4 14 22 21 22 40 0 13-9 21-22 21s-22-8-22-20c0-9 5-14 9-20 1 6 4 9 7 10 2-11 0-20 6-31zM44 73h12l-3 20h-6z" />
    <path className="mon-ground" d="M51 38c2 7 10 10 10 18 0 6-5 9-11 9s-11-4-11-9 4-7 6-10c1 3 2 4 4 4 2-4 0-8 2-12z" />
  </>,
  heal: <>
    <path fill="currentColor" d="M50 14c6 0 9 3 12 8l22 40c5 10 1 20-10 20H26c-11 0-15-10-10-20l22-40c3-5 6-8 12-8z" />
    <path className="mon-ground" d="M50 20c3 0 5 2 7 5l22 40c3 6 0 11-6 11H27c-6 0-9-5-6-11l22-40c2-3 4-5 7-5z" />
    <path fill="currentColor" d="M36 54h28v24H36z" />
  </>
};

export function Mon({ kind }) {
  return <svg className="mon" viewBox="-8 -4 116 108" aria-hidden="true">{MON[kind]}</svg>;
}

// 月と太刀筋。cut のときは、太刀筋に沿って月が二つにずれる。
export function Moon({ cut = false }) {
  return (
    <svg className={`moon${cut ? ' is-cut' : ''}`} viewBox="-100 -100 200 200" aria-hidden="true">
      {cut ? (
        <g transform="rotate(-24)">
          <path className="moon-half moon-upper" d="M-99.99-1.5A100 100 0 0 1 99.99-1.5z" />
          <path className="moon-half moon-lower" d="M-99.99 1.5A100 100 0 0 0 99.99 1.5z" />
          <path className="moon-blade" d="M-1100 0Q0-6.4 1100 0Q0 6.4-1100 0z" />
        </g>
      ) : <circle className="moon-half" r="100" />}
    </svg>
  );
}

// 三すくみの図。矢印の先の手に勝つ。
export function Triad() {
  return (
    <div className="triad">
      <svg viewBox="0 0 300 330">
        <path className="triad-path" d="M205 92C240 122 252 150 252 182M188 262C164 272 136 272 112 262M48 182C48 150 60 122 95 92" />
        <path className="triad-head" d="M252 200l-10-20h20zM94 252l22-2-9 20zM108 80l-8 21-13-15z" />
      </svg>
      {['horse', 'bow', 'spear'].map((kind) => <span key={kind} className={`triad-${kind}`}><Mon kind={kind} /></span>)}
    </div>
  );
}

// 陣の旗。一本が体力1で、減った分だけ端から倒れる。
export function Troops({ side, hp, of }) {
  return (
    <div className={`troops troops--${side}`} aria-hidden="true">
      {Array.from({ length: of }, (_, index) => (
        <i key={index} className={index < hp ? undefined : 'is-down'} style={{ '--order': (of - 1 - index) % 14 }} />
      ))}
    </div>
  );
}
