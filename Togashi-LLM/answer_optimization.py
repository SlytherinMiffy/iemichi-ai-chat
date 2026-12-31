"""単純な数量質問を、根拠と留保を残して短くする。比較や解説の質問は統合しない。"""

from copy import deepcopy
import re

from evidence_transport import retain_qualifications, sentences
from numeric_evidence import paragraphs_with_sources, quantities, supports, repair_numeric_quotes


def simple_quantity_question(question):
    if re.search(
        r"比較|比べ|違い|異な|それぞれ|各資料|一覧|両方|複数|資料ごと|本ごと|詳しく|なぜ|何故|理由|どうして|と深さ|と上幅|と下幅|と身長|について.*と",
        question,
    ):
        return False
    return bool(
        re.search(
            r"どれくらい|どのくらい|どの程度|どれほど|何(?:メートル|センチ|キロ|升|合|歳|才|年|月|日|人|匹|頭)|下幅|上幅|深さ|身長|米の量",
            question,
        )
    )


def remove_redundant_lead(text, sources):
    text = text.strip()
    for source in sources:
        prefix = "『" + source["title"] + "』では"
        while text.startswith(prefix):
            text = text[len(prefix) :].lstrip("、 \n")
    return re.sub(r"^(?:(?:資料|記録|文献)(?:によると|によれば|では|には)[、,]?\s*)+", "", text)


def compact_quantity_answer(question, output, records):
    if output["status"] != "answered" or not simple_quantity_question(question):
        return output
    sections = []
    signatures = []
    for paragraph, scoped in paragraphs_with_sources(output["answer"], output["sources"]):
        if not paragraph.strip():
            continue
        body = remove_redundant_lead(paragraph, scoped)
        parts = sentences(body)
        claims = quantities(parts[0], question) if parts else []
        if not claims or not scoped:
            return output
        if re.search(r"一日|1日|毎日", question) and re.search(r"米|ご飯|ごはん", question):
            # 茶碗の容量「一度に三升」と、食事量「一日六升」を比較しない。
            daily = []
            for piece in sentences(body):
                match = re.search(r"(?:一日|1日|毎日)[^。！？]{0,40}", piece)
                if match:
                    daily.extend(q for q in quantities(match[0], question) if q.unit == "升")
            if not daily:
                return output
            claims = daily
        signatures.append({(q.low, q.high, q.unit, q.approximate, q.comparison, q.attribute) for q in claims})
        sections.append((body, scoped))
    # 数値や属性が違う資料、補足だけの段落を、同じ説明と決めつけて省かない。
    if not signatures or any(signature != signatures[0] for signature in signatures[1:]):
        return output
    # 上位の資料を先に並べた回答から、一つの根拠で直接答えられる段落を使う。
    for paragraph, scoped in sections:
        if not paragraph.strip() or not scoped:
            continue
        body = remove_redundant_lead(paragraph, scoped)
        parts = sentences(body)
        if not parts or not quantities(parts[0], question):
            continue
        candidate = deepcopy(output)
        candidate["sources"] = deepcopy(scoped)
        first = body.strip()
        quotes = [q for s in scoped for q in s.get("quotes", [s["quote"]])]
        candidate["answer"] = retain_qualifications(first, quotes)
        claims = quantities(candidate["answer"], question)
        trim_quotes = all(re.search(r"大げさ|誇張|断定できない", p) for p in parts[1:])
        for source in candidate["sources"]:
            kept = []
            for quote in source.get("quotes", [source["quote"]]):
                if (
                    not trim_quotes
                    or any(supports(claim, quote) for claim in claims)
                    or re.search(r"大げさ|誇張|断定できない|推定|不明|出土せず|出土していない", quote)
                ):
                    kept.append(quote)
            source["quotes"] = list(dict.fromkeys(kept))
            source["quote"] = kept[0] if kept else ""
        candidate["sources"] = [s for s in candidate["sources"] if s["quotes"]]
        if not candidate["sources"]:
            continue
        candidate, problems = repair_numeric_quotes(question, candidate, records)
        if problems:
            continue
        if any(s.get("reviewed") is False for s in candidate["sources"]):
            candidate["uses_unreviewed_ocr"] = True
        else:
            candidate.pop("uses_unreviewed_ocr", None)
        return candidate
    return output
