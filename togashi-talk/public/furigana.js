(function (scope) {
  'use strict';

  const storageKey = 'togashi-furigana';
  const kanji = /[\p{Script=Han}々〆ヶ]/u;
  const names = {
    '富樫': 'とがし', '家通': 'いえみち', '野々市': 'ののいち', '加賀': 'かが',
    '富樫館跡': 'とがしやかたあと', '富樫館': 'とがしやかた', '家国': 'いえくに', '高家': 'たかいえ',
    '白山': 'はくさん', '安宅': 'あたか', '鬼渡峠': 'おにわたりとうげ',
    '知略': 'ちりゃく', '刹那': 'せつな', '居合勝負': 'いあいしょうぶ',
    '大太刀': 'おおだち', '和弓': 'わきゅう', '長押': 'ながお'
  };
  const namePattern = new RegExp('(' + Object.keys(names).sort((a, b) => b.length - a.length).join('|') + ')', 'g');

  function hiragana(text) {
    return text.replace(/[ァ-ヶ]/g, (kana) => String.fromCharCode(kana.charCodeAt(0) - 0x60));
  }

  function escapeRegExp(text) {
    return text.replace(/[.*+?^$(){}|[\]\\]/g, '\\$&');
  }

  function wordSegments(text, reading) {
    if (!reading || reading === '*' || !kanji.test(text)) return [{ text }];

    const kana = hiragana(reading);
    const chunks = text.match(/[\p{Script=Han}々〆ヶ]+|[^\p{Script=Han}々〆ヶ]+/gu);
    const pattern = chunks.map((chunk) => kanji.test(chunk) ? '(.+?)' : escapeRegExp(hiragana(chunk)));
    const match = kana.match(new RegExp('^' + pattern.join('') + '$', 'u'));
    if (!match) return [{ text, reading: kana }];

    let index = 1;
    return chunks.map((chunk) => kanji.test(chunk) ? { text: chunk, reading: match[index++] } : { text: chunk });
  }

  function segments(text, tokenizer) {
    return text.split(namePattern).filter(Boolean).flatMap((part) => {
      if (Object.prototype.hasOwnProperty.call(names, part)) return [{ text: part, reading: names[part] }];
      if (!tokenizer || !kanji.test(part)) return [{ text: part }];
      const tokens = tokenizer.tokenize(part);
      if (tokens.map((token) => token.surface_form).join('') !== part) return [{ text: part }];
      return tokens.flatMap((token) => wordSegments(token.surface_form, token.reading));
    });
  }

  function isEnabled() {
    try { return scope.localStorage.getItem(storageKey) !== 'off'; }
    catch { return true; }
  }

  function save(enabled) {
    try { scope.localStorage.setItem(storageKey, enabled ? 'on' : 'off'); }
    catch { /* Still allow switching for the current page. */ }
  }

  const script = scope.document?.currentScript?.src;
  const cache = new Map();
  const pending = new Map();
  let worker;
  let requestId = 0;
  let unavailable = false;
  let dictionary = 'pending';
  let start = Promise.resolve();

  // 辞書は約18MBある。先に送りたい素材があるときは、その後（長くても5秒後）に読み込む。
  function waitFor(first) {
    start = Promise.race([first, new Promise((resolve) => scope.setTimeout(resolve, 5000))]).catch(() => {});
  }

  function getWorker() {
    if (worker || unavailable) return worker;
    try {
      worker = new scope.Worker(new URL('furigana-worker.js', script));
      worker.onmessage = ({ data }) => {
        dictionary = data.dictionaryReady ? 'ready' : 'unavailable';
        pending.get(data.id)?.(data.segments);
        pending.delete(data.id);
      };
      worker.onerror = () => {
        unavailable = true;
        worker.terminate();
        worker = null;
        for (const resolve of pending.values()) resolve(null);
        pending.clear();
      };
    } catch {
      unavailable = true;
    }
    return worker;
  }

  function annotate(text) {
    if (!kanji.test(text) || !script || !scope.Worker) return Promise.resolve(segments(text));
    if (cache.has(text)) return cache.get(text);

    const result = start.then(() => {
      const reader = getWorker();
      if (!reader) return segments(text);
      const id = ++requestId;
      return new Promise((resolve) => {
        pending.set(id, (parts) => resolve(parts || segments(text)));
        reader.postMessage({ id, text });
      });
    });
    if (cache.size >= 300) cache.delete(cache.keys().next().value);
    cache.set(text, result);
    return result;
  }

  const service = { annotate, dictionaryStatus: () => dictionary, hasKanji: (text) => kanji.test(text), isEnabled, save, segments, storageKey, waitFor };
  if (typeof module === 'object' && module.exports) module.exports = service;
  else scope.TogashiFurigana = service;
})(typeof self === 'undefined' ? globalThis : self);
