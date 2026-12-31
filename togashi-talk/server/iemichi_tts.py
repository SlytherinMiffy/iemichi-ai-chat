"""富樫家通の専用音声を合成する。

声は特定の人物やキャラクターの録音から作ったものではなく、文章の指示から作った
voices/ の見本を使う。モデルは Irodori-TTS v5-Small-MF（MIT）のONNX版で、
data/iemichi-voice の環境で動かす。準備は scripts/setup-iemichi-voice.py で行う。

iemichi_voice.py から起動され、標準入力の1行（JSON）を1回の依頼として受け取る。
標準出力には {"size": バイト数} の1行に続けてWAVを、失敗時は {"error": 理由} を返す。
"""

import io
import json
import os
from pathlib import Path
import re
import sys
import unicodedata
import wave

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer


APP_DIR = Path(__file__).resolve().parents[1]
MODEL_DIR = APP_DIR / "data" / "iemichi-voice" / "model"
SAMPLE_DIR = Path(__file__).with_name("voices")

SAMPLE_RATE = 24000
LATENT_DIM = 32
TEXT_TOKENS, CAPTION_TOKENS = 128, 64
BOS, PAD = 1, 3
STEPS = 4
SEED = 5
MAX_FRAMES = 750  # 1区切りの上限は30秒
CHUNK_LENGTH = 70
PAUSE_SECONDS = 0.22

# 文の内容に合わせた話し方。上の場面から調べ、最初に当てはまったものを使う。
# 指示は左から、F、G-1、G-2〜G-4、G-5の順。公式の一覧（docs/tags.csv）でよく使われる英語から選ぶ。
DELIVERIES = [(re.compile(pattern), [f"[{delivery}]" for delivery in deliveries]) for pattern, *deliveries in (
    (r"亡くな|滅び|悲し|焼け|攻め",
     "serious, reflective", "serious, reflective", "low, serious", "serious, reflective"),
    (r"ごめん|[分わ]からな|出てこな|見つからな|言えな|覚えてな",
     "apologetic, gentle", "calm, apologetic", "low, apologetic", "calm, apologetic"),
    (r"照れ|ほめて|褒めて",
     "shy, sweet", "quietly amused, calm", "low, quietly amused", "quietly amused, calm"),
    (r"さみし|さびし|寂し|残念",
     "wistful, gentle", "quietly reflective, gentle", "low, wistful", "quietly reflective, gentle"),
    (r"^え[えっ]?、.*\?",
     "surprised, curious", "quietly realizing, low", "low, quietly surprised", "quietly surprised, calm"),
    (r"^(お[おっ]|え[えっ]|へえ|わあ|なんと)|すご|びっくり|大げさ",
     "amazed, excited", "quietly impressed, calm", "low, quietly impressed", "quietly impressed, calm"),
    (r"\?",
     "sweetly curious, playful", "calmly curious, gentle", "low, calmly curious", "calmly curious, gentle"),
    (r"!|うれし|ありがと",
     "cheerful and affectionate", "quietly happy, calm", "low, quietly pleased", "quietly happy, calm"),
    (r"昔|むかし|ころ|頃|年に|伝わ|言われ|[たいん]だ[。よ]|った",
     "animated storytelling", "low, measured storytelling tone", "low, measured storytelling tone", "measured storytelling tone"),
    (r"",
     "warm, smiling tone", "calm and composed", "low-pitched, calm", "calm and composed"),
)]
# 声ごとに使う話し方の列。声の名前は iemichi_voice.py の VOICES とそろえる。
# F以外は低く落ち着いた声なので、「！」で声を張らせず、速さだけを CALM_RATE 倍にする。
DELIVERY_COLUMNS = {"F": 0, "G-1": 1, "G-2": 2, "G-3": 2, "G-4": 2, "G-5": 3}
CALM_RATE = 1.25

# 読み間違えやすい固有名詞と昔の言葉。public/furigana.js の names と読みをそろえる。
READINGS = {
    "富樫館跡": "とがしやかたあと", "富樫館": "とがしやかた", "富樫": "とがし", "冨樫": "とがし",
    "家通": "いえみち", "家国": "いえくに", "高家": "たかいえ", "野々市": "ののいち",
    "鬼渡峠": "おにわたりとうげ", "安宅の関": "あたかのせき", "安宅": "あたか", "六升": "六しょう", "仔狐": "こぎつね",
    "加賀国": "かがのくに", "加賀": "かが", "白山": "はくさん", "白狐": "びゃっこ", "政親": "まさちか", "泰高": "やすたか",
    "一向一揆": "いっこういっき",
}
READING_PATTERN = re.compile("|".join(sorted(READINGS, key=len, reverse=True)))
KANJI_WITH_READING = re.compile(r"([\u4e00-\u9fff々〆ヶ]+)[（(]([ぁ-んー]+)[）)]")


def spoken_text(text):
    """画面用の文を、声に出して読む文に直す。"""

    def use_reading(match):
        # 「守護（しゅご）」は一度だけ読む。読みが漢字の一部にしか当たらないときは漢字に任せる。
        kanji, reading = match.groups()
        return reading if len(kanji) <= len(reading) <= 4 * len(kanji) else kanji

    text = KANJI_WITH_READING.sub(use_reading, text)
    text = READING_PATTERN.sub(lambda match: READINGS[match.group()], text)
    text = re.sub(r"(?<=\d)\s*−\s*(?=\d)", "ひく", text).replace("π", "パイ")  # 「×」「÷」「＝」はそのまま読める
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"[\[\]<>*#`_|]", "", text)  # 角括弧などは声の指示として扱われるため除く
    text = re.sub(r"^\s*[・\-]\s*", "", text, flags=re.MULTILINE)
    return re.sub(r"[~〜]", "ー", text)


def split_text(text, limit=CHUNK_LENGTH):
    """文の切れ目で分け、短い文は続けて読めるようにまとめる。"""
    sentences = [part.strip() for part in re.findall(r"[^。!?\n]*[。!?]+[」』)]*|[^。!?\n]+", text)]
    pieces = []
    for sentence in filter(None, sentences):
        while len(sentence) > limit:
            cut = max(sentence.rfind("、", 1, limit), sentence.rfind(" ", 1, limit)) + 1 or limit
            pieces.append(sentence[:cut])
            sentence = sentence[cut:].strip()
        if sentence:
            pieces.append(sentence)
    chunks = []
    for piece in pieces:
        if chunks and len(chunks[-1]) + len(piece) <= limit:
            chunks[-1] += piece
        else:
            chunks.append(piece)
    return [chunk for chunk in chunks if re.search(r"\w", chunk)]


def directed(chunk, voice):
    """文ごとに話し方の指示を付ける。同じ話し方が続くときは重ねて付けない。"""
    text, current = "", None
    for sentence in re.findall(r"[^。!?]*[。!?]*[」』)]*", chunk):
        if not sentence:
            continue
        delivery = next(tags for pattern, tags in DELIVERIES if pattern.search(sentence))[DELIVERY_COLUMNS[voice]]
        if delivery != current and re.search(r"\w", sentence):
            text, current = text + delivery, delivery
        text += sentence
    if voice == "F":
        return text
    return re.sub(r"[!?]*![!?]*", lambda marks: "?" if "?" in marks.group() else "。", text)


def tag_layout(tokens):
    """先頭の [話し方] は、文字数ではなく1つの合図として長さを数える。"""
    silent = np.ones(TEXT_TOKENS, bool)
    unit = np.full(TEXT_TOKENS, -1, np.int64)
    inside, index = False, -1
    for position, token in enumerate(tokens):
        if "[" in token and not inside:
            inside, index = True, index + 1
        silent[position] = inside
        if inside:
            unit[position] = index
        if "]" in token:
            inside = False
    return silent, unit


def end_of_speech(latent, window=20):
    """音声の後ろに続く無音の始まりを探す。"""
    padded = np.concatenate([latent, np.zeros((window - 1, latent.shape[1]), latent.dtype)])
    for start in range(1, len(latent)):
        part = padded[start:start + window]
        if part.std() < 0.05 and abs(part.mean()) < 0.1:
            return start
    return len(latent)


def faster(audio, rate):
    """声の高さを変えずに速くする。30ミリ秒ずつ取り出し、波形がいちばん合う位置でつなぐ（WSOLA）。"""
    size, reach = SAMPLE_RATE * 30 // 1000, SAMPLE_RATE * 20 // 1000  # 取り出す長さと、つなぐ位置を探す範囲
    hop, margin = size // 2, 2 * size + reach
    window = np.hanning(size + 1)[:-1]
    fade = np.hanning(2 * size + 1)[:size]
    source = np.pad(audio.astype(np.float64), margin)
    output = np.zeros(round(len(audio) / rate) + 2 * size)
    following = margin  # 前に取り出した音がそのまま続く位置
    for position in range(0, len(output) - 2 * size + hop, hop):
        start = margin + round(position * rate) - reach // 2
        piece = source[following:following + size]
        if not start <= following < start + reach:
            nearby = np.lib.stride_tricks.sliding_window_view(source[start:start + reach + size - 1], size)
            likeness = nearby @ piece / np.sqrt((nearby ** 2).sum(1) * (piece ** 2).sum() + 1e-9)
            following = start + int(likeness.argmax())
            piece = piece * (1 - fade) + source[following:following + size] * fade
        output[position:position + size] += piece * window
        following += hop
    return output[:-2 * size].astype(np.float32)


def to_wav(audio, rate=SAMPLE_RATE):
    level = np.sqrt(np.mean(audio ** 2)) or 1.0
    audio = audio * min(0.1 / level, 0.95 / (np.abs(audio).max() or 1.0))
    stream = io.BytesIO()
    with wave.open(stream, "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(rate)
        output.writeframes((audio * 32767).astype("<i2").tobytes())
    return stream.getvalue()


class IemichiVoice:
    def __init__(self, model_dir=MODEL_DIR, threads=None):
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads or min(6, os.cpu_count() or 4)
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        self.sessions = {
            name: ort.InferenceSession(str(Path(model_dir) / file), options, providers=["CPUExecutionProvider"])
            for name, file in (("text", "text_frontend.int8.onnx"), ("duration", "duration.int8.onnx"),
                               ("dit", "dit.int8_dyn.onnx"), ("decoder", "fast_decoder_24k.onnx"))
        }
        self.tokenizer = Tokenizer.from_file(str(Path(model_dir) / "tokenizer.json")).compile()

    def load_voice(self, voice):
        with np.load(SAMPLE_DIR / f"{voice}.npz") as sample:
            self.set_voice(*(sample[name] for name in ("speaker", "speaker_mask", "style", "style_mask")))

    def set_voice(self, speaker, speaker_mask, style=None, style_mask=None):
        """声の見本（speaker）と話し方（style）を、全部の文で共通に使う。"""
        empty = np.zeros((1, CAPTION_TOKENS, 512), np.float32), np.zeros((1, CAPTION_TOKENS), bool)
        if style is None:
            style, style_mask = empty
        self.voice = {"speaker": speaker, "speaker_mask": speaker_mask, "voice": empty[0], "voice_mask": empty[1],
                      "style": style, "style_mask": style_mask}

    def token_ids(self, text, length):
        ids = [BOS, *self.tokenizer.encode(text, add_special_tokens=False).ids]
        if len(ids) > length:
            raise ValueError("1区切りの文が長すぎます。")
        padded = np.full((1, length), PAD, np.int64)
        padded[0, :len(ids)] = ids
        return ids, padded, np.arange(length)[None] < len(ids)

    def latent(self, text, seed=SEED):
        ids, padded, mask = self.token_ids(text, TEXT_TOKENS)
        state = self.sessions["text"].run(None, {"ids": padded, "mask": mask})[0]
        silent, unit = tag_layout([self.tokenizer.id_to_token(token) or "" for token in ids])
        log_frames = self.sessions["duration"].run(None, {
            "text": state, **self.voice, "silent": silent, "unit": unit,
            "scope_source": np.full((TEXT_TOKENS, 7), -1, np.int64),
        })[0]
        frames = int(np.clip(round(float(np.expm1(log_frames[0]))), 12, MAX_FRAMES))

        condition = {
            "text": state, "text_mask": mask, **self.voice,
            "prefix": np.zeros((1, 25, 768), np.float32), "prefix_mask": np.zeros((1, 25), bool),
            "prefix_positions": np.arange(25, dtype=np.int64)[None] * 4, "target_start": np.zeros(1, np.int64),
            "latent_mask": np.ones((1, frames), bool),
        }
        dit = self.sessions["dit"]
        condition = {item.name: condition[item.name] for item in dit.get_inputs() if item.name in condition}
        x = np.random.default_rng(seed).standard_normal((1, frames, LATENT_DIM), np.float32)
        delta = np.full(1, 1 / STEPS, np.float32)
        for step in range(STEPS):
            time = np.full(1, 1 - step / STEPS, np.float32)
            x = x - dit.run(None, {"x_t": x, "t": time, "delta_t": delta, **condition})[0] / STEPS
        return x[0, :end_of_speech(x[0])]

    def decode(self, latent):
        audio = self.sessions["decoder"].run(None, {"latent": latent[None]})[0].reshape(-1)
        fade = np.linspace(0, 1, SAMPLE_RATE // 200, dtype=np.float32)  # 切れ目の雑音を防ぐ
        audio[:len(fade)] *= fade
        audio[-len(fade):] *= fade[::-1]
        return audio

    def speak(self, text, voice="F"):
        """load_voice か set_voice で選んだ見本を使い、voice の話し方で読む。"""
        pause = np.zeros(int(PAUSE_SECONDS * SAMPLE_RATE), np.float32)
        parts = []
        for chunk in split_text(spoken_text(text)):
            script = directed(chunk, voice)
            try:
                latent = self.latent(script)
            except ValueError:  # 短い文が続いて指示が多すぎるときは、最初の話し方だけにする
                first = script.index("]") + 1
                latent = self.latent(script[:first] + re.sub(r"\[.*?\]", "", script[first:]))
            parts += [self.decode(latent), pause]
        if not parts:
            raise ValueError("読み上げる文がありません。")
        audio = np.concatenate(parts[:-1])
        return audio if voice == "F" else faster(audio, CALM_RATE)


def main():
    output = sys.stdout.buffer
    engine = IemichiVoice()
    output.write(b'{"ready": true}\n')
    output.flush()
    for line in sys.stdin.buffer:
        try:
            request = json.loads(line)
            voice = request.get("voice", "F")
            engine.load_voice(voice)
            audio = to_wav(engine.speak(request["text"], voice))
            output.write(json.dumps({"size": len(audio)}).encode() + b"\n" + audio)
        except Exception as error:  # 1回の失敗で常駐プロセスを止めない
            output.write(json.dumps({"error": f"{type(error).__name__}: {error}"}).encode() + b"\n")
        output.flush()


if __name__ == "__main__":
    main()
