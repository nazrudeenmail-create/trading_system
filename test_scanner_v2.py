"""
Quick end-to-end test for the corrected Phase 2 earnings beat scanner.
Run from project root:  py test_scanner_v2.py
"""
from app.scanners.earnings_beat import scan
from app.clients.capital_client import CapitalClient
import logging
import sys

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-7s  %(name)s — %(message)s",
    datefmt="%H:%M:%S",
    stream=sys.stdout,
)


client = CapitalClient()
client.login()
try:
    results = scan(
        client=client,
        lookback_days=3,
        min_beat_pct=3.0,
        resolve_unknown_timing=True,
    )
finally:
    client.logout()

print(f"\n{'=' * 60}")
print(f"  EARNINGS BEAT CANDIDATES: {len(results)} found")
print(f"{'=' * 60}")
for r in results:
    print(
        f"  {r['ticker']:<10}  beat={r['beat_pct']:>7.2f}%"
        f"  actual={r['actual_eps']}  est={r['estimated_eps']}"
        f"  timing={r['timing']}  epic={r.get('epic', 'N/A')}"
    )
print(f"{'=' * 60}\n")
