// 家通への質問を、同じサーバーの /api へ送る。APIキーはPython側だけで扱う。
const REQUEST_MS = 15000; // 1回の問い合わせを打ち切る時間。変化を待つ問い合わせにも、サーバーは8秒ほどで答える。
const LONGEST_WAIT_MS = 180000;
const POLL_MS = 650;
const RECONNECTS = 3; // 返事を待つ間に通信がとぎれても、この回数までは続けて聞き直す。
const STATUSES = ['answered', 'insufficient', 'error'];

const UNREACHABLE = '家通につながりませんでした。少し待ってから、もう一度送ってください。';
const TOO_LONG = '返事に時間がかかっています。もう一度送ると、続きから待てます。';

class RequestError extends Error {
  // status はHTTPの番号。サーバーにつながらなかったときは undefined。
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

function openTab(storage, storageKey) {
  let tab;
  try { tab = storage().getItem(storageKey); } catch { /* 保存できないブラウザーでは、この画面の間だけ覚えておく。 */ }
  if (tab) return tab;
  tab = Array.from(window.crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2, '0')).join('');
  try { storage().setItem(storageKey, tab); } catch { /* 上と同じ。 */ }
  return tab;
}

export function createRagClient({ fetcher = (...args) => window.fetch(...args), storage,
  storageKey = 'togashi-rag-tab', mode, pause = ms => new Promise(resolve => setTimeout(resolve, ms)) } = {}) {
  const tab = openTab(() => storage ?? window.sessionStorage, storageKey);
  let csrf = '';
  let waiting = null; // いま返事を待っている質問の番号（送っている途中はPromise）

  async function request(path, { body, headers } = {}) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), REQUEST_MS);
    try {
      const response = await fetcher(path, {
        method: body ? 'POST' : 'GET', credentials: 'same-origin', signal: controller.signal,
        headers: {
          'X-Chat-Tab': tab,
          ...(mode && { 'X-Chat-Mode': mode }),
          ...(body && { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }),
          ...headers
        },
        ...(body && { body: JSON.stringify(body) })
      });
      const data = await response.json();
      if (!response.ok) throw new RequestError(data.message || UNREACHABLE, response.status);
      return data;
    } catch (error) {
      if (error instanceof RequestError) throw error;
      // つながらない、時間切れ、JSONでない（返事のサーバーが動いていない）のどれか。
      console.warn('返事のサーバーにつながりません。start-rag.ps1 で起動しているか確認してください。', error);
      throw new RequestError(UNREACHABLE);
    } finally {
      clearTimeout(timer);
    }
  }

  async function connect() {
    const state = await request('/api/session');
    if (typeof state.csrf !== 'string') throw new RequestError(UNREACHABLE);
    csrf = state.csrf;
    return state;
  }

  // サーバーが起動し直していたら（403）、つなぎ直してからもう一度だけ送る。
  async function post(path, body) {
    if (!csrf) await connect();
    try {
      return await request(path, { body });
    } catch (error) {
      if (error.status !== 403) throw error;
      await connect();
      return request(path, { body });
    }
  }

  async function wait(id, onProgress = () => {}) {
    waiting = id;
    const started = Date.now();
    let version;
    let failures = 0;
    while (Date.now() - started < LONGEST_WAIT_MS) {
      let job;
      try {
        // 前に聞いたときから変わるまで、サーバーで待ってもらう。
        job = await request('/api/result?id=' + encodeURIComponent(id),
          { headers: version === undefined ? {} : { 'X-Result-After': String(version) } });
      } catch (error) {
        if (error.status || ++failures > RECONNECTS) throw error;
        await pause(POLL_MS * failures);
        continue;
      }
      failures = 0;
      if (job.done) {
        if (!STATUSES.includes(job.output?.status)) throw new RequestError('返事を読み取れませんでした。もう一度送ってください。');
        return job;
      }
      if (job.progress) onProgress(job.progress);
      version = job.version;
      if (version === undefined) await pause(POLL_MS); // 変わるまで待てない、前の版のサーバー
    }
    throw new RequestError(TOO_LONG);
  }

  async function ask(question, onProgress) {
    const sent = post('/api/ask', { question });
    waiting = sent.then(({ id }) => id);
    waiting.catch(() => {}); // 失敗は、下の sent から知らせる。
    const { id } = await sent;
    return wait(id, onProgress);
  }

  // 待っている質問を取り消す。もう返事ができていたときや、取り消せない前の版のサーバーでは false。
  async function cancel() {
    try {
      return (await post('/api/cancel', { id: await waiting })).canceled === true;
    } catch {
      return false;
    }
  }

  const reset = () => post('/api/reset', {});

  return { connect, ask, wait, cancel, reset };
}

export const ragClient = createRagClient();
