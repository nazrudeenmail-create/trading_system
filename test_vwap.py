"""Test for app/indicators/vwap.py — run from project root: python test_vwap.py

Manual VWAP formula verification:
  tp = (high + low + close) / 3
  vwap = sum(tp * vol) / sum(vol)
  variance = sum(tp² * vol) / sum(vol) - vwap²
  std_dev  = sqrt(variance)
"""
import datetime
from app.indicators.vwap import calculate
import numpy as np
import pandas as pd
import sys
import math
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


def make_df(rows):
    """rows = list of (high, low, close, volume)"""
    return pd.DataFrame(rows, columns=["high", "low", "close", "volume"])


# ============================================================
# 1. VWAP calculation — manual verification
#
#  Bar | high  low  close  vol  tp=(h+l+c)/3  tp*vol    tp²*vol
#  0   |  11   9    10    100  10.000         1000      10000
#  1   |  13   11   12    200  12.000         2400      28800
#  2   |  12   10   11    150  11.000         1650      18150
#
#  cumsum(tp*vol) at bar 2  = 5050
#  cumsum(vol)    at bar 2  = 450
#  vwap = 5050/450 = 11.2222...
#
#  cumsum(tp²*vol) at bar 2 = 56950
#  E[tp²] = 56950/450 = 126.5556
#  variance = 126.5556 - 11.2222²  = 126.5556 - 125.9383 = 0.6173
#  std_dev  = sqrt(0.6173) ≈ 0.7857
# ============================================================
print("=== VWAP formula verification ===")
rows_3 = [
    (11, 9, 10, 100),
    (13, 11, 12, 200),
    (12, 10, 11, 150),
]
df3 = make_df(rows_3)
res = calculate(df3, band_multipliers=[1.0], anchor="cumulative")
print(f"  vwap={res['vwap']}  std_dev={res['std_dev']}")

expected_vwap = 5050 / 450
expected_var = 56950 / 450 - expected_vwap ** 2
expected_std = math.sqrt(expected_var)
print(f"  expected_vwap={expected_vwap:.6f}  expected_std={expected_std:.6f}")
check("vwap matches manual calc", abs(
    res["vwap"] - expected_vwap) < 1e-4, f"got {res['vwap']}")
check("std_dev matches manual calc", abs(
    res["std_dev"] - expected_std) < 1e-4, f"got {res['std_dev']}")

# ============================================================
# 2. Bands — upper/lower at 1, 2, 3 std devs
# ============================================================
print("\n=== Bands ===")
res2 = calculate(df3, band_multipliers=[1.0, 2.0, 3.0], anchor="cumulative")
vwap_v = res2["vwap"]
std_v = res2["std_dev"]
for band in res2["bands"]:
    m = band["multiplier"]
    exp_upper = round(vwap_v + std_v * m, 6)
    exp_lower = round(vwap_v - std_v * m, 6)
    print(f"  ×{m}: upper={band['upper']}  lower={band['lower']}")
    check(f"upper ×{m} correct", abs(band["upper"] - exp_upper) < 1e-5)
    check(f"lower ×{m} correct", abs(band["lower"] - exp_lower) < 1e-5)

# ============================================================
# 3. Price position
# ============================================================
print("\n=== Price position ===")
# Price well above VWAP (~11.22): close=20
rows_above = [(11, 9, 20, 100), (13, 11, 20, 200), (12, 10, 20, 150)]
res_above = calculate(make_df(rows_above), anchor="cumulative")
print(f"  close=20, vwap={res_above['vwap']} → {res_above['price_position']}")
check("price_position=above when close > vwap",
      res_above["price_position"] == "above")

# Price below VWAP: close=5
rows_below = [(11, 9, 5, 100), (13, 11, 5, 200), (12, 10, 5, 150)]
res_below = calculate(make_df(rows_below), anchor="cumulative")
print(f"  close=5, vwap={res_below['vwap']} → {res_below['price_position']}")
check("price_position=below when close < vwap",
      res_below["price_position"] == "below")

# ============================================================
# 4. distance_pct sign and magnitude
# ============================================================
print("\n=== distance_pct ===")
check("distance_pct > 0 when above VWAP", res_above["distance_pct"] > 0)
check("distance_pct < 0 when below VWAP", res_below["distance_pct"] < 0)

# ============================================================
# 5. Session reset — two days of data with DatetimeIndex
#    Day 1 (3 bars): VWAP from day 1 data
#    Day 2 (3 bars): VWAP should reset and use only day 2 data
# ============================================================
print("\n=== Session reset (DatetimeIndex) ===")
# Day 1: tp=10, 12, 11 → same as above, vwap=11.222
# Day 2: tp=20, 20, 20 with equal volumes → vwap should be 20.0
day1_rows = [(11, 9, 10, 100), (13, 11, 12, 200), (12, 10, 11, 150)]
day2_rows = [(21, 19, 20, 100), (21, 19, 20, 200), (21, 19, 20, 150)]

day1_dt = pd.date_range("2025-01-02 09:30", periods=3, freq="5min")
day2_dt = pd.date_range("2025-01-03 09:30", periods=3, freq="5min")

df_session = pd.DataFrame(
    day1_rows + day2_rows,
    index=pd.DatetimeIndex(list(day1_dt) + list(day2_dt)),
    columns=["high", "low", "close", "volume"],
)

res_session = calculate(df_session, band_multipliers=[1.0], anchor="session")
print(f"  Day 2 vwap={res_session['vwap']} (expected=20.0 after reset)")
check("VWAP resets at new day → = 20.0", abs(
    res_session["vwap"] - 20.0) < 1e-4, f"got {res_session['vwap']}")

# Verify day 1 VWAP was 11.222 (slice to day 1 only)
res_day1 = calculate(df_session.iloc[:3],
                     band_multipliers=[], anchor="cumulative")
print(f"  Day 1 VWAP (3 bars) = {res_day1['vwap']} (expected≈11.222)")
check("Day 1 VWAP ≈ 11.222", abs(res_day1["vwap"] - 5050 / 450) < 1e-4)

# ============================================================
# 6. Fallback to cumulative when no timestamps (anchor="session")
# ============================================================
print("\n=== Fallback: session mode without timestamps ===")
res_fallback = calculate(df3, band_multipliers=[], anchor="session")
res_cumul = calculate(df3, band_multipliers=[], anchor="cumulative")
print(
    f"  fallback vwap={res_fallback['vwap']}  cumulative vwap={res_cumul['vwap']}")
check("session w/o timestamps == cumulative",
      res_fallback["vwap"] == res_cumul["vwap"])

# ============================================================
# 7. Custom band multipliers
# ============================================================
print("\n=== Custom band multipliers ===")
res_custom = calculate(df3, band_multipliers=[
                       0.5, 1.5, 4.0], anchor="cumulative")
mults = [b["multiplier"] for b in res_custom["bands"]]
check("Custom multipliers [0.5, 1.5, 4.0] returned",
      mults == [0.5, 1.5, 4.0], str(mults))
check("Empty band_multipliers returns empty list", calculate(
    df3, band_multipliers=[], anchor="cumulative")["bands"] == [])

# ============================================================
# 8. Single-bar VWAP (edge: std_dev should be 0)
#    (need ≥2 rows, so use 2 bars with same tp)
# ============================================================
print("\n=== Uniform price — std_dev should be 0 ===")
rows_flat = [(11, 9, 10, 100), (11, 9, 10, 200)]
df_flat = make_df(rows_flat)
res_flat = calculate(df_flat, band_multipliers=[1.0], anchor="cumulative")
print(f"  vwap={res_flat['vwap']}  std_dev={res_flat['std_dev']}")
check("vwap == tp=10.0 on uniform price", abs(res_flat["vwap"] - 10.0) < 1e-6)
check("std_dev == 0 on uniform price",
      res_flat["std_dev"] == 0.0, f"got {res_flat['std_dev']}")

# ============================================================
# 9. Errors
# ============================================================
print("\n=== Missing column (expect ValueError) ===")
try:
    calculate(pd.DataFrame({"high": [1], "low": [0], "close": [1]}))
    print(f"  {FAIL} — no error raised")
    errors += 1
except ValueError as e:
    print(f"  {PASS}: {e}")

print("\n=== Invalid anchor (expect ValueError) ===")
try:
    calculate(df3, anchor="Daily")
    print(f"  {FAIL} — no error raised")
    errors += 1
except ValueError as e:
    print(f"  {PASS}: {e}")

print("\n=== Too few rows (expect ValueError) ===")
try:
    calculate(make_df([(11, 9, 10, 100)]))
    print(f"  {FAIL} — no error raised")
    errors += 1
except ValueError as e:
    print(f"  {PASS}: {e}")

# ---- Summary ----
print(f"\n{'=' * 55}")
print(f"Result: {'ALL PASSED' if errors == 0 else str(errors) + ' FAILED'}")
sys.exit(errors)
