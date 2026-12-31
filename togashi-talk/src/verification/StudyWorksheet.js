import { useEffect, useState } from 'react';

const durationSeconds = 180;
const studyGroups = [
  { id: 'chat', label: 'チャットを使って答える' },
  { id: 'reading', label: '資料を読んで答える' },
];

export default function StudyWorksheet({ questions, gradable = true }) {
  const [deadline, setDeadline] = useState(null);
  const [seconds, setSeconds] = useState(durationSeconds);
  const [participant, setParticipant] = useState('');
  const [group, setGroup] = useState('');
  const [answers, setAnswers] = useState(() => questions.map(() => ''));
  const [result, setResult] = useState(null);
  const [waiting, setWaiting] = useState(false);
  const [message, setMessage] = useState('');

  useEffect(() => {
    if (!deadline || result) return;
    const timer = window.setInterval(() => {
      const remaining = Math.max(0, Math.ceil((deadline - Date.now()) / 1000));
      setSeconds(remaining);
      if (!remaining) window.clearInterval(timer);
    }, 250);
    return () => window.clearInterval(timer);
  }, [deadline, result]);

  const submit = async event => {
    event.preventDefault();
    if (waiting || result || !deadline || !participant.trim() || !group) return;
    const elapsedSeconds = durationSeconds - Math.max(0, Math.ceil((deadline - Date.now()) / 1000));
    setWaiting(true);
    setMessage('');
    try {
      const response = await fetch('/api/verification/grade', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ answers }),
      });
      const grade = await response.json();
      if (!response.ok) throw new Error(grade.message || '回答を採点できませんでした。');
      setSeconds(durationSeconds - elapsedSeconds);
      setResult(grade);
    } catch (error) {
      setMessage(error instanceof SyntaxError ? '検証用サーバーを起動し直してから、もう一度送信してください。' : error.message);
    } finally {
      setWaiting(false);
    }
  };

  const save = () => {
    const data = {
      group, answerMethod: studyGroups.find(choice => choice.id === group).label,
      participant: participant.trim(), elapsedSeconds: durationSeconds - seconds,
      answers: questions.map((question, index) => ({
        question, answer: answers[index], ...(result && { correct: result.correct[index] }),
      })),
      ...(result && { score: result.score, total: result.total }),
    };
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = 'verification-4-' + group + '.json';
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  if (!questions.length) return null;
  return <form className="study-worksheet" onSubmit={submit}>
    <fieldset className="study-groups" disabled={waiting || Boolean(result)}>
      <legend>回答方法</legend>
      {studyGroups.map(choice => <label key={choice.id}>
        <input type="radio" name="verification-answer-method" value={choice.id} required
          checked={group === choice.id} onChange={() => setGroup(choice.id)} />
        {choice.label}
      </label>)}
    </fieldset>
    <label>参加者番号 <input required value={participant} disabled={waiting || Boolean(result)}
      onChange={event => setParticipant(event.target.value)} /></label>
    <div className="verification-controls">
      <button type="button" onClick={() => setDeadline(Date.now() + durationSeconds * 1000)} disabled={Boolean(deadline)}>3分の計測を開始</button>
      <span>残り {Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, '0')}</span>
      {seconds === 0 && !result && <span role="status">制限時間になりました。回答を送信してください。</span>}
    </div>
    {questions.map((question, index) => <label key={question}>
      {index + 1}. {question}
      <input type="text" autoComplete="off" maxLength={100} placeholder="単語・固有名詞"
        value={answers[index]} disabled={!deadline || seconds === 0 || waiting || Boolean(result)}
        onChange={event => setAnswers(previous => previous.map((value, i) => i === index ? event.target.value : value))} />
      {result && <strong className="study-correctness" data-correct={String(result.correct[index])}>
        {result.correct[index] ? '正解' : '不正解'}
      </strong>}
    </label>)}
    {gradable && !result && <button type="submit" disabled={!participant.trim() || !group || !deadline || waiting}>
      {waiting ? '採点しています…' : '回答を送信'}
    </button>}
    {message && <p role="alert">{message}</p>}
    {result && <p role="status"><strong>{result.total}問中 {result.score}問正解</strong></p>}
    {(!gradable || result) && <button type="button" onClick={save} disabled={!participant.trim() || !group}>回答を保存</button>}
    <small>保存すると、回答方法・回答・採点結果のJSONがこの端末にダウンロードされます。</small>
  </form>;
}
