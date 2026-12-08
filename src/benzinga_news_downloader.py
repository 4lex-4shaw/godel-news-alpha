"""Massive "Benzinga News" add-on downloader: GET https://api.massive.com/benzinga/v2/news

Two modes (stdlib only, runs on the box and on Windows):

  tickers  per-ticker full history (default: the 33 study tickers) -> <root>/<TICKER>.jsonl  (append-only)
           state: <state-dir>/benzinga_news_tickers.json (ticker -> done/as_of). Used for the box repo (data/raw/benzinga_news).
  archive  entire archive, all tickers, by calendar month window -> <root>/<YYYY>/<YYYY-MM>.jsonl.gz
           A month file is written to .part and moved into place only when the whole month has been paged, so
           a finished month is never rewritten (append-only); resumable at month granularity.
           The current month is only fetched up to --cutoff (default: today 00:00 UTC) and stored as
           <YYYY-MM>.upto-<cutoff>.jsonl.gz, so a later run can add the rest without touching it.
           manifest.csv (append), logs/progress.json (every 60 s), logs/download_YYYYMMDD.log, COMPLETE.txt.

Each record keeps every API field (benzinga_id, title, teaser, body, tickers, channels, tags, author, url,
images, published, last_updated) plus _pulled_at (and _query_ticker in tickers mode).
Pagination: limit (max 50000) + next_url (cursor); apiKey is appended to next_url.
Key: MASSIVE_API_KEY (or MASSIVE_S3_SECRET_ACCESS_KEY, same value) from <root>/.env, --env-file, or the environment. Never logged.
"""
import argparse, csv, datetime as dt, gzip, json, os, sys, threading, time, urllib.error, urllib.parse, urllib.request

BASE = "https://api.massive.com/benzinga/v2/news"
STUDY = ("TTWO ASML LLY APP RDDT UBER NFLX XYZ DASH GOOG AMZN MSFT META "
         "MRK JNJ ABBV PFE AMGN BMY GILD VTRS VRTX INCY LRCX AMAT KLAC TER MU MRVL AMD INTC AVGO MCHP").split()
FIRST = dt.date(2009, 4, 1)   # docs: records from 2009-04-27

def now_iso(): return dt.datetime.now().astimezone().isoformat(timespec="seconds")
def utc_iso(): return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")

def load_env(*paths):
    d = {}
    for p in paths:
        if p and os.path.exists(p):
            for line in open(p, encoding="utf-8-sig"):
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1); d.setdefault(k.strip(), v.strip().strip('"').strip("'"))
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

class Client:
    def __init__(self, key, rps=5.0):
        self.key = key; self.gap = 1.0 / rps; self.next = 0.0; self.lock = threading.Lock(); self.requests = 0
    def get(self, url):
        for i in range(10):
            with self.lock:
                t = time.time()
                if self.next > t: time.sleep(self.next - t)
                self.next = time.time() + self.gap
            self.requests += 1
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "benzinga-news-downloader/1.0", "Accept-Encoding": "gzip"})
                with urllib.request.urlopen(req, timeout=300) as r:
                    raw = r.read()
                    if r.headers.get("Content-Encoding") == "gzip": raw = gzip.decompress(raw)
                    return json.loads(raw.decode("utf-8"))
            except urllib.error.HTTPError as e:
                if e.code in (401, 403):
                    raise PermissionError(f"HTTP {e.code}: {e.read().decode('utf-8','replace')[:200]}")
                if e.code in (429, 500, 502, 503, 504):
                    ra = e.headers.get("Retry-After")
                    time.sleep(float(ra) if ra and ra.replace('.', '').isdigit() else min(120, 2 ** i)); continue
                raise
            except (urllib.error.URLError, TimeoutError, ConnectionError, json.JSONDecodeError, OSError):
                time.sleep(min(120, 2 ** i)); continue
        raise RuntimeError("retries exhausted")
    def pages(self, params):
        q = dict(params); q["apiKey"] = self.key
        url = BASE + "?" + urllib.parse.urlencode(q)
        while url:
            j = self.get(url)
            yield j.get("results") or []
            nxt = j.get("next_url")
            url = (nxt if "apiKey=" in nxt else nxt + ("&" if "?" in nxt else "?") + "apiKey=" + self.key) if nxt else None

def months(a, b):
    d = a.replace(day=1)
    while d < b:
        n = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        yield d, min(n, b); d = n

# ---------------- tickers mode ----------------
def run_tickers(a, cl, log):
    os.makedirs(a.root, exist_ok=True); os.makedirs(a.state_dir, exist_ok=True)
    sp = os.path.join(a.state_dir, "benzinga_news_tickers.json")
    st = json.load(open(sp)) if os.path.exists(sp) else {}
    cutoff = a.cutoff
    for t in (a.tickers.split(",") if a.tickers else STUDY):
        t = t.strip().upper()
        s = st.get(t, {})
        start = s.get("as_of", FIRST.isoformat())       # incremental: continue from last cutoff
        if s.get("as_of") and s["as_of"] >= cutoff:
            log(f"{t}: up to date ({s['as_of']})"); continue
        n = 0; pt = utc_iso()
        part = os.path.join(a.root, f"{t}.jsonl.part")
        with open(part, "w", encoding="utf-8") as f:
            for res in cl.pages({"tickers": t, "published.gte": start, "published.lt": cutoff, "sort": "published.asc", "limit": a.limit}):
                for r in res:
                    r["_pulled_at"] = pt; r["_query_ticker"] = t
                    f.write(json.dumps(r, ensure_ascii=False) + "\n"); n += 1
        with open(part, encoding="utf-8") as src, open(os.path.join(a.root, f"{t}.jsonl"), "a", encoding="utf-8") as dst:
            for line in src: dst.write(line)
        os.remove(part)
        st[t] = {"as_of": cutoff, "rows_last_pull": n, "pulled_at": pt, "from": start}
        json.dump(st, open(sp, "w"), indent=1)
        log(f"{t}: {n} stories {start} -> {cutoff}")
    return 0

# ---------------- archive mode ----------------
def run_archive(a, cl, log):
    root = a.root
    os.makedirs(os.path.join(root, "logs"), exist_ok=True)
    lock = SingleInstance(os.path.join(root, "logs", "downloader.lock"))
    if not lock.acquire():
        log("another instance holds the lock; exiting"); return 0
    cutoff = dt.date.fromisoformat(a.cutoff)
    wins = list(months(FIRST, cutoff))
    manifest = os.path.join(root, "manifest.csv")
    def fname(m0, m1):
        full = (m1 == (m0.replace(day=28) + dt.timedelta(days=4)).replace(day=1))
        base = f"{m0:%Y-%m}" if full else f"{m0:%Y-%m}.upto-{m1.isoformat()}"
        return os.path.join(root, f"{m0:%Y}", base + ".jsonl.gz")
    stats = {"months_total": len(wins), "rows_session": 0, "bytes_session": 0, "t0": time.time(), "current": None}
    stop = threading.Event()
    def done_count(): return sum(1 for m0, m1 in wins if os.path.exists(fname(m0, m1)))
    def progress():
        dc = done_count(); el = time.time() - stats["t0"]
        p = {"updated_at": now_iso(), "cutoff": a.cutoff, "months_total": len(wins), "months_done": dc,
             "pct": round(100 * dc / len(wins), 2), "current_month": stats["current"],
             "session_rows": stats["rows_session"], "session_bytes": stats["bytes_session"],
             "session_requests": cl.requests, "session_elapsed_s": round(el)}
        tmp = os.path.join(root, "logs", "progress.json.tmp")
        with open(tmp, "w", encoding="utf-8") as f: json.dump(p, f, indent=1)
        os.replace(tmp, os.path.join(root, "logs", "progress.json"))
        return p
    def monitor():
        while not stop.wait(60):
            try:
                p = progress(); log(f"progress {p['months_done']}/{p['months_total']} months, current {p['current_month']}, session rows {p['session_rows']}")
            except Exception as e:
                log(f"progress error {e}")
    threading.Thread(target=monitor, daemon=True).start()
    progress()
    log(f"archive start: {len(wins)} month windows {FIRST} -> {a.cutoff}, {done_count()} already done")
    rc = 0
    for m0, m1 in wins:
        final = fname(m0, m1)
        if os.path.exists(final): continue
        stats["current"] = f"{m0:%Y-%m}"
        os.makedirs(os.path.dirname(final), exist_ok=True)
        part = f"{final}.part-{os.getpid()}"
        n = 0; pt = utc_iso(); first = last = None
        try:
            with gzip.open(part, "wt", encoding="utf-8", compresslevel=6) as f:
                for res in cl.pages({"published.gte": m0.isoformat(), "published.lt": m1.isoformat(), "sort": "published.asc", "limit": a.limit}):
                    for r in res:
                        r["_pulled_at"] = pt
                        f.write(json.dumps(r, ensure_ascii=False) + "\n"); n += 1
                        first = first or r.get("published"); last = r.get("published")
                    stats["rows_session"] += len(res)
        except Exception as e:
            log(f"FAILED {m0:%Y-%m}: {type(e).__name__}: {str(e)[:200]}")
            try: os.remove(part)
            except OSError: pass
            rc = 1; continue
        if os.path.exists(final):
            os.remove(part); continue
        if os.name == "nt": os.rename(part, final)
        else: os.link(part, final); os.unlink(part)
        size = os.path.getsize(final); stats["bytes_session"] += size
        new = not os.path.exists(manifest)
        with open(manifest, "a", newline="", encoding="utf-8") as mf:
            w = csv.writer(mf)
            if new: w.writerow(["file", "window_start", "window_end", "rows", "bytes", "first_published", "last_published", "downloaded_at"])
            w.writerow([os.path.relpath(final, root), m0.isoformat(), m1.isoformat(), n, size, first, last, now_iso()])
        log(f"{m0:%Y-%m}: {n} stories, {size/1e6:.1f} MB")
    stop.set()
    p = progress()
    log(f"pass finished: {p['months_done']}/{p['months_total']} months")
    if p["months_done"] == p["months_total"]:
        with open(os.path.join(root, "COMPLETE.txt"), "a", encoding="utf-8") as f:
            f.write(f"{now_iso()} complete: {p['months_total']} months, cutoff {a.cutoff}\n")
        return 0
    return rc or 1

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["tickers", "archive"])
    ap.add_argument("--root", required=True)
    ap.add_argument("--state-dir", default=None)
    ap.add_argument("--env-file", default=None)
    ap.add_argument("--tickers", default=None)
    ap.add_argument("--cutoff", default=dt.datetime.now(dt.timezone.utc).date().isoformat(), help="exclusive end date (UTC), default today")
    ap.add_argument("--limit", type=int, default=10000)
    ap.add_argument("--rps", type=float, default=5.0)
    a = ap.parse_args()
    a.state_dir = a.state_dir or os.path.join(a.root, "state")
    env = load_env(a.env_file, os.path.join(a.root, ".env"))
    key = env.get("MASSIVE_API_KEY") or os.environ.get("MASSIVE_API_KEY") or env.get("MASSIVE_S3_SECRET_ACCESS_KEY")
    logdir = os.path.join(a.root, "logs") if a.mode == "archive" else os.path.join(a.state_dir, "logs")
    log = Log(logdir)
    if not key: log("ABORT: no MASSIVE_API_KEY"); return 3
    cl = Client(key, a.rps)
    try:
        return run_tickers(a, cl, log) if a.mode == "tickers" else run_archive(a, cl, log)
    except PermissionError as e:
        log(f"ABORT: {e}"); return 3

if __name__ == "__main__":
    sys.exit(main())
