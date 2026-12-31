import { createRagClient } from './ragClient';

const storage = { getItem: () => 'a'.repeat(32), setItem: () => {} };
const reply = (data, status = 200) => ({ ok: status < 400, status, json: async () => data });
const done = { done: true, output: { status: 'answered', answer: '回答' } };

// 順に返す返事を決めて、クライアントと送った記録を返す。Error を渡すと、つながらないことにする。
function open(replies, options) {
  const fetcher = jest.fn();
  for (const item of replies) {
    if (item instanceof Error) fetcher.mockRejectedValueOnce(item);
    else fetcher.mockResolvedValueOnce(item);
  }
  const pause = jest.fn().mockResolvedValue();
  const sent = () => fetcher.mock.calls.map(([path, { method, body }]) => [method, path, body && JSON.parse(body)]);
  return { client: createRagClient({ fetcher, storage, pause, ...options }), fetcher, pause, sent };
}
const headers = (fetcher, call) => fetcher.mock.calls[call][1].headers;

beforeEach(() => jest.spyOn(console, 'warn').mockImplementation(() => {}));
afterEach(() => jest.restoreAllMocks());

test('asks with the CSRF token of the session, and lets the server hold each wait until something changes', async () => {
  const { client, fetcher, pause, sent } = open([
    reply({ csrf: 'token' }), reply({ id: 'one' }),
    reply({ done: false, progress: '本や資料を探しています…', version: 3 }), reply({ done: false, progress: '本や資料を探しています…', version: 4 }), reply(done)
  ]);
  const progress = jest.fn();
  expect((await client.ask('家通', progress)).output.answer).toBe('回答');
  expect(progress).toHaveBeenCalledWith('本や資料を探しています…');
  expect(sent().slice(0, 3)).toEqual([
    ['GET', '/api/session', undefined], ['POST', '/api/ask', { question: '家通' }], ['GET', '/api/result?id=one', undefined]
  ]);
  expect(headers(fetcher, 1)).toMatchObject({ 'X-CSRF-Token': 'token', 'X-Chat-Tab': 'a'.repeat(32) });
  expect(fetcher.mock.calls[1][1].credentials).toBe('same-origin');
  expect([2, 3, 4].map((call) => headers(fetcher, call)['X-Result-After'])).toEqual([undefined, '3', '4']);
  expect(pause).not.toHaveBeenCalled();
});

test('asks an older server, which cannot hold a wait, again and again', async () => {
  const { client, fetcher, pause } = open([reply({ done: false, progress: '資料検索中' }), reply(done)]);
  await client.wait('one');
  expect(pause).toHaveBeenCalledTimes(1);
  expect(headers(fetcher, 1)['X-Result-After']).toBeUndefined();
});

test('an error from the server is passed on as it is, without asking twice', async () => {
  const { client, fetcher } = open([reply({ csrf: 'token' }), reply({ message: '質問が混み合っています。' }, 429)]);
  await expect(client.ask('家通')).rejects.toThrow('質問が混み合っています。');
  expect(fetcher).toHaveBeenCalledTimes(2);
});

test('connects again when the server has been restarted', async () => {
  const { client, fetcher, sent } = open([
    reply({ csrf: 'old' }), reply({ message: '画面を読み込み直してください。' }, 403), reply({ csrf: 'new' }), reply({ id: 'one' }), reply(done)
  ]);
  expect((await client.ask('家通')).output.answer).toBe('回答');
  expect(sent().map(([, path]) => path)).toEqual(['/api/session', '/api/ask', '/api/session', '/api/ask', '/api/result?id=one']);
  expect(headers(fetcher, 3)['X-CSRF-Token']).toBe('new');
});

test('keeps waiting through short breaks in the connection, and gives up on long ones', async () => {
  const lost = new TypeError('Failed to fetch');
  const short = open([lost, lost, reply(done)]);
  expect((await short.client.wait('one')).output.answer).toBe('回答');
  const long = open([lost, lost, lost, lost]);
  await expect(long.client.wait('one')).rejects.toThrow('家通につながりませんでした。少し待ってから、もう一度送ってください。');
  expect(long.fetcher).toHaveBeenCalledTimes(4);
});

test('tells the person what to do, and the developer what to check, when there is no server', async () => {
  const { client } = open([{ ok: true, json: async () => { throw new SyntaxError('HTML'); } }]);
  await expect(client.connect()).rejects.toThrow('家通につながりませんでした。');
  expect(console.warn).toHaveBeenCalledWith(expect.stringContaining('start-rag.ps1'), expect.any(Error));
});

test('takes back the question that is waiting', async () => {
  const { client, sent } = open([reply({ csrf: 'token' }), reply({ id: 'one' }), reply(done), reply({ canceled: true })]);
  await client.ask('家通');
  expect(await client.cancel()).toBe(true);
  expect(sent().at(-1)).toEqual(['POST', '/api/cancel', { id: 'one' }]);
});

test('says that nothing was taken back when the reply was ready or the server does not know how', async () => {
  const ready = open([reply({ csrf: 'token' }), reply({ canceled: false })]);
  expect(await ready.client.cancel()).toBe(false);
  const older = open([reply({ csrf: 'token' }), reply({ message: '見つかりません。' }, 404)]);
  expect(await older.client.cancel()).toBe(false);
});

test('資料限定タブはモードをヘッダーで送る', async () => {
  const study = open([reply({ csrf: 'token' })], { mode: 'source-study' });
  await study.client.connect();
  expect(headers(study.fetcher, 0)['X-Chat-Mode']).toBe('source-study');
  const chat = open([reply({ csrf: 'token' })]);
  await chat.client.connect();
  expect(headers(chat.fetcher, 0)['X-Chat-Mode']).toBeUndefined();
});
