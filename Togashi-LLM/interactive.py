"""env.localからAPIキーを読み、質問文だけで繰り返し回答を得る。"""

from time import perf_counter

from corpus import CACHE
from knowledge_store import DATABASE
from answering import answer_question
from conversation import next_subject
from sarashina import RagError, Sarashina, read_api_key


EXIT_WORDS = {"終了", "exit", "quit", "/exit", "/quit"}


def citation_groups(sources):
    """同じ出典の引用を集める。別画像や確認状態が違うものは分けて残す。"""
    groups = {}
    for source in sources:
        identity = (source["title"], source.get("url", ""), source.get("page", ""),
                    source.get("image_path", ""), source.get("image", ""),
                    source.get("review_status", ""), source.get("reviewed"), tuple(source.get("source_notes", [])))
        if identity not in groups:
            groups[identity] = {**source, "quotes": []}
        quotes = source.get("quotes", [source["quote"]] if source.get("quote") else [])
        for quote in quotes:
            if quote not in groups[identity]["quotes"]:
                groups[identity]["quotes"].append(quote)
    return list(groups.values())


def display_answer(output, write=print):
    if output["status"] == "error":
        write("案内：" + output.get("message", "回答を作れませんでした。"))
        return
    if output.get("context_subject"):
        write("質問の対象：" + output["context_subject"] + "（直前の話題）")
    write("\n家通：" + output["answer"])
    if output.get("mode") == "general":
        write("回答方法：Sarashinaの一般知識（資料の参照なし）")
    elif output.get("mode") == "rag":
        write("回答方法：登録した資料を参照")
    elif output.get("mode") == "weather":
        data=output.get("weather_data")
        if data:
            write("回答方法：外部の天気情報を参照")
            write("情報の種類："+data["data_type"])
            write("取得時刻："+data["fetched_at"])
            write("出典：Open-Meteo https://open-meteo.com/")
        else:
            write("回答方法：天気の確認（情報を確定できませんでした）")
        write("")
        return
    if output.get("uses_unreviewed_ocr"):
        write("確認状態：回答の根拠に、人による校正前のOCR本文が含まれます。各資料の確認状態も参照してください。")
    for source in citation_groups(output.get("sources", [])):
        label = source["title"]
        if source.get("page"):
            label += "／" + source["page"]
        write("出典：" + label)
        if source.get("url"):
            write(source["url"])
        if source.get("image_path"):
            write("原画像：" + source["image_path"])
        if source.get("review_status"):
            write("資料の状態：" + source["review_status"])
        for note in source.get("source_notes", []):
            write("資料の注意：" + note)
        for quote in source.get("quotes", [source["quote"]] if source.get("quote") else []):
            write("根拠：" + quote)
    write("")


def run_chat(client=None, input_fn=None, write=print, database=DATABASE, client_factory=None,
             allow_unreviewed=True):
    input_fn = input if input_fn is None else input_fn
    client_factory = Sarashina if client_factory is None else client_factory
    write("富樫家通チャット")
    try:
        if client is None:
            key = read_api_key()
            if not key:
                raise RagError("env.localのSARASHINA_API_KEY=の右側にキーを貼り付けて保存し、もう一度起動してください。")
            client = client_factory(api_key=key)
            # 読み取った値を表示したり、環境変数へ書き込んだりしない。
            del key
        if isinstance(client, Sarashina) and client.progress is None:
            client.progress = write
        write("準備できました。質問を書いてEnterを押してください。")
        write("一般的な質問はSarashinaの知識で、家通などの質問は登録した書籍・Web資料を調べて答えます。")
        write("今の天気と今日・明日の予報も調べられます。場所の指定がない場合は野々市市付近として答えます。")
        write("資料を使う回答は、下書きと本文を読み比べてから表示します。")
        write("根拠の引用は登録本文から取り出します。回答までの時間も表示します。")
        write("8冊のOCR本文全体を検索します。未校正の本文を使った場合は、その状態も表示します。" if allow_unreviewed
              else "OCR未確認の本文を除外して回答します。")
        write("質問は1件ずつ入力してください。終了する時は「終了」と入力します。\n")
        write("人名を省略した続きの質問では、直前に話題にした人物名を使います。")
        subject = None
        while True:
            question = input_fn("あなた：").strip()
            if question.lower() in EXIT_WORDS:
                break
            if not question:
                continue
            if len(question) > 300:
                write("案内：質問は300文字以内で入力してください。")
                continue
            write("回答を考えています…")
            # 最初の回答が通信等で失敗しても、利用者が明示した人物名は次の質問へ残す。
            subject = next_subject(question, subject)
            started = perf_counter()
            try:
                output = answer_question(question, None, client, CACHE, local_database=database,
                                         web_only=False, allow_unreviewed=allow_unreviewed,
                                         conversation_subject=subject)
                if output.get("mode") in ("general","weather"):
                    subject = None
                display_answer(output, write)
            except RagError as exc:
                write("案内：" + str(exc))
            except OSError:
                write("案内：資料の読み込みに失敗しました。ファイルの場所を確認してください。")
            finally:
                write(f"処理時間：{perf_counter() - started:.1f}秒\n")
    except RagError as exc:
        write("案内：" + str(exc))
        return 2
    except (EOFError, KeyboardInterrupt):
        pass
    write("終了しました。")
    return 0
