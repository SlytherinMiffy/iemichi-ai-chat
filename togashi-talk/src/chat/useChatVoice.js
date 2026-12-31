import { useCallback, useEffect, useRef, useState } from 'react';
import { sampleId, savedAuto, savedVoice, saveAuto, saveVoice } from './voices';

export function canSpeak(message) {
  return process.env.REACT_APP_ENABLE_VOICE === 'true' && message?.sender === 'lord' && Boolean(message.text?.trim()) && message.rag?.output.status !== 'error';
}

const STEP = 1 / 50;
const SHORT_SENTENCE = 10; // これより短い文は、前後の文と続けて読む
const LONGEST_WAIT = 3000; // 文章の表示を、声の準備のために待たせる上限（ミリ秒）

// 全文ができるのを待たずに流せるように、本文を文ごとに分ける。「〜！」と続くかぎかっこの中では分けない。
export function speechParts(text) {
  const parts = [];
  for (const sentence of text.match(/[^\n]*?[。！？!?]+(?![。！？!?」』）)])\n*|[^\n]+\n*|\n+/g) ?? []) {
    const last = parts.length - 1;
    if (last >= 0 && Math.min(parts[last].trim().length, sentence.trim().length) < SHORT_SENTENCE) parts[last] += sentence;
    else parts.push(sentence);
  }
  return parts.map(part => part.trim());
}

// 再生経路は変えずに、音声の写しから口の開き具合（0〜1）を20ミリ秒ごとに求める。
async function readLoudness(source) {
  const Context = window.OfflineAudioContext;
  if (!Context) return null;
  const data = await (await fetch(source)).arrayBuffer();
  const wave = await new Context(1, 1, 24000).decodeAudioData(data);
  const samples = wave.getChannelData(0);
  const size = Math.round(wave.sampleRate * STEP);
  const levels = [];
  for (let start = 0; start < samples.length; start += size) {
    const end = Math.min(samples.length, start + size);
    let sum = 0;
    for (let i = start; i < end; i++) sum += samples[i] ** 2;
    levels.push(Math.sqrt(sum / (end - start)));
  }
  const loud = [...levels].sort((a, b) => a - b)[Math.floor(levels.length * 0.95)] || 1;
  return levels.map(level => Math.max(0, Math.min(1, (level / loud - 0.08) / 0.92)));
}

export default function useChatVoice() {
  const active = useRef(null);
  const player = useRef(null);
  const [status, setStatus] = useState(null);
  const [voice, setVoice] = useState(savedVoice);
  const chosen = useRef(voice);
  const [auto, setAuto] = useState(savedAuto);
  const autoplays = useRef(auto);

  const release = useCallback(() => {
    const item = active.current;
    active.current = null;
    if (!item) return;
    item.controller.abort();
    item.begin();
    if (item.part) {
      player.current.onended = null;
      player.current.onerror = null;
      player.current.pause();
    }
    item.urls.forEach(url => URL.revokeObjectURL(url));
  }, []);

  useEffect(() => release, [release]);

  // 再生中の口の開き具合。音量を読めないときは null を返す。
  const level = useCallback(() => {
    const levels = active.current?.part?.levels;
    return levels ? levels[Math.floor(player.current.currentTime / STEP)] ?? 0 : null;
  }, []);

  // iPhoneのSafariなどは、操作した瞬間に用意した再生部品でないと、あとから自動で鳴らせない。
  // 送信や再生のボタンを押したときに呼び、同じ部品を使い続ける。
  function unlock() {
    if (player.current) return;
    player.current = new Audio();
    player.current.load();
  }

  function stop() {
    release();
    setStatus(null);
  }

  function fail(item, message) {
    if (active.current !== item) return;
    release();
    setStatus({ id: item.id, phase: 'error', message });
  }

  async function synthesize(item, text) {
    const response = await fetch('/api/chat-voice', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, voice: item.voice }),
      signal: item.controller.signal,
    }).catch(() => { throw new Error('音声サーバーに接続できませんでした。'); });
    if (!response.ok) {
      const result = await response.json().catch(() => ({}));
      throw new Error(result.message || '音声サーバーに接続できませんでした。');
    }
    const wave = await response.blob();
    if (active.current !== item) return null;
    const url = URL.createObjectURL(wave);
    item.urls.push(url);
    return url;
  }

  async function play(item) {
    setStatus({ id: item.id, phase: 'playing' });
    try {
      await player.current.play();
    } catch (error) {
      if (error.name !== 'NotAllowedError') fail(item, '音声を再生できませんでした。');
      else if (active.current === item) {
        setStatus({ id: item.id, phase: 'ready', message: '音声の準備ができました。「音声を再生」を押すと流れます。' });
      }
    }
    item.begin();
  }

  async function playPart(item, index) {
    let url;
    try {
      url = await item.parts[index];
    } catch (error) {
      return fail(item, error.message);
    }
    if (active.current !== item) return undefined;
    const part = item.part = { levels: null };
    player.current.onended = () => {
      if (index + 1 < item.parts.length) playPart(item, index + 1);
      else stop();
    };
    player.current.onerror = () => fail(item, '音声を再生できませんでした。');
    player.current.src = url;
    readLoudness(url).then(levels => { part.levels = levels; }).catch(() => {});
    return play(item);
  }

  // source は作成済みの音声のURL。ないときは、本文を選んだ声で文ごとに合成し、できた文から流す。
  // 返り値は、声が流れ始めるか、流せないと分かったときに終わる。
  function start(message, source) {
    release();
    const item = { id: message.id, voice: chosen.current, controller: new AbortController(), urls: [] };
    const begun = new Promise(resolve => { item.begin = resolve; });
    active.current = item;
    setStatus({ id: item.id, phase: 'loading' });
    let previous = Promise.resolve(source);
    item.parts = source ? [previous] : speechParts(message.text).map(text => {
      previous = previous.then(() => synthesize(item, text));
      previous.catch(() => {}); // 失敗は、その文を流す番になってから知らせる
      return previous;
    });
    playPart(item, 0);
    return begun;
  }

  // 届いた返事を読み上げる。声が流れ始めたところで終わるので、続けて文章を出すと声とそろう。
  // 自動で流さない設定のときは、何もせずにすぐ終わる。
  function speak(message) {
    if (!autoplays.current) return null;
    let timer;
    const limit = new Promise(resolve => { timer = setTimeout(resolve, LONGEST_WAIT); });
    return Promise.race([start(message), limit]).finally(() => clearTimeout(timer));
  }

  function toggle(message, source) {
    if (active.current?.id === message.id) {
      if (status?.phase === 'ready') play(active.current);
      else stop();
      return;
    }
    unlock();
    start(message, source);
  }

  // 声を自動で流すかどうかを切り替える。オフにすると、流れている声も止まる。
  function toggleAuto() {
    autoplays.current = !autoplays.current;
    saveAuto(autoplays.current);
    setAuto(autoplays.current);
    if (!autoplays.current) stop();
  }

  // 声を選ぶと、その声の自己紹介が流れる。流れている声をもう一度押すと止まる。
  function selectVoice(id) {
    saveVoice(id);
    chosen.current = id;
    setVoice(id);
    toggle({ id: sampleId(id) }, `/voice/${id}.wav`);
  }

  return { status, unlock, speak, toggle, stop, level, voice, selectVoice, auto, toggleAuto };
}
