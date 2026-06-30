"""Test for app/strategies/beat_confirm.py — run: python test_beat_confirm.py

Strategy: Beat & Confirm (long-only post-earnings setup checker).
Tests verify each filter independently, then a full passing scenario.

Synthetic DataFrame factory:
  _bullish_df(n)  — trending up, RSI neutral, price above EMA and VWAP.
  Columns: open, high, low, close, volume  (no DatetimeIndex — VWAP runs cumulative).
"""
from app.strategies.beat_confirm import evaluate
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

def _make_df(n=80, trend="bullish", close_offset=0.0, flat=False):
    """
    Build an n-bar synthetic OHLCV DataFrame.
      trend="bullish"  → price rises gently (enough for bullish EMAs, above VWAP)
      trend="flat"     → price stays constant (mixed EMAs, price at VWAP)
      trend="bearish"  → price falls (below VWAP, bearish EMAs)
    close_offset adjusts the final close relative to the last bar's natural close.
    """
    np.random.seed(42)
    base = 200.0
    if flat:
        closes = np.full(n, base)
    elif trend == "bullish":
        # Gentle 2-point rise with realistic noise → RSI stays neutral (~55)
        closes = base + np.linspace(0, 2, n) + np.random.normal(0, 0.4, n)
        # Guarantee close > EMA-21 on the last bar (noise can sometimes dip below)
        ema21_approx = pd.Series(closes).ewm(
            span=21, adjust=False).mean().iloc[-1]
        if closes[-1] < ema21_approx + 0.1:
            closes[-1] = ema21_approx + 0.4
    else:   # bearish
        closes = base + np.linspace(2, 0, n) + np.random.normal(0, 0.4, n)

    closes[-1] += close_offset

    highs = closes + 0.3
    lows = closes - 0.3
    opens = closes - 0.1
    vols = np.random.randint(100_000, 500_000, n).astype(float)

    return pd.DataFrame({
        "open": opens, "high": highs, "low": lows,
        "close": closes, "volume": vols,
    })


def _ok_spread():
    return {"tradeable": True, "reason": None,
            "spread": 0.02, "spread_pct": 0.01, "spread_atr_ratio": 0.04}


def _bad_spread():
    return {"tradeable": False, "reason": "spread_pct 0.9950% > max 0.15%",
            "spread": 0.10, "spread_pct": 0.995, "spread_atr_ratio": 0.50}


def _beat():
    return {"beat": True, "ticker": "AAPL", "eps_actual": 1.5, "eps_estimate": 1.3}


def _no_beat():
    return {"beat": False, "ticker": "AAPL"}


# ---------------------------------------------------------------------------
# 1. Full passing scenario — all filters satisfied
# ---------------------------------------------------------------------------
print("=== All filters pass → signal=True ===")
df_bull = _make_df(n=80, trend="bullish")
r = evaluate("AAPL", df_bull, _beat(), _ok_spread())
print(f"  signal={r['signal']}  direction={r['direction']}  "
      f"entry={r['entry_price']}  stop={r['stop_loss']}  confidence={r['confidence']}")
print(f"  filters_passed={r['filters_passed']}")
ok("signal=True", r["signal"])
ok("direction=long", r["direction"] == "long")
ok("entry_price > 0", r["entry_price"] is not None and r["entry_price"] > 0)
ok("stop_loss < entry_price", r["stop_loss"] < r["entry_price"])
ok("reason=None", r["reason"] is None)

# ---------------------------------------------------------------------------
# 2. Filter 1 blocked: spread not tradeable
# ---------------------------------------------------------------------------
print("\n=== Filter 1: spread fails → signal=False ===")
r2 = evaluate("AAPL", df_bull, _beat(), _bad_spread())
print(f"  signal={r2['signal']}  reason={r2['reason']}")
ok("signal=False on bad spread", not r2["signal"])
ok("reason mentions spread", r2["reason"]
   is not None and "spread" in r2["reason"])
ok("earnings_beat NOT in filters_passed (stopped early)",
   "earnings_beat" not in r2["filters_passed"])

# ---------------------------------------------------------------------------
# 3. Filter 2 blocked: no earnings beat
# ---------------------------------------------------------------------------
print("\n=== Filter 2: no beat → signal=False ===")
r3 = evaluate("AAPL", df_bull, _no_beat(), _ok_spread())
print(f"  signal={r3['signal']}  reason={r3['reason']}")
ok("signal=False on no beat", not r3["signal"])
ok("reason mentions earnings", "earnings" in r3["reason"])

# ---------------------------------------------------------------------------
# 4. Filter 3 blocked: price below VWAP
#    A bearish DataFrame will have close < VWAP (price dropped all session)
# ---------------------------------------------------------------------------
print("\n=== Filter 3: price below VWAP → signal=False ===")
df_bear = _make_df(n=80, trend="bearish")
r4 = evaluate("AAPL", df_bear, _beat(), _ok_spread())
print(f"  signal={r4['signal']}  reason={r4['reason']}")
ok("signal=False when below VWAP", not r4["signal"])
ok("reason mentions VWAP", r4["reason"] is not None and "VWAP" in r4["reason"])

# ---------------------------------------------------------------------------
# 5. Filter 6 blocked: RSI overbought
#    Force RSI high by making a very aggressive uptrend at the end
# ---------------------------------------------------------------------------
print("\n=== Filter 6: RSI overbought → signal=False ===")
# Build a bullish df then spike the last 20 bars hard upward
df_spike = _make_df(n=80, trend="bullish").copy()
# Add a strong spike to the last 30 bars to push RSI > 70
spike = np.linspace(0, 30, 30)
df_spike.loc[df_spike.index[-30:], "close"] = \
    df_spike["close"].iloc[-30:].values + spike
df_spike["high"] = df_spike["close"] + 0.3
df_spike["low"] = df_spike["close"] - 0.3
df_spike["open"] = df_spike["close"] - 0.1

r5 = evaluate("AAPL", df_spike, _beat(), _ok_spread())
print(f"  signal={r5['signal']}  reason={r5['reason']}")
# RSI will be very high here — overbought
ok("signal=False or RSI filter engaged",
   not r5["signal"] or r5.get("reason") is not None)

# ---------------------------------------------------------------------------
# 6. Error: too few rows
# ---------------------------------------------------------------------------
print("\n=== Too few rows (expect ValueError) ===")
try:
    evaluate("AAPL", _make_df(n=40), _beat(), _ok_spread())
    print(f"  {FAIL} — no error raised")
    errors += 1
except ValueError as e:
    print(f"  {PASS}: {e}")

# ---------------------------------------------------------------------------
# 7. Error: missing columns
# ---------------------------------------------------------------------------
print("\n=== Missing column (expect ValueError) ===")
try:
    bad_df = df_bull.drop(columns=["volume"])
    evaluate("AAPL", bad_df, _beat(), _ok_spread())
    print(f"  {FAIL} — no error raised")
    errors += 1
except ValueError as e:
    print(f"  {PASS}: {e}")

# ---------------------------------------------------------------------------
# 8. Output shape — all keys always present
# ---------------------------------------------------------------------------
print("\n=== Output shape — all keys present ===")
required_keys = {"epic", "strategy", "signal", "direction", "entry_price",
                 "stop_loss", "target", "risk_reward", "confidence",
                 "filters_passed", "filters_failed", "reason"}
ok("all keys present on True signal", required_keys.issubset(r.keys()))
ok("all keys present on False signal", required_keys.issubset(r3.keys()))
ok("strategy='beat_confirm' always",
   r["strategy"] == "beat_confirm" and r3["strategy"] == "beat_confirm")
ok("confidence is int", isinstance(r["confidence"], int))

# ---- Summary ----
print(f"\n{'=' * 55}")
print(f"Result: {'ALL PASSED' if errors == 0 else str(errors) + ' FAILED'}")
sys.exit(errors)
