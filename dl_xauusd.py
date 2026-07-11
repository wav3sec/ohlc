"""
Download XAUUSD all TFs (M1/M5/M15/H1/H4/D1) from Dukascopy, 2016 to present.
Format: big-endian `>6i`, timestamp = seconds, price/1000 (3 decimal places).
Intraday: per-day .bi5 files; Daily: per-year .bi5 files.
Output: MT5-compatible CSV (timestamp,open,high,low,close,volume).
"""
import os, sys, struct, lzma, urllib.request, time
from datetime import date, datetime, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed

HOST = "www.dukascopy.com"
SYM = "XAUUSD"
OUT = r"D:\ohlc"
DIV = 1000  # XAUUSD = 3 decimal places
WORKERS = 20

TFS = {
    "M1":  ("min_1",  "intraday"),
    "M5":  ("min_5",  "intraday"),
    "M15": ("min_15", "intraday"),
    "H1":  ("hour_1", "intraday"),
    "H4":  ("hour_4", "intraday"),
    "D1":  ("day_1",  "daily"),
}

START = date(2016, 1, 1)
END   = date(2026, 7, 11)

def dl(url):
    for attempt in range(3):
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

def parse_intraday(data, y, m, d):
    """Parse intraday .bi5: big-endian, 24 bytes/record, t=seconds from midnight.
    Field order: timestamp, open, close, low, high (verified: 0/1440 invalid).
    """
    day0 = datetime(y, m, d)
    recs = []
    for i in range(0, len(data) - 23, 24):
        t, o, c, l, h, v = struct.unpack('>6i', data[i:i+24])
        if t < 0 or t > 86400:
            continue
        if o <= 0 or h <= 0 or l <= 0 or c <= 0:
            continue
        ts = (day0 + timedelta(seconds=t)).strftime("%Y-%m-%d %H:%M:%S")
        recs.append(f"{ts},{o/DIV:.3f},{h/DIV:.3f},{l/DIV:.3f},{c/DIV:.3f},{v}\n")
    return recs

def parse_daily(data, year):
    """Parse daily .bi5: big-endian, 24 bytes/record, t=seconds from Jan 1 of year.
    Field order: timestamp, open, close, low, high (verified: 0/366 invalid).
    """
    jan1 = datetime(year, 1, 1)
    recs = []
    for i in range(0, len(data) - 23, 24):
        t, o, c, l, h, v = struct.unpack('>6i', data[i:i+24])
        if t < 0:
            continue
        if o <= 0 or h <= 0 or l <= 0 or c <= 0:
            continue
        ts = (jan1 + timedelta(seconds=t)).strftime("%Y-%m-%d")
        recs.append(f"{ts},{o/DIV:.3f},{h/DIV:.3f},{l/DIV:.3f},{c/DIV:.3f},{v}\n")
    return recs

# ---- Intraday download ----
def dl_intraday_day(d, tf_url):
    url = f"https://{HOST}/datafeed/{SYM}/{d.year}/{d.month:02d}/{d.day:02d}/BID_candles_{tf_url}.bi5"
    raw = dl(url)
    if raw is None:
        return (d, None, 0)
    try:
        dec = lzma.decompress(raw)
    except Exception:
        return (d, None, 0)
    recs = parse_intraday(dec, d.year, d.month, d.day)
    if not recs:
        return (d, None, 0)
    return (d, recs, len(recs))

def gen_days():
    d = START
    while d <= END:
        yield d
        d += timedelta(days=1)

def merge_tmp(tmp_dir, out_path, days):
    total = 0
    with open(out_path, 'w', newline='') as out:
        out.write("timestamp,open,high,low,close,volume\n")
        for d in days:
            tp = os.path.join(tmp_dir, d.isoformat())
            if os.path.exists(tp):
                with open(tp) as fp:
                    content = fp.read()
                    out.write(content)
                    total += content.count('\n')
                os.remove(tp)
    try:
        os.rmdir(tmp_dir)
    except:
        pass
    return total

def process_intraday(tf_label, tf_url, days):
    print(f"\n{'='*50}")
    print(f"  {SYM} {tf_label}")
    print(f"{'='*50}")

    out_path = os.path.join(OUT, f"{SYM}_{tf_label}.csv")
    if os.path.exists(out_path):
        with open(out_path) as f:
            n = sum(1 for _ in f) - 1
        print(f"  EXISTS: {os.path.basename(out_path)} ({n:,} candles)")
        return n

    tmp_dir = os.path.join(OUT, f".tmp_{tf_label}")
    os.makedirs(tmp_dir, exist_ok=True)

    remaining = [d for d in days if not os.path.exists(os.path.join(tmp_dir, d.isoformat()))]
    cached = len(days) - len(remaining)
    if cached:
        print(f"  {cached}/{len(days)} days cached, {len(remaining)} to download")

    if remaining:
        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            fut_map = {pool.submit(dl_intraday_day, d, tf_url): d for d in remaining}
            done = ok = 0
            t0 = time.time()
            for f in as_completed(fut_map):
                done += 1
                d, recs, n = f.result()
                if recs:
                    ok += 1
                    with open(os.path.join(tmp_dir, d.isoformat()), 'w', newline='') as fp:
                        fp.writelines(recs)
                if done % 200 == 0 or done == len(remaining):
                    elapsed = time.time() - t0
                    rate = done / elapsed if elapsed > 0 else 0
                    eta = (len(remaining) - done) / rate if rate > 0 else 0
                    print(f"  {done}/{len(remaining)} days ({ok} OK, {done-ok} empty) | {rate:.0f}d/s | ETA {eta:.0f}s", end="\r")
        print()

    print(f"  Merging...")
    total = merge_tmp(tmp_dir, out_path, days)
    print(f"  -> {os.path.basename(out_path)}: {total:,} candles")
    return total

# ---- Daily download ----
def process_daily(tf_label, tf_url):
    print(f"\n{'='*50}")
    print(f"  {SYM} {tf_label}")
    print(f"{'='*50}")

    out_path = os.path.join(OUT, f"{SYM}_{tf_label}.csv")
    if os.path.exists(out_path):
        with open(out_path) as f:
            n = sum(1 for _ in f) - 1
        print(f"  EXISTS: {os.path.basename(out_path)} ({n:,} candles)")
        return n

    all_recs = []
    for y in range(START.year, END.year + 1):
        url = f"https://{HOST}/datafeed/{SYM}/{y}/BID_candles_{tf_url}.bi5"
        print(f"  Downloading {y}...", end=" ", flush=True)
        raw = dl(url)
        if raw is None:
            print("404")
            continue
        try:
            dec = lzma.decompress(raw)
        except Exception:
            print("decompress failed")
            continue
        recs = parse_daily(dec, y)
        print(f"{len(recs)} candles")
        all_recs.extend(recs)

    with open(out_path, 'w', newline='') as f:
        f.write("timestamp,open,high,low,close,volume\n")
        f.writelines(all_recs)

    print(f"  -> {os.path.basename(out_path)}: {len(all_recs):,} candles")
    return len(all_recs)

def main():
    t0 = time.time()
    os.makedirs(OUT, exist_ok=True)
    days = list(gen_days())
    print(f"Period: {START} to {END} ({len(days)} days)")
    print(f"Timeframes: {', '.join(TFS.keys())}")
    print(f"Output: {OUT}")
    print(f"Workers: {WORKERS}")

    # CLI: python dl_xauusd.py M5  (run single TF)
    tfs = TFS.items()
    if len(sys.argv) > 1:
        arg = sys.argv[1].upper()
        if arg in TFS:
            tfs = [(arg, TFS[arg])]
        else:
            print(f"Unknown TF: {arg}. Choose from: {', '.join(TFS.keys())}")
            return

    totals = {}
    for tf_label, (tf_url, tf_type) in tfs:
        if tf_type == "daily":
            totals[tf_label] = process_daily(tf_label, tf_url)
        else:
            totals[tf_label] = process_intraday(tf_label, tf_url, days)

    elapsed = time.time() - t0
    print(f"\n{'='*50}")
    print(f"  DONE in {elapsed/60:.1f} min")
    for tf, n in totals.items():
        print(f"  {tf}: {n:,} candles")
    print(f"{'='*50}")

if __name__ == "__main__":
    main()
