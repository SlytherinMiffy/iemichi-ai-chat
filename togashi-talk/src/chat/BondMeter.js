import { useEffect, useRef, useState } from 'react';
import Furigana from '../shared/Furigana';

const NEWS_MS = 6000;

// 家通との親愛度。レベルが上がったときだけ、新しい間柄をしばらく出す。
export default function BondMeter({ bond: { level, title, gained, needed } }) {
  const known = useRef(level);
  const [raised, setRaised] = useState(false);

  useEffect(() => {
    const up = level > known.current;
    known.current = level;
    if (!up) return undefined;
    setRaised(true);
    const timer = setTimeout(() => setRaised(false), NEWS_MS);
    return () => { clearTimeout(timer); setRaised(false); };
  }, [level]);

  return (
    <div className="portrait-bond" data-raised={raised || undefined}>
      <span><Furigana>{`親愛度 Lv.${level}`}</Furigana></span>
      <progress aria-label="次の親愛度レベルまで" value={gained} max={needed} />
      <span className="bond-news" aria-live="polite">{raised && <Furigana>{`「${title}」になったよ！`}</Furigana>}</span>
    </div>
  );
}
