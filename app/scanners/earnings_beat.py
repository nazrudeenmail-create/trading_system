import json
import logging
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Optional
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf

if TYPE_CHECKING:
    from app.clients.capital_client import CapitalClient

logger = logging.getLogger(__name__)

ET = ZoneInfo("America/New_York")

_CACHE_DIR = Path("data/cache")
_CAPITAL_CACHE_FILE = _CACHE_DIR / "capital_markets_shares.json"
_CACHE_TTL_HOURS = 24

_EARNINGS_KEYWORDS = {"earn", "result", "quarter",
                      "eps", "revenue", "q1", "q2", "q3", "q4"}


# ---------------------------------------------------------------------------
# Step 1: Yahoo earnings calendar  (yfinance 1.4.x Calendars API)
# ---------------------------------------------------------------------------

def get_yahoo_earnings_calendar(
    date_from: date,
    date_to: date,
    max_results: int = 500,
) -> pd.DataFrame:
    """
    Pull the earnings calendar from Yahoo Finance for a date range.

    Returns a DataFrame indexed by Symbol with columns:
        Company, Marketcap, Event Name, Event Start Date,
        Timing (BMO/AMC/TAS/TNS), EPS Estimate, Reported EPS, Surprise(%)
    """
    cal = yf.Calendars()
    frames: list[pd.DataFrame] = []
    offset = 0
    page_size = 100

    while offset < max_results:
        df = cal.get_earnings_calendar(
            start=date_from,
            end=date_to,
            limit=min(page_size, max_results - offset),
            offset=offset,
            filter_most_active=False,
            force=True,
        )
        if df is None or df.empty:
            break
        frames.append(df)
        if len(df) < page_size:
            break  # reached last page
        offset += page_size

    if not frames:
        return pd.DataFrame()

    combined = pd.concat(frames)
    return combined[~combined.index.duplicated(keep="first")]


# ---------------------------------------------------------------------------
# Step 2: Capital.com tradeable SHARES list  (24-hour file cache)
# ---------------------------------------------------------------------------

def _load_capital_cache() -> Optional[dict]:
    if not _CAPITAL_CACHE_FILE.exists():
        return None
    try:
        cached = json.loads(_CAPITAL_CACHE_FILE.read_text(encoding="utf-8"))
        fetched_at = datetime.fromisoformat(cached["fetched_at"])
        age = datetime.now(tz=timezone.utc) - fetched_at
        if age < timedelta(hours=_CACHE_TTL_HOURS):
            return cached
    except Exception:
        pass
    return None


def get_capital_shares(client: "CapitalClient") -> dict[str, dict]:
    """
    Return {epic: market_info} for every Capital.com SHARES instrument.

    Fetches all markets (no server-side type filter available), filters locally
    to instrumentType == 'SHARES', and caches the result for 24 hours.
    """
    _CACHE_DIR.mkdir(parents=True, exist_ok=True)

    cached = _load_capital_cache()
    if cached:
        markets = cached["markets"]
        logger.info(
            "Capital markets: %d SHARES loaded from cache", len(markets))
        return {m["epic"]: m for m in markets}

    logger.info("Capital markets: fetching full market list from API...")
    if not client.cst:
        client.login()

    data = client._get("/api/v1/markets")
    all_markets = data.get("markets", [])
    shares = [m for m in all_markets if m.get("instrumentType") == "SHARES"]

    logger.info(
        "Capital markets: %d total → %d SHARES — writing cache", len(
            all_markets), len(shares)
    )
    _CAPITAL_CACHE_FILE.write_text(
        json.dumps({"fetched_at": datetime.now(
            tz=timezone.utc).isoformat(), "markets": shares}),
        encoding="utf-8",
    )
    return {m["epic"]: m for m in shares}


# ---------------------------------------------------------------------------
# Step 3: Timing classification + TAS/TNS resolution
# ---------------------------------------------------------------------------

def _classify_timing(timing_raw: str) -> str:
    """
    Map the Yahoo Finance Timing field to our standard bucket.

    Yahoo values:
        BMO  – Before Market Open   → known, pass through
        AMC  – After Market Close   → known, pass through
        TAS  – Time Not Supplied    → unknown, needs resolution
        TNS  – Time Not Supplied    → unknown, needs resolution
    """
    t = (timing_raw or "").strip().upper()
    if t == "BMO":
        return "BMO"
    if t == "AMC":
        return "AMC"
    return "UNKNOWN"  # TAS / TNS — Yahoo doesn't know the call time


def _resolve_timing_via_news(symbol: str, earnings_dt: datetime) -> str:
    """
    Fallback for TAS/TNS tickers: find the earnings news article timestamp
    and classify as BMO / AMC / INTRADAY based on ET market hours.
    Returns 'UNKNOWN' if no matching article is found.
    """
    try:
        news = yf.Ticker(symbol).news or []
    except Exception:
        return "UNKNOWN"

    if earnings_dt.tzinfo is None:
        earnings_dt = earnings_dt.replace(tzinfo=timezone.utc)

    window_start = earnings_dt - timedelta(hours=12)
    window_end = earnings_dt + timedelta(hours=36)

    best_dt: Optional[datetime] = None
    best_delta: Optional[float] = None

    for article in news:
        # yfinance 1.4.x wraps content in a nested dict
        content = article.get("content") if isinstance(
            article.get("content"), dict) else {}
        title = (content.get("title") or article.get("title") or "").lower()

        # Parse publication timestamp (new or old yfinance format)
        pub_str = content.get("pubDate") or content.get("publishedAt")
        pub_ts = article.get("providerPublishTime")

        if pub_str:
            try:
                pub_dt = datetime.fromisoformat(pub_str.replace("Z", "+00:00"))
            except Exception:
                continue
        elif pub_ts:
            pub_dt = datetime.fromtimestamp(pub_ts, tz=timezone.utc)
        else:
            continue

        if not (window_start <= pub_dt <= window_end):
            continue

        if not any(kw in title for kw in _EARNINGS_KEYWORDS):
            continue

        delta = abs((pub_dt - earnings_dt).total_seconds())
        if best_delta is None or delta < best_delta:
            best_delta = delta
            best_dt = pub_dt

    if not best_dt:
        return "UNKNOWN"

    dt_et = best_dt.astimezone(ET)
    h, m = dt_et.hour, dt_et.minute
    if (h, m) < (9, 30):
        return "BMO"
    if (h, m) >= (16, 0):
        return "AMC"
    return "INTRADAY"


# ---------------------------------------------------------------------------
# Main scanner
# ---------------------------------------------------------------------------

def scan(
    client: "CapitalClient",
    lookback_days: int = 2,
    min_beat_pct: float = 3.0,
    resolve_unknown_timing: bool = True,
) -> list[dict]:
    """
    Scan the Yahoo Finance earnings calendar for stocks that beat EPS estimates
    and are tradeable on Capital.com.

    Args:
        client:                  Authenticated CapitalClient instance.
        lookback_days:           Days back from today (default 2 = today + yesterday AMC).
        min_beat_pct:            Minimum EPS beat % to qualify (default 3%).
        resolve_unknown_timing:  Run news-lookup for TAS/TNS tickers (default True).

    Returns:
        List of qualifying candidates sorted by beat_pct descending.
    """
    date_to = date.today()
    date_from = date_to - timedelta(days=lookback_days - 1)

    logger.info(
        "Earnings Beat scan: %s → %s | min_beat=%.1f%%", date_from, date_to, min_beat_pct
    )

    # --- Step 1: Yahoo earnings calendar ---
    logger.info("Fetching Yahoo earnings calendar...")
    calendar_df = get_yahoo_earnings_calendar(date_from, date_to)

    if calendar_df.empty:
        logger.warning("Empty earnings calendar returned")
        return []

    logger.info("Calendar: %d total entries", len(calendar_df))

    # Keep only rows where actual EPS has been reported
    reported = calendar_df[calendar_df["Reported EPS"].notna()].copy()
    logger.info("Already reported: %d entries", len(reported))

    if reported.empty:
        return []

    # --- Step 2: Capital.com cross-reference ---
    logger.info("Loading Capital.com SHARES list...")
    capital_shares = get_capital_shares(client)
    logger.info("Capital.com: %d SHARES instruments", len(capital_shares))

    tradeable = reported[reported.index.isin(capital_shares.keys())].copy()
    logger.info(
        "Tradeable on Capital.com: %d of %d reported", len(
            tradeable), len(reported)
    )

    if tradeable.empty:
        return []

    # --- Step 3: Beat filter + timing ---
    results: list[dict] = []

    for symbol, row in tradeable.iterrows():
        try:
            actual = float(row["Reported EPS"])
            estimated = row.get("EPS Estimate")

            if pd.isna(estimated):
                continue
            estimated = float(estimated)
            if estimated == 0:
                continue

            beat_pct = (actual - estimated) / abs(estimated) * 100
            if beat_pct < min_beat_pct:
                continue

            timing_raw = str(row.get("Timing", ""))
            timing = _classify_timing(timing_raw)

            if timing == "UNKNOWN" and resolve_unknown_timing:
                earnings_dt = row.get("Event Start Date")
                if hasattr(earnings_dt, "to_pydatetime"):
                    earnings_dt = earnings_dt.to_pydatetime()
                if earnings_dt:
                    timing = _resolve_timing_via_news(symbol, earnings_dt)

            epic = capital_shares[symbol].get("epic", symbol)
            surprise = row.get("Surprise(%)")

            results.append({
                "ticker": symbol,
                "epic": epic,
                "beat": True,          # explicit flag consumed by beat_confirm.evaluate()
                "company": row.get("Company", ""),
                "beat_pct": round(beat_pct, 2),
                "actual_eps": round(actual, 4),
                "estimated_eps": round(estimated, 4),
                "surprise_pct": round(float(surprise), 2) if not pd.isna(surprise) else None,
                "earnings_date": (
                    row["Event Start Date"].strftime("%Y-%m-%d")
                    if not pd.isna(row.get("Event Start Date"))
                    else None
                ),
                "timing": timing,
                "timing_raw": timing_raw,
            })

            logger.debug("  BEAT: %s +%.1f%% (%s)", symbol, beat_pct, timing)

        except Exception as exc:
            logger.debug("  SKIP %s: %s", symbol, exc)
            continue

    results.sort(key=lambda x: x["beat_pct"], reverse=True)
    logger.info(
        "Earnings Beat scan complete: %d qualifying stocks", len(results))
    return results
