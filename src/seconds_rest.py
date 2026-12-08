"""Regular-session (09:30-16:00 ET) 1-second bars from Massive REST for tickers that are NOT in the
D:\\massive-seconds mirror (index ETFs, extra universe members). One request per ticker-day.
Output: data/prices/seconds/<T>/<YYYY-MM-DD>.csv.gz with t(ms),c,v ; resumable (existing files skipped,
empty days written as header-only). Key: MASSIVE_API_KEY from /home/box/secrets/massive.env (never logged)."""
import os, sys, gzip, json, time, threading, datetime as dt, requests
from zoneinfo import ZoneInfo
from concurrent.futures import ThreadPoolExecutor
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data/prices/seconds")
ET = ZoneInfo("America/New_York")


def key():
    for l in open("/home/box/secrets/massive.env"):
        if l.startswith("MASSIVE_API_KEY="):
            return l.split("=", 1)[1].strip().strip('"').strip("'")


K = key(); LOCK = threading.Lock(); NEXT = [0.0]


def fetch(t, d):
    p = os.path.join(OUT, t, f"{d}.csv.gz")
    if os.path.exists(p):
        return 0
    day = dt.date.fromisoformat(d)
    a = int(dt.datetime(day.year, day.month, day.day, 9, 30, tzinfo=ET).timestamp() * 1000)
    b = int(dt.datetime(day.year, day.month, day.day, 16, 0, tzinfo=ET).timestamp() * 1000) - 1
    url = f"https://api.massive.com/v2/aggs/ticker/{t}/range/1/second/{a}/{b}"
    rows = []
    params = {"adjusted": "false", "sort": "asc", "limit": 50000, "apiKey": K}
    while url:
        for i in range(8):
            with LOCK:
                w = NEXT[0] - time.time()
                if w > 0: time.sleep(w)
                NEXT[0] = time.time() + 0.125
            try:
                r = requests.get(url, params=params, timeout=120)
            except Exception:
                time.sleep(2 ** i); continue
            if r.status_code == 200: break
            if r.status_code in (429, 500, 502, 503, 504): time.sleep(min(60, 2 ** i)); continue
            raise RuntimeError(f"{t} {d} HTTP {r.status_code}")
        j = r.json()
        rows += [(x["t"], x["c"], x.get("v", 0)) for x in j.get("results") or []]
        url = j.get("next_url"); params = {"apiKey": K}
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".part"
    with gzip.open(tmp, "wt") as f:
        f.write("t,c,v\n")
        for x in rows: f.write(f"{x[0]},{x[1]},{x[2]}\n")
    os.replace(tmp, p)
    return len(rows)


def main(tickers, start="2021-12-09", end="2026-12-07"):
    days = [l.strip() for l in open(os.path.join(ROOT, "src/massive_trading_days.txt")) if start <= l.strip() <= end]
    jobs = [(t, d) for t in tickers for d in days]
    n = 0
    with ThreadPoolExecutor(6) as ex:
        for _ in ex.map(lambda a: fetch(*a), jobs):
            n += 1
            if n % 500 == 0: print(dt.datetime.now().isoformat(timespec="seconds"), n, "/", len(jobs), flush=True)
    print("done", len(jobs), flush=True)


if __name__ == "__main__":
    main(sys.argv[1].split(","), *sys.argv[2:])
