"""公開Webページから本文と出典を保存する。画像のOCRやリンク先の巡回はしない。"""

from datetime import datetime, timezone
import hashlib
import ipaddress
import json
from pathlib import Path
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

from corpus import ROOT, iter_index_records
from ingest_pdf import chunks
from knowledge_store import DATABASE, sync_index
from sarashina import RagError


MAX_HTML_BYTES = 3 * 1024 * 1024
USER_AGENT = "TogashiRAG/0.1 (educational document retrieval)"
PROJECT_URL = "https://www.city.nonoichi.lg.jp/soshiki/9/64041.html"
HISTORY_URL = "https://www.city.nonoichi.lg.jp/soshiki/37/64613.html"
PROFILES = {
    PROJECT_URL: {
        "富樫家通（とがしいえみち）": "人物紹介",
        "稲荷の白きつね（いなりのしろきつね）": "伝承",
        "富樫家通・稲荷の白きつね物語": "伝承",
    },
    HISTORY_URL: {"富樫氏の歴史": "資料紹介", "市内の富樫氏に関する名所など": "資料紹介"},
}


def canonical_url(value):
    try:
        p = urllib.parse.urlsplit(value.strip())
        if (p.scheme not in ("http", "https") or not p.hostname or p.username or p.password
                or p.port not in (None, 80, 443)):
            raise ValueError
        host = p.hostname.encode("idna").decode("ascii").lower()
        if host == "localhost" or host.endswith(".localhost"):
            raise ValueError
        try:
            if not ipaddress.ip_address(host).is_global:
                raise ValueError
        except ValueError as exc:
            # IP文字列なら非公開アドレスを拒否する。通常のドメインはDNS検査へ進む。
            if re.fullmatch(r"[0-9.]+", host) or ":" in host:
                raise ValueError from exc
        authority = f"[{host}]" if ":" in host else host
        if p.port and p.port != (443 if p.scheme == "https" else 80):
            authority += f":{p.port}"
        return urllib.parse.urlunsplit((p.scheme, authority, p.path or "/", p.query, ""))
    except (ValueError, TypeError, AttributeError, UnicodeError):
        raise RagError("公開されたhttpまたはhttpsのURLを指定してください。") from None


def validate_public_host(url):
    host = urllib.parse.urlsplit(canonical_url(url)).hostname
    try:
        addresses = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except OSError:
        raise RagError(f"接続先の名前を確認できません：{host}") from None
    if not addresses or any(not ipaddress.ip_address(item[4][0]).is_global for item in addresses):
        raise RagError("PC内や非公開ネットワークのページは取り込めません。")


class PublicRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        newurl = canonical_url(urllib.parse.urljoin(request.full_url, newurl))
        validate_public_host(newurl)
        return super().redirect_request(request, fp, code, msg, headers, newurl)


def fetch_page(url, timeout=12):
    url = canonical_url(url)
    validate_public_host(url)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml", "Accept-Encoding": "identity"})
    try:
        with urllib.request.build_opener(PublicRedirect()).open(request, timeout=timeout) as response:
            content_type = response.headers.get_content_type()
            if content_type not in ("text/html", "application/xhtml+xml"):
                raise RagError("HTMLのページではありません。PDFや画像は今回のWeb取り込みには含めません。")
            if int(response.headers.get("Content-Length", "0")) > MAX_HTML_BYTES:
                raise RagError("ページのサイズが3MBを超えています。")
            data = response.read(MAX_HTML_BYTES + 1)
            if len(data) > MAX_HTML_BYTES:
                raise RagError("ページのサイズが3MBを超えています。")
            final_url = canonical_url(response.geturl())
            charset = response.headers.get_content_charset()
            return {"url": final_url, "data": data, "charset": charset}
    except urllib.error.HTTPError as exc:
        raise RagError(f"Webページを取得できませんでした（HTTP {exc.code}）。") from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise RagError("Webページに接続できませんでした。接続先や通信状況を確認してください。") from None
    except ValueError:
        raise RagError("Webページの応答形式を読み取れませんでした。") from None


def urls_from_docx(path):
    """リンク設定されたURLと、本文に文字で書かれたURLの両方を読む。"""
    path = Path(path)
    if path.suffix.lower() != ".docx":
        raise RagError("リンク一覧のdocxファイルを指定してください。")
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    found = []
    try:
        with zipfile.ZipFile(path) as archive:
            for name in ("word/document.xml", "word/_rels/document.xml.rels"):
                if name in archive.namelist() and archive.getinfo(name).file_size > 20 * 1024 * 1024:
                    raise RagError("リンク一覧のWord文書が大きすぎます。")
            document = ET.fromstring(archive.read("word/document.xml"))
            for paragraph in document.findall(".//w:p", ns):
                text = "".join(element.text or "" for element in paragraph.findall(".//w:t", ns))
                found.extend(re.findall(r'https?://[^\s<>「」]+', text))
            if "word/_rels/document.xml.rels" in archive.namelist():
                relations = ET.fromstring(archive.read("word/_rels/document.xml.rels"))
                found.extend(item.get("Target", "") for item in relations
                             if item.get("Type", "").endswith("/hyperlink") and item.get("TargetMode") == "External")
    except (zipfile.BadZipFile, ET.ParseError, KeyError):
        raise RagError("Wordファイルの本文かリンク一覧を読み取れませんでした。") from None
    urls = []
    for url in found:
        if not url.startswith(("http://", "https://")):
            continue
        url = canonical_url(url.rstrip("。、）)\"'"))
        if url not in urls:
            urls.append(url)
    if not urls:
        raise RagError("WordファイルにWebページのURLが見つかりませんでした。")
    return urls


def clean_text(value):
    return re.sub(r"\s+", " ", value.replace("\u200b", "").replace("\ufeff", "")).strip()


def extract_page(data, charset=None):
    try:
        from lxml import html
    except ImportError:
        raise RagError("Web本文の読み取りにはlxmlが必要です。requirements.txtを確認してください。") from None
    if charset:
        try:
            data = data.decode(charset)
        except (LookupError, UnicodeError):
            raise RagError("Webページの文字コードを読み取れませんでした。") from None
    try:
        tree = html.fromstring(data, parser=html.HTMLParser(no_network=True))
    except (ValueError, TypeError):
        raise RagError("WebページのHTMLを読み取れませんでした。") from None
    from museum_extract import extract_museum_page
    museum_page = extract_museum_page(tree)
    if museum_page is not None:
        return museum_page
    titles = tree.xpath("//h1|//title")
    title = next((clean_text(e.text_content()) for e in tree.xpath("//h1") if clean_text(e.text_content())), "")
    title = title or next((clean_text(e.text_content()) for e in titles if clean_text(e.text_content())), "Web資料")
    # この自治体の本文領域を優先。汎用ページではarticle/main/bodyを順に選ぶ。
    candidates = [e for e in tree.iter() if e.get("id") in ("main_body", "main-content", "main_content")]
    candidates = candidates or tree.xpath("//article|//main") or tree.xpath("//body") or [tree]
    body = candidates[0]
    for element in list(body.iterdescendants()):
        if (element.tag in ("script", "style", "noscript", "nav", "aside", "header", "footer", "form", "iframe", "svg", "rt", "rp")
                or element.get("hidden") is not None or element.get("aria-hidden") == "true"
                or "display:none" in (element.get("style") or "").replace(" ", "").lower()):
            if element.getparent() is not None:
                element.drop_tree()
    headings = {f"h{i}" for i in range(1, 7)}
    blocks = {"p", "li", "dt", "dd", "tr", "pre", "blockquote", "figcaption"}
    stack, paragraphs, sections = [(1, title)], [], []

    def flush():
        if paragraphs:
            path = list(dict.fromkeys(text for _, text in stack))
            sections.append({"heading": path[-1], "heading_path": path, "text": "\n\n".join(paragraphs)})
            paragraphs.clear()

    for element in body.iter():
        if element.tag in headings:
            text = clean_text(element.text_content())
            if text:
                flush()
                level = int(element.tag[1])
                stack[:] = [(rank, name) for rank, name in stack if rank < level]
                stack.append((level, text))
        elif element.tag in blocks and not any(a.tag in blocks for a in element.iterancestors() if a is not body):
            # 表ではセルの境を残す。行と値が混ざって1語になるのを防ぐ。
            text = (" | ".join(value for c in element if c.tag in ("td", "th") if (value := clean_text(c.text_content())))
                    if element.tag == "tr" else clean_text(element.text_content()))
            if text and not text.startswith(("Ⓒ", "©")):
                paragraphs.append(text)
    flush()
    if not sections:
        text = clean_text(body.text_content())
        if text:
            sections = [{"heading": title, "heading_path": [title], "text": text}]
    return {"title": title, "sections": sections, "images": len(body.xpath(".//img"))}


def page_records(page, url, retrieved_at, digest, raw_file, sections=None, kind=None, requested_url=None):
    profile = PROFILES.get(url, {})
    selected = sections if sections is not None else list(profile)
    available = {heading for section in page["sections"] for heading in section["heading_path"]}
    if selected and any(heading not in available for heading in selected):
        raise RagError("指定した見出しがページにありません。見出しの変更を確認してください。")
    chosen = [s for s in page["sections"] if not selected or any(h in s["heading_path"] for h in selected)]
    if selected and not chosen:
        raise RagError("指定した見出しがページにありません。見出しの変更を確認してください。")
    records = []
    url_tag = hashlib.sha256((requested_url or url).encode("utf-8")).hexdigest()[:16]
    occurrences = {}
    for section in chosen:
        identity = " / ".join(section["heading_path"])
        occurrences[identity] = occurrences.get(identity, 0) + 1
        section_tag = hashlib.sha256(f"{identity}|{occurrences[identity]}".encode("utf-8")).hexdigest()[:12]
        section_kind = kind or profile.get(section["heading"], "資料紹介")
        for number, text in enumerate(chunks(section["text"]), 1):
            records.append({"id": f"web-{url_tag}-{section_tag}-c{number}", "title": identity,
                            "text": text, "raw_text": text, "kind": section_kind,
                            "source_title": page["title"], "source_url": url,
                            "section_title": section["heading"], "origin": "web",
                            "ingestion_status": "web_imported", "reviewed_by_human": False,
                            "extraction_method": "HTML本文の自動抽出", "retrieved_at": retrieved_at,
                            "content_hash": digest, "raw_source_file": raw_file})
            from museum_extract import source_notes_for, source_conflicts_for
            notes = source_notes_for(url, text)
            if notes:
                records[-1]["source_notes"] = notes
                records[-1]["source_conflicts"] = source_conflicts_for(url, text)
    if not records:
        raise RagError("本文の文字を取得できません。画像やJavaScriptで表示されるページは別の対応が必要です。")
    return records


def atomic_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_suffix(path.suffix + ".pending")
    pending.write_text(text, encoding="utf-8")
    pending.replace(path)


def import_url(url, sections=None, kind=None, root=ROOT, database=None, fetcher=None):
    root = Path(root)
    url = canonical_url(url)
    response = (fetcher or fetch_page)(url)
    page = extract_page(response["data"], response.get("charset"))
    digest = hashlib.sha256(response["data"]).hexdigest()
    tag = hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]
    folder = root / "data" / "web_snapshots" / tag
    manifest_path = folder / "manifest.json"
    previous = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    now = datetime.now(timezone.utc).isoformat()
    retrieved = previous.get("retrieved_at", now) if previous.get("content_hash") == digest else now
    snapshot = folder / (digest + ".html")
    records = page_records(page, response["url"], retrieved, digest, snapshot.relative_to(root).as_posix(),
                           sections, kind, requested_url=url)
    corpus = root / "data" / "web" / (tag + ".jsonl")
    review = folder / "取得した本文.md"
    manifest = {"requested_url": url, "source_url": response["url"], "title": page["title"],
                "content_hash": digest, "retrieved_at": retrieved, "last_checked_at": now,
                "chunks": len(records), "sections": sorted(set(r["section_title"] for r in records)),
                "corpus_path": corpus.relative_to(root).as_posix(), "reviewed_by_human": False,
                "note": "HTMLの文字を自動抽出。画像内の文字・系図は未取得。内容を人が確認したという記録ではない。"}
    folder.mkdir(parents=True, exist_ok=True)
    if not snapshot.exists():
        snapshot.write_bytes(response["data"])
    backups = {p: p.read_bytes() if p.exists() else None for p in (corpus, manifest_path, review)}
    try:
        atomic_text(corpus, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records))
        atomic_text(manifest_path, json.dumps(manifest, ensure_ascii=False, indent=2))
        notes = [f"# {page['title']}", "", f"出典：{response['url']}", f"取得日時：{retrieved}", "",
                 "Web本文を自動抽出したものです。人による内容確認は未実施です。画像内の文字は取得していません。", ""]
        for row in records:
            notes.extend([f"## {row['section_title']}／{row['id']}", "", f"情報の種類：{row['kind']}", "", row["text"], ""])
        atomic_text(review, "\n".join(notes))
        summary = sync_index(iter_index_records(root), database or (DATABASE if root == ROOT else root / "data/index/knowledge.sqlite3"), allow_unreviewed=True)
    except Exception:
        for path, data in backups.items():
            if data is None:
                path.unlink(missing_ok=True)
            else:
                path.write_bytes(data)
        raise
    return {**manifest, "status": "imported", "index": summary, "review_path": str(review)}


def import_urls(urls, sections=None, kind=None, root=ROOT, report=print):
    urls = list(dict.fromkeys(canonical_url(url) for url in urls))
    results = []
    for i, url in enumerate(urls, 1):
        report(f"取得：{i}/{len(urls)} {url}", flush=True)
        try:
            result = import_url(url, sections, kind, root)
            report(f"保存：{result['title']}／本文{result['chunks']}件", flush=True)
        except (RagError, OSError) as exc:
            result = {"requested_url": url, "status": "failed", "message": str(exc)}
            report(f"未取得：{url}／{exc}", flush=True)
        results.append(result)
    output = Path(root) / "data" / "web_import_result.json"
    checked_at = datetime.now(timezone.utc)
    payload = json.dumps({"checked_at": checked_at.isoformat(), "results": results}, ensure_ascii=False, indent=2)
    run_tag = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:8]
    history = Path(root) / "data" / "web_runs" / (checked_at.strftime("%Y%m%dT%H%M%S") + "-" + run_tag + ".json")
    atomic_text(history, payload)
    atomic_text(output, payload)
    return results, output
