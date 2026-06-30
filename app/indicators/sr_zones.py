"""
Indicator: Support & Resistance Zones

Pine Script source: 'Support Resistance Channels' by LonesomeTheBlue (v6).

Algorithm (batch conversion of the bar-by-bar Pine logic):
  1. Detect pivot highs (from 'high') and pivot lows (from 'low') over
     the last `lookback` bars, each needing `period` bars on both sides
     to confirm. Equivalent to ta.pivothigh(src, period, period).
  2. Compute max channel width = (highest − lowest over last 300 bars)
     × channel_width_pct / 100.
  3. For each pivot level, cluster all nearby pivots (within cwidth) into
     a band [lo, hi], scoring +20 per clustered pivot.
  4. Enhance each band's strength by counting historical bars where the
     high or low touches the band (+1 per touching bar).
  5. Deduplicate: greedily select the strongest non-overlapping bands,
     up to max_zones (greedy = equivalent to Pine's strength-zeroing loop).
  6. Classify each zone relative to the current close:
       close > hi  → "support"
       close < lo  → "resistance"
       lo ≤ close ≤ hi → "in_channel"
  7. Detect breakouts on the most recent bar (only when price is not inside
     any zone — matches Pine's not_in_a_channel guard).

Note: MA overlays (showthema1/2) are not converted — use ema.calculate() for
those. Divergence/broken-SR plot shapes are display-only, not logic.
"""

import numpy as np
import pandas as pd


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _find_pivot_levels(
    src_high: np.ndarray,
    src_low: np.ndarray,
    period: int,
    n: int,
    lookback: int,
) -> list[float]:
    """
    Return all pivot high and low values within the last `lookback` bars.

    Pivot high at bar i: src_high[i] == max(src_high[i-period : i+period+1])
    Pivot low  at bar i: src_low[i]  == min(src_low[i-period  : i+period+1])

    Bars within `period` of the end cannot be confirmed yet (no right-side
    bars), so we stop at n - period. Matches ta.pivothigh/pivotlow behaviour.
    """
    start = max(period, n - lookback - period)
    end = n - period

    if start >= end:
        return []

    pivots: list[float] = []
    for i in range(start, end):
        window_h = src_high[i - period: i + period + 1]
        if src_high[i] == window_h.max():
            pivots.append(float(src_high[i]))

        window_l = src_low[i - period: i + period + 1]
        if src_low[i] == window_l.min():
            pivots.append(float(src_low[i]))

    return pivots


def _build_channels(
    pivots: list[float],
    high_hist: np.ndarray,
    low_hist: np.ndarray,
    cwidth: float,
    min_score: int,
) -> list[tuple[float, float, int]]:
    """
    For each pivot, cluster nearby pivots into [lo, hi] and score.
    Scoring: +20 per clustered pivot, +1 per historical bar touching the band.
    Returns raw (hi, lo, strength) tuples before deduplication.
    """
    channels: list[tuple[float, float, int]] = []

    for pv in pivots:
        lo = hi = pv
        strength = 0

        for op in pivots:
            # Width needed to include this pivot in the current band
            width = (hi - op) if op <= hi else (op - lo)
            if width <= cwidth:
                lo = min(lo, op)
                hi = max(hi, op)
                strength += 20

        # Historical bars where H or L falls inside [lo, hi]
        touches = int(
            np.sum(
                ((high_hist >= lo) & (high_hist <= hi))
                | ((low_hist >= lo) & (low_hist <= hi))
            )
        )
        strength += touches

        if strength >= min_score:
            channels.append((hi, lo, strength))

    return channels


def _select_zones(
    channels: list[tuple[float, float, int]],
    max_zones: int,
) -> list[tuple[float, float, int]]:
    """
    Greedily pick the strongest non-overlapping channels.
    Equivalent to Pine's strength-sort + zero-out-overlapping-pivots loop.
    """
    channels.sort(key=lambda x: x[2], reverse=True)

    selected: list[tuple[float, float, int]] = []
    for hi, lo, strength in channels:
        # Two bands overlap if lo1 <= hi2 AND hi1 >= lo2
        if not any(lo <= s_hi and hi >= s_lo for s_hi, s_lo, _ in selected):
            selected.append((hi, lo, strength))
            if len(selected) >= max_zones:
                break

    return selected


# ---------------------------------------------------------------------------
# Public interface
# ---------------------------------------------------------------------------

def calculate(
    df: pd.DataFrame,
    period: int = 10,
    source: str = "high_low",
    channel_width_pct: int = 5,
    min_strength: int = 1,
    max_zones: int = 6,
    lookback: int = 290,
) -> dict:
    """
    Identify key support/resistance zones from pivot clustering.

    Args:
        df:                OHLCV DataFrame, sorted oldest → newest.
                           Must contain 'high', 'low', 'close'.
                           Also 'open' if source='close_open'.
        period:            Pivot confirmation period — bars left AND right
                           (default 10, Pine default).
        source:            Pivot price source: 'high_low' (default) or
                           'close_open'.
        channel_width_pct: Max channel width as % of 300-bar range
                           (default 5, Pine default).
        min_strength:      Minimum pivot cluster count to qualify; each
                           pivot = 20 score units (default 1 → score ≥ 20).
        max_zones:         Maximum zones to return (default 6, Pine default).
        lookback:          Bars back to search for pivots (default 290).

    Returns:
        {
            "zones": [
                {
                    "hi":       float,
                    "lo":       float,
                    "strength": int,   # higher = stronger level
                    "label":    "support" | "resistance" | "in_channel",
                },
                ...   # sorted by price level, highest zone first
            ],
            "current_zone":      dict | None,   # zone price is inside, or None
            "resistance_broken": bool,          # resistance broken on latest bar
            "support_broken":    bool,          # support broken on latest bar
        }

    Raises:
        ValueError: if required columns are missing, source is invalid,
                    or DataFrame has too few rows.
    """
    required = {"high", "low", "close"}
    if source == "close_open":
        required.add("open")
    missing = required - set(df.columns)
    if missing:
        raise ValueError(
            f"DataFrame is missing required column(s): {sorted(missing)}. "
            f"Found: {list(df.columns)}"
        )

    if source not in ("high_low", "close_open"):
        raise ValueError(
            f"Invalid source '{source}'. Use 'high_low' or 'close_open'."
        )

    min_rows = period * 2 + 1
    if len(df) < min_rows:
        raise ValueError(
            f"DataFrame has only {len(df)} rows; need at least {min_rows} "
            f"(2 × period + 1 = {min_rows})."
        )

    n = len(df)

    # Pivot source arrays
    if source == "high_low":
        src_high = df["high"].values
        src_low = df["low"].values
    else:
        src_high = df[["close", "open"]].max(axis=1).values
        src_low = df[["close", "open"]].min(axis=1).values

    # Channel width based on last 300 bars
    hist_n = min(300, n)
    cwidth = (
        (df["high"].iloc[-hist_n:].max() - df["low"].iloc[-hist_n:].min())
        * channel_width_pct / 100
    )

    # Historical arrays for touch counting (last lookback bars)
    hist_lb = min(lookback, n)
    high_hist = df["high"].iloc[-hist_lb:].values
    low_hist = df["low"].iloc[-hist_lb:].values

    # Step 1: Pivot levels
    pivots = _find_pivot_levels(src_high, src_low, period, n, lookback)
    if not pivots:
        return {
            "zones": [],
            "current_zone": None,
            "resistance_broken": False,
            "support_broken": False,
        }

    # Step 2: Build and score channels
    channels = _build_channels(
        pivots, high_hist, low_hist, cwidth, min_strength * 20
    )

    # Step 3: Deduplicate, pick top zones
    zones_raw = _select_zones(channels, max_zones)

    # Step 4: Classify relative to current price
    current_close = float(df["close"].iloc[-1])
    prev_close = float(df["close"].iloc[-2]) if n >= 2 else current_close

    result_zones: list[dict] = []
    for hi, lo, strength in zones_raw:
        if current_close > hi:
            label = "support"
        elif current_close < lo:
            label = "resistance"
        else:
            label = "in_channel"

        result_zones.append({
            "hi": round(hi, 4),
            "lo": round(lo, 4),
            "strength": strength,
            "label": label,
        })

    # Highest zone first
    result_zones.sort(key=lambda z: z["hi"], reverse=True)

    # Step 5: Breakout detection (only when price is outside all channels)
    in_any_channel = any(z["label"] == "in_channel" for z in result_zones)
    resistance_broken = False
    support_broken = False

    if not in_any_channel:
        for z in result_zones:
            if prev_close <= z["hi"] and current_close > z["hi"]:
                resistance_broken = True
            if prev_close >= z["lo"] and current_close < z["lo"]:
                support_broken = True

    current_zone = next(
        (z for z in result_zones if z["label"] == "in_channel"), None
    )

    return {
        "zones": result_zones,
        "current_zone": current_zone,
        "resistance_broken": resistance_broken,
        "support_broken": support_broken,
    }
