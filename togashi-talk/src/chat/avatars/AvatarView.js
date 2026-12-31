import React, { useLayoutEffect, useRef, useState, useSyncExternalStore } from 'react';
import { readStored, writeStored } from '../../profile/profiles';
import { prefersReducedMotion } from '../../shared/viewport';
import './Avatar.css';
import { approach, bodyFrame, facing, POSTER, ZOOM } from './framing';

// reach は向ける範囲（度）。yaw は左右、low と high は見上げる・見下ろす限界、step はボタン1回で回る角度。
// 2.5D版は1枚の絵なので、崩れない範囲にとどめる。
export const AVATARS = [
  { id: '3d', label: '3D', load: () => import('./model3d'), reach: { yaw: Infinity, low: -30, high: 45, step: 45 } },
];
const FRONT = { yaw: 0, pitch: 0 };
const DEFAULT_AVATAR = '3d'; // アプリを初めて開いたときに見せる方
const storageKey = 'togashi-avatar-view';

const watchers = new Set();
let unsaved = null; // 保存できないブラウザーで選んだもの

export function savedAvatar() {
  const saved = readStored(storageKey, unsaved);
  return AVATARS.some(({ id }) => id === saved) ? saved : DEFAULT_AVATAR;
}

function selectAvatar(id) {
  writeStored(storageKey, id);
  unsaved = readStored(storageKey, null) === id ? null : id;
  watchers.forEach(notify => notify());
}

function watch(notify) {
  watchers.add(notify);
  return () => watchers.delete(notify);
}

// 選んでいる家通。名前の画面で選んでも会話の画面で選んでも、両方に反映される。
export function useAvatar() {
  return [useSyncExternalStore(watch, savedAvatar), selectAvatar];
}

// 動く家通を描けるまでの間と、会話のアイコンなどで使う全身の静止画。待機の最初のコマと同じ姿にしてある。
export const standingImage = () => '/crest.svg';

const supported = () => process.env.REACT_APP_ENABLE_3D === 'true' && typeof window.WebGL2RenderingContext === 'function';
const OTHER_AVATAR_DELAY_MS = 2000;

// 表示する前に取り寄せておく。失敗したときは、表示するときに読み直す。
export async function preloadAvatar(id) {
  if (!supported()) return;
  try {
    const { preload } = await AVATARS.find(item => item.id === id).load();
    await preload();
  } catch { /* 表示するときに、もう一度試す。 */ }
}

// 描画の準備は画面を止めることがある。静止画や、押したボタンの反応を先に見せてから始める。
const afterPaint = () => new Promise(resolve => {
  setTimeout(resolve, 300); // 裏のタブでは requestAnimationFrame が呼ばれない。
  requestAnimationFrame(() => requestAnimationFrame(resolve));
});

// 動く家通は1体だけ用意し、名前の画面から会話の画面へcanvasごと渡す。画面ごとに作ると、そのたびに待たせてしまう。
// screens は家通を出している画面。最後に開いた画面に出し、その画面が閉じたら前の画面へ戻す。
const screens = [];
let actor = null;

function createActor(avatar) {
  // 描画方式ごとにcanvasを作り直す。WebGLの設定は同じcanvasで切り替えられない。
  const created = { avatar, canvas: document.createElement('canvas'), phase: 'loading', stage: null, shown: null, request: 0, timer: 0 };
  const still = prefersReducedMotion();

  function enter(phase) {
    created.phase = phase;
    if (actor === created) settle();
  }

  async function start() {
    const { load, reach } = AVATARS.find(({ id }) => id === avatar);
    const [{ create }] = await Promise.all([load(), afterPaint()]);
    if (actor !== created) return;
    const stage = await create(created.canvas, { still });
    if (actor !== created) { stage.dispose(); return; }
    created.stage = stage;
    let last = performance.now();
    const draw = now => {
      const dt = Math.min(Math.max(0, now - last) / 1000, 0.1);
      last = now;
      if (created.canvas.clientWidth && created.canvas.clientHeight && screens.length) {
        const { mouth, zoom, turn, ...view } = screens.at(-1).view.current;
        const aim = { zoom, ...facing(turn, reach) };
        const { shown } = created;
        // 回している間はカーソルにすぐ付いていき、正面へ戻すときはゆっくり向き直る。
        const speed = turn.held ? 24 : 6;
        created.shown = still || !shown ? aim : {
          zoom: approach(shown.zoom, aim.zoom, dt, 12),
          yaw: approach(shown.yaw, aim.yaw, dt, speed),
          pitch: approach(shown.pitch, aim.pitch, dt, speed),
        };
        try { stage.frame(dt, { ...view, ...created.shown, mouth: mouth?.() ?? null }); } catch (error) { fail(error); return; }
      }
      created.request = requestAnimationFrame(draw);
    };
    draw(last);
    if (created.phase === 'failed') return;
    enter('ready');
    // 切り替えたときにも待たせないよう、もう片方も裏で取り寄せる。
    if (!navigator.connection?.saveData) {
      created.timer = setTimeout(() => AVATARS.filter(({ id }) => id !== avatar).forEach(({ id }) => {
        new Image().src = standingImage(id);
        preloadAvatar(id);
      }), OTHER_AVATAR_DELAY_MS);
    }
  }

  function fail(error) {
    console.error(error);
    enter('failed');
  }

  start().catch(fail);
  return created;
}

function dismissActor() {
  const { canvas, stage, request, timer } = actor;
  actor = null;
  cancelAnimationFrame(request);
  clearTimeout(timer);
  stage?.dispose();
  canvas.remove();
}

function settle() {
  const front = screens.at(-1);
  if (actor && actor.avatar !== front?.avatar) dismissActor();
  if (!front) return;
  actor ??= createActor(front.avatar);
  if (actor.canvas.parentNode !== front.host) {
    front.host.append(actor.canvas);
    actor.shown = null; // 開いた画面の拡大率と向きから始める。
  }
  screens.forEach(screen => screen.show(screen === front ? actor.phase : 'loading'));
}

// 選んだ家通を描く。描けるまでの間と、描けない端末では、同じ位置に静止画を出す。
export default function AvatarView({ avatar, activity, framing, zoom = ZOOM.upper, turn = FRONT, mouth }) {
  const host = useRef(null);
  const poster = useRef(null);
  const view = useRef(null);
  view.current = { activity, framing, zoom, turn, mouth };
  const [phase, setPhase] = useState(() => supported() ? 'loading' : 'failed');
  const ready = phase === 'ready';

  useLayoutEffect(() => {
    if (!supported()) return undefined;
    const screen = { avatar, host: host.current, view, show: setPhase };
    if (actor?.phase === 'failed') dismissActor(); // 新しく開いた画面では、もう一度試す。
    screens.push(screen);
    settle();
    return () => {
      screens.splice(screens.indexOf(screen), 1);
      if (screens.length) settle();
      else setTimeout(settle); // 続けて次の画面が開くときは、片付けずに渡す。
    };
  }, [avatar]);

  useLayoutEffect(() => {
    if (!supported() || ready) return undefined;
    const frame = host.current.parentElement;
    const place = () => {
      const { clientWidth: width, clientHeight: height } = frame;
      if (!width || !height) return;
      const { span, headroom } = bodyFrame(width, height, { framing, zoom });
      const tall = height * POSTER.span / span;
      poster.current.style.height = `${tall}px`;
      poster.current.style.top = `${height * headroom - tall * POSTER.headroom}px`;
    };
    place();
    if (!window.ResizeObserver) return undefined;
    const observer = new ResizeObserver(place);
    observer.observe(frame);
    return () => observer.disconnect();
  }, [ready, framing, zoom]);

  const { label } = AVATARS.find(({ id }) => id === avatar);
  if (!supported()) return <img src="/crest.svg" alt="家通" style={{position: "absolute", width: "48%", height: "58%", left: "26%", top: "16%", objectFit: "contain"}} />;
  return <>
    <div ref={host} className="avatar-canvas" data-avatar={avatar} data-phase={phase}
      role="img" aria-label={`富樫家通（${label}）`} aria-hidden={ready ? undefined : true} />
    {!ready && <img ref={poster} className="avatar-poster" src={standingImage(avatar)} width="800" height="1200"
      alt="富樫家通の立ち絵" draggable="false" />}
  </>;
}

export function AvatarSwitch({ avatar, onSelect }) {
  if (AVATARS.length < 2) return null;
  return <div className="avatar-switch" role="group" aria-label="家通の表示">
    {AVATARS.map(({ id, label }) => (
      <button type="button" key={id} aria-pressed={avatar === id} onClick={() => onSelect(id)}>{label}</button>
    ))}
  </div>;
}
