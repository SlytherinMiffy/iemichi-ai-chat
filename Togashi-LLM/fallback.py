"""生成した回答を資料で裏付けられない時でも、作り話をせずに必ず応答するための代替回答。

代替回答はAIに文章を書かせない。登録資料の文をそのまま引用し、
「資料からは確かめられなかった」ことを先に伝えてから、関係する記述を見せる。
引用は quoted_answer で原文と一致するか確かめるため、存在しない内容は表示されない。
"""

import re
import unicodedata

from conversation import FIRST_NAMES, PEOPLE, people_in
from evidence import MAX_ANSWER, about_the_branch, asks_about_our_family, quoted_answer, usable_passages
from knowledge_store import tokens
from timeline import ABOUT_NOW, ASKS_NOW, OUR_FAMILY


# 生成した回答を照合できなかった時（資料はあるが、まとめた文を確かめられない）
UNVERIFIED_LEAD = "うまく僕の言葉にすると間違えそうだから、昔の記録をそのまま読むね。"
# 気持ち・感想を聞かれた時
FEELING_LEAD = "そのときの僕の気持ちまでは、記録に残っていないんだ。でも、そのときのことはこう伝わっているよ。"
ASKS_FEELING = re.compile(r"どう思|気持ち|感じ|うれしかった|嬉しかった|こわかった|怖かった|悲しかった|楽しかった|好きだった|嫌いだった|きらいだった")
# 資料に直接の答えがなかった時
RELATED_LEAD = "うーん、そのことは記録ではっきりとは分からないんだ。でも、関係がありそうな話なら残っているよ。"
# 質問の人物について、関係する記述も見つからなかった時
TOPIC_LEAD = "うーん、そのことは記録に残っていないんだ。{name}のことなら、こんな話が伝わっているよ。"
UNREVIEWED_NOTE = "本の文字を機械で読み取った文だから、読みまちがいがあるかもしれないよ。下の資料も見てみてくれよ。"

_REQUEST_WORDS = re.compile(
    r"教えて(?:ください|下さい)?|説明して(?:ください|下さい)?|どのような|どのように|どんな|どういう|について|に関して|"
    r"ありますか|でしょうか|ですか|ましたか|ますか|ください|知りたい|なの|って|何|なに|いつ|どこ|だれ|誰|なぜ|どうして")
_SENTENCE = re.compile(r"[^。！？\n]+[。！？]?")
# 市のPDFは、文の途中でも1行ごとに改行されている。18字以上の行が文の終わりでないときは、次の行へつなげて読む。
_WRAPPED = re.compile(r"(?<=[^\n]{17}[^\n。！？」』】）)])\n(?=[ぁ-んァ-ヶー一-龯々、。])")
_READABLE = re.compile(r"[぀-ヿ一-鿿々〆ー]")
_COMMON_WORDS = re.compile("|".join((r"[富冨]樫(?:氏|家)?", "とがし", "野々市", "ののいち", "いえみち", "加賀", *FIRST_NAMES)))


def _core_terms(question):
    """人名や「富樫氏」など、どの資料にも出る語を除いた、質問の中身を表す語。"""
    text = _REQUEST_WORDS.sub(" ", unicodedata.normalize("NFKC", question))
    # 「今日」「何」など、どの文にもある語だけで関係があるとみなさない。
    vague = set(tokens("今日 最近 気持ち 本当 一番 好き 嫌い 行った 行って 行く 来た した とき 時 思った "
                       "うれしかった 嬉しかった 楽しかった 悲しかった 怖かった こわかった"))
    return {w for w in tokens(_COMMON_WORDS.sub(" ", text))
            if not re.fullmatch(r"[\u3040-\u309f]+", w) and w not in vague}


def _question_terms(question):
    text = unicodedata.normalize("NFKC", question)
    text = re.sub(r"(?:[富冨]樫|とがし)?(?:家通|いえみち)", "家通", text)
    text = _REQUEST_WORDS.sub(" ", text)
    words = set(tokens(text))
    if "富樫" in text or "冨樫" in text:
        words |= set(tokens(text.replace("富樫", "冨樫"))) | set(tokens(text.replace("冨樫", "富樫")))
    # ひらがなだけの組（助詞や語尾）は手がかりにしない。
    return {w for w in words if not re.fullmatch(r"[぀-ゟ]+", w)}


def _readable(sentence):
    """OCRの崩れた文を引用しない。日本語の文字が大半で、記号の連続がない文だけを使う。"""
    body = re.sub(r"\s+", "", sentence)
    if not 12 <= len(body) <= 150:
        return False
    if len(_READABLE.findall(body)) / len(body) < 0.75:
        return False
    return not re.search(r"[^\w぀-ヿ一-鿿、。・「」『』（）()〔〕ー々〆！？]{3,}", body)


def _sentences(record):
    text = record.get("text", "")
    for match in _SENTENCE.finditer(_WRAPPED.sub("", text) if record.get("pdf_page") else text):
        sentence = match.group(0).strip()
        if sentence and _readable(sentence):
            yield sentence


def _score(sentence, terms):
    found = set(tokens(sentence)) & terms
    return sum(2 if len(w) == 3 else 1 for w in found)


def _build(lead, picks, records):
    lines = [lead]
    for number, (_, sentence) in enumerate(picks):
        lines.append(f"{'別の記録' if number else '記録'}には「{sentence}」って書いてあるんだ。")
    if any(record.get("reviewed") is False for record, _ in picks):
        lines.append(UNREVIEWED_NOTE)
    answer = "\n".join(lines)
    return quoted_answer(answer, picks, records) if len(answer) <= MAX_ANSWER else None


def excerpt_answer(question, candidates, lead=RELATED_LEAD, limit=2, minimum=4, coverage=0.3):
    """質問の言葉を多く含む資料の文を、原文のまま最大limit件引用する。見つからなければNone。"""
    terms = _question_terms(question)
    core = _core_terms(question)
    if not terms or not core:
        return None
    core_weight = _score("".join(core), core) or 1
    names = [name for name in FIRST_NAMES if name in terms or any(name in t for t in terms) or name in question]
    about_family, asks_now = asks_about_our_family(question), ASKS_NOW.search(question)
    scored = []
    for rank, record in enumerate(candidates[:20]):
        if about_family and about_the_branch(record["text"]):
            continue
        for sentence in _sentences(record):
            if names and not any(name in sentence or name in record.get("title", "") for name in names):
                continue
            if about_family and not (OUR_FAMILY.search(sentence) and usable_passages(question, record["text"], [sentence])):
                continue  # 富樫家のことを聞かれたのに、別の家や将軍、神社の宝物の話を見せない。
            if asks_now and not ABOUT_NOW.search(sentence):
                continue  # 「子孫は今もいるの？」と聞かれたのに、鎌倉時代の子孫の話を見せない。
            score = _score(sentence, terms)
            # 質問の中身（人名などを除いた部分）の3割以上を含む文だけを使う。
            if score < minimum or _score(sentence, core) / core_weight < coverage:
                continue
            # 照合済みの資料・Web資料を先に、検索順位が高いものを先に使う。
            trust = 1.0 if record.get("reviewed") is not False else 0.8
            scored.append((score * trust - rank * 0.05, record, sentence))
    scored.sort(key=lambda item: -item[0])
    picks, used = [], set()
    for _, record, sentence in scored:
        if record["id"] in used:
            continue
        picks.append((record, sentence))
        used.add(record["id"])
        if len(picks) == limit:
            break
    if not picks:
        return None
    if ASKS_FEELING.search(question) and lead in (UNVERIFIED_LEAD, RELATED_LEAD):
        lead = FEELING_LEAD
    output = _build(lead, picks, candidates)
    if output:
        output["answer_kind"] = "excerpt_unverified" if lead == UNVERIFIED_LEAD else "excerpt_related"
    return output


def topic_answer(question, find_records):
    """関係する文もない時、質問に出てくる人物の紹介文を一つ引用する。find_records(name)で候補を得る。"""
    for person in people_in(question):
        name = PEOPLE[person][0]
        # 関係のない逸話を出さないよう、人物紹介の資料だけを使う。
        records = [r for r in find_records(name) if "人物紹介" in r.get("kind", "")]
        for record in sorted(records, key=lambda r: r.get("reviewed") is False):
            sentence = next((s for s in _sentences(record) if person in s or name in s), None)
            if sentence:
                label = "僕" if person == "富樫家通" else person
                output = _build(TOPIC_LEAD.format(name=label), [(record, sentence)], records)
                if output:
                    output["answer_kind"] = "topic_hint"
                    return output
    return None
