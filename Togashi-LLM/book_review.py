"""原画像と未修正のOCRをPC内で見比べる確認ページを作る。外部通信はしない。"""

import json
from pathlib import Path

from corpus import ROOT
from archive_ingest import normalize_ocr


def create_review(root=ROOT):
    root = Path(root)
    books = []
    for path in sorted((root / "data" / "books").glob("zip-*/manifest.json")):
        manifest = json.loads(path.read_text(encoding="utf-8"))
        if manifest.get("ocr", {}).get("status") != "complete":
            continue
        images = []
        for entry in manifest["images"]:
            rotation = entry.get("ocr_rotation_override", manifest.get("ocr_rotation", 0))
            rotation_tag = f"-r{rotation}" if rotation else ""
            raw_path = root / "data" / "books" / "ocr_cache" / (entry["image_hash"] + rotation_tag + ".json")
            raw = json.loads(raw_path.read_text(encoding="utf-8"))
            raw_text = "\n".join(line["text"] for line in raw.get("lines", [])) or raw["text"]
            images.append({"number": entry["sequence"], "name": entry["archive_member"],
                           "path": str(Path(entry["image_path"]).relative_to("data/books")).replace("\\", "/"),
                           "text": normalize_ocr(raw_text), "raw_text": raw_text,
                           "rotation": rotation,
                           "duplicate": entry.get("duplicate_of")})
        books.append({"title": manifest["title"], "images": images})
    # </script>などの文字列が資料名に入っていてもHTMLに解釈させない。
    data = json.dumps(books, ensure_ascii=False).replace("<", "\\u003c").replace("&", "\\u0026")
    document = '''<!doctype html>
<html lang="ja"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>書籍の読み取り確認</title>
<style>
body{margin:0;font-family:system-ui,sans-serif;color:#202a30;background:#f5f5f1}
header{padding:18px 24px;background:white;border-bottom:1px solid #d6dad7}h1{font-size:22px;margin:0 0 8px}p{line-height:1.7;margin:6px 0}
nav{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-top:14px}select,button,input{font:inherit;padding:8px;border:1px solid #9aa9a3;border-radius:5px;background:white}input{width:75px}
main{display:grid;grid-template-columns:1fr 1fr;gap:18px;padding:18px}section{background:white;padding:18px;min-width:0;border:1px solid #d6dad7;border-radius:6px}
h2{font-size:17px;margin-top:0}canvas{width:100%;height:auto}pre{white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.9;font:16px/1.9 system-ui,sans-serif}#name{overflow-wrap:anywhere;font-size:14px}a{color:#15644b}button{cursor:pointer}button:disabled{opacity:.45;cursor:default}
@media(max-width:800px){main{grid-template-columns:1fr}}
</style>
<header><h1>書籍の読み取り確認</h1>
<p>左の原画像と、右の読み取り結果を見比べます。<strong>OCRの文章は未確認です。</strong> このページを見るだけでは確認済みになりません。</p>
<p>人名・年号・読む順番・本のページ番号を確認してください。画像番号はファイル名順の仮番号です。</p>
<p>読みやすいよう文字の間の余分な空白だけを除いて表示します。誤字はそのままです。<label><input id="raw" type="checkbox" style="width:auto">OCR直後の空白を含めて表示</label></p>
<nav aria-label="表示する資料"><label>書名 <select id="book"></select></label><button id="prev">前の画像</button><label>画像 <input id="number" type="number" min="1" value="1"></label><span id="total"></span><button id="next">次の画像</button></nav>
<p id="name"></p><a id="original" target="_blank" rel="noopener">原画像を別タブで開く</a></header>
<main><section><h2>原画像（向きの補正あり）</h2><canvas id="image" role="img" aria-label="資料の原画像"></canvas></section><section><h2>OCRの読み取り結果（未確認）</h2><pre id="text"></pre></section></main>
<script id="data" type="application/json">__DATA__</script>
<script>
const books=JSON.parse(document.getElementById('data').textContent);
const el=id=>document.getElementById(id);
let renderNumber=0;
books.forEach((b,i)=>{const option=document.createElement('option');option.value=i;option.textContent=b.title;el('book').appendChild(option)});
function show(){const b=books[Number(el('book').value)];if(!b||!b.images.length)return;
let n=Math.max(1,Math.min(b.images.length,Number(el('number').value)||1));n=Math.trunc(n);el('number').value=n;el('number').max=b.images.length;
const entry=b.images[n-1],url=entry.path.split('/').map(encodeURIComponent).join('/'),image=new Image(),ticket=++renderNumber;
const canvas=el('image');canvas.width=1;canvas.height=1;canvas.setAttribute('aria-label',b.title+' 画像'+n);
image.onload=()=>{if(ticket!==renderNumber)return;const scale=Math.min(1,2400/Math.max(image.width,image.height)),w=Math.round(image.width*scale),h=Math.round(image.height*scale),r=entry.rotation||0;
canvas.width=r%180?h:w;canvas.height=r%180?w:h;const ctx=canvas.getContext('2d');ctx.translate(canvas.width/2,canvas.height/2);ctx.rotate(r*Math.PI/180);ctx.drawImage(image,-w/2,-h/2,w,h)};image.src=url;
el('original').href=url;el('name').textContent=entry.name+(entry.rotation?'（表示・OCRは時計回り'+entry.rotation+'度補正）':'')+(entry.duplicate?'（画像'+entry.duplicate+'と同一）':'');el('text').textContent=(el('raw').checked?entry.raw_text:entry.text)||'文字を読み取れませんでした。';
el('total').textContent='/ '+b.images.length+'枚';el('prev').disabled=n===1;el('next').disabled=n===b.images.length;
}
el('book').onchange=()=>{el('number').value=1;show()};el('number').onchange=show;
el('raw').onchange=show;
el('prev').onclick=()=>{el('number').value=Number(el('number').value)-1;show()};el('next').onclick=()=>{el('number').value=Number(el('number').value)+1;show()};show();
</script></html>'''.replace("__DATA__", data)
    output = root / "data" / "books" / "取り込み確認.html"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(document, encoding="utf-8")
    return output


if __name__ == "__main__":
    print(create_review())
