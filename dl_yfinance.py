"""Fetch GC=F (Gold futures, USD) from yfinance.
- Cross-check vs Dukascopy D1 2016-2025
- Append 2026 rows to D1 CSV in existing ISO format
- Save full yfinance D1 as separate file
"""
import yfinance as yf
import pandas as pd
from pathlib import Path

OUT = Path(r"D:\ohlc")
D1_CSV = OUT / "XAUUSD_D1.csv"

# Fetch
print("Fetching GC=F (Gold futures) 2016-present...")
df = yf.download("GC=F", start="2016-01-01", progress=False, auto_adjust=False)
print(f"  rows: {len(df)}, range: {df.index.min().date()} to {df.index.max().date()}")

# Flatten multi-index cols (yfinance returns ticker level)
if isinstance(df.columns, pd.MultiIndex):
    df.columns = df.columns.get_level_values(0)
df = df.reset_index()
df.columns = [str(c).strip().lower() for c in df.columns]

# Map date col
date_col = next(c for c in df.columns if c in ("date", "datetime"))
df = df.rename(columns={date_col: "date"})
# Pick close (Adj Close may be present)
if "close" not in df.columns and "adj close" in df.columns:
    df["close"] = df["adj close"]

df["date"] = pd.to_datetime(df["date"]).dt.tz_localize(None) if df["date"].dt.tz else pd.to_datetime(df["date"])
df = df[["date", "open", "high", "low", "close", "volume"]].dropna(subset=["open", "high", "low", "close"])
df = df.sort_values("date").reset_index(drop=True)
print(f"  cleaned: {len(df)} rows")
print(df.tail(3).to_string())

# Save full yfinance for reference
yf_csv = OUT / "XAUUSD_D1_yfinance.csv"
df_out = df.copy()
df_out["date"] = df_out["date"].dt.strftime("%Y-%m-%d %H:%M:%S")
df_out.to_csv(yf_csv, index=False)
print(f"\nSaved: {yf_csv} ({yf_csv.stat().st_size:,} bytes)")

# === Cross-check with Dukascopy D1 ===
print("\n=== Cross-check vs Dukascopy D1 ===")
duk = pd.read_csv(D1_CSV)
print(f"Dukascopy rows: {len(duk)} ({duk.iloc[0,0]} to {duk.iloc[-1,0]})")
duk["date"] = pd.to_datetime(duk["timestamp"])
duk["date_only"] = duk["date"].dt.date

common = sorted(set(duk["date_only"]) & set(df["date"].dt.date))
print(f"Overlapping trading days: {len(common)}")
print("First 10 + last 5 comparisons (date | duk_close | yf_close | diff):")
for d in (common[:10] + common[-5:]):
    dr = duk[duk["date_only"] == d]
    yr = df[df["date"].dt.date == d]
    if len(dr) and len(yr):
        dc = float(dr["close"].iloc[0])
        yc = float(yr["close"].iloc[0])
        print(f"  {d}: duk={dc:9.2f}  yf={yc:9.2f}  diff={yc-dc:+7.2f}")

# === Append 2026 rows ===
print("\n=== Appending 2026 rows ===")
df_2026 = df[df["date"].dt.year >= 2026].copy()
print(f"2026 rows from yfinance: {len(df_2026)}")
# Format timestamp to match Dukascopy style (date-only for D1)
df_2026["timestamp"] = df_2026["date"].dt.strftime("%Y-%m-%d")
out_cols = ["timestamp", "open", "high", "low", "close", "volume"]
df_2026 = df_2026[out_cols].copy()
for c in ("open", "high", "low", "close"):
    df_2026[c] = df_2026[c].round(3)
df_2026["volume"] = df_2026["volume"].fillna(0).astype("int64")

# Append to existing
existing = pd.read_csv(D1_CSV)
print(f"Existing D1 rows: {len(existing)} (last date: {existing['timestamp'].iloc[-1]})")
combined = pd.concat([existing, df_2026], ignore_index=True)
# Deduplicate by timestamp (in case of any overlap on year boundary)
combined = combined.drop_duplicates(subset=["timestamp"], keep="last").reset_index(drop=True)
combined.to_csv(D1_CSV, index=False)
print(f"New D1 rows: {len(combined)} (last date: {combined['timestamp'].iloc[-1]})")
print(f"Saved: {D1_CSV} ({D1_CSV.stat().st_size:,} bytes)")
