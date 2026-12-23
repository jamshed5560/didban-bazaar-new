#!/usr/bin/env python3

import json
import urllib.parse
import urllib.request

BASE_URL = "https://api.ourbit.com"
HISTORY_FILE = "data/ourbit/BTCUSDT/1m.json"
INTERVAL_MS = 60_000
LIMIT = 1000


def get_json(url):
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "DidbanBazaar-Backfill-Test/1.0",
            "Accept": "application/json"
        }
    )

    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def main():
    with open(HISTORY_FILE, "r", encoding="utf-8") as file:
        history = json.load(file)["candles"]

    old_times = sorted(
        int(candle["time"]) for candle in history
    )

    oldest = old_times[0]

    params = urllib.parse.urlencode({
        "symbol": "BTCUSDT",
        "interval": "1m",
        "startTime": oldest - LIMIT * INTERVAL_MS,
        "endTime": oldest - 1,
        "limit": LIMIT
    })

    url = BASE_URL + "/api/v3/klines?" + params

    candles = get_json(url)

    if not isinstance(candles, list):
        raise ValueError("Invalid API response")

    valid_times = sorted(
        int(row[0])
        for row in candles
        if isinstance(row, list) and len(row) >= 6
    )

    print("========== BACKFILL TEST ==========")
    print("Symbol: BTCUSDT")
    print("Oldest existing candle:", oldest)
    print("API candles received:", len(candles))
    print("Valid candles:", len(valid_times))

    if valid_times:
        print("Oldest received:", valid_times[0])
        print("Newest received:", valid_times[-1])
        print("Duplicate timestamps:", len(valid_times) - len(set(valid_times)))

        print(
            "Connection difference:",
            oldest - valid_times[-1]
        )

        print(
            "Connection OK:",
            valid_times[-1] + INTERVAL_MS == oldest
        )

        print(
            "Continuous historical data:",
            all(
                valid_times[i] - valid_times[i - 1] == INTERVAL_MS
                for i in range(1, len(valid_times))
            )
        )

    print("===================================")
    print("Original history file was NOT modified.")


if __name__ == "__main__":
    main()
