"""ZIP内の書籍画像を展開し、再開可能なOCRと出典付きの検索用本文を作る。"""

import asyncio
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import stat
import zipfile

from corpus import ROOT
from image_ocr import recognize_image, make_records
from sarashina import RagError


IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}
NORMALIZATION_VERSION = "cjk-spaces-v1"


def file_hash(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_suffix(path.suffix + ".pending")
    pending.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    pending.replace(path)


def natural_key(value):
    return tuple((0, int(p)) if p.isdigit() else (1, p.casefold())
                 for p in re.split(r"(\d+)", value))


def member_name(info):
    name = info.filename
    if not info.flag_bits & 0x800:
        try:
            name = name.encode("cp437").decode("cp932")
        except (UnicodeError, LookupError):
            pass
    return name.replace("\\", "/")


def validate_member(info):
    name = member_name(info)
    path = PurePosixPath(name)
    if (path.is_absolute() or ".." in path.parts or ":" in name
            or "\x00" in name or stat.S_ISLNK(info.external_attr >> 16)):
        raise RagError("ZIPに安全に展開できないパスが含まれています。")
    if info.flag_bits & 1:
        raise RagError("暗号化されたZIPには対応していません。")
    if info.file_size > 100 * 1024 * 1024:
        raise RagError("ZIP内に100MBを超えるファイルがあります。")
    return name


def extract_archive(archive, root=ROOT, report=print):
    archive, root = Path(archive).resolve(), Path(root)
    digest = file_hash(archive)
    title = archive.stem
    book_id = hashlib.sha256(title.encode("utf-8")).hexdigest()[:16]
    folder = root / "data" / "books" / ("zip-" + book_id)
    manifest_path = folder / "manifest.json"
    previous = {}
    if manifest_path.exists():
        previous = json.loads(manifest_path.read_text(encoding="utf-8"))
        if previous["archive_hash"] != digest:
            raise RagError("同名のZIPの内容が変わっています。別名にして取り込んでください。")
    previous_rotations = {entry["image_hash"]: entry["ocr_rotation_override"]
                          for entry in previous.get("images", []) if "ocr_rotation_override" in entry}
    images, skipped, seen = [], [], {}
    with zipfile.ZipFile(archive) as source:
        members = [(validate_member(info), info) for info in source.infolist()]
        if sum(info.file_size for _, info in members) > 5 * 1024**3 or len(members) > 20000:
            raise RagError("ZIPの展開後のサイズかファイル数が上限を超えています。")
        for name, info in sorted(members, key=lambda pair: natural_key(pair[0])):
            if info.is_dir():
                continue
            suffix = PurePosixPath(name).suffix.lower()
            if suffix not in IMAGE_SUFFIXES or "__MACOSX" in PurePosixPath(name).parts or PurePosixPath(name).name.startswith("._"):
                skipped.append(name)
                continue
            # 出力名はZIP内のパスから独立させる。原本名と順序は一覧に残す。
            data = source.read(info)  # ZIPのCRCもここで検査される。
            image_hash = hashlib.sha256(data).hexdigest()
            image = folder / "images" / (image_hash + suffix)
            image.parent.mkdir(parents=True, exist_ok=True)
            if not image.exists() or file_hash(image) != image_hash:
                temporary = image.with_suffix(suffix + ".pending")
                temporary.write_bytes(data)
                temporary.replace(image)
            sequence = len(images) + 1
            images.append({"sequence": sequence, "archive_member": name,
                           "image_hash": image_hash, "bytes": len(data),
                           "image_path": image.relative_to(root).as_posix(),
                           "duplicate_of": seen.get(image_hash)})
            if image_hash in previous_rotations:
                images[-1]["ocr_rotation_override"] = previous_rotations[image_hash]
            seen.setdefault(image_hash, sequence)
    manifest = {"book_id": book_id, "title": title, "archive_path": str(archive),
                "archive_hash": digest, "images": images, "skipped": skipped,
                "image_count": len(images), "unique_images": len(seen),
                "ocr_rotation": previous.get("ocr_rotation", 0),
                "order_note": "元のファイル名を数字順に並べた仮の画像番号。本のページ番号は未確認。"}
    write_json(manifest_path, manifest)
    report(f"展開：{title}／画像{len(images)}枚／同一画像の重複{len(images) - len(seen)}枚", flush=True)
    return manifest_path, manifest


def normalize_ocr(text):
    # 日本語の文字の間にOCRが入れた横空白だけを除く。改行や読み順、誤字は直さない。
    cjk = r"\u3000-\u30ff\u3400-\u9fff\uf900-\ufaff\uff01-\uffef0-9"
    return re.sub(rf"(?<=[{cjk}])[^\S\r\n]+(?=[{cjk}])", "", text).strip()


async def ingest_archive(archive, root=ROOT, report=print, rotation=None, rotation_overrides=None):
    root = Path(root)
    manifest_path, manifest = extract_archive(archive, root, report)
    rotation = manifest["ocr_rotation"] if rotation is None else rotation
    if type(rotation) is not int or rotation not in (0, 90, 180, 270):
        raise RagError("OCRの回転角度は0、90、180、270で指定してください。")
    manifest["ocr_rotation"] = rotation
    for sequence, angle in (rotation_overrides or {}).items():
        if (type(sequence) is not int or not 1 <= sequence <= len(manifest["images"])
                or type(angle) is not int or angle not in (0, 90, 180, 270)):
            raise RagError("画像番号と回転角度を確認してください。")
        manifest["images"][sequence - 1]["ocr_rotation_override"] = angle
    write_json(manifest_path, manifest)
    cache = root / "data" / "books" / "ocr_cache"
    output = root / "data" / "ocr_corpus" / (manifest["book_id"] + ".jsonl")
    output.parent.mkdir(parents=True, exist_ok=True)
    pending = output.with_suffix(".pending")
    count = reused = 0
    failures, empty, completed_hashes = [], [], set()
    try:
        with pending.open("w", encoding="utf-8") as handle:
            for entry in manifest["images"]:
                sequence, digest = entry["sequence"], entry["image_hash"]
                if digest in completed_hashes:
                    continue
                image_rotation = entry.get("ocr_rotation_override", rotation)
                if type(image_rotation) is not int or image_rotation not in (0, 90, 180, 270):
                    raise RagError("画像一覧の回転角度を確認してください。")
                rotation_tag = f"-r{image_rotation}" if image_rotation else ""
                raw_path = cache / (digest + rotation_tag + ".json")
                raw = None
                if raw_path.exists():
                    try:
                        candidate = json.loads(raw_path.read_text(encoding="utf-8"))
                        if candidate.get("image_hash") == digest and isinstance(candidate.get("text"), str):
                            raw = candidate
                            reused += 1
                    except (ValueError, OSError):
                        pass
                if raw is None:
                    try:
                        raw = await asyncio.wait_for(recognize_image(root / entry["image_path"], rotation=image_rotation), timeout=90)
                        raw["image_hash"] = digest
                        write_json(raw_path, raw)
                    except (TimeoutError, OSError, ValueError, RagError) as error:
                        failures.append({"sequence": sequence, "member": entry["archive_member"], "error": str(error)})
                        report(f"読取失敗：{manifest['title']}／画像{sequence} {error}", flush=True)
                        continue
                raw_text = "\n".join(line["text"] for line in raw.get("lines", [])) or raw["text"]
                text = normalize_ocr(raw_text)
                if not text:
                    empty.append(sequence)
                records = make_records(text, manifest["title"], entry["archive_member"], sequence, digest)
                for record in records:
                    record["id"] = f"book-{manifest['book_id']}-" + record["id"]
                    record.pop("raw_text", None)
                    record.update({"ingestion_status": "ocr_unreviewed", "source_archive": Path(archive).name,
                                   "archive_hash": manifest["archive_hash"], "archive_member": entry["archive_member"],
                                   "source_image_path": entry["image_path"],
                                   "ocr_raw_file": raw_path.relative_to(root).as_posix(),
                                   "ocr_rotation": image_rotation,
                                   "normalization": NORMALIZATION_VERSION})
                    handle.write(json.dumps(record, ensure_ascii=False) + "\n")
                    count += 1
                completed_hashes.add(digest)
                if sequence % 5 == 0 or sequence == len(manifest["images"]):
                    report(f"OCR：{manifest['title']} {sequence}/{len(manifest['images'])}枚／本文{count}件／再利用{reused}枚", flush=True)
        # 未処理画像を残す場合、以前の完成版を不完全な版で置き換えない。
        if failures:
            raise RagError(f"{len(failures)}枚の読み取りに失敗しました。同じコマンドで再開できます。")
        pending.replace(output)
    finally:
        manifest["ocr"] = {"processed": len(completed_hashes), "chunks": count,
                           "empty_images": empty, "failures": failures, "cache_reused": reused,
                           "finished_at": datetime.now(timezone.utc).isoformat(),
                           "status": "complete" if not failures and len(completed_hashes) == manifest["unique_images"] else "incomplete",
                           "corpus_path": output.relative_to(root).as_posix(), "reviewed": False}
        write_json(manifest_path, manifest)
    return manifest


async def ingest_folder(folder, root=ROOT, report=print, rotations=None):
    archives = sorted(Path(folder).glob("*.zip"))
    if not archives:
        raise RagError("指定フォルダーにZIPファイルがありません。")
    summaries = []
    for archive in archives:
        summaries.append(await ingest_archive(archive, root, report, (rotations or {}).get(archive.stem)))
    return summaries


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(ingest_folder(sys.argv[1]))
