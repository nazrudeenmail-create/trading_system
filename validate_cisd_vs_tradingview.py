"""
CISD Manual Validation Helper
==============================
Fetches live 5-min candles from Capital.com (same source as TradingView chart),
runs our cisd.py, and prints every bar where a CISD signal fired.

Usage:
  python validate_cisd_vs_tradingview.py

Then open TradingView with Capital.com as the data source, load the same epic on
the 5-min chart, add AlgoAlpha's "CISD — Change In State of Delivery" indicator
with the SAME parameters (tolerence=0.7, len=12), and visually check that the
signals match.

What to compare:
  - Does our "cisd_fired=True" bar show a triangle/arrow on TradingView?
  - Does the direction (bullish/bearish) match?
  - Is the origin_level (the key price level) in the right zone on the chart?

Discrepancies to watch for:
  - Off-by-one bar (Pine uses bar_index, we use iloc — both 0-indexed, should match)
  - Tolerance mismatch — if many signals differ, try adjusting tolerence in cisd.py
  - Expiry logic — CISD fires once per swing; if TV shows fewer signals we may
    be missing the "already consumed" deactivation (check expiry_bars param)
"""
from app.indicators.cisd import calculate
from app.clients.capital_client import CapitalClient
import pandas as pd
import sys
sys.path.insert(0, ".")


# ── CONFIG ───────────────────────────────────────────────────────────────────
EPIC = "AAPL"          # Capital.com epic (as shown on TradingView/Capital)
# how many 5-min bars to fetch (≥78 covers a full day)
MAX_BARS = 200

# CISD params — must match what you set on TradingView's AlgoAlpha indicator
TOLERENCE = 0.7
LEN = 12
EXPIRY_BARS = 100
LIQ_LOOKBACK = 10
# ─────────────────────────────────────────────────────────────────────────────


def fetch_candles_capital(epic: str, max_bars: int = 200) -> pd.DataFrame:
    """Fetch 5-min candles from Capital.com and return a clean OHLCV DataFrame."""
    client = CapitalClient()
    if not client.login():
        raise RuntimeError(
            "Capital.com login failed. Check credentials in config.")

    try:
        raw = client.get_candles(
            epic, resolution="MINUTE_5", max_points=max_bars)
    finally:
        client.logout()

    prices = raw.get("prices")
    if not prices:
        raise RuntimeError(f"No candle data returned for epic '{epic}'.")

    rows = []
    for bar in prices:
        # Capital.com returns bid/ask for each OHLC field — use mid-price
        def mid(field):
            b = bar.get(field, {})
            bid = b.get("bid")
            ask = b.get("ask")
            if bid is not None and ask is not None:
                return (bid + ask) / 2
            return bid or ask

        rows.append({
            "datetime": pd.to_datetime(bar["snapshotTime"]),
            "open": mid("openPrice"),
            "high": mid("highPrice"),
            "low": mid("lowPrice"),
            "close": mid("closePrice"),
            "volume": bar.get("lastTradedVolume", 0),
        })

    df = pd.DataFrame(rows).set_index("datetime").sort_index()
    df = df.dropna(subset=["open", "high", "low", "close"])
    return df


def main():
    print(
        f"Fetching {EPIC} 5-min candles from Capital.com ({MAX_BARS} bars) …")
    df = fetch_candles_capital(EPIC, MAX_BARS)
    print(f"  Got {len(df)} bars  ({df.index[0]} → {df.index[-1]})")

    result = calculate(
        df,
        tolerence=TOLERENCE,
        len=LEN,
        expiry_bars=EXPIRY_BARS,
        liquidity_lookback=LIQ_LOOKBACK,
    )

    print(f"\nCISD params: tolerence={TOLERENCE}, len={LEN}, "
          f"expiry_bars={EXPIRY_BARS}, liq_lookback={LIQ_LOOKBACK}")
    print(f"\nFinal-bar result:")
    print(f"  cisd_fired   = {result['cisd_fired']}")
    print(f"  direction    = {result['direction']}")
    print(f"  origin_level = {result['origin_level']}")
    print(f"  sweep        = {result['sweep']}")

    # ── Run bar-by-bar to collect ALL fired signals ───────────────────────
    print(f"\nAll CISD signals across {len(df)} bars:")
    print(f"  {'Bar':>4}  {'Time (UTC)':<28}  {'Dir':<8}  {'Origin Lvl':>12}  Sweep")
    print(f"  {'-' * 4}  {'-' * 28}  {'-' * 8}  {'-' * 12}  -----")

    signals_found = 0
    min_bars = 2 * LEN + 1
    prev_fired = False
    prev_dir = None

    for i in range(min_bars, len(df)):
        window = df.iloc[:i + 1]
        try:
            r = calculate(
                window,
                tolerence=TOLERENCE,
                len=LEN,
                expiry_bars=EXPIRY_BARS,
                liquidity_lookback=LIQ_LOOKBACK,
            )
        except ValueError:
            continue

        newly_fired = r["cisd_fired"] and (
            not prev_fired or r["direction"] != prev_dir)
        if newly_fired:
            bar_time = df.index[i]
            print(f"  {i:>4}  {str(bar_time):<28}  {r['direction']:<8}  "
                  f"{r['origin_level']:>12.4f}  {r['sweep']}")
            signals_found += 1

        prev_fired = r["cisd_fired"]
        prev_dir = r["direction"]

    if signals_found == 0:
        print("  (no CISD signals fired in this window)")

    print(f"\n── Now compare on TradingView (Capital.com data source) ───────────")
    print(
        f"  1. Open  {EPIC}  on the 5-min chart (Capital.com as broker/source)")
    print(f"  2. Add indicator: AlgoAlpha  'CISD — Change In State of Delivery'")
    print(f"  3. Set params:  Tolerance={TOLERENCE}  Length={LEN}")
    print(f"  4. Navigate to the signal bar times printed above")
    print(f"  5. Check triangle direction and origin level match")
    print(f"\nKey checks:")
    print(f"  ✓ Same bar times fire signals (prices now match — same Capital.com source)")
    print(f"  ✓ Direction (bullish▲ / bearish▼) matches arrow colour")
    print(f"  ✓ origin_level is near the plotted swing level on the chart")


if __name__ == "__main__":
    main()
