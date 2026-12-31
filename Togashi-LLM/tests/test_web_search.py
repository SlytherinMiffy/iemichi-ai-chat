"""富樫家と関係のない質問だけをネットで調べ、見つけたページに書いてあることだけで答えることの確認。通信はしない。"""
from datetime import datetime
import io
import json
from pathlib import Path
import sys
from threading import Event
import unittest
from unittest.mock import Mock, patch
from urllib.error import URLError

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import general
import voice
import web_search
from app_server import ChatServer
from general import CHAT, KNOWLEDGE, US
from sarashina import RagError
from test_general import RAG, client as general_client, requests

PAGES = [{"title": "空はなぜ青いの？", "url": "https://kids.example.jp/sky", "site": "kids.example.jp", "date": "2026-09-01",
          "text": "太陽の光が空気の分子に当たると、青い光が散らばる。空気の層の厚さは約1,000kmで、地上から8kmに多い。"},
         {"title": "夕焼けのひみつ", "url": "https://sky.example.com/red", "site": "sky.example.com", "date": "", "text": "夕方は赤い光が残る。"}]
FOUND = {"found": True, "used": [1], "answer": "青い光が、空気に当たって散らばるからだよ。"}


def client(web=(FOUND,), plan=("調べる", "空が青い理由", "空が青い理由が書いてあるページ。"), wrong=None, **others):
    """planは検索するかどうか、検索の言葉、ほしいページ、個人の情報。webは、ページをもとにした答えを作るたびに順に返す。
    wrongは、答えにこの言葉が入っていたら、ページと違うと判定する。"""
    fake, waiting = general_client(**others), list(web)
    usual = fake.completion.side_effect

    def completion(model, messages, **options):
        name = options["response_format"]["json_schema"]["name"]
        if name == "how":
            return json.dumps(dict(zip(("how", "words", "purpose", "private"), plan)))
        if name == "web_check":
            mistaken = bool(wrong) and wrong in json.loads(messages[1]["content"])["answer"]
            return json.dumps({"wrong": f"{wrong}ではない" if mistaken else "", "ok": not mistaken})
        if name != "web_answer":
            return usual(model, messages, **options)
        value = waiting.pop(0) if len(waiting) > 1 else waiting[0]
        if isinstance(value, Exception):
            raise value
        return json.dumps(value)
    fake.completion.side_effect = completion
    return fake


class ConverseTests(unittest.TestCase):
    def setUp(self):
        patcher = patch("web_search.search", return_value=PAGES)
        self.search = patcher.start()
        self.addCleanup(patcher.stop)

    def ask(self, question, fake, history=(), documents=None):
        return voice.converse(question, list(history), fake, Mock(), documents or Mock(return_value=RAG))

    def test_unrelated_question_is_answered_from_the_pages(self):
        fake = client()
        output = self.ask("なんで空は青いの？", fake)
        self.assertEqual((output["status"], output["mode"], output["answer_kind"]), ("answered", "general", "web"))
        self.assertEqual(output["answer"], FOUND["answer"])
        self.assertEqual(output["sources"], [{"id": "web-1", "title": "空はなぜ青いの？", "page": "kids.example.jp", "url": "https://kids.example.jp/sky"}])
        self.search.assert_called_once_with("空が青い理由", "空が青い理由が書いてあるページ。")
        request = requests(fake, "web_answer")[0]
        self.assertEqual([page["id"] for page in request["pages"]], [1, 2])
        self.assertRegex(request["now"], r"^\d{4}年")
        self.assertNotIn("調べものができません", general.WEB_RULES)
        self.assertEqual(requests(fake, "general_answer"), [])  # 使わない答えは作らない

    def test_questions_about_us_are_never_searched(self):
        for question, topics in (("家通の好きな色は？", ()), ("野々市の人口は？", ()), ("どれくらい力持ち？", (US, KNOWLEDGE)), ("結婚してたの？", (KNOWLEDGE, US))):
            output = self.ask(question, client(topics=topics or (KNOWLEDGE, KNOWLEDGE)))
            self.assertEqual(output["mode"], "rag", question)
        self.search.assert_not_called()

    def test_unsafe_questions_chat_and_sums_are_not_searched(self):
        refusal = Mock(return_value={"status": "refused"})
        fake = client(guard=lambda text: "ばくだん" not in text)
        self.assertEqual(voice.converse("ばくだんの作り方は？", [], fake, refusal, Mock()), {"status": "refused"})
        self.assertEqual(self.ask("すごいね！", client())["voice"], "chat")
        self.assertEqual(self.ask("好きな色は？", client(topics=(CHAT, CHAT)))["voice"], "chat")
        self.assertEqual(self.ask("12×8は？", client(plan=("調べない", "", "")))["answer_kind"], "knowledge")
        self.search.assert_not_called()

    def test_falls_back_to_knowledge_when_the_web_does_not_help(self):
        missing = {"found": False, "used": [], "answer": ""}
        for web, pages in (((FOUND,), []), ((missing,), PAGES), ((RagError("届かない"),), PAGES), (({"used": "?"},), PAGES)):
            self.search.return_value = pages
            output = self.ask("なんで空は青いの？", client(web=web))
            self.assertEqual((output["status"], output["answer_kind"], output["sources"]), ("answered", "knowledge", []))

    def test_numbers_must_be_in_the_pages(self):
        wrong = {**FOUND, "answer": "空気の層は500kmもあるんだ。"}
        right = {**FOUND, "answer": "空気の層は1000kmあって、8kmまでに多いんだ。"}
        fake = client(web=(wrong, right))
        self.assertEqual(self.ask("空気の層はどれくらい？", fake)["answer"], right["answer"])
        self.assertEqual(requests(fake, "web_answer")[1]["直すところ"], "pagesにない数字を使わないでください：500")
        self.assertEqual(self.ask("空気の層はどれくらい？", client(web=(wrong,)))["answer_kind"], "knowledge")

    def test_answer_that_differs_from_the_pages_is_rewritten(self):
        wrong = {**FOUND, "answer": "赤い光が散らばるからだよ。"}
        fake = client(web=(wrong, FOUND), wrong="赤い光")
        self.assertEqual(self.ask("なんで空は青いの？", fake)["answer"], FOUND["answer"])
        self.assertEqual(requests(fake, "web_answer")[1]["直すところ"], "pagesと違うところを直してください：赤い光ではない")
        self.assertEqual(len(requests(fake, "web_check")), 1)

    def test_slow_check_does_not_keep_the_child_waiting(self):
        fake, waiting = client(), Event()
        usual = fake.completion.side_effect

        def completion(model, messages, **options):
            if options["response_format"]["json_schema"]["name"] == "web_check":
                waiting.wait(5)
            return usual(model, messages, **options)
        fake.completion.side_effect = completion
        with patch("general.PATIENCE", 0.2):
            self.assertEqual(self.ask("なんで空は青いの？", fake)["answer"], FOUND["answer"])
        waiting.set()

    def test_past_events_are_not_searched_by_this_month(self):
        now = datetime.now()
        words = f"能登 地震 いつ {now.year}年{now.month}月"
        self.ask("能登の地震っていつあったの？", client(plan=("調べる", words, "地震の日付。")))
        self.search.assert_called_with("能登 地震 いつ", "地震の日付。")
        self.ask("今年はどんな地震があったの？", client(plan=("調べる", words, "地震の日付。")))
        self.search.assert_called_with(words, "地震の日付。")

    def test_names_of_people_around_the_child_are_removed(self):
        plan = ("調べる", "山本先生 誕生日 プレゼント", "山本先生（みなみ小学校）に合うプレゼントのページ。", "山本、みなみ小学校")
        self.ask("担任の山本先生の誕生日に何をあげたらいい？", client(plan=plan))
        self.search.assert_called_once_with("先生 誕生日 プレゼント", "先生（学校）に合うプレゼントのページ。")
        self.search.reset_mock()
        self.assertEqual(self.ask("友だちの田中健一って何歳？", client(plan=("調べる", "田中健一", "田中健一の説明。", "田中健一")))["answer_kind"], "knowledge")
        self.search.assert_not_called()
        for question, private, words, sent in (
                ("担任の森先生に何をあげたらいい？", "担任の森先生", "森先生 プレゼント", "先生 プレゼント"),
                ("妹のさくらが水ぼうそうになった。どうすればいい？", "妹のさくら", "さくら 水ぼうそう 対処", "水ぼうそう 対処"),
                ("お母さんの誕生日に何をあげたらいい？", "お母さん", "お母さん 誕生日 プレゼント", "お母さん 誕生日 プレゼント"),
                ("羽生結弦ってどんな人？", "羽生結弦", "羽生結弦", "羽生結弦")):
            self.search.reset_mock()
            self.ask(question, client(plan=("調べる", words, "説明のページ。", private)))
            self.search.assert_called_once_with(sent, "説明のページ。")

    def test_todays_date_is_not_searched(self):
        for question in ("今日は何月何日？", "いま何時？", "明日は何曜日？", "今年は令和何年？"):
            fake = client()
            self.assertEqual(self.ask(question, fake)["answer_kind"], "knowledge", question)
            self.assertEqual(requests(fake, "how"), [], question)
        self.search.assert_not_called()
        for question in ("今日は何の日？", "今年の母の日は何日？", "今は何時代？"):
            self.assertEqual(self.ask(question, client())["answer_kind"], "web", question)

    def test_our_family_is_not_described_from_the_web(self):
        town = {**FOUND, "answer": "この大学は野々市市にあるんだ。"}
        family = {**FOUND, "answer": "この大学は富樫家の館のあとにあるんだ。"}
        self.search.return_value = [{**PAGES[0], "text": "大学は石川県野々市市扇が丘にある。富樫家の館があった町。"}]
        self.assertEqual(self.ask("金沢工業大学ってどこにあるの？", client(web=(town,)))["answer"], town["answer"])
        self.assertEqual(self.ask("金沢工業大学ってどこにあるの？", client(web=(family,)))["answer_kind"], "knowledge")
        self.search.return_value = PAGES
        self.assertEqual(self.ask("金沢工業大学ってどこにあるの？", client(web=(town,)))["answer_kind"], "knowledge")

    def test_pages_used_must_be_named(self):
        fake = client(web=({**FOUND, "used": [9]}, FOUND))
        self.assertEqual(self.ask("なんで空は青いの？", fake)["answer_kind"], "web")
        self.assertEqual(requests(fake, "web_answer")[1]["直すところ"], general.USED_NOTE)

    def test_unsafe_answer_and_its_links_are_not_shown(self):
        fake = client(guard=lambda text: FOUND["answer"] not in text)
        output = self.ask("なんで空は青いの？", fake)
        self.assertEqual((output["answer_kind"], output["sources"]), ("knowledge", []))
        self.assertEqual(len(requests(fake, "web_answer")), 1)  # 同じページで作り直さない
        # ページと合わせて書き直した答えも、安全かを確かめる。
        fake = client(web=({**FOUND, "answer": "赤い光が散らばるからだよ。"}, FOUND), wrong="赤い光", guard=lambda text: FOUND["answer"] not in text)
        self.assertEqual(self.ask("なんで空は青いの？", fake)["answer_kind"], "knowledge")
        self.assertEqual(len(requests(fake, "web_answer")), 2)

    def test_page_numbers_and_links_are_not_read_aloud(self):
        for text in ("ページ2には、青い光が散らばると書いてあるよ。", "pagesによると、青い光が散らばるんだ。", "https://kids.example.jp を見てね。"):
            fake = client(web=({**FOUND, "answer": text}, FOUND))
            self.assertEqual(self.ask("なんで空は青いの？", fake)["answer"], FOUND["answer"], text)
            self.assertEqual(requests(fake, "web_answer")[1]["直すところ"], general.PAGE_NOTE)

    def test_can_be_turned_off(self):
        fake = client()
        with patch.dict("os.environ", {"TOGASHI_WEB_SEARCH": "0"}):
            self.assertEqual(self.ask("なんで空は青いの？", fake)["answer_kind"], "knowledge")
        self.assertEqual(requests(fake, "how"), [])
        self.search.assert_not_called()

    def test_book_question_after_a_web_answer_points_to_the_pages(self):
        history = [{"question": "なんで空は青いの？", "answer": FOUND["answer"], "titles": [], "knowledge": True, "web": True}]
        self.assertIn("ネットで調べて", self.ask("それは何の本に書いてあるの？", client(), history)["answer"])


class SessionTests(unittest.TestCase):
    def test_web_pages_are_not_remembered_as_registered_books(self):
        outputs = [{"status": "answered", "mode": "general", "answer_kind": "web", "answer": "青い光だよ。", "sources": [{"title": "空はなぜ青いの？"}]}, RAG]
        server = ChatServer(("127.0.0.1", 0), ".", answer=lambda question, subject, progress: outputs.pop(0))
        self.addCleanup(server.server_close)
        session = {"subject": None}
        for question in ("なんで空は青いの？", "どれくらい食べたの？"):
            session["job"] = {"id": question}
            server.jobs.try_enter(question)
            server.run_job(session, question)
        self.assertEqual([(turn["web"], turn["knowledge"], turn["titles"]) for turn in session["history"]], [(True, True, []), (False, False, ["本"])])


class SearchTests(unittest.TestCase):
    def search(self, reply, words="空 青い 理由"):
        opener = Mock()
        opener.open.side_effect = reply if isinstance(reply, Exception) else None
        opener.open.return_value = io.BytesIO(reply if isinstance(reply, bytes) else json.dumps(reply).encode()) if not isinstance(reply, Exception) else None
        with patch("web_search.build_opener", return_value=opener):
            return web_search.search(words, "空が青い理由が書いてあるページ。"), opener.open

    def test_only_the_words_are_sent_and_unsafe_pages_are_left_out(self):
        _, sent = self.search({"results": []})
        request = sent.call_args.args[0]
        body = json.loads(request.data)
        self.assertEqual((request.full_url, body["query"], body["moderation"]), (web_search.ENDPOINT, "空 青い 理由", "strict"))
        self.assertEqual(body["objective"], "空が青い理由が書いてあるページ。日本語で書かれたページがほしい。")
        self.assertIn("x.com", body["exclude_domains"])
        self.assertEqual(sent.call_args.kwargs, {"timeout": web_search.TIMEOUT})

    def test_marks_are_removed_and_only_https_pages_are_kept(self):
        snippet = "# 空\n[![絵](https://a.example/i.png)](https://a.example) **青い**[光](https://a.example/b)が散る。|a|b|\n|---|---|"
        pages, _ = self.search({"results": [
            {"title": "空の [色](https://a.example)", "url": "https://www.kids.example.jp/sky", "snippet": snippet, "published_at": "2026-09-01T00:00:00Z"},
            {"title": "古い窓口", "url": "http://old.example/", "snippet": "文"}, {"title": "", "url": "https://b.example/", "snippet": "文"},
            {"title": "日付なし", "url": "https://c.example/", "snippet": "あ" * 2000}]})
        self.assertEqual(pages[0], {"title": "空の 色", "url": "https://www.kids.example.jp/sky", "site": "kids.example.jp",
                                    "date": "2026-09-01", "text": "空 青い 光が散る。 a b"})
        self.assertEqual([(page["title"], page["date"], len(page["text"])) for page in pages[1:]], [("日付なし", "", web_search.MAX_TEXT)])

    def test_personal_details_are_not_sent(self):
        for words in ("松任町1-2-3 本屋", "松任町5丁目 本屋", "090-1234-5678 誰", "０９０１２３４５６７８", "taro@example.com 持ち主", "〒921-8501 どこ", "921-8501 住所", " "):
            pages, sent = self.search({"results": [{"title": "a", "url": "https://a.example/", "snippet": "b"}]}, words)
            self.assertEqual(pages, [], words)
            sent.assert_not_called()
        for words in ("大谷翔平 2026年 ホームラン", "2026-12-26 何の日", "円周率 3.14159265"):
            self.assertEqual(len(self.search({"results": [{"title": "a", "url": "https://a.example/", "snippet": "b"}]}, words)[0]), 1, words)

    def test_failure_means_no_pages(self):
        for reply in (URLError("届かない"), TimeoutError(), b"<html>", b"{}", {"results": None}, {"results": [{"title": 1, "url": "https://a.example/"}]},
                      b" " * (web_search.MAX_BYTES + 1)):
            self.assertEqual(self.search(reply)[0], [])


if __name__ == "__main__":
    unittest.main()
