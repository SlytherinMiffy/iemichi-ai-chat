"""野々市デジタル資料館の富樫氏資料から、HTMLで読める解説だけを取り出す。"""
import re


def clean(value):
    return re.sub(r"\s+", " ", value).strip()


def source_notes_for(url, text):
    """取得時に実際に見つかった不一致を、原文を変更せず別のメモとして残す。"""
    prefix = "http://digitalmuseum.city.nonoichi.lg.jp/togashi/"
    relevant = ((url == prefix + "index.html" and "稙泰" in text and "1574" in text)
                or (url == prefix + "6_komonjo.html" and "稙泰" in text and "1535" in text))
    if not relevant:
        return []
    return ["2026-11-12取得版では、富樫稙泰の没年は同館の概要に1574年、古文書「加賀守護富樫稙泰書下」の解説に1535年とあり、一致していない。"
            + " 比較した出典：" + prefix + "index.html と " + prefix + "6_komonjo.html"]


def source_conflicts_for(url, text):
    if not source_notes_for(url, text):
        return []
    return [{"key": "museum-taneyasu-death-20261112", "label": "富樫稙泰の没年",
             "subject_aliases": ["富樫稙泰", "稙泰", "たねやす"],
             "aspect_terms": ["亡くな", "没年", "死去", "死ん", "死亡", "何年", "いつ亡"]}]


def extract_museum_page(tree):
    """サイト固有の本文領域がなければNone。画像の内容は推測しない。"""
    containers = tree.xpath('//*[@id="mainColumn_2nd"]')
    if not containers:
        return None
    body = containers[0]
    title = clean(body.xpath('string(.//h1)'))
    if not title:
        return None
    cards = body.xpath('.//div[contains(concat(" ", normalize-space(@class), " "), " dataCard ")]')
    if not cards:
        return None
    for element in list(body.xpath('.//script|.//style|.//noscript|.//nav|.//footer')):
        element.drop_tree()
    sections = []
    for card in cards:
        for element in list(card.xpath('.//*[contains(concat(" ", normalize-space(@class), " "), " subCatMenu ")]//ul')):
            element.drop_tree()
        paragraphs = []
        for dl in card.xpath('.//dl[not(ancestor::table)]'):
            for dt in dl.xpath('./dt'):
                following = dt.getnext()
                if following is not None and following.tag == "dd":
                    paragraphs.append(clean(dt.text_content()) + "：" + clean(following.text_content()))
        for p in card.xpath('.//p[not(ancestor::table)]'):
            text = clean(" ".join(p.itertext()))
            if text:
                paragraphs.append(text)
        if paragraphs:
            sections.append({"heading": title, "heading_path": [title], "text": "\n\n".join(paragraphs)})
        rows = card.xpath('.//table//tr')
        # 所在地だけの一覧は、所在地と解説がそろう詳細ページ側で登録する。
        if rows and not title.endswith("史跡めぐり"):
            for row in rows:
                # 最上位の行を1項目として扱い、別の古文書・絵の説明を混ぜない。
                if any(a.tag == "tr" for a in row.iterancestors()):
                    continue
                cells = [clean(" ".join(c.itertext())) for c in row if c.tag in ("td", "th")]
                text = " | ".join(c for c in cells if c)
                if not text:
                    continue
                named = row.xpath('.//*[contains(concat(" ", normalize-space(@class), " "), " ptitle ")]')
                image_titles = row.xpath('.//a[@title]/@title')
                heading = clean(named[0].text_content()) if named else clean(image_titles[0]) if image_titles else title
                # 史跡一覧などリンク名のみの行は、解説本文として登録しない。
                outside_links = " ".join(row.xpath('.//text()[not(ancestor::a) and not(ancestor::th)]')).strip()
                if not outside_links:
                    continue
                sections.append({"heading": heading, "heading_path": list(dict.fromkeys([title, heading])), "text": text})
    return {"title": title, "sections": sections, "images": len(body.xpath('.//img')),
            "extraction_method": "資料館のHTML本文・項目別解説を抽出（画像内の文字は含まない）"}
