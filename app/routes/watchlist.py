"""
Watchlist Routes
================
GET /watchlist           — run full pipeline for all WATCH_LIST epics
GET /watchlist/{epic}    — run pipeline for a single epic
"""

from fastapi import APIRouter, HTTPException

from app.clients.capital_client import CapitalClient
from app import watchlist as wl_runner

router = APIRouter(prefix="/watchlist", tags=["watchlist"])


def _get_client() -> CapitalClient:
    client = CapitalClient()
    if not client.login():
        raise HTTPException(status_code=503, detail="Capital.com login failed")
    return client


@router.get("")
def get_watchlist():
    """
    Monitoring watchlist — returns ALL candidates from the pre-market scan
    (or static WATCH_LIST if no scan today), with live indicator readings.

    Rows are always visible even when no signal fires.
    'status' field: 'signal' | 'watching' | 'spread_blocked' | 'no_data'
    Signal rows come first, sorted by gap_pct magnitude.
    """
    client = _get_client()
    try:
        rows = wl_runner.run_monitoring(client)
    finally:
        client.logout()

    return {
        "count": len(rows),
        "signals": sum(1 for r in rows if r["status"] == "signal"),
        "candidates": rows,
    }


@router.get("/{epic}")
def get_single_epic(epic: str):
    """
    Run the full pipeline for a single epic and return its analysis result.
    signal=False is returned (not a 404) when no strategy fires.
    """
    epic = epic.upper()
    client = _get_client()
    try:
        result = wl_runner.analyse_one(epic, client)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    finally:
        client.logout()

    return result
