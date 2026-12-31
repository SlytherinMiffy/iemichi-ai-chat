from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from weather import weather_answer, is_weather_request, WeatherError
from answering import answer_question
from interactive import display_answer

NOW = datetime(2026, 11, 12, 13, 30, tzinfo=timezone.utc)


def payload():
    return {
        "utc_offset_seconds": 32400,
        "current": {
            "time": "2026-11-12T22:15",
            "temperature_2m": 12.5,
            "weather_code": 0,
            "relative_humidity_2m": 56,
            "wind_speed_10m": 1.5,
        },
        "current_units": {"temperature_2m": "°C", "relative_humidity_2m": "%", "wind_speed_10m": "m/s"},
        "daily": {
            "time": ["2026-11-12", "2026-11-13"],
            "weather_code": [2, 61],
            "temperature_2m_max": [19.4, 20.4],
            "temperature_2m_min": [11.1, 11.2],
            "precipitation_probability_max": [0, 80],
        },
        "daily_units": {"temperature_2m_max": "°C", "temperature_2m_min": "°C", "precipitation_probability_max": "%"},
    }


class WeatherTests(unittest.TestCase):
    def test_current_is_timestamped_estimate_with_explicit_default(self):
        fetch = Mock(return_value=payload())
        out = weather_answer("今の天気は？", fetch, NOW)
        self.assertEqual(out["status"], "answered")
        for text in ("場所の指定がない", "野々市市", "22時15分", "12.5℃", "推定"):
            self.assertIn(text, out["answer"])
        self.assertTrue(out["weather_data"]["default_location_used"])
        self.assertEqual(fetch.call_count, 1)

    def test_named_weather_beats_historical_route_and_ignores_person_context(self):
        client = Mock()
        client.guard.return_value = True
        with (
            patch(
                "weather.weather_answer",
                return_value={"status": "answered", "mode": "weather", "answer": "天気の試験", "sources": []},
            ) as lookup,
            patch("answering.ask", side_effect=AssertionError("歴史検索には回さない")),
        ):
            out = answer_question("野々市の今の天気は？", None, client, Path("unused"), conversation_subject="富樫家通")
        lookup.assert_called_once()
        self.assertEqual(out["mode"], "weather")
        self.assertEqual(client.guard.call_count, 2)
        client.completion.assert_not_called()

    def test_historical_and_explanation_weather_do_not_use_live_data(self):
        for q in (
            "雨はなぜ降る？",
            "天気とは？",
            "夏の平均気温は？",
            "家通が狐を助けた日の天気は？",
            "1488年の天気は？",
        ):
            self.assertFalse(is_weather_request(q), q)
        for q in (
            "家通、今日の天気は？",
            "今雨が降ってる？",
            "金沢市の天気は？",
            "今は晴れてる？",
            "あしたのてんきは？",
            "あしたは晴れる？",
        ):
            self.assertTrue(is_weather_request(q), q)

    def test_daily_forecast_uses_date_and_not_current_conditions(self):
        out = weather_answer("明日の天気は？", lambda _: payload(), NOW)
        self.assertEqual(out["status"], "answered")
        self.assertEqual(out["weather_data"]["kind"], "forecast")
        self.assertIn("明日（11月13日）の", out["answer"])
        self.assertIn("弱い雨", out["answer"])
        self.assertIn("80%", out["answer"])

    def test_today_is_a_daily_forecast_of_the_default_place(self):
        for q in ("今日の天気は？", "きょうのてんきは？", "今日は雨が降る？"):
            out = weather_answer(q, lambda _: payload(), NOW)
            self.assertEqual(out["status"], "answered", q)
            self.assertEqual((out["weather_data"]["kind"], out["weather_data"]["date"]), ("forecast", "2026-11-12"), q)
            self.assertIn("場所の指定がない", out["answer"])
        for q in ("日曜日の野々市の天気は？", "今週の天気は？"):
            self.assertIn("対応している", weather_answer(q, lambda _: payload(), NOW)["answer"], q)
        self.assertEqual(
            weather_answer("今日の今の天気は？", lambda _: payload(), NOW)["weather_data"]["kind"], "current"
        )

    def test_unknown_place_and_device_location_never_fall_back_to_default(self):
        for q in ("架空の町の今の天気は？", "ここは今雨？", "大阪府野々市の天気は？", "金沢と東京の天気は？"):
            out = weather_answer(q, lambda _: {"results": []}, NOW)
            self.assertEqual(out["status"], "insufficient", q)
            self.assertNotIn("weather_data", out)
            self.assertNotIn("12.5", out["answer"])

    def test_ambiguous_geocoding_is_not_chosen_by_first_result(self):
        rows = [{"name": "同名町", "country_code": "JP", "latitude": 36, "longitude": 136, "feature_code": "PPLA2"}] * 2
        out = weather_answer("同名町の天気は？", lambda _: {"results": rows}, NOW)
        self.assertEqual(out["status"], "insufficient")

    def test_tokyo_is_not_taken_for_kyoto(self):
        rows = {
            "results": [
                {"country_code": "JP", "admin1": "東京都", "latitude": 35.7, "longitude": 139.7, "feature_code": "PPLC"}
            ]
        }
        for q in ("東京都の天気は？", "明日の東京都心の天気は？"):
            out = weather_answer(q, lambda url: rows if "geocoding-api" in url else payload(), NOW)
            self.assertEqual(out["status"], "answered", q)
            self.assertIn("東京", out["answer"])

    def test_known_city_is_filtered_by_prefecture(self):
        def fetch(url):
            if "geocoding-api" in url:
                self.assertIn("name=Kanazawa", url)
                return {
                    "results": [
                        {"country_code": "JP", "admin1": "岩手県", "latitude": 39, "longitude": 141},
                        {
                            "country_code": "JP",
                            "admin1": "石川県",
                            "latitude": 36.59,
                            "longitude": 136.62,
                            "feature_code": "PPLA",
                        },
                    ]
                }
            return payload()

        out = weather_answer("石川県金沢市の今の天気は？", fetch, NOW)
        self.assertEqual(out["weather_data"]["place"]["name"], "石川県金沢市")
        self.assertEqual(out["weather_data"]["place"]["latitude"], 36.59)

    def test_stale_future_bad_units_and_malformed_numbers_are_not_reported(self):
        for area, key, value in (
            ("current", "time", "2026-11-11T22:15"),
            ("current", "time", "2026-11-13T22:15"),
            ("current_units", "temperature_2m", "°F"),
            ("current", "temperature_2m", float("nan")),
            ("current", "temperature_2m", True),
            ("current", "weather_code", False),
            ("current", "weather_code", []),
        ):
            data = payload()
            data[area][key] = value
            out = weather_answer("今の天気は？", lambda _: data, NOW)
            self.assertEqual(out["status"], "insufficient", (area, key, value))
        data = payload()
        data["current"]["time"] = "2026-11-11T22:15"
        self.assertEqual(weather_answer("明日の天気は？", lambda _: data, NOW)["status"], "insufficient")

    def test_network_failure_is_explicit_and_never_replaced_with_model_knowledge(self):
        out = weather_answer("今の天気は？", Mock(side_effect=WeatherError("今は取得できなかったよ。")), NOW)
        self.assertEqual(out["status"], "insufficient")
        self.assertEqual(out["sources"], [])
        self.assertIn("取得できなかった", out["answer"])

    def test_unsupported_times_and_forecast_metrics_ask_for_supported_scope(self):
        fetch = Mock(side_effect=AssertionError("対応外は接続しない"))
        for q in ("昨日の天気は？", "来週の天気は？", "明日の湿度は？", "明日の風速は？"):
            self.assertEqual(weather_answer(q, fetch, NOW)["status"], "insufficient", q)

    def test_requested_current_humidity_wind_and_display_are_grounded(self):
        out = weather_answer("今の湿度と風速は？", lambda _: payload(), NOW)
        self.assertIn("56%", out["answer"])
        self.assertIn("1.5m/s", out["answer"])
        lines = []
        display_answer(out, lines.append)
        text = "\n".join(lines)
        self.assertIn("Open-Meteo", text)
        self.assertIn("観測所の実測値ではありません", text)
        self.assertNotIn("登録した資料を参照", text)


if __name__ == "__main__":
    unittest.main()
