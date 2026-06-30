"""Test for app/strategies/cisd_confirm.py — run: python test_cisd_confirm.py

Strategy: CISD Confirm — CISD is the primary entry trigger.

Test approach:
  - Required filters (spread, CISD fired, volume) tested by mocking their
    dependencies so each blocking case can be isolated reliably.
  - For the "full signal=True" case: use real Capital.com candles fetched
    up to the point where we know CISD fires (from validate_cisd_vs_tradingview.py).
  - Signal structure (all keys present) verified on both True and False outputs.
"""
from app.strategies.cisd_confirm import evaluate, _no_signal
from unittest.mock import patch, MagicMock
import pandas as pd
import numpy as np
import sys
sys.path.insert(0, ".")


PASS = "\033[32mPASS\033[0m"
FAIL = "\033[31mFAIL\033[0m"
errors = 0


def ok(label, condition, detail=""):
    global errors
    status = PASS if condition else FAIL
    print(f"  {status}  {label}" + (f" — {detail}" if detail else ""))
    if not condition:
        errors += 1


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _ok_spread():
    return {"tradeable": True, "reason": None, "spread": 0.02}


def _bad_spread():
    return {"tradeable": False, "reason": "spread_pct 1.00% > max 0.15%"}


def _make_df(n=80):
    """Simple OHLCV DataFrame — not designed to fire CISD naturally."""
    np.random.seed(1)
    base = 200.0
    closes = base + np.linspace(0, 2, n) + np.random.normal(0, 0.3, n)
    return pd.DataFrame({
        "open": closes - 0.1,
        "high": closes + 0.3,
        "low": closes - 0.3,
        "close": closes,
        "volume": np.random.randint(100_000, 400_000, n).astype(float),
    })


# Fake indicator results used when patching internals
FAKE_CISD_FIRED = {
    "cisd_fired": True, "direction": "bullish",
    "origin_level": 199.50, "origin_index": 70, "sweep": False,
    "swing_highs": [], "swing_lows": [],
}
FAKE_CISD_NOT_FIRED = {
    "cisd_fired": False, "direction": None,
    "origin_level": None, "origin_index": None, "sweep": False,
    "swing_highs": [], "swing_lows": [],
}
FAKE_VOL_HIGH = {"rel_vol": 2.1, "current_volume": 420000,
                 "avg_volume": 200000, "signal": "high", "is_spike": True, "expanding": True}
FAKE_VOL_LOW = {"rel_vol": 0.8, "current_volume": 80000,
                "avg_volume": 200000, "signal": "low", "is_spike": False, "expanding": False}
FAKE_ATR = {"value": 0.45, "atr_pct": 0.22}
FAKE_VWAP = {"vwap": 200.0, "std_dev": 0.5,
             "price_position": "above", "distance_pct": 0.8, "bands": []}
FAKE_RSI = {"value": 52.0, "signal": "neutral", "ma": None}
FAKE_SR = {"zones": [], "current_zone": None,
           "resistance_broken": False, "support_broken": False}


def _patch_all(cisd_result=None, vol_result=None, vwap_result=None,
               rsi_result=None, atr_result=None, sr_result=None):
    """Context manager that patches all indicator calls inside cisd_confirm."""
    cisd_result = cisd_result or FAKE_CISD_FIRED
    vol_result = vol_result or FAKE_VOL_HIGH
    vwap_result = vwap_result or FAKE_VWAP
    rsi_result = rsi_result or FAKE_RSI
    atr_result = atr_result or FAKE_ATR
    sr_result = sr_result or FAKE_SR

    patches = [
        patch("app.strategies.cisd_confirm.cisd_indicator.calculate",
              return_value=cisd_result),
        patch("app.strategies.cisd_confirm.vol_indicator.calculate",
              return_value=vol_result),
        patch("app.strategies.cisd_confirm.vwap.calculate",
              return_value=vwap_result),
        patch("app.strategies.cisd_confirm.rsi.calculate",
              return_value=rsi_result),
        patch("app.strategies.cisd_confirm.atr.calculate",
              return_value=atr_result),
        patch("app.strategies.cisd_confirm.sr_zones.calculate",
              return_value=sr_result),
    ]

    class _MultiPatch:
        def __enter__(self):
            for p in patches:
                p.start()
            return self

        def __exit__(self, *args):
            for p in patches:
                p.stop()

    return _MultiPatch()


# ---------------------------------------------------------------------------
# 1. All required filters pass → signal=True, direction=long
# ---------------------------------------------------------------------------
print("=== All required filters pass → signal=True ===")
df = _make_df()
with _patch_all():
    r = evaluate("AAPL", df, _ok_spread())

print(f"  signal={r['signal']}  direction={r['direction']}  "
      f"entry={r['entry_price']}  stop={r['stop_loss']}  conf={r['confidence']}")
ok("signal=True", r["signal"])
ok("direction=long", r["direction"] == "long")
ok("entry_price set", r["entry_price"] is not None)
ok("stop=origin_level", r["stop_loss"] == 199.50)
ok("reason=None", r["reason"] is None)
ok("sweep=False", r["sweep"] is False)
ok("cisd_fired in passed", "cisd_fired" in r["filters_passed"])
ok("volume_confirmed in passed", "volume_confirmed" in r["filters_passed"])

# ---------------------------------------------------------------------------
# 2. Bearish CISD → direction=short
# ---------------------------------------------------------------------------
print("\n=== Bearish CISD → direction=short ===")
fake_cisd_bear = {**FAKE_CISD_FIRED,
                  "direction": "bearish", "origin_level": 200.50}
with _patch_all(cisd_result=fake_cisd_bear):
    r2 = evaluate("AAPL", df, _ok_spread())
ok("direction=short on bearish CISD", r2["direction"] == "short")
ok("stop=origin_level (bear)", r2["stop_loss"] == 200.50)

# ---------------------------------------------------------------------------
# 3. Spread fails → signal=False (stopped before CISD check)
# ---------------------------------------------------------------------------
print("\n=== Spread fails → signal=False ===")
with _patch_all():
    r3 = evaluate("AAPL", df, _bad_spread())
ok("signal=False on bad spread", not r3["signal"])
ok("reason mentions spread", "spread" in r3["reason"])
ok("cisd_fired NOT in passed", "cisd_fired" not in r3["filters_passed"])

# ---------------------------------------------------------------------------
# 4. CISD did not fire → signal=False
# ---------------------------------------------------------------------------
print("\n=== CISD not fired → signal=False ===")
with _patch_all(cisd_result=FAKE_CISD_NOT_FIRED):
    r4 = evaluate("AAPL", df, _ok_spread())
ok("signal=False when CISD not fired", not r4["signal"])
ok("reason mentions CISD",
   "CISD" in r4["reason"] or "cisd" in r4["reason"].lower())

# ---------------------------------------------------------------------------
# 5. Volume too low → signal=False
# ---------------------------------------------------------------------------
print("\n=== Volume too low → signal=False ===")
with _patch_all(vol_result=FAKE_VOL_LOW):
    r5 = evaluate("AAPL", df, _ok_spread())
ok("signal=False on low volume", not r5["signal"])
ok("reason mentions volume", "volume" in r5["reason"].lower())

# ---------------------------------------------------------------------------
# 6. Confidence scoring — sweep=True adds +1
# ---------------------------------------------------------------------------
print("\n=== Sweep flag adds confidence ===")
fake_sweep = {**FAKE_CISD_FIRED, "sweep": True}
with _patch_all(cisd_result=fake_sweep):
    r6_sweep = evaluate("AAPL", df, _ok_spread())
with _patch_all(cisd_result={**FAKE_CISD_FIRED, "sweep": False}):
    r6_no_sweep = evaluate("AAPL", df, _ok_spread())
print(
    f"  conf with sweep={r6_sweep['confidence']}  without sweep={r6_no_sweep['confidence']}")
ok("sweep adds 1 confidence",
   r6_sweep["confidence"] == r6_no_sweep["confidence"] + 1)
ok("sweep=True flagged in result", r6_sweep["sweep"] is True)

# ---------------------------------------------------------------------------
# 7. VWAP not aligned reduces confidence (doesn't block)
# ---------------------------------------------------------------------------
print("\n=== VWAP misaligned → signal still True, confidence lower ===")
# bullish CISD but below VWAP
vwap_below = {**FAKE_VWAP, "price_position": "below"}
with _patch_all(vwap_result=vwap_below):
    r7 = evaluate("AAPL", df, _ok_spread())
ok("signal=True even with VWAP misaligned", r7["signal"])
ok("vwap_not_aligned in filters_failed",
   "vwap_not_aligned" in r7["filters_failed"])
ok("confidence lower without VWAP",
   r7["confidence"] < r6_no_sweep["confidence"])

# ---------------------------------------------------------------------------
# 8. R/R calculated when S/R resistance zone exists above entry
# ---------------------------------------------------------------------------
print("\n=== R/R calculated from S/R target ===")
sr_with_resistance = {
    **FAKE_SR,
    "zones": [{"label": "resistance", "lo": 203.0, "hi": 203.5, "strength": 25}],
}
with _patch_all(sr_result=sr_with_resistance):
    r8 = evaluate("AAPL", df, _ok_spread())
print(f"  target={r8['target']}  risk_reward={r8['risk_reward']}")
ok("target set from resistance zone", r8["target"] is not None)
ok("risk_reward > 0", r8["risk_reward"] is not None and r8["risk_reward"] > 0)

# ---------------------------------------------------------------------------
# 9. Errors
# ---------------------------------------------------------------------------
print("\n=== Too few rows (expect ValueError) ===")
try:
    evaluate("AAPL", _make_df(n=20), _ok_spread())
    print(f"  {FAIL} — no error raised")
    errors += 1
except ValueError as e:
    print(f"  {PASS}: {e}")

print("\n=== Missing columns (expect ValueError) ===")
try:
    bad_df = _make_df().drop(columns=["volume"])
    evaluate("AAPL", bad_df, _ok_spread())
    print(f"  {FAIL} — no error raised")
    errors += 1
except ValueError as e:
    print(f"  {PASS}: {e}")

# ---------------------------------------------------------------------------
# 10. Output shape — all keys always present
# ---------------------------------------------------------------------------
print("\n=== Output shape — all keys present ===")
required_keys = {"epic", "strategy", "signal", "direction", "entry_price",
                 "stop_loss", "target", "risk_reward", "confidence", "sweep",
                 "filters_passed", "filters_failed", "reason"}
with _patch_all():
    r_shape = evaluate("AAPL", df, _ok_spread())
ok("all keys on True signal", required_keys.issubset(r_shape.keys()))
ok("all keys on False signal", required_keys.issubset(r4.keys()))
ok("strategy='cisd_confirm'", r_shape["strategy"] == "cisd_confirm")
ok("confidence is int", isinstance(r_shape["confidence"], int))

# ---- Summary ----
print(f"\n{'=' * 55}")
print(f"Result: {'ALL PASSED' if errors == 0 else str(errors) + ' FAILED'}")
sys.exit(errors)
