import { act, fireEvent, render, renderHook, screen, within } from '@testing-library/react';
import { formatScore, QuestRanking, QuestScoreDialog, useLocalQuestBest } from './QuestRankings';

const profile = { id: '11111111-2222-4333-8444-555555555555', name: 'こはく' };
const original = window.fetch;
const reply = (payload, ok = true) => ({ ok, json: async () => payload });
const button = (name) => screen.getByRole('button', { name });

beforeEach(() => {
  localStorage.clear();
  window.fetch = jest.fn();
});
afterEach(() => { window.fetch = original; });

test.each([
  ['kaga', 15, 0, '15人撃破'],
  ['kaga', 22, 94305, 'クリア 1分34.305秒'],
  ['kaga', 22, 58020, 'クリア 58.020秒'],
  ['tactics', 4, 0, '4ターン'],
  ['slash', 206, 0, '0.206秒']
])('%s %i (%i) is shown as %s', (game, score, tiebreak, text) => {
  expect(formatScore(game, score, tiebreak)).toBe(text);
});

test('keeps the best result, says whether it improved and restores it after a reload', () => {
  const round = renderHook(useLocalQuestBest);
  const add = (result) => {
    let improved;
    act(() => { improved = round.result.current[1]({ tiebreak: 0, ...result }); });
    return improved;
  };
  expect(add({ game: 'slash', score: 332 })).toBe(true);
  expect(add({ game: 'slash', score: 275 })).toBe(true);
  expect(add({ game: 'slash', score: 380 })).toBe(false);
  expect(add({ game: 'slash', score: 275 })).toBe(false);
  // 加賀の陣は、たおした数が多いほど上。同じ数なら速いほうが上。
  expect(add({ game: 'kaga', score: 15 })).toBe(true);
  expect(add({ game: 'kaga', score: 22, tiebreak: 90000 })).toBe(true);
  expect(add({ game: 'kaga', score: 22, tiebreak: 95000 })).toBe(false);
  expect(add({ game: 'kaga', score: 22, tiebreak: 80000 })).toBe(true);
  round.unmount();

  const [best] = renderHook(useLocalQuestBest).result.current;
  expect(best.slash.score).toBe(275);
  expect(best.kaga.tiebreak).toBe(80000);
});

function openRanking(props) {
  const spies = { onGame: jest.fn(), onPlay: jest.fn(), onRegister: jest.fn() };
  return { ...spies, view: render(<QuestRanking game="slash" profile={profile} {...spies} {...props} />) };
}

test('marks the row of this player and shows the rank beside the best result', async () => {
  window.fetch.mockResolvedValue(reply({ entries: [
    { rank: 1, name: 'あおい', score: 190, tiebreak: 0 },
    { rank: 2, name: 'こはく', score: 206, tiebreak: 0, mine: true }
  ] }));
  openRanking({ best: { game: 'slash', score: 206, tiebreak: 0 } });
  const rows = (await screen.findAllByRole('row')).slice(1);
  expect(rows[0]).not.toHaveTextContent('あなた');
  expect(rows[1]).toHaveTextContent('2こはくあなた0.206秒');
  expect(screen.getByText('いま2位')).toBeVisible();
  expect(screen.queryByRole('button', { name: 'ランキングに登録' })).toBeNull();
  expect(window.fetch).toHaveBeenCalledWith('/api/quest/rankings?game=slash',
    expect.objectContaining({ headers: { 'X-Quest-Profile': profile.id } }));
});

test('offers to register a best result that is better than the posted one', async () => {
  window.fetch.mockResolvedValue(reply({ entries: [{ rank: 1, name: 'こはく', score: 206, tiebreak: 0, mine: true }] }));
  const best = { game: 'slash', score: 198, tiebreak: 0 };
  const { onRegister } = openRanking({ best });
  fireEvent.click(await screen.findByRole('button', { name: 'ランキングに登録' }));
  expect(onRegister).toHaveBeenCalledWith(best);
});

test('invites the first player to play when nothing is recorded yet', async () => {
  window.fetch.mockResolvedValue(reply({ entries: [] }));
  const { onPlay, onGame } = openRanking();
  fireEvent.click(await screen.findByRole('button', { name: '刹那の居合勝負をプレイ' }));
  expect(onPlay).toHaveBeenCalledWith('slash');
  expect(screen.getByText(/まだだれも登録していません。/)).toBeVisible();
  expect(screen.queryByRole('table')).toBeNull();

  const games = within(screen.getByRole('group', { name: 'ゲーム' }));
  expect(games.getByRole('button', { name: '刹那の居合勝負' })).toHaveAttribute('aria-pressed', 'true');
  fireEvent.click(games.getByRole('button', { name: '加賀の陣' }));
  expect(onGame).toHaveBeenCalledWith('kaga');
});

test('explains a lost connection in Japanese and reads the ranking again', async () => {
  window.fetch.mockRejectedValueOnce(new TypeError('Failed to fetch'));
  openRanking();
  expect(await screen.findByRole('alert')).toHaveTextContent('ランキングにつながりませんでした。');
  window.fetch.mockResolvedValue(reply({ entries: [{ rank: 1, name: 'あおい', score: 190, tiebreak: 0 }] }));
  fireEvent.click(button('もう一度読み込む'));
  expect(await screen.findByRole('table')).toHaveTextContent('あおい');
  expect(screen.queryByRole('alert')).toBeNull();
});

function openForm(props) {
  const spies = { onClose: jest.fn(), onView: jest.fn() };
  render(<QuestScoreDialog result={{ game: 'tactics', score: 4, tiebreak: 0 }} {...spies} {...props} />);
  return spies;
}

test('registers under the chosen nickname without asking for it again', async () => {
  window.fetch.mockResolvedValue(reply({ improved: true, entry: {} }));
  const { onView } = openForm({ profile });
  expect(screen.queryByRole('textbox')).toBeNull();
  expect(screen.getByRole('dialog')).toHaveTextContent('「こはく」の名前でのせます。');
  expect(button('登録する')).toHaveFocus();
  fireEvent.click(button('登録する'));
  expect(await screen.findByRole('status')).toHaveTextContent('ランキングに登録しました。');
  const [path, options] = window.fetch.mock.calls[0];
  expect(path).toBe('/api/quest/rankings');
  expect(options.headers).toEqual({ 'Content-Type': 'application/json', 'X-Quest-Profile': profile.id });
  expect(JSON.parse(options.body)).toEqual({ game: 'tactics', score: 4, tiebreak: 0, name: 'こはく' });
  fireEvent.click(button('ランキングを見る'));
  expect(onView).toHaveBeenCalled();
});

test('asks for a name when there is none, and keeps it when the server cannot save', async () => {
  openForm();
  fireEvent.click(button('登録する'));
  expect(screen.getByRole('alert')).toHaveTextContent('のせる名前を、20文字以内で入力してください。');
  const name = screen.getByRole('textbox', { name: 'のせる名前' });
  expect(name).toHaveFocus();
  expect(window.fetch).not.toHaveBeenCalled();

  fireEvent.change(name, { target: { value: 'あおい' } });
  expect(screen.queryByRole('alert')).toBeNull();
  window.fetch.mockResolvedValueOnce(reply({ message: '記録を保存できませんでした。' }, false));
  fireEvent.click(button('登録する'));
  expect(await screen.findByRole('alert')).toHaveTextContent('記録を保存できませんでした。');
  expect(name).toHaveValue('あおい');

  window.fetch.mockResolvedValueOnce(reply({ improved: false, entry: {} }));
  fireEvent.click(button('登録する'));
  expect(await screen.findByRole('status')).toHaveTextContent('前に登録した記録が、そのまま残っています。');
});
