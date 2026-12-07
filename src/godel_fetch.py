"""Resumable, append-only Godel historical-documents puller.

Strategy: walk time windows (default: calendar months) from `start` to now for each
query (a symbol filter or a phrase filter). The list endpoint returns the `limit`
newest docs in a window, so a window that returns a full page (200) is split in half
recursively until every leaf window returns < 200 docs (i.e. is complete).

Output: data/raw/godel/<query_key>/YYYY-MM.jsonl, one line per NEW document id:
  {"fetched_at": <utc iso>, "query": {...}, "doc": {...}}
Never rewrites past lines. Completed windows are logged in data/state/<query_key>.done
so a restart skips them. API key comes from env GODEL_API_KEY or /home/box/secrets/godel.env.
"""
import argparse, datetime as dt, json, os, pathlib, sys, time
import requests

ROOT = pathlib.Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "godel"
STATE = ROOT / "data" / "state"
BASE = "https://api.godelterminal.com/v1-beta/documents"
LIMIT = 200
MIN_GAP = 1.05  # seconds between requests -> stays under 60 req/min/account


def load_key():
    k = os.environ.get("GODEL_API_KEY", "").strip()
    if not k:
        p = pathlib.Path(os.environ.get("GODEL_ENV_FILE", "/home/box/secrets/godel.env"))
        for line in p.read_text().splitlines():
            if line.startswith("GODEL_API_KEY="):
                k = line.split("=", 1)[1].strip().strip("'\"")
    if not k:
        sys.exit("GODEL_API_KEY not found")
    return k


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}Z"


def utcnow():
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)


class Client:
    def __init__(self):
        self.s = requests.Session()
        self.s.headers["Authorization"] = "Bearer " + load_key()
        self.last = 0.0
        self.n = 0

    def get(self, params):
        backoff = 2
        while True:
            wait = MIN_GAP - (time.time() - self.last)
            if wait > 0:
                time.sleep(wait)
            self.last = time.time()
            try:
                r = self.s.get(BASE, params=params, timeout=60)
            except requests.RequestException as e:
                log(f"net error {e!r}; retry in {backoff}s")
                time.sleep(backoff); backoff = min(backoff * 2, 300); continue
            self.n += 1
            if r.status_code == 200:
                return r.json()
            if r.status_code in (429, 500, 502, 503, 504):
                ra = r.headers.get("retry-after") or r.headers.get("x-ratelimit-reset")
                w = max(float(ra) if ra else 0, backoff)
                log(f"HTTP {r.status_code} {r.text[:160]!r}; sleep {w}s")
                time.sleep(w); backoff = min(backoff * 2, 300); continue
            raise RuntimeError(f"HTTP {r.status_code}: {r.text[:500]}")


def log(msg):
    print(f"{utcnow().isoformat(timespec='seconds')}Z {msg}", flush=True)


def query_key(q):
    if "symbols" in q:
        return "sym_" + q["symbols"].replace(":", "_")
    return "phrase_" + "".join(c if c.isalnum() else "_" for c in q["phrase"])[:40] + (
        "_" + q["language"] if "language" in q else "")


def month_windows(start, end):
    t = dt.datetime(start.year, start.month, 1)
    while t < end:
        n = dt.datetime(t.year + (t.month == 12), t.month % 12 + 1, 1)
        yield max(t, start), min(n, end)
        t = n


class Store:
    def __init__(self, key):
        self.dir = RAW / key
        self.dir.mkdir(parents=True, exist_ok=True)
        self.seen = set()
        for f in self.dir.glob("*.jsonl"):
            for line in f.open():
                try:
                    self.seen.add(json.loads(line)["doc"]["id"])
                except Exception:
                    pass
        self.done_f = STATE / f"{key}.done"
        STATE.mkdir(parents=True, exist_ok=True)
        self.done = set(self.done_f.read_text().split()) if self.done_f.exists() else set()

    def add(self, q, docs, fetched_at):
        new = 0
        for d in docs:
            if d["id"] in self.seen:
                continue
            self.seen.add(d["id"])
            with (self.dir / (d["publishedAt"][:7] + ".jsonl")).open("a") as f:
                f.write(json.dumps({"fetched_at": fetched_at, "query": q, "doc": d}, ensure_ascii=False) + "\n")
            new += 1
        return new

    def mark(self, wkey):
        self.done.add(wkey)
        with self.done_f.open("a") as f:
            f.write(wkey + "\n")


def pull_window(c, st, q, a, b, depth=0):
    page = c.get({**q, "from": iso(a), "to": iso(b), "limit": LIMIT})
    items = page.get("items") or []
    if len(items) < LIMIT or (b - a) <= dt.timedelta(seconds=1):
        if len(items) >= LIMIT:
            log(f"WARN full page in 1s window {iso(a)}; some docs may be missed")
        return st.add(q, items, iso(utcnow())), len(items)
    n0 = st.add(q, items, iso(utcnow()))  # keep what we have, then split for completeness
    mid = a + (b - a) / 2
    n1, t1 = pull_window(c, st, q, a, mid, depth + 1)
    n2, t2 = pull_window(c, st, q, mid, b, depth + 1)
    return n0 + n1 + n2, t1 + t2  # t = docs in complete leaf windows


def run(queries, start, end, refresh_days):
    c = Client()
    for q in queries:
        key = query_key(q)
        st = Store(key)
        log(f"== {key} {q} seen={len(st.seen)}")
        for a, b in month_windows(start, end):
            wkey = f"{iso(a)}/{iso(b)}"
            recent = (end - b) < dt.timedelta(days=refresh_days)
            if wkey in st.done and not recent:
                continue
            new, tot = pull_window(c, st, q, a, b)
            log(f"{key} {a:%Y-%m-%d}..{b:%Y-%m-%d} docs={tot} new={new} reqs={c.n}")
            # a window touching 'now' is never complete; only mark fully past windows
            if not recent:
                st.mark(wkey)
    log(f"finished, requests={c.n}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(ROOT / "config" / "targets.json"))
    ap.add_argument("--years", type=float, default=5)
    ap.add_argument("--refresh-days", type=float, default=3,
                    help="re-scan windows ending within N days of now (late-arriving docs)")
    ap.add_argument("--only", help="comma list of query keys to run")
    a = ap.parse_args()
    cfg = json.load(open(a.config))
    queries = []
    for t in cfg["targets"]:
        for s in t["godel_symbols"]:
            queries.append({"symbols": s})
        for p in t.get("godel_phrases", []):
            queries.append({"phrase": p} if isinstance(p, str) else p)
    if a.only:
        keep = set(a.only.split(","))
        queries = [q for q in queries if query_key(q) in keep]
    end = utcnow()
    start = end - dt.timedelta(days=365.25 * a.years)
    run(queries, start, end, a.refresh_days)


if __name__ == "__main__":
    main()
