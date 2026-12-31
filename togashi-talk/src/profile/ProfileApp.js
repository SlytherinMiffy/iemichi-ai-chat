import React, { useEffect, useRef, useState } from 'react';
import App from '../App';
import { isSharedLink } from '../chat/shareLink';
import AvatarView, { AvatarSwitch, standingImage, useAvatar } from '../chat/avatars/AvatarView';
import Furigana, { FuriganaEnabled } from '../shared/Furigana';
import { allowsMotion } from '../shared/viewport';
import { firstProfileId, loadProfiles, newProfileId, normalizeName, saveProfiles } from './profiles';
import './ProfileApp.css';

const CHAT_ENTRANCE_MS = 1500;

function ProfileScreen({ profiles, activeId, starting, departing, onDepartureEnd, onChoose, onCreate, onBack }) {
  const [showForm, setShowForm] = useState(starting || profiles.length === 0);
  const [draft, setDraft] = useState(() => starting ? profiles.find(({ id }) => id === activeId)?.name ?? '' : '');
  const [error, setError] = useState('');
  const [avatar, selectAvatar] = useAvatar();
  const heading = useRef(null);
  const input = useRef(null);

  useEffect(() => { heading.current?.focus({ preventScroll: true }); }, [showForm]);

  function submit(event) {
    event.preventDefault();
    const name = normalizeName(draft);
    if (!name) {
      setError(draft.trim() ? 'ニックネームは20文字以内で入力してください。' : 'ニックネームを入力してください。');
      input.current?.focus();
      return;
    }
    const existing = profiles.find((profile) => profile.name.normalize('NFKC') === name.normalize('NFKC'));
    if (existing) {
      if (starting) return onChoose(existing.id);
      setError('この名前は登録済みです。名前の一覧から選んでください。');
      input.current?.focus();
      return;
    }
    onCreate(name);
  }

  function back() {
    if (!starting && (!showForm || !profiles.length)) return onBack();
    if (starting) return setShowForm(true);
    setDraft('');
    setError('');
    setShowForm(false);
  }

  return <FuriganaEnabled.Provider value={window.TogashiFurigana?.isEnabled() ?? true}>
    <main className={departing ? 'welcome-screen welcome-screen--departing' : 'welcome-screen'}
      aria-labelledby="welcome-title" inert={departing}
      onAnimationEnd={(event) => { if (departing && event.target === event.currentTarget) onDepartureEnd(); }}>
      {departing && <div className="welcome-journey" aria-hidden="true">
        <div className="welcome-journey-landscape" />
        <img className="welcome-journey-character" src={standingImage(avatar)} alt="" draggable="false" />
      </div>}
      <div className="welcome-layout">
        <div className="welcome-portrait">
          <div className="welcome-viewer"><AvatarView avatar={avatar} activity="idle" framing="welcome" /></div>
          <div className="welcome-brand"><img src="/crest.svg" alt="" width="36" height="36" />いえみちAIチャット</div>
          <AvatarSwitch avatar={avatar} onSelect={selectAvatar} />
        </div>
        <div className="welcome-content">
          {(!starting || !showForm) && <button className="welcome-back" type="button" onClick={back}><Furigana>戻る</Furigana></button>}
          <h1 id="welcome-title" ref={heading} tabIndex={-1}><Furigana>{showForm ? 'きみの名前を教えて' : '使う名前を選ぶ'}</Furigana></h1>
          {showForm ? (
            <form className="welcome-form" onSubmit={submit} noValidate>
              <p><Furigana>本名ではなく、好きなニックネームを書いてね。</Furigana></p>
              <label htmlFor="welcome-name">ニックネーム</label>
              <input ref={input} id="welcome-name" aria-label="ニックネーム" autoComplete="nickname" value={draft}
                onChange={(event) => { setDraft(event.target.value); setError(''); }} required
                placeholder="例：こはく" aria-invalid={Boolean(error)} aria-describedby={error ? 'welcome-error' : 'welcome-note'} />
              {error && <p id="welcome-error" className="welcome-error" role="alert"><Furigana>{error}</Furigana></p>}
              <button type="submit" className="welcome-primary" aria-label="チャットを始める"><Furigana>チャットを始める</Furigana></button>
              <p className="welcome-note" id="welcome-note"><Furigana>名前はこのブラウザーに保存されます。</Furigana></p>
              {starting && profiles.length > 1 && <button type="button" className="welcome-add" onClick={() => setShowForm(false)}>
                <Furigana>登録済みの名前を選ぶ</Furigana>
              </button>}
            </form>
          ) : (
            <>
              <ul className="welcome-profiles">
                {profiles.map(({ id, name }) => <li key={id}>
                  <button type="button" onClick={() => onChoose(id)}>
                    <strong>{name}</strong>
                    <span><Furigana>{id === activeId ? '続ける' : '切り替える'}</Furigana></span>
                  </button>
                </li>)}
              </ul>
              <button type="button" className="welcome-add" onClick={() => { setDraft(''); setShowForm(true); }}><Furigana>別の名前を追加</Furigana></button>
            </>
          )}
        </div>
      </div>
    </main>
  </FuriganaEnabled.Provider>;
}

export default function ProfileApp() {
  const [state, setState] = useState(loadProfiles);
  const [choosing, setChoosing] = useState(false);
  const [departure, setDeparture] = useState(null);
  const shared = isSharedLink();
  const [entered, setEntered] = useState(() => shared);
  const active = state.profiles.find(({ id }) => id === state.activeId);
  const showScreen = choosing || !entered;
  const chat = useRef(null);
  const focusChatOnEntry = useRef(false);

  useEffect(() => {
    if (!departure) return;
    const fallback = window.setTimeout(() => setDeparture(null), CHAT_ENTRANCE_MS + 120);
    return () => window.clearTimeout(fallback);
  }, [departure]);

  useEffect(() => {
    if (departure || showScreen || !focusChatOnEntry.current) return;
    focusChatOnEntry.current = false;
    const target = chat.current?.querySelector('#iemichi-name, .quest-page-heading h1');
    target?.focus({ preventScroll: true });
  }, [departure, showScreen]);

  function enter(profiles, activeId) {
    if (departure) return;
    if (active && active.id !== activeId && shared) window.history.replaceState(null, '', window.location.pathname);
    if ((!entered || active?.id !== activeId) && allowsMotion()) {
      setDeparture({ ...state, starting: !entered });
    }
    focusChatOnEntry.current = true;
    const next = { profiles, activeId };
    saveProfiles(next);
    setState(next);
    setChoosing(false);
    setEntered(true);
  }

  function addProfile(name) {
    const id = state.profiles.length ? newProfileId() : firstProfileId;
    enter([...state.profiles, { id, name }], id);
  }

  const screenState = departure ?? state;
  return <div style={{ '--chat-entrance-time': `${CHAT_ENTRANCE_MS}ms` }}>
    {entered && (active || shared) && <div ref={chat} hidden={showScreen} inert={Boolean(departure)}
      className={departure ? 'profile-chat--arriving' : undefined}>
      <App key={active?.id} profile={active} choosing={choosing} onChooseProfile={() => setChoosing(true)} onCloseProfiles={() => setChoosing(false)} />
    </div>}
    {(showScreen || departure) && <ProfileScreen profiles={screenState.profiles} activeId={screenState.activeId}
      starting={departure?.starting ?? !entered} departing={Boolean(departure)} onDepartureEnd={() => setDeparture(null)}
      onChoose={(id) => enter(state.profiles, id)} onCreate={addProfile} onBack={() => setChoosing(false)} />}
  </div>;
}
