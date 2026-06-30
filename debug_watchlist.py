"""Quick diagnostic — run: python debug_watchlist.py"""
from app.watchlist import _load_beats_cache
from app.strategies import cisd_confirm, beat_confirm
from app.indicators import atr as atr_indicator
from app import spread_calculator, spread_baseline
from app.clients.capital_client import CapitalClient
import sys
import json
sys.path.insert(0, ".")


client = CapitalClient()
client.login()

beats = _load_beats_cache()
print(f"Beats in cache: {list(beats.keys())}")

for epic, beat_data in beats.items():
    print(f"\n{'=' * 50}")
    print(f"Epic: {epic}")

    # Candles
    raw = client.get_candles(epic, resolution="MINUTE_5", max_points=200)
    df = CapitalClient.parse_candles_to_df(raw)
    if df is None or len(df) < 25:
        print(f"  SKIP: not enough bars ({len(df) if df is not None else 0})")
        continue
    print(f"  Bars: {len(df)}  last_close: {df['close'].iloc[-1]:.4f}")

    # ATR + spread (with adaptive baseline)
    atr_r = atr_indicator.calculate(df)
    print(f"  ATR: {atr_r['value']:.4f}")
    baseline = spread_baseline.get_baseline(epic)
    spread_r = spread_calculator.check(
        epic, atr_r["value"], client, baseline=baseline)
    spread_baseline.record(
        epic, spread_r["spread_pct"], spread_r["spread_atr_ratio"])
    print(
        f"  Spread tradeable: {spread_r['tradeable']}  adaptive: {spread_r['adaptive']}  reason: {spread_r['reason']}")
    print(
        f"  spread_pct: {spread_r['spread_pct']}  spread/ATR: {spread_r['spread_atr_ratio']}"
        f"  threshold: {spread_r['eff_max_spread_pct']}%")

    # CISD confirm
    cisd_r = cisd_confirm.evaluate(epic, df, spread_r)
    print(
        f"  CISD signal: {cisd_r['signal']}  direction: {cisd_r['direction']}")
    print(f"  CISD reason: {cisd_r['reason']}")
    print(f"  passed: {cisd_r['filters_passed']}")
    print(f"  failed: {cisd_r['filters_failed']}")

    # Beat confirm (only if >= 55 bars)
    if len(df) >= 55:
        beat_r = beat_confirm.evaluate(epic, df, beat_data, spread_r)
        print(f"  BEAT signal: {beat_r['signal']}  reason: {beat_r['reason']}")
        print(f"  BEAT passed: {beat_r['filters_passed']}")
        print(f"  BEAT failed: {beat_r['filters_failed']}")
    else:
        print(f"  BEAT: skipped (need 55 bars, got {len(df)})")

client.logout()
print("\nDone.")
