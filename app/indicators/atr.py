"""
Indicator: Average True Range (ATR)

Pine Script source: TradingView built-in ATR (v6), length=14, smoothing="RMA".

  tr  = ta.tr(true)                        # True Range, NA-safe
  atr = ma_function(tr, length)            # RMA by default

True Range = max(high - low,
                 |high - prev_close|,
                 |low  - prev_close|)

ta.tr(true) handle_na behaviour: on the very first bar (no prev_close),
falls back to high - low instead of producing NaN.

Smoothing options (match Pine's switch):
  "RMA"  — Wilder's MA, alpha = 1/length  (default, matches Pine default)
  "SMA"  — Simple moving average
  "EMA"  — Exponential MA, alpha = 2/(length+1)
  "WMA"  — Linearly Weighted MA

ATR is used in this system for:
  1. Stop-loss sizing          (stop = entry ± N × ATR)
  2. Spread viability check    (spread / ATR × 100 < threshold)
"""

import pandas as pd


# ---------------------------------------------------------------------------
# Internal smoothing helpers
# ---------------------------------------------------------------------------

def _rma(series: pd.Series, length: int) -> pd.Series:
    """Wilder's MA — ta.rma() in Pine. Same formula used in RSI."""
    return series.ewm(alpha=1.0 / length, adjust=False).mean()


def _wma(series: pd.Series, length: int) -> pd.Series:
    """Linearly Weighted MA — weights = 1, 2, …, length."""
    weights = list(range(1, length + 1))
    weight_sum = sum(weights)
    return series.rolling(length).apply(
        lambda x: sum(x[i] * weights[i] for i in range(length)) / weight_sum,
        raw=True,
    )


_SMOOTHERS = {
    "RMA": _rma,
    "SMA": lambda s, n: s.rolling(n).mean(),
    "EMA": lambda s, n: s.ewm(span=n, adjust=False).mean(),
    "WMA": _wma,
}

_VALID_SMOOTHING = set(_SMOOTHERS)


# ---------------------------------------------------------------------------
# True Range
# ---------------------------------------------------------------------------

def _true_range(df: pd.DataFrame) -> pd.Series:
    """
    Compute True Range for every bar.
    Matches ta.tr(true) — first bar uses high-low (no prev_close available).
    """
    high = df["high"]
    low = df["low"]
    prev_close = df["close"].shift(1)

    tr = pd.concat(
        [
            high - low,
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)

    # First bar: prev_close is NaN → fall back to high - low (ta.tr(true) behaviour)
    tr.iloc[0] = high.iloc[0] - low.iloc[0]

    return tr


# ---------------------------------------------------------------------------
# Public interface
# ---------------------------------------------------------------------------

def calculate(
    df: pd.DataFrame,
    length: int = 14,
    smoothing: str = "RMA",
) -> dict:
    """
    Calculate ATR and derive volatility metrics for stop sizing and spread checks.

    Args:
        df:        OHLCV DataFrame with 'high', 'low', 'close' columns,
                   sorted oldest → newest.
        length:    Smoothing period (default 14, Pine default).
        smoothing: One of "RMA" (default), "SMA", "EMA", "WMA".

    Returns:
        {
            "value":   float,   # current ATR in price units
            "atr_pct": float,   # ATR / close × 100  (volatility as %)
        }

        Example usage by strategies:
            stop_loss = entry_price - 1.5 * atr["value"]
            if spread / entry_price * 100 > atr["atr_pct"] * 0.3:
                skip  # spread too wide relative to volatility

    Raises:
        ValueError: if required columns are missing, smoothing is invalid,
                    or DataFrame has too few rows.
    """
    required = {"high", "low", "close"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(
            f"DataFrame is missing required column(s): {sorted(missing)}. "
            f"Found: {list(df.columns)}"
        )

    smoothing = smoothing.upper()
    if smoothing not in _VALID_SMOOTHING:
        raise ValueError(
            f"Invalid smoothing '{smoothing}'. Choose from: {sorted(_VALID_SMOOTHING)}"
        )

    min_rows = length + 1
    if len(df) < min_rows:
        raise ValueError(
            f"DataFrame has only {len(df)} rows; need at least {min_rows} "
            f"for length={length}."
        )

    tr = _true_range(df)
    atr_series = _SMOOTHERS[smoothing](tr, length)

    atr_value = round(float(atr_series.iloc[-1]), 6)
    current_close = float(df["close"].iloc[-1])
    atr_pct = round(atr_value / current_close * 100,
                    4) if current_close != 0 else 0.0

    return {
        "value": atr_value,
        "atr_pct": atr_pct,
    }
