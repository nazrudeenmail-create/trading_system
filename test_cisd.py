"""
Test for app/indicators/cisd.py — run from project root: python test_cisd.py

IMPORTANT: These tests verify algorithm correctness on hand-crafted data.
They do NOT replace the required manual validation against TradingView's
AlgoAlpha CISD indicator on real 5-min charts before Phase 4 wiring.

Test data is constructed with small period=3 (vs default 12) for faster
execution with fewer bars. The tolerance checks are manually verified below.
"""
from app.indicators.cisd import calculate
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


def make_df(bars):
    """
    Build OHLCV DataFrame from (open, close) pairs.
    high = max(o,c)+0.5, low = min(o,c)-0.5, volume=1M.
    """
    rows = []
    for o, c in bars:
        rows.append({
            "open": float(o),
            "high": max(o, c) + 0.5,
            "low": min(o, c) - 0.5,
            "close": float(c),
            "volume": 1_000_000,
        })
    return pd.DataFrame(rows)


# ============================================================
# 1. BEARISH CISD — hand-traced tolerance check
#
# Setup (period=3):
#   Bars 0-5:  context / noise
#   Bars 6-9:  BEARISH sequence before trigger
#              open_arr[6]=97→95, [7]=95→92, [8]=92→89, [9]=89→82
#   Bar 10:    BULLISH TRIGGER (prev=9 bearish ✓, current bullish ✓)
#              open=78, close=85  → bear_potentials = [(78, 10)]
#   Bars 11-12: price rises (fake up-move)
#              bar11: open=85, close=90
#              bar12: open=88, close=95  ← highest close in trigger→now range
#   Bar 13:    close=75 < trigger_open=78 → CISD confirmation attempt:
#              highest = max(close[10:14]) = max(85,90,95,75) = 95
#              backward scan from bar 9:
#                bar9:  82<89  bearish → top=89, scan=8
#                bar8:  89<92  bearish → top=92, scan=7
#                bar7:  92<95  bearish → top=95, scan=6
#                bar6:  95<97  bearish → top=97, scan=5
#                bar5:  99>98  bullish → break
#              top=97, denom=97-78=19
#              ratio=(95-78)/19=17/19=0.895 > 0.7 ✓  → BEARISH CISD FIRES
#              origin_level=78, origin_index=10
# ============================================================
print("=== BEARISH CISD ===")
bear_bars = [
    (100, 98), (98, 99), (99, 97), (97, 98),  # bars 0-3: context
    # bars 4-5: last is bullish (breaks backward scan)
    (98, 96), (96, 99),
    (97, 95), (95, 92), (92, 89), (89, 82),    # bars 6-9: bearish sequence
    # bars 10-13: trigger + up-move + confirmation
    (78, 85), (85, 90), (88, 95), (95, 75),
]
df_bear = make_df(bear_bars)
res_bear = calculate(df_bear, tolerence=0.7, len=3,
                     expiry_bars=100, liquidity_lookback=10)
print(
    f"  cisd_fired={res_bear['cisd_fired']}  direction={res_bear['direction']}")
print(
    f"  origin_level={res_bear['origin_level']}  origin_index={res_bear['origin_index']}")
print(f"  sweep={res_bear['sweep']}")
print(
    f"  swing_highs={res_bear['swing_highs']}  swing_lows={res_bear['swing_lows']}")

check("cisd_fired=True", res_bear["cisd_fired"])
check("direction=bearish", res_bear["direction"] == "bearish")
check("origin_level=78.0", res_bear["origin_level"]
      == 78.0, f"got {res_bear['origin_level']}")
check("origin_index=10", res_bear["origin_index"]
      == 10, f"got {res_bear['origin_index']}")
check("sweep=False (no liquidity swept)", not res_bear["sweep"])

# ============================================================
# 2. BULLISH CISD — hand-traced tolerance check
#
# Setup (period=3):
#   Bars 0-5:  context / noise
#   Bars 6-9:  BULLISH sequence before trigger
#              open_arr[6]=79→82, [7]=82→85, [8]=85→88, [9]=88→93
#   Bar 10:    BEARISH TRIGGER (prev=9 bullish ✓, current bearish ✓)
#              open=95, close=90  → bull_potentials = [(95, 10)]
#   Bars 11-12: price drops (fake down-move)
#              bar11: open=90, close=86
#              bar12: open=86, close=83  ← lowest close
#   Bar 13:    close=97 > trigger_open=95 → CISD confirmation attempt:
#              lowest = min(close[10:14]) = min(90,86,83,97) = 83
#              backward scan from bar 9:
#                bar9:  93>88  bullish → bottom=88, scan=8
#                bar8:  88>85  bullish → bottom=85, scan=7
#                bar7:  85>82  bullish → bottom=82, scan=6
#                bar6:  82>79  bullish → bottom=79, scan=5
#                bar5:  close < open → break
#              bottom=79, denom=95-79=16
#              ratio=(95-83)/16=12/16=0.75 > 0.7 ✓  → BULLISH CISD FIRES
#              origin_level=95, origin_index=10
# ============================================================
print("\n=== BULLISH CISD ===")
bull_bars = [
    (85, 83), (83, 84), (84, 82), (82, 83),   # bars 0-3: context
    # bars 4-5: last is bearish (breaks backward scan)
    (83, 81), (81, 80),
    (79, 82), (82, 85), (85, 88), (88, 93),    # bars 6-9: bullish sequence
    # bars 10-13: trigger + down-move + confirmation
    (95, 90), (90, 86), (86, 83), (83, 97),
]
df_bull = make_df(bull_bars)
res_bull = calculate(df_bull, tolerence=0.7, len=3,
                     expiry_bars=100, liquidity_lookback=10)
print(
    f"  cisd_fired={res_bull['cisd_fired']}  direction={res_bull['direction']}")
print(
    f"  origin_level={res_bull['origin_level']}  origin_index={res_bull['origin_index']}")
print(f"  sweep={res_bull['sweep']}")

check("cisd_fired=True", res_bull["cisd_fired"])
check("direction=bullish", res_bull["direction"] == "bullish")
check("origin_level=95.0", res_bull["origin_level"]
      == 95.0, f"got {res_bull['origin_level']}")
check("origin_index=10", res_bull["origin_index"]
      == 10, f"got {res_bull['origin_index']}")
check("sweep=False (no liquidity swept)", not res_bull["sweep"])

# ============================================================
# 3. No CISD when tolerance fails
#    Same setup but up-move only covers ~40% of the bearish range
#    (highest close barely above trigger_open → ratio < 0.7)
# ============================================================
print("\n=== No CISD when tolerance fails ===")
low_ratio_bars = [
    (100, 98), (98, 99), (99, 97), (97, 98),
    (98, 96), (96, 99),
    (97, 95), (95, 92), (92, 89), (89, 82),
    (78, 82), (81, 80), (80, 76),             # up-move only to 82 (very small)
    # highest=82, top=97, ratio=(82-78)/(97-78)=4/19=0.21 < 0.7 → no CISD
]
df_low = make_df(low_ratio_bars)
res_low = calculate(df_low, tolerence=0.7, len=3)
print(
    f"  cisd_fired={res_low['cisd_fired']}  direction={res_low['direction']}")
check("cisd_fired=False when ratio < tolerance", not res_low["cisd_fired"])

# ============================================================
# 4. Return structure completeness
# ============================================================
print("\n=== Return structure ===")
for key in ["cisd_fired", "direction", "origin_level", "origin_index", "sweep", "swing_highs", "swing_lows"]:
    check(f"Key '{key}' present (bearish)", key in res_bear)
    check(f"Key '{key}' present (bullish)", key in res_bull)

check("swing_highs is list", isinstance(res_bear["swing_highs"], list))
check("swing_lows is list", isinstance(res_bear["swing_lows"], list))

# ============================================================
# 5. No CISD on flat/neutral data
# ============================================================
print("\n=== Flat/neutral data (no CISD) ===")
flat_bars = [(100 + (i % 3) * 0.5, 100 + (i % 3) * 0.4) for i in range(30)]
df_flat = make_df(flat_bars)
res_flat = calculate(df_flat, len=3)
print(f"  cisd_fired={res_flat['cisd_fired']}")
check("No CISD on flat data", not res_flat["cisd_fired"])

# ============================================================
# 6. Error: missing columns
# ============================================================
print("\n=== Missing column (expect ValueError) ===")
try:
    calculate(pd.DataFrame({"open": [1], "high": [2], "close": [1]}))
    print(f"  {FAIL} — no error raised")
    errors += 1
except ValueError as e:
    print(f"  {PASS}: {e}")

# ============================================================
# 7. Error: too few rows
# ============================================================
print("\n=== Too few rows (expect ValueError) ===")
try:
    calculate(
        pd.DataFrame({"open": [1], "high": [2], "low": [0], "close": [1]}),
        len=12,
    )
    print(f"  {FAIL} — no error raised")
    errors += 1
except ValueError as e:
    print(f"  {PASS}: {e}")

# ============================================================
# 8. Stricter tolerance rejects the bullish CISD (ratio=0.75, tolerance=0.8)
# ============================================================
print("\n=== Tolerance=0.8 rejects ratio=0.75 CISD ===")
res_strict = calculate(df_bull, tolerence=0.8, len=3)
print(
    f"  cisd_fired={res_strict['cisd_fired']}  (ratio was 0.75, tolerance now 0.8)")
check("cisd_fired=False with stricter tolerance", not res_strict["cisd_fired"])

# ============================================================
# 9. Looser tolerance accepts (tolerance=0.74, ratio=0.75) ← edge case
# ============================================================
print("\n=== Tolerance=0.74 accepts ratio=0.75 CISD ===")
res_loose = calculate(df_bull, tolerence=0.74, len=3)
print(f"  cisd_fired={res_loose['cisd_fired']}")
check("cisd_fired=True with tolerance just below ratio",
      res_loose["cisd_fired"])

# ---- Summary ----
print(f"\n{'=' * 60}")
print(f"Result: {'ALL PASSED' if errors == 0 else str(errors) + ' FAILED'}")
print()
print("REMINDER: Manual TradingView validation still required before Phase 4.")
print("Compare cisd.py output bar-for-bar vs AlgoAlpha CISD on real 5-min charts.")
sys.exit(errors)
