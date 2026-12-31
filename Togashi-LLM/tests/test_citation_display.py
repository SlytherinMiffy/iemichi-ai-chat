"""同じ出典の別チャンクにある根拠を、表示時に失わないことを確認する。"""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from interactive import display_answer


class CitationDisplayTests(unittest.TestCase):
    def source(self, ident, quote, **changes):
        return {"id": ident, "title": "試験用資料", "url": "https://example.org/book",
                "page": "", "review_status": "登録資料", "reviewed": True,
                "quote": quote, "quotes": [quote], **changes}

    def display(self, sources):
        lines = []
        display_answer({"status": "answered", "answer": "資料の説明だよ。", "mode": "rag",
                        "sources": sources}, lines.append)
        return lines

    def test_same_web_page_keeps_quotes_from_both_chunks(self):
        first = self.source("chunk-a", "子ぎつねを助けたという伝承がある。")
        second = self.source("chunk-b", "小豆飯が赤ままの基になったと言われている。")
        before = [dict(first), dict(second)]
        lines = self.display([first, second])
        self.assertEqual(lines.count("出典：試験用資料"), 1)
        self.assertIn("根拠：" + first["quote"], lines)
        self.assertIn("根拠：" + second["quote"], lines)
        self.assertEqual([first, second], before)

    def test_overlapping_quote_lists_are_merged_in_order(self):
        lines = self.display([
            self.source("a", "共通の記述。", quotes=["共通の記述。", "最初の補足。"]),
            self.source("b", "共通の記述。", quotes=["共通の記述。", "次の補足。"]),
        ])
        self.assertEqual([line for line in lines if line.startswith("根拠：")],
                         ["根拠：共通の記述。", "根拠：最初の補足。", "根拠：次の補足。"])

    def test_unknown_page_does_not_hide_another_original_image(self):
        lines = self.display([
            self.source("a", "一枚目の記述。", image_path="C:/book/001.jpg"),
            self.source("b", "二枚目の記述。", image_path="C:/book/002.jpg"),
        ])
        self.assertIn("原画像：C:/book/001.jpg", lines)
        self.assertIn("原画像：C:/book/002.jpg", lines)
        self.assertEqual(lines.count("出典：試験用資料"), 2)

    def test_different_review_statuses_remain_visible(self):
        lines = self.display([
            self.source("a", "照合した抜粋。", review_status="抜粋を元画像と照合（Codex）"),
            self.source("b", "未照合の文章。", reviewed=False, review_status="OCR本文未確認"),
        ])
        self.assertIn("資料の状態：抜粋を元画像と照合（Codex）", lines)
        self.assertIn("資料の状態：OCR本文未確認", lines)
        self.assertIn("根拠：未照合の文章。", lines)

    def test_legacy_single_quote_is_preserved(self):
        source = self.source("old", "以前の形式の引用。")
        del source["quotes"]
        self.assertIn("根拠：以前の形式の引用。", self.display([source]))


if __name__ == "__main__":
    unittest.main()
