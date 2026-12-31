// 富樫クエストの三つのゲーム。選択画面・遊び方・ランキングで、同じ名前と順番を使う。
// lines は、幅の狭い所で名前を2行に分けるときの切れ目。
export const GAMES = [
  { id: 'kaga', name: '加賀の陣', lines: ['加賀の陣'], type: '3Dアクション', description: '大太刀と和弓で、三度の襲撃をしのぐ。' },
  { id: 'tactics', name: '知略タクティクス', lines: ['知略', 'タクティクス'], type: '戦略カード', description: '騎馬・槍・弓を選んで、家通と知恵くらべ。' },
  { id: 'slash', name: '刹那の居合勝負', lines: ['刹那の', '居合勝負'], type: '反応速度', description: '合図を見きわめ、反応の速さを競う。' }
];
export const gameName = (id) => GAMES.find((game) => game.id === id).name;
