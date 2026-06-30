"""
Watchlist Pipeline Runner
=========================
End-to-end pipeline for Phase 5 (Basic Watchlist Output).

For each epic in the watchlist:
  1. Fetch 5-min candles from Capital.com
  2. Compute ATR (for spread gate sizing)
  3. Check spread (spread_calculator)
  4. Run CISD-Confirm strategy
  5. Run Beat & Confirm strategy (if an earnings beat is cached for this epic)
  6. Return the higher-confidence signal, or None if neither fires

Returns a list of signal dicts sorted by confidence (desc), ready to serve
via the /watchlist API route or print for manual validation.

Earnings beat cache:
  If data/cache/earnings_beats.json exists (written by the Phase 2 scanner),
  beat_result is loaded from there. Otherwise beat_confirm is skipped silently.
  Cache is keyed by epic code.
"""

import json
import logging
import time
from pathlib import Path

import pandas as pd

from app.clients.capital_client import CapitalClient
from app.config import WATCH_LIST
from app.indicators import atr as atr_indicator
from app.indicators import vwap as vwap_indicator
from app.indicators import ema as ema_indicator
from app.indicators import rsi as rsi_indicator
from app.indicators import volume as vol_indicator
from app import spread_calculator, spread_baseline
from app.strategies import cisd_confirm, beat_confirm

logger = logging.getLogger(__name__)

_BEATS_CACHE_PATH = Path("data/cache/earnings_beats.json")
_MIN_BARS = 55          # beat_confirm needs 55; cisd_confirm needs 25
_CANDLE_BARS = 200      # how many 5-min bars to fetch per epic (~16 h window)
_INTER_EPIC_DELAY = 0.3  # seconds between epics to respect Capital.com rate limits


def run_monitoring(
    client: CapitalClient,
    epics: list[str] | None = None,
) -> list[dict]:
    """
    Monitoring mode — always returns ALL candidates from the pre-market scan
    (or static WATCH_LIST if no cache), with live indicator readings.

    Every row is always visible. The 'status' field shows:
      'signal'         — strategy fired, entry ready
      'watching'       — in watchlist, no signal yet
      'spread_blocked' — spread too wide right now
      'no_data'        — Capital.com returned insufficient candle data

    Returns list sorted by: signal rows first, then by abs(gap_pct) desc.
    """
    beats = _load_beats_cache()

    # Prune spread samples older than 3 days (lightweight housekeeping)
    spread_baseline.prune_old()

    if epics is None:
        if beats:
            epics = list(beats.keys())
            logger.info(
                "watchlist: monitoring mode — %d earnings-beat epics", len(epics))
        else:
            epics = WATCH_LIST
            logger.info(
                "watchlist: monitoring fallback — %d static epics", len(epics))

    rows: list[dict] = []

    for epic in epics:
        try:
            row = _analyse_epic_monitoring(epic, client, beats)
            rows.append(row)
        except Exception as exc:
            logger.warning("watchlist: error monitoring %s — %s", epic, exc)
            rows.append(_no_data_row(epic, beats.get(epic, {})))
        time.sleep(_INTER_EPIC_DELAY)

    # Signal rows first, then by abs gap descending
    rows.sort(key=lambda r: (
        0 if r["status"] == "signal" else 1,
        -abs(r.get("gap_pct") or 0),
    ))
    return rows


def _analyse_epic_monitoring(epic: str, client: CapitalClient, beats: dict) -> dict:
    """
    Full indicator scan for one epic — always returns a dict regardless of signal.
    """
    beat_data = beats.get(epic, {})

    # 1. Fetch candles
    raw = client.get_candles(
        epic, resolution="MINUTE_5", max_points=_CANDLE_BARS)
    df = CapitalClient.parse_candles_to_df(raw)

    if df is None or len(df) < 25:
        return _no_data_row(epic, beat_data)

    close = float(df["close"].iloc[-1])

    # 2. Indicators
    atr_r = atr_indicator.calculate(df, length=14)
    vwap_r = vwap_indicator.calculate(df, anchor="session")
    ema_r = ema_indicator.calculate(df, periods=[21, 50])
    rsi_r = rsi_indicator.calculate(df, length=14)
    vol_r = vol_indicator.calculate(df, period=20)

    # 3. Spread (adaptive — uses per-epic baseline if >= 10 samples available)
    baseline = spread_baseline.get_baseline(epic)
    spread_r = spread_calculator.check(
        epic, atr_r["value"], client, baseline=baseline)
    # Log this sample so the baseline improves over time
    spread_baseline.record(
        epic, spread_r["spread_pct"], spread_r["spread_atr_ratio"])

    # 4. CISD state (always compute — shows if fired even when spread blocked)
    from app.indicators import cisd as cisd_indicator
    cisd_r = cisd_indicator.calculate(df)

    base = {
        "epic": epic,
        "beat_pct": beat_data.get("beat_pct"),
        "gap_pct": beat_data.get("gap_pct"),
        "gap_direction": beat_data.get("gap_direction"),
        "bars": len(df),
        "last_close": round(close, 4),
        "atr": round(atr_r["value"], 4),
        "spread_pct": spread_r["spread_pct"],
        "spread_tradeable": spread_r["tradeable"],
        "spread_adaptive": spread_r["adaptive"],
        "spread_threshold": spread_r["eff_max_spread_pct"],
        "vwap_position": vwap_r["price_position"],
        "vwap_distance_pct": round(vwap_r["distance_pct"], 2),
        "ema_trend": ema_r["trend"],
        "rsi": round(rsi_r["value"], 1),
        "rel_vol": round(vol_r["rel_vol"], 2),
        "cisd_fired": cisd_r["cisd_fired"],
        "cisd_direction": cisd_r["direction"],
        # strategy fields (filled below if signal fires)
        "signal": False,
        "strategy": None,
        "direction": None,
        "entry_price": None,
        "stop_loss": None,
        "target": None,
        "risk_reward": None,
        "confidence": 0,
        "reason": None,
        "status": "spread_blocked" if not spread_r["tradeable"] else "watching",
        "analysed_at": pd.Timestamp.utcnow().isoformat(),
    }

    if not spread_r["tradeable"]:
        base["reason"] = spread_r["reason"]
        return base

    # 5. Run strategies
    if beat_data.get("beat") and len(df) >= 55:
        try:
            beat_sig = beat_confirm.evaluate(epic, df, beat_data, spread_r)
            if beat_sig["signal"]:
                base.update({k: beat_sig[k] for k in (
                    "signal", "strategy", "direction", "entry_price",
                    "stop_loss", "target", "risk_reward", "confidence", "reason"
                )})
                base["status"] = "signal"
                return base
        except Exception as exc:
            logger.debug(
                "watchlist monitor: beat_confirm error %s — %s", epic, exc)

    cisd_sig = cisd_confirm.evaluate(epic, df, spread_r)
    if cisd_sig["signal"]:
        base.update({k: cisd_sig[k] for k in (
            "signal", "strategy", "direction", "entry_price",
            "stop_loss", "target", "risk_reward", "confidence", "reason"
        )})
        base["status"] = "signal"
    else:
        base["reason"] = cisd_sig["reason"]

    return base


def _no_data_row(epic: str, beat_data: dict) -> dict:
    return {
        "epic": epic, "beat_pct": beat_data.get("beat_pct"),
        "gap_pct": beat_data.get("gap_pct"), "gap_direction": beat_data.get("gap_direction"),
        "bars": 0, "last_close": None, "atr": None, "spread_pct": None,
        "spread_tradeable": False, "vwap_position": None, "vwap_distance_pct": None,
        "ema_trend": None, "rsi": None, "rel_vol": None,
        "cisd_fired": False, "cisd_direction": None,
        "signal": False, "strategy": None, "direction": None, "entry_price": None,
        "stop_loss": None, "target": None, "risk_reward": None, "confidence": 0,
        "reason": "no Capital.com data", "status": "no_data",
        "analysed_at": pd.Timestamp.utcnow().isoformat(),
    }


def run(
    client: CapitalClient,
    epics: list[str] | None = None,
) -> list[dict]:
    """
    Run the full analysis pipeline for each epic.

    Epic selection (when epics not explicitly passed):
      1. If data/cache/earnings_beats.json exists (written by /scanner/earnings-beat):
           Use ONLY the gap-filtered earnings beat epics as the dynamic watchlist.
           These are the stocks that beat earnings AND gapped significantly.
      2. Otherwise (no earnings today or scanner not yet run):
           Fall back to the static WATCH_LIST from config.

    Args:
        client: Authenticated CapitalClient instance.
        epics:  Override epic list. Omit to use dynamic / fallback logic above.

    Returns:
        List of signal dicts (only entries where signal=True),
        sorted by confidence descending.
        Each dict also contains an "analysed_at" ISO timestamp.
    """
    beats = _load_beats_cache()

    if epics is None:
        if beats:
            epics = list(beats.keys())
            logger.info(
                "watchlist: dynamic mode — %d earnings-beat epics from cache",
                len(epics),
            )
        else:
            epics = WATCH_LIST
            logger.info(
                "watchlist: static mode — %d epics (no beats cache today)",
                len(epics),
            )

    candidates: list[dict] = []

    for epic in epics:
        try:
            result = _analyse_epic(epic, client, beats)
            if result is not None:
                candidates.append(result)
        except Exception as exc:
            logger.warning("watchlist: skipping %s — %s", epic, exc)

        time.sleep(_INTER_EPIC_DELAY)

    candidates.sort(key=lambda s: s["confidence"], reverse=True)
    return candidates


def analyse_one(
    epic: str,
    client: CapitalClient,
) -> dict:
    """
    Run the full pipeline for a single epic.
    Returns the signal dict (signal may be True or False).
    Raises on API or data errors so callers can surface them.
    """
    beats = _load_beats_cache()
    result = _analyse_epic(epic, client, beats)
    if result is None:
        # Return a structured "no signal" response for the single-epic route
        return {
            "epic": epic,
            "strategy": None,
            "signal": False,
            "direction": None,
            "entry_price": None,
            "stop_loss": None,
            "target": None,
            "risk_reward": None,
            "confidence": 0,
            "filters_passed": [],
            "filters_failed": [],
            "reason": "no signal from either strategy",
            "analysed_at": pd.Timestamp.utcnow().isoformat(),
        }
    return result


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _analyse_epic(
    epic: str,
    client: CapitalClient,
    beats: dict,
) -> dict | None:
    """
    Full pipeline for one epic. Returns the best signal dict or None.
    """
    # 1. Fetch candles
    raw = client.get_candles(
        epic, resolution="MINUTE_5", max_points=_CANDLE_BARS)
    df = CapitalClient.parse_candles_to_df(raw)

    if df is None or len(df) < _MIN_BARS:
        logger.debug("watchlist: %s — not enough bars (%s)",
                     epic, len(df) if df is not None else 0)
        return None

    # 2. ATR for spread sizing
    atr_result = atr_indicator.calculate(df, length=14)

    # 3. Spread gate (adaptive — uses per-epic baseline if >= 10 samples available)
    baseline = spread_baseline.get_baseline(epic)
    spread_result = spread_calculator.check(
        epic, atr_result["value"], client, baseline=baseline)
    spread_baseline.record(
        epic, spread_result["spread_pct"], spread_result["spread_atr_ratio"])

    # 4. CISD-Confirm (runs on any stock, no earnings dependency)
    cisd_signal = cisd_confirm.evaluate(epic, df, spread_result)

    # 5. Beat & Confirm (only when earnings beat data is available for this epic)
    beat_signal = None
    beat_data = beats.get(epic)
    if beat_data is not None:
        try:
            beat_signal = beat_confirm.evaluate(
                epic, df, beat_data, spread_result)
        except Exception as exc:
            logger.debug(
                "watchlist: beat_confirm failed for %s — %s", epic, exc)

    # 6. Collect signals that fired, pick highest confidence
    fired = [s for s in [cisd_signal, beat_signal]
             if s is not None and s.get("signal")]
    if not fired:
        return None

    best = max(fired, key=lambda s: s["confidence"])
    best["analysed_at"] = pd.Timestamp.utcnow().isoformat()
    return best


def _load_beats_cache() -> dict:
    """
    Load earnings beat cache from disk.
    Returns empty dict if file doesn't exist, is malformed, or is from a previous day.

    Cache format written by /scanner/earnings-beat:
        { "written_at": "...", "results": [ {"epic": ..., "beat": true, ...}, ... ] }
    """
    if not _BEATS_CACHE_PATH.exists():
        return {}
    try:
        with open(_BEATS_CACHE_PATH, "r") as f:
            payload = json.load(f)

        # Handle new format (written by updated scanner route)
        if isinstance(payload, dict) and "results" in payload:
            results = payload["results"]
        elif isinstance(payload, list):
            results = payload
        else:
            return {}

        return {
            item.get("epic") or item.get("ticker", ""): item
            for item in results
            if item.get("beat")
        }
    except Exception as exc:
        logger.warning("watchlist: could not load beats cache — %s", exc)
        return {}
