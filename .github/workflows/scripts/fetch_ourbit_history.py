
#!/usr/bin/env python3
"""Fetch public Ourbit BTCUSDT 1m klines and save them for GitHub Pages."""
import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

SYMBOL = os.environ.get("OURBIT_SYMBOL", "BTCUSDT")
INTERVAL = os.environ.get("OURBIT_INTERVAL", "1m")
LIMIT = min(max(int(os.environ.get("OURBIT_LIMIT", "1000")), 1), 1000)
URL = "https://api.ourbit.com/api/v3/klines?" + urllib.parse.urlencode({
    "symbol": SYMBOL, "interval": INTERVAL, "limit": LIMIT
})
OUT = Path("data/ourbit") / SYMBOL / f"{INTERVAL}.json"

request = urllib.request.Request(
    URL,
    headers={"User-Agent": "DidbanBazaar-HistoryBot/1.0", "Accept": "application/json"}
)
try:
    with urllib.request.urlopen(request, timeout=30) as response:
        raw = json.loads(response.read().decode("utf-8"))
except Exception as exc:
    print(f"ERROR: Could not fetch Ourbit history: {exc}", file=sys.stderr)
    sys.exit(1)

if not isinstance(raw, list) or not raw:
    print(f"ERROR: Unexpected/empty Ourbit response: {str(raw)[:500]}", file=sys.stderr)
    sys.exit(1)

candles = []
for row in raw:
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
            "quoteVolume": float(row[7]) if len(row) > 7 else None,
        })
    except (TypeError, ValueError, OverflowError):
        continue

candles.sort(key=lambda item: item["time"])
if not candles:
    print("ERROR: No valid candle rows found.", file=sys.stderr)
    sys.exit(1)

unique = {item["time"]: item for item in candles}
candles = [unique[key] for key in sorted(unique)]

payload = {
    "source": "Ourbit Spot API v3",
    "symbol": SYMBOL,
    "interval": INTERVAL,
    "fetchedAt": datetime.now(timezone.utc).isoformat(),
    "count": len(candles),
    "candles": candles,
}

OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
print(f"Saved {len(candles)} candles to {OUT}")
print(f"First candle: {candles[0]['time']} | Last candle: {candles[-1]['time']}")
