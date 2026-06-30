import yfinance as yf


def get_ticker_info(ticker: str) -> dict:
    """Return key fundamental fields for a single ticker."""
    t = yf.Ticker(ticker)
    info = t.info
    return {
        "symbol": info.get("symbol"),
        "shortName": info.get("shortName"),
        "eps_trailing": info.get("trailingEps"),
        "eps_forward": info.get("forwardEps"),
        "revenue": info.get("totalRevenue"),
        "market_cap": info.get("marketCap"),
        "earnings_timestamp": info.get("earningsTimestamp"),
        "earnings_timestamp_start": info.get("earningsTimestampStart"),
        "earnings_timestamp_end": info.get("earningsTimestampEnd"),
    }


def get_earnings_dates(ticker: str):
    """
    Return the earnings_dates DataFrame for a ticker (yfinance).
    Contains 'Reported EPS', 'Estimated EPS', 'Surprise(%)' per date.
    Returns None if unavailable.
    """
    t = yf.Ticker(ticker)
    try:
        return t.earnings_dates
    except Exception:
        return None


def get_calendar(ticker: str) -> dict | None:
    """
    Return the next earnings event dict for a ticker.
    Keys vary by ticker but typically include 'Earnings Date', 'EPS Estimate', etc.
    Returns None if unavailable.
    """
    t = yf.Ticker(ticker)
    try:
        return t.calendar
    except Exception:
        return None


def get_news(ticker: str) -> list:
    """Return recent news articles for a ticker (list of dicts)."""
    t = yf.Ticker(ticker)
    try:
        return t.news or []
    except Exception:
        return []


def get_history(ticker: str, period: str = "5d", interval: str = "5m"):
    """
    Return OHLCV history as a pandas DataFrame.
    period:   1d, 5d, 1mo, 3mo, 6mo, 1y, 2y, 5y, 10y, ytd, max
    interval: 1m, 2m, 5m, 15m, 30m, 60m, 90m, 1h, 1d, 5d, 1wk, 1mo, 3mo
    """
    t = yf.Ticker(ticker)
    return t.history(period=period, interval=interval)
