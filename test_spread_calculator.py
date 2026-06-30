"""Test for app/spread_calculator.py — run: python test_spread_calculator.py

Uses unittest.mock to avoid real Capital.com API calls.
"""
from app.spread_calculator import check
from unittest.mock import MagicMock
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


def make_client(bid, offer):
    client = MagicMock()
    client.get_market.return_value = {"snapshot": {"bid": bid, "offer": offer}}
    return client


# ============================================================
# 1. Normal tradeable quote
#    AAPL: bid=200.00  offer=200.02  atr=0.50
#    spread     = 0.02
#    spread_pct = 0.02/200.01*100 = 0.00999... % — well below 0.15%
#    spread/ATR = 0.02/0.50 = 0.04 — well below 0.20
# ============================================================
print("=== Tradeable quote ===")
r = check("AAPL", atr=0.50, client=make_client(200.00, 200.02))
print(f"  spread={r['spread']}  spread_pct={r['spread_pct']}  "
      f"spread_atr_ratio={r['spread_atr_ratio']}  tradeable={r['tradeable']}")
ok("tradeable=True on tight spread", r["tradeable"])
ok("reason=None when tradeable", r["reason"] is None)
ok("spread calculated correctly", abs(r["spread"] - 0.02) < 1e-9)
ok("spread_pct correct", abs(r["spread_pct"] - 0.02 / 200.01 * 100) < 1e-4)
ok("spread_atr_ratio = 0.04", abs(r["spread_atr_ratio"] - 0.04) < 1e-5)

# ============================================================
# 2. Spread too wide as % of price
#    bid=10.00  offer=10.10  spread=0.10 → spread_pct=0.999% > 0.15%
#    atr=2.0 → spread/atr=0.05 (OK)  — pct alone triggers fail
# ============================================================
print("\n=== Spread too wide (pct breach) ===")
r2 = check("SMALLCAP", atr=2.0, client=make_client(10.00, 10.10))
print(
    f"  spread_pct={r2['spread_pct']}  tradeable={r2['tradeable']}  reason={r2['reason']}")
ok("tradeable=False when spread_pct > max", not r2["tradeable"])
ok("reason mentions spread_pct", r2["reason"]
   is not None and "spread_pct" in r2["reason"])

# ============================================================
# 3. Spread too large relative to ATR
#    bid=100.00  offer=100.04  spread=0.04 → spread_pct=0.04% (OK)
#    atr=0.10 → spread/atr=0.40 > 0.20 — atr ratio alone triggers fail
# ============================================================
print("\n=== Spread too large vs ATR ===")
r3 = check("THINSTOCK", atr=0.10, client=make_client(100.00, 100.04))
print(
    f"  spread_atr_ratio={r3['spread_atr_ratio']}  tradeable={r3['tradeable']}  reason={r3['reason']}")
ok("tradeable=False when spread/ATR > max", not r3["tradeable"])
ok("reason mentions spread/ATR", r3["reason"]
   is not None and "spread/ATR" in r3["reason"])

# ============================================================
# 4. Both thresholds breached → reason contains both
# ============================================================
print("\n=== Both thresholds breached ===")
r4 = check("BADQUOTE", atr=0.05, client=make_client(10.00, 10.20))
print(f"  reason={r4['reason']}")
ok("tradeable=False", not r4["tradeable"])
ok("reason mentions both issues",
   r4["reason"] is not None and ";" in r4["reason"])

# ============================================================
# 5. Missing bid/offer from snapshot
# ============================================================
print("\n=== Missing bid/offer ===")
client_no_quote = MagicMock()
client_no_quote.get_market.return_value = {"snapshot": {}}
r5 = check("NODATA", atr=0.50, client=client_no_quote)
print(f"  tradeable={r5['tradeable']}  reason={r5['reason']}")
ok("tradeable=False when no quote", not r5["tradeable"])
ok("bid is None", r5["bid"] is None)
ok("spread is None", r5["spread"] is None)

# ============================================================
# 6. Invalid: offer < bid
# ============================================================
print("\n=== Invalid quote (offer < bid) ===")
r6 = check("BADMKT", atr=0.50, client=make_client(200.05, 200.00))
print(f"  tradeable={r6['tradeable']}  reason={r6['reason']}")
ok("tradeable=False when offer < bid", not r6["tradeable"])
ok("reason mentions invalid quote",
   r6["reason"] is not None and "invalid" in r6["reason"])

# ============================================================
# 7. Error: ATR <= 0
# ============================================================
print("\n=== ATR <= 0 (expect ValueError) ===")
try:
    check("AAPL", atr=0, client=make_client(200, 200.02))
    print(f"  {FAIL} — no error raised")
    errors += 1
except ValueError as e:
    print(f"  {PASS}: {e}")

# ============================================================
# 8. Custom thresholds
# ============================================================
print("\n=== Custom thresholds (stricter) ===")
# spread_pct=0.04% normally passes 0.15% threshold, but with max=0.03% it fails
r8 = check("AAPL", atr=0.50, client=make_client(200.00, 200.08),
           max_spread_pct=0.03, max_spread_atr_ratio=0.20)
print(f"  spread_pct={r8['spread_pct']}  tradeable={r8['tradeable']}")
ok("tradeable=False with stricter pct threshold", not r8["tradeable"])

# ---- Summary ----
print(f"\n{'=' * 55}")
print(f"Result: {'ALL PASSED' if errors == 0 else str(errors) + ' FAILED'}")
sys.exit(errors)
