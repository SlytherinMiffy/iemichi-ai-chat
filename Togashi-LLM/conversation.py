"""質問に出てくる人物や話題を見分け、会話の続きを受けるための部品。

直前のやりとりそのものは、app_server.py が起動中のメモリーにだけ置く。
"""
import re
import unicodedata


PEOPLE = {
    "富樫家通": ("家通", "いえみち"),
    "富樫家国": ("家国", "いえくに"),
    "富樫政親": ("政親", "まさちか"),
    "富樫泰高": ("泰高",), "富樫家直": ("家直",), "富樫家経": ("家経",),
    "富樫忠頼": ("忠頼",), "利仁": ("利仁",), "富樫高家": ("高家",),
    "富樫成春": ("成春",), "富樫泰家": ("泰家",), "富樫幸千代": ("幸千代",),
}
FIRST_NAMES = tuple(aliases[0] for aliases in PEOPLE.values())

# この教材の主題は、モデルの振り分け結果にかかわらず資料で確認する。
SOURCE_WORDS = (
    "富樫", "冨樫", "とがし", "家通", "いえみち", "家国", "高家", "野々市", "ののいち",
    "白きつね", "白ぎつね", "白キツネ", "白狐", "稲荷", "一向一揆", "デジタル資料館",
    "高尾城", "額用家", "馬図", "御廟谷", "布市神社", "押野館", "大乗寺",
    # 地元の歴史を一般知識で答えて誤らないよう、資料で確認する。
    "加賀", "守護", "館跡",
)
MAX_TURNS = 4  # モデルに渡す、直近のやりとりの数


def _without_spaces(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))


def people_in(question):
    text = _without_spaces(question)
    return [person for person, aliases in PEOPLE.items() if any(name in text for name in aliases)]


def needs_sources(question):
    text = _without_spaces(question).casefold()
    return any(word.casefold() in text for word in SOURCE_WORDS)


def next_subject(question, current):
    people = people_in(question)
    if people:
        return people[0] if len(people) == 1 else None
    # 人物を指定しない別の資料・場所へ移ったら、以前の人物を持ち込まない。
    return None if needs_sources(question) else current


def resolve_question(question, subject):
    if subject not in PEOPLE or people_in(question):
        return question
    # この教材では人名だけでも対象を絞れる。「富樫」の共通語が人物紹介を押し上げないようにする。
    query = subject.removeprefix("富樫") + "について、" + question
    # 元の質問を切り捨てない。長すぎる場合は呼び出し側が人名付きの入力を案内する。
    return query if len(query) <= 300 else None


def recent(history):
    """直近の会話だけを、短くして渡す。"""
    return [{"相手": turn["question"][:120], "家通": turn["answer"][:200]} for turn in (history or [])[-MAX_TURNS:]]
