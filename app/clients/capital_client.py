import requests
import pandas as pd
from app.config import CAPITAL_API_KEY, CAPITAL_EMAIL, CAPITAL_PASSWORD, CAPITAL_BASE_URL


class CapitalClient:
    """
    Thin wrapper around the Capital.com REST API.

    Auth flow:
      POST /api/v1/session  →  CST + X-SECURITY-TOKEN returned in response headers.
      All subsequent requests include those two tokens as headers.
    """

    def __init__(self):
        self.base_url = CAPITAL_BASE_URL.rstrip("/")
        self.api_key = CAPITAL_API_KEY
        self.email = CAPITAL_EMAIL
        self.password = CAPITAL_PASSWORD
        self.cst: str | None = None
        self.security_token: str | None = None

    # ------------------------------------------------------------------
    # Authentication
    # ------------------------------------------------------------------

    def login(self) -> bool:
        """Start a session. Returns True on success."""
        url = f"{self.base_url}/api/v1/session"
        headers = {
            "X-CAP-API-KEY": self.api_key,
            "Content-Type": "application/json",
        }
        payload = {
            "identifier": self.email,
            "password": self.password,
            "encryptedPassword": False,
        }
        resp = requests.post(url, json=payload, headers=headers, timeout=10)
        resp.raise_for_status()
        self.cst = resp.headers.get("CST")
        self.security_token = resp.headers.get("X-SECURITY-TOKEN")
        return bool(self.cst and self.security_token)

    def logout(self):
        """Close the session."""
        if not self.cst:
            return
        url = f"{self.base_url}/api/v1/session"
        requests.delete(url, headers=self._auth_headers(), timeout=10)
        self.cst = None
        self.security_token = None

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _auth_headers(self) -> dict:
        return {
            "X-CAP-API-KEY": self.api_key,
            "CST": self.cst or "",
            "X-SECURITY-TOKEN": self.security_token or "",
            "Content-Type": "application/json",
        }

    def _get(self, path: str, params: dict | None = None) -> dict:
        url = f"{self.base_url}{path}"
        resp = requests.get(url, headers=self._auth_headers(),
                            params=params, timeout=10)
        resp.raise_for_status()
        return resp.json()

    # ------------------------------------------------------------------
    # Market data
    # ------------------------------------------------------------------

    def get_market(self, epic: str) -> dict:
        """Market details + live snapshot (bid, offer, high, low)."""
        return self._get(f"/api/v1/markets/{epic}")

    def get_spread(self, epic: str) -> float | None:
        """Return current spread (offer - bid) for an epic, or None if unavailable."""
        data = self.get_market(epic)
        snapshot = data.get("snapshot", {})
        bid = snapshot.get("bid")
        offer = snapshot.get("offer")
        if bid is not None and offer is not None:
            return round(offer - bid, 5)
        return None

    def get_candles(
        self,
        epic: str,
        resolution: str = "MINUTE_5",
        max_points: int = 100,
    ) -> dict:
        """
        OHLCV candles for an epic.

        resolution options: MINUTE, MINUTE_5, MINUTE_15, MINUTE_30,
                            HOUR, HOUR_4, DAY, WEEK
        """
        return self._get(
            f"/api/v1/prices/{epic}",
            params={"resolution": resolution, "max": max_points},
        )

    def search_markets(self, term: str, limit: int = 10) -> dict:
        """Search for markets by name or ticker symbol."""
        return self._get("/api/v1/markets", params={"searchTerm": term, "limit": limit})

    def get_all_markets(self) -> dict:
        """
        Return the full list of all available markets (no filter).
        Capital.com does not support server-side type filtering on this endpoint;
        filter locally by instrumentType after calling this.
        """
        return self._get("/api/v1/markets")

    # ------------------------------------------------------------------
    # Candle parsing
    # ------------------------------------------------------------------

    @staticmethod
    def parse_candles_to_df(raw: dict) -> pd.DataFrame | None:
        """
        Convert the raw JSON from get_candles() into a clean OHLCV DataFrame.

        Uses mid-price ((bid + ask) / 2) for open, high, low, close.
        Returns a DataFrame with a DatetimeIndex (UTC) sorted oldest→newest,
        or None if the response contains no price data.
        """
        prices = raw.get("prices")
        if not prices:
            return None

        rows = []
        for bar in prices:
            def mid(field: str) -> float | None:
                b = bar.get(field, {})
                bid = b.get("bid")
                ask = b.get("ask")
                if bid is not None and ask is not None:
                    return (float(bid) + float(ask)) / 2
                val = bid if bid is not None else ask
                return float(val) if val is not None else None

            rows.append({
                "datetime": pd.to_datetime(bar["snapshotTime"]),
                "open": mid("openPrice"),
                "high": mid("highPrice"),
                "low": mid("lowPrice"),
                "close": mid("closePrice"),
                "volume": float(bar.get("lastTradedVolume") or 0),
            })

        df = (
            pd.DataFrame(rows)
            .set_index("datetime")
            .sort_index()
            .dropna(subset=["open", "high", "low", "close"])
        )
        return df if not df.empty else None
