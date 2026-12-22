
#!/usr/bin/env python3
"""Fetch and merge all active Ourbit Spot USDT market history."""

import json
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

BASE_URL = "https://api.ourbit.com"
INTERVAL = os.environ.get("OURBIT_INTERVAL", "1m")
LIMIT = min(max(int(os.environ.get("OURBIT_LIMIT", "1000")), 1), 1000)
DELAY = max(float(os.environ.get("OURBIT_DELAY", "0.2")), 0.0)


def get_json(url):
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "DidbanBazaar-HistoryBot/3.0",
            "Accept": "application/json"
        }
    )

    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def discover_symbols():
    print("Discovering Ourbit Spot markets...")

    data = get_json(BASE_URL + "/api/v3/exchangeInfo")

    if not isinstance(data, dict):
        raise ValueError("Invalid exchangeInfo response")

    raw_symbols = data.get("symbols")

    if isinstance(raw_symbols, dict):
        raw_symbols = [raw_symbols]

    if not isinstance(raw_symbols, list):
        raise ValueError("Cannot find symbols list in exchangeInfo")

    symbols = []

    for item in raw_symbols:
        if not isinstance(item, dict):
            continue

        symbol = str(item.get("symbol", "")).upper()
        status = str(item.get("status", "")).upper()
        quote = str(item.get("quoteAsset", "")).upper()
        permissions = item.get("permissions")

        if not symbol.endswith("USDT"):
            continue

        if quote != "USDT" or status != "ENABLED":
            continue

        if isinstance(permissions, list) and permissions:
            if "SPOT" not in permissions:
                continue

        symbols.append(symbol)

    symbols = sorted(set(symbols))

    if not symbols:
        raise ValueError("No active USDT Spot symbols found")

    print("Discovered {} active USDT Spot pairs".format(len(symbols)))
    return symbols


def fetch_candles(symbol):
    params = urllib.parse.urlencode({
        "symbol": symbol,
        "interval": INTERVAL,
        "limit": LIMIT
    })

    data = get_json(BASE_URL + "/api/v3/klines?" + params)

    if not isinstance(data, list) or not data:
        raise ValueError("Empty or invalid candle response")

    candles = []

    for row in data:
        if not isinstance(row, list) or len(row) < 6:
            continue

        try:
            candles.append({
                "time": int(row[0]),
                "open": float(row[1]),
                "high": float(row[2]),
                "low": float(row[3]),
                "close": float(row[4]),
                "volume": float(row[5]),
                "closeTime": int(row[6]) if len(row) > 6 else None,
                "quoteVolume": float(row[7]) if len(row) > 7 else None
            })
        except (TypeError, ValueError, OverflowError):
            continue

    if not candles:
        raise ValueError("No valid candles found")

    return candles


def load_old_candles(path):
    if not path.exists():
        return []

    with path.open("r", encoding="utf-8") as file:
        old_data = json.load(file)

    if not isinstance(old_data, dict):
        raise ValueError("Invalid existing history file")

    old_candles = old_data.get("candles", [])

    if not isinstance(old_candles, list):
        raise ValueError("Invalid existing candles")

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
    candles = [merged[key] for key in sorted(merged)]

    if symbol == "BTCUSDT":
        def latest_time(rows):
            if not rows:
                return "داده‌ای وجود ندارد"

            latest = max(rows, key=lambda c: c["time"])
            timestamp = int(latest["time"])

            return "{} | {}".format(
                timestamp,
                datetime.fromtimestamp(
                    timestamp / 1000,
                    timezone.utc
                ).isoformat()
            )

        print("========== BTC DIAGNOSTIC ==========")
        print("API candles count:", len(new_candles))
        print("API latest candle:", latest_time(new_candles))
        print("OLD latest candle:", latest_time(old_candles))
        print("SAVED latest candle:", latest_time(candles))
        print("====================================")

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


def main():
    symbols = discover_symbols()

    successful = 0
    failed = []

    for index, symbol in enumerate(symbols, start=1):
        print("[{}/{}] Fetching {}".format(
            index, len(symbols), symbol
        ))

        try:
            candles = fetch_candles(symbol)
            save_history(symbol, candles)
            successful += 1

        except Exception as exc:  
            failed.append(symbol)
            print(
                "FAILED {}: {}".format(symbol, exc),
                file=sys.stderr
            )

        if DELAY:
            time.sleep(DELAY)

    print("\n========== SUMMARY ==========")
    print("Total symbols: {}".format(len(symbols)))
    print("Successful: {}".format(successful))
    print("Failed: {}".format(len(failed)))

    if failed:
        print("Failed symbols: {}".format(", ".join(failed)))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("FATAL ERROR: " + str(exc), file=sys.stderr)
        sys.exit(1)
