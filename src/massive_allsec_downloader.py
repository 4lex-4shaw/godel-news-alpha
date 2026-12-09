r"""Massive 1-second aggregates for the whole US stock/ETP universe, bundled one file per ticker-year.

Endpoint as massive_seconds_downloader.py: GET /v2/aggs/ticker/{T}/range/1/second/{d}/{d}?adjusted=false&limit=50000&sort=asc (+ next_url)
Output (built for Google Drive sync: ~50k files instead of ~12M):
  <ROOT>/bars/<YYYY>/<TICKER>_<YYYY>.csv.gz   columns: ticker,t,o,h,l,c,v,vw,n (t = bar start, unix ms UTC), rows sorted by t,
                                              all trading days of that year concatenated (same row format as D:\massive-seconds)
  <ROOT>/manifest.csv   ticker,year,days,days_with_bars,rows,bytes,requests,reused_days,forbidden_days,status,finished_at (append)
  <ROOT>/logs/download_YYYYMMDD.log, <ROOT>/logs/progress.json, <ROOT>/COMPLETE.txt
Work unit = ticker-year, written to a .part file in --staging (not synced) and moved in only when every day succeeded.
Ticker-days already in --skip-root (per-day files) are read from disk instead of fetched.
Task list (--tasks, gzip): "#days:d1,..." then "tier,ticker,mask" (mask[i]=='1' when traded on day i), in priority order.
Resumable at ticker-year granularity; single-instance lock; keep-alive HTTPS per thread; retries on 429/5xx/network.
Key: MASSIVE_API_KEY from <ROOT>/.env (never logged). Stdlib only.
"""
import argparse, csv, datetime as dt, gzip, http.client, io, json, os, shutil, ssl, sys, threading, time, urllib.parse

HOST = "api.massive.com"
COLS = ["ticker", "t", "o", "h", "l", "c", "v", "vw", "n"]
RESERVED = {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)}

def now_iso():
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")

def load_env(path):
    d = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8-sig") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1); d[k.strip()] = v.strip().strip('"').strip("'")
    return d

class Log:
    def __init__(self, logdir):
        os.makedirs(logdir, exist_ok=True); self.logdir = logdir; self.lock = threading.Lock()
    def __call__(self, msg):
        line = f"{now_iso()} {msg}"
        with self.lock:
            with open(os.path.join(self.logdir, f"download_{dt.datetime.now():%Y%m%d}.log"), "a", encoding="utf-8") as f:
                f.write(line + "\n")
            try: print(line, flush=True)
            except Exception: pass

class SingleInstance:
    def __init__(self, path): self.f = open(path, "a+")
    def acquire(self):
        try:
            if os.name == "nt":
                import msvcrt; self.f.seek(0); msvcrt.locking(self.f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl; fcntl.flock(self.f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            return False

class RateLimiter:
    def __init__(self, rps):
        self.gap = 1.0 / rps if rps > 0 else 0; self.lock = threading.Lock(); self.next = 0.0
    def wait(self):
        with self.lock:
            t = time.time()
            if self.next > t: time.sleep(self.next - t); t = time.time()
            self.next = t + self.gap

def tdir(t):
    return "_" + t if t.upper() in RESERVED else t

def read_done(manifest, out):
    if not os.path.exists(manifest): return
    with open(manifest, encoding="utf-8", newline="") as f:
        r = csv.reader(f); next(r, None)
        for row in r:
            if len(row) >= 6 and row[5] in ("ok", "empty"):
                out.add((row[0], row[1]))

class Downloader:
    def __init__(self, a, key, log):
        self.a, self.key, self.log = a, key, log
        self.root = a.root
        self.rl = RateLimiter(a.rps)
        self.manifest = os.path.join(self.root, "manifest.csv")
        self.mlock = threading.Lock(); self.clock = threading.Lock()
        self.counts = {"units_ok": 0, "units_failed": 0, "days_fetched": 0, "days_reused": 0, "days_forbidden": 0}
        self.rows = self.bytes = self.requests = 0
        self.t0 = time.time(); self.stop = threading.Event()
        self.local = threading.local(); self.ctx = ssl.create_default_context()
        self.staging = a.staging or os.path.join(self.root, "logs", "staging")   # outside the Drive-synced tree
        os.makedirs(self.staging, exist_ok=True)
        self.load_tasks()

    def load_tasks(self):
        with gzip.open(self.a.tasks, "rt", encoding="utf-8") as f:
            self.days = f.readline().strip().split(":", 1)[1].split(",")
            units = []
            for line in f:
                tier, t, m = line.rstrip("\n").split(",")
                if self.a.max_tier and int(tier) > self.a.max_tier: continue
                by = {}
                for i, c in enumerate(m):
                    if c == "1" and self.a.start_date <= self.days[i] <= self.a.end_date:
                        by.setdefault(self.days[i][:4], []).append(self.days[i])
                for y in sorted(by): units.append((int(tier), t, y, by[y]))
        # the plan's 5-year window rolls forward daily, so the oldest year (Dec 2021) goes first for every ticker
        units.sort(key=lambda u: 0 if u[2] == self.a.first_year else 1)
        self.units = units
        self.total = sum(len(u[3]) for u in units)
        self.tier_total, self.tier_done = {}, {}
        for tier, t, y, ds in units:
            self.tier_total[tier] = self.tier_total.get(tier, 0) + len(ds); self.tier_done.setdefault(tier, 0)
            if os.path.exists(self.path(t, y)): self.tier_done[tier] += len(ds)
        self.units_total = len(units)

    def path(self, t, y):
        return os.path.join(self.root, "bars", y, f"{t}_{y}.csv.gz")

    def conn(self, reset=False):
        c = getattr(self.local, "c", None)
        if reset and c is not None:
            try: c.close()
            except Exception: pass
            c = None
        if c is None:
            c = http.client.HTTPSConnection(HOST, timeout=120, context=self.ctx); self.local.c = c
        return c

    def http_json(self, pathq):
        for i in range(8):
            self.rl.wait()
            with self.clock: self.requests += 1
            try:
                c = self.conn()
                c.request("GET", pathq, headers={"User-Agent": "massive-allsec-downloader/1.0", "Accept-Encoding": "gzip", "Connection": "keep-alive"})
                r = c.getresponse(); body = r.read()
                if r.getheader("Content-Encoding", "") == "gzip": body = gzip.decompress(body)
                if r.status == 200: return json.loads(body.decode("utf-8"))
                if r.status in (401, 403): raise PermissionError(f"HTTP {r.status}: {body[:200].decode('utf-8','replace')}")
                if r.status in (429, 500, 502, 503, 504):
                    ra = r.getheader("Retry-After"); time.sleep(float(ra) if ra and ra.isdigit() else min(60, 2 ** i)); continue
                if r.status == 404: return {"results": []}
                raise RuntimeError(f"HTTP {r.status}: {body[:200].decode('utf-8','replace')}")
            except PermissionError:
                raise
            except (http.client.HTTPException, OSError, ValueError):
                self.conn(reset=True); time.sleep(min(60, 2 ** i)); continue
        raise RuntimeError("retries exhausted")

    def fetch_day(self, t, d):
        q = urllib.parse.urlencode({"adjusted": "false", "limit": 50000, "sort": "asc", "apiKey": self.key})
        pq = f"/v2/aggs/ticker/{urllib.parse.quote(t)}/range/1/second/{d}/{d}?{q}"
        rows, nreq = [], 0
        while pq:
            j = self.http_json(pq); nreq += 1
            rows.extend(j.get("results") or [])
            nxt = j.get("next_url")
            if nxt:
                u = urllib.parse.urlsplit(nxt)
                pq = u.path + "?" + (u.query if "apiKey=" in u.query else (u.query + "&" if u.query else "") + "apiKey=" + self.key)
            else:
                pq = None
        rows.sort(key=lambda r: r["t"])
        return [[t] + [r.get(c, "") for c in COLS[1:]] for r in rows], nreq

    def reuse_day(self, t, d):
        if not self.a.skip_root: return None
        p = os.path.join(self.a.skip_root, t, d[:4], f"{t}_{d}.csv.gz")
        if not os.path.exists(p): return None
        with gzip.open(p, "rt", encoding="utf-8", newline="") as f:
            r = csv.reader(f); next(r, None); return [row for row in r]

    def manifest_append(self, rec):
        with self.mlock:
            new = not os.path.exists(self.manifest)
            with open(self.manifest, "a", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                if new: w.writerow(["ticker", "year", "days", "days_with_bars", "rows", "bytes", "requests", "reused_days", "forbidden_days", "status", "finished_at"])
                w.writerow(rec)

    def unit(self, tier, t, y, ds):
        final = self.path(t, y)
        if os.path.exists(final): return
        part = os.path.join(self.staging, f"{t}_{y}.csv.gz.part-{os.getpid()}-{threading.get_ident()}")
        nrows = nreq = reused = withbars = 0; forb = []
        try:
            with gzip.open(part, "wt", encoding="utf-8", newline="", compresslevel=6) as f:
                w = csv.writer(f, lineterminator="\n"); w.writerow(COLS)
                for d in ds:
                    if self.stop.is_set(): raise InterruptedError("stopping")
                    rows = self.reuse_day(t, d)
                    if rows is not None:
                        reused += 1
                        with self.clock: self.counts["days_reused"] += 1
                    else:
                        try:
                            rows, n = self.fetch_day(t, d); nreq += n
                            with self.clock: self.counts["days_fetched"] += 1
                        except PermissionError as e:
                            if "timeframe" not in str(e):   # key/plan problem, not the rolling 5-year edge: stop everything
                                self.log(f"ABORT: auth error {t} {d}: {str(e)[:150]}"); self.autherr = True; self.stop.set()
                                raise InterruptedError("auth")
                            forb.append(d); rows = []
                            with self.clock: self.counts["days_forbidden"] += 1
                            self.log(f"FORBIDDEN {t} {d}: {str(e)[:150]}")
                    w.writerows(rows); nrows += len(rows); withbars += bool(rows)
            os.makedirs(os.path.dirname(final), exist_ok=True)
            if os.path.exists(final): os.remove(part); return
            os.replace(part, final)
        except Exception as e:
            try: os.remove(part)
            except OSError: pass
            if not isinstance(e, InterruptedError):
                with self.clock: self.counts["units_failed"] += 1
                self.log(f"FAILED {t} {y}: {type(e).__name__}: {str(e)[:200]}")
            return
        size = os.path.getsize(final)
        with self.clock:
            self.counts["units_ok"] += 1; self.rows += nrows; self.bytes += size; self.tier_done[tier] += len(ds)
        self.manifest_append([t, y, len(ds), withbars, nrows, size, nreq, reused, ";".join(forb), "ok", now_iso()])

    def progress(self):
        el = time.time() - self.t0
        with self.clock:
            done = sum(self.tier_done.values()); fetched = self.counts["days_fetched"]
            rate = fetched / el if el > 0 else 0; left = self.total - done
            p = {"updated_at": now_iso(), "ticker_days_total": self.total, "ticker_days_done": done,
                 "pct": round(100 * done / self.total, 2) if self.total else 0, "ticker_year_files_total": self.units_total,
                 "tiers": {str(k): {"ticker_days_total": self.tier_total[k], "ticker_days_done": self.tier_done[k]} for k in sorted(self.tier_total)},
                 "session_counts": dict(self.counts), "session_rows": self.rows, "session_bytes": self.bytes,
                 "session_requests": self.requests, "session_elapsed_s": round(el),
                 "session_ticker_days_per_s": round(rate, 2),
                 "eta_hours": round(left / rate / 3600, 1) if rate > 0 else None,
                 "free_gb": round(shutil.disk_usage(self.root).free / 1e9, 1)}
        tmp = os.path.join(self.root, "logs", "progress.json.tmp")
        with open(tmp, "w", encoding="utf-8") as f: json.dump(p, f, indent=1)
        os.replace(tmp, os.path.join(self.root, "logs", "progress.json"))
        return p

    def run(self):
        todo = [u for u in self.units if not os.path.exists(self.path(u[1], u[2]))]
        self.log(f"start: {self.units_total} ticker-years / {self.total} ticker-days; {len(todo)} ticker-years to do; threads={self.a.threads} rps={self.a.rps}")
        it = iter(todo); ilock = threading.Lock(); self.lowdisk = False
        def worker():
            while not self.stop.is_set():
                with ilock: x = next(it, None)
                if x is None: return
                if shutil.disk_usage(self.root).free / 1e9 < self.a.min_free_gb:
                    self.log("ABORT: low disk"); self.lowdisk = True; self.stop.set(); return
                self.unit(*x)
        mon_stop = threading.Event()
        def monitor():
            while not mon_stop.wait(60):
                try:
                    p = self.progress()
                    self.log(f"progress {p['ticker_days_done']}/{self.total} ({p['pct']}%) {p['session_ticker_days_per_s']} td/s eta {p['eta_hours']}h {p['session_counts']} {self.bytes/1e9:.2f} GB")
                except Exception as e:
                    self.log(f"monitor error {e}")
        threading.Thread(target=monitor, daemon=True).start()
        ths = [threading.Thread(target=worker, daemon=True) for _ in range(self.a.threads)]
        for th in ths: th.start()
        for th in ths: th.join()
        mon_stop.set(); p = self.progress()
        self.log(f"pass finished: {p['ticker_days_done']}/{self.total} ({p['pct']}%) {self.counts}")
        if self.lowdisk: return 2
        if getattr(self, 'autherr', False): return 3
        if p["ticker_days_done"] >= self.total and not self.a.max_tier:
            with open(os.path.join(self.root, "COMPLETE.txt"), "a", encoding="utf-8") as f:
                f.write(f"{now_iso()} complete: {self.units_total} ticker-year files, {self.total} ticker-days\n")
            return 0
        return 1

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--tasks", required=True)
    ap.add_argument("--skip-root", default="")
    ap.add_argument("--start-date", default="2021-12-09")
    ap.add_argument("--end-date", default="2026-12-07")
    ap.add_argument("--threads", type=int, default=32)
    ap.add_argument("--rps", type=float, default=60.0)
    ap.add_argument("--min-free-gb", type=float, default=50)
    ap.add_argument("--max-tier", type=int, default=0)
    ap.add_argument("--staging", default="", help="dir for .part files (same volume, not synced); default <root>/logs/staging")
    ap.add_argument("--first-year", default="2021", help="year downloaded first for all tickers (expires first)")
    a = ap.parse_args()
    os.makedirs(os.path.join(a.root, "logs"), exist_ok=True)
    log = Log(os.path.join(a.root, "logs"))
    lock = SingleInstance(os.path.join(a.root, "logs", "downloader.lock"))
    if not lock.acquire(): log("another instance holds the lock; exiting"); return 0
    env = load_env(os.path.join(a.root, ".env"))
    key = env.get("MASSIVE_API_KEY") or os.environ.get("MASSIVE_API_KEY")
    if not key: log("ABORT: MASSIVE_API_KEY not found in <root>/.env"); return 3
    return Downloader(a, key, log).run()

if __name__ == "__main__":
    sys.exit(main())
