import { suggestionsFor } from './topics';

const greeting = { id: 0, sender: 'lord', text: 'こんにちは' };
const talk = (...turns) => [greeting, ...turns.flatMap(([question, text, output = {}]) => [
  { sender: 'user', text: question }, { sender: 'lord', text, rag: { output: { status: 'answered', ...output } } }])];

test('starts with three topics and never offers a question that was already asked', () => {
  const start = suggestionsFor([greeting]);
  expect(start).toEqual(['家通ってどんな人？', '白狐の言い伝えを聞かせて', '富樫館跡から何が見つかった？']);
  expect(suggestionsFor(talk([start[1], '京都で子ぎつねを助けたんだ。']))).not.toContain(start[1]);
});

test('treats the same question in other words as already asked', () => {
  const offered = suggestionsFor(talk(['家通の身長は何センチ？', '六尺、だいたい一・八メートルだよ。'], ['きつねは何匹いたの？', '三匹だよ。']));
  expect(offered.join()).not.toMatch(/身長|何匹/);
});

test('offers two questions that go deeper and one that leads to another topic', () => {
  expect(suggestionsFor(talk(['白狐の言い伝えを聞かせて', '石の下にいた子ぎつねを助けたんだ。'])))
    .toEqual(['子ぎつねを何匹助けたの？', '赤ままって何？', '家通は一日にどれくらいご飯を食べたの？']);
});

test('puts questions that were not chosen behind the ones not shown yet', () => {
  const once = talk(['白狐の言い伝えを聞かせて', '子ぎつねの話だよ。']);
  const twice = talk(['白狐の言い伝えを聞かせて', '子ぎつねの話だよ。'], ['元気？', 'うん、元気だよ。']);
  expect(suggestionsFor(twice).filter(question => suggestionsFor(once).includes(question))).toEqual([]);
});

test('lets people dig into an answer from the web before coming back to the Togashi family', () => {
  const web = { answer_kind: 'web' };
  expect(suggestionsFor(talk(['空はなぜ青いの？', '光が散らばるからだよ。', web]))[0]).toBe('もっとくわしく教えて');
  expect(suggestionsFor(talk(['空はなぜ青いの？', '光が散らばるからだよ。', web], ['もっとくわしく教えて', '青い光は…', web]))).not.toContain('もっとくわしく教えて');
});
