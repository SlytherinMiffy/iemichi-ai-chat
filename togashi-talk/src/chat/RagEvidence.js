import React from 'react';
import Furigana from '../shared/Furigana';

function sourceUrl(value) {
  try {
    const url = new URL(value);
    return ['https:', 'http:'].includes(url.protocol) ? url.href : null;
  } catch { return null; }
}

function Source({ source, isWeb, detailed }) {
  const url = sourceUrl(source.url);
  const quotes = source.quotes || (source.quote ? [source.quote] : []);
  return (
    <div className="rag-source">
      <strong><Furigana>{(source.title ?? '') + (source.page ? ` ／ ${source.page}` : '')}</Furigana></strong>
      {quotes.map((quote, index) => <blockquote key={index}><Furigana>{quote}</Furigana></blockquote>)}
      {url && <a href={url} target="_blank" rel="noopener noreferrer"><Furigana>{isWeb ? 'ページを開く' : '出典ページを開く'}</Furigana></a>}
      {(source.review_status || source.source_notes?.length > 0) && (
        <div className="rag-state">
          {source.review_status && <p><Furigana>{`資料の状態：${source.review_status}`}</Furigana></p>}
          {source.source_notes?.map((note, index) => <p key={index}><Furigana>{note}</Furigana></p>)}
        </div>
      )}
      {detailed && source.image_path && <details><summary>元画像の保存場所</summary><code>{source.image_path}</code></details>}
    </div>
  );
}

// 返事が何をもとにしたものかを示す。detailed は、検証の担当者が原画像と照合するための表示。
export default function RagEvidence({ result, detailed = false }) {
  if (!result) return null;
  const { mode, answer_kind: kind, context_subject: subject, weather_data: weather, sources = [] } = result.output;
  const isWeb = kind === 'web'; // 登録した資料ではないので、「本や資料」とは言わない。
  const basis = mode === 'weather' ? '外部の天気情報を参照'
    : kind === 'knowledge' ? 'AI（Sarashina）の知識による回答（まちがうこともあります）'
      : isWeb ? 'ネットで調べた回答（まちがうこともあります）' : '';
  if (!basis && !subject && !weather && !sources.length) return null;

  const titles = [...new Set(sources.map(({ title, page }) => isWeb ? page || title : title).filter(Boolean))];
  return (
    <section className="rag-evidence" aria-label="回答の出典">
      {basis && <div><Furigana>{basis}</Furigana></div>}
      {subject && <div><Furigana>{`質問の対象：${subject}（直前の話題）`}</Furigana></div>}
      {weather && <p className="rag-note"><Furigana>{weather.data_type}</Furigana><br /><Furigana>{`取得時刻：${weather.fetched_at}`}</Furigana></p>}
      {sources.length > 0 && (
        <details>
          <summary>
            <Furigana>{`${isWeb ? '参考にしたページを見る' : '調べた本や資料を見る'}（${sources.length}件）`}</Furigana>
            <small className="rag-titles"><Furigana>{titles.join('、')}</Furigana></small>
          </summary>
          {sources.map((source, index) => <Source key={`${source.id}-${index}`} source={source} isWeb={isWeb} detailed={detailed} />)}
        </details>
      )}
    </section>
  );
}
