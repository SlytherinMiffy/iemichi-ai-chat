"""回答の数量を引用と照合する。数量以外の意味の正しさを保証するものではない。"""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import re
import unicodedata

from evidence_transport import sentences

NUMBER = r"(?:[0-9]+(?:[.・][0-9]+)?|[〇零一二三四五六七八九十百千万]+(?:[.・点][〇零一二三四五六七八九]+)?)"
UNIT = r"(?:センチメートル|ミリメートル|キロメートル|メートル|キログラム|グラム|リットル|センチ|ミリ|cm|mm|km|kg|ml|mL|m|g|L|l|ℓ|升|合|尺|寸|倍|歳|才|年|月|日|人|匹|頭|個)"
PATTERN = re.compile(rf"(?P<approx>約|およそ|ほぼ)?(?P<value>{NUMBER})(?:(?:〜|～|~|から|－|–|—|-)(?P<last>{NUMBER}))?"
                     rf"(?P<unit>{UNIT})(?P<tail>以上|以下|未満|超|前後|程度|ほど|位|くらい|ぐらい|頃|か)?")
# 単位と倍率をそろえてから比べる。
SCALES = {
    "cm": ("m", "0.01"), "センチメートル": ("m", "0.01"), "センチ": ("m", "0.01"),
    "mm": ("m", "0.001"), "ミリメートル": ("m", "0.001"), "ミリ": ("m", "0.001"),
    "km": ("m", "1000"), "キロメートル": ("m", "1000"), "メートル": ("m", "1"),
    "キログラム": ("g", "1000"), "kg": ("g", "1000"), "グラム": ("g", "1"),
    "リットル": ("L", "1"), "l": ("L", "1"), "ℓ": ("L", "1"), "ml": ("L", "0.001"), "mL": ("L", "0.001"),
    "合": ("升", "0.1"), "才": ("歳", "1"),
}
ATTRIBUTES = re.compile(r"下幅|上幅|深さ|身長|直径|半径|高さ|長さ|年齢|誕生日|幅")
DIGITS = {c: i for i, c in enumerate("〇一二三四五六七八九")}
DIGITS["零"] = 0


def number(text):
    text = text.replace("・", ".").replace("点", ".")
    if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", text):
        return Decimal(text)
    if "." in text:
        whole, fraction = text.split(".", 1)
        return number(whole) + Decimal("0." + "".join(str(DIGITS[c]) for c in fraction))
    if not any(c in text for c in "十百千万"):
        return Decimal("".join(str(DIGITS[c]) for c in text))
    total, section, value = 0, 0, 0
    for c in text:
        if c in DIGITS:
            value = DIGITS[c]
        elif c == "万":
            total += (section + value or 1) * 10000
            section, value = 0, 0
        else:
            section += (value or 1) * {"十": 10, "百": 100, "千": 1000}[c]
            value = 0
    return Decimal(total + section + value)


def normalized(text):
    text = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).replace("毎日", "1日")
    # 市の資料は「長享2年（1488）」と書く。かっこの中も年として読む。
    text = re.sub(r"(年\([0-9〇一二三四五六七八九]{3,4})(?=\))", r"\1年", text)
    # 一升五合は一つの量。単独の一升と誤認しない。
    return re.sub("(" + NUMBER + ")升(" + NUMBER + ")合", lambda m: str(number(m[1]) + number(m[2]) / 10) + "升", text)


@dataclass(frozen=True)
class Quantity:
    low: Decimal
    high: Decimal | None
    unit: str
    approximate: bool
    comparison: str
    attribute: str
    label: str


def quantities(text, question=""):
    text = normalized(text)
    result = []
    question_attributes = list(dict.fromkeys(ATTRIBUTES.findall(normalized(question))))
    for sentence in sentences(text):
        for match in PATTERN.finditer(sentence):
            try:
                low = number(match["value"])
                high = number(match["last"]) if match["last"] else None
            except (KeyError, ValueError, InvalidOperation):
                continue
            unit, scale = SCALES.get(match["unit"], (match["unit"], "1"))
            low *= Decimal(scale)
            if high is not None:
                high *= Decimal(scale)
            # 質問に複数の話題がある場合も、単位に合う属性だけを引き継ぐ。
            # 「一日に」は暦の日付ではなく、量を数える期間を表す。
            if unit == "m" or unit in ("尺", "寸"):
                valid = set(("下幅", "上幅", "深さ", "身長", "直径", "半径", "高さ", "長さ", "幅"))
            elif unit == "歳":
                valid = {"年齢"}
            elif unit in ("年", "月", "日") and not (
                unit == "日"
                and low == 1
                and "月" not in sentence[: match.start()]
                and sentence[match.end() :].startswith(("に", "で", "あたり", "当たり"))
            ):
                valid = {"誕生日"}
            else:
                valid = set()
            local_attrs = [a for a in ATTRIBUTES.findall(sentence[: match.start()]) if a in valid]
            inferred = [a for a in question_attributes if a in valid]
            attribute = local_attrs[-1] if local_attrs else inferred[0] if len(inferred) == 1 else ""
            tail = match["tail"] or ""
            result.append(
                Quantity(
                    low,
                    high,
                    unit,
                    bool(match["approx"]) or tail in ("前後", "程度", "ほど", "位", "くらい", "ぐらい", "頃", "か"),
                    tail if tail in ("以上", "以下", "未満", "超") else "",
                    attribute,
                    match[0],
                )
            )
    return result


def supports(claim, quote):
    for candidate in quantities(quote):
        if (candidate.low, candidate.high, candidate.unit) != (claim.low, claim.high, claim.unit):
            continue
        if candidate.comparison != claim.comparison:
            continue
        if candidate.approximate and not claim.approximate:
            continue
        if claim.attribute and candidate.attribute != claim.attribute:
            continue
        return True
    return False


def paragraphs_with_sources(answer, sources):
    """書籍ごとの説明では、別の本の数字や留保を借りない。"""
    known = {s["title"] for s in sources}
    active = known
    for paragraph in answer.splitlines():
        prefix = re.match(r"^((?:『[^』]+』)(?:・『[^』]+』)*)では", paragraph)
        if prefix:
            titles = set(re.findall(r"『([^』]+)』", prefix[1]))
            if titles and titles <= known:
                active = titles
        yield paragraph, [s for s in sources if s["title"] in active]


def repair_numeric_quotes(question, output, records):
    """同じ引用済み資料の明示的な数量だけ補う。見つからない主張は再校閲へ返す。"""
    if output["status"] != "answered":
        return output, []
    from copy import deepcopy

    result = deepcopy(output)
    by_id = {r["id"]: r for r in records}
    problems = []
    for answer_text, scoped in paragraphs_with_sources(result["answer"], result["sources"]):
        for title in {s["title"] for s in result["sources"]}:
            answer_text = answer_text.replace("『" + title + "』", "")
        for claim in quantities(answer_text, question):
            if any(supports(claim, q) for s in scoped for q in s.get("quotes", [s["quote"]])):
                continue
            # 他の資料から数字だけを借りない。引用済みの同じ本の対応する属性の文に限る。
            found = None
            for source in scoped:
                record = by_id.get(source["id"])
                if not record:
                    continue
                for quote in sentences(record["text"]):
                    if supports(claim, quote):
                        found = (source, quote)
                        break
                if found:
                    break
            if found:
                source, quote = found
                source["quotes"] = list(dict.fromkeys([quote, *source.get("quotes", [source["quote"]])]))
                source["quote"] = source["quotes"][0]
            else:
                problems.append(claim.label + ("（" + claim.attribute + "）" if claim.attribute else ""))
    return result, list(dict.fromkeys(problems))


def retain_supported_prefixes(question, output, records):
    """各段落で、数量の裏付けが切れる前までを残す。失われる留保は原引用から戻す。"""
    from copy import deepcopy
    from evidence_transport import retain_qualifications

    result = deepcopy(output)
    paragraphs = []
    removed = 0
    for paragraph, scoped in paragraphs_with_sources(result["answer"], result["sources"]):
        kept = []
        pieces = sentences(paragraph)
        for index, piece in enumerate(pieces):
            candidate = {**result, "answer": piece, "sources": scoped}
            candidate, problems = repair_numeric_quotes(question, candidate, records)
            if problems:
                # 後続の「だから」などが、削除した説明を前提にしないようにする。
                removed += len(pieces) - index
                break
            replacements = {s["id"]: s for s in candidate["sources"]}
            result["sources"] = [replacements.get(s["id"], s) for s in result["sources"]]
            kept.append(piece)
        if kept:
            quotes = [q for s in scoped for q in s.get("quotes", [s["quote"]])]
            paragraphs.append(retain_qualifications("".join(kept), quotes))
    if not paragraphs:
        return None
    answer = "\n".join(paragraphs)
    result["answer"] = answer
    if len(result["answer"]) > 600:
        return None
    result, problems = repair_numeric_quotes(question, result, records)
    if problems:
        return None
    result["numeric_sentences_removed"] = removed
    return result


_ANY_NUMBER = re.compile(
    r"[0-9]+(?:[.・][0-9]+)?|[〇一二三四五六七八九十百千]+(?=[升合尺匹人年日月回食代キセリメつ頭倍])"
)


def _numbers(text):
    text = unicodedata.normalize("NFKC", text)
    found = set()
    for value in _ANY_NUMBER.findall(text):
        digits = value.translate(str.maketrans("〇一二三四五六七八九", "0123456789"))
        if "十" in digits and not re.search("[百千]", digits):
            left, _, right = digits.partition("十")
            digits = str(int(left or 1) * 10 + int(right or 0))
        found.add(digits)
    return found


def new_numbers(reply, facts):
    """事実にない数字。「一つ」のような数え方の「1」は数えない。"""
    return _numbers(reply) - _numbers("\n".join(facts)) - {"1"}
