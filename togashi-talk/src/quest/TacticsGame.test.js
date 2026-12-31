import { act, fireEvent, render, screen } from '@testing-library/react';
import TacticsGame, { resolveTurn } from './TacticsGame';

// Math.random をこの値に固定すると、家通は毎回その手を出す（はったりなし）。
const ALWAYS = { horse: 0.3, spear: 0.5, bow: 0.99 };

function play(enemy) {
  jest.spyOn(Math, 'random').mockReturnValue(ALWAYS[enemy]);
  const spies = { onResult: jest.fn(), onBond: jest.fn(), onReport: jest.fn(), onPlaying: jest.fn() };
  return { ...spies, view: render(<TacticsGame portrait="/iemichi.png" {...spies} />) };
}
const card = (name) => screen.getByRole('button', { name: new RegExp('^' + name) });
const choose = (name) => fireEvent.click(card(name));
const settle = () => act(() => { jest.runOnlyPendingTimers(); });
const press = (name) => fireEvent.click(screen.getByRole('button', { name }));
// 結果が出てから、結果画面のボタンが効くようになるまで待つ。
const readResult = () => act(() => { jest.advanceTimersByTime(400); });
const round = (name) => { choose(name); settle(); };
const camp = (side) => screen.getByText(`${side}の陣営`).closest('p');

beforeEach(() => jest.useFakeTimers());
afterEach(() => {
  jest.restoreAllMocks();
  jest.useRealTimers();
});

test.each([
  ['horse', 'bow', 14, 0, 0, '騎馬は弓に強い！ 家通の体力が14減った。'],
  ['horse', 'spear', 0, 10, 0, '騎馬は槍に弱い。自分の体力が10減った。'],
  ['horse', 'horse', 6, 6, 0, 'どちらも騎馬！ 双方の体力が6減った。'],
  ['spear', 'horse', 11, 0, 0, '槍は騎馬に強い！ 家通の体力が11減った。'],
  ['spear', 'bow', 0, 12, 0, '槍は弓に弱い。自分の体力が12減った。'],
  ['spear', 'spear', 5, 5, 0, 'どちらも槍！ 双方の体力が5減った。'],
  ['bow', 'spear', 12, 0, 0, '弓は槍に強い！ 家通の体力が12減った。'],
  ['bow', 'horse', 0, 14, 0, '弓は騎馬に弱い。自分の体力が14減った。'],
  ['bow', 'bow', 6, 6, 0, 'どちらも弓！ 双方の体力が6減った。'],
  ...['horse', 'spear', 'bow'].flatMap((enemy) => [
    ['ambush', enemy, 8, 0, 0, '奇襲が決まった！ 家通の体力が8減った。'],
    ['heal', enemy, 0, 4, 10, '回復した！ でも、家通の攻撃で4減った。']
  ])
])('%s against %s keeps the original damage and wording', (mine, enemy, toLord, toPlayer, heal, log) => {
  expect(resolveTurn(mine, enemy)).toEqual({ toLord, toPlayer, heal, log });
});

test('a win records the number of turns, adds the bond and can be reported', () => {
  const { onResult, onBond, onReport } = play('bow');
  round('騎馬');
  expect(camp('家通')).toHaveTextContent('体力 16 / 30');
  expect(screen.getByRole('status')).toHaveTextContent('騎馬は弓に強い！ 家通の体力が14減った。');
  round('騎馬');
  choose('騎馬');
  expect(onResult).not.toHaveBeenCalled();
  // 残りの体力が2でも、カードと同じ「14」を見せる。
  expect(screen.getByRole('status')).toHaveTextContent('家通の体力が14減った。');
  expect(document.querySelector('.token--lord .token-change')).toHaveTextContent('−14');
  settle();
  expect(camp('家通')).toHaveTextContent('体力 0 / 30');
  expect(camp('自分')).toHaveTextContent('体力 30 / 30');
  expect(screen.getByText('3ターンで決着')).toBeInTheDocument();
  expect(screen.getByRole('heading', { name: '勝利' })).toHaveFocus();
  expect(onBond.mock.calls).toEqual([[35]]);
  expect(onResult.mock.calls).toEqual([[{ game: 'tactics', score: 3, tiebreak: 0 }]]);

  // カードの連打が、入れ替わりに現れたボタンに当たっても動かない。
  press('結果を家通に伝える');
  press('もう一度対戦');
  expect(onReport).not.toHaveBeenCalled();
  expect(screen.getByRole('heading', { name: '勝利' })).toBeInTheDocument();

  readResult();
  press('結果を家通に伝える');
  expect(onReport.mock.calls).toEqual([['知略タクティクス合戦で家通公の軍勢を第3ターンで見事撃破した！']]);

  press('もう一度対戦');
  expect(onResult).toHaveBeenLastCalledWith(null);
  expect(camp('家通')).toHaveTextContent('体力 30 / 30');
  expect(card('奇襲')).toHaveTextContent('あと2回');
});

test('a loss adds the smaller bond without a record', () => {
  const { onResult, onBond, onReport } = play('horse');
  for (let turn = 0; turn < 3; turn += 1) round('弓');
  expect(camp('自分')).toHaveTextContent('体力 0 / 30');
  expect(screen.getByRole('heading', { name: '家通の勝利' })).toBeInTheDocument();
  expect(onBond.mock.calls).toEqual([[12]]);
  expect(onResult).not.toHaveBeenCalled();

  readResult();
  press('結果を家通に伝える');
  expect(onReport.mock.calls).toEqual([['知略タクティクス合戦で家通公と激闘を繰り広げたが、惜しくも敗れた……！']]);
});

test('both sides falling in the same turn still counts as a win', () => {
  const { onResult, onBond } = play('horse');
  for (let turn = 0; turn < 5; turn += 1) round('騎馬');
  expect(camp('自分')).toHaveTextContent('体力 0 / 30');
  expect(camp('家通')).toHaveTextContent('体力 0 / 30');
  expect(onBond.mock.calls).toEqual([[35]]);
  expect(onResult.mock.calls).toEqual([[{ game: 'tactics', score: 5, tiebreak: 0 }]]);
});

test('ignores further cards while a turn is being resolved', () => {
  play('bow');
  choose('騎馬');
  choose('騎馬');
  choose('奇襲');
  expect(camp('家通')).toHaveTextContent('体力 16 / 30');
  expect(card('奇襲')).toHaveTextContent('あと2回');
  settle();
  expect(screen.getByText('2ターン目')).toBeInTheDocument();
  expect(camp('家通')).toHaveTextContent('体力 16 / 30');
});

test('allows two ambushes, which are never countered', () => {
  play('horse');
  round('奇襲');
  expect(card('奇襲')).toHaveTextContent('あと1回');
  round('奇襲');
  expect(card('奇襲')).toHaveTextContent('あと0回');
  expect(card('奇襲')).toHaveTextContent('使いきった');
  expect(card('奇襲')).toBeDisabled();
  round('奇襲');
  expect(camp('家通')).toHaveTextContent('体力 14 / 30');
  expect(camp('自分')).toHaveTextContent('体力 30 / 30');
});

test('allows one heal, only below full health and never above it', () => {
  play('horse');
  expect(card('回復')).toHaveTextContent('体力が満タン');
  expect(card('回復')).toBeDisabled();
  round('回復');
  expect(screen.getByText('1ターン目')).toBeInTheDocument();

  round('騎馬');
  expect(camp('自分')).toHaveTextContent('体力 24 / 30');
  expect(card('回復')).toBeEnabled();
  round('回復');
  // 24 + 10 は上限の30で止まり、家通の攻撃で4減る。
  expect(camp('自分')).toHaveTextContent('体力 26 / 30');
  expect(camp('家通')).toHaveTextContent('体力 24 / 30');
  expect(card('回復')).toHaveTextContent('あと0回');
  expect(card('回復')).toBeDisabled();
});

test('tells when leaving would throw a match away', () => {
  const { onPlaying, view } = play('bow');
  expect(onPlaying).toHaveBeenLastCalledWith(false);
  choose('騎馬');
  expect(onPlaying).toHaveBeenLastCalledWith(true);
  settle();
  expect(onPlaying).toHaveBeenLastCalledWith(true);
  round('騎馬');
  round('騎馬');
  expect(onPlaying).toHaveBeenLastCalledWith(false);

  readResult();
  press('もう一度対戦');
  expect(onPlaying).toHaveBeenLastCalledWith(false);
  round('騎馬');
  expect(onPlaying).toHaveBeenLastCalledWith(true);
  view.unmount();
  expect(onPlaying).toHaveBeenLastCalledWith(false);
});

test('leaving the game cancels the turn in progress', () => {
  const { onResult, onBond, view } = play('bow');
  round('騎馬');
  round('騎馬');
  choose('騎馬');
  expect(jest.getTimerCount()).toBe(1);
  view.unmount();
  expect(jest.getTimerCount()).toBe(0);
  settle();
  expect(onBond).not.toHaveBeenCalled();
  expect(onResult).not.toHaveBeenCalled();
});
