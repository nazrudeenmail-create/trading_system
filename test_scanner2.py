from datetime import datetime, timedelta, timezone
from app.scanners.earnings_beat import scan, _resolve_announcement_time
import yfinance as yf
import time
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


print("=== Per-ticker timing test ===")
tickers = ["NKE", "ORCL", "ACN", "FDX", "KMX", "PAYX"]
cutoff = datetime.now(tz=timezone.utc) - timedelta(days=90)

for sym in tickers:
    t0 = time.time()
    try:
        t = yf.Ticker(sym)
        edf = t.earnings_dates
        t1 = time.time()
        rows = len(edf) if edf is not None else 0
        print(f"{sym}: earnings_dates OK ({rows} rows) [{t1 - t0:.1f}s]")

        if edf is not None and not edf.empty:
            reported = edf[edf["Reported EPS"].notna()]
            if not reported.empty:
                latest = reported.iloc[0]
                print(
                    f"  Latest reported: {latest.name} | EPS={latest['Reported EPS']} | est={latest['EPS Estimate']}")

        t2 = time.time()
        news = t.news
        t3 = time.time()
        print(f"  news: {len(news) if news else 0} items [{t3 - t2:.1f}s]")
        if news:
            first = news[0]
            print(f"  news keys: {list(first.keys())}")

    except Exception as e:
        print(f"{sym}: ERROR {e}")
    print()

print("=== Full scan (lookback=90d, min_beat=1%) ===")
results = scan(lookback_days=90, min_beat_pct=1.0, tickers=tickers)
print(f"Results: {len(results)}")
for r in results:
    print(f"  {r}")
