"""
Indicator: Volume / Relative Volume (RelVol)

No Pine Script source — built from first principles for intraday CISD entries.

Purpose in this system:
  Volume is a CONFIRMATION filter, not an entry trigger. It answers:
    1. Is current volume elevated enough to confirm a CISD signal?    (rel_vol)
    2. Is this a sudden liquidity spike at a key level?               (is_spike)
    3. Is volume expanding (momentum building) or fading?             (expanding)

  Used by Beat & Confirm (Phase 4) to filter out CISD signals on thin volume.
  Rule of thumb: rel_vol >= 1.5 = acceptable, >= 2.0 = strong confirmation.

Calculation:
  avg_volume = SMA(volume, period)           — "normal" volume baseline
  rel_vol    = current_volume / avg_volume   — how this bar compares to average
"""

import pandas as pd


def calculate(
    df: pd.DataFrame,
    period: int = 20,
    high_threshold: float = 1.5,
    low_threshold: float = 0.5,
    spike_multiplier: float = 2.0,
) -> dict:
    """
    Calculate volume and relative volume metrics for the latest bar.

    Args:
        df:               OHLCV DataFrame with a 'volume' column, oldest → newest.
        period:           Bars over which to compute average volume (default 20).
        high_threshold:   rel_vol ≥ this → signal="high"  (default 1.5).
        low_threshold:    rel_vol ≤ this → signal="low"   (default 0.5).
        spike_multiplier: rel_vol ≥ this → is_spike=True  (default 2.0).

    Returns:
        {
            "current_volume": float,   # latest bar volume
            "avg_volume":     float,   # SMA(volume, period)
            "rel_vol":        float,   # current_volume / avg_volume
            "signal":         str,     # "high" | "normal" | "low"
            "is_spike":       bool,    # rel_vol >= spike_multiplier
            "expanding":      bool,    # latest bar volume > prior bar volume
        }

    Raises:
        ValueError: if 'volume' column is missing or DataFrame has too few rows.
    """
    if "volume" not in df.columns:
        raise ValueError(
            f"DataFrame must contain a 'volume' column. Found: {list(df.columns)}"
        )

    if len(df) < period + 1:
        raise ValueError(
            f"DataFrame has only {len(df)} rows; need at least {period + 1} "
            f"(period + 1 bar for expansion check) for period={period}."
        )

    volume = df["volume"]
    current_vol = float(volume.iloc[-1])
    # Average over the PRIOR `period` bars, excluding the current bar.
    # This gives a clean baseline: "how does this bar compare to what was normal?"
    # Including the current bar would make a spike partially inflate its own average.
    avg_vol = float(volume.iloc[-period - 1: -1].mean())

    if avg_vol == 0:
        raise ValueError(
            "Average volume is zero — data may be invalid or all-zero.")

    rel_vol = round(current_vol / avg_vol, 4)

    if rel_vol >= high_threshold:
        signal = "high"
    elif rel_vol <= low_threshold:
        signal = "low"
    else:
        signal = "normal"

    is_spike = rel_vol >= spike_multiplier
    expanding = current_vol > float(volume.iloc[-2])

    return {
        "current_volume": round(current_vol, 2),
        "avg_volume": round(avg_vol, 2),
        "rel_vol": rel_vol,
        "signal": signal,
        "is_spike": is_spike,
        "expanding": expanding,
    }
