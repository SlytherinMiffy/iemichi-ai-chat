"""根拠は短い文番号で受信し、登録本文の引用へ戻す。資料は省略しない。"""

from copy import deepcopy
import json
import re


PROTOCOL_INSTRUCTION = """
【通信形式】先のJSON形式の説明より、ここに書く形式と指定されたJSONスキーマを優先します。
documentsの本文には【E1】などの文番号があります。evidenceには根拠の文番号だけを入れ、引用文を再入力しません。
回答に残す説明をすべて支える文番号を選びます。同じ説明の重複した根拠は省きますが、別の説明の根拠を省きません。
否定・条件・評価を含む文は、その文番号も選び、回答本文にも意味を残します。
資料が数量を「大げさ」と評価していれば、評価を落としたり、単なる「真偽不明」に置き換えたりしません。
数量への質問では必要のない倍率や背景を加えません。出典名・URL・文番号はanswerに書きません。
小中学生向けに、死や戦いの説明は簡潔にし、身体を傷つける具体的な方法は回答本文に書きません。
記録上の自害は「自害したと伝わっているよ」と説明します。根拠なく戦死など別の亡くなり方に変えません。
質問の直接の答えが本文にある場合は回答と根拠の文番号を返します。伝承や推定の記載も、その留保を付けて答えます。
複数のことを聞かれたら、一部でも根拠がある項目には先に答え、残りは何が確認できないかを短く伝えます。
複数の人物について尋ねられたら、人物ごとに説明し、別人の行動を混ぜません。同じ人物の説明を資料ごとに繰り返す必要はありません。
物語や言い伝えは、出来事の順に「だれが・どこで・何をして・そのあとどうなったか」が分かるように話します。何のお礼か、だれが現れたかなど、前の出来事を省いて「そのお礼に」のようにつなげません。
量を答えるときは「一度に」「一日に」のように、何あたりの量かを必ず書きます。
同じ資料に一度の量と一日の量の両方があり、その関係（例：一日二食）も書かれていれば、「一度に三升、当時は一日二食だったから、一日で六升」のように一つの説明にまとめ、別々の量に見えないようにします。
数量の記録に誇張の指摘がある場合も、質問された量をまず「〜と伝わっているよ」と示し、その後に指摘を添えます。指摘だけで量への答えを済ませません。
質問が求める精度まで分からなくても、同じ人物・同じ話題で確かな手がかりがあれば紹介します。
例えば誕生日が分からず活躍した時代だけ分かる場合は、その違いを明示します。活躍年を生年にしたり、無関係な話題に移ったりしません。
質問の一部への答えや、質問に役立つ手がかりにも根拠番号を付けます。そのどちらも得られない場合は、回答と根拠を空にします。statusやsource_idsは出力しません。
JSONは1行で簡潔に書き、空白や改行を繰り返しません。
"""

REVIEW_INSTRUCTION = """
校閲の結果はB1_answer、B1_evidence、B2_answer、B2_evidenceのように指定された書籍ごとの欄に分けて返してください。
各answer欄に回答、対応するevidence欄に文番号を入れ、その欄に対応するsource_titleの本文だけを使います。
source_groupsが欄と書籍の対応表です。違う本の文番号を同じ欄に入れたり、他の本の年代を当てはめたりしません。
その本を使わない場合はanswer欄を空文字、evidence欄を空配列にします。すべての指定欄を返します。partsなどで入れ子にしません。
書籍名はプログラムが付けるので、answerでは繰り返しません。回答本文は通常250文字以内に絞ります。
一言を求められたときは、最もよく答えられる資料の欄を一つ選び、一文にします。箇条書きでは項目を改行して分けます。
同じ説明が複数の資料にある場合は、最も直接的に支える欄で一度だけ答えます。同じWebページの要約と本文は特に重複させません。
箇条書きの答えの中にも根拠番号を書きません。根拠番号は対応するevidence欄だけに入れます。
過去の調査と今回の調査を区別し、「人骨がないから墓と断定できない」など、結論に関わる留保を明記します。
最終回答は、どの話題でも家通が直接語りかける文体です。発掘報告にある出土は「出土したよ」、言い伝えは「そう伝わっているよ」のように表現します。
遺物を尋ねられたら、同じ報告の該当箇所を読み、複数の遺物番号が確認できれば整理して答えます。
下書きにない背景説明・年代を追加せず、根拠のない説明は削除します。
"""


def sentences(text):
    """原文をそのまま覆う。短い断片は隣の文と結び、単独の引用にしない。"""
    pieces = re.findall(r"[^。！？!?]+[。！？!?]*|[。！？!?]+", text)
    result = []
    pending = ""
    for piece in pieces:
        pending += piece
        if len(re.sub(r"\s+", "", pending)) >= 5:
            result.append(pending)
            pending = ""
    if pending:
        if result:
            result[-1] += pending
        else:
            result.append(pending)
    return result


def source_groups(refs):
    titles = list(dict.fromkeys(item["title"] for item in refs.values()))
    return {f"B{i}": title for i, title in enumerate(titles, 1)}


def encode_request(messages, schema_name):
    """通常の資料JSONを、外部APIへ送るための短い根拠参照形式に変換する。"""
    wire = deepcopy(messages)
    payload = json.loads(wire[1]["content"])
    refs = {}
    for doc in payload["documents"]:
        marked = []
        for sentence in sentences(doc["text"]):
            ref = f"E{len(refs) + 1}"
            refs[ref] = {"id": doc["id"], "quote": sentence, "title": doc["source_title"]}
            marked.append(f"【{ref}】{sentence}")
        doc["text"] = "".join(marked)
    if not refs:
        raise ValueError("empty references")
    if "draft_answer" in payload:
        # 引用そのものはdocumentsにある。下書きの長い引用を二重に送信しない。
        payload["draft_answer"] = {k: payload["draft_answer"][k] for k in ("status", "answer", "source_ids")}
    is_review = schema_name == "history_answer_review"
    groups = source_groups(refs)
    if is_review:
        payload["source_groups"] = groups
    # 元の指示には長い引用JSONの説明があるため、形式の指示が競合しないよう除く。
    wire[0]["content"] = "\n".join(line.replace("insufficient", "根拠不足") for line in wire[0]["content"].splitlines()
                                    if not any(key in line for key in ("source_ids", "evidence", "quote", "JSONのキー")))
    wire[0]["content"] += PROTOCOL_INSTRUCTION + (REVIEW_INSTRUCTION if is_review else "")
    if not is_review:
        wire[0]["content"] += '\n形式の例：{"answer":"資料に書かれた答え。","evidence":["E1"]}\n根拠不足の形式：{"answer":"","evidence":[]}\n'
    else:
        example = {field: value for key in groups for field, value in ((key + "_answer", ""), (key + "_evidence", []))}
        first = next(iter(groups))
        example[first + "_answer"] = "資料に沿って訂正した答え。"
        example[first + "_evidence"] = [next(iter(refs))]
        wire[0]["content"] += "\n形式の例：" + json.dumps(example, ensure_ascii=False) + "\n"
    wire[1]["content"] = json.dumps(payload, ensure_ascii=False)
    # 6件などの固定上限で生成を行き止まりにしない。参照先はenumと受信時の検証で限定する。
    # 複数の説明に必要な引用を選び終えてから、配列を自然に閉じられるようにする。
    evidence = {"type": "array", "items": {"type": "string", "enum": list(refs)}}
    part = {"type": "object", "additionalProperties": False,
            "properties": {"answer": {"type": "string", "maxLength": 600}, "evidence": evidence},
            "required": ["answer", "evidence"]}
    properties = {}
    if is_review:
        for key, title in groups.items():
            properties[key + "_answer"] = part["properties"]["answer"]
            properties[key + "_evidence"] = {
                **evidence, "items": {"type": "string", "enum": [ref for ref, item in refs.items() if item["title"] == title]}}
    else:
        properties.update(part["properties"])
    schema = {"type": "object", "additionalProperties": False,
              "properties": properties, "required": list(properties)}
    return wire, schema, refs, is_review


def decode_answer(raw, refs, is_review):
    """未登録番号・本を混ぜたpartは拒否する。本文の意味の正しさまでは保証しない。"""
    data = json.loads(raw)
    groups = source_groups(refs)
    keys = {key + suffix for key in groups for suffix in ("_answer", "_evidence")} if is_review else {"answer", "evidence"}
    if not isinstance(data, dict) or set(data) != keys:
        raise ValueError("invalid answer")
    if is_review:
        parts = []
        expected_titles = []
        for key, title in groups.items():
            part = {"answer": data[key + "_answer"], "evidence": data[key + "_evidence"]}
            if part == {"answer": "", "evidence": []}:
                continue
            parts.append(part)
            expected_titles.append(title)
    else:
        parts = [{"answer": data["answer"], "evidence": data["evidence"]}]
    if (is_review and not parts) or (not is_review and data["answer"] == "" and data["evidence"] == []):
        return json.dumps({"status": "insufficient", "answer": "", "source_ids": [], "evidence": []})
    if not parts or len(parts) > 6:
        raise ValueError("empty parts")
    groups = {}
    evidence = []
    for index, part in enumerate(parts):
        if not isinstance(part, dict) or set(part) != {"answer", "evidence"}:
            raise ValueError("invalid part")
        text, chosen = part["answer"], part["evidence"]
        if not isinstance(text, str) or not text.strip() or not isinstance(chosen, list) or not chosen or len(chosen) > len(refs):
            raise ValueError("missing evidence")
        if any(not isinstance(ref, str) or ref not in refs for ref in chosen):
            raise ValueError("unknown reference")
        titles = {refs[ref]["title"] for ref in chosen}
        if is_review and titles != {expected_titles[index]}:
            raise ValueError("mixed books")
        text = re.sub(r"(^|[。！？、\n])[ \t]*(?:【E[0-9]+】[ \t]*)+では[、,]?[ \t]*", r"\1", text)
        text = re.sub(r"【E[0-9]+】", "", text)
        text = re.sub(r"(^|[。！？、\n])[ \t]*では[、,]?[ \t]*(?=[0-9０-９])", r"\1", text).strip()
        if not text:
            raise ValueError("empty answer after removing reference labels")
        if text.startswith("・"):
            text = re.sub(r"(?<=[。！？])[^\S\r\n]*・", "\n・", text)
        if is_review:
            text = retain_qualifications(text, [refs[ref]["quote"] for ref in chosen])
        group = next(iter(titles)) if is_review else ""
        groups.setdefault(group, []).append(text.strip())
        for ref in chosen:
            item = {k: refs[ref][k] for k in ("id", "quote")}
            if item not in evidence:
                evidence.append(item)
    titles_by_section = {}
    for title, texts in groups.items():
        section = "".join(texts)
        titles_by_section.setdefault(section, []).append(title)
    sections = []
    for section, titles in titles_by_section.items():
        if len(titles_by_section) > 1:
            separator = "では\n" if section.startswith("・") else "では、"
            label = "・".join(f"『{title}』" for title in titles)
            section = label + separator + section
        sections.append(section)
    answer = "\n".join(sections)
    if len(answer) > 600:
        raise ValueError("answer too long")
    return json.dumps({"status": "answered", "answer": answer,
                       "source_ids": list(dict.fromkeys(item["id"] for item in evidence)),
                       "evidence": evidence}, ensure_ascii=False)


def retain_qualifications(answer, quotes):
    """選ばれた根拠にある一部の評価・否定が落ちたら、原文を明示して補う。"""
    rules = [(r"大げさ|誇張", r"大げさ|誇張"),
             (r"断定できない", r"断定(?:すること)?(?:は|が)?でき(?:ない|ません)|断定(?:は|が)?できず")]
    for source_pattern, answer_pattern in rules:
        if re.search(answer_pattern, answer):
            continue
        for quote in quotes:
            delimiters = "、。！？\n" if source_pattern != "断定できない" else "。！？\n"
            match = re.search("[^" + delimiters + "]*(?:" + source_pattern + ")[^" + delimiters + "]*", quote)
            # 評価の対象の数量（「六升」など）が回答にないなら、別の話への評価なので添えない。
            amounts = re.findall(r"[0-9０-９一二三四五六七八九十百千]+(?:升|合|尺|キロ|メートル|ｍ|m|人|匹)", quote)
            if match and amounts and not any(amount in answer for amount in amounts):
                continue
            if match:
                # 機械的な言い換えはしない。登録本文の連続した句を引用として示す。
                answer += f" 記録には「{match.group().strip()}」とも書いてあるんだ。"
                break
    return answer
