import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from answer_optimization import compact_quantity_answer, simple_quantity_question
from pipeline import validate_answer, review_answer
from numeric_evidence import repair_numeric_quotes


class AnswerOptimizationTests(unittest.TestCase):
    def make(self, records, answer, quotes):
        raw = json.dumps(
            {
                "status": "answered",
                "answer": answer,
                "source_ids": [r["id"] for r in records],
                "evidence": [{"id": id, "quote": quote} for id, quote in quotes],
            }
        )
        return raw, validate_answer(raw, records)

    def test_repeated_rice_descriptions_become_one_answer_with_caveat(self):
        a = {
            "id": "a",
            "title": "米",
            "source_title": "記録",
            "kind": "伝承",
            "reviewed": False,
            "text": "一日に米を六升食べたとあるが、六升は大げさですね。",
        }
        b = {**a, "id": "b", "source_title": "物語", "text": "一度に三升の茶碗を平らげ、一日六升を食べたと伝えられる。"}
        _, out = self.make(
            [a, b],
            "『記録』では、資料には、僕は一日に米を六升食べたと記されているよ。\n『物語』では、僕は一度に三升の茶碗を平らげ、一日で六升食べたと伝わっているよ。",
            [("a", a["text"]), ("b", b["text"])],
        )
        fixed = compact_quantity_answer("家通は一日にどれくらい米を食べたの？", out, [a, b])
        self.assertTrue(fixed["answer"].startswith("僕は"))
        self.assertIn("六升は大げさですね", fixed["answer"])
        self.assertEqual(len(fixed["sources"]), 1)
        self.assertNotIn("『", fixed["answer"])
        self.assertTrue(fixed["uses_unreviewed_ocr"])

    def test_moat_keeps_width_evidence_and_removes_artifact_quote(self):
        a = {
            "id": "a",
            "title": "堀",
            "source_title": "調査報告",
            "kind": "報告",
            "text": "堀の下幅約1mである。直径約5cmの鏡が出土した。",
        }
        _, out = self.make([a], "下幅は約1mだよ。", [("a", "堀の下幅約1mである。"), ("a", "直径約5cmの鏡が出土した。")])
        fixed = compact_quantity_answer("堀の下幅はどれくらい？", out, [a])
        self.assertEqual(fixed["sources"][0]["quotes"], ["堀の下幅約1mである。"])

    def test_comparison_and_multiple_attributes_are_not_compacted(self):
        for q in ("米の量を資料ごとに比較して", "堀の下幅と深さはどれくらい？", "家通の身長を詳しく教えて"):
            self.assertFalse(simple_quantity_question(q), q)
            out = {"status": "answered", "answer": "詳細な説明", "sources": []}
            self.assertIs(compact_quantity_answer(q, out, []), out)

    def test_simple_quantity_unsupported_optional_ratio_does_not_trigger_second_review(self):
        a = {
            "id": "a",
            "title": "米",
            "source_title": "記録",
            "kind": "伝承",
            "text": "一日に米を六升食べたとあるが、六升は大げさですね。",
        }
        raw, _ = self.make([a], "一日に米を六升食べたと伝わっているよ。これは四倍以上なんだ。", [("a", a["text"])])
        client = Mock()
        client.completion.return_value = raw
        out = review_answer("米の量は？", [a], raw, client)
        self.assertEqual(client.completion.call_count, 1)
        self.assertIn("六升", out["answer"])
        self.assertIn("大げさ", out["answer"])
        self.assertNotIn("四倍", out["answer"])
        self.assertFalse(repair_numeric_quotes("米の量は？", out, [a])[1])

    def test_different_numbers_and_qualifying_followup_are_not_lost(self):
        a = {"id": "a", "title": "堀", "source_title": "報告A", "kind": "報告", "text": "下幅約1mである。"}
        b = {**a, "id": "b", "source_title": "報告B", "text": "下幅約2mである。"}
        _, out = self.make(
            [a, b], "『報告A』では、下幅約1mだよ。\n『報告B』では、下幅約2mだよ。", [("a", a["text"]), ("b", b["text"])]
        )
        self.assertIs(compact_quantity_answer("下幅は？", out, [a, b]), out)
        _, out = self.make([a], "下幅約1mだよ。ただし別の調査区の値だよ。", [("a", a["text"])])
        self.assertIn("ただし別の調査区", compact_quantity_answer("下幅は？", out, [a])["answer"])


if __name__ == "__main__":
    unittest.main()
