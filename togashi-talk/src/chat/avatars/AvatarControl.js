import React, { useEffect, useId, useState, useSyncExternalStore } from 'react';
import Furigana from '../../shared/Furigana';
import { AVATARS } from './AvatarView';
import { clamp, facing, ZOOM } from './framing';

const STEP = 25; // ボタンやクリックで動く幅。全身・上半身・顔の位置では必ず止まる。
const NEAR = 3; // 止まる位置との差がこれより小さいときは、着いているものとして次へ進める。
const WHEEL_LIMIT = 10; // ホイールの1回の動きで変わる上限
const PINCH = 63; // 2本指の間が約2.2倍に開くと、目盛りが50進む。
const TURN_SPEED = 0.5; // 1px引くごとに回る角度（度）
const SLACK = 4; // 押したままこれより大きく動いたら、クリックではなくドラッグとして扱う（px）。

// 家通の拡大率と向き。アプリを開いている間は画面を行き来しても保ち、開き直すと上半身・正面に戻る。
let current = ZOOM.upper;
// 向き（度）。yaw は正面を画面の右へ向ける角度、pitch は上から見下ろす角度、held は回している間だけ true。
// 家通を描くたびに読むので、変わっても画面は作り直さない。
export const turn = { yaw: 0, pitch: 0, held: false };

// ドラッグかスクロールを一度でも使ったら、使い方の案内をしまう。
let gestured = false;

const watchers = new Set();
const announce = () => watchers.forEach(notify => notify());

function watch(notify) {
  watchers.add(notify);
  return () => watchers.delete(notify);
}

export const useZoom = () => useSyncExternalStore(watch, () => current);

export function zoomTo(value) {
  current = clamp(value, ZOOM.whole, ZOOM.face);
  announce();
}

// いまの値から、direction（1か-1）の方へ次に止まる位置
const nextStop = (value, direction, step) => (Math.floor((value * direction + NEAR) / step) + 1) * step * direction;
const zoomBy = direction => zoomTo(nextStop(current, direction, STEP));

const fromFront = () => turn.yaw - 360 * Math.round(turn.yaw / 360);
const isTurned = () => Math.abs(fromFront()) > 1 || Math.abs(turn.pitch) > 1;

// ボタンで回す。正面と、向ける限界では必ず止まる。
function turnStep(direction, reach) {
  turn.yaw = clamp(nextStop(facing(turn, reach).yaw, direction, reach.step), -reach.yaw, reach.yaw) || 0; // -0 にしない。
  announce();
}

// 引いた分だけ回す。表面をつかんで動かすように、引いた方へ向く。
function turnBy(x, y, reach) {
  const { yaw, pitch } = facing(turn, reach);
  turn.yaw = clamp(yaw + x * TURN_SPEED, -reach.yaw, reach.yaw);
  turn.pitch = clamp(pitch + y * TURN_SPEED, reach.low, reach.high);
  announce();
}

// 何周していても、近い方へ回って正面に戻る。
export function faceFront() {
  turn.yaw -= fromFront();
  turn.pitch = 0;
  announce();
}

// ページごと拡大しているときは、指とホイールの操作をブラウザーに譲る。ステージが画面を覆っても、元の大きさに戻せるようにする。
const magnified = () => (window.visualViewport?.scale ?? 1) > 1.01;

// ステージの上でのドラッグ・ホイール・クリック・2本指の操作で、向きと拡大率を変える。
function useGestures(stage, reach) {
  useEffect(() => {
    const panel = stage.current;
    const fingers = new Map();
    let press = null; // 押しているカーソルや指
    let pinch = null;

    const gap = () => {
      const [a, b] = [...fingers.values()];
      return Math.hypot(a.x - b.x, a.y - b.y);
    };
    const share = () => { panel.style.touchAction = magnified() ? 'auto' : ''; };
    const canTurn = () => panel.querySelector('.avatar-canvas').dataset.phase === 'ready'; // 静止画は回せない。

    function release() {
      press = null;
      turn.held = false;
      delete panel.dataset.grabbed;
    }

    function lift({ pointerId: id }) {
      fingers.delete(id);
      if (fingers.size < 2) pinch = null; // 残った指では回さない。離すときのずれで向きが変わってしまう。
      if (press?.id === id) release();
    }

    const listeners = {
      wheel(event) {
        if (!event.deltaY || magnified()) return;
        event.preventDefault();
        gestured = true;
        // 値を行数で送るブラウザーがある。トラックパッドで2本指を開く操作は、ctrlKey の付いた小さな値で届く。
        const delta = event.deltaY * (event.deltaMode ? 33 : 1) * (event.ctrlKey ? 0.6 : 0.1);
        zoomTo(current - clamp(delta, -WHEEL_LIMIT, WHEEL_LIMIT));
      },
      pointerdown({ pointerId: id, pointerType, isPrimary, button, target, clientX: x, clientY: y }) {
        const touch = pointerType === 'touch';
        if (isPrimary) fingers.clear();
        if (touch && magnified()) return;
        if (touch) fingers.set(id, { x, y });
        if (fingers.size > 1) {
          release();
          pinch = fingers.size === 2 ? { gap: gap(), zoom: current } : null;
          return;
        }
        // 字幕は、マウスでは文字を選べるように残し、指ではその上からでも回せるようにする。
        if (button || (touch ? target.closest('button, input') : !target.closest('.portrait-viewer'))) return;
        press = { id, x, y, touch, moved: false };
        panel.setPointerCapture?.(id); // ステージの外まで引いても続ける。
        if (!canTurn()) return;
        turn.held = true;
        panel.dataset.grabbed = '';
      },
      pointermove({ pointerId: id, clientX: x, clientY: y }) {
        if (fingers.has(id)) fingers.set(id, { x, y });
        if (pinch) { zoomTo(pinch.zoom + PINCH * Math.log(gap() / pinch.gap)); return; }
        if (press?.id !== id) return;
        const across = x - press.x;
        const down = y - press.y;
        if (!press.moved && Math.hypot(across, down) < SLACK) return;
        Object.assign(press, { x, y, moved: true });
        gestured = true;
        if (turn.held) turnBy(across, down, reach);
      },
      pointerup(event) {
        // クリックするたびに近づき、いちばん近い所からは上半身に戻る。指で触れただけでは変えない。
        if (press?.id === event.pointerId && !press.moved && !press.touch) {
          if (current > ZOOM.face - NEAR) zoomTo(ZOOM.upper);
          else zoomBy(1);
        }
        lift(event);
      },
      pointercancel: lift,
    };
    for (const [type, listener] of Object.entries(listeners)) panel.addEventListener(type, listener, { passive: false });
    window.visualViewport?.addEventListener('resize', share);
    share();
    return () => {
      for (const [type, listener] of Object.entries(listeners)) panel.removeEventListener(type, listener);
      window.visualViewport?.removeEventListener('resize', share);
      release();
    };
  }, [stage, reach]);
}

function Arrow({ right }) {
  return <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true"><path d={right ? 'M7 4l7 6-7 6z' : 'M13 4l-7 6 7 6z'} fill="currentColor" /></svg>;
}

// 押せないときも disabled にはしない。押し続けて端まで来たときに、キーボードの位置が失われないようにする。
function Step({ label, end, onStep, children }) {
  return <button type="button" aria-label={label} aria-disabled={end} onClick={onStep}>{children}</button>;
}

const framed = zoom => zoom < 25 ? '全身' : zoom < 75 ? '上半身' : '顔';

// 指やマウスで直接動かせない人も使えるように、同じ操作をボタンでもできるようにする。スマホでは「動かす」で開く。
export default function AvatarControl({ stage, avatar, zoom }) {
  const { reach } = AVATARS.find(({ id }) => id === avatar);
  useGestures(stage, reach);
  const [open, setOpen] = useState(false);
  const id = useId();
  const turned = useSyncExternalStore(watch, isTurned);
  const atLeft = useSyncExternalStore(watch, () => facing(turn, reach).yaw <= -reach.yaw);
  const atRight = useSyncExternalStore(watch, () => facing(turn, reach).yaw >= reach.yaw);
  const hinted = useSyncExternalStore(watch, () => !gestured);

  return (
    <div className="avatar-tools">
      {hinted && <p className="avatar-hint"><Furigana>ドラッグで回転、スクロールで拡大</Furigana></p>}
      <button type="button" className="quiet-button avatar-move" aria-expanded={open} aria-controls={id} onClick={() => setOpen(!open)}><Furigana>動かす</Furigana></button>
      <div id={id} className="avatar-control" data-open={open || undefined} role="group" aria-label="家通の向きと大きさ">
        <Step label="家通を左に向ける" end={atLeft} onStep={() => turnStep(-1, reach)}><Arrow /></Step>
        <Step label="家通を正面に向ける" end={!turned} onStep={faceFront}><Furigana>正面</Furigana></Step>
        <Step label="家通を右に向ける" end={atRight} onStep={() => turnStep(1, reach)}><Arrow right /></Step>
        <Step label="家通を縮小" end={zoom <= ZOOM.whole} onStep={() => zoomBy(-1)}>−</Step>
        <input type="range" aria-label="家通の大きさ" aria-valuetext={`${zoom}（${framed(zoom)}）`} min={ZOOM.whole} max={ZOOM.face} step="5" value={zoom}
          onChange={event => zoomTo(Number(event.target.value))} />
        <Step label="家通を拡大" end={zoom >= ZOOM.face} onStep={() => zoomBy(1)}>＋</Step>
      </div>
    </div>
  );
}
