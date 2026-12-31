import Furigana from '../shared/Furigana';

export default function ChatVoiceButton({ message, playback }) {
  const status = playback.status?.id === message.id ? playback.status : null;
  const text = status?.phase === 'loading' ? '音声準備を中止'
    : status?.phase === 'playing' ? '音声を停止'
      : status?.phase === 'ready' ? '音声を再生' : '音声で聞く';
  return <div className="chat-voice">
    <button type="button" className="quiet-button chat-voice-button" onClick={() => playback.toggle(message)}>
      <Furigana>{text}</Furigana>
    </button>
    {status?.message && <small role="status">{status.message}</small>}
  </div>;
}
