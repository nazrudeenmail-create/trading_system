import json
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Query

from app.clients.capital_client import CapitalClient
from app.config import MIN_GAP_PCT
from app.scanners import earnings_beat
from app.scanners.premarket_filter import filter_gaps

router = APIRouter(prefix="/scanner", tags=["scanners"])

_BEATS_CACHE_PATH = Path("data/cache/earnings_beats.json")


@router.get("/earnings-beat")
def earnings_beat_scan(
    lookback_days: int = Query(
        default=2,
        ge=1,
        le=7,
        description="Calendar days back (default 2 = today + yesterday's AMC reporters)",
    ),
    min_beat_pct: float = Query(
        default=3.0,
        ge=0.0,
        le=100.0,
        description="Minimum EPS beat % to qualify",
    ),
    min_gap_pct: float = Query(
        default=MIN_GAP_PCT,
        ge=0.0,
        le=50.0,
        description="Minimum pre-market/open gap % to qualify (0 = skip gap filter)",
    ),
    resolve_timing: bool = Query(
        default=True,
        description="Run news-lookup for TAS/TNS tickers to resolve BMO/AMC",
    ),
):
    """
    Full pre-market pipeline:
      1. Scan Yahoo Finance earnings calendar (lookback_days back from today)
      2. Filter to EPS beats tradeable on Capital.com
      3. Check yfinance pre-market / open gap for each beat ticker
      4. Return only tickers with abs(gap) >= min_gap_pct
      5. Save result to data/cache/earnings_beats.json (read by /watchlist)

    Run this each morning before market open.
    The watchlist endpoint will use this cache to build its dynamic epic list.
    """
    client = CapitalClient()
    client.login()
    try:
        beat_results = earnings_beat.scan(
            client=client,
            lookback_days=lookback_days,
            min_beat_pct=min_beat_pct,
            resolve_unknown_timing=resolve_timing,
        )
    finally:
        client.logout()

    # Apply pre-market gap filter (uses yfinance — no Capital.com call needed)
    if min_gap_pct > 0 and beat_results:
        gap_filtered = filter_gaps(beat_results, min_gap_pct=min_gap_pct)
    else:
        # gap filter disabled or nothing to filter
        gap_filtered = [{**r, "beat": True} for r in beat_results]

    # Write cache so the watchlist picks up these epics automatically
    _write_beats_cache(gap_filtered)

    return {
        "count": len(gap_filtered),
        "params": {
            "lookback_days": lookback_days,
            "min_beat_pct": min_beat_pct,
            "min_gap_pct": min_gap_pct,
        },
        "beats_before_gap_filter": len(beat_results),
        "results": gap_filtered,
    }


def _write_beats_cache(results: list[dict]) -> None:
    """Persist gap-filtered beat results to disk for the watchlist to consume."""
    _BEATS_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "written_at": datetime.now(tz=timezone.utc).isoformat(),
        "results": results,
    }
    _BEATS_CACHE_PATH.write_text(
        json.dumps(payload, indent=2, default=str),
        encoding="utf-8",
    )
