"""Massive (ex-Polygon) flat-files downloader: US stocks SIP minute + day aggregates.

Mirrors s3://flatfiles/us_stocks_sip/{minute_aggs_v1,day_aggs_v1}/YYYY/MM/YYYY-MM-DD.csv.gz
into <ROOT>/us_stocks_sip/... (same layout).

Rules / behaviour
- Append-only: never deletes or overwrites a final file. Downloads go to <file>.part-<pid>,
  size is checked against S3, then moved into place without replacing anything.
- Resumable: final files whose size matches S3 are skipped. Leftover .part files are resumed
  with an HTTP Range request (a restart uses the largest valid partial and drops smaller
  superseded leftovers of the same key, which were never final files).
- Retries with backoff; a single-instance lock prevents two copies running at once.
- Logs to <ROOT>/logs/download_YYYYMMDD.log (append) and appends to <ROOT>/manifest.csv
  (key,size,downloaded_at,status). Progress summary in <ROOT>/logs/progress.json.
Credentials: read from <ROOT>/.env (MASSIVE_S3_*), never logged.
"""
import argparse, csv, glob, json, os, re, shutil, sys, threading, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError, BotoCoreError

DATASETS = ["minute_aggs_v1", "day_aggs_v1"]
DATE_RE = re.compile(r"/(\d{4}-\d{2}-\d{2})\.csv\.gz$")

def now_iso():
    return datetime.now().astimezone().isoformat(timespec="seconds")

def load_env(path):
    d = {}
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
        self.logdir = logdir
        self.lock = threading.Lock()
    def __call__(self, msg):
        line = f"{now_iso()} {msg}"
        with self.lock:
            p = os.path.join(self.logdir, f"download_{datetime.now():%Y%m%d}.log")
            with open(p, "a", encoding="utf-8") as f:
                f.write(line + "\n")
            try:
                print(line, flush=True)
            except Exception:
                pass

class SingleInstance:
    """Hold an exclusive lock on a file for the process lifetime."""
    def __init__(self, path):
        self.f = open(path, "a+")
    def acquire(self):
        try:
            if os.name == "nt":
                import msvcrt
                self.f.seek(0)
                msvcrt.locking(self.f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            return False

def place_without_overwrite(src, dst):
    """Move src -> dst only if dst does not exist."""
    if os.name == "nt":
        os.rename(src, dst)  # on Windows os.rename fails if dst exists
    else:
        os.link(src, dst)    # fails if dst exists
        os.unlink(src)

class Downloader:
    def __init__(self, root, env, log, threads=8, start_date="2021-12-06", datasets=DATASETS, min_free_gb=5):
        self.root = root
        self.log = log
        self.threads = threads
        self.start_date = start_date
        self.datasets = datasets
        self.min_free_gb = min_free_gb
        self.bucket = env.get("MASSIVE_S3_BUCKET", "flatfiles")
        self.s3 = boto3.client(
            "s3",
            endpoint_url=env.get("MASSIVE_S3_ENDPOINT", "https://files.massive.com"),
            aws_access_key_id=env["MASSIVE_S3_ACCESS_KEY_ID"],
            aws_secret_access_key=env["MASSIVE_S3_SECRET_ACCESS_KEY"],
            config=Config(signature_version="s3v4", retries={"max_attempts": 5, "mode": "standard"},
                          max_pool_connections=max(16, threads * 2),
                          connect_timeout=30, read_timeout=120),
        )
        self.manifest = os.path.join(root, "manifest.csv")
        self.mlock = threading.Lock()
        self.bytes_session = 0
        self.block = threading.Lock()
        self.counts = {"ok": 0, "skipped": 0, "failed": 0, "forbidden": 0}
        self.t0 = time.time()

    # ---------- listing ----------
    def list_objects(self):
        out = []
        pag = self.s3.get_paginator("list_objects_v2")
        for ds in self.datasets:
            for page in pag.paginate(Bucket=self.bucket, Prefix=f"us_stocks_sip/{ds}/"):
                for o in page.get("Contents", []):
                    m = DATE_RE.search(o["Key"])
                    if not m:
                        continue
                    if m.group(1) < self.start_date:
                        continue
                    out.append((o["Key"], o["Size"]))
        return sorted(out)

    def local_path(self, key):
        return os.path.join(self.root, *key.split("/"))

    # ---------- manifest ----------
    def manifest_add(self, key, size, status):
        with self.mlock:
            new = not os.path.exists(self.manifest)
            with open(self.manifest, "a", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(["key", "size", "downloaded_at", "status"])
                w.writerow([key, size, now_iso(), status])

    # ---------- one file ----------
    def fetch(self, key, size):
        dst = self.local_path(key)
        if os.path.exists(dst):
            if os.path.getsize(dst) == size:
                return "skipped"
            # final file exists but differs: never overwrite; record a side copy
            alt = dst + f".alt-{datetime.now():%Y%m%dT%H%M%S}"
            self.log(f"SIZE MISMATCH {key}: local {os.path.getsize(dst)} vs s3 {size}; keeping local, saving s3 copy as {os.path.basename(alt)}")
            return self._download_to(key, size, alt)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        return self._download_to(key, size, dst)

    def _partials(self, dst):
        ps = []
        for p in glob.glob(glob.escape(dst) + ".part-*"):
            try:
                ps.append((os.path.getsize(p), os.path.getmtime(p), p))
            except OSError:
                pass
        return sorted(ps, reverse=True)

    def _download_to(self, key, size, dst):
        parts = self._partials(dst)
        tmp = None
        have = 0
        for sz, _, p in parts:
            if sz <= size and tmp is None:
                tmp, have = p, sz
            else:
                # superseded leftover of an interrupted run (never a final file)
                try:
                    os.remove(p)
                except OSError:
                    pass
        if tmp is None:
            tmp = f"{dst}.part-{os.getpid()}-{threading.get_ident()}"
            have = 0
        attempt = 0
        while True:
            attempt += 1
            try:
                if have < size:
                    kw = {}
                    if have > 0:
                        kw["Range"] = f"bytes={have}-"
                    r = self.s3.get_object(Bucket=self.bucket, Key=key, **kw)
                    mode = "ab" if have > 0 else "wb"
                    with open(tmp, mode) as f:
                        for chunk in r["Body"].iter_chunks(1024 * 1024):
                            f.write(chunk)
                            with self.block:
                                self.bytes_session += len(chunk)
                have = os.path.getsize(tmp)
                if have != size:
                    raise IOError(f"size after download {have} != s3 {size}")
                try:
                    place_without_overwrite(tmp, dst)
                except (FileExistsError, OSError) as e:
                    if os.path.exists(dst) and os.path.getsize(dst) == size:
                        os.remove(tmp)
                        return "skipped"
                    raise
                return "ok"
            except ClientError as e:
                code = e.response.get("Error", {}).get("Code", "")
                status = e.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
                if str(code) in ("403", "AccessDenied") or status == 403:
                    self.log(f"FORBIDDEN {key}")
                    return "forbidden"
                err = f"{code}: {str(e)[:200]}"
            except Exception as e:
                err = f"{type(e).__name__}: {str(e)[:200]}"
            if os.path.exists(tmp):
                have = os.path.getsize(tmp)
                if have > size:  # corrupt partial -> start over in a fresh part file
                    tmp = f"{dst}.part-{os.getpid()}-{threading.get_ident()}-{attempt}"
                    have = 0
            if attempt >= 8:
                self.log(f"FAILED {key} after {attempt} attempts: {err}")
                return "failed"
            wait = min(300, 5 * 2 ** (attempt - 1))
            self.log(f"RETRY {key} attempt {attempt}: {err}; sleeping {wait}s")
            time.sleep(wait)

    # ---------- progress ----------
    def write_progress(self, total_files, total_bytes, done_files, done_bytes, state):
        el = max(1e-6, time.time() - self.t0)
        with self.block:
            sess = self.bytes_session
        rate = sess / el
        remaining = max(0, total_bytes - done_bytes)
        eta_s = remaining / rate if rate > 0 else None
        p = {
            "updated_at": now_iso(),
            "state": state,
            "total_files": total_files,
            "done_files": done_files,
            "total_gb": round(total_bytes / 1e9, 3),
            "done_gb": round(done_bytes / 1e9, 3),
            "pct_bytes": round(100 * done_bytes / total_bytes, 2) if total_bytes else None,
            "session_downloaded_gb": round(sess / 1e9, 3),
            "session_rate_mb_s": round(rate / 1e6, 2),
            "eta_hours_at_session_rate": round(eta_s / 3600, 2) if eta_s is not None else None,
            "counts_this_session": dict(self.counts),
            "free_gb_on_drive": round(shutil.disk_usage(self.root).free / 1e9, 1),
        }
        tmp = os.path.join(self.root, "logs", "progress.json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(p, f, indent=2)
        os.replace(tmp, os.path.join(self.root, "logs", "progress.json"))
        return p

    def run(self):
        objs = self.list_objects()
        total_files = len(objs)
        total_bytes = sum(s for _, s in objs)
        self.log(f"START listing: {total_files} files, {total_bytes/1e9:.2f} GB (from {self.start_date}), datasets={self.datasets}")
        if objs:
            # record the S3 listing snapshot (append-only history of what exists)
            snap = os.path.join(self.root, "logs", f"s3_listing_{datetime.now():%Y%m%dT%H%M%S}.csv")
            with open(snap, "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f); w.writerow(["key", "size"]); w.writerows(objs)
        todo = []
        done_files = done_bytes = 0
        for key, size in objs:
            dst = self.local_path(key)
            if os.path.exists(dst) and os.path.getsize(dst) == size:
                done_files += 1; done_bytes += size
            else:
                todo.append((key, size))
        remaining_bytes = sum(s for _, s in todo)
        free = shutil.disk_usage(self.root).free
        self.log(f"already present: {done_files} files; to download: {len(todo)} files, {remaining_bytes/1e9:.2f} GB; free on drive {free/1e9:.1f} GB")
        if free < remaining_bytes + self.min_free_gb * 1e9:
            self.log(f"ABORT: not enough free space (need {remaining_bytes/1e9:.2f} GB + {self.min_free_gb} GB margin)")
            self.write_progress(total_files, total_bytes, done_files, done_bytes, "aborted_disk_space")
            return 2
        stop_prog = threading.Event()
        lock = threading.Lock()
        prog = {"files": done_files, "bytes": done_bytes}
        def reporter():
            while not stop_prog.wait(60):
                with lock:
                    p = self.write_progress(total_files, total_bytes, prog["files"], prog["bytes"], "running")
                self.log(f"PROGRESS {p['done_files']}/{total_files} files, {p['done_gb']}/{p['total_gb']} GB, rate {p['session_rate_mb_s']} MB/s, ETA {p['eta_hours_at_session_rate']} h")
        rt = threading.Thread(target=reporter, daemon=True); rt.start()

        def work(item):
            key, size = item
            st = self.fetch(key, size)
            return key, size, st
        with ThreadPoolExecutor(max_workers=self.threads) as ex:
            futs = [ex.submit(work, it) for it in todo]
            for fu in as_completed(futs):
                key, size, st = fu.result()
                with lock:
                    self.counts[st] = self.counts.get(st, 0) + 1
                    if st in ("ok", "skipped"):
                        prog["files"] += 1; prog["bytes"] += size
                if st == "ok":
                    self.manifest_add(key, size, "downloaded")
                elif st == "forbidden":
                    self.manifest_add(key, size, "forbidden_403")
                elif st == "failed":
                    self.manifest_add(key, size, "failed")
        stop_prog.set()
        with lock:
            df, db = prog["files"], prog["bytes"]
        state = "complete" if df == total_files else "incomplete"
        p = self.write_progress(total_files, total_bytes, df, db, state)
        self.log(f"END {state}: {df}/{total_files} files, {db/1e9:.2f}/{total_bytes/1e9:.2f} GB, session counts {self.counts}")
        if state == "complete":
            with open(os.path.join(self.root, "COMPLETE.txt"), "a", encoding="utf-8") as f:
                f.write(f"{now_iso()} complete: {df} files, {db/1e9:.2f} GB\n")
            return 0
        return 1

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=r"D:\massive-flatfiles")
    ap.add_argument("--env", default=None)
    ap.add_argument("--threads", type=int, default=8)
    ap.add_argument("--start-date", default="2021-12-06")
    ap.add_argument("--datasets", default=",".join(DATASETS))
    a = ap.parse_args()
    os.makedirs(a.root, exist_ok=True)
    log = Log(os.path.join(a.root, "logs"))
    lock = SingleInstance(os.path.join(a.root, "logs", ".downloader.lock"))
    if not lock.acquire():
        log("another downloader instance is running; exiting")
        return 0
    envp = a.env or os.path.join(a.root, ".env")
    try:
        env = load_env(envp)
        dl = Downloader(a.root, env, log, threads=a.threads, start_date=a.start_date,
                        datasets=[d for d in a.datasets.split(",") if d])
        return dl.run()
    except Exception as e:
        log(f"FATAL {type(e).__name__}: {str(e)[:300]}")
        return 3

if __name__ == "__main__":
    sys.exit(main())
