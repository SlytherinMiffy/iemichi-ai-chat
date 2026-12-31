import React, { useRef } from 'react';
import Furigana from '../shared/Furigana';
import './CharacterStage.css';
import BondMeter from './BondMeter';
import Caption from './Caption';
import AvatarView, { AvatarSwitch } from './avatars/AvatarView';
import AvatarControl, { turn, useZoom } from './avatars/AvatarControl';

export default function CharacterStage({ bond, quote, caption, activity, expanded, onToggleView, onGreet, voiceControl, avatar, onSelectAvatar, mouth, presentation = false }) {
  const words = quote || caption;
  const historyLabel = expanded ? '会話を見る' : '会話をかくす';
  const panel = useRef(null);
  const zoom = useZoom();

  return (
    <section className="portrait-panel" aria-labelledby="iemichi-name" ref={panel}>
      <div className="portrait-landscape" aria-hidden="true" />
      <div className="portrait-viewer" id="iemichi-viewport" data-activity={activity}>
        {/* 検証画面①はavatarを渡さず、比較条件として従来の立ち絵を表示する。 */}
        {avatar
          ? <AvatarView avatar={avatar} activity={activity} framing="chat" zoom={zoom} turn={turn} mouth={mouth} />
          : <img className="portrait-art" src="/crest.svg" alt="富樫家通の立ち絵" draggable="false" />}
      </div>

      <header className="portrait-caption">
        <p><Furigana>加賀・野々市</Furigana></p>
        <h1 id="iemichi-name" tabIndex={-1}><Furigana>富樫 家通</Furigana></h1>
        {!presentation && <BondMeter bond={bond} />}
      </header>

      {!presentation && <div className="portrait-tools">
        <div className="portrait-controls">
          <button type="button" className="quiet-button portrait-greet" onClick={onGreet} aria-label="家通にあいさつ">あいさつ</button>
          <button type="button" className="quiet-button" onClick={onToggleView} aria-expanded={!expanded} aria-controls="conversation-panel">
            <Furigana>{historyLabel}</Furigana>
          </button>
        </div>
        {avatar && <AvatarSwitch avatar={avatar} onSelect={onSelectAvatar} />}
      </div>}

      <div className="portrait-footer">
        {/* 会話を出しているときは、同じ文を読み上げソフトに二度読ませない。 */}
        {words && <Caption key={words} text={words} live={expanded || Boolean(quote)} waiting={activity === 'thinking'} onMore={expanded && !quote ? onToggleView : undefined} />}
        {!presentation && <div className="portrait-base">
          {voiceControl && <div className="portrait-voice">{voiceControl}</div>}
          {process.env.REACT_APP_ENABLE_3D === 'true' && avatar && <AvatarControl stage={panel} avatar={avatar} zoom={zoom} />}
        </div>}
      </div>
    </section>
  );
}
