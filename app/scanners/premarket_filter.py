"""
Pre-Market Gap Filter
=====================
Takes the list of earnings beat results and filters down to only tickers
showing a significant price gap (pre-market or at open) versus the previous close.

Why this step exists:
  Capital.com only provides data from regular market open (09:30 ET).
  We cannot detect whether a stock gapped on earnings using Capital.com alone.
  yfinance provides preMarketPrice (before 09:30) and regularMarketOpen (after),
  so we use it here purely as a gap scanner — NOT for indicator data.

Gap calculation:
  Priority:
    1. preMarketPrice    vs previousClose  → source="premarket"  (4am–9:30am ET)
    2. regularMarketOpen vs previousClose  → source="open"       (9:30am+ ET)
    3. regularMarketPrice vs previousClose → source="current"    (fallback)

  gap_pct = (gap_price − prev_close) / prev_close × 100
  Both gap-up (positive) and gap-down (negative) qualify if abs(gap_pct) ≥ threshold.
    Gap-up  → long setup (price ran on earnings beat)
    Gap-down → potential short despite beat (revenue miss, weak guidance, etc.)
"""

import logging
import time

import yfinance as yf

logger = logging.getLogger(__name__)

_INTER_TICKER_DELAY = 0.25  # seconds between yfinance calls


def get_gap(ticker: str) -> dict:
    """
    Get the pre-market or at-open gap for a single ticker.

    Returns:
        {
            "ticker":     str,
            "gap_pct":    float | None,   # positive=gap up, negative=gap down
            "gap_price":  float | None,   # price used for calculation
            "prev_close": float | None,
            "source":     "premarket" | "open" | "current" | None,
        }
    """
    try:
        info = yf.Ticker(ticker).info
        prev_close = (
            info.get("previousClose")
            or info.get("regularMarketPreviousClose")
        )
        if not prev_close or prev_close <= 0:
            return _no_gap(ticker)

        # 1. Pre-market price (available before 09:30 ET)
        pre_price = info.get("preMarketPrice")
        if pre_price and pre_price > 0:
            return _gap_result(ticker, pre_price, prev_close, "premarket")

        # 2. Today's official open (available after 09:30 ET)
        open_price = info.get("regularMarketOpen")
        if open_price and open_price > 0:
            return _gap_result(ticker, open_price, prev_close, "open")

        # 3. Current market price (fallback — reflects intraday movement too)
        current = info.get("regularMarketPrice") or info.get("currentPrice")
        if current and current > 0:
            return _gap_result(ticker, current, prev_close, "current")

        return _no_gap(ticker)

    except Exception as exc:
        logger.debug(
            "premarket_filter: get_gap failed for %s — %s", ticker, exc)
        return _no_gap(ticker)


def filter_gaps(
    beat_results: list[dict],
    min_gap_pct: float = 2.0,
) -> list[dict]:
    """
    Filter a list of earnings beat results to only those showing a significant gap.

    Adds gap fields to each qualifying result:
        gap_pct, gap_price, prev_close, gap_source, gap_direction ("up" | "down")

    Args:
        beat_results: Output from earnings_beat.scan() — list of beat dicts.
        min_gap_pct:  Minimum absolute gap % to qualify (default 2.0%).

    Returns:
        Filtered list sorted by abs(gap_pct) descending.
        Empty list if no tickers qualify.
    """
    if not beat_results:
        return []

    qualified = []

    for result in beat_results:
        ticker = result.get("ticker", "")
        if not ticker:
            continue

        gap_data = get_gap(ticker)
        gap_pct = gap_data.get("gap_pct")

        if gap_pct is None:
            logger.debug(
                "premarket_filter: %s — no gap data available", ticker)
            time.sleep(_INTER_TICKER_DELAY)
            continue

        if abs(gap_pct) < min_gap_pct:
            logger.debug(
                "premarket_filter: %s gap %.2f%% < min %.1f%% — skipped",
                ticker, gap_pct, min_gap_pct,
            )
            time.sleep(_INTER_TICKER_DELAY)
            continue

        enriched = {
            **result,
            "beat": True,   # explicit flag for beat_confirm.evaluate()
            "gap_pct": round(gap_pct, 2),
            "gap_price": gap_data["gap_price"],
            "prev_close": gap_data["prev_close"],
            "gap_source": gap_data["source"],
            "gap_direction": "up" if gap_pct > 0 else "down",
        }
        qualified.append(enriched)
        logger.info(
            "premarket_filter: %s QUALIFIED — gap %.2f%% (%s) beat=%.1f%%",
            ticker, gap_pct, gap_data["source"], result.get("beat_pct", 0),
        )
        time.sleep(_INTER_TICKER_DELAY)

    qualified.sort(key=lambda x: abs(x["gap_pct"]), reverse=True)
    return qualified


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _gap_result(ticker, gap_price, prev_close, source):
    gap_pct = (gap_price - prev_close) / prev_close * 100
    return {
        "ticker": ticker,
        "gap_pct": round(gap_pct, 4),
        "gap_price": round(gap_price, 4),
        "prev_close": round(prev_close, 4),
        "source": source,
    }


def _no_gap(ticker):
    return {
        "ticker": ticker,
        "gap_pct": None,
        "gap_price": None,
        "prev_close": None,
        "source": None,
    }
