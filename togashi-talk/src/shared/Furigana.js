import React, { createContext, useContext, useEffect, useState } from 'react';

export const FuriganaEnabled = createContext(true);

// 上の「ふりがな」の切り替え。選んだ方はブラウザーに残る。
export function useFuriganaSetting() {
  const [enabled, setEnabled] = useState(() => window.TogashiFurigana?.isEnabled() ?? true);
  function toggle() {
    window.TogashiFurigana?.save(!enabled);
    setEnabled(!enabled);
  }
  return [enabled, toggle];
}

// 文は複数の要素に分かれる。横や縦に並べる箱（flex・grid）の中では、spanなどで包んで使う。
export default function Furigana({ children }) {
  const enabled = useContext(FuriganaEnabled);
  const service = window.TogashiFurigana;
  const text = String(children ?? '');
  const [annotated, setAnnotated] = useState(null);

  useEffect(() => {
    if (!enabled || !service?.hasKanji(text) || !window.Worker) return;
    let active = true;
    service.annotate(text).then((parts) => {
      if (active) setAnnotated({ text, parts });
    });
    return () => { active = false; };
  }, [enabled, service, text]);

  if (!enabled || !service) return text;
  const parts = annotated?.text === text ? annotated.parts : service.segments(text);
  return parts.map(({ text: base, reading }, index) => (
    reading ? <ruby key={index}>{base}<rt aria-hidden="true">{reading}</rt></ruby> : base
  ));
}
