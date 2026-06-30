import os
from dotenv import load_dotenv

load_dotenv()

CAPITAL_API_KEY: str = os.getenv("CAPITAL_API_KEY", "")
CAPITAL_EMAIL: str = os.getenv("CAPITAL_EMAIL", "")
CAPITAL_PASSWORD: str = os.getenv("CAPITAL_PASSWORD", "")
CAPITAL_ACCOUNT_ID: str = os.getenv("CAPITAL_ACCOUNT_ID", "")
CAPITAL_BASE_URL: str = os.getenv(
    "CAPITAL_BASE_URL",
    "https://demo-api-capital.backend-capital.com",
)

# Minimum pre-market/open gap % for a beat stock to qualify for the dynamic watchlist.
# Set to 0 to disable gap filtering (all beats go to watchlist regardless of gap).
MIN_GAP_PCT: float = float(os.getenv("MIN_GAP_PCT", "2.0"))

# Spread gate — fallback defaults used when no per-epic baseline exists yet.
# Once >= 10 samples are recorded for an epic, adaptive thresholds based on
# that symbol's own spread distribution take over (see app/spread_baseline.py).
# Override via .env: MAX_SPREAD_PCT=0.25  MAX_SPREAD_ATR_RATIO=0.30
MAX_SPREAD_PCT: float = float(os.getenv("MAX_SPREAD_PCT", "0.15"))
MAX_SPREAD_ATR_RATIO: float = float(os.getenv("MAX_SPREAD_ATR_RATIO", "0.20"))

# Default watchlist — Capital.com epic codes for liquid US stocks.
# Override by setting WATCH_LIST env var as comma-separated string.
_env_list = os.getenv("WATCH_LIST", "")
WATCH_LIST: list[str] = (
    [e.strip() for e in _env_list.split(",") if e.strip()]
    if _env_list
    else ["AAPL", "MSFT", "NVDA", "TSLA", "AMZN", "META", "GOOGL", "AMD"]
)
