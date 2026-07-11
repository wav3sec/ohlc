"""Extend XAUUSD_M1.csv with 2026-06-11..today from Dukascopy, then re-aggregate.
Appends to M1 only, then runs aggregate.py to refresh M5/M15/H1/H4.
"""
import os, sys, struct, urllib.request, time
from datetime import date, datetime, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed

HOST = "www.dukascopy.com"
SYM = "XAUUSD"
OUT = r"D:\ohlc"
M1 = os.path.join(OUT, "XAUUSD_M1.csv")
DIV = 1000
WORKERS = 20

START = date(2026, 6, 11)  # last day in M1 CSV was 2026-06-10
END   = date.today()
print(f"Extending M1: {START} to {END} ({(END - START).days + 1} days)")


def fetch(url):
    for _ in range(3):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            time.sleep(1)
        except Exception:
            time.sleep(1)
    return None


def fetch_day(d):
    url = f"https://{HOST}/datafeed/{SYM}/{d.year}/{d.month:02d}/{d.day:02d}/BID_candles_min_1.bi5"
    raw = fetch(url)
    if raw is None:
        return d, [], 0
    # big-endian, 24 bytes/rec, field order t,o,c,l,h
    recs = []
    base = datetime(d.year, d.month, d.day)
    for i in range(0, len(raw) - 23, 24):
        t, o, c, l, h, v = struct.unpack('>6i', raw[i:i+24])
        if t < 0 or t > 86400 or o <= 0 or h <= 0 or l <= 0 or c <= 0:
            continue
        ts = (base + timedelta(seconds=t)).strftime("%Y-%m-%d %H:%M:%S")
        recs.append(f"{ts},{o/DIV:.3f},{h/DIV:.3f},{l/DIV:.3f},{c/DIV:.3f},{v}\n")
    return d, recs, len(raw)


def main():
    days = [START + timedelta(days=i) for i in range((END - START).days + 1)]
    print(f"Days to fetch: {len(days)}")
    t0 = time.time()
    new_lines = []
    ok_days = 0
    empty_days = 0
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        futs = {ex.submit(fetch_day, d): d for d in days}
        for fut in as_completed(futs):
            d, recs, n = fut.result()
            if recs:
                ok_days += 1
                new_lines.extend(recs)
            else:
                empty_days += 1
    new_lines.sort()  # ensure chronological order
    dt = time.time() - t0
    print(f"Done in {dt:.1f}s: {ok_days} days OK, {empty_days} empty, {len(new_lines):,} candles")
    if not new_lines:
        print("Nothing to append.")
        return
    # Append to M1 CSV
    with open(M1, 'a', encoding='utf-8') as f:
        f.writelines(new_lines)
    new_size = os.path.getsize(M1)
    print(f"Appended to {M1} -> {new_size / 1e6:.1f} MB")
    # Quick check
    import subprocess
    with open(M1, 'rb') as f:
        f.seek(0, 2)
        f.seek(max(0, f.tell() - 4000), 0)
        tail = f.read().decode('utf-8', errors='replace')
    last_line = [l for l in tail.splitlines() if l and not l.startswith('timestamp')][-1]
    print(f"Last line: {last_line}")


if __name__ == "__main__":
    main()
