import React, { Fragment } from 'react';
import Furigana from '../shared/Furigana';

// 短い文を「、」「。」「！」の切れ目で分け、狭い画面でも言葉の途中で折り返さないようにする。
export default function Phrases({ children }) {
  return children.match(/.+?(?:[、。！](?![、。！」])|$)\s?/g).map((phrase, index) => (
    <Fragment key={index}>
      <span className="phrase"><Furigana>{phrase.trimEnd()}</Furigana></span>{phrase.endsWith(' ') && ' '}
    </Fragment>
  ));
}
