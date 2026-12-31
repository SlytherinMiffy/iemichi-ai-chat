"""資料をSQLiteに保存し、日本語の文字のまとまりで検索する。外部通信はしない。"""

from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import unicodedata

from conversation import FIRST_NAMES
from corpus import ROOT, iter_index_records, validate_record
from sarashina import RagError


DATABASE = ROOT / "data" / "index" / "knowledge.sqlite3"
VERSION = "char23-bm25-v1"
SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id TEXT NOT NULL UNIQUE, payload TEXT NOT NULL, digest TEXT NOT NULL,
    title_terms TEXT NOT NULL, body_terms TEXT NOT NULL
);
CREATE VIRTUAL TABLE IF NOT EXISTS documents_fts USING fts5(
    title_terms, body_terms, content='documents', content_rowid='rowid'
);
CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS documents_insert AFTER INSERT ON documents BEGIN
    INSERT INTO documents_fts(rowid, title_terms, body_terms)
    VALUES (new.rowid, new.title_terms, new.body_terms);
END;
CREATE TRIGGER IF NOT EXISTS documents_delete AFTER DELETE ON documents BEGIN
    INSERT INTO documents_fts(documents_fts, rowid, title_terms, body_terms)
    VALUES ('delete', old.rowid, old.title_terms, old.body_terms);
END;
CREATE TRIGGER IF NOT EXISTS documents_update AFTER UPDATE ON documents BEGIN
    INSERT INTO documents_fts(documents_fts, rowid, title_terms, body_terms)
    VALUES ('delete', old.rowid, old.title_terms, old.body_terms);
    INSERT INTO documents_fts(rowid, title_terms, body_terms)
    VALUES (new.rowid, new.title_terms, new.body_terms);
END;
"""


class NoSearchWords(RagError):
    """「あ」や「教えて」だけのように、検索する言葉が入っていない。"""


def tokens(text):
    text = unicodedata.normalize("NFKC", text).lower()
    text = "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in text)
    # 文末・空白をまたいだ文字の組み合わせは作らない。
    for segment in re.findall(r"[^\W_]+", text, flags=re.UNICODE):
        for n in (2, 3):
            for i in range(len(segment) - n + 1):
                yield segment[i:i + n]


# 質問の言い回しだけの文字の組。中身のない言葉で、文字の崩れたページに当たるのを防ぐため、検索に使わない。
_PHRASING = set(tokens("なのですか なんですか でしたか したのか していたの しているの されていたの があったの にあるの はどこに どこにあるの どこでなに "
                       "はだれが はいつなの はなにが ってなに ってどんな はどんな はどうして どうなったの はどうやって だったの どれくらい どのくらい のことを のかな"))
# 質問の言葉と、資料での書き方が違うもの。左の言葉が質問にあれば、右の言葉でも探す。
_ALSO = (
    (r"狐|[きぎキギ][つツ][ねネ]", "白狐 白きつね 白ぎつね 子狐 仔狐 子きつね 子ぎつね きつね ぎつね"),
    (r"亡くな|死去|死亡|自害|自刃|戦死", "亡くな 死去 死亡 自害 自刃 戦死"),
    (r"紋|マーク", "之定紋 定紋 御紋 家紋 紋所"),
    (r"墓", "の墓 墓所 墓域 御廟谷"),
    (r"屋敷", "富樫館 館跡 一辺"),
    (r"(?:名前|地名)の(?:由来|いわれ)", "とよばれていた 呼ばれていた とあらため と改め"),
    (r"名字|苗字|姓の|どこから来|始まり|はじまり", "を祖先とする の始まり 先祖 流れをくむ と称した"),
    (r"子孫|末裔", "先祖としています 子孫にあたる 末裔 現存"),
    (r"子ども|子供|息子|むすこ", "人の男子 次男 二男 が継ぎ"),
    (r"父|おとうさん|パパ|両親", "之嫡子 嫡子である の嫡子 其の子"),
    (r"家通(?:さん|様)?の(?:お?父|おとうさん|パパ|両親)", "信家 系線"),
    (r"(?:最初|初めて|はじめて|初代)[^。？?]{0,8}守護|守護[^。？?]{0,10}(?:最初|初めて|はじめて|初代)", "富樫氏最初の守護 初めて加賀の守護 守護に任命"),
    (r"最後の(?:当主|殿|人)", "富樫氏最後の守護 最後の守護となった"),
    (r"何代", "二十四代 二十四世 政親 連綿"),
    (r"家通(?:さん|様)?(?:って|は|とは|というのは)?[、 ]*(?:どんな|どういう|どのような)(?:人|武士|武将)", "に活躍した 勇敢で力持ち 勇将家通"),
    (r"一揆.{0,6}(?:起|おき|おこ|始|はじ)", "一揆がおこ 一揆が起こ 蜂起"),
    (r"どこで[^。？?]{0,6}見|[飾か]ざって|飾って|展示|博物館|資料館", "展示されています 公開されています 紹介されています 資料パネル 郷土資料館 歴史館"),
)


def query_match(question):
    """原文を変えず、書き方の違う言葉を補い、指定された人物の取り違えを減らす。"""
    normalized = unicodedata.normalize("NFKC", question)
    # 家通を指す表記を検索内でそろえ、広い姓の一致が個別の質問を押し流さないようにする。
    normalized = re.sub(r"(?:[富冨]樫|とがし|トガシ)?(?:家通|いえみち|イエミチ)", "家通", normalized)
    # 定型的な依頼表現を検索語から外す。本文や一文字の助詞は書き換えない。
    content = re.sub(r"教えて(?:ください|下さい)?|説明して(?:ください|下さい)?|どのような|どのように|どんな|どういう|"
                     r"について|に関して|に関する|ありませんか|ありましたか|ありますか|でしょうか|でしたか|ですか|ましたか|ますか|ください", " ", normalized)
    words = list(tokens(content))
    # 富樫／冨樫は検索時だけ両方の候補を探す。本文は元の表記のまま残す。
    if "富樫" in normalized or "冨樫" in normalized:
        words.extend(tokens(content.replace("富樫", "冨樫")))
        words.extend(tokens(content.replace("冨樫", "富樫")))
    words = [word for word in words if word not in _PHRASING and not re.search(r"[何誰]", word)] or words
    for asked, written in _ALSO:
        if re.search(asked, normalized):
            words.extend(tokens(written))
    words = list(dict.fromkeys(words))
    if not words:
        raise NoSearchWords("検索する言葉を2文字以上で入力してください。")
    quoted = lambda word: '"' + word.replace('"', '""') + '"'
    match = "(" + " OR ".join(quoted(word) for word in words) + ")"
    # 現段階の主対象人物。読み間違いで人物名が欠けた本文は検索から漏れる可能性がある。
    focus = [name for name in (*FIRST_NAMES, "館跡") if name in normalized]
    if focus:
        match += " AND " + " AND ".join(quoted(name) for name in focus)
    return match


def open_existing(path):
    if not Path(path).is_file():
        raise RagError("検索用データベースがありません。先にbuildを実行してください。")
    # 読み取り専用で開く。findからデータベースを作成・変更しない。
    return sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)


def check_version(db):
    row = db.execute("SELECT value FROM metadata WHERE key='version'").fetchone()
    if row is None or row[0] != VERSION:
        raise RagError("検索用データベースの準備が完了していません。buildを実行してください。")


def sync_index(records=None, path=DATABASE, allow_unreviewed=False):
    """追加・変更分を更新し、登録から外れた文章を削除する。失敗時は全体を元に戻す。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if records is None:
        records = iter_index_records()
        allow_unreviewed = True
    added = updated = unchanged = 0
    try:
        with closing(sqlite3.connect(path)) as db:
            db.executescript(SCHEMA)
            with db:
                old_version = db.execute("SELECT value FROM metadata WHERE key='version'").fetchone()
                if old_version and old_version[0] != VERSION:
                    raise RagError("検索方式が変更されています。データベースを退避してからbuildしてください。")
                db.execute("CREATE TEMP TABLE seen (id TEXT PRIMARY KEY)")
                for record in records:
                    validate_record(record, allow_unreviewed=allow_unreviewed)
                    try:
                        db.execute("INSERT INTO seen(id) VALUES (?)", (record["id"],))
                    except sqlite3.IntegrityError:
                        raise RagError("同じ資料番号が重複しています。登録するファイルを確認してください。") from None
                    payload = json.dumps(record, ensure_ascii=False, sort_keys=True, allow_nan=False)
                    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
                    old = db.execute("SELECT digest FROM documents WHERE id=?", (record["id"],)).fetchone()
                    if old and old[0] == digest:
                        unchanged += 1
                        continue
                    db.execute("""INSERT INTO documents(id, payload, digest, title_terms, body_terms)
                        VALUES (?, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET
                        payload=excluded.payload, digest=excluded.digest,
                        title_terms=excluded.title_terms, body_terms=excluded.body_terms""",
                        (record["id"], payload, digest, " ".join(tokens(record["title"])), " ".join(tokens(record["text"]))))
                    if old:
                        updated += 1
                    else:
                        added += 1
                removed = db.execute("DELETE FROM documents WHERE id NOT IN (SELECT id FROM seen)").rowcount
                for key, value in (("version", VERSION), ("built_at", datetime.now(timezone.utc).isoformat())):
                    db.execute("INSERT INTO metadata(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))
                total = db.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
        return {"added": added, "updated": updated, "unchanged": unchanged, "removed": removed, "total": total}
    except (sqlite3.Error, ValueError, TypeError):
        raise RagError("データベースの更新に失敗しました。これまで登録した内容は更新前の状態に戻しています。") from None


def find(question, limit=3, kind=None, path=DATABASE, trusted_only=False, source=None, web_only=False):
    if not isinstance(question, str) or not question.strip() or len(question.strip()) > 300:
        raise RagError("質問は1〜300文字で入力してください。")
    if type(limit) is not int or not 1 <= limit <= 20:
        raise RagError("表示件数は1〜20件で指定してください。")
    # 入力文を検索命令として実行しない。文字ごとに引用し、SQLにはパラメータとして渡す。
    match = query_match(question)
    try:
        with closing(open_existing(path)) as db:
            check_version(db)
            sql = """SELECT d.payload, bm25(documents_fts, 1.5, 1.0) AS rank
                FROM documents_fts JOIN documents d ON d.rowid=documents_fts.rowid
                WHERE documents_fts MATCH ?"""
            parameters = [match]
            if web_only:
                sql += " AND json_extract(d.payload, '$.origin') = 'web'"
            if trusted_only:
                sql += " AND COALESCE(json_extract(d.payload, '$.reviewed'), 1) != 0 AND json_extract(d.payload, '$.kind') != '要確認'"
            if source:
                sql += " AND json_extract(d.payload, '$.source_title') = ?"
                parameters.append(source)
            if kind:
                sql += " AND json_extract(d.payload, '$.kind') = ?"
                parameters.append(kind)
            sql += " ORDER BY rank, d.id LIMIT ?"
            parameters.append(limit)
            rows = db.execute(sql, parameters).fetchall()
            return [{"record": json.loads(payload), "score": -rank} for payload, rank in rows]
    except (sqlite3.Error, ValueError):
        raise RagError("検索用データベースを読み取れません。buildで作り直してください。") from None


def statistics(path=DATABASE):
    if not Path(path).is_file():
        return {"ready": False, "chunks": 0, "sources": 0, "ocr_unreviewed": 0, "built_at": ""}
    try:
        with closing(open_existing(path)) as db:
            check_version(db)
            count = db.execute("SELECT COUNT(*), COUNT(DISTINCT json_extract(payload, '$.source_title')) FROM documents").fetchone()
            unreviewed = db.execute("SELECT COUNT(*) FROM documents WHERE json_extract(payload, '$.reviewed') = 0").fetchone()[0]
            built = db.execute("SELECT value FROM metadata WHERE key='built_at'").fetchone()
            return {"ready": True, "chunks": count[0], "sources": count[1], "ocr_unreviewed": unreviewed, "built_at": built[0]}
    except sqlite3.Error:
        raise RagError("検索用データベースの状態を確認できません。buildを実行してください。") from None
