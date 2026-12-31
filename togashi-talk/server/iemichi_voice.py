"""家通の音声合成を別プロセスで動かし、チャットサーバーから使えるようにする。

合成に使うライブラリは data/iemichi-voice/venv にだけ入れてあるため、サーバー本体のPythonには
追加のインストールがいらない。プロセスは最初の合成（サーバー起動時の準備）で起動し、サーバーの終了と同時に終わる。
"""

import json
from pathlib import Path
import subprocess
import sys
from threading import Timer


SERVER_DIR = Path(__file__).resolve().parent
VOICE_DIR = SERVER_DIR.parent / "data" / "iemichi-voice"
PYTHON = VOICE_DIR / "venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
VOICES = ("F", "G-1", "G-2", "G-3", "G-4", "G-5")  # 声の指定がないときは先頭を使う
MAX_TEXT_LENGTH = 2000
TIMEOUT = 180

_worker = None


def _start():
    if not PYTHON.is_file():
        raise FileNotFoundError("家通の音声が準備されていません。scripts/setup-iemichi-voice.py を実行してください。")
    return subprocess.Popen(
        [str(PYTHON), "-B", "-X", "utf8", str(SERVER_DIR / "iemichi_tts.py")],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def _read_header(worker):
    line = worker.stdout.readline()
    if not line:
        raise OSError("家通の音声プロセスが終了しました。")
    return json.loads(line)


def synthesize(text, voice=VOICES[0]):
    """本文を選ばれた声のWAVにする。呼び出し側（lan_server.py）が1件ずつ呼ぶ。"""
    global _worker
    if _worker is None or _worker.poll() is not None:
        _worker = _start()
        starting = True
    else:
        starting = False
    worker = _worker
    # 応答が返らないときはプロセスを止める。次の読み上げで起動し直す。
    timer = Timer(TIMEOUT, worker.kill)
    timer.start()
    try:
        if starting:
            _read_header(worker)
        worker.stdin.write(json.dumps({"text": text, "voice": voice}).encode() + b"\n")
        worker.stdin.flush()
        header = _read_header(worker)
        if "error" in header:
            raise ValueError(header["error"])
        audio = worker.stdout.read(header["size"])
        if len(audio) != header["size"]:
            raise OSError("家通の音声を最後まで受け取れませんでした。")
        return audio
    finally:
        timer.cancel()
