"""
Indicator: Volume Weighted Average Price (VWAP)

Pine Script source: TradingView built-in VWAP (v6), anchor="Session".

Core formula:
  tp         = (high + low + close) / 3          # typical price (hlc3, Pine default)
  vwap       = cumsum(tp × vol) / cumsum(vol)     # volume-weighted mean price
  variance   = cumsum(tp² × vol) / cumsum(vol) - vwap²   # volume-weighted variance
  std_dev    = sqrt(max(variance, 0))
  upper_band = vwap + std_dev × multiplier
  lower_band = vwap - std_dev × multiplier

Session reset (anchor="session"):
  VWAP resets its cumulative sums at each new calendar day.
  Requires a DatetimeIndex or a 'datetime' column in the DataFrame.
  Falls back to cumulative (no reset) if no timestamps are present —
  this is the normal case when feeding a single day's intraday candles.

Role in this system:
  - Price above VWAP → bullish intraday bias (supports long entries)
  - Price below VWAP → bearish intraday bias
  - Distance from VWAP → how stretched the move is (mean reversion risk)
  - Bands → intraday S/R levels for target placement and stop sizing

Note: "Earnings", "Dividends", "Splits" anchor modes require request.security()
calls (TradingView-only) — not supported. Use anchor="session" (default).
"""

import numpy as np
import pandas as pd


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _detect_session_resets(df: pd.DataFrame) -> np.ndarray | None:
    """
    Return a boolean array that is True on the first bar of each new calendar day.
    Returns None if no timestamp information is available.
    """
    if isinstance(df.index, pd.DatetimeIndex):
        dates = pd.Series(df.index.normalize(), dtype="datetime64[ns]")
    elif "datetime" in df.columns:
        dates = pd.to_datetime(df["datetime"]).dt.normalize()
    elif "date" in df.columns:
        dates = pd.to_datetime(df["date"]).dt.normalize()
    else:
        return None

    is_new = (dates != dates.shift(1)).to_numpy().copy()
    is_new[0] = True   # first bar always starts a session
    return is_new


def _cumsum_with_resets(values: np.ndarray, is_new_session: np.ndarray) -> np.ndarray:
    """Cumulative sum that resets to the current value at each session boundary."""
    result = np.empty(len(values))
    running = 0.0
    for i in range(len(values)):
        if is_new_session[i]:
            running = float(values[i])
        else:
            running += float(values[i])
        result[i] = running
    return result


# ---------------------------------------------------------------------------
# Public interface
# ---------------------------------------------------------------------------

def calculate(
    df: pd.DataFrame,
    band_multipliers: list[float] = [1.0, 2.0, 3.0],
    anchor: str = "session",
) -> dict:
    """
    Calculate VWAP and standard deviation bands for the latest bar.

    Args:
        df:               OHLCV DataFrame with 'high', 'low', 'close', 'volume',
                          sorted oldest → newest.
                          For session-anchored VWAP, also needs a DatetimeIndex
                          or a 'datetime'/'date' column. Falls back to cumulative
                          if no timestamps are found (suitable for single-day feeds).
        band_multipliers: Standard deviation multiples for the bands.
                          Default [1.0, 2.0, 3.0] — matches Pine's three band slots.
        anchor:           "session" (reset at each new calendar day, default)
                          or "cumulative" (no reset, entire df is one session).

    Returns:
        {
            "vwap":           float,   # VWAP at latest bar
            "std_dev":        float,   # volume-weighted std dev at latest bar
            "bands": [
                {"multiplier": 1.0, "upper": float, "lower": float},
                {"multiplier": 2.0, "upper": float, "lower": float},
                {"multiplier": 3.0, "upper": float, "lower": float},
            ],
            "price_position": "above" | "below" | "at_vwap",
            "distance_pct":   float,   # (close - vwap) / vwap × 100
        }

    Raises:
        ValueError: if required columns are missing, anchor is invalid,
                    or DataFrame has fewer than 2 rows.
    """
    required = {"high", "low", "close", "volume"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(
            f"DataFrame is missing required column(s): {sorted(missing)}. "
            f"Found: {list(df.columns)}"
        )

    if anchor not in ("session", "cumulative"):
        raise ValueError(
            f"Invalid anchor '{anchor}'. Use 'session' or 'cumulative'."
        )

    if len(df) < 2:
        raise ValueError(
            f"DataFrame has only {len(df)} rows; need at least 2."
        )

    high = df["high"].values.astype(float)
    low = df["low"].values.astype(float)
    close = df["close"].values.astype(float)
    volume = df["volume"].values.astype(float)

    # Typical price (Pine: src = hlc3)
    tp = (high + low + close) / 3.0

    tp_vol = tp * volume        # tp × volume
    tp2_vol = tp ** 2 * volume   # tp² × volume  (for variance)

    # Session reset detection
    is_new_session: np.ndarray | None = None
    if anchor == "session":
        is_new_session = _detect_session_resets(df)

    if is_new_session is not None:
        cum_tp_vol = _cumsum_with_resets(tp_vol, is_new_session)
        cum_vol = _cumsum_with_resets(volume, is_new_session)
        cum_tp2_vol = _cumsum_with_resets(tp2_vol, is_new_session)
    else:
        cum_tp_vol = np.cumsum(tp_vol)
        cum_vol = np.cumsum(volume)
        cum_tp2_vol = np.cumsum(tp2_vol)

    # VWAP and std dev series
    vwap_arr = cum_tp_vol / cum_vol
    variance_arr = cum_tp2_vol / cum_vol - vwap_arr ** 2
    # clip at 0 (float precision)
    std_arr = np.sqrt(np.maximum(variance_arr, 0.0))

    # Latest bar values
    vwap_now = float(vwap_arr[-1])
    std_now = float(std_arr[-1])
    close_now = float(close[-1])

    # Bands
    bands = [
        {
            "multiplier": mult,
            "upper": round(vwap_now + std_now * mult, 6),
            "lower": round(vwap_now - std_now * mult, 6),
        }
        for mult in band_multipliers
    ]

    # Price position
    if close_now > vwap_now:
        price_position = "above"
    elif close_now < vwap_now:
        price_position = "below"
    else:
        price_position = "at_vwap"

    distance_pct = (
        round((close_now - vwap_now) / vwap_now * 100, 4)
        if vwap_now != 0.0 else 0.0
    )

    return {
        "vwap": round(vwap_now, 6),
        "std_dev": round(std_now, 6),
        "bands": bands,
        "price_position": price_position,
        "distance_pct": distance_pct,
    }
