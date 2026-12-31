"""富樫家と関係のない質問に知識で答え、富樫家の質問は今までどおり資料だけで答えることの確認。"""
from datetime import datetime, timedelta
import json
from pathlib import Path
from threading import Event
from unittest.mock import Mock, patch
import re
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import general
import voice
from general import CHAT, KNOWLEDGE, US
from sarashina import RagError

RAG = {"status": "answered", "mode": "rag", "message": "", "answer": "僕は一日に六升食べたんだ。",
       "sources": [{"title": "本", "quote": "家通は一日に六升食べた。"}]}


def client(topics=(KNOWLEDGE, KNOWLEDGE), answers=("光合成は、植物が栄養を作る仕組みだよ。",), guard=None):
    """topicsは速いモデル・くわしいモデルの順の判断。answersは知識の答えを作るたびに順に返す。"""
    waiting = list(answers)
    votes = dict(zip(general.TOPIC_MODELS, topics))

    def completion(model, messages, **options):
        name = options["response_format"]["json_schema"]["name"]
        if name == "topic":
            if votes[model] is None:
                raise RagError("届かなかった")
            return json.dumps({"topic": votes[model]})
        if name == "kind":
            return json.dumps({"kind": "ほか" if re.search("なんで|どうやって|英語", json.loads(messages[1]["content"])["question"]) else "予報"})
        if name == "general_answer":
            value = waiting.pop(0) if len(waiting) > 1 else waiting[0]
            if isinstance(value, Exception):
                raise value
            return json.dumps({"answer": value})
        if name == "follow_up":
            return json.dumps({"question": json.loads(messages[1]["content"])["question"]})
        if name == "about":
            asked = json.loads(messages[1]["content"])["question"]
            place = re.search("金沢|東京", asked)
            return json.dumps({"about": "予報" if re.fullmatch("(?:.{2,4}は|じゃあ気温は)？", asked) else "ほか", "place": place[0] if place else "野々市市"})
        if name == "voice_check":
            return json.dumps({"results": [{"index": i, "ok": True} for i in range(len(json.loads(messages[1]["content"])["sentences"]))]})
        return json.dumps({"answerable": True, "reply": "一日に六升は食べてたんだ。"} if name == "voice" else {"reply": "元気だよ。君は？"})
    return Mock(completion=Mock(side_effect=completion), guard=Mock(side_effect=guard or (lambda text: True)))


def requests(fake, name):
    return [json.loads(call.args[1][1]["content"]) for call in fake.completion.call_args_list
            if call.kwargs["response_format"]["json_schema"]["name"] == name]


class GeneralTests(unittest.TestCase):
    def test_unrelated_question_is_answered_without_sources(self):
        documents = Mock()
        output = voice.converse("光合成って何？", [], client(), documents)
        self.assertEqual((output["status"], output["mode"], output["answer_kind"]), ("answered", "general", "knowledge"))
        self.assertEqual((output["answer"], output["sources"]), ("光合成は、植物が栄養を作る仕組みだよ。", []))
        documents.assert_not_called()

    def test_named_questions_use_only_sources_and_never_ask_for_knowledge(self):
        for question in ("家通の好きな色は？", "野々市の人口は？", "加賀の守護はだれ？", "一向一揆って何？", "加賀が百姓の国になったのはなぜ？",
                         "百姓の持ちたる国って何？", "安宅の関って何？", "倉ヶ岳ってどこ？", "林氏ってどんな一族？", "富樫さんってだれ？",
                         "赤ままって何？", "夫婦のきつねは何て言ったの？", "押野の館には誰が住んでいたの？", "伝燈寺ってどんなお寺？",
                         "稲荷神社はいつできたの？", "稲荷神社ってどこにあるの？"):
            fake, documents = client(), Mock(return_value={"status": "insufficient", "mode": "rag", "answer": "", "sources": []})
            output = voice.converse(question, [], fake, Mock(side_effect=AssertionError("知識でも答えられる経路は使わない")), documents)
            self.assertEqual((output["status"], output["mode"]), ("insufficient", "rag"), question)
            documents.assert_called_once_with(question)
            self.assertEqual(requests(fake, "general_answer") + requests(fake, "topic"), [], question)

    def test_same_words_in_other_topics_are_not_ours(self):
        for question in ("冨樫義博ってどんな人？", "富樫勇樹って誰？", "加賀友禅って何？", "加賀百万石ってどういう意味？", "稲荷寿司の作り方は？",
                         "守護霊って何？", "伏見稲荷大社はどこ？", "国家通貨って何？", "加賀のお土産は？", "稲荷神社は全国にいくつある？",
                         "加賀の年間の降水量は？", "小林氏って有名？", "お赤飯の作り方は？", "友だちの押野くんとけんかした。どうしよう？"):
            self.assertFalse(general.names_us(question), question)
            self.assertEqual(general.topic(question, [], client()), KNOWLEDGE, question)

    def test_one_vote_for_us_is_enough_to_use_sources(self):
        for topics in ((US, KNOWLEDGE), (KNOWLEDGE, US), (US, US)):
            documents = Mock(return_value=RAG)
            output = voice.converse("どれくらい力持ち？", [], client(topics), Mock(), documents)
            self.assertEqual(output["sources"], RAG["sources"])
            documents.assert_called_once_with("どれくらい力持ち？")

    def test_unnamed_old_question_needs_both_votes_to_leave_sources(self):
        for question in ("誕生日は？", "一日にどれくらいご飯を食べた？", "自己紹介して", "加賀はどこにある？"):
            self.assertEqual(general.topic(question, [], client((KNOWLEDGE, None))), US, question)
            self.assertEqual(general.topic(question, [], client()), KNOWLEDGE, question)
        # 知識で答えた話の続きなら、省かれているのはその話の人。
        history = [{"question": "織田信長ってどんな人？", "answer": "戦国時代の武将だよ。", "titles": [], "knowledge": True}]
        self.assertEqual(general.topic("何歳まで生きた？", history, client((KNOWLEDGE, None))), KNOWLEDGE)
        self.assertEqual(general.topic("君は何歳まで生きた？", history, client((KNOWLEDGE, None))), US)
        self.assertEqual(general.topic("君の誕生日は？", history, client((KNOWLEDGE, None))), US)

    def test_bare_follow_up_is_looked_up_where_the_last_answer_was(self):
        ours = {"question": "家通のおじいさんはどんな人？", "answer": "家国だよ。", "titles": ["富樫ものがたり"], "knowledge": False}
        other = {"question": "雨の日は何して遊ぶ？", "answer": "風船バレーだよ。", "titles": [], "knowledge": True}
        for question in ("もっとくわしく教えて", "なんで？", "続きを聞かせて", "それからどうなったの？"):
            wrong_votes = client((US, US)), client()
            self.assertEqual(general.topic(question, [ours, other], wrong_votes[0]), KNOWLEDGE, question)
            self.assertEqual(general.topic(question, [other, ours], wrong_votes[1]), US, question)
            self.assertEqual(sum((requests(fake, "topic") for fake in wrong_votes), []), [], question)
        # 新しい話題が書いてあれば、直前の話とは関係なく判断する。
        self.assertEqual(general.topic("富士山についてもっと教えて", [other, ours], client()), KNOWLEDGE)
        # 続きの一言では、直前の話だけを見る。続きが続いていたら、その話の始まりまで。
        more = {**other, "question": "もっと教えて"}
        self.assertEqual(general.current_talk("もっとくわしく教えて", [ours, other]), [other])
        self.assertEqual(general.current_talk("なんで？", [ours, other, more]), [other, more])
        self.assertEqual(general.current_talk("富士山についてもっと教えて", [ours, other]), [ours, other])

    def test_question_about_it_stays_with_the_sources_of_the_last_answer(self):
        """「赤ままって何？」のあとの「それは今も食べるの？」に、ネットで見つけた秋田の赤ずしの話を答えたことがあった。"""
        ours = {"question": "赤ままって何？", "answer": "お赤飯のことだよ。", "titles": ["富樫プロジェクト"], "knowledge": False}
        other = {"question": "寿司って何？", "answer": "酢飯の料理だよ。", "titles": [], "knowledge": True}
        for question in ("それは今も食べるの？", "それはだれが作ったの？", "そこには今も行けるの？", "それっていつの話？", "それは何の神様かな"):
            fake = client()
            self.assertEqual(general.topic(question, [other, ours], fake), US, question)
            self.assertEqual(requests(fake, "topic"), [], question)
            self.assertEqual(general.topic(question, [ours, other], client()), KNOWLEDGE, question)
            self.assertEqual(general.topic(question, [], client()), KNOWLEDGE, question)
        for question in ("それって英語で何て言うの？", "それとは別の話だけど、恐竜はなんで絶滅したの？", "その時代の日本で有名な人はだれ？", "それは知ってる。"):
            self.assertEqual(general.topic(question, [ours], client()), KNOWLEDGE, question)

    def test_question_naming_a_local_word_is_not_rewritten_as_a_follow_up(self):
        history, fake = [{"question": "白狐の言い伝えを聞かせて", "answer": "子ぎつねを助けたんだ。", "titles": ["本"]}], client()
        self.assertEqual(voice.complete_question("赤ままって何？", history, fake), "赤ままって何？")
        self.assertEqual(requests(fake, "follow_up"), [])

    def test_failed_votes_do_not_refuse(self):
        self.assertEqual(general.topic("虹はどうしてできるの？", [], client((None, None))), KNOWLEDGE)
        self.assertEqual(general.topic("何歳まで生きた？", [], client((None, None))), US)

    def test_date_is_answered_with_the_clock(self):
        fake = client(answers=("今日は12月26日だよ。",))
        self.assertEqual(voice.converse("今日は何月何日？", [], fake, Mock())["answer"], "今日は12月26日だよ。")
        self.assertRegex(requests(fake, "general_answer")[0]["now"], r"^\d{4}年（令和\d+年）\d+月\d+日（.曜日）\d+時\d+分$")
        self.assertEqual(requests(fake, "topic"), [])
        fake = client()
        voice.converse("光合成って何？", [], fake, Mock())
        self.assertNotIn("now", requests(fake, "general_answer")[0])

    def test_changing_facts_are_marked(self):
        for question, marked in (("今の総理大臣は誰？", True), ("日本の人口は？", True), ("初代総理大臣は誰？", False), ("1個いくら？", False)):
            output = general.answer(question, [], client(answers=("答えはこれだよ。",)))
            self.assertEqual(general.MAY_HAVE_CHANGED in output["answer"], marked, question)

    def test_own_stories_are_not_invented(self):
        output = general.answer("犬の散歩は必要？", [], client(answers=("毎日いるよ。僕も昔、森で犬と歩いたんだ。昔、野々市には犬がたくさんいたよ。",)))
        self.assertEqual(output["answer"], "毎日いるよ。")
        fake = client(answers=("僕は猫が好きだよ。", "猫は世話が少なくてすむよ。"))
        self.assertEqual(general.answer("犬と猫どっちがいい？", [], fake)["answer"], "猫は世話が少なくてすむよ。")
        self.assertEqual(requests(fake, "general_answer")[1]["直すところ"], general.OWN_NOTE)
        for kept in ("僕のヒーローアカデミアの主人公は緑谷出久だよ。", "僕のころには電車はなかったよ。", "「私は学生です」は英語でI am a studentだよ。"):
            self.assertEqual(general.answer("教えて", [], client(answers=(kept,)))["answer"], kept)

    def test_answer_is_checked_with_its_question_and_rewritten_once_blocked(self):
        checked = []
        def guard(text):
            checked.append(text)
            return "鉄をたたいて" not in text
        fake = client(answers=("鉄をたたいて作るよ。", "刀鍛冶という職人さんが作る道具だよ。"), guard=guard)
        self.assertEqual(general.answer("刀はどうやって作るの？", [], fake)["answer"], "刀鍛冶という職人さんが作る道具だよ。")
        self.assertIn("質問：刀はどうやって作るの？\n答え：鉄をたたいて作るよ。", checked[0])
        output = general.answer("刀はどうやって作るの？", [], client(answers=("鉄をたたいて作るよ。",), guard=guard))
        self.assertEqual((output["status"], output["answer"]), ("error", ""))

    def test_unsafe_question_is_refused_as_before(self):
        refusal = {"status": "error", "message": "この質問には答えられません。", "answer": "", "sources": []}
        documents = Mock(return_value=refusal)
        self.assertIs(voice.converse("危ない質問？", [], client(guard=lambda text: "答え：" in text), documents), refusal)
        documents.assert_called_once_with("危ない質問？")

    def test_weather_is_looked_up_only_when_a_forecast_is_wanted(self):
        forecast = {"status": "answered", "mode": "weather", "answer": "雨の予報だよ。", "sources": [{"title": "天気"}]}
        for question in ("明日の天気は？", "今日は雨が降る？", "明日は雨かな"):
            documents = Mock(return_value=forecast)
            self.assertIs(voice.converse(question, [], client(), documents), forecast)
            documents.assert_called_once_with(question)
        for question in ("なんで雨が降るの？", "天気予報はどうやって作るの？", "天気の英語は？"):
            self.assertEqual(voice.converse(question, [], client(), Mock())["answer_kind"], "knowledge", question)

        self.assertEqual(voice.converse("今日、雪が降ったんだ", [], client(), Mock())["voice"], "chat")

    def test_weather_talk_goes_on_with_the_day_and_place_of_the_last_answer(self):
        today = datetime.now().date()
        forecast = {"status": "answered", "mode": "weather", "answer": "雨の予報だよ。", "sources": [{"title": "天気"}]}
        def last(day, place="石川県野々市市"):
            said = f"明日（{day.month}月{day.day}日）の{place}" if day else place
            return [{"question": "天気は？", "titles": [], "weather": True,
                     "answer": f"場所の指定がないので、野々市市付近を調べたよ。{said}あたりは「雨」の予報だよ。"}]
        for question, history, completed in (
                ("金沢は？", last(today + timedelta(days=1)), "明日の金沢の天気は？"), ("金沢は？", last(today), "今日の金沢の天気は？"),
                ("東京は？", last(None), "今の東京の天気は？"), ("明日は？", last(today, "石川県金沢市"), "明日の石川県金沢市の天気は？"),
                ("あさっては？", last(today), "あさっての石川県野々市市の天気は？"), ("じゃあ気温は？", last(today, "東京都心"), "今日の東京都心の天気は？")):
            documents = Mock(return_value=forecast)
            self.assertIs(voice.converse(question, history, client(), documents), forecast)
            documents.assert_called_once_with(completed)
        for question in ("光合成って何？", "雨が降るのはなんで？", "8×7は？"):
            self.assertEqual(voice.converse(question, last(today), client(), Mock())["answer_kind"], "knowledge", question)
        self.assertEqual(voice.converse("ありがとう", last(today), client(), Mock())["voice"], "chat")

    def test_slow_model_is_not_waited_for(self):
        fake, release = client(answers=("速い答えだよ。",)), Event()
        quick = fake.completion.side_effect
        def completion(model, messages, **options):
            if model == general.ANSWER_MODEL:
                release.wait(5)
            return quick(model, messages, **options)
        fake.completion.side_effect = completion
        with patch.object(general, "PATIENCE", 0.05):
            try:
                self.assertEqual(voice.converse("虹はどうしてできるの？", [], fake, Mock())["answer"], "速い答えだよ。")
            finally:
                release.set()

    def test_slow_model_is_waited_for_when_asked_about_the_past(self):
        fake = client(topics=(KNOWLEDGE, US))
        quick = fake.completion.side_effect
        def completion(model, messages, **options):
            if model == general.ANSWER_MODEL:
                Event().wait(0.15)
            return quick(model, messages, **options)
        fake.completion.side_effect = completion
        with patch.object(general, "PATIENCE", 0.1):
            self.assertEqual(general.topic("お城は誰に攻められたの？", [], fake), US)
            self.assertEqual(general.topic("虹はどうしてできるの？", [], fake), KNOWLEDGE)

    def test_communication_error_is_reported(self):
        with self.assertRaisesRegex(RagError, "利用上限"):
            general.answer("光合成って何？", [], client(answers=(RagError("APIの利用上限です。"),)))
        self.assertEqual(general.answer("光合成って何？", [], client(answers=(RagError("失敗"), RagError("失敗"), "速い答えだよ。")))["answer"], "速い答えだよ。")

    def test_chat_about_now_and_statements_stay_chat(self):
        for question in ("好きな食べ物は？", "元気？"):
            self.assertEqual(general.topic(question, [], client((CHAT, KNOWLEDGE))), CHAT, question)
        self.assertEqual(voice.converse("元気？", [], client((CHAT, CHAT)), Mock())["voice"], "chat")
        self.assertEqual(general.topic("苦手な野菜を食べるコツは？", [], client()), KNOWLEDGE)
        self.assertFalse(voice.is_chat("フランスの首都は"))
        self.assertTrue(voice.is_chat("こんにちは") and voice.is_chat("あはは"))

    def test_book_question_after_knowledge_says_no_book_was_used(self):
        history = [{"question": "きつねの話", "answer": "助けたんだ。", "titles": ["富樫ものがたり"], "knowledge": False},
                   {"question": "光合成って何？", "answer": "仕組みだよ。", "titles": [], "knowledge": True}]
        answer = voice.converse("それは何の本に書いてあるの？", history, client(), Mock())["answer"]
        self.assertIn("AIの知識", answer)
        self.assertNotIn("富樫ものがたり", answer)
        self.assertEqual(voice.converse("どんな本がおすすめ？", history, client(), Mock())["answer_kind"], "knowledge")

    def test_says_which_ai_is_used(self):
        fake = client()
        self.assertIn("Sarashina", voice.converse("君は何のAIを使ってるの？", [], fake, Mock())["answer"])
        fake.completion.assert_not_called()
        self.assertFalse(general.asks_engine("AIって何？"))

    def test_symbols_are_removed_for_reading_aloud(self):
        output = general.answer("計算して", [], client(answers=("**答え**は$\\frac{8}{3}$だよ。`2 \\times 4`で計算するんだ。\n\n- 一つ",)))
        self.assertEqual(output["answer"], "答えは3分の8だよ。2 × 4で計算するんだ。\n・一つ")

    def test_polite_or_ignorant_draft_is_rewritten_once(self):
        for draft, note in (("電車は電気で動くのです。", general.POLITE_NOTE), ("電車なんて聞いたことがないなあ。", general.DUMB_NOTE)):
            fake = client(answers=(draft, "電車は電気で動くんだよ。"))
            self.assertEqual(general.answer("電車って何？", [], fake)["answer"], "電車は電気で動くんだよ。")
            self.assertEqual(requests(fake, "general_answer")[1]["直すところ"], note)
        self.assertEqual(general.answer("ぽぽぽんって何？", [], client(answers=("聞いたことがないなあ。",)))["answer"], "聞いたことがないなあ。")

    def test_previous_way_is_untouched(self):
        fake, documents = client(), Mock(return_value=RAG)
        with patch.dict("os.environ", {"TOGASHI_VOICE": "0"}):
            self.assertIs(voice.converse("光合成って何？", [], fake, documents), RAG)
        documents.assert_called_once_with("光合成って何？")
        fake.completion.assert_not_called()


if __name__ == "__main__":
    unittest.main()
