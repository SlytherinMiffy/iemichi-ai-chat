// 会話を共有するためのURL。会話は # より後ろに入れるので、サーバーには送られない。
const PREFIX = '#share=';

export const isSharedLink = () => window.location.hash.startsWith(PREFIX);

export function shareUrl(messages, bondExp) {
  const { origin, pathname } = window.location;
  return `${origin}${pathname}${PREFIX}${btoa(encodeURIComponent(JSON.stringify({ messages, bondExp })))}`;
}

// 開いたURLに入っている会話。ほかの人が作ったものなので、画面に出す項目だけを取り出す。
export function sharedConversation() {
  if (!isSharedLink()) return null;
  try {
    const { messages, bondExp } = JSON.parse(decodeURIComponent(atob(window.location.hash.slice(PREFIX.length))));
    return {
      messages: messages.map(({ sender, author, text, time }, id) => ({
        id, sender: sender === 'user' ? 'user' : 'lord', author, text: String(text ?? ''), time: String(time ?? '')
      })),
      bondExp: typeof bondExp === 'number' ? bondExp : 0
    };
  } catch (error) {
    console.warn('共有URLを読み取れませんでした。', error);
    return null;
  }
}
