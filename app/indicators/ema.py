"""
Indicator: Exponential Moving Average (EMA)

Two use cases, same function:

  Trend bias  — periods=[20, 50, 100, 200], 15-min or daily candles
  Entry timing — periods=[8, 21],            5-min candles

Equivalent to Pine Script's  ema(close, length)  /  ta.ema(close, length).
pandas ewm(span=length, adjust=False) uses the identical recursive formula.
"""

import pandas as pd


def calculate(df: pd.DataFrame, periods: list[int] = [20, 50, 100, 200]) -> dict:
    """
    Calculate EMAs for the given periods and derive trend / price-position signals.

    Args:
        df:      OHLCV DataFrame with a 'close' column, sorted oldest → newest.
        periods: EMA lengths to compute. Default: [20, 50, 100, 200] (trend bias).
                 Pass [8, 21] for 5-min entry-timing check.

    Returns:
        {
            "values":         {20: float, 50: float, ...},   # latest EMA per period
            "trend":          "bullish" | "bearish" | "mixed",
            "price_position": "above_all" | "below_all" | "between",
        }

    Raises:
        ValueError: if 'close' column is missing or DataFrame has too few rows.
    """
    if "close" not in df.columns:
        raise ValueError(
            "DataFrame must contain a 'close' column. "
            f"Found columns: {list(df.columns)}"
        )

    min_rows = max(periods)
    if len(df) < min_rows:
        raise ValueError(
            f"DataFrame has only {len(df)} rows; need at least {min_rows} "
            f"for the longest requested period ({min_rows})."
        )

    # --- EMA values (latest bar) ---
    values: dict[int, float] = {}
    for period in periods:
        ema_series = df["close"].ewm(span=period, adjust=False).mean()
        values[period] = round(float(ema_series.iloc[-1]), 4)

    # --- Trend: EMA stacking order (fastest > slowest = bullish stack) ---
    sorted_periods = sorted(periods)
    ema_sequence = [values[p] for p in sorted_periods]

    if all(ema_sequence[i] > ema_sequence[i + 1] for i in range(len(ema_sequence) - 1)):
        trend = "bullish"   # 20 > 50 > 100 > 200 → uptrend stack
    elif all(ema_sequence[i] < ema_sequence[i + 1] for i in range(len(ema_sequence) - 1)):
        trend = "bearish"   # 20 < 50 < 100 < 200 → downtrend stack
    else:
        trend = "mixed"     # crossed / tangled → no clean trend

    # --- Price position relative to all EMAs ---
    current_price = float(df["close"].iloc[-1])
    if current_price > max(ema_sequence):
        price_position = "above_all"
    elif current_price < min(ema_sequence):
        price_position = "below_all"
    else:
        price_position = "between"

    return {
        "values": values,
        "trend": trend,
        "price_position": price_position,
    }
