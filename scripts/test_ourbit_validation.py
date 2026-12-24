
#!/usr/bin/env python3


import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import fetch_ourbit_history as history


def valid_candle(timestamp=60000):
    return {
        "time": timestamp,
        "open": 100.0,
        "high": 110.0,
        "low": 90.0,
        "close": 105.0,
        "volume": 10.0,
        "closeTime": timestamp + 59999,
        "quoteVolume": 1050.0
    }


class TestCandleValidation(unittest.TestCase):

    def test_valid_candle(self):
        self.assertTrue(history.is_valid_candle(valid_candle()))

    def test_invalid_timestamp(self):
        candle = valid_candle()
        candle["time"] = 0
        self.assertFalse(history.is_valid_candle(candle))

    def test_negative_timestamp(self):
        candle = valid_candle()
        candle["time"] = -1
        self.assertFalse(history.is_valid_candle(candle))

    def test_non_finite_prices(self):
        for value in [float("nan"), float("inf"), float("-inf")]:
            candle = valid_candle()
            candle["open"] = value
            self.assertFalse(history.is_valid_candle(candle))

    def test_non_positive_prices(self):
        for field in ["open", "high", "low", "close"]:
            candle = valid_candle()
            candle[field] = 0
            self.assertFalse(history.is_valid_candle(candle))

    def test_invalid_high_price(self):
        candle = valid_candle()
        candle["high"] = 95
        self.assertFalse(history.is_valid_candle(candle))

    def test_invalid_low_price(self):
        candle = valid_candle()
        candle["low"] = 106
        self.assertFalse(history.is_valid_candle(candle))

    def test_negative_volume(self):
        candle = valid_candle()
        candle["volume"] = -1
        self.assertFalse(history.is_valid_candle(candle))

    def test_invalid_close_time(self):
        candle = valid_candle()
        candle["closeTime"] = candle["time"]
        self.assertFalse(history.is_valid_candle(candle))

    def test_invalid_quote_volume(self):
        for value in [-1, float("nan"), float("inf")]:
            candle = valid_candle()
            candle["quoteVolume"] = value
            self.assertFalse(history.is_valid_candle(candle))

    def test_missing_required_field(self):
        candle = valid_candle()
        del candle["close"]
        self.assertFalse(history.is_valid_candle(candle))

    @patch.object(history, "get_json")
    def test_fetch_valid_candles(self, mock_get_json):
        mock_get_json.return_value = [
            [60000, "100", "110", "90", "105", "10",
             119999, "1050"]
        ]

        candles = history.fetch_candles("TESTUSDT")

        self.assertEqual(len(candles), 1)
        self.assertEqual(candles[0]["time"], 60000)

    @patch.object(history, "get_json")
    def test_fetch_rejects_malformed_row(self, mock_get_json):
        mock_get_json.return_value = [
            [60000, "100", "110", "90", "105", "10",
             119999, "1050"],
            [120000, "100"]
        ]

        with self.assertRaises(ValueError):
            history.fetch_candles("TESTUSDT")

    @patch.object(history, "get_json")
    def test_fetch_rejects_invalid_candle(self, mock_get_json):
        mock_get_json.return_value = [
            [60000, "100", "80", "90", "105", "10",
             119999, "1050"]
        ]

        with self.assertRaises(ValueError):
            history.fetch_candles("TESTUSDT")


class TestHistoryOperations(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.old_cwd = os.getcwd()
        self.old_interval = history.INTERVAL

        os.chdir(self.temp_dir.name)
        history.INTERVAL = "1m"

    def tearDown(self):
        os.chdir(self.old_cwd)
        history.INTERVAL = self.old_interval
        self.temp_dir.cleanup()

    def test_find_candle_gaps(self):
        candles = [
            valid_candle(60000),
            valid_candle(120000),
            valid_candle(240000)
        ]

        gaps, irregular = history.find_candle_gaps(candles)

        self.assertEqual(len(gaps), 1)
        self.assertEqual(gaps[0]["missing"], 1)
        self.assertEqual(len(irregular), 0)

    def test_load_valid_old_history(self):
        path = Path("history.json")
        candles = [valid_candle(), valid_candle(120000)]

        path.write_text(
            json.dumps({"candles": candles}),
            encoding="utf-8"
        )

        result = history.load_old_candles(path)

        self.assertEqual(len(result), 2)

    def test_reject_invalid_old_history(self):
        path = Path("history.json")
        candle = valid_candle()
        candle["volume"] = -1

        path.write_text(
            json.dumps({"candles": [candle]}),
            encoding="utf-8"
        )

        with self.assertRaises(ValueError):
            history.load_old_candles(path)

    def test_reject_empty_new_history(self):
        with self.assertRaises(ValueError):
            history.save_history("TESTUSDT", [])

    def test_reject_invalid_new_candle(self):
        candle = valid_candle()
        candle["high"] = 80

        with self.assertRaises(ValueError):
            history.save_history("TESTUSDT", [candle])

        output = Path("data/ourbit/TESTUSDT/1m.json")
        self.assertFalse(output.exists())

    def test_merge_history_without_duplicates(self):
        output = Path("data/ourbit/TESTUSDT/1m.json")
        output.parent.mkdir(parents=True)

        old_candle = valid_candle(60000)
        duplicate_candle = valid_candle(60000)
        duplicate_candle["close"] = 108.0

        output.write_text(
            json.dumps({"candles": [old_candle]}),
            encoding="utf-8"
        )

        history.save_history(
            "TESTUSDT",
            [duplicate_candle, valid_candle(120000)]
        )

        saved = json.loads(output.read_text(encoding="utf-8"))
        saved_candles = saved["candles"]

        self.assertEqual(len(saved_candles), 2)
        self.assertEqual(saved_candles[0]["close"], 108.0)
        self.assertEqual(saved_candles[1]["time"], 120000)


    @patch.object(Path, "replace", side_effect=OSError("Simulated replace failure"))
    def test_save_history_preserves_old_file_on_replace_failure(
        self, mock_replace
    ):
        output = Path("data/ourbit/TESTUSDT/1m.json")
        output.parent.mkdir(parents=True)

        original_content = json.dumps({
            "candles": [valid_candle(60000)]
        })

        output.write_text(original_content, encoding="utf-8")

        with self.assertRaises(OSError):
            history.save_history(
                "TESTUSDT",
                [valid_candle(120000)]
            )

        self.assertEqual(
            output.read_text(encoding="utf-8"),
            original_content
        )

        temporary = output.with_name(output.name + ".tmp")
        self.assertFalse(temporary.exists())

        mock_replace.assert_called_once()


if __name__ == "__main__":
    unittest.main(verbosity=2)
