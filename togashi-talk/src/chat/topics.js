// 質問の例。本物の家通に3回ずつ聞いて、答えが登録した資料と合うことを確かめたものだけを載せる。
// 検証④の3問（docs/verification/source-scope.json）の答えをそのまま聞く質問は入れない。
// about は、その質問につながる話題の言葉。asked は、言い方がちがっても、もう聞いたとみなす言葉。最初の3つは、会話を始めたときに出す。
const TOPICS = [
  { question: '家通ってどんな人？', about: /武士|力持ち|きみは|君は/, asked: /(?:家通|君|あなた)(?:さん)?(?:って|は)(?:どんな|誰|だれ|何者)|自己紹介/ },
  { question: '白狐の言い伝えを聞かせて', about: /狐|[きぎ]つね|稲荷|言い伝え|神社/, asked: /(?:狐|[きぎ]つね)の(?:言い伝え|伝説|物語|話)/ },
  { question: '富樫館跡から何が見つかった？', about: /館|堀|発掘|土器|鏡/, asked: /見つか|出てき/ },
  { question: '子ぎつねを何匹助けたの？', about: /狐|[きぎ]つね|稲荷|京都/, asked: /何匹/ },
  { question: '赤ままって何？', about: /小豆|赤飯|狐|[きぎ]つね|稲荷/, asked: /赤まま/ },
  { question: '子ぎつねのお礼に何を供えたの？', about: /狐|[きぎ]つね|稲荷|夢|神社/, asked: /供え/ },
  { question: '家通はどうして京都へ行ったの？', about: /京都|狐|[きぎ]つね|天皇/, asked: /京都/ },
  { question: '家通は一日にどれくらいご飯を食べたの？', about: /食べ|ご飯|ごはん|米|升|力持ち|体が大き/, asked: /ご飯|ごはん|何升|たくさん食べ|どれくらい食べ/ },
  { question: '家通の身長はどれくらいだったの？', about: /力持ち|体が大き|身長|背|ご飯|升/, asked: /身長|背(?:の高さ|は|が)/ },
  { question: '家通が活躍したのはいつごろ？', about: /平安|時代|武士|昔/, asked: /いつ(?:ごろ|頃|の人|の時代)|何時代/ },
  { question: '家通のおじいさんはどんな人？', about: /おじい|祖父|家国|先祖|孫|家族/, asked: /おじい|祖父|家国/ },
  { question: '富樫家の先祖はだれ？', about: /富樫家|富樫氏|家国|先祖/, asked: /先祖|祖先/ },
  { question: '富樫の館はどこにあったの？', about: /館|堀|野々市|家国/, asked: /館.*どこ|どこ.*館/ },
  { question: '布市神社ってどんな神社？', about: /神社|稲荷|野々市|住吉/, asked: /布市神社/ },
  { question: '富樫政親ってどんな人？', about: /政親|一揆|高尾城|守護|加賀/, asked: /政親/ },
  { question: '一向一揆って何？', about: /政親|一揆|高尾城|守護/, asked: /一揆/ }
];
const MORE = 'もっとくわしく教えて';
const SHOWN = 3;
const RELATED = 2; // いまの話を深める質問は2つまで。残りは、ほかの話題へ広げる。

const first = TOPICS.slice(0, SHOWN).map(({ question }) => question);

function pick(talk, asked, offers) {
  const times = question => offers.filter(offer => offer === question).length;
  const open = TOPICS.filter(topic => !asked.some(text => topic.question === text || topic.asked.test(text)))
    .sort((a, b) => times(a.question) - times(b.question)); // 選ばれなかった質問は、あとに回す。
  const near = open.filter(({ about }) => about.test(talk));
  const far = open.filter(({ about }) => !about.test(talk));
  return [...near.slice(0, RELATED), ...far, ...near.slice(RELATED)].map(({ question }) => question);
}

// 会話の最後の返事に続けて聞ける質問。会話だけから決まるので、画面を開き直しても変わらない。
export function suggestionsFor(messages) {
  const asked = [];
  const offers = [...first];
  let latest = first;
  let question = '';
  for (const { sender, text, rag } of messages) {
    if (sender === 'user') {
      question = text;
      asked.push(text);
    } else if (rag) {
      const looked = ['web', 'knowledge'].includes(rag.output.answer_kind);
      latest = [...(looked && question !== MORE ? [MORE] : []), ...pick(`${question}\n${text}`, asked, offers)].slice(0, SHOWN);
      offers.push(...latest);
    }
  }
  return latest;
}
