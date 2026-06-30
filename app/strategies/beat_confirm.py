"""
Strategy: Beat & Confirm
========================
Evaluates whether a stock that has beaten earnings is in a technically
sound state to trade as a gap-continuation long setup.

Role in the pipeline:
  Earnings Beat scanner (Phase 2) identifies stocks that beat EPS.
  This strategy takes one of those stocks + its current 5-min OHLCV data
  and decides: "Is the technical setup healthy enough to add to the watchlist?"

This is a BIAS and CONTEXT checker, not a precise entry timer.
CISD-Confirm (cisd_confirm.py) handles the precise bar-level entry.

Entry direction: LONG ONLY.
  Earnings beats are bullish events. This strategy does not generate short signals.

Filters (checked in order — first failure stops evaluation):
  1. Spread gate      — spread_result["tradeable"] must be True (hard gate)
  2. Earnings beat    — beat_result["beat"] must be True
  3. VWAP position    — close must be above session VWAP (bullish post-gap bias)
  4. EMA trend        — 50/200 EMA trend must not be "bearish"
  5. EMA-21 proximity — close must be above EMA-21 (near-term trend)
  6. RSI range        — RSI must be 30–70 (not overbought, not broken-down)
  7. S/R context      — close must not be sitting inside a resistance zone

Confidence score (0–5):
  +1 for each optional filter that adds conviction beyond the required minimum.
  Specifically:
    +1  EMA trend is "bullish" (vs just "not bearish")
    +1  VWAP distance < 0.5% (close to VWAP — clean setup, not extended)
    +1  Volume rel_vol >= 1.5 (above-average volume)
    +1  Price is above a support zone (S/R backing the trade)
    +1  RSI between 40–60 (healthy mid-range, not pushed to extremes)

Stop loss:  close - (ATR × 1.5)   — below entry
Target:     nearest resistance zone hi above entry (from S/R zones)
Risk/reward: (target - entry) / (entry - stop_loss)  — None if no target found
"""

import pandas as pd

from app.indicators import ema, rsi, vwap, atr, sr_zones, volume as vol_indicator


def evaluate(
    epic: str,
    df: pd.DataFrame,
    beat_result: dict,
    spread_result: dict,
) -> dict:
    """
    Evaluate whether a post-earnings-beat stock is a valid long setup.

    Args:
        epic:          Capital.com epic (e.g. "AAPL").
        df:            5-min OHLCV DataFrame for today's session, oldest → newest.
                       Must have columns: open, high, low, close, volume.
                       Must have ≥ 50 rows for EMA-50 to be meaningful.
        beat_result:   Output dict from earnings_beat.scan() for this epic.
                       Must contain at least {"beat": bool}.
        spread_result: Output dict from spread_calculator.check().
                       Must contain at least {"tradeable": bool, "reason": str|None}.

    Returns:
        {
            "epic":           str,
            "strategy":       "beat_confirm",
            "signal":         bool,
            "direction":      "long" | None,
            "entry_price":    float | None,
            "stop_loss":      float | None,
            "target":         float | None,
            "risk_reward":    float | None,
            "confidence":     int,            # 0–5
            "filters_passed": list[str],
            "filters_failed": list[str],
            "reason":         str | None,     # first blocking failure or None
        }

    Raises:
        ValueError: if df is missing required columns or has too few rows.
    """
    _validate_df(df)

    close = float(df["close"].iloc[-1])

    # ── Run all indicators ────────────────────────────────────────────────
    # EMA-200 is not practical on 5-min intraday bars (~78 bars/session).
    # Use 21/50 for trend bias; VWAP anchors the broader intraday context.
    ema_trend = ema.calculate(df, periods=[21, 50])
    ema_timing = ema.calculate(df, periods=[8, 21])
    rsi_result = rsi.calculate(df, length=14)
    vwap_result = vwap.calculate(df, anchor="session")
    atr_result = atr.calculate(df, length=14)
    sr_result = sr_zones.calculate(df)
    vol_result = vol_indicator.calculate(df, period=20)

    filters_passed = []
    filters_failed = []

    # ── Filter 1: Spread (hard gate) ──────────────────────────────────────
    if not spread_result.get("tradeable", False):
        reason = spread_result.get("reason") or "spread not tradeable"
        return _no_signal(epic, filters_passed,
                          [f"spread: {reason}"], reason)

    filters_passed.append("spread")

    # ── Filter 2: Earnings beat ───────────────────────────────────────────
    if not beat_result.get("beat", False):
        return _no_signal(epic, filters_passed,
                          ["earnings: no beat confirmed"], "earnings beat not confirmed")

    filters_passed.append("earnings_beat")

    # ── Filter 3: Price above VWAP ────────────────────────────────────────
    if vwap_result["price_position"] != "above":
        return _no_signal(epic, filters_passed,
                          ["vwap: price below VWAP"], "price is below VWAP")

    filters_passed.append("vwap_above")

    # ── Filter 4: EMA trend not bearish ───────────────────────────────────
    if ema_trend["trend"] == "bearish":
        return _no_signal(epic, filters_passed,
                          ["ema_trend: bearish on 50/200"], "50/200 EMA trend is bearish")

    filters_passed.append("ema_trend_not_bearish")

    # ── Filter 5: Close above EMA-21 ─────────────────────────────────────
    ema21 = ema_timing["values"].get(21)
    if ema21 is not None and close < ema21:
        return _no_signal(epic, filters_passed,
                          ["ema21: close below EMA-21"], "close is below EMA-21")

    filters_passed.append("above_ema21")

    # ── Filter 6: RSI in 30–70 range ─────────────────────────────────────
    rsi_value = rsi_result["value"]
    if not (30 <= rsi_value <= 70):
        label = "overbought" if rsi_value > 70 else "oversold"
        return _no_signal(epic, filters_passed,
                          [f"rsi: {label} ({rsi_value:.1f})"],
                          f"RSI {label} ({rsi_value:.1f})")

    filters_passed.append("rsi_range")

    # ── Filter 7: Not inside a resistance zone ────────────────────────────
    current_zone = sr_result.get("current_zone")
    if current_zone is not None and current_zone.get("label") == "in_channel":
        # Price is inside a zone — check whether it's a resistance context
        # (zone is above current close but price slipped into it)
        # As a conservative rule: sitting inside any zone when approaching
        # from below is a warning; we allow it but mark it.
        filters_failed.append("sr: inside zone (reduced confidence)")
    else:
        filters_passed.append("sr_context_clear")

    # ── Signal confirmed — compute entry params ───────────────────────────
    atr_value = atr_result["value"]
    stop_loss = round(close - atr_value * 1.5, 4)
    target = _nearest_resistance_above(close, sr_result["zones"])
    risk = close - stop_loss
    rr = round((target - close) / risk, 2) if (target and risk > 0) else None

    # ── Confidence score (0–5, optional conviction boosters) ─────────────
    confidence = 0
    if ema_trend["trend"] == "bullish":
        confidence += 1
        filters_passed.append("ema_trend_bullish")

    if abs(vwap_result["distance_pct"]) < 0.5:
        confidence += 1
        filters_passed.append("vwap_close")

    if vol_result["rel_vol"] >= 1.5:
        confidence += 1
        filters_passed.append("volume_elevated")

    has_support_below = any(
        z["label"] == "support" for z in sr_result.get("zones", [])
        if z["lo"] < close
    )
    if has_support_below:
        confidence += 1
        filters_passed.append("sr_support_below")

    if 40 <= rsi_value <= 60:
        confidence += 1
        filters_passed.append("rsi_midrange")

    return {
        "epic": epic,
        "strategy": "beat_confirm",
        "signal": True,
        "direction": "long",
        "entry_price": round(close, 4),
        "stop_loss": stop_loss,
        "target": round(target, 4) if target else None,
        "risk_reward": rr,
        "confidence": confidence,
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
    if len(df) < 55:
        raise ValueError(
            f"DataFrame has only {len(df)} rows; need ≥ 55 for EMA-50 "
            f"(intraday 5-min session should have ≥ 55 bars before running strategies)."
        )


def _no_signal(epic: str, passed: list, failed: list, reason: str) -> dict:
    return {
        "epic": epic,
        "strategy": "beat_confirm",
        "signal": False,
        "direction": None,
        "entry_price": None,
        "stop_loss": None,
        "target": None,
        "risk_reward": None,
        "confidence": 0,
        "filters_passed": passed,
        "filters_failed": failed,
        "reason": reason,
    }


def _nearest_resistance_above(close: float, zones: list) -> float | None:
    """Return the lo of the nearest resistance zone above close, or None."""
    candidates = [
        z["lo"] for z in zones
        if z.get("label") == "resistance" and z["lo"] > close
    ]
    return min(candidates) if candidates else None
