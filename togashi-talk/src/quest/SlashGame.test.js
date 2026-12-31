import { act, fireEvent, render, screen } from '@testing-library/react';
import SlashGame from './SlashGame';

// Math.random を0に固定すると、合図は「はじめる」の1.8秒後に出る。
const SIGNAL_MS = 1800;
// 結果が出てからこの時間がたつまで、結果画面のボタンは効かない。
const RESULT_GUARD_MS = 400;

function open() {
  const spies = { onResult: jest.fn(), onBond: jest.fn(), onReport: jest.fn() };
  return { ...spies, view: render(<SlashGame portrait="/iemichi.png" {...spies} />) };
}
const press = (name) => fireEvent.click(screen.getByRole('button', { name }));
// 画面を押した瞬間。指やマウスを離すのを待たずに判定する。
const strike = (name = /いまだ！/) => fireEvent.pointerDown(screen.getByRole('button', { name }), { button: 0 });
const wait = (ms) => act(() => { jest.advanceTimersByTime(ms); });
const records = (onResult) => onResult.mock.calls.map(([result]) => result).filter(Boolean);
function strikeAfter(ms) {
  press('はじめる');
  wait(SIGNAL_MS);
  wait(ms);
  strike();
}

beforeEach(() => {
  jest.useFakeTimers();
  jest.spyOn(Math, 'random').mockReturnValue(0);
});
afterEach(() => {
  jest.restoreAllMocks();
  jest.useRealTimers();
});

test('pressing before the signal ends the round without a record or bond', () => {
  const { onResult, onBond, onReport } = open();
  press('はじめる');
  const target = screen.getByRole('button', { name: /構え/ });
  expect(target).toHaveFocus();
  wait(SIGNAL_MS - 1);
  strike(/構え/);
  expect(screen.getByRole('status')).toHaveTextContent('フライング');
  expect(screen.getByRole('status')).not.toHaveTextContent('秒');
  wait(SIGNAL_MS);
  expect(screen.queryByRole('button', { name: /いまだ！/ })).not.toBeInTheDocument();
  expect(onBond).not.toHaveBeenCalled();
  expect(records(onResult)).toEqual([]);

  press('結果を家通に伝える');
  expect(onReport.mock.calls).toEqual([['居合の手合わせでフライングしてしまった……！']]);
});

test.each([
  [229, 25, 'すごい速さ！'],
  [230, 18, 'すばやい！'],
  [289, 18, 'すばやい！'],
  [290, 12, 'いいタイミング！'],
  [379, 12, 'いいタイミング！'],
  [380, 8, '合図を見つけた！']
])('a press %i ms after the signal is recorded with bond +%i', (ms, bond, rank) => {
  const { onResult, onBond } = open();
  strikeAfter(ms);
  expect(records(onResult)).toEqual([{ game: 'slash', score: ms, tiebreak: 0 }]);
  expect(onBond.mock.calls).toEqual([[bond]]);
  expect(screen.getByRole('status')).toHaveTextContent(rank);
  expect(screen.getByRole('status')).toHaveTextContent(`${(ms / 1000).toFixed(3)}秒`);
  expect(screen.getByText(`親愛度 +${bond}`)).toBeInTheDocument();
});

test.each([
  ['the space key', (target) => fireEvent.keyDown(target, { key: ' ' })],
  ['the enter key', (target) => fireEvent.keyDown(target, { key: 'Enter' })],
  ['assistive technology', (target) => fireEvent.click(target)]
])('%s can answer the signal', (name, answer) => {
  const { onResult } = open();
  press('はじめる');
  wait(SIGNAL_MS + 250);
  answer(screen.getByRole('button', { name: /いまだ！/ }));
  expect(records(onResult)).toEqual([{ game: 'slash', score: 250, tiebreak: 0 }]);
});

test('ignores other keys, held keys and the second mouse button', () => {
  const { onResult } = open();
  press('はじめる');
  wait(SIGNAL_MS + 100);
  const target = screen.getByRole('button', { name: /いまだ！/ });
  fireEvent.keyDown(target, { key: 'Tab' });
  fireEvent.keyDown(target, { key: ' ', repeat: true });
  fireEvent.pointerDown(target, { button: 2 });
  expect(target).toBeInTheDocument();
  expect(records(onResult)).toEqual([]);
});

test('a double press on the start button is not a false start', () => {
  open();
  press('はじめる');
  wait(150);
  strike(/構え/);
  expect(screen.getByRole('button', { name: /構え/ })).toBeInTheDocument();
  wait(250);
  strike(/構え/);
  expect(screen.getByRole('status')).toHaveTextContent('フライング');
});

test('reports the same sentence as before', () => {
  const { onReport } = open();
  strikeAfter(264);
  // 合図への連打が隣のボタンに当たっても、結果を見る前には送らない。
  press('結果を家通に伝える');
  expect(onReport).not.toHaveBeenCalled();
  wait(RESULT_GUARD_MS);
  press('結果を家通に伝える');
  expect(onReport.mock.calls).toEqual([['居合の手合わせで【0.264秒 (すばやい！)】を記録した！']]);
});

test('a second tap right after the result does not start another round', () => {
  const { onResult } = open();
  strikeAfter(264);
  press('もう一度対戦');
  wait(390);
  press('もう一度対戦');
  expect(screen.getByRole('status')).toHaveTextContent('0.264秒');
  expect(jest.getTimerCount()).toBe(0);
  expect(onResult).toHaveBeenLastCalledWith({ game: 'slash', score: 264, tiebreak: 0 });

  wait(20);
  press('もう一度対戦');
  expect(screen.getByRole('button', { name: /構え/ })).toHaveFocus();
  expect(onResult).toHaveBeenLastCalledWith(null);
  wait(SIGNAL_MS + 240);
  strike();
  expect(onResult).toHaveBeenLastCalledWith({ game: 'slash', score: 240, tiebreak: 0 });
});

test('leaving the game cancels the signal', () => {
  const { onResult, onBond, view } = open();
  press('はじめる');
  expect(jest.getTimerCount()).toBe(1);
  view.unmount();
  expect(jest.getTimerCount()).toBe(0);
  wait(SIGNAL_MS);
  expect(onBond).not.toHaveBeenCalled();
  expect(records(onResult)).toEqual([]);
});
