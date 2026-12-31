"""手順ごとに実行できる入口。doctorとpreviewはAPIに接続しない。"""

import argparse
import asyncio
import importlib.util
import json
from pathlib import Path
import sys

from answering import answer_question
from corpus import CACHE, ROOT, cache_key, load_cache, load_records, prepare
from evidence import result
from knowledge_store import DATABASE, find, statistics, sync_index
from pipeline import MAX_QUESTION, messages_for, select_context
from sarashina import RagError, Sarashina, read_api_key
from search import rank

BAD_LENGTH = "質問は1〜300文字で入力してください。"


def show(output):
    print(json.dumps(output, ensure_ascii=False, indent=2))


def valid(question):
    return 1 <= len(question.strip()) <= MAX_QUESTION


def chat(args):
    from interactive import run_chat
    return run_chat()


def web(args):
    from web_ingest import HISTORY_URL, PROJECT_URL, import_urls, urls_from_docx
    if args.docx and args.urls:
        raise RagError("URLの直接指定とWordの指定は、どちらか一つにしてください。")
    urls = urls_from_docx(args.docx) if args.docx else args.urls or [PROJECT_URL, HISTORY_URL]
    results, report = import_urls(urls, args.section, args.kind)
    successful = [r for r in results if r["status"] == "imported"]
    print(f"完了：{len(successful)}/{len(results)}ページ／今回保存した本文{sum(r['chunks'] for r in successful)}件")
    print(f"取得結果の一覧：{report}")
    print("本文とURLを自動抽出しました。人による確認済みという記録は付けていません。")
    print("contextに--web-onlyを付けると、Web本文からLLMへ渡す内容を確認できます。")
    return 0 if successful else 2


def build(args):
    summary = sync_index()
    print(f"検索用データベースを保存しました：{DATABASE}")
    print(f"登録：{summary['total']}件（追加{summary['added']}／更新{summary['updated']}／変更なし{summary['unchanged']}／除外{summary['removed']}）")
    print("APIは使っていません。findで質問してみてください。")
    return 0


def search_documents(args):
    """PC内の資料を検索する。contextは、その結果をAIに渡す形にして表示する。"""
    context = args.command == "context"
    matches = find(args.question, 20 if context else args.limit, args.kind, trusted_only=args.reviewed_only,
                   source=args.source, web_only=args.web_only)
    if context:
        show_context(args, [match["record"] for match in matches])
    elif args.json:
        show({"mode": "retrieval", "status": "found" if matches else "no_match", "question": args.question,
              "results": matches})
    else:
        show_matches([match["record"] for match in matches])
    return 0


def show_context(args, records):
    if not 1 <= args.limit <= 20:
        raise RagError("表示件数は1〜20件で指定してください。")
    selected = select_context(records, include_book=not args.web_only)[:args.limit]
    output = {"mode": "context", "notice": "検索結果をAIに渡す形です。通信や回答生成は行っていません。",
              "question": args.question, "candidate_ids": [r["id"] for r in selected],
              "messages": messages_for(args.question, selected)}
    if args.output:
        destination = Path(args.output)
        if destination.suffix.lower() != ".json":
            raise RagError("保存先には.jsonファイルを指定してください。")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    show(output)


def show_matches(records):
    print("【資料の検索結果】PC内のデータベースから探しました。")
    if any(record.get("reviewed") is False for record in records):
        print("OCR未確認の本文には読み間違いがあります。原画像と見比べてください。")
    if not records:
        print("一致する資料は見つかりませんでした。別の言葉で探してみてください。")
    for number, record in enumerate(records, 1):
        print(f"\n{number}. {record['title']} [{record['id']}]")
        print(f"区分：{record['kind']}")
        if record.get("reviewed") is False:
            print("確認状態：OCR未確認（原画像と照合してください）")
        elif record.get("origin") == "web":
            print("取得方法：Web本文を自動抽出（人による内容確認は未実施）")
        print(record["text"])
        print(f"出典：{record['source_title']}")
        if record.get("source_url"):
            print(record["source_url"])
        printed_page = record.get("printed_page") or "番号未確認"
        if record.get("pdf_page"):
            print(f"PDF：{record['pdf_page']}ページ／本文：{printed_page}")
        elif record.get("source_image"):
            print(f"画像：{record['source_image']}／本文：{printed_page}")
        if record.get("source_image_path"):
            print(f"原画像：{ROOT / record['source_image_path']}")
    print("\nこれは資料の候補です。質問の答えが本文にあるかを確認します。AIの回答ではありません。")


def read_rotations(settings):
    """「書名=90」の並びを、書名から角度を引ける形にする。"""
    rotations = {}
    for setting in settings:
        title, _, angle = setting.rpartition("=")
        if not title or angle not in ("0", "90", "180", "270"):
            raise RagError("回転設定は --rotate-book '書名=90' の形で指定してください。")
        rotations[title] = int(angle)
    return rotations


def archives(args):
    from archive_ingest import ingest_folder
    from book_review import create_review
    summaries = asyncio.run(ingest_folder(args.input_folder, rotations=read_rotations(args.rotate_book)))
    summary = sync_index()
    review = create_review()
    for book in summaries:
        print(f"{book['title']}：画像{book['image_count']}枚／本文{book['ocr']['chunks']}件")
    print(f"検索に反映しました：合計{summary['total']}件。OCR本文は未確認と表示します。")
    print(f"原画像との確認用：{review}")
    return 0


def images(args):
    from image_ocr import extract_images
    data, review, count = asyncio.run(extract_images(args.input_folder, args.title, args.limit, args.url))
    print(f"下書き：{data}\n確認用：{review}\n文章のまとまり：{count}件")
    print("縦書きの読み順、固有名詞、本文ページを原本と照合してから登録します。")
    return 0


def text(args):
    from registration import draft_text
    path, count = draft_text(args.input_file, args.title, args.url, args.author, args.edition)
    print(f"下書き：{path}\n文章のまとまり：{count}件。原文と照合してから登録します。")
    return 0


def register(args):
    from registration import register as register_draft
    path, summary = register_draft(args.draft, args.reviewer, args.confirm_reviewed, args.kind, args.replace)
    print(f"登録先：{path}\n検索用の文章は合計{summary['total']}件です。APIは使っていません。")
    return 0


def pdf(args):
    from ingest_pdf import extract
    data, review, count = extract(args.input_pdf, args.title, args.start, args.end,
                                  args.author, args.edition, args.printed_start)
    print(f"確認用の文章：{review}\n下書きのデータ：{data}\n文章のまとまり：{count}件")
    print("まだ検索には使いません。原本と照合し、情報の種類とページ番号を確認します。")
    return 0


def doctor(args):
    records, cache, local = load_records(), load_cache(), statistics()
    print("APIには接続せず、準備状況だけを確認します。")
    print(f"回答用の資料：{len(records)}件")
    print(f"そのうちWebから自動取得した本文：{sum(r.get('origin') == 'web' for r in records)}件")
    print(f"PC内の検索データベース：{local['chunks']}件（{'準備済み' if local['ready'] else 'buildを実行してください'}）")
    print(f"そのうちOCR未確認の本文：{local['ocr_unreviewed']}件（検索と原本照合用）")
    print(f"数値化済みの資料：{sum(cache_key(r) in cache for r in records)}件")
    print("SarashinaのAPIキー：" + ("設定済み（値は表示しません）" if read_api_key() else "未設定（env.localに設定してください）"))
    print("PDF読み込み用のpypdf：" + ("利用できます" if importlib.util.find_spec("pypdf") else "未導入"))
    return 0


def preview(question, records):
    """APIに接続できる前に、教材と同じ文字検索で資料候補を見てみる。"""
    candidates = [record for _, record in rank(question, records)[:3]]
    return {"mode": "preview", "notice": "APIには接続していません。文字検索の候補です。AIの回答ではありません。",
            "candidate_ids": [r["id"] for r in candidates], "messages": messages_for(question, candidates)}


def show_preview(args):
    records = load_records()
    if not valid(args.question):
        raise RagError(BAD_LENGTH)
    show(preview(args.question.strip(), records))
    return 0


def prepare_vectors(args):
    records, cache = load_records(), load_cache()
    count = sum(cache_key(r) not in cache for r in records)
    print(f"今回数値化する資料：{count}件。追加・変更分だけをSarashinaに送ります。")
    if count:
        print(f"完了：{prepare(records, Sarashina())}件を新しく保存しました。")
    return 0


def ask(args):
    # PC内検索では、質問のたびに元の資料ファイルを全件読み込まない。
    records = load_records() if args.semantic else None
    if records is not None and args.web_only:
        records = [r for r in records if r.get("origin") == "web"]
    # 不正入力はAPIキーの確認より先に止める。
    if not valid(args.question):
        output = result("error", message=BAD_LENGTH)
    else:
        output = answer_question(args.question, records, Sarashina(), CACHE, args.rerank,
                                 local_database=None if args.semantic else DATABASE, web_only=args.web_only,
                                 allow_unreviewed=not args.reviewed_only and not args.semantic)
    show(output)
    return 2 if output["status"] == "error" else 0


def build_parser():
    parser = argparse.ArgumentParser(description="富樫家通RAGを、手順ごとに試す")
    parser.set_defaults(run=chat)
    commands = parser.add_subparsers(dest="command")

    def command(name, run, **options):
        added = commands.add_parser(name, **options)
        added.set_defaults(run=run)
        return added

    command("chat", chat, help="env.localを読み、質問文だけで繰り返し回答を得る。APIに接続する。")
    command("doctor", doctor, help="準備状況だけを確認する。通信しない。")
    command("build", build, help="登録資料をPC内の検索用データベースに保存する。通信しない。")
    for name in ("find", "context"):
        added = command(name, search_documents, help="PC内の資料を検索する。通信しない。")
        added.add_argument("question")
        added.add_argument("--limit", type=int, default=6 if name == "context" else 3)
        added.add_argument("--kind")
        added.add_argument("--source", help="書名が一致する資料だけを探す")
        added.add_argument("--reviewed-only", action="store_true", help="OCR未確認を除外する。Web本文の人による確認とは別。")
        added.add_argument("--web-only", action="store_true", help="Webから自動取得した本文だけを使う")
        if name == "context":
            added.add_argument("--output", help="LLMへ渡すメッセージをJSONファイルにも保存する")
        added.add_argument("--json", action="store_true")
    command("prepare", prepare_vectors, help="資料をSarashinaで数値化して保存する。APIに接続する。")
    command("preview", show_preview).add_argument("question")
    added = command("ask", ask)
    added.add_argument("question")
    added.add_argument("--rerank", action="store_true", help="検索候補を詳しく並べ直す")
    added.add_argument("--semantic", action="store_true", help="APIで数値化した資料を使って検索する（prepareが必要）")
    added.add_argument("--web-only", action="store_true", help="資料を参照する場合はWeb本文だけを使う")
    added.add_argument("--reviewed-only", action="store_true", help="OCR未確認の本文を除外する")
    added = command("web", web, help="URLまたはWord内のURLからWeb本文を取得し、検索へ反映する。Webへ接続する。")
    added.add_argument("urls", nargs="*")
    added.add_argument("--docx", help="取り込むURLを書いたWordファイル")
    added.add_argument("--section", action="append", help="取り込む見出し。複数指定できる。")
    added.add_argument("--kind", choices=["史実", "伝承", "人物紹介", "資料紹介"])
    added = command("text", text, help="保存したWeb本文などのtxt・mdを下書きにする。通信しない。")
    added.add_argument("input_file")
    added.add_argument("--title", required=True)
    added.add_argument("--url", default="")
    added.add_argument("--author", default="未確認")
    added.add_argument("--edition", default="未確認")
    added = command("images", images, help="JPGなどをOCRで読み取り、下書きにする。通信しない。")
    added.add_argument("input_folder")
    added.add_argument("--title", required=True)
    added.add_argument("--limit", type=int, default=5)
    added.add_argument("--url", default="")
    added = command("archives", archives, help="フォルダー内のZIPを展開してOCRし、検索へ反映する。通信しない。")
    added.add_argument("input_folder")
    added.add_argument("--rotate-book", action="append", default=[], metavar="書名=角度",
                       help="向きを補正する本と時計回りの角度。設定は画像一覧に保存する。")
    added = command("register", register, help="確認済みの下書きを登録し、検索へ反映する。通信しない。")
    added.add_argument("draft")
    added.add_argument("--reviewer", required=True)
    added.add_argument("--kind")
    added.add_argument("--confirm-reviewed", action="store_true")
    added.add_argument("--replace", action="store_true")
    added = command("pdf", pdf, help="PDFを確認用の下書きとして読み込む。通信しない。")
    added.add_argument("input_pdf")
    added.add_argument("--title", required=True)
    added.add_argument("--start", type=int, default=1)
    added.add_argument("--end", type=int)
    added.add_argument("--author", default="未確認")
    added.add_argument("--edition", default="未確認")
    added.add_argument("--printed-start", type=int)
    return parser


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = build_parser().parse_args()
    try:
        return args.run(args)
    except (RagError, OSError) as exc:
        message = str(exc) if isinstance(exc, RagError) else "ファイルを読み書きできませんでした。保存先を確認してください。"
        show(result("error", message=message))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
