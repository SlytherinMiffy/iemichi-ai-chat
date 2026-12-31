"""天気は履歴資料やLLMの記憶で補わず、時刻付きの公開APIデータから表示する。"""

from datetime import datetime, timedelta, timezone
import json
import math
import re
from time import monotonic
from urllib.parse import urlencode
from urllib.request import Request, build_opener

from connections import NoRedirect

FORECAST_URL = "https://api.open-meteo.com/v1/forecast?"
PLACES_URL = "https://geocoding-api.open-meteo.com/v1/search?"
MAX_BYTES = 512 * 1024
KEEP_SECONDS, KEEP_COUNT = 120, 64  # 同じ問い合わせの答えを取っておく秒数と、件数
JST = timezone(timedelta(hours=9))
DEFAULT = {"name": "石川県野々市市", "latitude": 36.53333, "longitude": 136.61667}
# Open-Meteo / GeoNamesの市の代表点。端末の位置情報ではない。
ALIASES = {
    "野々市": ("Nonoichi", "石川県", "石川県野々市市"),
    "ののいち": ("Nonoichi", "石川県", "石川県野々市市"),
    "金沢": ("Kanazawa", "石川県", "石川県金沢市"),
    "東京": ("Tokyo", "東京都", "東京都心"),
    "大阪": ("Osaka", "大阪府", "大阪市"),
    "京都": ("Kyoto", "京都府", "京都市"),
    "札幌": ("Sapporo", "北海道", "札幌市"),
    "名古屋": ("Nagoya", "愛知県", "名古屋市"),
    "横浜": ("Yokohama", "神奈川県", "横浜市"),
    "福岡": ("Fukuoka", "福岡県", "福岡市"),
    "仙台": ("Sendai", "宮城県", "仙台市"),
    "那覇": ("Naha", "沖縄県", "那覇市"),
}
CODES = {
    0: "晴れ", 1: "ほぼ晴れ", 2: "一部曇り", 3: "曇り", 45: "霧", 48: "着氷性の霧",
    51: "弱い霧雨", 53: "霧雨", 55: "強い霧雨", 56: "弱い着氷性の霧雨", 57: "強い着氷性の霧雨",
    61: "弱い雨", 63: "雨", 65: "強い雨", 66: "弱い着氷性の雨", 67: "強い着氷性の雨",
    71: "弱い雪", 73: "雪", 75: "強い雪", 77: "細かな雪", 80: "弱いにわか雨", 81: "にわか雨", 82: "激しいにわか雨",
    85: "弱いにわか雪", 86: "強いにわか雪", 95: "雷雨", 96: "ひょうを伴う雷雨", 97: "強い雷雨", 99: "強いひょうを伴う雷雨",
}
_WEATHER = r"天気|てんき|気温|天候|雨|雪|晴|曇|湿度|風速"
_DAILY = re.compile(r"今日|本日|明日|あした|きょう")
_NOW = re.compile(r"今(?!日)|現在|いま")
_cache = {}


class WeatherError(Exception):
    pass


def request_json(url):
    if not url.startswith((FORECAST_URL, PLACES_URL)):
        raise WeatherError("接続先を確認できなかったよ。")
    cached = _cache.get(url)
    if cached and monotonic() - cached[0] < KEEP_SECONDS:
        return cached[1]
    try:
        request = Request(url, headers={"User-Agent": "EducationalChatPrototype/1.0", "Accept": "application/json"})
        with build_opener(NoRedirect()).open(request, timeout=8) as response:
            body = response.read(MAX_BYTES + 1)
        if len(body) > MAX_BYTES:
            raise ValueError
        data = json.loads(body)
        if not isinstance(data, dict) or data.get("error"):
            raise ValueError
    except (OSError, ValueError):  # 通信の失敗はどれもOSErrorの仲間
        raise WeatherError("今は新しい天気情報を取得できなかったよ。少し時間をおいて、もう一度聞いてくれよ。") from None
    if len(_cache) >= KEEP_COUNT:
        _cache.pop(next(iter(_cache)))
    _cache[url] = (monotonic(), data)
    return data


def is_weather_request(question):
    if not re.search(_WEATHER, question):
        return False
    if re.search(r"なぜ|何故|どうして|仕組み|しくみ|とは|って何|意味|好き|嫌い|平均|平安|当時|昔|伝承|助けた日|亡くなった日|"
                 r"[0-9０-９]{3,4}年", question):
        return False
    return bool(re.search(r"今|現在|今日|明日|本日|昨日|明後日|来週|週末|天気|てんき|気温|湿度|風速|降って|降る|降りそう|"
                          r"晴れて|晴れる|曇って|きょう|あした|あさって", question))


def place_in(question):
    """質問に書かれた場所の（検索に使う名前, 都道府県, 表示名）。書かれていなければNone。"""
    if re.search(r"現在地|ここ|この場所|近く", question):
        raise WeatherError("端末の現在地は分からないので、市区町村名を付けて聞いてくれよ。")
    known = [ALIASES[key] for key in ALIASES if key in question.replace("東京都", "東京")]  # 「京都」とまちがえない
    if len(set(known)) > 1:
        raise WeatherError("天気は一か所ずつ調べるよ。まず市区町村を一つ指定してくれよ。")
    if known:
        # 別の都道府県を明示した地名を、同名の有名都市へ勝手に置き換えない。
        prefecture = re.search(r"(北海道|東京都|大阪府|京都府|[一-龥]{2,3}県)", question)
        if prefecture and prefecture[1] != known[0][1]:
            raise WeatherError("同じ名前の場所を区別したいので、市区町村名まで付けて聞いてくれよ。")
        return known[0]
    name = re.split(_WEATHER, question, maxsplit=1)[0]
    name = re.sub(r"(?:今日|今|現在|明日|本日|昨日|明後日|あした|きょう|いま)(?:の|は|に)?", "", name)
    name = re.sub(r"(?:教えて|ください|知りたい|家通|こんにちは|お願い|教えてくれ)[、！!\s]*", "", name)
    name = name.strip("のはで、,？?！! \t")
    if not name:
        return None
    if not re.fullmatch(r"[一-龥々ぁ-んァ-ヶーA-Za-z0-9 ,・-]{2,40}", name):
        raise WeatherError("「金沢市の今の天気」のように、市区町村名を付けて聞いてくれよ。")
    return name, "", ""


def place_for(question, fetch):
    """調べる場所と、質問に場所がなかったので野々市市にしたかどうか。"""
    named = place_in(question)
    if named is None:
        return dict(DEFAULT), True
    query, prefecture, label = named
    if query == "Nonoichi":
        return dict(DEFAULT), False
    data = fetch(PLACES_URL + urlencode({"name": query, "count": 10, "language": "ja", "countryCode": "JP"}))
    found = [row for row in data.get("results", [])
             if row.get("country_code") == "JP" and (not prefecture or row.get("admin1") == prefecture)]
    found = [row for row in found if row.get("feature_code") in ("PPLC", "PPLA", "PPLA2")] or found
    if len(found) != 1:
        raise WeatherError("場所を一つに特定できなかったよ。都道府県と市区町村名を付けて、もう一度聞いてくれよ。")
    row = found[0]
    return {"name": label or row.get("admin1", "") + row.get("name", query),
            "latitude": finite_number(row.get("latitude"), -90, 90),
            "longitude": finite_number(row.get("longitude"), -180, 180)}, False


def finite_number(value, low, high):
    if (isinstance(value, bool) or not isinstance(value, (float, int))
            or not math.isfinite(value) or not low <= value <= high):
        raise WeatherError("取得した天気の数値を確認できなかったよ。少し時間をおいて試してくれよ。")
    return value


def check_units(units, expected, message):
    if any(units.get(name) != unit for name, unit in expected.items()):
        raise WeatherError(message)


def label_for(code):
    label = CODES.get(code) if type(code) is int else None
    if label is None:
        raise WeatherError("取得した天気の分類を確認できなかったよ。")
    return label


def forecast(question, data, place, today):
    """今日か明日の、一日の予報。"""
    tomorrow = bool(re.search(r"明日|あした", question))
    day = today + timedelta(days=tomorrow)
    date = day.isoformat()
    daily = data.get("daily", {})
    if date not in daily.get("time", []):
        raise WeatherError("指定した日の新しい予報を確認できなかったよ。")
    i = daily["time"].index(date)
    code = daily["weather_code"][i]
    high = finite_number(daily["temperature_2m_max"][i], -90, 65)
    low = finite_number(daily["temperature_2m_min"][i], -90, 65)
    chance = finite_number(daily["precipitation_probability_max"][i], 0, 100)
    message = "予報の単位を確認できなかったよ。"
    check_units(data.get("daily_units", {}), {"temperature_2m_max": "°C", "temperature_2m_min": "°C",
                                              "precipitation_probability_max": "%"}, message)
    if low > high:
        raise WeatherError(message)
    answer = (f"{'明日' if tomorrow else '今日'}（{day.month}月{day.day}日）の{place['name']}あたりは「{label_for(code)}」の予報だよ。"
              f"一番高い気温は{high:g}℃、一番低い気温は{low:g}℃だよ。"
              f"雨や雪が降る確率は、一番高い時間帯で{chance:g}%だよ。")
    return answer, {"kind": "forecast", "date": date, "weather_code": code, "temperature_max": high,
                    "temperature_min": low, "precipitation_probability_max": chance}


def current_weather(question, data, place, stamp):
    """今の天気の推定。湿度と風速は、聞かれたときだけ答える。"""
    current, units = data["current"], data.get("current_units", {})
    temperature, code = finite_number(current.get("temperature_2m"), -90, 65), current.get("weather_code")
    check_units(units, {"temperature_2m": "°C"}, "気温の単位を確認できなかったよ。")
    answer = (f"{place['name']}あたりは「{label_for(code)}」で、気温は{temperature:g}℃くらいだよ。"
              f"{stamp:%Y年%m月%d日%H時%M分}（日本時間）の、計算で出した目安（推定）だよ。")
    info = {"kind": "current", "time": stamp.isoformat(), "weather_code": code, "temperature": temperature}
    if "湿度" in question:
        info["relative_humidity"] = finite_number(current.get("relative_humidity_2m"), 0, 100)
        check_units(units, {"relative_humidity_2m": "%"}, "湿度の単位を確認できなかったよ。")
        answer += f"湿度は{info['relative_humidity']:g}%だよ。"
    if "風速" in question:
        info["wind_speed"] = finite_number(current.get("wind_speed_10m"), 0, 150)
        check_units(units, {"wind_speed_10m": "m/s"}, "風速の単位を確認できなかったよ。")
        answer += f"地上10mの風速は{info['wind_speed']:g}m/sだよ。"
    return answer, info


def fresh_time(data, local):
    """今の天気が、何時の情報か。古すぎるものや、先の時刻のものは使わない。"""
    if data.get("utc_offset_seconds") != 32400:
        raise WeatherError("天気情報の時刻を確認できなかったよ。もう一度試してくれよ。")
    stamp = datetime.fromisoformat(data.get("current", {})["time"])
    if stamp.tzinfo is not None:
        raise WeatherError("天気情報の時刻の形式を確認できなかったよ。")
    stamp = stamp.replace(tzinfo=JST)
    if not -900 <= (local - stamp).total_seconds() <= 5400:
        raise WeatherError("今の天気として使える新しい時刻の情報を確認できなかったよ。")
    return stamp


def look_up(question, fetch, local):
    """（答えの文, 根拠にした数値と取得の記録）を返す。答えられないときはWeatherError。"""
    if re.search(r"昨日|きのう|明後日|あさって|今週|来週|週末|曜|[0-9０-９]+[月日時]|午前|午後", question):
        raise WeatherError("今の天気、今日と明日の一日単位の予報に対応しているよ。そのどれかで聞いてくれよ。")
    daily = bool(_DAILY.search(question)) and not _NOW.search(question)
    if daily and re.search(r"湿度|風速", question):
        raise WeatherError("湿度と風速は、今の推定値に対応しているよ。「今の湿度」のように聞いてくれよ。")
    place, defaulted = place_for(question, fetch)
    url = FORECAST_URL + urlencode({
        "latitude": place["latitude"], "longitude": place["longitude"],
        "current": "temperature_2m,relative_humidity_2m,precipitation,weather_code,wind_speed_10m",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "timezone": "Asia/Tokyo", "wind_speed_unit": "ms", "forecast_days": 2})
    data = fetch(url)
    stamp = fresh_time(data, local)
    answer, info = (forecast(question, data, place, local.date()) if daily
                    else current_weather(question, data, place, stamp))
    if defaulted:
        answer = "場所の指定がないので、野々市市付近を調べたよ。" + answer
    return answer, {**info, "place": place, "requested_url": url, "fetched_at": local.isoformat(),
                    "default_location_used": defaulted, "provider": "Open-Meteo",
                    "data_type": "気象モデルによる推定・予報（観測所の実測値ではありません）"}


def weather_answer(question, fetch=None, now=None):
    local = (now or datetime.now(timezone.utc)).astimezone(JST)
    try:
        answer, info = look_up(question, fetch or request_json, local)
    except WeatherError as error:
        return {"status": "insufficient", "mode": "weather", "answer": str(error), "sources": []}
    except (KeyError, TypeError, ValueError, IndexError):
        return {"status": "insufficient", "mode": "weather", "sources": [],
                "answer": "天気情報の形式を確認できなかったよ。少し時間をおいて聞いてくれよ。"}
    source = {"id": "open-meteo", "title": "Open-Meteo", "url": "https://open-meteo.com/", "quote": "", "quotes": []}
    return {"status": "answered", "mode": "weather", "answer": answer, "sources": [source], "weather_data": info}
