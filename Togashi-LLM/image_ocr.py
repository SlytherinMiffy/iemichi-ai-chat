"""Windowsの日本語OCRでJPGを読み取り、原本と照合するための下書きにする。"""

import asyncio
import hashlib
import json
from pathlib import Path
import sys

from corpus import ROOT
from ingest_pdf import chunks
from sarashina import RagError


async def recognize_image(path, rotation=0):
    if rotation not in (0, 90, 180, 270):
        raise RagError("画像の回転角度は0、90、180、270で指定してください。")
    dependencies = ROOT / ".deps" / "ocr"
    if dependencies.is_dir() and str(dependencies) not in sys.path:
        sys.path.insert(0, str(dependencies))
    try:
        from winrt.windows.globalization import Language
        from winrt.windows.graphics.imaging import BitmapAlphaMode, BitmapDecoder, BitmapPixelFormat, BitmapRotation, BitmapTransform, ColorManagementMode, ExifOrientationMode
        from winrt.windows.media.ocr import OcrEngine
        from winrt.windows.storage import FileAccessMode, StorageFile
    except (ImportError, OSError):
        raise RagError("Windows OCR用のライブラリが未準備です。requirements-ocr.txtの手順を確認してください。") from None
    engine = OcrEngine.try_create_from_language(Language("ja"))
    if engine is None:
        raise RagError("このPCに日本語のOCR機能が見つかりません。")
    storage = await StorageFile.get_file_from_path_async(str(Path(path).resolve()))
    stream = await storage.open_async(FileAccessMode.READ)
    bitmap = None
    try:
        decoder = await BitmapDecoder.create_async(stream)
        transform = BitmapTransform()
        transform.rotation = BitmapRotation(rotation // 90)
        scale = min(1.0, OcrEngine.max_image_dimension / max(decoder.pixel_width, decoder.pixel_height))
        transform.scaled_width = max(1, int(decoder.pixel_width * scale))
        transform.scaled_height = max(1, int(decoder.pixel_height * scale))
        bitmap = await decoder.get_software_bitmap_transformed_async(
            BitmapPixelFormat.BGRA8, BitmapAlphaMode.PREMULTIPLIED, transform,
            ExifOrientationMode.RESPECT_EXIF_ORIENTATION, ColorManagementMode.DO_NOT_COLOR_MANAGE)
        recognized = await engine.recognize_async(bitmap)
        lines = [{"text": line.text, "words": [{"text": word.text,
                   "x": word.bounding_rect.x, "y": word.bounding_rect.y,
                   "width": word.bounding_rect.width, "height": word.bounding_rect.height}
                  for word in line.words]} for line in recognized.lines]
        return {"engine": "Windows.Media.Ocr", "language": "ja", "text": recognized.text,
                "lines": lines, "source_image": Path(path).name, "reviewed": False,
                "original_width": decoder.pixel_width, "original_height": decoder.pixel_height,
                "rotation_clockwise": rotation,
                "ocr_width": bitmap.pixel_width, "ocr_height": bitmap.pixel_height}
    finally:
        if bitmap is not None:
            bitmap.close()
        stream.close()


def make_records(text, title, image, sequence, image_hash, source_url=""):
    return [{"id": f"image-{image_hash}-c{i}", "title": f"{title}（画像 {sequence}）",
             "text": part, "raw_text": part, "kind": "要確認", "source_title": title,
             "source_url": source_url, "source_file": image, "source_image": image,
             "image_sequence": sequence, "image_hash": image_hash,
             "author": "未確認", "edition": "未確認", "pdf_page": None, "printed_page": None,
             "reviewed": False, "reviewer": "", "checked_on": "", "extraction_method": "Windows.Media.Ocr"}
            for i, part in enumerate(chunks(text), 1)]


async def extract_images(input_folder, title, limit=5, source_url="", report=print):
    folder = Path(input_folder)
    if not folder.is_dir() or not title.strip() or not 1 <= limit <= 10000:
        raise RagError("画像フォルダー、書名、読み込む枚数を確認してください。")
    files = sorted((p for p in folder.iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png")), key=lambda p: p.name)
    files = files[:limit]
    if not files:
        raise RagError("指定したフォルダーにJPGなどの画像がありません。")
    identity = title + "|" + source_url
    hashes = []
    for path in files:
        hashes.append(hashlib.sha256(path.read_bytes()).hexdigest())
        identity += "|" + path.name + ":" + hashes[-1]
    tag = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16]
    output = ROOT / "data" / "drafts" / f"images-{tag}.jsonl"
    review = output.with_name(output.stem + "_確認用.md")
    raw_output = ROOT / "data" / "books" / "ocr_results" / tag
    if output.exists() or review.exists():
        raise RagError("同じ画像のOCR下書きがすでにあります。既存の確認用ファイルを開いてください。")
    output.parent.mkdir(parents=True, exist_ok=True)
    raw_output.mkdir(parents=True, exist_ok=True)
    records, notes = [], [f"# {title}：OCRの読み取り結果", "", "まだ資料として登録していません。原本と照合してください。", "",
                           "画像番号はファイル名順の仮番号です。本のページ番号ではありません。", ""]
    for sequence, (path, digest) in enumerate(zip(files, hashes), 1):
        try:
            raw = await asyncio.wait_for(recognize_image(path), timeout=90)
        except RagError:
            raise
        except (TimeoutError, OSError, ValueError):
            raise RagError(f"画像 {path.name} の文字を読み取れませんでした。画像の形式やサイズを確認してください。") from None
        (raw_output / f"{sequence:04d}.json").write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
        # OCRが付けた改行を残す。読み順・固有名詞を推測で修正しない。
        text = "\n".join(line["text"] for line in raw["lines"])
        records.extend(make_records(text, title, path.name, sequence, digest, source_url))
        notes.extend([f"## 画像 {sequence}：{path.name}", "", f"[原画像を開く]({path.resolve().as_posix()})", "",
                      text or "【文字を読み取れませんでした】", ""])
        report(f"読み取り：{sequence}/{len(files)} {path.name}（{len(text)}文字）")
    output.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), encoding="utf-8")
    review.write_text("\n".join(notes), encoding="utf-8")
    return output, review, len(records)
