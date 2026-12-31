"""選んだ資料だけの索引を別に作り、検証用の会話を動かす。"""

from contextlib import closing
import json
import re
import unicodedata
from pathlib import Path


def normalize_answer(value):
    value = unicodedata.normalize("NFKC", value).casefold()
    return re.sub(r"[\s。.!！?？]+", "", value)


class VerificationScope:
    def __init__(self, root, config_path):
        from knowledge_store import check_version, open_existing
        from sarashina import RagError

        config = json.loads(config_path.read_text(encoding="utf-8-sig"))
        if not isinstance(config, dict):
            raise ValueError("検証設定には label と record_ids が必要です。")
        label, ids = config.get("label"), config.get("record_ids")
        if not isinstance(label, str) or not label.strip() or not isinstance(ids, list) or not ids:
            raise ValueError("検証設定には label と record_ids が必要です。")
        if any(not isinstance(record_id, str) or not record_id.strip() for record_id in ids):
            raise ValueError("record_ids は空でない文字列の一覧にしてください。")
        if len(ids) > 40 or len(set(ids)) != len(ids):
            raise ValueError("record_ids は重複なしで40件以内にしてください。")

        self.records = []
        with closing(open_existing(root / "data/index/knowledge.sqlite3")) as database:
            check_version(database)
            for record_id in ids:
                row = database.execute("SELECT payload FROM documents WHERE id = ?", (record_id,)).fetchone()
                if row is None:
                    raise RagError(f"指定資料が登録されていません。 {record_id}")
                self.records.append(json.loads(row[0]))

        questions = config.get("questions", [])
        if not isinstance(questions, list) or any(not isinstance(q, str) or not q.strip() for q in questions):
            raise ValueError("questions は質問文の一覧にしてください。")
        keys = config.get("accepted_answers")
        if keys is not None and (not isinstance(keys, list) or not keys or len(keys) != len(questions)
                                 or any(not isinstance(key, list) or not key
                                        or any(not isinstance(value, str) or not normalize_answer(value) for value in key)
                                        for key in keys)):
            raise ValueError("accepted_answers には問題ごとに正答の一覧を指定してください。")
        self.answer_keys = [frozenset(map(normalize_answer, key)) for key in keys] if keys else []
        self.questions = questions
        self.label = label
        self.record_ids = frozenset(ids)

    def describe(self, include_text=True):
        return {
            "label": self.label,
            "questions": self.questions,
            "gradable": bool(self.answer_keys),
            "records": [{
                "id": record["id"],
                "title": record["title"],
                "source_title": record.get("source_title"),
                "page": (f'印刷 {record["printed_page"]} ページ' if record.get("printed_page") is not None
                         else f'PDF {record["pdf_page"]} ページ' if record.get("pdf_page") is not None
                         else ""),
                **({"text": record["text"]} if include_text else {}),
            } for record in self.records],
        }

    def grade(self, payload):
        answers = payload.get("answers")
        if (not self.answer_keys or not isinstance(answers, list) or len(answers) != len(self.answer_keys)
                or any(not isinstance(answer, str) or len(answer) > 100 for answer in answers)):
            raise ValueError("問題ごとの回答を確認してください。")
        correct = [normalize_answer(answer) in key for answer, key in zip(answers, self.answer_keys)]
        return {"correct": correct, "score": sum(correct), "total": len(correct)}

    def prepare(self, temporary_directory):
        from knowledge_store import sync_index
        self.database = Path(temporary_directory) / "knowledge.sqlite3"
        sync_index(self.records, self.database, allow_unreviewed=True)

    def answer(self, root, question, _subject, progress, pool=None):
        from knowledge_store import query_match
        from pipeline import ask, insufficient
        from sarashina import RagError, Sarashina, read_api_key

        try:
            query_match(question)
        except RagError:
            return {**insufficient(), "mode": "rag", "verification_scope": self.label}

        client = Sarashina(pool=pool) if pool else Sarashina(api_key=read_api_key(root=root))
        client.progress = progress
        result = ask(question, None, client, self.database.with_name("vectors.json"),
                     local_database=self.database, allow_unreviewed=True)
        if any(source.get("id") not in self.record_ids for source in result.get("sources", [])):
            raise RagError("検証範囲外の出典が含まれています。")
        return {**result, "mode": "rag", "verification_scope": self.label}
