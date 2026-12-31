import { useEffect, useState } from 'react';

const NOT_READY = '資料限定モードで起動してください。';

// 資料限定モード（?source-study=1）で使う、対象資料と問題。ふつうの会話では null を返す。
export default function useStudyScope(enabled) {
  const [study, setStudy] = useState({ scope: null, label: '' });
  useEffect(() => {
    if (!enabled) return undefined;
    const controller = new AbortController();
    fetch('/api/verification/sources?summary=1', { signal: controller.signal }).then(async response => {
      if (!response.ok) throw new Error(NOT_READY);
      const scope = await response.json();
      setStudy({ scope, label: scope.label });
    }).catch(error => {
      if (error.name !== 'AbortError') setStudy({ scope: null, label: NOT_READY });
    });
    return () => controller.abort();
  }, [enabled]);
  return enabled ? study : null;
}
