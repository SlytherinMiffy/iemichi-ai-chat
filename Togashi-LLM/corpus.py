"""資料の読み込みと、小規模な試作用の検索用データ保存。"""

import hashlib
import json
import math
from datetime import date
from pathlib import Path

from sarashina import EMBEDDING_MODEL, RagError


ROOT = Path(__file__).resolve().parent
CACHE = ROOT / ".cache" / "vectors.json"


def validate_record(record, require_review=False, allow_unreviewed=False):
    try:
        if not isinstance(record, dict) or any(
                not isinstance(record.get(k), str) or not record[k].strip()
                for k in ("id", "title", "text", "kind", "source_title")):
            raise ValueError
        if record["kind"] == "要確認" or record.get("reviewed") is False:
            book_ocr = (record.get("ingestion_status") == "ocr_unreviewed"
                        and all(isinstance(record.get(key), str) and record[key].strip()
                                for key in ("source_archive", "source_image", "image_hash", "ocr_raw_file")))
            web_ocr = (record.get("ingestion_status") == "web_ocr_unreviewed"
                       and record.get("origin") == "web" and record.get("reviewed_by_human") is False
                       and all(isinstance(record.get(key), str) and record[key].strip()
                               for key in ("source_url", "retrieved_at", "content_hash", "raw_source_file",
                                           "source_image", "image_hash", "ocr_raw_file")))
            if not (allow_unreviewed and not require_review and (book_ocr or web_ocr)
                    and record.get("reviewed") is False and record["kind"] == "要確認"):
                raise ValueError
        if not isinstance(record.get("source_url", ""), str):
            raise ValueError
        if len(document_text(record)) > 2400:
            raise RagError("長い文章があります。1件の見出しと本文を合計2400文字以内に分けてください。")
        if require_review:
            if (record.get("reviewed") is not True
                    or not isinstance(record.get("reviewer"), str) or not record["reviewer"].strip()):
                raise RagError("資料は本文と出典を確認し、確認者・確認日を記録してから登録してください。")
            date.fromisoformat(record.get("checked_on", ""))
            if record.get("pdf_page") is not None and (type(record["pdf_page"]) is not int or record["pdf_page"] < 1):
                raise ValueError
            if record.get("source_file", "").lower().endswith(".pdf") and not record.get("pdf_page"):
                raise ValueError
            if record.get("printed_page") is not None and (
                    type(record["printed_page"]) is not int or record["printed_page"] < 1):
                raise ValueError
        return record
    except (ValueError, TypeError, AttributeError):
        raise RagError("資料の形式、情報の種類、確認日、ページ番号を点検してください。") from None


def iter_records(root=None):
    # 一行ずつ読み込む。未確認の下書きは検索に含めない。
    root = ROOT if root is None else Path(root)
    files = [root / "data" / "knowledge.jsonl", *sorted((root / "data" / "approved").glob("*.jsonl")),
             *sorted((root / "data" / "web").glob("*.jsonl"))]
    ids = set()
    for path in files:
        with path.open(encoding="utf-8-sig") as handle:
            for line in handle:
                if not line.strip():
                    continue
                try:
                    record = validate_record(json.loads(line), path.parent.name == "approved",
                                             allow_unreviewed=path.parent.name == "web")
                    if path.parent.name == "web":
                        if (record.get("origin") != "web" or record.get("ingestion_status") not in ("web_imported", "web_ocr_unreviewed")
                                or record.get("reviewed_by_human") is not False
                                or not all(record.get(k) for k in ("source_url", "retrieved_at", "content_hash", "raw_source_file"))):
                            raise RagError("Web資料の出典と取得記録を確認してください。")
                except ValueError:
                    raise RagError("資料のJSON形式を確認してください。") from None
                if record["id"] in ids:
                    raise RagError("同じ資料番号が重複しています。登録するファイルを確認してください。")
                ids.add(record["id"])
                yield record


def load_records():
    return list(iter_records())


def iter_index_records(root=None):
    """確認済み資料と、OCR未確認と明記した書籍本文を検索用に読む。一般の下書きは除外。"""
    root = ROOT if root is None else Path(root)
    trusted_ids = set()
    for record in iter_records(root):
        trusted_ids.add(record["id"])
        yield record
    seen = set()
    for path in sorted((root / "data" / "ocr_corpus").glob("*.jsonl")):
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                try:
                    record = validate_record(json.loads(line), allow_unreviewed=True)
                except ValueError:
                    raise RagError("OCR検索資料のJSON形式を確認してください。") from None
                if record.get("reviewed") is not False:
                    raise RagError("OCR検索資料の確認状態を確認してください。")
                if record["id"] in seen:
                    raise RagError("OCR検索資料の番号が重複しています。")
                seen.add(record["id"])
                # 同じ番号の確認済み本文があれば、確認済みの方を使う。
                if record["id"] not in trusted_ids:
                    yield record


def document_text(record):
    return record["title"] + "\n" + record["text"]


def cache_key(record):
    value = EMBEDDING_MODEL + "\nRETRIEVAL_DOCUMENT\n" + document_text(record)
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def load_cache(path=CACHE):
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError
        for vector in data.values():
            if (not isinstance(vector, list) or not vector or not any(vector)
                    or not all(type(x) in (int, float) and math.isfinite(x) for x in vector)):
                raise ValueError
        return data
    except (ValueError, TypeError):
        raise RagError("保存した検索用データを読み取れません。.cache/vectors.jsonを退避して作り直してください。") from None


def save_cache(data, path=CACHE):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    temporary.replace(path)


def prepare(records, client, path=CACHE, report=print):
    cache = load_cache(path)
    completed = 0
    for record in records:
        key = cache_key(record)
        if key not in cache:
            cache[key] = client.embed(document_text(record), "RETRIEVAL_DOCUMENT")
            save_cache(cache, path)  # 途中でAPI上限になっても、ここから再開できる。
            completed += 1
            report(f"保存：{record['id']}")
    return completed


def cosine(a, b):
    if len(a) != len(b):
        raise RagError("検索用の数値の長さが一致しません。検索用データを作り直してください。")
    denominator = math.sqrt(sum(x*x for x in a)) * math.sqrt(sum(x*x for x in b))
    return sum(x*y for x, y in zip(a, b)) / denominator if denominator else 0.0


def retrieve(question, records, client, path=CACHE, limit=20):
    cache = load_cache(path)
    if any(cache_key(r) not in cache for r in records):
        raise RagError("検索用データが不足しています。先にprepareを実行してください。")
    if not records:
        return []
    query = client.embed(question, "RETRIEVAL_QUERY")
    scored = [(cosine(query, cache[cache_key(r)]), r) for r in records]
    # スコアを「答えがある確率」とは扱わない。
    return [r for _, r in sorted(scored, key=lambda pair: pair[0], reverse=True)[:limit]]
