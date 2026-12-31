"""短い根拠番号の変換と、未登録・異なる本の混同を拒否することを確認する。"""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evidence_transport import sentences, encode_request, decode_answer, source_groups
from persona import speak_as_iemichi
from pipeline import messages_for, review_messages, validate_answer
from sarashina import Sarashina, RagError, CHAT_MODEL


class EvidenceTransportTests(unittest.TestCase):
    def setUp(self):
        self.records = [
            {"id": "book-1", "title": "調査報告", "kind": "人物紹介", "source_title": "資料A",
             "text": "過去の調査では墓と考えられる穴があった。今回の穴から人骨は出土せず、墓とは断定できない。"},
            {"id": "book-2", "title": "別の調査", "kind": "人物紹介", "source_title": "資料B",
             "text": "河道の下層から弥生土器と石斧が見つかった。"}]

    def encoded(self, review=False):
        schema = "history_answer_review" if review else "history_answer"
        return encode_request(messages_for("何が見つかった？", self.records), schema)

    def reviewed(self, parts, refs=None):
        refs = self.encoded(True)[2] if refs is None else refs
        fields = {key: {"answer": "", "evidence": []} for key in source_groups(refs)}
        for key, part in zip(fields, parts):
            fields[key] = part
        return {key + "_" + field: value for key, part in fields.items() for field, value in part.items()}

    def test_sentence_split_preserves_every_character_and_negation(self):
        for text in [self.records[0]["text"], "短。　残りの記述です。\n", "abc\n長い一つの記述", "？？。"]:
            self.assertEqual("".join(sentences(text)), text)
        self.assertIn("墓とは断定できない", sentences(self.records[0]["text"])[1])

    def test_numbers_restore_literal_quotes_and_registered_sources(self):
        _, _, refs, is_review = self.encoded()
        raw = json.dumps({"answer": "今回の穴は墓とは断定できません。", "evidence": ["E2"]})
        output = validate_answer(decode_answer(raw, refs, is_review), self.records)
        self.assertEqual(output["sources"][0]["quote"], self.records[0]["text"].split("。", 1)[1])
        self.assertEqual(output["sources"][0]["id"], "book-1")

    def test_more_than_six_distinct_quotes_can_support_an_answer(self):
        record = {**self.records[0], "text": "".join(f"調査地点{i}の記述である。" for i in range(1, 9))}
        for review in (False, True):
            with self.subTest(review=review):
                _, schema, refs, _ = encode_request(messages_for("調査をまとめて", [record]),
                    "history_answer_review" if review else "history_answer")
                evidence_field = "B1_evidence" if review else "evidence"
                self.assertNotIn("maxItems", schema["properties"][evidence_field])
                part = {"answer": "八つの地点の調査記録がある。", "evidence": list(refs)}
                data = {"B1_answer": part["answer"], "B1_evidence": part["evidence"]} if review else part
                output = validate_answer(decode_answer(json.dumps(data), refs, review), [record])
                self.assertEqual(len(output["sources"][0]["quotes"]), 8)
                self.assertEqual(output["sources"][0]["quotes"][-1], "調査地点8の記述である。")

    def test_excess_reference_count_remains_invalid(self):
        _, _, refs, _ = self.encoded()
        raw = json.dumps({"answer": "説明", "evidence": ["E1"] * (len(refs) + 1)})
        with self.assertRaises(ValueError):
            decode_answer(raw, refs, False)

    def test_model_cannot_return_an_unknown_reference_or_arbitrary_quote(self):
        _, _, refs, _ = self.encoded()
        for chosen in [["E999"], ["金が出土した。"], [False], [None], []]:
            with self.subTest(chosen=chosen), self.assertRaises(ValueError):
                decode_answer(json.dumps({"answer": "説明", "evidence": chosen}), refs, False)

    def test_separate_books_get_separate_labels(self):
        _, _, refs, _ = self.encoded(True)
        raw = json.dumps(self.reviewed([
            {"answer": "今回の穴は墓とは断定できません。", "evidence": ["E2"]},
            {"answer": "河道の下層から弥生土器と石斧が見つかりました。", "evidence": ["E3"]}]))
        output = validate_answer(decode_answer(raw, refs, True), self.records)
        self.assertEqual(len(output["sources"]), 2)
        self.assertEqual(len(output["answer"].splitlines()), 2)
        self.assertIn("『資料A』では、", output["answer"])
        self.assertIn("『資料B』では、", output["answer"])

    def test_mixed_book_section_is_rejected(self):
        _, _, refs, _ = self.encoded(True)
        with self.assertRaises(ValueError):
            decode_answer(json.dumps(self.reviewed([
                {"answer": "これらを一つの時代と判断した。", "evidence": ["E2", "E3"]}])), refs, True)

    def test_bullets_show_separate_lines_without_internal_reference_labels(self):
        _, _, refs, _ = self.encoded(True)
        raw = json.dumps(self.reviewed([
            {"answer": "・過去の調査では穴があった。　【E1】・今回は墓と断定できません。【E2】", "evidence": ["E1", "E2"]},
            {"answer": "・河道の下層に石斧があった。【E3】", "evidence": ["E3"]}]))
        output = validate_answer(decode_answer(raw, refs, True), self.records)
        self.assertEqual(output["answer"].splitlines(), [
            "『資料A』では", "・過去の調査では穴があった。", "・今回は墓と断定できません。",
            "『資料B』では", "・河道の下層に石斧があった。",
        ])
        self.assertEqual(output["sources"][1]["quote"], self.records[1]["text"])

    def test_excavation_answer_keeps_numbers_and_negation_in_iemichis_voice(self):
        self.records[0]["text"] = "28・29は中国青磁碗である。43は中国青磁碗である。中層からは出土しませんでした。"
        _, _, refs, _ = self.encoded(True)
        raw = json.dumps(self.reviewed([{
            "answer": "はい、青磁碗が出土したとされています。【E1】では28・29が青磁碗とされ、では43も青磁碗と記されています。中層からは出土しませんでした。資料には「中層からは出土しませんでした。」とあります。",
            "evidence": ["E1", "E2", "E3"],
        }]))
        output = validate_answer(decode_answer(raw, refs, True), self.records)
        answer = speak_as_iemichi(output["answer"])
        self.assertEqual(answer, "うん、青磁碗が出土したとされているよ。28・29が青磁碗とされ、43も青磁碗と書いてあるよ。中層からは出土しなかったよ。資料には「中層からは出土しませんでした。」とあるよ。")
        self.assertIn("中層からは出土しませんでした。", output["sources"][0]["quotes"])

    def test_identical_source_sections_share_one_body_and_keep_both_sources(self):
        self.records[1]["text"] = self.records[0]["text"]
        _, _, refs, _ = self.encoded(True)
        body = "・過去の調査では穴があった。"
        raw = json.dumps(self.reviewed([
            {"answer": body, "evidence": ["E1"]},
            {"answer": body, "evidence": ["E3"]}]))
        output = validate_answer(decode_answer(raw, refs, True), self.records)
        self.assertEqual(output["answer"], body)
        self.assertEqual([source["id"] for source in output["sources"]], ["book-1", "book-2"])

    def test_insufficient_response_cannot_hide_generated_claims(self):
        _, _, refs, _ = self.encoded()
        valid = decode_answer(json.dumps({"answer": "", "evidence": []}), refs, False)
        self.assertEqual(json.loads(valid)["source_ids"], [])
        self.assertEqual(json.loads(decode_answer(json.dumps(self.reviewed([], refs)), refs, True))["status"], "insufficient")
        for data, review in [({"answer": "架空の説明", "evidence": []}, False),
                             (self.reviewed([{"answer": "架空の説明", "evidence": []}]), True),
                             ({"answer": "", "evidence": ["E1"]}, False)]:
            with self.assertRaises(ValueError):
                decode_answer(json.dumps(data), refs, review)

    def test_review_does_not_send_draft_quotes_twice_or_add_uncited_documents(self):
        draft = json.dumps({"status": "answered", "answer": "説明", "source_ids": ["book-1"],
                            "evidence": [{"id": "book-1", "quote": self.records[0]["text"]}]})
        wire, _, refs, _ = encode_request(review_messages("質問", self.records, draft), "history_answer_review")
        payload = json.loads(wire[1]["content"])
        self.assertNotIn("evidence", payload["draft_answer"])
        self.assertEqual([r["id"] for r in payload["documents"]], ["book-1"])
        self.assertEqual({r["id"] for r in refs.values()}, {"book-1"})

    def test_real_client_uses_compact_wire_schema_and_restores_public_format(self):
        client = Sarashina(api_key="fake-key-not-sent")
        response = {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps({
            "answer": "今回の穴は墓とは断定できません。", "evidence": ["E2"]})}}]}
        with patch.object(client, "request", return_value=response) as send:
            raw = client.completion(CHAT_MODEL, messages_for("質問", self.records), response_format={
                "type": "json_schema", "json_schema": {"name": "history_answer", "schema": {}}})
        payload = send.call_args.args[1]
        self.assertNotIn("source_ids", payload["response_format"]["json_schema"]["schema"]["properties"])
        self.assertEqual(json.loads(raw)["evidence"][0]["quote"], self.records[0]["text"].split("。", 1)[1])

    def test_invalid_compact_response_is_safe_error_not_draft(self):
        client = Sarashina(api_key="fake-key-not-sent")
        response = {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps({
            "answer": "説明", "evidence": ["E999"]})}}]}
        with patch.object(client, "request", return_value=response), self.assertRaises(RagError):
            client.completion(CHAT_MODEL, messages_for("質問", self.records), response_format={
                "type": "json_schema", "json_schema": {"name": "history_answer", "schema": {}}})

    def test_overlong_and_malformed_review_are_rejected(self):
        _, _, refs, _ = self.encoded(True)
        for data in [[], None, {"parts": "not a list"},
                     self.reviewed([{"answer": "あ" * 601, "evidence": ["E1"]}])]:
            with self.subTest(data=str(data)[:50]), self.assertRaises(ValueError):
                decode_answer(json.dumps(data), refs, True)

    def test_source_qualification_is_retained_without_inventing_a_paraphrase(self):
        refs = {"E1": {"id": "book-1", "title": "資料A", "quote": "米を六升食べたとあるが、六升は大げさですね。"}}
        raw = json.dumps(self.reviewed([{"answer": "米を六升食べたと記されています。", "evidence": ["E1"]}], refs))
        output = json.loads(decode_answer(raw, refs, True))
        self.assertIn("「六升は大げさですね」", output["answer"])
        self.assertEqual(output["evidence"][0]["quote"], refs["E1"]["quote"])

    def test_negation_is_restored_and_existing_caveat_is_not_duplicated(self):
        _, _, refs, _ = self.encoded(True)
        for answer, expected in [("穴が見つかりました。", "記録には「今回の穴から人骨は出土せず、墓とは断定できない」"),
                                 ("今回の穴は墓と断定することはできません。", None)]:
            raw = json.dumps(self.reviewed([{"answer": answer, "evidence": ["E2"]}]))
            output = json.loads(decode_answer(raw, refs, True))["answer"]
            if expected:
                self.assertIn(expected, output)
            else:
                self.assertEqual(output, answer)

    def test_wire_schema_limits_each_book_field_to_its_own_evidence(self):
        wire, schema, refs, _ = self.encoded(True)
        fields = schema["properties"]
        self.assertEqual(fields["B1_evidence"]["items"]["enum"], ["E1", "E2"])
        self.assertEqual(fields["B2_evidence"]["items"]["enum"], ["E3"])
        self.assertEqual(json.loads(wire[1]["content"])["source_groups"], {"B1": "資料A", "B2": "資料B"})

    def test_a_different_books_single_reference_is_rejected_in_wrong_field(self):
        _, _, refs, _ = self.encoded(True)
        # 参照が一冊分だけでも、B1に別の本の根拠を付けることは認めない。
        with self.assertRaises(ValueError):
            decode_answer(json.dumps(self.reviewed([{"answer": "土器の説明", "evidence": ["E3"]}])), refs, True)

    def test_unused_book_field_does_not_suppress_a_supported_answer(self):
        _, _, refs, _ = self.encoded(True)
        raw = json.dumps(self.reviewed([{"answer": "墓とは断定できません。", "evidence": ["E2"]}]))
        output = json.loads(decode_answer(raw, refs, True))
        self.assertEqual(output["status"], "answered")
        self.assertEqual(output["source_ids"], ["book-1"])
        self.assertNotIn("資料B", output["answer"])

    def test_real_review_client_restores_both_books_instead_of_rejecting_combined_evidence(self):
        client = Sarashina(api_key="fake-key-not-sent")
        content = json.dumps(self.reviewed([
            {"answer": "今回の穴は墓とは断定できません。", "evidence": ["E2"]},
            {"answer": "弥生土器と石斧が見つかりました。", "evidence": ["E3"]}]))
        response = {"choices": [{"finish_reason": "stop", "message": {"content": content}}]}
        with patch.object(client, "request", return_value=response):
            raw = client.completion(CHAT_MODEL, messages_for("質問", self.records), response_format={
                "type": "json_schema", "json_schema": {"name": "history_answer_review", "schema": {}}})
        output = validate_answer(raw, self.records)
        self.assertEqual({r["id"] for r in output["sources"]}, {"book-1", "book-2"})


if __name__ == "__main__":
    unittest.main()
