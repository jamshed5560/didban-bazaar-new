

#!/usr/bin/env python3
"""Fetch and merge public Ourbit Spot market history."""

import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

SYMBOLS = os.environ.get(
    "OURBIT_SYMBOLS",
    os.environ.get("OURBIT_SYMBOL", "BTCUSDT,ETHUSDT")
)

SYMBOLS = list(dict.fromkeys(
    s.strip().upper() for s in SYMBOLS.split(",") if s.strip()
))

INTERVAL = os.environ.get("OURBIT_INTERVAL", "1m")
LIMIT = min(max(int(os.environ.get("OURBIT_LIMIT", "1000")), 1), 1000)

BASE_URL = "https://api.ourbit.com/api/v3/klines"


def fetch_candles(symbol):
    params = urllib.parse.urlencode({
        "symbol": symbol,
        "interval": INTERVAL,
        "limit": LIMIT
    })

    request = urllib.request.Request(
        BASE_URL + "?" + params,
        headers={
            "User-Agent": "DidbanBazaar-HistoryBot/2.0",
            "Accept": "application/json"
        }
    )

    with urllib.request.urlopen(request, timeout=30) as response:
        raw = json.loads(response.read().decode("utf-8"))

    if not isinstance(raw, list) or not raw:
        raise ValueError("Unexpected or empty API response")

    candles = []

    for row in raw:
        if not isinstance(row, list) or len(row) < 6:
            continue

        try:
            candle = {
                "time": int(row[0]),
                "open": float(row[1]),
                "high": float(row[2]),
                "low": float(row[3]),
                "close": float(row[4]),
                "volume": float(row[5]),
                "closeTime": int(row[6]) if len(row) > 6 else None,
                "quoteVolume": float(row[7]) if len(row) > 7 else None
            }

            candles.append(candle)

        except (TypeError, ValueError, OverflowError):
            continue

    if not candles:
        raise ValueError("No valid candles found")

    return candles


def load_old_candles(path):
    if not path.exists():
        return []

    try:
        with path.open("r", encoding="utf-8") as file:
            old_data = json.load(file)
    except Exception as exc:
        raise ValueError(
            "Cannot read existing history file: " + str(exc)
        )

    if not isinstance(old_data, dict):
        raise ValueError("Existing history has invalid format")

    old_candles = old_data.get("candles", [])

    if not isinstance(old_candles, list):
        raise ValueError("Existing candles data is invalid")

    valid = []

    for item in old_candles:
        if not isinstance(item, dict):
            continue

        try:
            valid.append({
                "time": int(item["time"]),
                "open": float(item["open"]),
                "high": float(item["high"]),
                "low": float(item["low"]),
                "close": float(item["close"]),
                "volume": float(item["volume"]),
                "closeTime": item.get("closeTime"),
                "quoteVolume": item.get("quoteVolume")
            })
        except (KeyError, TypeError, ValueError, OverflowError):
            continue

    return valid


def save_history(symbol, new_candles):
    output = Path("data/ourbit") / symbol / (INTERVAL + ".json")

    old_candles = load_old_candles(output)

    merged = {}

    for candle in old_candles + new_candles:
        merged[candle["time"]] = candle

    candles = [
        merged[key] for key in sorted(merged)
    ]

    payload = {
        "source": "Ourbit Spot API v3",
        "symbol": symbol,
        "interval": INTERVAL,
        "fetchedAt": datetime.now(timezone.utc).isoformat(),
        "count": len(candles),
        "candles": candles
    }

    output.parent.mkdir(parents=True, exist_ok=True)

    temporary = output.with_name(output.name + ".tmp")

    with temporary.open("w", encoding="utf-8") as file:
        json.dump(
            payload,
            file,
            ensure_ascii=False,
            separators=(",", ":")
        )
        file.write("\n")

    temporary.replace(output)

    print("Saved {} candles to {}".format(len(candles), output))
    print("New candles received: {}".format(len(new_candles)))
    print("First candle: {}".format(candles[0]["time"]))
    print("Last candle: {}".format(candles[-1]["time"]))


def main():
    if not SYMBOLS:
        raise ValueError("No symbols configured")

    for symbol in SYMBOLS:
        print("Fetching {} {}".format(symbol, INTERVAL))

        new_candles = fetch_candles(symbol)
        save_history(symbol, new_candles)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("ERROR: " + str(exc), file=sys.stderr)
        sys.exit(1)
