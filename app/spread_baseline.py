"""
Spread Baseline
===============
Tracks per-epic spread samples in a local SQLite database and computes
adaptive spread thresholds based on each symbol's own recent spread behaviour.

Instead of a single global MAX_SPREAD_PCT = 0.15%, the spread gate uses:

    eff_max_spread_pct = max(p75_spread_pct, median_spread_pct * 1.5)

This means a stock that normally trades at 0.25% spread won't be permanently
blocked, but an abnormal blowout (news spike, thin pre-market) still gets
caught and rejected.

DB:    data/spread_baseline.db
Table: spread_samples(id, epic, sampled_at, spread_pct, spread_atr_ratio)

Samples are logged on every watchlist poll cycle (once per epic per refresh).
Adaptive mode activates only when >= MIN_SAMPLES rows exist for that epic
within the lookback window (default: last 2 calendar days).  Until then the
spread gate falls back to the global defaults from config.
"""

import sqlite3
import statistics
from datetime import datetime, timezone, timedelta
from pathlib import Path

_DB_PATH = Path("data/spread_baseline.db")

# Minimum samples before we trust the baseline for adaptive gating.
# At one poll per 60 s, 10 samples = ~10 min of market data.
MIN_SAMPLES = 10


def _conn() -> sqlite3.Connection:
    """Open (and initialise) the SQLite database.  Called lazily on each op."""
    _DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(_DB_PATH)
    con.execute("""
        CREATE TABLE IF NOT EXISTS spread_samples (
            id               INTEGER PRIMARY KEY AUTOINCREMENT,
            epic             TEXT    NOT NULL,
            sampled_at       TEXT    NOT NULL,   -- ISO8601 UTC
            spread_pct       REAL    NOT NULL,
            spread_atr_ratio REAL    NOT NULL
        )
    """)
    con.execute(
        "CREATE INDEX IF NOT EXISTS ix_epic_time"
        " ON spread_samples(epic, sampled_at)"
    )
    con.commit()
    return con


def record(
    epic: str,
    spread_pct: float | None,
    spread_atr_ratio: float | None,
) -> None:
    """
    Insert one spread sample for an epic.
    Silently no-ops when either value is None (e.g. unavailable quote).
    """
    if spread_pct is None or spread_atr_ratio is None:
        return
    now = datetime.now(timezone.utc).isoformat()
    with _conn() as con:
        con.execute(
            "INSERT INTO spread_samples(epic, sampled_at, spread_pct, spread_atr_ratio)"
            " VALUES (?, ?, ?, ?)",
            (epic, now, float(spread_pct), float(spread_atr_ratio)),
        )


def get_baseline(epic: str, days: int = 2) -> dict | None:
    """
    Compute spread statistics for an epic from the last ``days`` calendar days.

    Returns ``None`` if fewer than MIN_SAMPLES rows exist — caller should fall
    back to global defaults in that case.

    Returns:
        {
            "epic":             str,
            "median_pct":       float,   # typical spread %
            "p75_pct":          float,   # 75th-percentile spread %
            "median_atr_ratio": float,   # typical spread/ATR
            "p75_atr_ratio":    float,   # 75th-percentile spread/ATR
            "sample_count":     int,
        }
    """
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    with _conn() as con:
        rows = con.execute(
            "SELECT spread_pct, spread_atr_ratio FROM spread_samples"
            " WHERE epic = ? AND sampled_at >= ? ORDER BY sampled_at",
            (epic, cutoff),
        ).fetchall()

    if len(rows) < MIN_SAMPLES:
        return None

    pcts = [r[0] for r in rows]
    ratios = [r[1] for r in rows]

    def _pct(data: list[float], p: float) -> float:
        """Linear-interpolation percentile (like numpy percentile)."""
        data_s = sorted(data)
        n = len(data_s)
        idx = p / 100 * (n - 1)
        lo = int(idx)
        hi = min(lo + 1, n - 1)
        return data_s[lo] + (data_s[hi] - data_s[lo]) * (idx - lo)

    return {
        "epic": epic,
        "median_pct": round(statistics.median(pcts), 6),
        "p75_pct": round(_pct(pcts, 75), 6),
        "median_atr_ratio": round(statistics.median(ratios), 6),
        "p75_atr_ratio": round(_pct(ratios, 75), 6),
        "sample_count": len(rows),
    }


def prune_old(days: int = 3) -> int:
    """
    Delete samples older than ``days`` days.

    Call this once per run_monitoring() invocation as lightweight housekeeping.
    Returns the number of rows deleted.
    """
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    with _conn() as con:
        cur = con.execute(
            "DELETE FROM spread_samples WHERE sampled_at < ?", (cutoff,)
        )
        return cur.rowcount
