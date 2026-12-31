import React from 'react';
import { Mon, Moon, Triad, Troops } from './QuestArt';

// 遊び方に添える小さな絵。ゲームの画面に出てくる形と色で描き、文を読む前に見当がつくようにする。
function Picture({ ground, children }) {
  return <div className={`guide-picture guide-picture--${ground}`} aria-hidden="true">{children}</div>;
}
const Drawing = ({ children }) => <svg className="guide-drawing" viewBox="0 0 120 90">{children}</svg>;

const Key = ({ x, y, children }) => (
  <g transform={`translate(${x} ${y})`}><rect className="guide-key" width="19" height="19" rx="3" /><text className="guide-key-name" x="9.5" y="13.8">{children}</text></g>
);
// 左のボタンを押しているマウス。hold は長押し。
const Mouse = ({ x, y, press, hold }) => (
  <g transform={`translate(${x} ${y})`}>
    <rect className="guide-line" width="22" height="32" rx="11" />
    {press && <path className="guide-accent" d="M11 0v13H0v-2A11 11 0 0 1 11 0z" />}
    <path className="guide-line" d="M11 0v13M0 13h22" />
    {hold && <path className="guide-accent-line" d="M-5 14a16 16 0 0 1 9-15" />}
  </g>
);
const Button = ({ x, children }) => (
  <g transform={`translate(${x} 66)`}><circle className="guide-key" r="15" /><text className="guide-button-name" y="6">{children}</text></g>
);
const Blade = () => <path className="guide-solid" d="M10 47 6 43l5-4-2-3 3-3 3 2C29 29 42 18 51 5c-1 18-15 32-31 37l1 3-4 2-2-2z" />;
const Bow = () => <svg x="66" y="2" width="48" height="45" viewBox="-8 -4 116 108" overflow="visible"><Mon kind="bow" /></svg>;

export const GUIDE_PICTURES = {
  // 加賀の陣
  threeCamps: () => (
    <Picture ground="dusk">
      <Drawing>
        {['一', '二', '三'].map((number, index) => (
          <g key={number} transform={`translate(${17 + index * 32} 38)`}>
            <path className="guide-pole" d="M0 48V-6h21" />
            <rect className="guide-banner" x="2" y="-3" width="19" height="38" />
            <text className="guide-banner-name" x="11.5" y="16">{number}</text>
          </g>
        ))}
        {/* 三つめの陣にだけ、大将の兜を置く。 */}
        <path className="guide-gold" d="M92.500 17c-1-3-9-3-12-13 1 6 0 9 3 12zM92.500 17c1-3 9-3 12-13-1 6 0 9-3 12z" />
        <path className="guide-solid" d="M82 24a10.500 10.500 0 0 1 21 0zM78 25h29l3 5H75z" />
      </Drawing>
    </Picture>
  ),
  moveByKeys: () => (
    <Picture ground="dusk">
      <Drawing>
        <Key x={30} y={24}>W</Key><Key x={9} y={45}>A</Key><Key x={30} y={45}>S</Key><Key x={51} y={45}>D</Key>
        <Mouse x={87} y={28} />
        <path className="guide-line" d="M80 71h36M85 66l-5 5 5 5M111 66l5 5-5 5" />
      </Drawing>
    </Picture>
  ),
  moveByTouch: () => (
    <Picture ground="dusk">
      <Drawing>
        <circle className="guide-line" cx="33" cy="52" r="24" /><circle className="guide-solid" cx="43" cy="42" r="10" />
        <path className="guide-line" d="M70 30h42M75 25l-5 5 5 5M107 25l5 5-5 5" /><circle className="guide-solid" cx="91" cy="54" r="8" /><circle className="guide-line" cx="91" cy="54" r="14" />
      </Drawing>
    </Picture>
  ),
  attackByMouse: () => (
    <Picture ground="dusk"><Drawing><Blade /><Bow /><Mouse x={19} y={52} press /><Mouse x={79} y={52} press hold /></Drawing></Picture>
  ),
  attackByTouch: () => (
    <Picture ground="dusk"><Drawing><Blade /><Bow /><Button x={30}>斬</Button><Button x={90}>射</Button></Drawing></Picture>
  ),
  whirlwind: () => (
    <Picture ground="dusk">
      <Drawing>
        <path className="guide-gold" d="M60 4a30 30 0 1 0 30 30h-5a25 25 0 1 1-25-25z" />
        <path className="guide-solid" d="M60 25l6 16-6-3-6 3z" />
        <path className="guide-foe" d="M60 1l5 5-5 5-5-5zM29 29l5 5-5 5-5-5zM60 59l5 5-5 5-5-5zM91 29l5 5-5 5-5-5z" />
        <rect className="guide-line" x="22" y="78" width="76" height="7" /><rect className="guide-gold" x="23" y="79" width="74" height="5" />
      </Drawing>
    </Picture>
  ),

  // 知略タクティクス
  hint: ({ portrait }) => (
    <Picture ground="river">
      <span className="guide-bubble"><Mon kind="spear" /></span>
      <img className="guide-lord" src={portrait} alt="" draggable="false" />
    </Picture>
  ),
  triad: () => <Picture ground="river"><Triad /></Picture>,
  flags: () => <Picture ground="gold"><Troops side="mine" hp={9} of={12} /><Troops side="lord" hp={2} of={12} /></Picture>,
  specials: () => (
    <Picture ground="tray">
      <span className="guide-special"><Mon kind="ambush" />−8</span>
      <span className="guide-special"><Mon kind="heal" />+10</span>
    </Picture>
  ),

  // 刹那の居合勝負
  wait: () => <Picture ground="night"><Moon /><strong className="guide-word">構え</strong></Picture>,
  strike: () => (
    <Picture ground="signal">
      <Moon /><strong className="guide-word">いまだ！</strong>
      <Drawing>
        <path className="guide-hand" d="M80 45a4.500 4.500 0 0 1 9 0v15l15 4a6 6 0 0 1 4.500 7L106 86H86L71.500 70a4.300 4.300 0 0 1 6-6l2.500 2z" />
      </Drawing>
    </Picture>
  ),
  time: () => (
    <Picture ground="gold">
      <span className="guide-time">0.215<small>秒</small></span>
      <Drawing>
        <path className="guide-ink" d="M32 51h12l-6 8z" />
        {['var(--enji)', '#b0573f', 'var(--kin-line)', '#6d5a45'].map((color, index) => <rect key={color} fill={color} x={12 + [0, 25, 44, 72][index]} y="62" width={[24, 18, 27, 24][index]} height="8" />)}
      </Drawing>
    </Picture>
  )
};
