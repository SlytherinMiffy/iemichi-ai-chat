import { useEffect, useState } from 'react';

// active が ms ミリ秒続いたら true になる。
export default function useDelay(active, ms) {
  const [passed, setPassed] = useState(false);
  useEffect(() => {
    if (!active) return undefined;
    const timer = setTimeout(() => setPassed(true), ms);
    return () => { clearTimeout(timer); setPassed(false); };
  }, [active, ms]);
  return active && passed;
}
