"""Test for app/indicators/volume.py — run from project root: python test_volume.py"""
from app.indicators.volume import calculate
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


def make_df(volumes):
    """Build a minimal DataFrame with a volume column."""
    return pd.DataFrame({"volume": [float(v) for v in volumes]})


# ============================================================
# 1. Normal volume (rel_vol ≈ 1.0)
# ============================================================
vols_normal = [1_000_000] * 21  # all bars at 1M → rel_vol = 1.0
df_normal = make_df(vols_normal)
res = calculate(df_normal)
print("=== Normal volume (all bars equal) ===")
print(
    f"  current={res['current_volume']}  avg={res['avg_volume']}  rel_vol={res['rel_vol']}")
print(
    f"  signal={res['signal']}  is_spike={res['is_spike']}  expanding={res['expanding']}")
check("rel_vol == 1.0", res["rel_vol"] == 1.0, f"got {res['rel_vol']}")
check("signal == normal", res["signal"] == "normal")
check("is_spike == False", not res["is_spike"])

# ============================================================
# 2. High volume — latest bar is 2× prior average
#    20 bars at 1M (the baseline), then 1 spike bar at 2M
#    avg = mean(prior 20 bars) = 1M  →  rel_vol = 2M/1M = 2.0
# ============================================================
vols_high = [1_000_000] * 20 + [2_000_000]   # 21 bars: 20 baseline + 1 spike
df_high = make_df(vols_high)
res_h = calculate(df_high)
print("\n=== High volume (latest = 2× prior avg) ===")
print(
    f"  current={res_h['current_volume']}  avg={res_h['avg_volume']}  rel_vol={res_h['rel_vol']}")
print(
    f"  signal={res_h['signal']}  is_spike={res_h['is_spike']}  expanding={res_h['expanding']}")
check("rel_vol == 2.0", res_h["rel_vol"] == 2.0, f"got {res_h['rel_vol']}")
check("signal == high", res_h["signal"] == "high")
check("is_spike == True (>= 2.0 multiplier)", res_h["is_spike"])
check("expanding == True (2M > 1M prev)", res_h["expanding"])

# ============================================================
# 3. Low volume — latest bar is 0.3× prior average
#    20 bars at 1M (baseline), then 1 bar at 300K
#    avg = mean(prior 20 bars) = 1M  →  rel_vol = 300K/1M = 0.3
# ============================================================
vols_low = [1_000_000] * 20 + [300_000]   # 21 bars
df_low = make_df(vols_low)
res_l = calculate(df_low)
print("\n=== Low volume (latest = 0.3× prior avg) ===")
print(
    f"  current={res_l['current_volume']}  avg={res_l['avg_volume']}  rel_vol={res_l['rel_vol']}")
print(
    f"  signal={res_l['signal']}  is_spike={res_l['is_spike']}  expanding={res_l['expanding']}")
check("rel_vol == 0.3", res_l["rel_vol"] == 0.3, f"got {res_l['rel_vol']}")
check("signal == low", res_l["signal"] == "low")
check("is_spike == False", not res_l["is_spike"])
check("expanding == False (300K < 1M prev)", not res_l["expanding"])

# ============================================================
# 4. Custom thresholds
# ============================================================
vols_custom = [1_000_000] * 20 + [1_800_000]   # rel_vol ≈ 1.8
df_c = make_df(vols_custom)
# With default thresholds (high>=1.5): should be "high"
res_c1 = calculate(df_c)
check("rel_vol=1.8 → signal=high (default threshold)",
      res_c1["signal"] == "high")
# With custom high_threshold=2.0: should be "normal" (1.8 < 2.0)
res_c2 = calculate(df_c, high_threshold=2.0)
check("rel_vol=1.8 → signal=normal (threshold=2.0)",
      res_c2["signal"] == "normal")

# ============================================================
# 5. Spike detection at various multipliers
# ============================================================
print("\n=== Spike detection ===")
vols_spike = [1_000_000] * 20 + [3_000_000]   # 3× average
df_spike = make_df(vols_spike)
res_s = calculate(df_spike)
print(f"  rel_vol={res_s['rel_vol']}  is_spike={res_s['is_spike']}")
check("3× volume → is_spike=True (multiplier=2.0)", res_s["is_spike"])
# With tighter multiplier (4.0): not a spike
res_s2 = calculate(df_spike, spike_multiplier=4.0)
check("3× volume → is_spike=False (multiplier=4.0)", not res_s2["is_spike"])

# ============================================================
# 6. Expanding vs contracting
# ============================================================
print("\n=== Expanding / contracting ===")
vols_exp = [1_000_000] * 19 + [900_000, 1_100_000]   # prev=900K, latest=1.1M
res_exp = calculate(make_df(vols_exp))
check("expanding=True (1.1M > 900K)", res_exp["expanding"])

vols_con = [1_000_000] * 19 + [1_100_000, 900_000]   # prev=1.1M, latest=900K
res_con = calculate(make_df(vols_con))
check("expanding=False (900K < 1.1M)", not res_con["expanding"])

# ============================================================
# 7. avg_volume calculated correctly (SMA of prior `period` bars, NOT current)
#    10 bars at 500K + 10 bars at 1.5M + 1 spike bar at 3M = 21 total
#    avg = mean of prior 20 bars = (10×500K + 10×1.5M) / 20 = 1M
#    rel_vol = 3M / 1M = 3.0  →  is_spike=True
# ============================================================
print("\n=== avg_volume accuracy (excludes current bar) ===")
vols_mixed = [500_000] * 10 + [1_500_000] * 10 + [3_000_000]   # 21 bars
df_mixed = make_df(vols_mixed)
expected_avg = (10 * 500_000 + 10 * 1_500_000) / 20   # = 1_000_000
res_mixed = calculate(df_mixed)
print(f"  expected_avg={expected_avg:.2f}  got_avg={res_mixed['avg_volume']}")
print(f"  rel_vol={res_mixed['rel_vol']}  is_spike={res_mixed['is_spike']}")
check("avg_volume = 1M (excludes spike bar)", abs(
    res_mixed["avg_volume"] - expected_avg) < 1.0)
check("rel_vol = 3.0", res_mixed["rel_vol"]
      == 3.0, f"got {res_mixed['rel_vol']}")
check("is_spike=True (3× avg)", res_mixed["is_spike"])

# ============================================================
# 8. Error: missing 'volume' column
# ============================================================
print("\n=== Missing column (expect ValueError) ===")
try:
    calculate(pd.DataFrame({"close": [100] * 22}))
    print(f"  {FAIL} — no error raised")
    errors += 1
except ValueError as e:
    print(f"  {PASS}: {e}")

# ============================================================
# 9. Error: too few rows
# ============================================================
print("\n=== Too few rows (expect ValueError) ===")
try:
    calculate(make_df([1_000_000] * 5), period=20)
    print(f"  {FAIL} — no error raised")
    errors += 1
except ValueError as e:
    print(f"  {PASS}: {e}")

# ============================================================
# 10. Error: zero average volume
# ============================================================
print("\n=== Zero avg volume (expect ValueError) ===")
try:
    calculate(make_df([0] * 22), period=20)
    print(f"  {FAIL} — no error raised")
    errors += 1
except ValueError as e:
    print(f"  {PASS}: {e}")

# ---- Summary ----
print(f"\n{'=' * 50}")
print(f"Result: {'ALL PASSED' if errors == 0 else str(errors) + ' FAILED'}")
sys.exit(errors)
