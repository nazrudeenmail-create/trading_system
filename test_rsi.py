"""Test for app/indicators/rsi.py — run from project root: python test_rsi.py"""
import math
from app.indicators.rsi import calculate
import pandas as pd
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


# ---- 1. Overbought — steady strong uptrend ----
closes_up = [100 + i * 0.5 for i in range(150)]     # relentless grind up
df_up = pd.DataFrame({"close": closes_up})
res = calculate(df_up)
print("=== Overbought (strong uptrend) ===")
print(f"  RSI={res['value']}  signal={res['signal']}")
check("RSI > 70", res["value"] > 70, f"got {res['value']}")
check("signal == overbought", res["signal"] == "overbought")

# ---- 2. Oversold — steady strong downtrend ----
closes_dn = [200 - i * 0.5 for i in range(150)]     # relentless grind down
df_dn = pd.DataFrame({"close": closes_dn})
res2 = calculate(df_dn)
print("\n=== Oversold (strong downtrend) ===")
print(f"  RSI={res2['value']}  signal={res2['signal']}")
check("RSI < 30", res2["value"] < 30, f"got {res2['value']}")
check("signal == oversold", res2["signal"] == "oversold")

# ---- 3. Neutral — oscillating around a mean ----
closes_flat = [150 + math.sin(i * 0.3) * 3 for i in range(150)]
df_flat = pd.DataFrame({"close": closes_flat})
res3 = calculate(df_flat)
print("\n=== Neutral (oscillating) ===")
print(f"  RSI={res3['value']}  signal={res3['signal']}")
check("30 < RSI < 70", 30 < res3["value"] < 70, f"got {res3['value']}")
check("signal == neutral", res3["signal"] == "neutral")

# ---- 4. Optional MA of RSI ----
res4 = calculate(df_flat, length=14, ma_length=14)
print("\n=== RSI with smoothing MA (ma_length=14) ===")
print(f"  RSI={res4['value']}  ma={res4['ma']}")
check("ma is a float", isinstance(res4["ma"], float))
check("ma is in 0-100 range", 0 <= res4["ma"] <= 100, f"got {res4['ma']}")

# ---- 5. ma=None when ma_length not provided ----
check("ma is None by default", res3["ma"] is None)

# ---- 6. All-gains edge case → RSI should be 100 ----
closes_allgain = [100.0] + [100.0 + (i + 1) * 1.0 for i in range(50)]
df_allgain = pd.DataFrame({"close": closes_allgain})
res5 = calculate(df_allgain, length=14)
print("\n=== All-gains edge case ===")
print(f"  RSI={res5['value']}")
check("RSI == 100.0 when no losses",
      res5["value"] == 100.0, f"got {res5['value']}")

# ---- 7. Missing 'close' column → ValueError ----
print("\n=== Missing column (expect ValueError) ===")
try:
    calculate(pd.DataFrame({"Close": [100, 101, 102]}))
    print(f"  {FAIL} — no error raised")
    errors += 1
except ValueError as e:
    print(f"  {PASS}: {e}")

# ---- 8. Too few rows → ValueError ----
print("\n=== Too few rows (expect ValueError) ===")
try:
    calculate(pd.DataFrame({"close": [100, 101]}), length=14)
    print(f"  {FAIL} — no error raised")
    errors += 1
except ValueError as e:
    print(f"  {PASS}: {e}")

# ---- Summary ----
print(f"\n{'=' * 50}")
print(f"Result: {'ALL PASSED' if errors == 0 else str(errors) + ' FAILED'}")
sys.exit(errors)
