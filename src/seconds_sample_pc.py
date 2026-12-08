"""Run on the Windows PC (stdlib only). For each (ticker, date, open_ms, query_ms) in a query file, return the
last 1-second close with bar_start >= open_ms and bar_start + 1000 <= query_ms (i.e. the last regular-session
trade price strictly before query time, forward-filled), from D:\\massive-seconds\\<T>\\<YYYY>\\<T>_<date>.csv.gz.
Usage: python seconds_sample_pc.py queries.csv.gz out.csv.gz [root]
"""
import sys, os, gzip, csv, bisect, time
from collections import defaultdict

def main(qf, of, root=r"D:\massive-seconds"):
    q = defaultdict(list)          # (ticker, date) -> [(open_ms, query_ms)]
    with gzip.open(qf, "rt") as f:
        r = csv.reader(f); next(r)
        for t, d, o, m in r:
            q[(t, d)].append((int(o), int(m)))
    t0 = time.time(); missing = 0; n = 0
    with gzip.open(of + ".part", "wt", newline="") as fo:
        w = csv.writer(fo); w.writerow(["ticker", "date", "ms", "price"])
        for i, ((t, d), qs) in enumerate(sorted(q.items())):
            p = os.path.join(root, t, d[:4], f"{t}_{d}.csv.gz")
            ts, cs = [], []
            if os.path.exists(p):
                with gzip.open(p, "rt") as f:
                    rr = csv.reader(f); h = next(rr); it = h.index("t"); ic = h.index("c")
                    for row in rr:
                        ts.append(int(row[it])); cs.append(row[ic])
            else:
                missing += 1
            for o, m in sorted(set(qs)):
                lo = bisect.bisect_left(ts, o)
                k = bisect.bisect_right(ts, m - 1000) - 1
                w.writerow([t, d, m, cs[k] if k >= lo and k >= 0 else ""]); n += 1
            if i % 2000 == 0:
                print(f"{i}/{len(q)} ticker-days, {n} rows, missing files {missing}, {time.time()-t0:.0f}s", flush=True)
    os.replace(of + ".part", of)
    print(f"DONE {len(q)} ticker-days, {n} rows, missing files {missing}, {time.time()-t0:.0f}s", flush=True)

if __name__ == "__main__":
    main(*sys.argv[1:])
