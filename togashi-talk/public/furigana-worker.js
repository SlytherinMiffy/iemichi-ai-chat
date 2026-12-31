/* global importScripts, kuromoji, TogashiFurigana */
importScripts('furigana.js', 'furigana-assets/kuromoji.js');

const tokenizer = new Promise((resolve) => {
  const dicPath = new URL('furigana-assets/dict/', self.location.href).pathname;
  kuromoji.builder({ dicPath }).build((error, reader) => resolve(error ? null : reader));
});

self.onmessage = async ({ data: { id, text } }) => {
  const reader = await tokenizer;
  let segments;
  try {
    segments = TogashiFurigana.segments(text, reader);
  } catch {
    segments = TogashiFurigana.segments(text);
  }
  self.postMessage({ id, segments, dictionaryReady: Boolean(reader) });
};
