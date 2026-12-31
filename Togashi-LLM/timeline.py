"""家通が生きたころ（1100年ごろ）と比べた、年と人物の前後を調べる。通信もAIも使わない。

- 本に印刷された西暦が元号と合わない所（長享二年を「一四四八年」とした所など）を、答えにそのまま使わない。
- 家通より後の時代の人や出来事を見分ける。voice.py が、自分の思い出のように話さないために使う。
"""
import re
import unicodedata

# 元号と、その元年の西暦。登録資料にある「元号N年（西暦）」1484組と一致することを確かめた（2026年12月27日）。
ERAS = dict(zip(
    "延喜 延長 承平 天慶 天暦 天徳 応和 康保 安和 天禄 天延 貞元 天元 永観 寛和 永延 永祚 正暦 長徳 長保 寛弘 長和 寛仁 治安 万寿 長元 長暦 長久 寛徳 "
    "永承 天喜 康平 治暦 延久 承保 承暦 永保 応徳 寛治 嘉保 永長 承徳 康和 長治 嘉承 天仁 天永 永久 元永 保安 天治 大治 天承 長承 保延 永治 康治 天養 久安 "
    "仁平 久寿 保元 平治 永暦 応保 長寛 永万 仁安 嘉応 承安 安元 治承 養和 寿永 元暦 文治 建久 正治 建仁 元久 建永 承元 建暦 建保 承久 貞応 元仁 嘉禄 安貞 "
    "寛喜 貞永 天福 文暦 嘉禎 暦仁 延応 仁治 寛元 宝治 建長 康元 正嘉 正元 文応 弘長 文永 建治 弘安 正応 永仁 正安 乾元 嘉元 徳治 延慶 応長 正和 文保 元応 "
    "元亨 正中 嘉暦 元徳 元弘 正慶 建武 延元 興国 正平 建徳 文中 天授 弘和 元中 暦応 康永 貞和 観応 文和 延文 康安 貞治 応安 永和 康暦 永徳 至徳 嘉慶 康応 "
    "明徳 応永 正長 永享 嘉吉 文安 宝徳 享徳 康正 長禄 寛正 文正 応仁 文明 長享 延徳 明応 文亀 永正 大永 享禄 天文 弘治 永禄 元亀 天正 文禄 慶長 元和 寛永 "
    "正保 慶安 承応 明暦 万治 寛文 延宝 天和 貞享 元禄 宝永 正徳 享保 元文 寛保 延享 寛延 宝暦 明和 安永 天明 寛政 享和 文化 文政 天保 弘化 嘉永 安政 万延 "
    "文久 元治 慶応 明治 大正 昭和 平成 令和".split(),
    map(int, "901 923 931 938 947 957 961 964 968 970 973 976 978 983 985 987 989 990 995 999 1004 1012 1017 1021 1024 1028 1037 1040 1044 "
             "1046 1053 1058 1065 1069 1074 1077 1081 1084 1087 1094 1096 1097 1099 1104 1106 1108 1110 1113 1118 1120 1124 1126 1131 1132 1135 1141 1142 1144 1145 "
             "1151 1154 1156 1159 1160 1161 1163 1165 1166 1169 1171 1175 1177 1181 1182 1184 1185 1190 1199 1201 1204 1206 1207 1211 1213 1219 1222 1224 1225 1227 "
             "1229 1232 1233 1234 1235 1238 1239 1240 1243 1247 1249 1256 1257 1259 1260 1261 1264 1275 1278 1288 1293 1299 1302 1303 1306 1308 1311 1312 1317 1319 "
             "1321 1324 1326 1329 1331 1332 1334 1336 1340 1346 1370 1372 1375 1381 1384 1338 1342 1345 1350 1352 1356 1361 1362 1368 1375 1379 1381 1384 1387 1389 "
             "1390 1394 1428 1429 1441 1444 1449 1452 1455 1457 1460 1466 1467 1469 1487 1489 1492 1501 1504 1521 1528 1532 1555 1558 1570 1573 1592 1596 1615 1624 "
             "1644 1648 1652 1655 1658 1661 1673 1681 1684 1688 1704 1711 1716 1736 1741 1744 1748 1751 1764 1772 1781 1789 1801 1804 1818 1830 1844 1848 1854 1860 "
             "1861 1864 1865 1868 1912 1926 1989 2019".split())))

_ERA_YEAR = rf"(?P<era>{'|'.join(ERAS)})(?:\[[^\]]*\]|（[ぁ-ん]+）)?\s*(?P<number>元|[一二三四五六七八九]?十[一二三四五六七八九]?|[一二三四五六七八九][〇一二三四五六七八九]?|[0-9]{{1,2}})年"
_AD = r"(?P<ad>[〇一二三四五六七八九0-9]{3,4})年?"
# 「長享二年（一四四八年）」と「1448年（長享2年）」。
_PAIR = re.compile(rf"{_ERA_YEAR}\s*[(（](?:西暦)?\s*{_AD}")
_PAIR_AD_FIRST = re.compile(rf"(?<![0-9〇一二三四五六七八九]){_AD}\s*[(（]\s*{_ERA_YEAR}\s*[)）]")
_DIGITS = str.maketrans("〇一二三四五六七八九０１２３４５６７８９", "01234567890123456789")
# 「900年以上前」「300年間」は、年代ではなく長さなので除く。
_AD_YEAR = re.compile(r"(?<![0-9〇一二三四五六七八九百千])([0-9]{4}|[一二][〇一二三四五六七八九]{3})年(?!間|前|以上|ほど|も|くらい|ぐらい|あまり|余|近く)")


def _number(text):
    """「元」「二」「十二」「2」を数にする。"""
    text = "1" if text == "元" else unicodedata.normalize("NFKC", text).translate(_DIGITS)
    if "十" in text:
        left, _, right = text.partition("十")
        text = str(int(left or 1) * 10 + int(right or 0))
    return int(text)


def _pairs(text):
    """文にある、元号と西暦の組。（元号の年の書き方, 元号から計算した西暦, 書いてある西暦）を順に返す。"""
    for pattern in (_PAIR, _PAIR_AD_FIRST):
        for match in pattern.finditer(text):
            number = _number(match["number"])
            if number:
                yield (f"{match['era']}{'元' if number == 1 else number}年", ERAS[match["era"]] + number - 1, _number(match["ad"]))


def correct_years(answer, quotes, others=()):
    """引用した本の年に印刷や読み取りのまちがいがあれば、答えの年を直す。（直した答え, 直した所の説明）を返す。

    元号と西暦が2年以上ちがえば、まちがいとみる。ほかの登録資料に正しい組があれば、その西暦にする。なければ、元号の年だけを残す。
    """
    known = {pair[:2] for text in others for pair in _pairs(text) if pair[1] == pair[2]}
    notes = []
    for era_year, right, wrong in dict.fromkeys(pair for text in quotes for pair in _pairs(text)):
        if abs(right - wrong) < 2:
            continue
        plain = f"{right}年" if (era_year, right) in known else era_year
        both = f"{right}年（{era_year}）" if plain != era_year else era_year
        era, number = era_year[:2], era_year[2:-1]
        number = f"(?:{number}|{_kanji(number)})"
        ad = f"(?:{wrong}|{''.join('〇一二三四五六七八九'[int(d)] for d in str(wrong))})"
        fixed = re.sub(rf"{ad}年?\s*[(（]\s*{era}\s*{number}年\s*[)）]|{era}\s*{number}年\s*[(（](?:西暦)?\s*{ad}年?\s*[)）]", both, answer)
        fixed = re.sub(rf"(?<![0-9〇一二三四五六七八九]){ad}年", plain, fixed)
        if fixed != answer:
            answer = fixed
            notes.append(f"本に「{era_year}」を{wrong}年と書いた所があるが、元号と合わない。"
                         + (f"ほかの登録資料にある{right}年を使った。" if plain != era_year else "西暦は答えに使わなかった。"))
    return answer, notes


def _kanji(number):
    """「2」を「二」、「12」を「十二」にする。"""
    if not number.isdigit():
        return number
    tens, ones = divmod(int(number), 10)
    digits = " 一二三四五六七八九"
    return (("" if tens == 1 else digits[tens]) + "十" if tens else "") + (digits[ones] if ones else "")


def years_in(text):
    """文にある年代を、西暦の数で返す。元号だけの年は計算する。"""
    text = unicodedata.normalize("NFKC", text)
    found = {_number(year) for year in _AD_YEAR.findall(text)}
    return found | {ERAS[m["era"]] + _number(m["number"]) - 1 for m in re.finditer(_ERA_YEAR, text)}


# 野々市デジタル資料館の「富樫氏系図」にある人を、家通より前、家通の子、それより後に分けたもの。
ANCESTORS = "利仁 叙用 吉信 忠頼 吉宗 宗助 家国 信家".split()
CHILDREN = "家高 家経 高道".split()
LATER_PEOPLE = ("家忠 家直 景家 知家 繁家 用家 氏家 泰家 家春 泰明 家尚 家善 家明 泰信 高家 家嗣 家時 家成 家永 満成 高泰 泰冬 家宗 氏春 量家 満家 昌家 "
                "詮親 満春 持春 教家 泰高 成春 幸千代 政親 泰成 稙泰 晴貞 泰俊 晴友 豊弘 晴光 晴泰 晴時").split()
_ANCESTOR, _CHILD, _LATER = (re.compile("|".join(names)) for names in (ANCESTORS, CHILDREN, LATER_PEOPLE))
OUR_FAMILY = re.compile("|".join(("[富冨]樫", "とがし", "家通", *ANCESTORS, *CHILDREN, *LATER_PEOPLE)))
# 家通は、1085年から1104年までの話に出てくる。
_LATER_FROM = 1130
# 富樫館の堀や土居は、江戸時代の絵図と平成の発掘で分かった、14〜16世紀ごろのもの。「堀河天皇」は家通と同じころの人なので除く。
_LATER_WORDS = re.compile(r"一揆|高尾城|安宅|義経|弁慶|義仲|頼朝|源平|平家|鎌倉|室町|戦国|幕府|足利|信長|秀吉|前田|利家|本願寺|蓮如|大乗寺|徹通|江戸|明治|大正|昭和|"
                          r"発掘|出土|遺構|土居|堀(?!河)")


# 「今も」「今は」とたずねる質問と、今のことが書いてある文。昔のことだけを根拠に、「子孫は今もいる」と答えないために使う。
# 「館は今のどこ？」は、昔の場所の説明でも答えになるので数えない。
ASKS_NOW = re.compile("(?:今|いま|現在)(?:も|でも|は(?!どこ))|今(?:どう|だれ|誰)")
ABOUT_NOW = re.compile("今|いま|現在|現存|現に|てい(?:る|ます)|残る|昭和|平成|令和")


def is_later(text, around=""):
    """家通より後の時代の人や出来事の話か。aroundは前後の文。守護は後の時代の役目だが、祖父の家国などの話の中なら数えない。"""
    return bool(_LATER.search(text) or _LATER_WORDS.search(text) or any(year >= _LATER_FROM for year in years_in(text))
                or ("守護" in text and not _ANCESTOR.search(text + around)))


def call_descendants(text):
    """家通より後の人だけが出てくる文の「先祖」を「子孫」に直す。「僕の先祖の富樫政親」は、家通から見れば子孫。"""
    def fix(match):
        later = (_LATER.search(match[0]) or _CHILD.search(match[0])) and not _ANCESTOR.search(match[0])
        return re.sub(r"ご?(?:先祖|祖先)(?:さま|様|さん)?", "子孫", match[0]) if later else match[0]
    return re.sub(r"[^。！？\n]+", fix, text)


def calls_descendants_ancestors(text):
    """後の時代の話をしたあとに、だれのことか言わずに「先祖」と言っているか。「大乗寺は…。昔から先祖が守ってきた」など。"""
    sentences = re.findall(r"[^。！？\n]+", call_descendants(text))
    later = next((i for i, sentence in enumerate(sentences) if is_later(sentence)), len(sentences))
    return any(re.search("先祖|祖先", s) and not _ANCESTOR.search(s) and not years_in(s) for s in sentences[later:])
