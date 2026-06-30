"""Test for app/indicators/ema.py — run from project root: python test_ema.py"""
from app.indicators.ema import calculate
import pandas as pd
import math
import sys
sys.path.insert(0, ".")


PASS = "\033[32mPASS\033[0m"
FAIL = "\033[31mFAIL\033[0m"

errors = 0

# ---- 1. Bullish stack (steady uptrend: 100 → 349) ----
closes_bull = [100 + i for i in range(250)]
df_bull = pd.DataFrame({"close": closes_bull})
res = calculate(df_bull, periods=[20, 50, 100, 200])
print("=== Bullish stack ===")
print("  values:", res["values"])
print("  trend:", res["trend"])
print("  price_position:", res["price_position"])
ok1 = res["trend"] == "bullish" and res["price_position"] == "above_all"
print(f"  {PASS if ok1 else FAIL}")
if not ok1:
    errors += 1

# ---- 2. Bearish stack (downtrend: 350 → 101) ----
closes_bear = [350 - i for i in range(250)]
df_bear = pd.DataFrame({"close": closes_bear})
res2 = calculate(df_bear, periods=[20, 50, 100, 200])
print("\n=== Bearish stack ===")
print("  values:", res2["values"])
print("  trend:", res2["trend"])
print("  price_position:", res2["price_position"])
ok2 = res2["trend"] == "bearish" and res2["price_position"] == "below_all"
print(f"  {PASS if ok2 else FAIL}")
if not ok2:
    errors += 1

# ---- 3. Entry timing — 8/21 on 5-min data ----
closes_5min = [150 + math.sin(i * 0.1) * 2 for i in range(60)]
df_5min = pd.DataFrame({"close": closes_5min})
res3 = calculate(df_5min, periods=[8, 21])
print("\n=== 8/21 entry timing ===")
print("  values:", res3["values"])
print("  trend:", res3["trend"])
print("  price_position:", res3["price_position"])
ok3 = set(res3["values"].keys()) == {8, 21}
print(f"  {PASS if ok3 else FAIL}")
if not ok3:
    errors += 1

# ---- 4. Missing 'close' column → ValueError ----
print("\n=== Missing column (expect ValueError) ===")
try:
    calculate(pd.DataFrame({"Close": [100, 101, 102]}), periods=[
              20, 50, 100, 200])
    print(f"  {FAIL} — no error raised")
    errors += 1
except ValueError as e:
    print(f"  {PASS}: {e}")

# ---- 5. Too few rows → ValueError ----
print("\n=== Too few rows (expect ValueError) ===")
try:
    calculate(pd.DataFrame({"close": [100, 101]}), periods=[20, 50, 100, 200])
    print(f"  {FAIL} — no error raised")
    errors += 1
except ValueError as e:
    print(f"  {PASS}: {e}")

# ---- Summary ----
print(f"\n{'=' * 50}")
print(f"Result: {'ALL PASSED' if errors == 0 else str(errors) + ' FAILED'}")
sys.exit(errors)
