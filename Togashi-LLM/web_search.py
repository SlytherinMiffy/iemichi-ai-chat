"""ネットを検索して、見つけたページの題名・URL・本文の一部を受け取る。富樫家と関係のない質問にだけ使う（general.py）。

検索サービスKeenableの、登録もキーもいらない窓口を使う。検索できるのは1時間に1000回まで。
送った検索の言葉は先方に記録されるため、電話番号やメールアドレスなどが入っていたら検索しない。
TOGASHI_WEB_SEARCH=0 で起動すると検索せず、Sarashinaの知識だけで答える（変更前後の比較用）。
"""
import json
import os
import re
import unicodedata
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener

from connections import NoRedirect

ENDPOINT = "https://api.keenable.ai/v1/search/public"
MAX_PAGES, MAX_TEXT, MAX_BYTES, TIMEOUT = 5, 900, 512 * 1024, 5
# だれでも書きこめて、まちがいや子どもに見せにくい内容が混ざりやすいサイト。
EXCLUDED = ("x.com", "twitter.com", "facebook.com", "instagram.com", "threads.com", "tiktok.com", "youtube.com", "youtu.be",
            "pinterest.com", "pinterest.jp", "reddit.com", "quora.com", "5ch.net", "2ch.sc", "girlschannel.net", "togetter.com",
            "chiebukuro.yahoo.co.jp", "okwave.jp", "oshiete.goo.ne.jp")
# メールアドレス、電話番号、郵便番号、番地、URL
_PERSONAL = re.compile(r"[\w.+-]+@[\w-]+\.\w|(?<!\d)0\d{1,4}[- ]?\d{1,4}[- ]?\d{4}(?!\d)|〒|(?<!\d)\d{3}-\d{4}(?!\d)|"
                       r"\d(?:丁目|番地)|(?<![\d-])\d{1,3}-\d{1,3}-\d{1,3}(?![\d-])|https?://")


def enabled():
    return os.environ.get("TOGASHI_WEB_SEARCH", "1") != "0"


def _plain(text):
    """画像・リンク・表・見出しの記号を外して、文だけにする。"""
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"https?://\S+|[*#`|]+|-{3,}", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _page(row):
    url = urlsplit(row["url"])
    title, text = _plain(row["title"])[:80], _plain(row["snippet"])[:MAX_TEXT]
    if url.scheme != "https" or not url.hostname or not title or not text:
        return None
    return {"title": title, "url": row["url"], "site": url.hostname.removeprefix("www."),
            "date": (row.get("published_at") or "")[:10], "text": text}


def search(words, purpose):
    """見つけたページを、関係の深い順に返す。見つからないとき、つながらないときは空。"""
    if not words.strip() or _PERSONAL.search(unicodedata.normalize("NFKC", f"{words} {purpose}")):
        return []
    body = {"query": words[:200], "objective": purpose[:500] + "日本語で書かれたページがほしい。",
            "max_results": MAX_PAGES, "snippet_max_length": MAX_TEXT,
            "moderation": "strict", "disable_cards": True, "exclude_domains": EXCLUDED}
    request = Request(ENDPOINT, data=json.dumps(body, ensure_ascii=False).encode(), headers={
        "Content-Type": "application/json", "Accept": "application/json",
        "User-Agent": "EducationalChatPrototype/1.0", "X-Keenable-Title": "Educational chat prototype"})
    try:
        with build_opener(NoRedirect()).open(request, timeout=TIMEOUT) as response:
            raw = response.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            return []
        return [page for page in map(_page, json.loads(raw)["results"]) if page]
    except (HTTPError, URLError, OSError, ValueError, KeyError, TypeError, AttributeError):
        return []
