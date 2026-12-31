// 親愛度。質問・挨拶・ゲームで増える。from はそのレベルになる数。
const LEVELS = [
  { title: '初対面', from: 0 },
  { title: '親しい知己', from: 30 },
  { title: '気安い間柄', from: 80 },
  { title: '信頼の芽生え', from: 160 },
  { title: '心強い戦友', from: 280 },
  { title: '背中を預ける友', from: 450 },
  { title: '義兄弟の契り', from: 700 },
  { title: '無二の理解者', from: 1050 },
  { title: '宿命の盟友', from: 1500 },
  { title: '永遠の絆（極）', from: 2100 }
];
const MOST = 3000;

export const addBond = (total, gain) => Math.min(total + gain, MOST);

// gained と needed は、次のレベルまでの進み具合。
export function bondLevel(total) {
  const level = LEVELS.filter(({ from }) => from <= total).length || 1;
  const { title, from } = LEVELS[level - 1];
  return { level, title, gained: Math.max(total - from, 0), needed: (LEVELS[level]?.from ?? MOST) - from };
}
