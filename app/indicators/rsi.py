"""
Indicator: Relative Strength Index (RSI)

Pine Script source: TradingView built-in RSI (v6), length=14.

  change = ta.change(close)
  up     = ta.rma(math.max(change, 0), length)   # Wilder's MA of gains
  down   = ta.rma(-math.min(change, 0), length)  # Wilder's MA of losses
  rsi    = down == 0 ? 100 : up == 0 ? 0 : 100 - (100 / (1 + up / down))

ta.rma() = Wilder's Smoothing = EMA with alpha = 1 / length
  → pandas equivalent: series.ewm(alpha=1/length, adjust=False).mean()
  Note: standard EMA uses alpha = 2/(length+1) — RSI must use 1/length.

Divergence detection (ta.pivotlow / ta.pivothigh) is NOT implemented here.
It is disabled by default in the Pine source (calculateDivergence=false) and
is purely visual — not consumed by strategy entry/exit logic.

Smoothing MA: optional SMA applied to the RSI series, controlled by ma_length.
"""

import pandas as pd


def _rma(series: pd.Series, length: int) -> pd.Series:
    """
    Wilder's Moving Average — exact equivalent of Pine Script's ta.rma().
    Uses alpha = 1/length (not 2/(length+1) like standard EMA).
    """
    return series.ewm(alpha=1.0 / length, adjust=False).mean()


def _compute_rsi_series(close: pd.Series, length: int) -> pd.Series:
    """
    Compute the full RSI series for all bars.
    Edge cases match Pine Script exactly:
      down == 0 → 100  (only gains, no losses)
      up   == 0 → 0    (only losses, no gains)
    """
    delta = close.diff(1)
    avg_gain = _rma(delta.clip(lower=0), length)
    avg_loss = _rma((-delta).clip(lower=0), length)

    # Replace avg_loss==0 with NaN to avoid division by zero; handle below
    rs = avg_gain / avg_loss.replace(0.0, float("nan"))
    rsi = 100.0 - (100.0 / (1.0 + rs))

    # Where avg_loss was 0 (NaN in rs after replace): RSI = 100 (all gains)
    # This matches Pine's:  down == 0 ? 100 : ...
    rsi = rsi.fillna(100.0)

    return rsi


def calculate(
    df: pd.DataFrame,
    length: int = 14,
    ma_length: int | None = None,
) -> dict:
    """
    Calculate RSI using Wilder's smoothing method.

    Matches TradingView's built-in RSI indicator (Pine v6).
    After sufficient warmup rows (≥ 5× length), values converge with TradingView's.

    Args:
        df:        OHLCV DataFrame with a 'close' column, sorted oldest → newest.
        length:    RSI period (default 14, Pine default).
        ma_length: If provided, compute a simple moving average of the RSI series
                   (the 'smoothingMA' line from Pine). Default: None (not computed).

    Returns:
        {
            "value":  float,                               # current RSI (0–100)
            "signal": "overbought" | "oversold" | "neutral",
            "ma":     float | None,                        # SMA of RSI if ma_length set
        }

    Raises:
        ValueError: if 'close' column is missing or DataFrame has too few rows.
    """
    if "close" not in df.columns:
        raise ValueError(
            f"DataFrame must contain a 'close' column. Found: {list(df.columns)}"
        )

    min_rows = length + 1
    if len(df) < min_rows:
        raise ValueError(
            f"DataFrame has only {len(df)} rows; need at least {min_rows} "
            f"for length={length}."
        )

    rsi = _compute_rsi_series(df["close"], length)
    rsi_now = round(float(rsi.iloc[-1]), 4)

    # Signal thresholds — match Pine's hline(70) / hline(30)
    if rsi_now >= 70:
        signal = "overbought"
    elif rsi_now <= 30:
        signal = "oversold"
    else:
        signal = "neutral"

    # Optional smoothing MA (SMA of RSI values)
    ma_value: float | None = None
    if ma_length is not None:
        valid_rsi = rsi.dropna()
        if len(valid_rsi) >= ma_length:
            ma_value = round(float(rsi.rolling(ma_length).mean().iloc[-1]), 4)

    return {
        "value": rsi_now,
        "signal": signal,
        "ma": ma_value,
    }
