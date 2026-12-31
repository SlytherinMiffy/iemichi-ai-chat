import { useEffect, useState } from 'react';

// 会話の背景。見た目は CharacterStage.css の .scene-… で決める。
export const SCENES = [
  { id: 'gold_radiance', name: '加賀の夕暮れ' },
  { id: 'sakura_yuzen', name: '春霞' },
  { id: 'sacred_sky', name: '薄明' },
  { id: 'sunset_battle', name: '夕映え' },
  { id: 'dark_moon', name: '月夜' }
];
const storageKey = 'togashi_quest_bg_theme';

function savedScene() {
  try {
    const saved = window.localStorage.getItem(storageKey);
    if (SCENES.some(({ id }) => id === saved)) return saved;
  } catch { /* 保存を使えないブラウザーでは、最初の背景にする。 */ }
  return SCENES[0].id;
}

export function useScene() {
  const [scene, setScene] = useState(savedScene);
  useEffect(() => {
    try { window.localStorage.setItem(storageKey, scene); } catch { /* この画面の間だけ使う。 */ }
  }, [scene]);
  return [scene, setScene];
}
