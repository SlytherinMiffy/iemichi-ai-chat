"""公開版の動作確認用に新しい資料と索引を作成する。既存の資料には書き込まない。"""
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "Togashi-LLM"


def main():
    data = BACKEND / "data"
    data.mkdir(exist_ok=True)
    if any(data.iterdir()):
        sys.exit("既存の data フォルダにファイルがあります。デモの作成を中止しました。")
    sample = json.loads((ROOT / "examples/demo.json").read_text(encoding="utf-8"))
    with (data / "knowledge.jsonl").open("x", encoding="utf-8") as file:
        print(json.dumps(sample, ensure_ascii=False), file=file)
    subprocess.run([sys.executable, "-B", "-X", "utf8", "main.py", "build"], cwd=BACKEND, check=True)


if __name__ == "__main__":
    main()
