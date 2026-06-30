"""
Strategy: CISD Confirm
======================
Evaluates whether a CISD (Change In State of Delivery) signal on the latest
bar is strong enough to act on as an intraday entry.

Role in the pipeline:
  This is the precise bar-level entry timer. It fires when:
    1. CISD fires on the latest bar (PRIMARY trigger — non-negotiable)
    2. Volume confirms the move (rel_vol >= 1.2 on the signal bar)
    3. Spread is acceptable (gate from spread_calculator)

  All three above must pass. Additional context filters (VWAP, RSI, S/R)
  affect the confidence score only — they do NOT block the signal.

Entry direction: both LONG and SHORT.
  cisd["direction"] == "bullish"  → long entry
  cisd["direction"] == "bearish"  → short entry

Stop loss:  cisd["origin_level"]
  The CISD origin level is the open of the fake-reversal bar. Price returning
  to that level means the CISD pattern has failed → it is the invalidation point.

Target: nearest opposing S/R zone
  Bullish CISD → nearest resistance zone above entry
  Bearish CISD → nearest support zone below entry

Confidence score (0–5):
  Starts at 0. Each passing context check adds 1:
    +1  VWAP position matches direction (bullish CISD: price > VWAP; bearish: < VWAP)
    +1  RSI in healthy range (bullish: 30–60; bearish: 40–70)
    +1  S/R context: CISD origin level is near a known S/R zone
    +1  Volume is elevated (rel_vol >= 1.5, not just ≥ 1.2)
    +1  CISD sweep flag (liquidity sweep adds conviction per AlgoAlpha)
"""

import pandas as pd

from app.indicators import cisd as cisd_indicator
from app.indicators import volume as vol_indicator
from app.indicators import vwap, rsi, atr, sr_zones


def evaluate(
    epic: str,
    df: pd.DataFrame,
    spread_result: dict,
) -> dict:
    """
    Evaluate whether the CISD signal on the latest bar is confirmed.

    Args:
        epic:          Capital.com epic (e.g. "AAPL").
        df:            5-min OHLCV DataFrame, oldest → newest.
                       Must have ≥ 25 rows (2×CISD_len + 1 minimum).
        spread_result: Output dict from spread_calculator.check().

    Returns:
        {
            "epic":           str,
            "strategy":       "cisd_confirm",
            "signal":         bool,
            "direction":      "long" | "short" | None,
            "entry_price":    float | None,
            "stop_loss":      float | None,    # = cisd origin_level
            "target":         float | None,    # nearest opposing S/R
            "risk_reward":    float | None,
            "confidence":     int,             # 0–5
            "sweep":          bool,            # from CISD — higher quality signal
            "filters_passed": list[str],
            "filters_failed": list[str],
            "reason":         str | None,
        }

    Raises:
        ValueError: if df is missing required columns or has too few rows.
    """
    _validate_df(df)

    close = float(df["close"].iloc[-1])

    # ── Run indicators ────────────────────────────────────────────────────
    cisd_result = cisd_indicator.calculate(df)
    vol_result = vol_indicator.calculate(df, period=20)
    spread_ok = spread_result.get("tradeable", False)

    filters_passed = []
    filters_failed = []

    # ── Required filter 1: Spread gate ───────────────────────────────────
    if not spread_ok:
        reason = spread_result.get("reason") or "spread not tradeable"
        return _no_signal(epic, filters_passed,
                          [f"spread: {reason}"], reason)

    filters_passed.append("spread")

    # ── Required filter 2: CISD must fire on latest bar ───────────────────
    if not cisd_result["cisd_fired"]:
        return _no_signal(epic, filters_passed,
                          ["cisd: did not fire on latest bar"],
                          "no CISD signal on latest bar")

    filters_passed.append("cisd_fired")
    direction_cisd = cisd_result["direction"]   # "bullish" or "bearish"
    origin_level = cisd_result["origin_level"]
    is_sweep = cisd_result.get("sweep", False)

    # ── Required filter 3: Volume confirmation ────────────────────────────
    rel_vol = vol_result["rel_vol"]
    if rel_vol < 1.2:
        return _no_signal(epic, filters_passed,
                          [f"volume: rel_vol {rel_vol:.2f} < 1.2"],
                          f"volume too low (rel_vol={rel_vol:.2f})")

    filters_passed.append("volume_confirmed")

    # ── Signal confirmed — compute entry params ───────────────────────────
    direction = "long" if direction_cisd == "bullish" else "short"
    stop_loss = round(float(origin_level), 4)
    risk = abs(close - stop_loss)

    # Compute context indicators for target + confidence
    atr_result = atr.calculate(df, length=14)
    vwap_result = vwap.calculate(df, anchor="session")
    rsi_result = rsi.calculate(df, length=14)
    sr_result = sr_zones.calculate(df)

    target = (
        _nearest_resistance_above(close, sr_result["zones"])
        if direction == "long"
        else _nearest_support_below(close, sr_result["zones"])
    )
    rr = round(abs(target - close) / risk,
               2) if (target and risk > 0) else None

    # ── Confidence scoring ────────────────────────────────────────────────
    confidence = 0

    # +1: VWAP alignment
    vwap_position = vwap_result["price_position"]
    if (direction == "long" and vwap_position == "above") or \
       (direction == "short" and vwap_position == "below"):
        confidence += 1
        filters_passed.append("vwap_aligned")
    else:
        filters_failed.append("vwap_not_aligned")

    # +1: RSI healthy range for direction
    rsi_value = rsi_result["value"]
    rsi_ok = (
        (direction == "long" and 30 <= rsi_value <= 60) or
        (direction == "short" and 40 <= rsi_value <= 70)
    )
    if rsi_ok:
        confidence += 1
        filters_passed.append("rsi_healthy")
    else:
        filters_failed.append(f"rsi_not_ideal ({rsi_value:.1f})")

    # +1: CISD origin near a known S/R zone
    if origin_level is not None and _is_near_sr_zone(float(origin_level), sr_result["zones"], atr_result["value"]):
        confidence += 1
        filters_passed.append("origin_near_sr")
    else:
        filters_failed.append("origin_not_near_sr")

    # +1: Volume spike (elevated, not just confirmed)
    if rel_vol >= 1.5:
        confidence += 1
        filters_passed.append("volume_elevated")

    # +1: Liquidity sweep (higher conviction CISD per AlgoAlpha)
    if is_sweep:
        confidence += 1
        filters_passed.append("sweep")

    return {
        "epic": epic,
        "strategy": "cisd_confirm",
        "signal": True,
        "direction": direction,
        "entry_price": round(close, 4),
        "stop_loss": stop_loss,
        "target": round(target, 4) if target else None,
        "risk_reward": rr,
        "confidence": confidence,
        "sweep": is_sweep,
        "filters_passed": filters_passed,
        "filters_failed": filters_failed,
        "reason": None,
    }


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _validate_df(df: pd.DataFrame) -> None:
    required = {"open", "high", "low", "close", "volume"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"DataFrame missing columns: {sorted(missing)}")
    if len(df) < 25:
        raise ValueError(
            f"DataFrame has only {len(df)} rows; need ≥ 25 "
            f"(2 × CISD_len + 1 minimum)."
        )


def _no_signal(epic: str, passed: list, failed: list, reason: str) -> dict:
    return {
        "epic": epic,
        "strategy": "cisd_confirm",
        "signal": False,
        "direction": None,
        "entry_price": None,
        "stop_loss": None,
        "target": None,
        "risk_reward": None,
        "confidence": 0,
        "sweep": False,
        "filters_passed": passed,
        "filters_failed": failed,
        "reason": reason,
    }


def _nearest_resistance_above(close: float, zones: list) -> float | None:
    candidates = [z["lo"] for z in zones
                  if z.get("label") == "resistance" and z["lo"] > close]
    return min(candidates) if candidates else None


def _nearest_support_below(close: float, zones: list) -> float | None:
    candidates = [z["hi"] for z in zones
                  if z.get("label") == "support" and z["hi"] < close]
    return max(candidates) if candidates else None


def _is_near_sr_zone(
    level: float,
    zones: list,
    atr_value: float,
    tolerance_atr: float = 1.0,
) -> bool:
    """Return True if `level` is within tolerance_atr × ATR of any S/R zone."""
    tolerance = atr_value * tolerance_atr
    for zone in zones:
        if abs(level - zone["lo"]) <= tolerance or abs(level - zone["hi"]) <= tolerance:
            return True
    return False
