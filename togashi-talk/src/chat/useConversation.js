import { useEffect, useRef, useState } from 'react';
import { firstProfileId, profileKey, readStored, writeStored } from '../profile/profiles';
import { addBond } from './bond';
import { createRagClient, ragClient } from './ragClient';
import { isSharedLink, sharedConversation } from './shareLink';

const greetingFor = (sourceStudy) => ({
  id: 'greeting',
  sender: 'lord',
  text: sourceStudy
    // 資料限定の検証では、条件を変えないように、前からのあいさつを使う。
    ? 'こんにちは！ 僕は富樫家通だよ。\n野々市の昔のことや、白狐の言い伝え。気になることがあれば聞いてくれ。'
    : 'こんにちは！ 僕は富樫家通、平安時代の野々市の武士だよ。\n富樫家や野々市の昔のことは、本や資料を調べて答えるね。ほかの話もできるよ。'
});
export const LONGEST_QUESTION = 300;
const REPLY_BOND = 8;
const FIRST_PROGRESS = '質問を送ったよ…';

const clock = () => new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });

const questionFrom = (text, time = clock()) => ({ id: Date.now(), sender: 'user', text, time });

function replyFrom(job) {
  const { status, message, answer } = job.output;
  return { id: Date.now() + 1, sender: 'lord', text: status === 'error' ? message : answer, time: clock(), rag: job };
}

function openClient(profile, sourceStudy) {
  if (!sourceStudy && (!profile || profile.id === firstProfileId)) return ragClient;
  return createRagClient({
    storageKey: profileKey(sourceStudy ? 'togashi-source-study-tab' : 'togashi-rag-tab', profile?.id),
    ...(sourceStudy && { mode: 'source-study' })
  });
}

// 家通との会話。画面に出す会話と下書きはこのタブに残し、返事はサーバーに頼む。
// onSend は質問を送る直前に、onReply は返事を画面に出す直前に呼ぶ（onReply が終わるまで返事を出さない）。
export default function useConversation({ profile, sourceStudy, onSend, onReply }) {
  const storageKey = profileKey(sourceStudy ? 'togashi-source-study-chat' : 'togashi-chat', profile?.id);
  const [client] = useState(() => openClient(profile, sourceStudy));
  const [shared, setShared] = useState(sharedConversation);
  const [stored] = useState(() => profile ? readStored(storageKey, null, 'sessionStorage') : null);
  const [messages, setMessages] = useState(() => shared?.messages ?? stored?.messages ?? [greetingFor(sourceStudy)]);
  const [draft, setDraft] = useState(() => stored?.draft ?? '');
  const [bondExp, setBondExp] = useState(() => shared?.bondExp ?? stored?.bondExp ?? 0);
  const [ready, setReady] = useState(false);
  const [thinking, setThinking] = useState(false);
  const [progress, setProgress] = useState('');
  const [failure, setFailure] = useState(null); // 返事を受け取れなかったときの { message, question }
  const busy = useRef(false);
  const stopping = useRef(false);
  const open = useRef(true);
  const shownJob = useRef(stored?.jobId);

  const gainBond = (points) => setBondExp((total) => addBond(total, points));

  // question の返事を request で受け取り、会話に足す。その間は、ほかの質問を送らない。
  // aloud は、返事を声でも伝えるとき true。
  async function receive(question, request, aloud = true) {
    busy.current = true;
    stopping.current = false;
    setThinking(true);
    setFailure(null);
    try {
      const job = await request();
      if (!open.current) return;
      shownJob.current = job.id;
      if (job.output.retry) throw new Error(job.output.message);
      const reply = replyFrom(job);
      if (aloud) await onReply(reply);
      setMessages((previous) => [...previous, reply]);
      gainBond(REPLY_BOND);
    } catch (error) {
      if (stopping.current) {
        setMessages((previous) => previous.filter(({ id }) => id !== question.id));
        setDraft((current) => current || question.text);
      } else {
        setFailure({ message: error.message, question });
      }
    } finally {
      busy.current = false;
      setThinking(false);
    }
  }

  // つなぐ。画面を読み込み直す前に送った質問が残っていたら、その返事を受け取る。
  useEffect(() => {
    open.current = true;
    let live = true;
    async function start() {
      const last = messages.at(-1);
      const unanswered = last.sender === 'user' && !isSharedLink() ? last : undefined;
      let job;
      let problem = unanswered && '前の質問の返事を受け取れませんでした。もう一度送ってください。';
      try {
        ({ job } = await client.connect());
      } catch (error) {
        // まだ何も送っていない人には、「もう一度送ってください」とは言わない。
        problem = unanswered || error.status ? error.message : '家通とまだつながっていません。質問を送ると、つなぎ直します。';
      }
      if (!live) return;
      setReady(true); // つながらなくても、次に送るときにつなぎ直す。
      if (job && job.id !== shownJob.current && !isSharedLink()) {
        const question = unanswered?.text === job.question ? unanswered : questionFrom(job.question, '直前の質問');
        if (question !== unanswered) setMessages((previous) => [...previous, question]);
        setProgress(FIRST_PROGRESS);
        receive(question, () => client.wait(job.id, setProgress), false); // 開いたとたんに話し始めないようにする。
      } else if (problem) {
        setFailure({ message: problem, question: unanswered });
      }
    }
    start();
    return () => { live = false; open.current = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- 開いたときに一度だけつなぐ。
  }, [client]);

  useEffect(() => {
    if (profile && !shared && !isSharedLink()) {
      writeStored(storageKey, { messages, draft, bondExp, jobId: shownJob.current }, 'sessionStorage');
    }
  }, [profile, storageKey, messages, draft, bondExp, shared]);

  function ask(words) {
    const text = words.trim();
    if (!text) return;
    if (busy.current || !ready) { setDraft((current) => current || text); return; }
    const question = questionFrom(text);
    onSend();
    setProgress(FIRST_PROGRESS);
    setMessages((previous) => [...previous, question]);
    receive(question, () => client.ask(text, setProgress));
  }

  function send() {
    if (busy.current || !ready || !draft.trim()) return;
    setDraft('');
    ask(draft);
  }

  // 失敗した質問をもう一度送る。通信がとぎれただけなら、サーバーに残っている返事を受け取る。
  function retry() {
    const { question } = failure;
    if (busy.current) return;
    onSend();
    setProgress(FIRST_PROGRESS);
    receive(question, async () => {
      const { job } = await client.connect();
      const kept = job && job.question === question.text && job.id !== shownJob.current;
      return kept ? client.wait(job.id, setProgress) : client.ask(question.text, setProgress);
    });
  }

  // 待っている質問をやめて、入力欄に戻す。先に返事ができていたら、その返事を出す。
  async function stop() {
    if (!busy.current || stopping.current) return;
    stopping.current = true;
    stopping.current = await client.cancel();
  }

  async function reset() {
    if (busy.current || !ready) return;
    busy.current = true;
    setProgress('新しい会話の準備をしているよ…');
    setThinking(true);
    try {
      await client.reset();
      shownJob.current = undefined;
      setMessages([greetingFor(sourceStudy)]);
      setDraft('');
      setBondExp(0);
      setShared(null);
      window.history.replaceState(null, '', window.location.pathname + window.location.search);
      setFailure(null);
    } catch {
      setFailure({ message: '新しい会話を始められませんでした。少し待ってから、もう一度試してください。' });
    } finally {
      busy.current = false;
      setThinking(false);
    }
  }

  return { messages, draft, setDraft, thinking, progress, ready, failure, shared: Boolean(shared), bondExp, gainBond, ask, send, retry, stop, reset };
}
