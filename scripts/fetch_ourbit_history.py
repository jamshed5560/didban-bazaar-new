
#!/usr/bin/env python3
"""Fetch and merge all active Ourbit Spot USDT market history."""

import json
import math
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


def interval_to_ms(interval):
    units = {
        "m": 60_000,
        "h": 60 * 60_000,
        "d": 24 * 60 * 60_000,
        "w": 7 * 24 * 60 * 60_000,
    }

    if not isinstance(interval, str) or len(interval) < 2:
        raise ValueError("Unsupported interval: {}".format(interval))

    unit = interval[-1]
    amount = int(interval[:-1])

    if amount <= 0 or unit not in units:
        raise ValueError("Unsupported interval: {}".format(interval))

    return amount * units[unit]


def find_candle_gaps(candles):
    interval_ms = interval_to_ms(INTERVAL)

    timestamps = sorted(
        int(candle["time"]) for candle in candles
    )

    gaps = []
    irregular = []

    for index in range(1, len(timestamps)):
        difference = timestamps[index] - timestamps[index - 1]

        if difference > interval_ms and difference % interval_ms == 0:
            missing = (difference // interval_ms) - 1

            gaps.append({
                "from": timestamps[index - 1],
                "to": timestamps[index],
                "missing": missing
            })

        elif difference != interval_ms:
            irregular.append({
                "from": timestamps[index - 1],
                "to": timestamps[index],
                "difference": difference
            })

    return gaps, irregular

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

    stats = {
        "total": len(raw_symbols),
        "invalid": 0,
        "not_usdt_suffix": 0,
        "quote_not_usdt": 0,
        "status_not_enabled": 0,
        "permissions_no_spot": 0,
        "accepted": 0,
    }

    rejected = {
        "invalid": [],
        "not_usdt_suffix": [],
        "quote_not_usdt": [],
        "status_not_enabled": [],
        "permissions_no_spot": [],
    }

    symbols = []

    for item in raw_symbols:
        if not isinstance(item, dict):
            stats["invalid"] += 1
            continue

        symbol = str(item.get("symbol", "")).upper()
        status = str(item.get("status", "")).upper()
        quote = str(item.get("quoteAsset", "")).upper()
        permissions = item.get("permissions")

        if not symbol.endswith("USDT"):
            stats["not_usdt_suffix"] += 1
            if len(rejected["not_usdt_suffix"]) < 20:
                rejected["not_usdt_suffix"].append(symbol)
            continue

        if quote != "USDT":
            stats["quote_not_usdt"] += 1
            if len(rejected["quote_not_usdt"]) < 20:
                rejected["quote_not_usdt"].append(symbol)
            continue

        if status != "ENABLED":
            stats["status_not_enabled"] += 1
            if len(rejected["status_not_enabled"]) < 20:
                rejected["status_not_enabled"].append(
                    "{} ({})".format(symbol, status)
                )
            continue

        if isinstance(permissions, list) and permissions:
            if "SPOT" not in permissions:
                stats["permissions_no_spot"] += 1
                if len(rejected["permissions_no_spot"]) < 20:
                    rejected["permissions_no_spot"].append(
                        "{} ({})".format(symbol, permissions)
                    )
                continue

        symbols.append(symbol)
        stats["accepted"] += 1

    unique_symbols = sorted(set(symbols))
    duplicates = len(symbols) - len(unique_symbols)

    print("========== SYMBOL DIAGNOSTICS ==========")
    print("Total exchangeInfo entries: {}".format(stats["total"]))
    print("Invalid entries: {}".format(stats["invalid"]))
    print("Not ending with USDT: {}".format(
        stats["not_usdt_suffix"]
    ))
    print("Quote asset not USDT: {}".format(
        stats["quote_not_usdt"]
    ))
    print("Status not ENABLED: {}".format(
        stats["status_not_enabled"]
    ))
    print("Permissions without SPOT: {}".format(
        stats["permissions_no_spot"]
    ))
    print("Accepted before deduplication: {}".format(
        stats["accepted"]
    ))
    print("Duplicate symbols: {}".format(duplicates))
    print("Final unique USDT Spot pairs: {}".format(
        len(unique_symbols)
    ))

    for reason, items in rejected.items():
        if items:
            print("{} examples: {}".format(reason, items))

    print("========================================")

    if not unique_symbols:
        raise ValueError("No active USDT Spot symbols found")

    return unique_symbols



def is_valid_candle(candle):
    try:
        timestamp = int(candle["time"])

        open_price = float(candle["open"])
        high_price = float(candle["high"])
        low_price = float(candle["low"])
        close_price = float(candle["close"])
        volume = float(candle["volume"])

        values = [
            open_price,
            high_price,
            low_price,
            close_price,
            volume
        ]

        if not all(math.isfinite(value) for value in values):
            return False

        if timestamp <= 0:
            return False

        if min(open_price, high_price, low_price, close_price) <= 0:
            return False

        if high_price < max(open_price, close_price, low_price):
            return False

        if low_price > min(open_price, close_price, high_price):
            return False

        if volume < 0:
            return False

        close_time = candle.get("closeTime")
        if close_time is not None and int(close_time) <= timestamp:
            return False

        quote_volume = candle.get("quoteVolume")
        if quote_volume is not None:
            quote_volume = float(quote_volume)
            if not math.isfinite(quote_volume) or quote_volume < 0:
                return False

        return True

    except (KeyError, TypeError, ValueError, OverflowError):
        return False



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

    for index, row in enumerate(data):
        if not isinstance(row, list) or len(row) < 6:
            raise ValueError(
                "Malformed candle row at index {}".format(index)
            )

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

        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(
                "Malformed candle data at index {}: {}".format(
                    index, exc
                )
            )

        if not is_valid_candle(candle):
            raise ValueError(
                "Invalid candle data at index {}".format(index)
            )

        candles.append(candle)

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

    if "candles" not in old_data:
        raise ValueError("Missing candles in existing history file")

    old_candles = old_data["candles"]

    if not isinstance(old_candles, list):
        raise ValueError("Invalid existing candles")

    valid = []

    for index, item in enumerate(old_candles):
        if not isinstance(item, dict):
            raise ValueError(
                "Invalid candle at index {}".format(index)
            )

        try:
            candle = {
                "time": int(item["time"]),
                "open": float(item["open"]),
                "high": float(item["high"]),
                "low": float(item["low"]),
                "close": float(item["close"]),
                "volume": float(item["volume"]),
                "closeTime": item.get("closeTime"),
                "quoteVolume": item.get("quoteVolume")
            }

        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError(
                "Invalid existing candle at index {}: {}".format(
                    index, exc
                )
            )

        if not is_valid_candle(candle):
            raise ValueError(
                "Invalid existing candle data at index {}".format(index)
            )

        valid.append(candle)

    return valid


def save_history(symbol, new_candles):
    if not isinstance(new_candles, list) or not new_candles:
        raise ValueError("No new candles to save")

    for index, candle in enumerate(new_candles):
        if not is_valid_candle(candle):
            raise ValueError(
                "Invalid new candle at index {}".format(index)
            )

    output = Path("data/ourbit") / symbol / (INTERVAL + ".json")
    old_candles = load_old_candles(output)

    merged = {}

    for candle in old_candles + new_candles:
        merged[candle["time"]] = candle
    candles = [merged[key] for key in sorted(merged)]
    gaps, irregular = find_candle_gaps(candles)

    if gaps or irregular:
        print("========== GAP REPORT: {} ==========".format(symbol))
        print("Gap ranges:", len(gaps))
        print("Missing candles:", sum(gap["missing"] for gap in gaps))
        print("Irregular intervals:", len(irregular))

        for gap in gaps:
            print(
                "GAP: {} -> {} | Missing: {}".format(
                    gap["from"],
                    gap["to"],
                    gap["missing"]
                )
            )

        for item in irregular:
            print(
                "IRREGULAR: {} -> {} | Difference: {} ms".format(
                    item["from"],
                    item["to"],
                    item["difference"]
                )
            )

        print("====================================")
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

    try:
        with temporary.open("w", encoding="utf-8") as file:
            json.dump(
                payload,
                file,
                ensure_ascii=False,
                separators=(",", ":")
            )
            file.write("\n")

        temporary.replace(output)

    finally:
        if temporary.exists():
            temporary.unlink()


    print("Saved {} candles to {}".format(len(candles), output))
    return (
        len(gaps),
        sum(gap["missing"] for gap in gaps),
        len(irregular)
    )


def main():
    symbols = discover_symbols()

    successful = 0
    failed = []

    symbols_with_issues = 0
    symbols_without_issues = 0
    total_missing_candles = 0
    total_irregular_intervals = 0

    for index, symbol in enumerate(symbols, start=1):
        print("[{}/{}] Fetching {}".format(
            index, len(symbols), symbol
        ))

        try:
            candles = fetch_candles(symbol)

            gap_count, missing_count, irregular_count = save_history(
                symbol, candles
            )

            if gap_count > 0 or irregular_count > 0:
                symbols_with_issues += 1
            else:
                symbols_without_issues += 1

            total_missing_candles += missing_count
            total_irregular_intervals += irregular_count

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

    print("Symbols with gaps or irregular intervals: {}".format(symbols_with_issues))
    print("Symbols without gaps or irregular intervals: {}".format(symbols_without_issues))
    print("Total missing candles: {}".format(total_missing_candles))
    print("Irregular intervals: {}".format(total_irregular_intervals))

    if failed:
        print("Failed symbols: {}".format(", ".join(failed)))
        raise RuntimeError(
            "{} symbols failed during history update".format(len(failed))
        )



if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("FATAL ERROR: " + str(exc), file=sys.stderr)
        sys.exit(1)
