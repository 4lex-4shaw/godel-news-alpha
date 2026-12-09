"""Intraday deep dive (v3), step 1: retime stories to their first public release.

Stories = Benzinga (v2 build, relevance-filtered, classified) + EDGAR filings not matched to a Benzinga story.
First-release candidates per target (all public):
  * SEC EDGAR acceptanceDateTime (second precision) of the target's own filings (CIK-matched by construction),
  * company wire releases: LLY on PR Newswire (org archive, minute precision, 2021-12..), ASML on GlobeNewswire
    (via Massive /v2/reference/news, publisher GlobeNewswire, ASML-titled, minute precision), TTWO on Business Wire
    (take2games.com/ir JSON dateUTC, minute precision, 2023-06..),
  * Godel items with sourceType press_release (2026-10-19..2026-12-04).
Matching (Benzinga story b at time tb, candidate c at time tc):
  window tc in [tb - 6h, tb + 60s]; same ET calendar date for EDGAR;
  EDGAR: (b is earnings/guidance and the filing carries 8-K item 2.02 or is an ASML quarterly 6-K) or title
         similarity >= 0.30 with the EX-99 headline, or b's title names the form (8-K/10-Q/10-K/6-K/S-3/13D...);
  wire:  token Jaccard (content words, company names removed) >= 0.30, or >= 0.20 with >= 3 shared tokens.
Effective time = earliest matched candidate; minute-precision wire times only move the clock if they are at least
60 s before Benzinga (otherwise Benzinga's second inside the same minute is the better estimate).
"""
import json, re, html
import numpy as np, pandas as pd
from .v2_common import ROOT, START, END

DER = ROOT / "data/derived/v3"
STOP = set("""a an the and or of to in on for with by at from as is are be its it this that new inc co corp ltd nv holding
holdings company companies announces announce announced reports report reported says said will to after vs versus
take two take-two interactive software eli lilly asml lly ttwo s q1 q2 q3 q4 quarter fiscal year""".split())
FORMRX = re.compile(r"\b(8-K|10-Q|10-K|6-K|20-F|S-3|13D|13G|SEC filing|files? (an? )?(8-K|10-Q|10-K|6-K))\b", re.I)


def toks(s):
    s = html.unescape(s or "").lower()
    return {w for w in re.findall(r"[a-z0-9][a-z0-9\-']+", s) if w not in STOP and len(w) > 2}


def sim(a, b):
    A, B = toks(a), toks(b)
    if not A or not B: return 0.0, 0
    i = len(A & B)
    return i / len(A | B), i


def wires(t):
    out = []
    if t == "LLY":
        for l in open(ROOT / "data/raw/prnewswire/eli-lilly-and-company.jsonl"):
            r = json.loads(l); out.append(("prnewswire", r["published_utc"], r["title"], "minute"))
    if t == "ASML":
        for l in open(ROOT / "data/raw/massive_news/ASML.jsonl"):
            r = json.loads(l)
            if "Globe" in ((r.get("publisher") or {}).get("name") or "") and "ASML" in (r.get("title") or ""):
                out.append(("globenewswire", r["published_utc"], r["title"], "minute"))
    if t == "TTWO":
        for l in open(ROOT / "data/raw/ttwo_ir/press_releases.jsonl"):
            r = json.loads(l); out.append(("businesswire", r["published_utc"], r["title"], "minute"))
    g = pd.read_parquet(ROOT / f"data/derived/v2/news_{t}.parquet")
    g = g[(g.source == "godel") & (g.channels == "press_release")]
    for r in g.itertuples():
        out.append(("godel_press_release", str(r.published_utc), r.title, "second" if r.sec_precision else "minute"))
    w = pd.DataFrame(out, columns=["wsrc", "t", "title", "prec"]).drop_duplicates(["wsrc", "t", "title"])
    w["t"] = pd.to_datetime(w["t"], utc=True, format="ISO8601")
    return w


def edgar_cands(t):
    fil = {}
    for l in open(ROOT / f"data/raw/edgar/{t}_filings.jsonl"):
        r = json.loads(l); fil[r["accessionNumber"]] = r
    hd = {}
    for l in open(ROOT / f"data/raw/edgar/{t}_headlines.jsonl"):
        r = json.loads(l); hd[r["accessionNumber"]] = r
    rows = []
    for a, r in fil.items():
        h = hd.get(a, {})
        rows.append(dict(acc=a, cik=r["_cik"], form=r["form"], items=r.get("items") or "", t=r["acceptanceDateTime"],
                         head=h.get("headline") or "", lead=(h.get("lead") or "")[:800], doc=h.get("doc") or r["primaryDocument"]))
    e = pd.DataFrame(rows); e["t"] = pd.to_datetime(e["t"], utc=True)
    e["quarterly6k"] = (e.form == "6-K") & e.doc.str.contains("financialresul|quarterly", case=False, regex=True)
    return e


def build(t):
    st = pd.read_parquet(ROOT / f"data/derived/v2/news_{t}.parquet")
    bz = st[st.source == "benzinga"].copy()
    ed = st[st.source == "edgar"].copy()
    E = edgar_cands(t); W = wires(t)
    res = []
    for r in bz.itertuples():
        tb = r.published_utc
        best = []
        cats = r.categories.split("|")
        # EDGAR
        m = E[(E.t <= tb + pd.Timedelta(seconds=60)) & (E.t >= tb - pd.Timedelta(hours=6)) &
              (E.t.dt.tz_convert("America/New_York").dt.date == tb.tz_convert("America/New_York").date())]
        for c in m.itertuples():
            s1 = max(sim(r.title, c.head)[0], sim(r.title, c.lead[:300])[0])
            ok = (("earnings_guidance" in cats) and ("2.02" in c.items or c.quarterly6k)) or s1 >= 0.30 or bool(FORMRX.search(r.title))
            if ok: best.append(("edgar", c.t, "second", f"{c.form} {c.items} {c.acc}", s1))
        # wires
        m = W[(W.t <= tb + pd.Timedelta(seconds=60)) & (W.t >= tb - pd.Timedelta(hours=6))]
        for c in m.itertuples():
            j, n = sim(r.title, c.title)
            if j >= 0.30 or (j >= 0.20 and n >= 3):
                best.append((c.wsrc, c.t, c.prec, c.title[:120], j))
        eff, src, prec, ref, lag = tb, "benzinga", "second", "", 0.0
        if best:
            b = min(best, key=lambda x: x[1])
            if b[2] == "second" and b[1] < tb:
                eff, src, prec, ref = b[1], b[0], "second", b[3]
            elif b[2] == "minute" and b[1] <= tb - pd.Timedelta(seconds=60):
                eff, src, prec, ref = b[1], b[0], "minute", b[3]
            elif b[1] <= tb:
                src, ref = "benzinga(confirmed:" + b[0] + ")", b[3]
        res.append(dict(src_id=r.src_id, eff_time=eff, retime_src=src, retime_prec=prec, retime_ref=ref,
                        lag_s=(tb - eff).total_seconds(), n_matches=len(best)))
    R = pd.DataFrame(res)
    bz = bz.merge(R, on="src_id", how="left")
    bz["bz_time"] = bz["published_utc"]
    # EDGAR filings already represented by a Benzinga story (same accession) are dropped; others become stories
    used = set(x.split()[-1] for x in R.loc[R.retime_src == "edgar", "retime_ref"])
    ed = ed[~ed.src_id.isin(used)].copy()
    ed["eff_time"] = ed["published_utc"]; ed["bz_time"] = pd.NaT; ed["retime_src"] = "edgar_only"
    ed["retime_prec"] = "second"; ed["retime_ref"] = ed["src_id"]; ed["lag_s"] = np.nan; ed["n_matches"] = 0
    out = pd.concat([bz, ed], ignore_index=True)
    out["eff_time"] = pd.to_datetime(out["eff_time"], utc=True)
    out["ticker"] = t
    return out


def main():
    DER.mkdir(parents=True, exist_ok=True)
    for t in ["TTWO", "LLY", "ASML"]:
        o = build(t)
        o.to_parquet(DER / f"stories_{t}.parquet", index=False)
        b = o[o.source == "benzinga"]
        print(t, len(o), "benzinga", len(b), "retime src:", b.retime_src.value_counts().to_dict(),
              "lag median s (retimed):", b.loc[b.lag_s > 0, "lag_s"].median())


if __name__ == "__main__":
    main()
