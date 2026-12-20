
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

API_URL = "https://api.ourbit.com/api/v3/ticker/price"
EXCHANGE_INFO_URL = "https://api.ourbit.com/api/v3/exchangeInfo"
OUTPUT_FILE = Path("data/ourbit/ticker.json")


def get_json(url):
    request = Request(
        url,
        headers={"User-Agent": "DidbanBazaar-Ticker/1.0"}
    )
    with urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def main():
    print("Fetching all Ourbit ticker prices...")

    prices = get_json(API_URL)
    exchange_info = get_json(EXCHANGE_INFO_URL)

    if not isinstance(prices, list) or not prices:
        raise RuntimeError("Ticker response is empty or invalid")

    symbols = exchange_info.get("symbols", [])
    active_symbols = {
        item["symbol"]
        for item in symbols
        if item.get("status") == "TRADING"
        and item.get("quoteAsset") == "USDT"
        and item.get("isSpotTradingAllowed", True)
    }

    result = {}
    for item in prices:
        symbol = item.get("symbol")
        price = item.get("price")

        if symbol in active_symbols and price is not None:
            result[symbol] = str(price)

    if not result:
        raise RuntimeError("No active USDT prices were found")

    now = datetime.now(timezone.utc).isoformat()

    output = {
        "source": "Ourbit Spot API v3",
        "fetchedAt": now,
        "count": len(result),
        "prices": result
    }

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)

    OUTPUT_FILE.write_text(
        json.dumps(output, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8"
    )

    print("Successful symbols:", len(result))
    print("Saved to:", OUTPUT_FILE)
    print("Fetched at UTC:", now)


if __name__ == "__main__":
    main()
