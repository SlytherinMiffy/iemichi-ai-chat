import { SCENES } from './chat/scenes';
import Furigana from './shared/Furigana';
import Menu from './shared/Menu';

function ChatSettings({ conversation, playback, sourceStudy, scene, onScene, onOpen }) {
  const busy = conversation.thinking || !conversation.ready;
  return <>
    <button type="button" disabled={busy} title="対話と親愛度をリセット" onClick={() => onOpen('restart')}><Furigana>新しい会話</Furigana></button>
    <button type="button" onClick={() => onOpen('share')}><Furigana>会話を共有</Furigana></button>
    <hr />
    {process.env.REACT_APP_ENABLE_VOICE === 'true' && <>
    <button type="button" onClick={() => onOpen('voice')}><Furigana>家通の声を選ぶ</Furigana></button>
    {!sourceStudy && (
      <button type="button" data-keep-open aria-pressed={playback.auto} aria-label="声を自動で流す" onClick={playback.toggleAuto}>
        <span><Furigana>声を自動で流す</Furigana></span> <small aria-hidden="true">{playback.auto ? 'オン' : 'オフ'}</small>
      </button>
    )}
    </>}
    <label><span><Furigana>背景</Furigana></span>
      <select value={scene} onChange={(event) => onScene(event.target.value)}>
        {SCENES.map(({ id, name }) => <option key={id} value={id}>{name}</option>)}
      </select>
    </label>
    <hr />
    <button type="button" onClick={() => onOpen('about')}><Furigana>家通の返事について</Furigana></button>
  </>;
}

export default function SiteHeader({ mode, locked, furigana, onToggleFurigana, onChat, onQuest, profile, onChooseProfile, conversation, ...settings }) {
  const chatting = mode === 'chat';
  return (
    <header className="site-header">
      <button type="button" className="site-brand" onClick={onChat} aria-disabled={locked}>
        <img className="brand-seal" src="/crest.svg" alt="" width="38" height="38" />
        <span>いえみちAIチャット</span>
      </button>

      <nav className="site-nav" aria-label="メインメニュー">
        <button type="button" aria-current={chatting ? 'page' : undefined} aria-disabled={locked} onClick={onChat}><Furigana>対話</Furigana></button>
        <button type="button" aria-label="富樫クエスト" aria-current={chatting ? undefined : 'page'} aria-disabled={locked} onClick={onQuest}><Furigana>富樫クエスト</Furigana></button>
      </nav>

      <div className="site-actions" inert={locked}>
        <button type="button" className="furigana-toggle quiet-button" aria-pressed={furigana} aria-label="ふりがな" onClick={onToggleFurigana}>
          ふりがな <span aria-hidden="true">{furigana ? 'オン' : 'オフ'}</span>
        </button>
        {(chatting || onChooseProfile) && (
          <Menu label="設定">
            {onChooseProfile && <button type="button" disabled={conversation.thinking} onClick={onChooseProfile}><Furigana>{profile ? '名前を切り替える' : '名前を決める'}</Furigana></button>}
            {chatting && <ChatSettings conversation={conversation} {...settings} />}
          </Menu>
        )}
      </div>
    </header>
  );
}
