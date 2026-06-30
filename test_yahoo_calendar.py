"""
Final calendar API test — all columns, date range, pagination.
"""
from datetime import date, timedelta
import yfinance as yf

today = date.today()
yesterday = today - timedelta(days=1)
cal = yf.Calendars()

print(f"=== Full calendar: {yesterday} to {today}, limit=100 ===")
df = cal.get_earnings_calendar(
    start=yesterday, end=today, limit=100, filter_most_active=False)
print(f"Shape: {df.shape}")
print(f"Columns: {list(df.columns)}")
print(f"Index name: {df.index.name}")
print()
print(df.to_string())
print()
print("=== Value counts for startdatetimetype (if present) ===")
if "startdatetimetype" in df.columns:
    print(df["startdatetimetype"].value_counts())
elif "Event Start Date" in df.columns:
    print("Event Start Date sample:", df["Event Start Date"].head(3).tolist())
    print("(startdatetimetype not in renamed columns — checking raw)")
