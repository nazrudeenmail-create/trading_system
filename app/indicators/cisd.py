"""
Indicator: Change In State of Delivery (CISD)

Pine Script source: 'Change in State of Delivery CISD' by AlgoAlpha (v6).

This is the PRIMARY ENTRY TRIGGER for the CISD-Confirm strategy (Phase 4).
Do NOT use as exit indicator — that is MACD/EMA's role.

CISD concept (ICT / Smart Money Concepts):
  A "Change In State of Delivery" fires when the market fakes a reversal:

  BEARISH CISD (cisd=1 in Pine):
    • Trigger: prior bar bearish AND current bar bullish (fake bullish reversal)
    • Store the OPEN of the bullish trigger bar as the potential origin level
    • Confirmed: a later bar closes BELOW that open (the bullish move failed)
    • Tolerance: the up-move must have covered >tolerence fraction of the
      prior bearish swing's range before reversing
    • Signal: market switched from bullish delivery to BEARISH delivery
    • Origin level: resistance — the open of the fake-bullish candle

  BULLISH CISD (cisd=2 in Pine):
    • Trigger: prior bar bullish AND current bar bearish (fake bearish reversal)
    • Store the OPEN of the bearish trigger bar as the potential origin level
    • Confirmed: a later bar closes ABOVE that open (the bearish move failed)
    • Tolerance: the down-move must have covered >tolerence fraction of the
      prior bullish swing's range before recovering
    • Signal: market switched from bearish delivery to BULLISH delivery
    • Origin level: support — the open of the fake-bearish candle

Algorithm note (intentionally NOT vectorized):
  The backward-scan → tolerance-check dependency chain cannot be safely
  flattened to pandas vector ops without off-by-one risk.
  Explicit bar-by-bar loop is intentional and matches Pine's execution model.

MANUAL VALIDATION REQUIRED before wiring into Beat & Confirm (Phase 4):
  Run calculate() on 5-10 real 5-min tickers and compare output bar-for-bar
  against AlgoAlpha's CISD indicator on TradingView.
"""

import pandas as pd


def calculate(
    df: pd.DataFrame,
    tolerence: float = 0.7,
    len: int = 12,
    expiry_bars: int = 100,
    liquidity_lookback: int = 10,
) -> dict:
    """
    Detect Change In State of Delivery (CISD) on the latest bar.

    Runs a bar-by-bar simulation over the full DataFrame, maintaining stateful
    swing levels and potential CISD setups the same way Pine does with `var`
    arrays. Returns only the result for the LAST bar.

    Args:
        df:                 OHLCV DataFrame with 'open', 'high', 'low', 'close',
                            sorted oldest → newest.
        tolerence:          Noise filter — ratio threshold for CISD confirmation.
                            Higher = fewer, cleaner signals. Default 0.7 (Pine).
        len:                Swing period — pivot left AND right bars.
                            Default 12 (Pine). Renamed `period` internally to
                            avoid shadowing the Python built-in.
        expiry_bars:        Bars after which old swing levels are purged.
                            Default 100 (Pine).
        liquidity_lookback: Bars back to check if opposing liquidity was swept
                            before this CISD. Default 10 (Pine).

    Returns:
        {
            "cisd_fired":   bool,
            "direction":    "bullish" | "bearish" | None,
            "origin_level": float | None,   # open price of the trigger candle
            "origin_index": int | None,     # df row index of the trigger candle
            "sweep":        bool,           # True if liquidity swept before CISD
            "swing_highs":  list[float],    # active (non-expired) swing high levels
            "swing_lows":   list[float],    # active (non-expired) swing low levels
        }

    Raises:
        ValueError: if required columns are missing or df has too few rows.
    """
    required = {"open", "high", "low", "close"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(
            f"DataFrame is missing required column(s): {sorted(missing)}. "
            f"Found: {list(df.columns)}"
        )

    period = len  # avoid shadowing Python built-in

    min_rows = period * 2 + 1
    if df.shape[0] < min_rows:
        raise ValueError(
            f"DataFrame has only {df.shape[0]} rows; need at least {min_rows} "
            f"(2 × len + 1 = {min_rows}) for pivot detection."
        )

    n = df.shape[0]
    open_arr = df["open"].values
    high_arr = df["high"].values
    low_arr = df["low"].values
    close_arr = df["close"].values

    # -----------------------------------------------------------------------
    # Persistent state (Pine `var` equivalents)
    # -----------------------------------------------------------------------
    # Active swing levels: list of (price, origin_bar), newest at front
    # (mirrors Pine's array.unshift — prepend — behaviour)
    swing_high_levels: list[tuple[float, int]] = []
    swing_low_levels: list[tuple[float, int]] = []

    # Track when and at what price swing levels were last wicked
    last_wicked_high_level: float | None = None
    last_wicked_low_level: float | None = None
    last_wicked_high_bar: int = -9999   # ta.barssince starts as "never"
    last_wicked_low_bar: int = -9999

    # Potential CISD setups: list of (trigger_open, trigger_bar), newest first
    # Each entry is one flip-candle pair that hasn't been confirmed or discarded
    bear_potentials: list[tuple[float, int]] = []
    bull_potentials: list[tuple[float, int]] = []

    # Result captured at the last bar
    last_cisd = 0    # 0=none, 1=bearish, 2=bullish
    last_origin_lvl = 0.0
    last_origin_idx = 0
    last_bear_sweep = False
    last_bull_sweep = False

    # -----------------------------------------------------------------------
    # Bar-by-bar simulation
    # -----------------------------------------------------------------------
    for i in range(n):
        o = open_arr[i]
        h = high_arr[i]
        lo = low_arr[i]
        c = close_arr[i]

        # -------------------------------------------------------------------
        # Step 1: Pivot detection
        # Bar `pivot_bar = i - period` is confirmed once we have `period`
        # bars on both sides (requires i >= 2 * period).
        # Matches: pivhigh = ta.pivothigh(len, len)
        #          pivlow  = ta.pivotlow(len, len)
        # -------------------------------------------------------------------
        pivot_bar = i - period
        if pivot_bar >= period:
            window_lo = pivot_bar - period
            window_hi = pivot_bar + period + 1  # +1 for Python slice exclusivity

            ph = high_arr[pivot_bar]
            if ph == high_arr[window_lo:window_hi].max():
                swing_high_levels.insert(0, (ph, pivot_bar))

            pl = low_arr[pivot_bar]
            if pl == low_arr[window_lo:window_hi].min():
                swing_low_levels.insert(0, (pl, pivot_bar))

        # Cap at 100 (Pine: while swinghighs.size() > 100: line.delete / pop)
        swing_high_levels = swing_high_levels[:100]
        swing_low_levels = swing_low_levels[:100]

        # -------------------------------------------------------------------
        # Step 2: Update swing levels — mitigation (wicking) and expiry
        # Iterates oldest → newest to match Pine's for-loop order and so the
        # final `last_wicked_*_level` matches Pine's last-assigned value.
        # -------------------------------------------------------------------
        wicked_high = False
        new_highs: list[tuple[float, int]] = []
        for (lvl, origin_bar) in reversed(swing_high_levels):  # oldest first
            if i - origin_bar < expiry_bars:
                if h >= lvl:
                    wicked_high = True
                    last_wicked_high_level = lvl
                    last_wicked_high_bar = i
                    # Mitigated → do not keep
                else:
                    new_highs.append((lvl, origin_bar))
            # Expired → do not keep
        # restore newest-first order
        swing_high_levels = list(reversed(new_highs))

        wicked_low = False
        new_lows: list[tuple[float, int]] = []
        for (lvl, origin_bar) in reversed(swing_low_levels):
            if i - origin_bar < expiry_bars:
                if lo <= lvl:
                    wicked_low = True
                    last_wicked_low_level = lvl
                    last_wicked_low_bar = i
                else:
                    new_lows.append((lvl, origin_bar))
        swing_low_levels = list(reversed(new_lows))

        # -------------------------------------------------------------------
        # Step 3: Detect new potential CISD setups
        #
        # Bear potential: prev bar bearish + current bar bullish
        #   → trigger_open = open of current (bullish) bar
        #   → CISD confirmed when future close < trigger_open
        #
        # Bull potential: prev bar bullish + current bar bearish
        #   → trigger_open = open of current (bearish) bar
        #   → CISD confirmed when future close > trigger_open
        # -------------------------------------------------------------------
        if i > 0:
            prev_o = open_arr[i - 1]
            prev_c = close_arr[i - 1]

            if prev_c < prev_o and c > o:           # prev bearish, current bullish
                bear_potentials.insert(0, (o, i))   # newest at front

            if prev_c > prev_o and c < o:           # prev bullish, current bearish
                bull_potentials.insert(0, (o, i))

        # -------------------------------------------------------------------
        # Step 4a: CISD confirmation — BEARISH (cisd = 1 in Pine)
        #
        # Check newest potential first; if tolerance fails, discard and try
        # the next one. Stop immediately if close is NOT below trigger open.
        #
        # "top":     open of the FIRST candle in the consecutive bearish run
        #            immediately preceding the trigger bar (scanned backward).
        #            Represents where the bearish delivery started from.
        # "highest": max close from trigger bar to now (extent of fake up-move).
        # ratio:     (highest - trigger_open) / (top - trigger_open)
        #            → fraction of the prior bearish range that the up-move covered
        # -------------------------------------------------------------------
        local_cisd = 0
        local_origin_lvl = 0.0
        local_origin_idx = 0

        if bear_potentials:
            inloop = True
            while inloop and bear_potentials:
                trigger_open, trigger_bar = bear_potentials[0]

                if c < trigger_open:
                    # How high did price go from trigger bar to now?
                    highest = float(close_arr[trigger_bar: i + 1].max())

                    # Walk BACKWARD from trigger_bar-1, collecting consecutive
                    # bearish candles. `top` = open of the oldest one found.
                    # Matches Pine: init = bar_index-trigger_bar+1; init+=1
                    # (increasing Pine offset = going further into the past)
                    top = 0.0
                    scan = trigger_bar - 1
                    while scan >= 0:
                        if close_arr[scan] < open_arr[scan]:    # bearish candle
                            top = open_arr[scan]
                            scan -= 1
                        else:
                            break

                    denom = top - trigger_open
                    if top > 0.0 and denom > 1e-10:
                        ratio = (highest - trigger_open) / denom
                        if ratio > tolerence:
                            local_cisd = 1
                            local_origin_lvl = trigger_open
                            local_origin_idx = trigger_bar
                            bear_potentials.clear()
                            inloop = False
                        else:
                            bear_potentials.pop(0)  # discard, try next
                    else:
                        bear_potentials.pop(0)      # degenerate — discard

                else:
                    inloop = False  # close still above trigger, wait

        # -------------------------------------------------------------------
        # Step 4b: CISD confirmation — BULLISH (cisd = 2 in Pine)
        #
        # "bottom":  open of the FIRST candle in the consecutive bullish run
        #            immediately preceding the trigger bar (scanned backward).
        # "lowest":  min close from trigger bar to now (extent of fake down-move).
        # ratio:     (trigger_open - lowest) / (trigger_open - bottom)
        # -------------------------------------------------------------------
        if local_cisd == 0 and bull_potentials:
            inloop = True
            while inloop and bull_potentials:
                trigger_open, trigger_bar = bull_potentials[0]

                if c > trigger_open:
                    lowest = float(close_arr[trigger_bar: i + 1].min())

                    bottom = 0.0
                    scan = trigger_bar - 1
                    while scan >= 0:
                        if close_arr[scan] > open_arr[scan]:    # bullish candle
                            bottom = open_arr[scan]
                            scan -= 1
                        else:
                            break

                    denom = trigger_open - bottom
                    if bottom > 0.0 and denom > 1e-10:
                        ratio = (trigger_open - lowest) / denom
                        if ratio > tolerence:
                            local_cisd = 2
                            local_origin_lvl = trigger_open
                            local_origin_idx = trigger_bar
                            bull_potentials.clear()
                            inloop = False
                        else:
                            bull_potentials.pop(0)
                    else:
                        bull_potentials.pop(0)

                else:
                    inloop = False

        # -------------------------------------------------------------------
        # Step 5: Sweep detection
        #
        # bearish_sweep: bearish CISD + swing HIGH wicked within
        #   liquidity_lookback bars + close now BELOW that wicked level
        # bullish_sweep: bullish CISD + swing LOW wicked within
        #   liquidity_lookback bars + close now ABOVE that wicked level
        #
        # bars_since_* = i - last_wicked_*_bar  (equivalent to ta.barssince)
        # -------------------------------------------------------------------
        local_bear_sweep = False
        local_bull_sweep = False

        if local_cisd == 1:
            bars_since_high = i - last_wicked_high_bar
            if (bars_since_high <= liquidity_lookback
                    and last_wicked_high_level is not None
                    and c < last_wicked_high_level):
                local_bear_sweep = True

        if local_cisd == 2:
            bars_since_low = i - last_wicked_low_bar
            if (bars_since_low <= liquidity_lookback
                    and last_wicked_low_level is not None
                    and c > last_wicked_low_level):
                local_bull_sweep = True

        # Capture state at the last bar
        if i == n - 1:
            last_cisd = local_cisd
            last_origin_lvl = local_origin_lvl
            last_origin_idx = local_origin_idx
            last_bear_sweep = local_bear_sweep
            last_bull_sweep = local_bull_sweep

    # -----------------------------------------------------------------------
    # Build result from last-bar state
    # -----------------------------------------------------------------------
    if last_cisd == 1:
        return {
            "cisd_fired": True,
            "direction": "bearish",
            "origin_level": round(float(last_origin_lvl), 6),
            "origin_index": int(last_origin_idx),
            "sweep": last_bear_sweep,
            "swing_highs": [lvl for lvl, _ in swing_high_levels],
            "swing_lows": [lvl for lvl, _ in swing_low_levels],
        }

    if last_cisd == 2:
        return {
            "cisd_fired": True,
            "direction": "bullish",
            "origin_level": round(float(last_origin_lvl), 6),
            "origin_index": int(last_origin_idx),
            "sweep": last_bull_sweep,
            "swing_highs": [lvl for lvl, _ in swing_high_levels],
            "swing_lows": [lvl for lvl, _ in swing_low_levels],
        }

    return {
        "cisd_fired": False,
        "direction": None,
        "origin_level": None,
        "origin_index": None,
        "sweep": False,
        "swing_highs": [lvl for lvl, _ in swing_high_levels],
        "swing_lows": [lvl for lvl, _ in swing_low_levels],
    }
