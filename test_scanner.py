from app.scanners.earnings_beat import scan
import logging
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")


print("--- Testing earnings_beat scanner ---")
print("Tickers: NKE, ORCL, ACN, FDX, KMX, PAYX")
print("Lookback: 60 days | Min beat: 1%")
print()

try:
    results = scan(
        lookback_days=60,
        min_beat_pct=1.0,
        tickers=["NKE", "ORCL", "ACN", "FDX", "KMX", "PAYX"],
    )
    print(f"\nResults found: {len(results)}")
    for r in results:
        print(
            f"  {r['ticker']} | beat={r['beat_pct']}% | timing={r['timing_type']} | date={r['earnings_date']}")
except Exception as e:
    print(f"ERROR: {e}")
    import traceback
    traceback.print_exc()
