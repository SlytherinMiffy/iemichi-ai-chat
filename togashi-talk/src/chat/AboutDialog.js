import Dialog from '../shared/Dialog';
import Furigana from '../shared/Furigana';

const NOTES = [
  ['家通はAIです', '900年ほど前に野々市にいた富樫家通になりきって、AIが話しています。返事はまちがうこともあります。大事なことは、本や資料、まわりの大人にも確かめてください。'],
  ['富樫家や野々市のこと', '登録した本やWeb資料を探して答えます。どの資料を使ったかは、返事の下の「調べた本や資料を見る」で確かめられます。'],
  ['そのほかのこと', 'ネットで見つけたページをもとに答えます。計算やしりとりのように調べなくてよいものはAIの知識で、天気は外部の天気情報で答えます。'],
  ['書いた質問の扱い', '質問は、返事を作るAI（Sarashina）に送ります。ネットで調べるときは、質問から作った検索の言葉も検索サービスに送ります。名前や住所、電話番号など、自分やまわりの人のことは書かないでください。会話はこのタブに残り、タブを閉じると消えます。']
];

export default function AboutDialog({ onClose }) {
  return (
    <Dialog title="家通の返事について" onClose={onClose}>
      {NOTES.map(([title, text]) => (
        <section key={title}>
          <h3><Furigana>{title}</Furigana></h3>
          <p><Furigana>{text}</Furigana></p>
        </section>
      ))}
    </Dialog>
  );
}
