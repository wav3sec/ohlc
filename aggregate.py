"""
Aggregate XAUUSD M1 CSV into M5/M15/H1/H4 MT5-compatible CSVs.
Reads M1 once, updates all TFs simultaneously via OHLC grouping.

TF definitions:
  M5  = 5 min bars  (truncate minute to floor 5)
  M15 = 15 min bars (truncate minute to floor 15)
  H1  = 60 min bars (on the hour)
  H4  = 4-hour bars (00-03, 04-07, 08-11, 12-15, 16-19, 20-23)
"""
import os, csv
from datetime import datetime, timedelta

M1_PATH = r"D:\ohlc\XAUUSD_M1.csv"
OUT_DIR = r"D:\ohlc"

# (label, minute_window)
TFS = [("M5", 5), ("M15", 15), ("H1", 60), ("H4", 240)]


def floor_minute(dt, window):
    """Round dt down to the nearest `window`-minute boundary."""
    total = dt.hour * 60 + dt.minute
    floored = (total // window) * window
    return dt.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(minutes=floored)


def main():
    print(f"Reading: {M1_PATH}")
    m1_size = os.path.getsize(M1_PATH)
    print(f"  Size: {m1_size / 1e6:.1f} MB")

    # Open output files
    out = {}
    wr = {}
    for label, _ in TFS:
        p = os.path.join(OUT_DIR, f"XAUUSD_{label}.csv")
        f = open(p, 'w', newline='')
        w = csv.writer(f)
        w.writerow(["timestamp", "open", "high", "low", "close", "volume"])
        out[label] = f
        wr[label] = w

    # Current bar state: key, open, high, low, close, volume
    cur_key = {}
    cur_o = {}
    cur_h = {}
    cur_l = {}
    cur_c = {}
    cur_v = {}

    total = 0
    skipped = 0
    t0 = datetime.now()

    with open(M1_PATH, 'r') as f:
        reader = csv.reader(f)
        next(reader)  # skip header

        for row in reader:
            total += 1
            if len(row) < 6:
                skipped += 1
                continue

            try:
                o = float(row[1])
                h = float(row[2])
                l = float(row[3])
                c = float(row[4])
                v = int(float(row[5]))
            except (ValueError, IndexError):
                skipped += 1
                continue

            try:
                dt_ts = datetime.strptime(row[0].strip(), "%Y-%m-%d %H:%M:%S")
            except ValueError:
                skipped += 1
                continue

            for label, window in TFS:
                bk = floor_minute(dt_ts, window)

                if bk == cur_key.get(label):
                    # Same bar — update
                    if o < cur_o[label]: cur_o[label] = o
                    if h > cur_h[label]: cur_h[label] = h
                    if l < cur_l[label]: cur_l[label] = l
                    cur_c[label] = c
                    cur_v[label] += v
                else:
                    # Flush previous bar if exists
                    if cur_key.get(label) is not None:
                        wr[label].writerow([
                            cur_key[label].strftime("%Y-%m-%d %H:%M:%S"),
                            f"{cur_o[label]:.3f}", f"{cur_h[label]:.3f}",
                            f"{cur_l[label]:.3f}", f"{cur_c[label]:.3f}",
                            cur_v[label]
                        ])
                    # Start new bar
                    cur_key[label] = bk
                    cur_o[label] = o
                    cur_h[label] = h
                    cur_l[label] = l
                    cur_c[label] = c
                    cur_v[label] = v

            if total % 500000 == 0:
                elapsed = (datetime.now() - t0).total_seconds()
                rate = total / elapsed if elapsed > 0 else 0
                print(f"  {total:,} rows ({rate:.0f} r/s)", end="\r")

    # Flush remaining bars
    for label, _ in TFS:
        if cur_key.get(label) is not None:
            wr[label].writerow([
                cur_key[label].strftime("%Y-%m-%d %H:%M:%S"),
                f"{cur_o[label]:.3f}", f"{cur_h[label]:.3f}",
                f"{cur_l[label]:.3f}", f"{cur_c[label]:.3f}",
                cur_v[label]
            ])
        out[label].close()

    elapsed = (datetime.now() - t0).total_seconds()
    print(f"\nDone in {elapsed:.0f}s")
    print(f"Rows: {total:,}, skipped: {skipped}")

    for label, _ in TFS:
        p = os.path.join(OUT_DIR, f"XAUUSD_{label}.csv")
        with open(p) as f:
            n = sum(1 for _ in f) - 1
        print(f"  XAUUSD_{label}.csv: {n:,} candles ({os.path.getsize(p)/1e6:.1f} MB)")


if __name__ == "__main__":
    main()
