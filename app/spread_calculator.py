"""
Spread Calculator
=================
Fetches live bid/ask from Capital.com for an epic and determines whether
the current spread is acceptable to enter a trade.

Used as a hard gate by both Phase 4 strategies:
  - Beat & Confirm  — must pass before generating a watchlist candidate
  - CISD Confirm    — must pass before confirming an entry signal

Thresholds:
  When a per-epic spread baseline is available (>= 10 samples from the last
  2 trading days via app.spread_baseline), the gate uses adaptive thresholds:

      eff_max_spread_pct       = max(p75_spread_pct,   median_spread_pct   * 1.5)
      eff_max_spread_atr_ratio = max(p75_atr_ratio,    median_atr_ratio    * 1.5)

  This allows stocks that normally trade at wide CFD spreads (e.g. 0.25%) to
  pass, while still rejecting abnormal blowouts (news spikes, thin pre-market).

  When no baseline exists yet (new symbol, first few minutes of market open),
  the gate falls back to the global defaults:
    max_spread_pct       = 0.15%   (15 basis points of mid-price)
    max_spread_atr_ratio = 0.20    (spread < 20% of one ATR bar range)

This module makes ONE API call (get_market) and returns immediately.
The caller is responsible for passing an already-authenticated CapitalClient.
"""

from app.clients.capital_client import CapitalClient


def check(
    epic: str,
    atr: float,
    client: CapitalClient,
    baseline: dict | None = None,
    max_spread_pct: float = 0.15,
    max_spread_atr_ratio: float = 0.20,
) -> dict:
    """
    Check whether the current spread for an epic is acceptable to trade.

    Args:
        epic:                 Capital.com instrument code (e.g. "AAPL").
        atr:                  Current ATR value from atr.calculate() — must be > 0.
        client:               Authenticated CapitalClient instance.
        baseline:             Optional per-epic spread stats from spread_baseline.get_baseline().
                              When provided (>= MIN_SAMPLES), adaptive thresholds are used.
                              When None, falls back to max_spread_pct / max_spread_atr_ratio.
        max_spread_pct:       Fallback max spread as % of mid-price (default 0.15).
        max_spread_atr_ratio: Fallback max spread as fraction of ATR (default 0.20).

    Returns:
        {
            "epic":                     str,
            "bid":                      float | None,
            "offer":                    float | None,
            "spread":                   float | None,
            "spread_pct":               float | None,   # e.g. 0.03 = 0.03%
            "spread_atr_ratio":         float | None,   # e.g. 0.08 = 8% of ATR
            "adaptive":                 bool,           # True when baseline was used
            "eff_max_spread_pct":       float,          # threshold actually applied
            "eff_max_spread_atr_ratio": float,          # threshold actually applied
            "tradeable":                bool,
            "reason":                   str | None,     # None when tradeable=True
        }

    Raises:
        ValueError: if atr <= 0.
    """
    if atr <= 0:
        raise ValueError(f"ATR must be positive, got {atr}")

    market = client.get_market(epic)
    snapshot = market.get("snapshot", {})

    bid = snapshot.get("bid")
    offer = snapshot.get("offer")

    if bid is None or offer is None:
        return {
            "epic": epic,
            "bid": None,
            "offer": None,
            "spread": None,
            "spread_pct": None,
            "spread_atr_ratio": None,
            "tradeable": False,
            "reason": "bid/offer unavailable from Capital.com snapshot",
        }

    bid = float(bid)
    offer = float(offer)

    if offer < bid:
        return {
            "epic": epic,
            "bid": bid,
            "offer": offer,
            "spread": None,
            "spread_pct": None,
            "spread_atr_ratio": None,
            "tradeable": False,
            "reason": f"offer ({offer}) < bid ({bid}) — invalid quote",
        }

    spread = round(offer - bid, 6)
    mid_price = (bid + offer) / 2

    spread_pct = round(spread / mid_price * 100, 6) if mid_price > 0 else None
    spread_atr_ratio = round(spread / atr, 6)

    # ------------------------------------------------------------------ #
    # Adaptive thresholds                                                  #
    # ------------------------------------------------------------------ #
    if baseline is not None:
        # Use per-epic distribution: pass if current <= p75 OR <= median*1.5
        # (take the more permissive of the two so normal-but-wide stocks aren't
        # permanently blocked, but genuine blowouts are still caught).
        eff_max_pct = max(baseline["p75_pct"], baseline["median_pct"] * 1.5)
        eff_max_ratio = max(baseline["p75_atr_ratio"],
                            baseline["median_atr_ratio"] * 1.5)
        adaptive = True
    else:
        eff_max_pct = max_spread_pct
        eff_max_ratio = max_spread_atr_ratio
        adaptive = False

    reasons = []
    if spread_pct is not None and spread_pct > eff_max_pct:
        reasons.append(
            f"spread_pct {spread_pct:.4f}% > "
            f"{'adaptive' if adaptive else 'max'} {eff_max_pct:.4f}%"
        )
    if spread_atr_ratio > eff_max_ratio:
        reasons.append(
            f"spread/ATR {spread_atr_ratio:.4f} > "
            f"{'adaptive' if adaptive else 'max'} {eff_max_ratio:.4f}"
        )

    tradeable = len(reasons) == 0

    return {
        "epic": epic,
        "bid": bid,
        "offer": offer,
        "spread": spread,
        "spread_pct": spread_pct,
        "spread_atr_ratio": spread_atr_ratio,
        "adaptive": adaptive,
        "eff_max_spread_pct": round(eff_max_pct, 6),
        "eff_max_spread_atr_ratio": round(eff_max_ratio, 6),
        "tradeable": tradeable,
        "reason": "; ".join(reasons) if reasons else None,
    }
