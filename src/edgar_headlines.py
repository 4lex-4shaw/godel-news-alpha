"""Fetch the press-release headline (EX-99.x, or the 6-K body) for target 8-K / 6-K filings.
Output: data/raw/edgar/<T>_headlines.jsonl (append-only; resumable by accessionNumber).
SEC fair-access: descriptive UA, ~4 req/s."""
import os, sys, re, json, time, html, requests
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data/raw/edgar")
H = {"User-Agent": os.environ.get("SEC_UA", "godel-news-alpha research fv5z2nvm@mail.grokbot.com")}


def get(u, js=False):
    for i in range(6):
        time.sleep(0.25)
        r = requests.get(u, headers=H, timeout=60)
        if r.status_code == 200:
            return r.json() if js else r.text
        if r.status_code in (429, 403, 503):
            time.sleep(5 * (i + 1)); continue
        return None
    return None


def text_of(h):
    h = re.sub(r"(?is)<(script|style).*?</\1>", " ", h)
    h = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|h\d|li|font|b|strong|td)>", "\n", h)
    t = html.unescape(re.sub(r"<[^>]+>", " ", h)).replace("\xa0", " ")
    return [re.sub(r"\s+", " ", l).strip() for l in t.split("\n") if l.strip()]


SKIP = re.compile(r"^(exhibit|ex-?99|form 6-k|united states|securities and exchange|washington|commission file|"
                  r"for immediate release|news release|press release|contact|media|investor|page|\d+$|table of contents|"
                  r"report of foreign|pursuant to|asml holding n\.?v\.?$|indicate by check|for the month)", re.I)


def headline(lines):
    for l in lines[:80]:
        if SKIP.search(l) or len(l.split()) < 4 or len(l) > 300:
            continue
        return l
    return None


def main(tickers):
    for t in tickers:
        rows = {}
        for l in open(os.path.join(RAW, f"{t}_filings.jsonl")):
            r = json.loads(l); rows[r["accessionNumber"]] = r
        outp = os.path.join(RAW, f"{t}_headlines.jsonl")
        done = set()
        if os.path.exists(outp):
            done = {json.loads(l)["accessionNumber"] for l in open(outp)}
        todo = [r for r in rows.values() if r["form"] in ("8-K", "8-K/A", "6-K") and r["accessionNumber"] not in done]
        print(t, len(todo), "to fetch", flush=True)
        with open(outp, "a") as fo:
            for r in todo:
                cik = int(r["_cik"]); acc = r["accessionNumber"].replace("-", "")
                idx = get(f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/{r['accessionNumber']}-index.html") or ""
                # filing index table rows: <a href=".../name">name</a></td><td ...>TYPE</td>
                ex = []
                for tr in re.findall(r"(?is)<tr.*?</tr>", idx):
                    m = re.search(r'href="[^"]*/([^"/]+\.(?:htm|html|txt))"', tr)
                    ty = re.findall(r"(?is)<td[^>]*>\s*(EX-99[.\d]*)\s*</td>", tr)
                    if m and ty:
                        ex.append((ty[0].upper(), m.group(1)))
                ex = [n for _, n in sorted(ex)]
                doc = ex[0] if ex else r["primaryDocument"]
                h = get(f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/{doc}") or ""
                lines = text_of(h)
                out = dict(accessionNumber=r["accessionNumber"], form=r["form"], items=r.get("items"),
                           acceptanceDateTime=r["acceptanceDateTime"], doc=doc, has_ex99=bool(ex),
                           headline=headline(lines), lead=" ".join(lines[:40])[:1500])
                fo.write(json.dumps(out) + "\n"); fo.flush()
        print(t, "done", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:] or ["TTWO", "LLY", "ASML"])
