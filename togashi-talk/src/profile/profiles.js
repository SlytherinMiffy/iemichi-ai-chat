const profilesKey = 'togashi-profiles';
export const firstProfileId = 'original';

export function readStored(key, fallback, scope = 'localStorage') {
  try {
    return JSON.parse(window[scope].getItem(key)) ?? fallback;
  } catch {
    return fallback;
  }
}

export function writeStored(key, value, scope = 'localStorage') {
  try {
    window[scope].setItem(key, JSON.stringify(value));
  } catch {
    // ブラウザーに保存できない設定でも、いまの会話は続けられる。
  }
}

export function profileKey(key, id) {
  return !id || id === firstProfileId ? key : `${key}:${id}`;
}

export function normalizeName(value) {
  if (typeof value !== 'string') return '';
  const name = value.trim();
  return name && Array.from(name).length <= 20 && !/\p{C}/u.test(name) ? name : '';
}

export function loadProfiles() {
  const saved = readStored(profilesKey, null);
  const profiles = Array.isArray(saved?.profiles) ? saved.profiles.filter((profile) => (
    profile && (profile.id === firstProfileId || /^[a-f0-9]{32}$/.test(profile.id)) && normalizeName(profile.name)
  )) : [];
  return { profiles, activeId: profiles.find(({ id }) => id === saved?.activeId)?.id ?? profiles[0]?.id ?? null };
}

export function saveProfiles(state) {
  writeStored(profilesKey, state);
}

export function newProfileId() {
  return Array.from(window.crypto.getRandomValues(new Uint8Array(16)), (byte) => byte.toString(16).padStart(2, '0')).join('');
}
