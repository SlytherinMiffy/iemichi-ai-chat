import { useLayoutEffect, useRef, useState } from 'react';
import Furigana from '../shared/Furigana';
import WaitingDots from './WaitingDots';

// 家通のせりふを、ステージの下に字幕で出す。収まらないときだけ「続きを読む」（onMore）を出す。
export default function Caption({ text, live, waiting, onMore }) {
  const words = useRef(null);
  const [cut, setCut] = useState(false);

  useLayoutEffect(() => {
    const box = words.current;
    const measure = () => setCut(box.scrollHeight > box.clientHeight + 4);
    measure();
    // 画面の幅が変わったときや、あとからふりがなが付いたときにも測り直す。
    const resized = window.ResizeObserver && new ResizeObserver(measure);
    const changed = new MutationObserver(measure);
    resized?.observe(box);
    changed.observe(box, { childList: true, subtree: true });
    return () => { resized?.disconnect(); changed.disconnect(); };
  }, []);

  return (
    <div className="portrait-quote">
      <p className="portrait-words" ref={words} data-cut={cut || undefined} role={live ? 'status' : undefined} aria-hidden={live ? undefined : true}>
        <Furigana>{text}</Furigana>{waiting && <WaitingDots />}
      </p>
      {cut && onMore && <button type="button" className="portrait-more" onClick={onMore}><Furigana>続きを読む</Furigana></button>}
    </div>
  );
}
