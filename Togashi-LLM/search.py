"""第1段階：質問に関係する資料を検索する。外部API・追加ライブラリは不要。"""

import argparse
from collections import Counter
import json
import math
from pathlib import Path
import unicodedata


DATA_PATH = Path(__file__).resolve().parent / "data" / "knowledge.jsonl"


def terms(text):
    """日本語を2文字・3文字のまとまりに分ける、学習用の簡易処理。"""
    text = unicodedata.normalize("NFKC", text).lower()
    # 「キツネ」と「きつね」など、カタカナとひらがなの表記をそろえる。
    text = "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in text)
    text = "".join(c for c in text if c.isalnum())
    return Counter(text[i:i + n] for n in (2, 3) for i in range(len(text) - n + 1))


def unit_vector(counts, idf, unknown_idf):
    """語の出現回数と珍しさを使って数値化し、比較しやすい長さにそろえる。"""
    vector = {term: (1 + math.log(count)) * idf.get(term, unknown_idf)
              for term, count in counts.items()}
    length = math.sqrt(sum(value * value for value in vector.values()))
    return {term: value / length for term, value in vector.items()} if length else {}


def rank(question, records):
    """質問と似ている順に、（一致度, 資料）を返す。一つも文字が重ならない資料は除く。"""
    documents = [terms(record["title"] + " " + record["text"]) for record in records]
    # 多くの資料に共通する語より、特定の資料に出る語を重視する（TF-IDF）。
    frequency = Counter(term for document in documents for term in document)
    idf = {term: math.log((len(records) + 1) / (count + 1)) + 1
           for term, count in frequency.items()}
    unknown_idf = math.log(len(records) + 1) + 1
    query = unit_vector(terms(question), idf, unknown_idf)
    scored = []
    for record, document in zip(records, documents):
        vector = unit_vector(document, idf, unknown_idf)
        score = sum(value * vector.get(term, 0) for term, value in query.items())
        if score > 0:
            scored.append((score, record))
    return sorted(scored, key=lambda pair: pair[0], reverse=True)


def search(question, limit=3, data_path=DATA_PATH):
    records = [json.loads(line) for line in data_path.read_text(encoding="utf-8").splitlines()
               if line.strip()]
    return [{"score": score, "record": record} for score, record in rank(question, records)[:limit]]


def main():
    parser = argparse.ArgumentParser(description="富樫家通の資料を探す学習用プログラム")
    parser.add_argument("question", help="調べたい質問")
    parser.add_argument("--limit", type=int, default=3, help="表示する資料数（既定：3）")
    args = parser.parse_args()
    if not args.question.strip():
        parser.error("質問を入力してください。")
    if args.limit < 1:
        parser.error("--limit は1以上にしてください。")
    results = search(args.question, args.limit)
    print("【資料の検索結果】まだLLMによる回答生成は行っていません。")
    if not results:
        print("文字が一致する資料は見つかりませんでした。")
    for rank, result in enumerate(results, start=1):
        record = result["record"]
        print(f"\n{rank}. {record['title']} [{record['id']}] 一致度={result['score']:.3f}")
        print(f"区分：{record['kind']}")
        print(record["text"])
        print(f"出典：{record['source_url']}")
    print("\n注意：一致度は正答率ではありません。資料に答えがあるか、本文を確認してください。")


if __name__ == "__main__":
    main()
