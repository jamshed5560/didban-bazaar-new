
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

API_URL = "https://api.ourbit.com/api/v3/ticker/24hr"
EXCHANGE_INFO_URL = "https://api.ourbit.com/api/v3/exchangeInfo"
OUTPUT_FILE = Path("data/ourbit/ticker.json")


def get_json(url):
    request = Request(
        url,
        headers={"User-Agent": "DidbanBazaar-Ticker/2.0"}
    )

    with urlopen(request, timeout=60) as response:
        return json.loads(response.read().decode("utf-8"))


def main():
    print("Fetching all Ourbit 24hr ticker statistics...")

    tickers = get_json(API_URL)
    exchange_info = get_json(EXCHANGE_INFO_URL)

    if not isinstance(tickers, list) or not tickers:
        raise RuntimeError("24hr ticker response is empty or invalid")

    symbols = exchange_info.get("symbols", [])

    active_symbols = {
        item["symbol"]
        for item in symbols
        if item.get("status") == "ENABLED"
        and item.get("quoteAsset") == "USDT"
        and item.get("symbol")
    }

    prices = {}
    ticker_data = {}

    for item in tickers:
        symbol = item.get("symbol")

        if symbol not in active_symbols:
            continue

        try:
            last_price = float(item["lastPrice"])
            change_percent = float(item["priceChangePercent"])
            high_price = float(item["highPrice"])
            low_price = float(item["lowPrice"])
            volume = float(item["volume"])
        except (KeyError, TypeError, ValueError):
            continue

        prices[symbol] = str(last_price)

        ticker_data[symbol] = {
            "lastPrice": str(last_price),
            "priceChange": item.get("priceChange"),
            "priceChangePercent": str(change_percent),
            "openPrice": item.get("openPrice"),
            "highPrice": str(high_price),
            "lowPrice": str(low_price),
            "volume": str(volume),
            "quoteVolume": item.get("quoteVolume"),
            "openTime": item.get("openTime"),
            "closeTime": item.get("closeTime")
        }

    if not prices:
        raise RuntimeError("No active USDT ticker data was found")

    now = datetime.now(timezone.utc).isoformat()

    output = {
        "source": "Ourbit Spot API v3 - 24hr Ticker",
        "fetchedAt": now,
        "count": len(prices),
        "prices": prices,
        "tickers": ticker_data
    }

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)

    OUTPUT_FILE.write_text(
        json.dumps(
            output,
            ensure_ascii=False,
            separators=(",", ":")
        ),
        encoding="utf-8"
    )

    print("Successful symbols:", len(prices))
    print("Saved to:", OUTPUT_FILE)
    print("Fetched at UTC:", now)


if __name__ == "__main__":
    main()
