"""
Indicator: MACD (Moving Average Convergence / Divergence)

Pine Script source: 'CM_MacD_Ult_MTF' by ChrisMoody (updated 4-10-2014).

  fastMA  = ema(close, 12)
  slowMA  = ema(close, 26)
  macd    = fastMA - slowMA
  signal  = sma(macd, 9)      ← SMA of the MACD line, NOT EMA
  hist    = macd - signal

IMPORTANT — signal line uses SMA:
  ChrisMoody's script uses sma(macd, 9), not ema(macd, 9).
  Standard textbook MACD uses EMA for the signal line. This file matches
  the Pine source exactly. If you ever need standard MACD swap the
  rolling().mean() to ewm(span=..., adjust=False).mean().

Multi-timeframe (security() calls) is NOT converted — caller passes the
DataFrame at the desired resolution.

Role in this system: EXIT confirmation and momentum filter ONLY.
Per locked strategy rules: MACD must NOT be used as an entry trigger.
"""

import pandas as pd


def calculate(
    df: pd.DataFrame,
    fast: int = 12,
    slow: int = 26,
    signal_period: int = 9,
) -> dict:
    """
    Calculate MACD, signal, histogram and derived decision signals.

    Args:
        df:            OHLCV DataFrame with a 'close' column, oldest → newest.
        fast:          Fast EMA period (default 12).
        slow:          Slow EMA period (default 26).
        signal_period: SMA period applied to the MACD line (default 9).

    Returns:
        {
            "macd":              float,   # MACD line  (fastEMA − slowEMA)
            "signal":            float,   # Signal line (SMA of MACD)
            "hist":              float,   # Histogram   (MACD − signal)
            "macd_above_signal": bool,    # macd >= signal (bullish side)
            "cross": "bullish" | "bearish" | None,
                                          # Cross on the latest bar:
                                          #   bullish = MACD crossed above signal
                                          #   bearish = MACD crossed below signal
            "hist_state": str,            # 4-colour histogram state (Pine logic):
                                          #   "rising_above"  hist rising  & hist > 0  (aqua)
                                          #   "falling_above" hist falling & hist > 0  (blue)
                                          #   "falling_below" hist falling & hist ≤ 0  (red)
                                          #   "rising_below"  hist rising  & hist ≤ 0  (maroon)
        }

    Raises:
        ValueError: if 'close' column is missing or DataFrame has too few rows.
    """
    if "close" not in df.columns:
        raise ValueError(
            f"DataFrame must contain a 'close' column. Found: {list(df.columns)}"
        )

    # Need at least one valid signal bar: slow bars for MACD + signal_period for SMA
    min_rows = slow + signal_period
    if len(df) < min_rows:
        raise ValueError(
            f"DataFrame has only {len(df)} rows; need at least {min_rows} "
            f"(slow={slow} + signal_period={signal_period})."
        )

    close = df["close"]

    # --- MACD line ---
    fast_ema = close.ewm(span=fast, adjust=False).mean()
    slow_ema = close.ewm(span=slow, adjust=False).mean()
    macd_series = fast_ema - slow_ema

    # --- Signal line: SMA of MACD (matches ChrisMoody's script) ---
    signal_series = macd_series.rolling(signal_period).mean()

    # --- Histogram ---
    hist_series = macd_series - signal_series

    # Latest bar values
    macd_now = float(macd_series.iloc[-1])
    macd_prev = float(macd_series.iloc[-2])
    signal_now = float(signal_series.iloc[-1])
    signal_prev = float(signal_series.iloc[-2])
    hist_now = float(hist_series.iloc[-1])
    hist_prev = float(hist_series.iloc[-2])

    # --- Cross detection (equivalent to Pine's cross(macd, signal)) ---
    # bullish cross: MACD was below signal, now at or above
    # bearish cross: MACD was at or above signal, now below
    cross: str | None = None
    if macd_prev < signal_prev and macd_now >= signal_now:
        cross = "bullish"
    elif macd_prev >= signal_prev and macd_now < signal_now:
        cross = "bearish"

    # --- Histogram state (Pine's 4-colour logic) ---
    hist_rising = hist_now > hist_prev
    if hist_rising and hist_now > 0:
        hist_state = "rising_above"     # aqua  — momentum building above zero
    elif not hist_rising and hist_now > 0:
        hist_state = "falling_above"    # blue  — momentum fading above zero
    elif not hist_rising and hist_now <= 0:
        hist_state = "falling_below"    # red   — momentum building below zero
    else:
        hist_state = "rising_below"     # maroon — momentum fading below zero

    return {
        "macd": round(macd_now, 6),
        "signal": round(signal_now, 6),
        "hist": round(hist_now, 6),
        "macd_above_signal": macd_now >= signal_now,
        "cross": cross,
        "hist_state": hist_state,
    }
