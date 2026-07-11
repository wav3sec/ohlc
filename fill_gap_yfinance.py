"""Fill the 2026-06-11..2026-07-10 gap in M1/M5/M15/H1/H4 CSVs using yfinance GC=F.

Strategy:
- yfinance 1m: last 7 days only → appends 2026-07-04..2026-07-10 to M1
- yfinance 5m/15m/60m: last 60 days → appends 2026-06-11..2026-07-10 to M5/M15/H1
- H4: aggregate yfinance 60m → H4 (4-hour buckets: 00-03, 04-07, 08-11, 12-15, 16-19, 20-23 UTC)
- M1 will have a 23-day gap (2026-06-11..2026-07-03) unfillable from public sources
- Note: yfinance GC=F is COMEX Gold FUTURES, not XAU/USD spot. Expect ~$0.5-$5 bias vs Dukascopy spot.
"""
import os
import sys
import time
import yfinance as yf
import pandas as pd
from datetime import date, datetime, timedelta
from pathlib import Path

OUT = Path(r"D:\ohlc")
GAP_START = datetime(2026, 6, 11)   # day after last Dukascopy M1 candle
M1_GAP_END = datetime(2026, 7, 3)   # last day not covered by yfinance 1m
TODAY = datetime.combine(date.today(), datetime.min.time())
print(f"Today: {TODAY.date()}")
print(f"Gap to fill: {GAP_START.date()} .. {TODAY.date()}")
print(f"M1 limited: {date.today() - timedelta(days=7)} .. {TODAY.date()}")


def fetch(interval, period):
    """Fetch yfinance data with retry."""
    for attempt in range(3):
        try:
            df = yf.download("GC=F", period=period, interval=interval,
                             progress=False, auto_adjust=False)
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = df.columns.get_level_values(0)
            df = df.reset_index()
            df.columns = [str(c).strip().lower() for c in df.columns]
            date_col = next(c for c in df.columns if c in ("date", "datetime"))
            df = df.rename(columns={date_col: "ts"})
            if "close" not in df.columns and "adj close" in df.columns:
                df["close"] = df["adj close"]
            df["ts"] = pd.to_datetime(df["ts"]).dt.tz_localize(None) if df["ts"].dt.tz else pd.to_datetime(df["ts"])
            return df
        except Exception as e:
            print(f"  attempt {attempt+1} failed: {e}")
            time.sleep(2)
    return pd.DataFrame()


def to_csv_rows(df, tf, fmt):
    """Convert yfinance df to (timestamp, open, high, low, close, volume) rows.
    fmt: 'date' for D1, 'datetime' for intraday.
    """
    df = df.dropna(subset=["open", "high", "low", "close"]).copy()
    rows = []
    for _, r in df.iterrows():
        if fmt == "date":
            ts = r["ts"].strftime("%Y-%m-%d")
        else:
            ts = r["ts"].strftime("%Y-%m-%d %H:%M:%S")
        o, h, l, c = r["open"], r["high"], r["low"], r["close"]
        v = int(r.get("volume", 0) or 0)
        rows.append(f"{ts},{o:.3f},{h:.3f},{l:.3f},{c:.3f},{v}")
    return rows


def append_to_csv(csv_path, rows):
    """Append rows to CSV (skip header if present, dedup by timestamp)."""
    if not rows:
        return 0
    # Read existing
    with open(csv_path, "r", encoding="utf-8") as f:
        existing_lines = f.readlines()
    header = None
    if existing_lines and existing_lines[0].startswith("timestamp"):
        header = existing_lines[0]
        existing_ts = set()
        for line in existing_lines[1:]:
            if "," in line:
                existing_ts.add(line.split(",", 1)[0])
    else:
        existing_ts = set()
    added = 0
    new_lines = []
    for row in rows:
        ts = row.split(",", 1)[0]
        if ts not in existing_ts:
            new_lines.append(row + "\n")
            existing_ts.add(ts)
            added += 1
    if new_lines:
        with open(csv_path, "a", encoding="utf-8") as f:
            f.writelines(new_lines)
    return added


def get_csv_last_date(csv_path):
    """Get the last timestamp in a CSV (header-aware)."""
    with open(csv_path, "r", encoding="utf-8") as f:
        lines = f.readlines()
    for line in reversed(lines):
        if line.strip() and not line.startswith("timestamp"):
            return line.split(",", 1)[0].strip()
    return None


# === 1m: M1 fill (last 7 days only) ===
print("\n[1/4] Fetching 1m for M1 fill (last 7 days)...")
df_1m = fetch("1m", "7d")
if not df_1m.empty:
    df_1m = df_1m[df_1m["ts"] >= datetime(2026, 7, 4)]
    rows = to_csv_rows(df_1m, "M1", "datetime")
    added = append_to_csv(OUT / "XAUUSD_M1.csv", rows)
    print(f"  M1: fetched {len(df_1m)} candles, appended {added} new")
else:
    print("  M1: fetch failed")

# === 5m: M5 fill (60 days, trim to gap_start) ===
print("\n[2/4] Fetching 5m for M5 fill...")
df_5m = fetch("5m", "60d")
if not df_5m.empty:
    df_5m = df_5m[df_5m["ts"] >= GAP_START]
    rows = to_csv_rows(df_5m, "M5", "datetime")
    added = append_to_csv(OUT / "XAUUSD_M5.csv", rows)
    print(f"  M5: fetched {len(df_5m)} candles, appended {added} new (gap: {GAP_START.date()}..{TODAY.date()})")
else:
    print("  M5: fetch failed")

# === 15m: M15 fill ===
print("\n[3/4] Fetching 15m for M15 fill...")
df_15m = fetch("15m", "60d")
if not df_15m.empty:
    df_15m = df_15m[df_15m["ts"] >= GAP_START]
    rows = to_csv_rows(df_15m, "M15", "datetime")
    added = append_to_csv(OUT / "XAUUSD_M15.csv", rows)
    print(f"  M15: fetched {len(df_15m)} candles, appended {added} new")
else:
    print("  M15: fetch failed")

# === 60m: H1 fill + H4 aggregate ===
print("\n[4/4] Fetching 60m for H1 fill + H4 aggregate...")
df_60m = fetch("60m", "60d")
if not df_60m.empty:
    df_60m_h1 = df_60m[df_60m["ts"] >= GAP_START]
    rows = to_csv_rows(df_60m_h1, "H1", "datetime")
    added = append_to_csv(OUT / "XAUUSD_H1.csv", rows)
    print(f"  H1: fetched {len(df_60m_h1)} candles, appended {added} new")

    # H4: aggregate 60m into 4-hour buckets
    # Use yfinance 60m for the full 60 days (covers 2026-05-12..today) and keep existing Dukascopy-aggregated H4
    # before 2026-06-11
    h4_path = OUT / "XAUUSD_H4.csv"
    existing_h4_end = get_csv_last_date(h4_path)
    print(f"  H4: existing ends at {existing_h4_end}")

    # Aggregate 60m into 4-hour windows
    df_60m_sorted = df_60m.sort_values("ts").copy()
    df_60m_sorted["h4_key"] = df_60m_sorted["ts"].dt.floor("4h")
    agg = df_60m_sorted.groupby("h4_key").agg(
        open=("open", "first"),
        high=("high", "max"),
        low=("low", "min"),
        close=("close", "last"),
        volume=("volume", "sum"),
    ).reset_index().rename(columns={"h4_key": "ts"})

    # Only emit rows that are at or after GAP_START
    agg = agg[agg["ts"] >= GAP_START]
    rows_h4 = to_csv_rows(agg, "H4", "datetime")
    added_h4 = append_to_csv(h4_path, rows_h4)
    print(f"  H4: aggregated {len(agg)} bars from 60m, appended {added_h4} new")
else:
    print("  H1/H4: fetch failed")

# === Final verification ===
print("\n=== Final state ===")
for f in ["XAUUSD_M1.csv", "XAUUSD_M5.csv", "XAUUSD_M15.csv", "XAUUSD_H1.csv", "XAUUSD_H4.csv", "XAUUSD_D1.csv"]:
    p = OUT / f
    if p.exists():
        last = get_csv_last_date(p)
        sz = p.stat().st_size
        with open(p, "r", encoding="utf-8") as fp:
            n = sum(1 for _ in fp) - 1
        print(f"  {f:20s} {n:>12,} rows  {sz/1e6:>7.1f} MB  last={last}")
    else:
        print(f"  {f:20s} MISSING")
