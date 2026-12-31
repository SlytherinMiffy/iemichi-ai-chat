"""人が確認した資料を登録し、検索用データベースへ反映する。"""

from datetime import date
import hashlib
import json
from pathlib import Path

from corpus import ROOT, iter_records, iter_index_records, validate_record
from ingest_pdf import chunks
from knowledge_store import DATABASE, sync_index
from sarashina import RagError


def draft_text(input_file, title, source_url="", author="未確認", edition="未確認", root=None):
    root = ROOT if root is None else Path(root)
    path = Path(input_file)
    if path.suffix.lower() not in (".txt", ".md") or not title.strip():
        raise RagError("UTF-8のtxtかmdファイルと、資料名を指定してください。")
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except UnicodeError:
        raise RagError("文字を読めません。ファイルをUTF-8で保存してください。") from None
    if not raw.strip():
        raise RagError("文章が空です。本文を保存してから実行してください。")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    tag = hashlib.sha256(f"{title}|{source_url}|{author}|{edition}".encode("utf-8")).hexdigest()[:8]
    output = root / "data" / "drafts" / f"text-{digest}-{tag}.jsonl"
    if output.exists():
        raise RagError("同じ文章の下書きがすでにあります。既存の下書きを確認してください。")
    records = [{"id": f"text-{digest}-{tag}-c{i}", "title": title, "text": text, "raw_text": text,
                "source_title": title, "source_url": source_url, "source_file": path.name,
                "author": author, "edition": edition, "kind": "要確認", "reviewed": False,
                "reviewer": "", "checked_on": "", "pdf_page": None, "printed_page": None}
               for i, text in enumerate(chunks(raw), 1)]
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), encoding="utf-8")
    return output, len(records)


def register(draft, reviewer, confirmed=False, kind=None, replace=False, root=None, database=None):
    root = ROOT if root is None else Path(root)
    database = DATABASE if database is None else Path(database)
    if not confirmed:
        raise RagError("原本と照合してから、-ConfirmReviewedを付けて登録してください。")
    if not isinstance(reviewer, str) or not reviewer.strip():
        raise RagError("確認者の名前を-Reviewerで指定してください。")
    draft = Path(draft)
    if draft.suffix.lower() != ".jsonl":
        raise RagError("登録する下書きのjsonlファイルを指定してください。")
    if kind is not None and kind not in ("史実", "伝承", "人物紹介", "資料紹介"):
        raise RagError("情報の種類は、史実・伝承・人物紹介・資料紹介から指定してください。")
    target = root / "data" / "approved" / draft.name
    if draft.resolve() == target.resolve():
        raise RagError("下書きのファイルを指定してください。登録済みファイルを直接登録し直すことはできません。")
    if target.exists() and not replace:
        raise RagError("同じ名前の資料が登録済みです。変更を確認し、更新する場合は-Replaceを付けてください。")
    records = []
    try:
        with draft.open(encoding="utf-8-sig") as handle:
            for line in handle:
                if not line.strip():
                    continue
                record = json.loads(line)
                if not isinstance(record, dict):
                    raise ValueError
                if kind is not None:
                    record["kind"] = kind
                record.update(reviewed=True, reviewer=reviewer.strip(), checked_on=date.today().isoformat())
                if record.get("ingestion_status") == "ocr_unreviewed":
                    record["ingestion_status"] = "reviewed"
                records.append(validate_record(record, require_review=True))
    except (ValueError, UnicodeError):
        raise RagError("下書きの形式を確認してください。元の資料は変更していません。") from None
    if not records:
        raise RagError("登録する文章がありません。画像だけのPDFは先に文字を読み取る必要があります。")
    # 同じ書籍の重なるページ範囲などは、登録前に検出する。
    ids = set()
    for record in records:
        if record["id"] in ids:
            raise RagError("下書きの中で資料番号が重複しています。")
        ids.add(record["id"])
    if replace and target.exists():
        old_ids = {json.loads(line)["id"] for line in target.read_text(encoding="utf-8").splitlines() if line.strip()}
    else:
        old_ids = set()
    for existing in iter_records(root):
        if existing["id"] in ids and existing["id"] not in old_ids:
            raise RagError("同じ資料番号がすでに登録されています。PDFのページ範囲などを確認してください。")
    previous = target.read_bytes() if target.exists() else None
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = "".join(json.dumps(r, ensure_ascii=False, allow_nan=False) + "\n" for r in records)
    temporary = target.with_suffix(".pending")
    try:
        temporary.write_text(payload, encoding="utf-8")
        temporary.replace(target)
        statistics = sync_index(iter_index_records(root), database, allow_unreviewed=True)
    except Exception:
        if previous is None:
            target.unlink(missing_ok=True)
        else:
            target.write_bytes(previous)
        temporary.unlink(missing_ok=True)
        raise
    if previous is not None:
        # 直前の版を残す。*.jsonlではないため、検索用には読み込まれない。
        target.with_suffix(".jsonl.previous").write_bytes(previous)
    return target, statistics
