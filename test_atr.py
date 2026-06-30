"""Test for app/indicators/atr.py — run from project root: python test_atr.py"""
from app.indicators.atr import calculate
import pandas as pd
import math
import sys
sys.path.insert(0, ".")


PASS = "\033[32mPASS\033[0m"
FAIL = "\033[31mFAIL\033[0m"

errors = 0


def check(label, condition, detail=""):
    global errors
    status = PASS if condition else FAIL
    print(f"  {status}  {label}" + (f" — {detail}" if detail else ""))
    if not condition:
        errors += 1


def make_df(n=100, base=150.0, volatility=1.5):
    """Generate synthetic OHLCV data with controlled volatility."""
    closes = [base + math.sin(i * 0.2) * 5 for i in range(n)]
    rows = []
    for i, c in enumerate(closes):
        o = c + (0.3 if i % 2 == 0 else -0.3)
        h = max(o, c) + volatility * abs(math.sin(i * 0.7))
        lo = min(o, c) - volatility * abs(math.cos(i * 0.7))
        rows.append({"open": o, "high": h, "low": lo,
                    "close": c, "volume": 1_000_000})
    return pd.DataFrame(rows)


# ---- 1. Basic RMA ATR (default, matches Pine) ----
df = make_df(100, base=150.0, volatility=1.5)
res = calculate(df)
print("=== Default RMA ATR (length=14) ===")
print(f"  ATR={res['value']}  ATR%={res['atr_pct']}%")
check("ATR > 0", res["value"] > 0, f"got {res['value']}")
check("ATR in plausible range", 0 < res["value"] < 20, f"got {res['value']}")
check("atr_pct > 0", res["atr_pct"] > 0)
check("atr_pct < 30", res["atr_pct"] < 30, f"got {res['atr_pct']}")

# ---- 2. High volatility → larger ATR than low volatility ----
df_hi = make_df(100, volatility=5.0)
df_lo = make_df(100, volatility=0.1)
atr_hi = calculate(df_hi)["value"]
atr_lo = calculate(df_lo)["value"]
print("\n=== Volatility scaling ===")
print(f"  High-vol ATR={atr_hi}  Low-vol ATR={atr_lo}")
check("High-vol ATR > Low-vol ATR", atr_hi > atr_lo, f"{atr_hi} vs {atr_lo}")

# ---- 3. All smoothing modes return positive ATR ----
print("\n=== All smoothing modes ===")
for mode in ["RMA", "SMA", "EMA", "WMA"]:
    r = calculate(df, smoothing=mode)
    print(f"  {mode}: ATR={r['value']}  ATR%={r['atr_pct']}%")
    check(f"{mode} ATR > 0", r["value"] > 0)

# ---- 4. RMA and SMA give different values (not same formula) ----
r_rma = calculate(df, smoothing="RMA")["value"]
r_sma = calculate(df, smoothing="SMA")["value"]
check("RMA != SMA (different formulas)",
      r_rma != r_sma, f"RMA={r_rma} SMA={r_sma}")

# ---- 5. stop-loss sizing example (strategy usage) ----
atr_val = calculate(df)["value"]
entry = float(df["close"].iloc[-1])
stop = entry - 1.5 * atr_val
print(f"\n=== Stop-loss sizing example ===")
print(f"  Entry={entry:.4f}  ATR={atr_val}  Stop(1.5×ATR)={stop:.4f}")
check("Stop < entry", stop < entry)

# ---- 6. Missing column → ValueError ----
print("\n=== Missing column (expect ValueError) ===")
try:
    # missing 'low'
    calculate(pd.DataFrame({"close": [100, 101], "high": [102, 103]}))
    print(f"  {FAIL} — no error raised")
    errors += 1
except ValueError as e:
    print(f"  {PASS}: {e}")

# ---- 7. Invalid smoothing → ValueError ----
print("\n=== Invalid smoothing (expect ValueError) ===")
try:
    calculate(df, smoothing="VWMA")
    print(f"  {FAIL} — no error raised")
    errors += 1
except ValueError as e:
    print(f"  {PASS}: {e}")

# ---- 8. Too few rows → ValueError ----
print("\n=== Too few rows (expect ValueError) ===")
try:
    calculate(pd.DataFrame({"high": [1], "low": [1], "close": [1]}), length=14)
    print(f"  {FAIL} — no error raised")
    errors += 1
except ValueError as e:
    print(f"  {PASS}: {e}")

# ---- Summary ----
print(f"\n{'=' * 50}")
print(f"Result: {'ALL PASSED' if errors == 0 else str(errors) + ' FAILED'}")
sys.exit(errors)
