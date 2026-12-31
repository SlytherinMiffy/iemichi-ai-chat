import React from 'react';
import Furigana from '../shared/Furigana';
import { usesTouch } from '../shared/viewport';
import { gameName } from './games';
import { GUIDE_PICTURES } from './GuidePictures';
import './QuestGuide.css';

// 遊び方。はじめに絵と短い文で見せ、細かい決まりは「くわしいルール」に分ける。
// 加賀の陣の操作は、使っている端末のものを出す。もう一方の操作は「くわしいルール」で読める。
const GUIDES = {
  kaga: (touch) => ({
    steps: [
      { picture: 'threeCamps', title: '三つの陣を守りぬく', text: '敵が三度おそってきます。三つめの陣で大将をたおせば勝ち。体力が0になると負けです。' },
      touch
        ? { picture: 'moveByTouch', title: '動いて、見回す', text: '左下の円を動かして歩きます。画面をなぞると、見る向きが変わります。' }
        : { picture: 'moveByKeys', title: '動いて、見回す', text: 'W・A・S・Dのキーで歩きます。マウスを動かすと、見る向きが変わります。' },
      touch
        ? { picture: 'attackByTouch', title: '刀で斬る、弓で射る', text: '「斬」を押すと斬ります。弓は、「射」を長押ししてから離すと射ます。' }
        : { picture: 'attackByMouse', title: '刀で斬る、弓で射る', text: '左クリックで斬ります。弓は、長押ししてから離すと射ます。1と2のキーで持ちかえます。' },
      { picture: 'whirlwind', title: '気迫をためて奥義', text: `攻撃を当てると気迫がたまります。満タンで${touch ? '「奥義」' : 'Q'}を押すと、まわりの敵をまとめて斬れます。` }
    ],
    rules: [
      '一つめと二つめの陣を突破すると、体力が少し回復します。',
      'パソコンでは、Fで近くの敵をけって押し返し、Escで一時停止します。矢印キーとスペースキーを使えば、マウスなしでも遊べます。',
      'スマホでは、「前蹴り」で近くの敵を押し返し、右上の「一時停止」で止めます。「弓へ」「刀へ」で持ちかえます。',
      touch ? 'パソコンでは、W・A・S・Dで歩き、マウスで向きを変え、左クリックで攻撃します。' : 'スマホでは、左下の円で歩き、画面をなぞって向きを変え、右下のボタンで攻撃します。',
      'たおした敵の数が記録になります。大将までたおした人どうしは、かかった時間が短いほど上になります。'
    ]
  }),
  tactics: () => ({
    steps: [
      { picture: 'hint', title: '家通の言葉を聞く', text: '家通が、つぎに出す手のヒントを言います。「ほかの手かも」と言ったら、気をつけましょう。' },
      { picture: 'triad', title: '強い手を選ぶ', text: '騎馬は弓に、弓は槍に、槍は騎馬に勝ちます。同じ手なら、どちらの体力も減ります。' },
      { picture: 'flags', title: '旗を残したほうが勝ち', text: '旗1本が体力1です。家通の30本を先に0にすると勝ちです。' },
      { picture: 'specials', title: '奇襲と回復も使う', text: '奇襲は、必ず8減らします。使えるのは2回です。回復は、体力が10もどります。使えるのは1回です。' }
    ],
    rules: [
      'カードの数字は、勝ったときに減らせる家通の体力と、負けたときに減る自分の体力です。',
      '回復は、体力が30より少ないときに使えます。30より多くはなりません。回復したターンは、家通の攻撃で4減ります。',
      'どちらの体力も同時に0になったら、自分の勝ちです。',
      '少ないターンで勝つほど、ランキングで上になります。'
    ]
  }),
  slash: (touch) => ({
    steps: [
      { picture: 'wait', title: '「構え」の間は待つ', text: '合図が出るまでの時間は、毎回ちがいます。先に押すとフライングです。' },
      { picture: 'strike', title: '「いまだ！」ですぐ押す', text: `画面のどこを押してもかまいません。${touch ? '' : 'スペースキーでも押せます。'}` },
      { picture: 'time', title: '速いほど、いい記録', text: '合図から押すまでの時間が記録になります。0.23秒より速ければ「すごい速さ！」です。' }
    ],
    rules: [
      'フライングのときは、記録が残りません。何度でもやり直せます。',
      '0.29秒より速いと「すばやい！」、0.38秒より速いと「いいタイミング！」、それより長いと「合図を見つけた！」です。'
    ]
  })
};

export function GuideSteps({ game, portrait }) {
  const { steps, rules } = GUIDES[game](usesTouch());
  return (
    <div className="guide">
      <ol className="guide-steps">
        {steps.map(({ picture, title, text }) => {
          const Picture = GUIDE_PICTURES[picture];
          return (
            <li key={picture} className="guide-step">
              <Picture portrait={portrait} />
              <h3><Furigana>{title}</Furigana></h3>
              <p><Furigana>{text}</Furigana></p>
            </li>
          );
        })}
      </ol>
      <details className="guide-rules">
        <summary><span><Furigana>くわしいルール</Furigana></span></summary>
        <ul>{rules.map((rule) => <li key={rule}><Furigana>{rule}</Furigana></li>)}</ul>
      </details>
    </div>
  );
}

export default function QuestGuide({ game, portrait, headingRef, onPlay }) {
  const title = gameName(game) + 'の遊び方';
  return (
    <section className="quest-page" aria-labelledby="quest-guide-title">
      <div className="quest-page-scroll">
        <div className="quest-page-content quest-page-content--wide">
          <h2 id="quest-guide-title" ref={headingRef} tabIndex={-1} aria-label={title}><Furigana>{title}</Furigana></h2>
          <GuideSteps game={game} portrait={portrait} />
        </div>
      </div>
      <footer className="quest-page-footer">
        <button type="button" className="game-btn primary" aria-label="ゲームを始める" onClick={onPlay}><Furigana>ゲームを始める</Furigana></button>
      </footer>
    </section>
  );
}
