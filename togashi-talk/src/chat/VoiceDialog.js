import Dialog from '../shared/Dialog';
import Furigana from '../shared/Furigana';
import sample from '../verification/voice-sample.json';
import { sampleId, VOICES } from './voices';

export default function VoiceDialog({ playback, onClose }) {
  const { voice, status, selectVoice } = playback;
  const state = id => {
    if (status?.id === sampleId(id) && status.phase === 'playing') return '再生中';
    return id === voice ? '選択中' : '';
  };

  return (
    <Dialog title="家通の声を選ぶ" onClose={onClose}>
      <p><Furigana>声を押すと試し聴きが流れ、読み上げもその声になります。</Furigana></p>
      <div className="voice-list" role="group" aria-label="家通の声">
        {VOICES.map(({ id, label }) => (
          <button type="button" key={id} data-autofocus={id === voice ? '' : undefined} aria-pressed={id === voice} onClick={() => selectVoice(id)}>
            <span><Furigana>{label}</Furigana></span> <small><Furigana>{state(id)}</Furigana></small>
          </button>
        ))}
      </div>
      {status?.message && <p role="status"><Furigana>{status.message}</Furigana></p>}
      <p className="voice-line"><Furigana>{`試し聴きのせりふ「${sample.script}」`}</Furigana></p>
      <small className="chat-voice-credit">AIで作った合成音声</small>
    </Dialog>
  );
}
