"""回答の形をそろえ、引用が登録した資料の原文と一致するかを確かめる。"""
import json
import re

from conversation import FIRST_NAMES
from persona import NO_EVIDENCE_REPLY, SELF_NO_EVIDENCE_REPLY
from sarashina import RagError
from timeline import OUR_FAMILY


SUGGESTIONS = "僕の話なら「白きつねの話を聞かせて」「どれくらい力持ちだったの？」、野々市のことなら「富樫館跡はどこにある？」なんて聞いてくれたら、いろいろ話せるよ。"
MAX_ANSWER = 600


def result(status, answer="", sources=None, message=""):
    return {"status": status, "answer": answer, "sources": sources or [], "message": message}


# 次の2つは、画面では家通の吹き出しに出る。どちらの確認で止まったかが分かるように、文を分ける。
def refused():
    """質問が安全確認を通らなかったとき。"""
    return result("error", message="ごめんね、その質問には答えられないんだ。聞き方を変えるか、ほかのことを聞いてみてね。")


def withheld():
    """作った答えが安全確認を通らなかったとき。"""
    return result("error", message="ごめんね、見せられる答えを作れなかったんだ。ほかのことを聞いてみてね。")


def insufficient(about_me=False):
    return result("insufficient", (SELF_NO_EVIDENCE_REPLY if about_me else NO_EVIDENCE_REPLY) + "\n" + SUGGESTIONS,
                  message="質問に答える根拠を、登録した資料から確認できませんでした。")


def compact(text):
    return re.sub(r"\s+", "", text)


# 「狩野氏」「舘家」のような、ほかの家の名前。「家紋」「家来」「武家」「同家」など、家の名前ではない言葉は除く。
_FAMILY = (r"[一-龯]{1,3}(?:(?<![同諸両姓])氏(?![神子名族寺姓])"
           r"|(?<![武公国國諸同当主其此他各両全一三宗庶旧領社在出農画究史作])家(?![紋来臣督族宝運譜系中屋老人柄業]))")
_NAMED = re.compile(f"{_FAMILY}|{OUR_FAMILY.pattern}")
# 寺や神社の説明で使う言葉。「宝物一、刀一口、富樫氏奉納」は、富樫家ではなく「当社」の宝物。
_SHRINE = re.compile("[当同本]社|[当同本]寺|同神社|社宝|寺宝|境内")


def asks_about_our_family(question):
    """富樫家そのもののことを聞いているか。人の名前や、ほかの家、秋田の冨樫氏が出てくる質問は、その話なので数えない。"""
    rest = re.sub("(?:[富冨]樫|とがし)(?:氏|家|け)?", "", question)
    return rest != question and not re.search(f"{_FAMILY}|出羽|秋田|大曲", rest) and not any(name in question for name in FIRST_NAMES)


# 指示語で始まる文は、指示先を含む前の文と一緒に扱う。
_POINTS_BACK = re.compile(r"(?:[（(][^（）()]*[）)])*(?:[一二三四五六七八九十○]、?)?(?:此|其|是れ|この|その|これ|それ|同[寺社家氏所])")
# 展示を説明するときは、施設名を示す文も含める。
_SHOWN, _MUSEUM = re.compile("展示|公開|紹介されて"), re.compile("資料館|歴史館|博物館")
# 出羽へ移った人と、その寺の名前。引用した文章に出てくれば、「加賀冨樫家の稲荷もまつる」と続いていても、分家の話。
_BRANCH = re.compile("誠白|宝蔵寺")


def about_the_branch(text):
    """加賀を去って出羽国（今の秋田県）へ移った冨樫氏だけの話か。本には、その家の旗や家宝、寺（宝蔵寺）の説明もある。

    「家通は…羽州へ出征したいと願ったが許されず」のように、本家の人の名前もある文は数えない。
    """
    return (bool(re.search("出羽(?![守太])|羽州|秋田県|大曲|仙北|宝蔵寺", text))
            and not re.search("|".join(("加賀", "野々市", "宗家", *FIRST_NAMES)), text))


def passages(text, quotes, longest=220):
    """引用を、だれの話かが分かる所から始まる、ひと続きの文章にまとめる（原文のまま）。（文章, 別の家の話か）の組を返す。

    「その家紋は…」という一文だけでは、どの家の話か分からない。だれの名前もない引用は、名前のある文が見つかるまで、三つ前までさかのぼる。
    寺や神社の説明の中にある引用も、それが分かる文からにする。「此寺」「その年」などで始まるときも、前の文からにする。
    別の家の名前が出てきて、三つ前の文まで見ても富樫家の人や家の名前がなければ、別の家の話とみなす。出羽へ移った冨樫氏だけの話も同じ。
    """
    body = compact(text)
    starts = [match.start() for match in re.finditer(r"[^。！？]+[。！？]*", body)]
    before = lambda place: [start for start in starts if place - longest <= start < place][-3:]
    spans = []
    for place, end in sorted((body.find(quote), body.find(quote) + len(quote)) for quote in map(compact, quotes) if quote in body):
        start, nearest_first = place, before(place)[::-1]
        if not _NAMED.search(body[place:end]):
            start = next((s for s in nearest_first if _NAMED.search(body[s:place])), min([place, *nearest_first]))
        if not _SHRINE.search(body[start:end]):
            start = next((s for s in nearest_first if _SHRINE.search(body[s:start])), start)
        if _SHOWN.search(body[start:end]) and not _MUSEUM.search(body[start:end]):
            start = next((s for s in nearest_first if _MUSEUM.search(body[s:start])), start)
        while _POINTS_BACK.match(body[start:end]) and (earlier := [s for s in before(place) if s < start]):
            start = earlier[-1]
        if spans and start <= spans[-1][1]:
            spans[-1][1] = max(end, spans[-1][1])
        else:
            spans.append([start, end])
    only_the_branch = about_the_branch(body)

    def is_about_another(start, end):
        passage = body[start:end]
        if only_the_branch or about_the_branch(passage) or _BRANCH.search(passage):
            return True
        return bool(re.search(_FAMILY, passage)) and not OUR_FAMILY.search(body[min([start, *before(start)]):end])
    return [(body[start:end], is_about_another(start, end)) for start, end in spans]


def usable_passages(question, text, quotes):
    """引用のうち、質問の答えの根拠にしてよい文章。富樫家のことを聞かれたら、別の家の話と、神社や寺の宝物の話は外す。"""
    about_family = asks_about_our_family(question)
    treasure = about_family and re.search("宝物|家宝|お宝|たからもの", question)
    return [passage for passage, another in passages(text, quotes)
            if not (about_family and another) and not (treasure and _SHRINE.search(passage))]


def split_sentences(text):
    """括弧やかぎかっこの中では区切らずに、文に分ける。"""
    sentences, current, depth = [], "", 0
    for char in text:
        current += char
        if char in "（(「『":
            depth += 1
        elif char in "）)」』":
            depth = max(0, depth - 1)
        elif depth == 0 and (char in "。！？" or char == "\n"):
            if current.strip():
                sentences.append(current)
            current = ""
    if current.strip():
        sentences.append(current)
    return sentences


def _page(record):
    """画面に出すページ。印刷された番号が分からない画像は、仮の番号だと分かるように書く。"""
    printed = record.get("printed_page")
    if record.get("pdf_page"):
        return f"PDF {record['pdf_page']}ページ" + (f"／本文 {printed}ページ" if printed is not None else "")
    if record.get("source_image"):
        return (f"本文 {printed}ページ" if printed is not None
                else f"画像 {record.get('temporary_sequence', record.get('image_sequence', ''))}（本文ページ未確認）")
    return ""


def _review_status(record):
    """その資料の本文を、だれがどこまで確かめたか。上から順に、当てはまったものを使う。"""
    checked, ingestion = record.get("ocr_review", {}).get("status"), record.get("ingestion_status")
    if checked == "codex_partial":
        return "Codexが登録本文の一部を原画像と照合（残りは未確認）"
    if checked == "codex_checked_text":
        return "Codexが登録本文を原画像と照合（人による校正は未実施）"
    if ingestion == "web_ocr_unreviewed":
        return "Web画像・PDFのOCR本文未確認"
    if record.get("verification_method") == "codex_image_summary":
        return "画像の該当部分を確認し整理（Codex）"
    if record.get("reviewed") is False:
        return "OCR本文未確認"
    if ingestion == "reviewed_excerpt":
        return "抜粋を元画像と照合（Codex）"
    return "Webから自動取得" if record.get("origin") == "web" else "登録資料"


def _source(record, quotes):
    return {"id": record["id"], "title": record["source_title"], "url": record.get("source_url", ""),
            "page": _page(record), "kind": record["kind"], "reviewed": record.get("reviewed"),
            "review_status": _review_status(record), "quote": quotes[0], "quotes": list(dict.fromkeys(quotes)),
            **({"source_notes": record["source_notes"]} if record.get("source_notes") else {}),
            **({"image": record["source_image"]} if record.get("source_image") else {}),
            **({"image_path": record["source_image_path"]} if record.get("source_image_path") else {})}


def _checked(answer, records):
    """形・出典・引用が正しければ、画面に出す形にする。違えばValueErrorかKeyErrorかTypeError。"""
    status, text = answer["status"], answer["answer"]
    ids, evidence = answer["source_ids"], answer["evidence"]
    if status not in ("answered", "insufficient") or not isinstance(text, str) or len(text) > MAX_ANSWER:
        raise ValueError
    if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids) or len(set(ids)) != len(ids):
        raise ValueError
    if not isinstance(evidence, list):
        raise ValueError
    if status == "insufficient":
        if ids or evidence:
            raise ValueError
        return insufficient()  # 根拠不足時にAIが書いた余分な内容を表示しない。
    by_id = {record["id"]: record for record in records}
    if not text.strip() or not ids or not set(ids) <= by_id.keys():
        raise ValueError
    quotes = {i: [] for i in ids}
    for item in evidence:
        if not isinstance(item, dict):
            raise ValueError
        i, quote = item["id"], item["quote"]
        if i not in ids or not isinstance(quote, str) or len(compact(quote)) < 5:
            raise ValueError
        if compact(quote) not in compact(by_id[i]["text"]):
            raise ValueError
        quotes[i].append(quote)
    if not all(quotes.values()):
        raise ValueError
    sources = [_source(by_id[i], quotes[i]) for i in ids]
    output = result("answered", text, sources)
    if any(source["reviewed"] is False for source in sources):
        output["uses_unreviewed_ocr"] = True
    return output


def _validated(read, records):
    try:
        return _checked(read(), records)
    except (ValueError, KeyError, TypeError):
        raise RagError("AIの回答形式、出典、または根拠の引用を確認できませんでした。回答は表示しません。") from None


def validate_answer(raw, records):
    """存在しない出典や、本文にない引用を表示しない。内容の正しさは別に人が照合する。"""
    return _validated(lambda: json.loads(raw), records)


def quoted_answer(answer, quotes, records):
    """プログラムが用意した答えに、引用（資料と文の組）を付ける。引用はAIの回答と同じように原文と照らし合わせる。"""
    return _validated(lambda: {
        "status": "answered", "answer": answer, "source_ids": list(dict.fromkeys(record["id"] for record, _ in quotes)),
        "evidence": [{"id": record["id"], "quote": quote} for record, quote in quotes]}, records)
