import { readStored, writeStored } from '../profile/profiles';

// id は server/voices/ と public/voice/ のファイル名。先頭は、まだ選んでいない人に使う声。
export const VOICES = [
  { id: 'F', label: '明るい声' },
  { id: 'G-1', label: '落ち着いた声' },
  { id: 'G-2', label: '落ち着いた低い声' },
  { id: 'G-3', label: '澄んだ声' },
  { id: 'G-4', label: '澄んだ低い声' },
  { id: 'G-5', label: 'きりっとした声' },
];
const DEFAULT_VOICE = VOICES[0].id;
const storageKey = 'togashi-voice';

export function savedVoice() {
  const saved = readStored(storageKey, DEFAULT_VOICE);
  return VOICES.some(({ id }) => id === saved) ? saved : DEFAULT_VOICE;
}
export const saveVoice = id => writeStored(storageKey, id);
// 返事が届いたときに、声を自動で流すかどうか。まだ選んでいない人には流す。
const autoKey = 'togashi-voice-auto';
export const savedAuto = () => readStored(autoKey, true) !== false;
export const saveAuto = on => writeStored(autoKey, on);
// 試し聴きの再生状態を、会話の読み上げと区別する名前。
export const sampleId = id => `voice-sample-${id}`;
