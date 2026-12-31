import React, { useCallback, useRef, useState } from 'react';
import './App.css';
import SiteHeader from './SiteHeader';
import AboutDialog from './chat/AboutDialog';
import ChatScreen from './chat/ChatScreen';
import ShareDialog from './chat/ShareDialog';
import { ConfirmDialog } from './shared/Dialog';
import VoiceDialog from './chat/VoiceDialog';
import { standingImage, useAvatar } from './chat/avatars/AvatarView';
import { useScene } from './chat/scenes';
import useChatVoice, { canSpeak } from './chat/useChatVoice';
import useConversation from './chat/useConversation';
import { normalizeName } from './profile/profiles';
import QuestEntrance from './quest/QuestEntrance';
import TogashiQuest from './quest/TogashiQuest';
import { FuriganaEnabled, useFuriganaSetting } from './shared/Furigana';
import useBackButton from './shared/useBackButton';
import { prefersReducedMotion, useCompactLayout, useVisibleHeight } from './shared/viewport';
import useStudyScope from './verification/useStudyScope';

// choosing は、上に名前を選ぶ画面が出ているかどうか。
export default function App({ profile, choosing = false, onChooseProfile, onCloseProfiles } = {}) {
  const viewport = useRef(null);
  useVisibleHeight(viewport);
  const compact = useCompactLayout();
  const [furigana, toggleFurigana] = useFuriganaSetting();
  const [avatar, selectAvatar] = useAvatar();
  const [scene, setScene] = useScene();
  const [mode, setMode] = useState('chat'); // chat または quest
  const [entrance, setEntrance] = useState(null); // クエストの扉が閉じる cover と、開く reveal
  const [game, setGame] = useState('menu'); // 富樫クエストで開いている画面
  const [dialog, setDialog] = useState(null); // restart・share・voice・about
  const [leaving, setLeaving] = useState(null); // 対戦の途中で押した操作（next）。対戦をやめたあとに行う。
  const [historyChoice, setHistoryChoice] = useState(null);
  const chatting = mode === 'chat';
  const locked = Boolean(entrance);

  const sourceStudy = new URLSearchParams(window.location.search).has('source-study');
  const study = useStudyScope(sourceStudy);
  const playback = useChatVoice();
  const chatShown = useRef(true);
  chatShown.current = chatting && !entrance;
  const conversation = useConversation({
    profile,
    sourceStudy,
    onSend: () => { playback.stop(); if (!sourceStudy) playback.unlock(); },
    // 声が流れ始めるのに合わせて文章を出す。資料限定の検証は、条件を変えないように自動では流さない。
    onReply: (reply) => !sourceStudy && chatShown.current && canSpeak(reply) ? playback.speak(reply) : null
  });
  const historyShown = historyChoice ?? (conversation.shared || !compact);

  const authorOf = (message) => conversation.shared ? normalizeName(message.author) || 'あなた' : profile?.name ?? 'あなた';

  // 途中でやめると消える対戦の最中なら、確かめてから移る。すぐに移ったときは true を返す。
  const playing = useRef(false);
  const setPlaying = useCallback((value) => { playing.current = value; }, []);
  function leaveGame(next) {
    // 閉じたばかりの小窓が片付く前でも、key を変えて新しく開く。
    if (playing.current) setLeaving({ next, key: Date.now() });
    else next();
    return !playing.current;
  }

  const openChat = () => { if (!entrance) leaveGame(() => setMode('chat')); };
  const openGame = (name) => leaveGame(() => setGame(name));
  function openQuest() {
    if (entrance) return;
    if (!chatting) {
      openGame('menu');
      return;
    }
    setGame('menu');
    playback.stop();
    if (prefersReducedMotion()) setMode('quest');
    else setEntrance('cover');
  }

  // 深さは、対話が0、クエストの一覧が1、その先が2。名前を選ぶ画面と、ここで開く小窓は、開いた画面より一つ深い。
  const depth = chatting ? 0 : game === 'menu' ? 1 : 2;
  useBackButton(choosing || dialog ? depth + 1 : depth, (target) => {
    if (choosing) {
      onCloseProfiles();
      return true;
    }
    const shown = document.querySelector('dialog[open]');
    if (shown) {
      shown.close();
      return Boolean(dialog);
    }
    return !entrance && leaveGame(() => target === 0 ? setMode('chat') : setGame('menu'));
  });

  const advanceEntrance = useCallback(() => {
    if (entrance === 'cover') {
      setMode('quest');
      setEntrance('reveal');
    } else {
      setEntrance(null);
    }
  }, [entrance]);

  function startOver() {
    playback.stop();
    conversation.reset();
  }

  const closeDialog = () => setDialog(null);

  return <FuriganaEnabled.Provider value={furigana}>
    <div ref={viewport} className={`app-viewport ${chatting ? 'talk-viewport' : 'quest-viewport'}`}>
      <SiteHeader mode={mode} locked={locked} onChat={openChat} onQuest={openQuest}
        furigana={furigana} onToggleFurigana={toggleFurigana}
        profile={profile} onChooseProfile={onChooseProfile && (() => leaveGame(() => { playback.stop(); setGame('menu'); onChooseProfile(); }))}
        conversation={conversation} playback={playback} sourceStudy={sourceStudy} scene={scene} onScene={setScene}
        onOpen={(name) => { if (name === 'voice') playback.stop(); setDialog(name); }} />

      {chatting ? (
        <ChatScreen conversation={conversation} playback={playback} playerName={profile?.name} authorOf={authorOf} study={study}
          scene={scene} avatar={avatar} onSelectAvatar={selectAvatar} compact={compact}
          historyShown={historyShown} onToggleHistory={() => setHistoryChoice(!historyShown)} onReset={startOver} inert={locked} />
      ) : (
        <TogashiQuest inert={locked} covered={Boolean(leaving)} gameMode={game} onSelectGame={openGame} onPlaying={setPlaying} profile={profile} portrait={standingImage(avatar)}
          onBond={conversation.gainBond} onReport={(report) => { openChat(); conversation.ask(report); }} />
      )}

      {entrance && <QuestEntrance phase={entrance} onPhaseEnd={advanceEntrance} />}
      {dialog === 'restart' && (
        <ConfirmDialog title="新しい会話を始めますか？" action="新しい会話を始める" onConfirm={startOver} onClose={closeDialog}>
          いまの会話と親愛度が消えます。残したいときは、先に「会話を共有」で文章をコピーしてください。
        </ConfirmDialog>
      )}
      {leaving && (
        <ConfirmDialog key={leaving.key} title="対戦をやめますか？" action="対戦をやめる" keep="対戦を続ける" onConfirm={() => { setPlaying(false); leaving.next(); }} onClose={() => setLeaving(null)}>
          ここまでの対戦は残りません。
        </ConfirmDialog>
      )}
      {dialog === 'share' && <ShareDialog messages={conversation.messages} bondExp={conversation.bondExp} authorOf={authorOf} onClose={closeDialog} />}
      {dialog === 'voice' && <VoiceDialog playback={playback} onClose={() => { playback.stop(); closeDialog(); }} />}
      {dialog === 'about' && <AboutDialog onClose={closeDialog} />}
    </div>
  </FuriganaEnabled.Provider>;
}
