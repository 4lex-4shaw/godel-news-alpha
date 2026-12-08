"""Massive (ex-Polygon) 1-second aggregate downloader, per ticker per trading day.

Endpoint: GET https://api.massive.com/v2/aggs/ticker/{T}/range/1/second/{date}/{date}?adjusted=false&limit=50000&sort=asc
(follows next_url if returned). One request per ticker-day normally.

Output layout (append-only):
  <ROOT>/<TICKER>/<YYYY>/<TICKER>_<YYYY-MM-DD>.csv.gz      columns: ticker,t,o,h,l,c,v,vw,n   (t = bar start, unix ms UTC)
  <ROOT>/manifest.csv           ticker,date,rows,bytes,requests,status,downloaded_at   (append)
  <ROOT>/logs/download_YYYYMMDD.log, <ROOT>/logs/progress.json
  <ROOT>/COMPLETE.txt           written when every ticker-day is stored
Files are written to <file>.part-<pid> and moved into place only if the final file does not exist.
Resumable: a ticker-day whose final file exists is skipped. Single-instance lock. Retries with backoff on 429/5xx/network.
Credentials: MASSIVE_API_KEY from <ROOT>/.env (never logged). Stdlib only (no pandas/pyarrow needed).
"""
import argparse, csv, datetime as dt, gzip, io, json, os, sys, threading, time, urllib.error, urllib.parse, urllib.request

TICKERS = ("TTWO ASML LLY "
           "APP RDDT UBER NFLX XYZ DASH GOOG AMZN MSFT META "
           "MRK JNJ ABBV PFE AMGN BMY GILD VTRS VRTX INCY "
           "LRCX AMAT KLAC TER MU MRVL AMD INTC AVGO MCHP").split()
BASE = "https://api.massive.com"
COLS = ["ticker", "t", "o", "h", "l", "c", "v", "vw", "n"]

def now_iso():
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")

def load_env(path):
    d = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8-sig") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    d[k.strip()] = v.strip().strip('"').strip("'")
    return d

class Log:
    def __init__(self, logdir):
        os.makedirs(logdir, exist_ok=True)
        self.logdir = logdir; self.lock = threading.Lock()
    def __call__(self, msg):
        line = f"{now_iso()} {msg}"
        with self.lock:
            with open(os.path.join(self.logdir, f"download_{dt.datetime.now():%Y%m%d}.log"), "a", encoding="utf-8") as f:
                f.write(line + "\n")
            try: print(line, flush=True)
            except Exception: pass

class SingleInstance:
    def __init__(self, path):
        self.f = open(path, "a+")
    def acquire(self):
        try:
            if os.name == "nt":
                import msvcrt
                self.f.seek(0); msvcrt.locking(self.f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            return False

def place_without_overwrite(src, dst):
    if os.name == "nt":
        os.rename(src, dst)          # fails on Windows if dst exists
    else:
        os.link(src, dst); os.unlink(src)

class RateLimiter:
    """Global pacing: at most `rps` request starts per second across threads."""
    def __init__(self, rps):
        self.gap = 1.0 / rps if rps > 0 else 0
        self.lock = threading.Lock(); self.next = 0.0
    def wait(self):
        with self.lock:
            t = time.time()
            if self.next > t:
                time.sleep(self.next - t); t = time.time()
            self.next = t + self.gap

class Downloader:
    def __init__(self, root, key, days, tickers, log, threads=6, rps=8.0, min_free_gb=20):
        self.root, self.key, self.days, self.tickers, self.log = root, key, days, tickers, log
        self.threads, self.min_free_gb = threads, min_free_gb
        self.rl = RateLimiter(rps)
        self.manifest = os.path.join(root, "manifest.csv")
        self.mlock = threading.Lock()
        self.counts = {"ok": 0, "empty": 0, "skipped": 0, "failed": 0, "forbidden": 0}
        self.rows = 0; self.bytes = 0; self.requests = 0
        self.t0 = time.time()
        self.stop = threading.Event()

    def path(self, t, d):
        return os.path.join(self.root, t, d[:4], f"{t}_{d}.csv.gz")

    def http_json(self, url):
        for i in range(8):
            self.rl.wait()
            self.requests += 1
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "massive-seconds-downloader/1.0"})
                with urllib.request.urlopen(req, timeout=120) as r:
                    return json.loads(r.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                if e.code in (401, 403):
                    body = e.read().decode("utf-8", "replace")[:200]
                    raise PermissionError(f"HTTP {e.code}: {body}")
                if e.code in (429, 500, 502, 503, 504):
                    ra = e.headers.get("Retry-After")
                    time.sleep(float(ra) if ra and ra.isdigit() else min(60, 2 ** i)); continue
                raise
            except (urllib.error.URLError, TimeoutError, ConnectionError, json.JSONDecodeError):
                time.sleep(min(60, 2 ** i)); continue
        raise RuntimeError("retries exhausted")

    def fetch_day(self, t, d):
        q = urllib.parse.urlencode({"adjusted": "false", "limit": 50000, "sort": "asc", "apiKey": self.key})
        url = f"{BASE}/v2/aggs/ticker/{urllib.parse.quote(t)}/range/1/second/{d}/{d}?{q}"
        rows, nreq = [], 0
        while url:
            j = self.http_json(url); nreq += 1
            rows.extend(j.get("results") or [])
            nxt = j.get("next_url")
            if nxt:
                sep = "&" if "?" in nxt else "?"
                url = nxt if "apiKey=" in nxt else f"{nxt}{sep}apiKey={self.key}"
            else:
                url = None
        rows.sort(key=lambda r: r["t"])
        return rows, nreq

    def write_csv_gz(self, t, d, rows):
        final = self.path(t, d)
        os.makedirs(os.path.dirname(final), exist_ok=True)
        if os.path.exists(final):
            return "skipped", 0
        part = f"{final}.part-{os.getpid()}-{threading.get_ident()}"
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(COLS)
        for r in rows:
            w.writerow([t] + [r.get(c, "") for c in COLS[1:]])
        with gzip.open(part, "wt", encoding="utf-8", compresslevel=6) as f:
            f.write(buf.getvalue())
        try:
            place_without_overwrite(part, final)
        except (FileExistsError, OSError):
            if os.path.exists(final):
                os.remove(part); return "skipped", 0
            raise
        return "ok", os.path.getsize(final)

    def manifest_append(self, rec):
        with self.mlock:
            new = not os.path.exists(self.manifest)
            with open(self.manifest, "a", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(["ticker", "date", "rows", "bytes", "requests", "status", "downloaded_at"])
                w.writerow(rec)

    def free_gb(self):
        import shutil
        return shutil.disk_usage(self.root).free / 1e9

    def task(self, t, d):
        if self.stop.is_set():
            return
        if os.path.exists(self.path(t, d)):
            self.counts["skipped"] += 1; return
        try:
            rows, nreq = self.fetch_day(t, d)
        except PermissionError as e:
            self.counts["forbidden"] += 1
            self.log(f"FORBIDDEN {t} {d}: {e}")
            self.manifest_append([t, d, 0, 0, 1, "forbidden", now_iso()])
            return
        except Exception as e:
            self.counts["failed"] += 1
            self.log(f"FAILED {t} {d}: {type(e).__name__}: {str(e)[:200]}")
            return
        status, size = self.write_csv_gz(t, d, rows)
        if status == "ok":
            st = "ok" if rows else "empty"
            self.counts[st] += 1; self.rows += len(rows); self.bytes += size
            self.manifest_append([t, d, len(rows), size, nreq, st, now_iso()])
        else:
            self.counts["skipped"] += 1

    def progress(self, total):
        done = sum(1 for t in self.tickers for d in self.days if os.path.exists(self.path(t, d)))
        el = time.time() - self.t0
        p = {"updated_at": now_iso(), "ticker_days_total": total, "ticker_days_done": done,
             "pct": round(100 * done / total, 2) if total else 0, "session_counts": self.counts,
             "session_rows": self.rows, "session_bytes": self.bytes, "session_requests": self.requests,
             "session_elapsed_s": round(el), "free_gb": round(self.free_gb(), 1)}
        with open(os.path.join(self.root, "logs", "progress.json"), "w", encoding="utf-8") as f:
            json.dump(p, f, indent=1)
        return p

    def run(self):
        from concurrent.futures import ThreadPoolExecutor
        tasks = [(t, d) for d in self.days for t in self.tickers]   # day-major: all tickers of a day together
        total = len(tasks)
        todo = [x for x in tasks if not os.path.exists(self.path(*x))]
        self.log(f"start: {len(self.tickers)} tickers x {len(self.days)} days = {total} ticker-days; {len(todo)} to download; threads={self.threads}")
        mon_stop = threading.Event()
        def monitor():
            while not mon_stop.wait(60):
                p = self.progress(total)
                self.log(f"progress {p['ticker_days_done']}/{total} ({p['pct']}%), session {self.counts}, {self.bytes/1e9:.3f} GB")
        threading.Thread(target=monitor, daemon=True).start()
        with ThreadPoolExecutor(self.threads) as ex:
            futs = []
            for x in todo:
                if self.free_gb() < self.min_free_gb:
                    self.log(f"ABORT: free disk {self.free_gb():.1f} GB < {self.min_free_gb} GB"); self.stop.set(); break
                futs.append(ex.submit(self.task, *x))
            for f in futs:
                f.result()
        mon_stop.set()
        p = self.progress(total)
        self.log(f"pass finished: {p['ticker_days_done']}/{total} ({p['pct']}%), session {self.counts}")
        if p["ticker_days_done"] == total:
            with open(os.path.join(self.root, "COMPLETE.txt"), "a", encoding="utf-8") as f:
                f.write(f"{now_iso()} complete: {total} ticker-days\n")
            return 0
        return 1

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--days-file", required=True, help="one YYYY-MM-DD trading day per line")
    ap.add_argument("--start-date", default="2021-12-09")
    ap.add_argument("--end-date", default="2026-12-07")
    ap.add_argument("--tickers", default=",".join(TICKERS))
    ap.add_argument("--threads", type=int, default=6)
    ap.add_argument("--rps", type=float, default=8.0)
    a = ap.parse_args()
    os.makedirs(os.path.join(a.root, "logs"), exist_ok=True)
    log = Log(os.path.join(a.root, "logs"))
    lock = SingleInstance(os.path.join(a.root, "logs", "downloader.lock"))
    if not lock.acquire():
        log("another instance holds the lock; exiting"); return 0
    env = load_env(os.path.join(a.root, ".env"))
    key = env.get("MASSIVE_API_KEY") or os.environ.get("MASSIVE_API_KEY") or env.get("MASSIVE_S3_SECRET_ACCESS_KEY")  # S3 secret == REST key on this account
    if not key:
        log("ABORT: MASSIVE_API_KEY not found in <root>/.env"); return 3
    days = sorted({l.strip() for l in open(a.days_file, encoding="utf-8-sig") if l.strip()})
    days = [d for d in days if a.start_date <= d <= a.end_date]
    tickers = [t.strip().upper() for t in a.tickers.split(",") if t.strip()]
    return Downloader(a.root, key, days, tickers, log, a.threads, a.rps).run()

if __name__ == "__main__":
    sys.exit(main())
