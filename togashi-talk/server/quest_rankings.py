"""富樫クエストの三つのゲームで、みんなの自己ベストを保存する。"""

from contextlib import closing
from http.cookies import CookieError, SimpleCookie
import json
import re
import secrets
import sqlite3
import unicodedata
from urllib.parse import parse_qs, urlsplit


CLEAR_SCORES = {"kaga": 22}  # この得点でクリア。同じ得点なら、早くクリアした人が上になる。
SCORE_LIMITS = {**{game: (0, score) for game, score in CLEAR_SCORES.items()},
                "tactics": (1, 100), "slash": (0, 86_400_000)}
RANKING_PATH = "/api/quest/rankings"
PLAYER_COOKIE = "togashi_quest_player"


class InvalidScore(ValueError):
    pass


def parse_score(data):
    if not isinstance(data, dict):
        raise InvalidScore
    game = data.get("game")
    name = data.get("name")
    score = data.get("score")
    tiebreak = data.get("tiebreak", 0)
    if not isinstance(game, str) or game not in SCORE_LIMITS or not isinstance(name, str):
        raise InvalidScore
    name = name.strip()
    if not 1 <= len(name) <= 20 or any(unicodedata.category(char)[0] == "C" for char in name):
        raise InvalidScore
    minimum, maximum = SCORE_LIMITS[game]
    if type(score) is not int or not minimum <= score <= maximum or type(tiebreak) is not int:
        raise InvalidScore
    if score == CLEAR_SCORES.get(game):
        if not 1 <= tiebreak <= 86_400_000:
            raise InvalidScore
    elif tiebreak != 0:
        raise InvalidScore
    return game, name, score, tiebreak


def player_key(browser, profile):
    """記録の持ち主。同じブラウザーでも、名前を切り替えれば別の人として数える。"""
    if not browser:
        return ""
    return f"{browser}:{profile}" if profile else browser


class Rankings:
    def __init__(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS quest_best (
                    game TEXT NOT NULL,
                    player TEXT NOT NULL,
                    name TEXT NOT NULL,
                    score INTEGER NOT NULL,
                    tiebreak INTEGER NOT NULL,
                    PRIMARY KEY (game, player)
                )
            """)

    def save(self, player, result):
        game, name, score, tiebreak = result
        comparison = ">" if game in CLEAR_SCORES else "<"
        with closing(sqlite3.connect(self.path)) as db, db:
            cursor = db.execute(f"""
                INSERT INTO quest_best (game, player, name, score, tiebreak)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(game, player) DO UPDATE SET
                    name = excluded.name, score = excluded.score, tiebreak = excluded.tiebreak
                WHERE excluded.score {comparison} quest_best.score
                    OR (excluded.score = quest_best.score AND excluded.tiebreak < quest_best.tiebreak)
            """, (game, player, name, score, tiebreak))
            return cursor.rowcount == 1

    def list(self, game, player=""):
        """上位20人の記録。player が渡されたら、その人の行に mine を付ける。"""
        direction = "DESC" if game in CLEAR_SCORES else "ASC"
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute(f"""
                SELECT player, name, score, tiebreak FROM quest_best WHERE game = ?
                ORDER BY score {direction}, tiebreak ASC, rowid ASC LIMIT 20
            """, (game,)).fetchall()
        entries = []
        previous = None
        rank = 0
        for index, (owner, name, score, tiebreak) in enumerate(rows, 1):
            if (score, tiebreak) != previous:
                rank = index
            entries.append({"rank": rank, "name": name, "score": score, "tiebreak": tiebreak,
                            **({"mine": True} if owner == player else {})})
            previous = (score, tiebreak)
        return entries


class RankingRequests:
    def player(self):
        """このブラウザーの番号と、使っている名前の番号。まだ番号がないブラウザーは None。"""
        profile = self.headers.get("X-Quest-Profile", "")
        if profile and not re.fullmatch(r"[a-f0-9]{32}", profile):
            raise InvalidScore
        try:
            browser = SimpleCookie(self.headers.get("Cookie", ""))[PLAYER_COOKIE].value
        except (CookieError, KeyError):
            browser = ""
        return browser if re.fullmatch(r"[a-f0-9]{32}", browser) else None, profile

    def do_GET(self):
        if urlsplit(self.path).path != RANKING_PATH:
            return super().do_GET()
        if not self.valid_host():
            return self.send(403, {"message": "接続先を確認してください。"})
        game = parse_qs(urlsplit(self.path).query).get("game", [""])[0]
        if game not in SCORE_LIMITS:
            return self.send(400, {"message": "ゲームを選択してください。"})
        try:
            return self.send(200, {"entries": self.server.rankings.list(game, player_key(*self.player()))})
        except InvalidScore:
            return self.send(400, {"message": "ランキングを読み込めませんでした。"})
        except sqlite3.Error:
            return self.send(503, {"message": "ランキングを読み込めませんでした。少し待ってから、もう一度読み込んでください。"})

    def do_POST(self):
        if self.path != RANKING_PATH:
            return super().do_POST()
        if not self.valid_host() or self.headers.get("Origin") != "http://" + self.headers.get("Host", ""):
            return self.send(403, {"message": "この画面から操作してください。"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 1024 or self.headers.get_content_type() != "application/json":
                raise InvalidScore
            browser, profile = self.player()
            result = parse_score(json.loads(self.rfile.read(length)))
        except (ValueError, UnicodeError):
            return self.send(400, {"message": "名前と記録を確かめて、もう一度登録してください。"})
        cookie = None
        if not browser:
            browser = secrets.token_hex(16)
            cookie = f"{PLAYER_COOKIE}={browser}; HttpOnly; SameSite=Strict; Path=/; Max-Age=31536000"
        try:
            improved = self.server.rankings.save(player_key(browser, profile), result)
            return self.send(200, {"improved": improved}, cookie=cookie)
        except sqlite3.Error:
            return self.send(503, {"message": "記録を保存できませんでした。少し待ってから、もう一度登録してください。"})
