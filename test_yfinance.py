import yfinance as yf
from datetime import datetime, timedelta, timezone

print("Testing yfinance for NKE...")
t = yf.Ticker("NKE")

print("Fetching earnings_dates...")
df = t.earnings_dates
if df is not None:
    print(df.head(5))
else:
    print("earnings_dates returned None")

print("\nFetching news...")
news = t.news
if news:
    print(f"Got {len(news)} news items")
    print("First item:", news[0].get("title", "no title") if news else "none")
else:
    print("No news returned")
