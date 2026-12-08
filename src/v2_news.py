"""v2 news: Benzinga (primary) + SEC EDGAR (primary) + Godel (supplement, Oct 2026 on).

Benzinga: data/raw/benzinga_news/<T>.jsonl. Dedupe on benzinga_id (keep latest last_updated), HTML-unescape
title/teaser. Relevant if the title mentions a target keyword, or the story tags <= 3 tickers including the
target. Story dedupe: identical normalised title within 48 h -> first appearance. Time = `published` (UTC, s).
EDGAR: target 8-K/6-K/10-Q/10-K/20-F/S-3/424B/DEF 14A/425 filings, time = acceptanceDateTime (UTC, s);
category from 8-K items (2.02 -> earnings_guidance, 5.02 -> management, 1.01/2.01/425 -> m_and_a, ...) plus the
v1 regex on the EX-99 headline / lead text; every EDGAR event also carries `sec_filing`.
Godel: the v1 build (data/derived/news_<T>_20261207.parquet), 2026-10-19..2026-12-04, en/zh/(nl, ja), kept as a
separate supplementary source.
"""
import json, html, re
import pandas as pd
from .news import KEYWORDS, norm_title
from .classify import classify, sentiment
from .classify_bz import classify_bz
from .v2_common import ROOT, DER, START, END

ITEMS = {"2.02": "earnings_guidance", "5.02": "management", "1.01": "material_agreement", "2.01": "m_and_a",
         "5.07": "shareholder_vote", "5.03": "governance", "2.03": "capital_return_financing",
         "3.02": "capital_return_financing", "8.01": None, "7.01": None}


def benzinga(t):
    rows = {}
    for l in open(ROOT / f"data/raw/benzinga_news/{t}.jsonl"):
        r = json.loads(l)
        k = r["benzinga_id"]
        if k not in rows or (r.get("last_updated") or "") > (rows[k].get("last_updated") or ""):
            rows[k] = r
    kw = re.compile("|".join(KEYWORDS[t]), 0 if t == "LLY" else re.I)
    out = []
    for r in rows.values():
        title = html.unescape(r.get("title") or "").strip()
        tick = r.get("tickers") or []
        mention = bool(kw.search(title))
        if not (mention or (t in tick and len(tick) <= 3)):
            continue
        out.append(dict(source="benzinga", src_id=str(r["benzinga_id"]), published_utc=r["published"], title=title,
                        teaser=html.unescape(r.get("teaser") or "")[:300], channels="|".join(r.get("channels") or []),
                        n_tickers=len(tick), title_mention=mention, lang="en", url=r.get("url"),
                        categories="|".join(classify_bz(title, r.get("channels"), t, len(tick), mention))))
    return pd.DataFrame(out)


def edgar(t):
    fil = {}
    for l in open(ROOT / f"data/raw/edgar/{t}_filings.jsonl"):
        r = json.loads(l); fil[r["accessionNumber"]] = r
    hd = {}
    p = ROOT / f"data/raw/edgar/{t}_headlines.jsonl"
    if p.exists():
        for l in open(p):
            r = json.loads(l); hd[r["accessionNumber"]] = r
    out = []
    for a, r in fil.items():
        f = r["form"]
        if f in ("SC 13G", "SC 13D", "424B2"):
            continue
        h = hd.get(a, {})
        head = h.get("headline") or ""
        lead = h.get("lead") or ""
        cats = {"sec_filing"}
        items = [i for i in (r.get("items") or "").split(",") if i]
        for i in items:
            if ITEMS.get(i): cats.add(ITEMS[i])
        if f in ("10-Q", "10-K", "20-F"): cats.add("periodic_report")
        if f in ("425",): cats.add("m_and_a")
        if f.startswith(("S-3", "424B")): cats.add("capital_return_financing")
        if f in ("DEF 14A", "DEFA14A"): cats.add("governance")
        if f == "6-K" or set(items) & {"7.01", "8.01"}:
            txt = head if f == "6-K" else lead[:600]
            cats |= {c for c in classify(txt, t) if c not in ("other", "sec_filing")}
        title = f"{f} {r.get('items') or ''} - {head or r.get('primaryDocDescription') or ''}".strip()
        out.append(dict(source="edgar", src_id=a, published_utc=r["acceptanceDateTime"], title=title[:300], teaser="",
                        channels=f, n_tickers=1, title_mention=True, lang="en", url=r.get("_url"),
                        categories="|".join(sorted(cats))))
    return pd.DataFrame(out)


def godel(t):
    g = pd.read_parquet(ROOT / f"data/derived/news_{t}_20261207.parquet")
    g = g.rename(columns={"id": "src_id"})
    g["source"] = "godel"; g["published_utc"] = g["published_utc"].astype(str)
    g["teaser"] = ""; g["channels"] = g["source_type"]; g["url"] = None
    return g[["source", "src_id", "published_utc", "title", "teaser", "channels", "n_tickers", "title_mention", "lang", "url", "categories"]]


def build(t):
    parts = [benzinga(t), edgar(t), godel(t)]
    df = pd.concat(parts, ignore_index=True)
    df["published_utc"] = pd.to_datetime(df["published_utc"], utc=True, format="ISO8601")
    df = df[(df.published_utc >= pd.Timestamp(START, tz="UTC") - pd.Timedelta(days=4)) &
            (df.published_utc < pd.Timestamp(END, tz="UTC") + pd.Timedelta(days=1, hours=5))]
    df["published_et"] = df["published_utc"].dt.tz_convert("America/New_York")
    df["sec_precision"] = (df["published_utc"].dt.second != 0)
    df["norm_title"] = df["title"].map(norm_title)
    df = df.sort_values("published_utc").reset_index(drop=True)
    # story dedupe within source: same normalised title within 48h
    sid, last, copies = [], {}, {}
    for i, r in enumerate(df.itertuples()):
        k = (r.source, r.norm_title)
        if r.norm_title and k in last and (r.published_utc - df.at[last[k], "published_utc"]) <= pd.Timedelta("48h"):
            s = sid[last[k]]
        else:
            s = i; last[k] = i
        sid.append(s); copies[s] = copies.get(s, 0) + 1
    df["story_id"] = sid
    st = df[df.index == df["story_id"]].copy()
    st["n_copies"] = st["story_id"].map(copies)
    st["sentiment"] = st["title"].map(sentiment)
    st["ticker"] = t
    return st.reset_index(drop=True)


def main():
    DER.mkdir(parents=True, exist_ok=True)
    meta = {}
    for t in ["TTWO", "LLY", "ASML"]:
        st = build(t)
        st.to_parquet(DER / f"news_{t}.parquet", index=False)
        meta[t] = {s: int(n) for s, n in st["source"].value_counts().items()}
        meta[t]["godel_langs"] = {k: int(v) for k, v in st[st.source == "godel"]["lang"].value_counts().items()}
        print(t, meta[t])
        print(st[st.source == "benzinga"]["categories"].str.split("|").explode().value_counts().to_string())
    (DER / "news_meta.json").write_text(json.dumps(meta, indent=1))


if __name__ == "__main__":
    main()
