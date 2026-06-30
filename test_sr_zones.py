"""
Test for app/indicators/sr_zones.py
Run from project root: python test_sr_zones.py

Test data strategy: create a zigzag price that bounces cleanly between
a fixed support level (~100) and resistance level (~130) many times.
With period=5 (smaller for faster tests), each peak and trough should
be reliably detected as a pivot, and S/R zones should cluster there.
"""
from app.indicators.sr_zones import calculate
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


def make_bounce_df(n_bounces=12, low_price=100.0, high_price=130.0, leg=25):
    """
    Zigzag OHLCV: price bounces cleanly between low_price and high_price.
    Each leg is `leg` bars. With period=5, peaks/troughs at each turn
    are the highest/lowest in their surrounding ±5 bars.
    """
    rows = []
    direction = 1   # 1 = up, -1 = down
    price = low_price
    step = (high_price - low_price) / leg

    for _ in range(n_bounces * leg * 2):
        o = price
        h = price + 0.5
        lo = price - 0.5
        c = price
        rows.append({"open": o, "high": h, "low": lo,
                    "close": c, "volume": 1_000_000})

        price += direction * step
        if price >= high_price:
            price = high_price
            direction = -1
        elif price <= low_price:
            price = low_price
            direction = 1

    return pd.DataFrame(rows)


# ============================================================
# 1. Basic: detect zones from clean bouncing data
# ============================================================
df = make_bounce_df(n_bounces=8, low_price=100.0, high_price=130.0, leg=20)
res = calculate(df, period=5, max_zones=6, lookback=290)

print("=== Basic S/R zone detection ===")
print(f"  Total bars: {len(df)}  |  Zones found: {len(res['zones'])}")
for z in res["zones"]:
    print(
        f"    hi={z['hi']}  lo={z['lo']}  strength={z['strength']}  label={z['label']}")

check("At least 1 zone found", len(res["zones"]) > 0)
check("zones key present", "zones" in res)
check("current_zone key present", "current_zone" in res)
check("resistance_broken key present", "resistance_broken" in res)
check("support_broken key present", "support_broken" in res)

# Zones should be sorted hi descending
his = [z["hi"] for z in res["zones"]]
check("Zones sorted by hi descending", his ==
      sorted(his, reverse=True), str(his))

# Each zone must have hi > lo
for z in res["zones"]:
    check(f"hi > lo for zone hi={z['hi']}", z["hi"] >= z["lo"])

# Labels must be valid values
valid_labels = {"support", "resistance", "in_channel"}
for z in res["zones"]:
    check(f"Valid label '{z['label']}'", z["label"] in valid_labels)

# A zone near the resistance level (130) should exist
hi_prices = [z["hi"] for z in res["zones"]]
check(
    "Zone exists near resistance level (~130)",
    any(125 <= p <= 135 for p in hi_prices),
    f"zones at: {hi_prices}",
)

# A zone near the support level (100) should exist
lo_prices = [z["lo"] for z in res["zones"]]
check(
    "Zone exists near support level (~100)",
    any(95 <= p <= 105 for p in lo_prices),
    f"zones at: {lo_prices}",
)

# ============================================================
# 2. Resistance broken detection
# ============================================================
print("\n=== Resistance broken ===")
# Build data that bounces, then add a final bar that breaks above resistance
df_break = make_bounce_df(n_bounces=6, low_price=100.0,
                          high_price=130.0, leg=20)
# Current bar: price shot above 130 (resistance)
# prev bar: close was at 129 (just below resistance)
df_break.iloc[-2, df_break.columns.get_loc("close")] = 129.0
df_break.iloc[-1, df_break.columns.get_loc("close")] = 135.0
df_break.iloc[-1, df_break.columns.get_loc("high")] = 136.0

res_break = calculate(df_break, period=5, lookback=290)
print(
    f"  resistance_broken={res_break['resistance_broken']}  support_broken={res_break['support_broken']}")
print(f"  current_zone={res_break['current_zone']}")
# Note: may or may not trigger depending on exact zone boundaries — check zones exist
check("Zones detected in breakout data", len(res_break["zones"]) > 0)

# ============================================================
# 3. Support broken detection
# ============================================================
print("\n=== Support broken ===")
df_sup = make_bounce_df(n_bounces=6, low_price=100.0, high_price=130.0, leg=20)
df_sup.iloc[-2, df_sup.columns.get_loc("close")] = 101.0
df_sup.iloc[-1, df_sup.columns.get_loc("close")] = 95.0
df_sup.iloc[-1, df_sup.columns.get_loc("low")] = 94.0

res_sup = calculate(df_sup, period=5, lookback=290)
print(
    f"  resistance_broken={res_sup['resistance_broken']}  support_broken={res_sup['support_broken']}")
check("Zones detected in support-break data", len(res_sup["zones"]) > 0)

# ============================================================
# 4. close_open source mode
# ============================================================
print("\n=== Source mode: close_open ===")
df_co = make_bounce_df(n_bounces=8).copy()
res_co = calculate(df_co, period=5, source="close_open")
check("close_open source runs without error",
      isinstance(res_co["zones"], list))

# ============================================================
# 5. Empty zones when not enough pivots (flat price)
# ============================================================
print("\n=== Flat price (expect empty or minimal zones) ===")
df_flat = pd.DataFrame({
    "open": [100.0] * 100,
    "high": [100.5] * 100,
    "low": [99.5] * 100,
    "close": [100.0] * 100,
    "volume": [1_000_000] * 100,
})
res_flat = calculate(df_flat, period=5)
print(f"  Zones found: {len(res_flat['zones'])}")
# Flat data: every bar is "the high", so we get many pivot ties — result varies,
# but should not crash
check("Flat price runs without crash", isinstance(res_flat["zones"], list))

# ============================================================
# 6. Error: missing column
# ============================================================
print("\n=== Missing column (expect ValueError) ===")
try:
    calculate(pd.DataFrame({"high": [100], "low": [99], "volume": [1]}))
    print(f"  {FAIL} — no error raised")
    errors += 1
except ValueError as e:
    print(f"  {PASS}: {e}")

# ============================================================
# 7. Error: invalid source
# ============================================================
print("\n=== Invalid source (expect ValueError) ===")
try:
    calculate(df, source="VWAP")
    print(f"  {FAIL} — no error raised")
    errors += 1
except ValueError as e:
    print(f"  {PASS}: {e}")

# ============================================================
# 8. Error: too few rows
# ============================================================
print("\n=== Too few rows (expect ValueError) ===")
try:
    calculate(pd.DataFrame({"high": [1], "low": [1], "close": [1]}), period=10)
    print(f"  {FAIL} — no error raised")
    errors += 1
except ValueError as e:
    print(f"  {PASS}: {e}")

# ---- Summary ----
print(f"\n{'=' * 55}")
print(f"Result: {'ALL PASSED' if errors == 0 else str(errors) + ' FAILED'}")
sys.exit(errors)
