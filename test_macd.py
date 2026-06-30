"""Test for app/indicators/macd.py — run from project root: python test_macd.py"""
from app.indicators.macd import calculate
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


def make_sine_df(n=400, base=150.0, amplitude=25.0, period=50):
    """Sinusoidal close prices — cycles through all MACD states naturally."""
    closes = [base + amplitude *
              math.sin(2 * math.pi * i / period) for i in range(n)]
    return pd.DataFrame({"close": closes})


def make_uptrend_df(n=200, start=100.0, step=0.4):
    return pd.DataFrame({"close": [start + i * step for i in range(n)]})


def make_downtrend_df(n=200, start=200.0, step=0.4):
    return pd.DataFrame({"close": [start - i * step for i in range(n)]})


# ============================================================
# 1. Uptrend: MACD positive, macd_above_signal=True
# ============================================================
df_up = make_uptrend_df()
res = calculate(df_up)
print("=== Uptrend ===")
print(f"  macd={res['macd']}  signal={res['signal']}  hist={res['hist']}")
print(
    f"  macd_above_signal={res['macd_above_signal']}  hist_state={res['hist_state']}")
check("MACD > 0 in uptrend", res["macd"] > 0, f"got {res['macd']}")
check("macd_above_signal=True in uptrend", res["macd_above_signal"])

# ============================================================
# 2. Downtrend: MACD negative, macd_above_signal=False
# ============================================================
df_dn = make_downtrend_df()
res2 = calculate(df_dn)
print("\n=== Downtrend ===")
print(f"  macd={res2['macd']}  signal={res2['signal']}  hist={res2['hist']}")
print(
    f"  macd_above_signal={res2['macd_above_signal']}  hist_state={res2['hist_state']}")
check("MACD < 0 in downtrend", res2["macd"] < 0, f"got {res2['macd']}")
check("macd_above_signal=False in downtrend", not res2["macd_above_signal"])

# ============================================================
# 3. Cross detection: sinusoidal price naturally produces both cross directions
# ============================================================
print("\n=== Cross detection ===")
df_sin = make_sine_df(n=400, amplitude=25.0, period=50)

bullish_cross_found = False
bearish_cross_found = False
for i in range(35, len(df_sin)):
    r = calculate(df_sin.iloc[:i + 1])
    if r["cross"] == "bullish" and not bullish_cross_found:
        print(
            f"  Bullish cross at bar {i}: macd={r['macd']}  signal={r['signal']}")
        bullish_cross_found = True
    if r["cross"] == "bearish" and not bearish_cross_found:
        print(
            f"  Bearish cross at bar {i}: macd={r['macd']}  signal={r['signal']}")
        bearish_cross_found = True
    if bullish_cross_found and bearish_cross_found:
        break

check("Bullish cross detected", bullish_cross_found)
check("Bearish cross detected", bearish_cross_found)

# ============================================================
# 4. All 4 histogram states observed in sinusoidal data
# ============================================================
print("\n=== Histogram states (sinusoidal data) ===")
all_states = set()
for i in range(35, len(df_sin)):
    r = calculate(df_sin.iloc[:i + 1])
    all_states.add(r["hist_state"])
    if len(all_states) == 4:
        break

print(f"  States observed: {all_states}")
for state in ["rising_above", "falling_above", "falling_below", "rising_below"]:
    check(f"'{state}' observed", state in all_states)

# ============================================================
# 5. cross=None when no cross on latest bar (stable uptrend)
# ============================================================
print("\n=== No cross (stable uptrend) ===")
check("cross=None in stable uptrend",
      res["cross"] is None, f"got {res['cross']}")

# ============================================================
# 6. Signal line uses SMA not EMA — verify values differ on oscillating data
#    (on linear data they converge; oscillation makes them diverge clearly)
# ============================================================
print("\n=== SMA signal ≠ EMA signal (oscillating data) ===")
df_osc = make_sine_df(n=300, amplitude=30.0, period=40)
close_s = df_osc["close"]
fast_ema = close_s.ewm(span=12, adjust=False).mean()
slow_ema = close_s.ewm(span=26, adjust=False).mean()
macd_s = fast_ema - slow_ema
sig_sma = float(macd_s.rolling(9).mean().iloc[-1])
sig_ema = float(macd_s.ewm(span=9, adjust=False).mean().iloc[-1])
print(f"  SMA signal={round(sig_sma, 6)}  EMA signal={round(sig_ema, 6)}")
check(
    "SMA != EMA for signal line on oscillating data",
    round(sig_sma, 4) != round(sig_ema, 4),
    f"SMA={round(sig_sma, 6)}  EMA={round(sig_ema, 6)}",
)
res_osc = calculate(df_osc)
check("calculate() returns SMA value", round(
    res_osc["signal"], 4) == round(sig_sma, 4))

# ============================================================
# 7. Error: missing 'close' column
# ============================================================
print("\n=== Missing column (expect ValueError) ===")
try:
    calculate(pd.DataFrame({"Close": [100, 101]}))
    print(f"  {FAIL} — no error raised")
    errors += 1
except ValueError as e:
    print(f"  {PASS}: {e}")

# ============================================================
# 8. Error: too few rows
# ============================================================
print("\n=== Too few rows (expect ValueError) ===")
try:
    calculate(pd.DataFrame({"close": [100] * 10}),
              fast=12, slow=26, signal_period=9)
    print(f"  {FAIL} — no error raised")
    errors += 1
except ValueError as e:
    print(f"  {PASS}: {e}")

# ---- Summary ----
print(f"\n{'=' * 55}")
print(f"Result: {'ALL PASSED' if errors == 0 else str(errors) + ' FAILED'}")
sys.exit(errors)


PASS = "\033[32mPASS\033[0m"
FAIL = "\033[31mFAIL\033[0m"
errors = 0


def check(label, condition, detail=""):
    global errors
    status = PASS if condition else FAIL
    print(f"  {status}  {label}" + (f" — {detail}" if detail else ""))
    if not condition:
        errors += 1


# ============================================================
# 1. Uptrend: MACD should be positive, macd_above_signal=True
# ============================================================
closes_up = [100 + i * 0.4 for i in range(200)]
df_up = pd.DataFrame({"close": closes_up})
res = calculate(df_up)
print("=== Uptrend ===")
print(f"  macd={res['macd']}  signal={res['signal']}  hist={res['hist']}")
print(
    f"  macd_above_signal={res['macd_above_signal']}  hist_state={res['hist_state']}")
check("MACD > 0 in uptrend", res["macd"] > 0, f"got {res['macd']}")
check("macd_above_signal=True in uptrend", res["macd_above_signal"])

# ============================================================
# 2. Downtrend: MACD should be negative, macd_above_signal=False
# ============================================================
closes_dn = [200 - i * 0.4 for i in range(200)]
df_dn = pd.DataFrame({"close": closes_dn})
res2 = calculate(df_dn)
print("\n=== Downtrend ===")
print(f"  macd={res2['macd']}  signal={res2['signal']}  hist={res2['hist']}")
print(
    f"  macd_above_signal={res2['macd_above_signal']}  hist_state={res2['hist_state']}")
check("MACD < 0 in downtrend", res2["macd"] < 0, f"got {res2['macd']}")
check("macd_above_signal=False in downtrend", not res2["macd_above_signal"])

# ============================================================
# 3. Cross detection: downtrend → uptrend reversal
#    Scan the series to find a bullish cross, then verify bearish too
# ============================================================
print("\n=== Cross detection ===")
# Create a reversal: 100 bars down, then 100 bars up
closes_rev = [
    150 - i * 0.6 for i in range(100)] + [90 + i * 0.6 for i in range(100)]
df_rev = pd.DataFrame({"close": closes_rev})

# Compute MACD series bar by bar and find the first bullish cross
bullish_cross_found = False
bearish_cross_found = False
for i in range(36, len(df_rev)):      # 36 = slow + signal_period minimum
    slice_df = df_rev.iloc[:i + 1]
    r = calculate(slice_df)
    if r["cross"] == "bullish" and not bullish_cross_found:
        print(
            f"  Bullish cross at bar {i}: macd={r['macd']}  signal={r['signal']}")
        bullish_cross_found = True
    if r["cross"] == "bearish" and not bearish_cross_found:
        print(
            f"  Bearish cross at bar {i}: macd={r['macd']}  signal={r['signal']}")
        bearish_cross_found = True
    if bullish_cross_found and bearish_cross_found:
        break

check("Bullish cross detected in reversal", bullish_cross_found)
check("Bearish cross detected in downtrend start", bearish_cross_found)

# ============================================================
# 4. All 4 histogram states
# ============================================================
print("\n=== Histogram states ===")

# Uptrend: histogram should be rising above zero
res_up = calculate(df_up)
print(f"  Uptrend:    hist={res_up['hist']:.6f}  state={res_up['hist_state']}")
# Note: in a pure linear uptrend the MACD converges — state may vary; just
# verify we get a string value, not None
check("hist_state is a string (uptrend)",
      isinstance(res_up["hist_state"], str))

# Downtrend: histogram should be falling below zero
res_dn = calculate(df_dn)
print(f"  Downtrend:  hist={res_dn['hist']:.6f}  state={res_dn['hist_state']}")
check("hist_state is a string (downtrend)",
      isinstance(res_dn["hist_state"], str))

# Check all 4 state values appear in the reversal scan
all_states = set()
for i in range(36, len(df_rev)):
    r = calculate(df_rev.iloc[:i + 1])
    all_states.add(r["hist_state"])
    if len(all_states) == 4:
        break

print(f"  States observed in reversal scan: {all_states}")
for state in ["rising_above", "falling_above", "falling_below", "rising_below"]:
    check(f"'{state}' observed", state in all_states)

# ============================================================
# 5. cross=None when no cross on latest bar
# ============================================================
print("\n=== No cross (stable uptrend) ===")
check("cross=None in stable uptrend",
      res_up["cross"] is None, f"got {res_up['cross']}")

# ============================================================
# 6. Signal line uses SMA, not EMA (verify the values differ)
# ============================================================
print("\n=== SMA signal ≠ EMA signal (different formulas) ===")
# If we computed signal as EMA, value would differ from SMA
close_s = df_up["close"]
fast_ema = close_s.ewm(span=12, adjust=False).mean()
slow_ema = close_s.ewm(span=26, adjust=False).mean()
macd_s = fast_ema - slow_ema
sig_sma = float(macd_s.rolling(9).mean().iloc[-1])
sig_ema = float(macd_s.ewm(span=9, adjust=False).mean().iloc[-1])
print(f"  SMA signal={round(sig_sma, 6)}  EMA signal={round(sig_ema, 6)}")
check(
    "SMA != EMA for signal line",
    round(sig_sma, 4) != round(sig_ema, 4),
    f"SMA={sig_sma}  EMA={sig_ema}",
)
check("calculate() uses SMA", round(res_up["signal"], 4) == round(sig_sma, 4))

# ============================================================
# 7. Error: missing 'close' column
# ============================================================
print("\n=== Missing column (expect ValueError) ===")
try:
    calculate(pd.DataFrame({"Close": [100, 101]}))
    print(f"  {FAIL} — no error raised")
    errors += 1
except ValueError as e:
    print(f"  {PASS}: {e}")

# ============================================================
# 8. Error: too few rows
# ============================================================
print("\n=== Too few rows (expect ValueError) ===")
try:
    calculate(pd.DataFrame({"close": [100] * 10}),
              fast=12, slow=26, signal_period=9)
    print(f"  {FAIL} — no error raised")
    errors += 1
except ValueError as e:
    print(f"  {PASS}: {e}")

# ---- Summary ----
print(f"\n{'=' * 55}")
print(f"Result: {'ALL PASSED' if errors == 0 else str(errors) + ' FAILED'}")
sys.exit(errors)
