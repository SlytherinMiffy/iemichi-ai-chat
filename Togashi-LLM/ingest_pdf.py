"""PDFの選んだページを、確認用の下書きとして保存する。自動登録はしない。"""

import hashlib
import json
from pathlib import Path
import re

from corpus import ROOT
from sarashina import RagError


def chunks(text, size=600, overlap=80):
    text = re.sub(r"[ \t]+", " ", text).strip()
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            boundary = max(text.rfind(mark, start + size // 2, end) for mark in ("。", "\n"))
            if boundary >= 0:
                end = boundary + 1
        if text[start:end].strip():
            yield text[start:end].strip()
        if end == len(text):
            break
        start = max(start + 1, end - overlap)


def extract(pdf, title, start=1, end=None, author="未確認", edition="未確認", printed_start=None):
    try:
        from pypdf import PdfReader
    except ImportError:
        raise RagError("PDFの読み込みにはpypdfが必要です。requirements.txtのライブラリを導入してください。") from None
    pdf = Path(pdf)
    temporary_paths = []
    created_paths = []
    try:
        reader = PdfReader(pdf)
        if reader.is_encrypted:
            raise RagError("暗号化されたPDFです。読み込み可能な資料を用意してください。")
        end = len(reader.pages) if end is None else end
        if not title.strip() or not 1 <= start <= end <= len(reader.pages) or (printed_start is not None and printed_start < 1):
            raise RagError("書名と読み込むページの範囲を確認してください。")
        hasher = hashlib.sha256()
        with pdf.open("rb") as source:
            for block in iter(lambda: source.read(1024 * 1024), b""):
                hasher.update(block)
        digest = hasher.hexdigest()[:16]
        # 範囲や書名も含め、別の読み取り結果を上書きしない。
        tag = hashlib.sha256(f"{title}|{start}|{end}|{author}|{edition}|{printed_start}".encode("utf-8")).hexdigest()[:8]
        folder = ROOT / "data" / "drafts"
        stem = f"pdf-{digest}-{tag}-p{start}-{end}"
        folder.mkdir(parents=True, exist_ok=True)
        data_path, review_path = folder / (stem + ".jsonl"), folder / (stem + "_確認用.md")
        if data_path.exists() or review_path.exists():
            raise RagError("同じ条件の下書きがすでにあります。既存の下書きを確認してください。")
        data_temp = data_path.with_suffix(".jsonl.pending")
        review_temp = review_path.with_suffix(".md.pending")
        temporary_paths = [data_temp, review_temp]
        count = 0
        with data_temp.open("w", encoding="utf-8") as data, review_temp.open("w", encoding="utf-8") as review:
            review.write(f"# {title}：読み取り確認用\n\nまだ回答には使われません。原本と照合してください。\n\n")
            for page_number in range(start, end + 1):
                raw = reader.pages[page_number - 1].extract_text() or ""
                review.write(f"## PDF {page_number}ページ\n\n")
                review.write((raw.strip() or "【文字を取り出せません。OCRなどが必要です】") + "\n\n")
                for number, text in enumerate(chunks(raw), 1):
                    record = {
                        "id": f"pdf-{digest}-p{page_number}-c{number}",
                        "title": f"{title}（PDF {page_number}ページ）", "text": text, "raw_text": text,
                        "kind": "要確認", "source_title": title, "source_url": "",
                        "author": author, "edition": edition, "pdf_page": page_number,
                        "printed_page": None if printed_start is None else printed_start + page_number - start,
                        "checked_on": "", "reviewed": False, "reviewer": "",
                        "source_file": pdf.name, "source_fingerprint": digest,
                    }
                    data.write(json.dumps(record, ensure_ascii=False) + "\n")
                    count += 1
        data_temp.replace(data_path)
        created_paths.append(data_path)
        review_temp.replace(review_path)
        created_paths.append(review_path)
        return data_path, review_path, count
    except RagError:
        for path in temporary_paths + created_paths:
            path.unlink(missing_ok=True)
        raise
    except Exception:
        for path in temporary_paths + created_paths:
            path.unlink(missing_ok=True)
        raise RagError("PDFの読み込みに失敗しました。ファイルと読み込む範囲を確認してください。") from None
