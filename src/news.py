"""Load, filter, dedupe and classify Godel news per target.

Input:  data/raw/godel/*/*.jsonl (one line per {fetched_at, query, doc}); same doc may appear in
        several query folders (symbol + multilingual phrase queries).
Output: data/derived/news_<TICKER>_<build>.parquet (written once per build tag; never overwritten)

Relevance (per target):
  * title mentions a target keyword (company / franchise / product names, en+zh+nl+ja), or
  * the doc is ticker-tagged with the target AND (tags at most 3 tickers OR lists the target among its
    first 2 tickers; Godel orders tickers by salience). This drops multi-stock digests.
  * Drops broadcast transcripts (title is a TV slot name, not a headline).
  * Excludes regulatory filings that are not by/about the target (13F, 424B2, FWP, N-CSR, NPORT ...).
Languages kept (Alex's spec): English, Chinese (zh, zh-hans, zh-hant), and the home language
(nl for ASML; TTWO/LLY are US so English only). Other languages are counted but excluded.
Dedup: (1) by Godel doc id; (2) "story" = same normalised title (punctuation/case/[source tags]
stripped; mojibake repaired) within 48 h -> one story, timestamped at its FIRST appearance;
the number of copies is kept as `n_copies` (a crude "wire breadth" measure).
"""
import glob, json, pathlib, re, unicodedata, datetime as dt
import pandas as pd
from .classify import classify, sentiment

ROOT = pathlib.Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "godel"
DER = ROOT / "data" / "derived"

KEYWORDS = {
    "TTWO": [r"\bTake[- ]?Two\b", r"\bTTWO\b", r"\bRockstar\b", r"\bGrand Theft Auto\b", r"\bGTA ?(6|VI|V)\b", r"\bZelnick\b",
             r"\b2K (Games|Sports)\b", r"\bNBA 2K", r"\bZynga\b", r"\bBorderlands\b", r"侠盗猎车", r"R星", r"テイクツー", r"ロックスター"],
    "ASML": [r"\bASML\b", r"阿斯麦", r"艾司摩尔", r"阿斯麥", r"\bFouquet\b", r"\bVeldhoven\b"],
    "LLY":  [r"\bEli Lilly\b", r"\bLilly\b", r"\bLLY\b", r"\bMounjaro\b", r"\bZepbound\b", r"\borforglipron\b",
             r"\bretatrutide\b", r"\btirzepatide\b", r"\bdonanemab\b", r"\bKisunla\b", r"\bJaypirca\b", r"\bVerzenio\b",
             r"礼来", r"禮來", r"イーライリリー", r"替尔泊肽", r"\bRicks\b"],
}
LANGS = {"TTWO": {"en", "zh", "zh-hans", "zh-hant"},
         "ASML": {"en", "zh", "zh-hans", "zh-hant", "nl"},
         "LLY":  {"en", "zh", "zh-hans", "zh-hant"}}
FILING_NOISE = re.compile(r"^(13F|424B|FWP|N-CSR|NPORT|N-PX|497|485|N-Q|N-30|S-1|S-3|F-1|F-3|SC TO|40-|ABS|10-D|CORRESP|UPLOAD)", re.I)


def fix_mojibake(s):
    if s and ("Ã" in s or "â€" in s):
        try:
            return s.encode("latin-1").decode("utf-8")
        except Exception:
            try:
                return s.encode("cp1252").decode("utf-8")
            except Exception:
                return s
    return s


def norm_title(s):
    s = fix_mojibake(s or "")
    s = re.sub(r"\[[^\]]*\]|\([^)]*\)$", " ", s)         # trailing [Source] / (Source) tags
    s = unicodedata.normalize("NFKC", s).lower()
    s = re.sub(r"[^\w\u4e00-\u9fff\u3040-\u30ff]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def load_all():
    docs = {}
    for f in sorted(RAW.glob("*/*.jsonl")):
        q = f.parent.name
        with f.open() as fh:
            for line in fh:
                d = json.loads(line)["doc"]
                e = docs.get(d["id"])
                if e is None:
                    docs[d["id"]] = e = {"doc": d, "queries": set()}
                e["queries"].add(q)
    return docs


def build_target(ticker, docs):
    kw = re.compile("|".join(KEYWORDS[ticker]), re.I if ticker != "LLY" else 0)
    kw_ci = re.compile("|".join(KEYWORDS[ticker]), re.I)
    langs = LANGS[ticker]
    rows, lang_all = [], {}
    for did, e in docs.items():
        d = e["doc"]
        title = fix_mojibake(d.get("title") or "")
        tick = d.get("tickers") or []
        syms = d.get("symbols") or []
        tagged = ticker in tick or any(s.startswith(ticker + ":") for s in syms)
        mention = bool((kw if ticker == "LLY" else kw_ci).search(title))
        lead = ticker in tick[:2]          # Godel orders tickers by salience
        if not (mention or (tagged and (len(tick) <= 3 or lead))):
            continue
        st = d.get("sourceTypes") or []
        if "broadcast_transcript" in st:      # TV transcript slots ("WLKY News at 7am ..."): no usable headline
            continue
        if "regulatory_filing" in st and (FILING_NOISE.search(title) or not tagged):
            continue
        lg = (d.get("languages") or ["?"])[0]
        lang_all[lg] = lang_all.get(lg, 0) + 1
        if lg not in langs:
            continue
        rows.append(dict(id=did, ticker=ticker, published_utc=d["publishedAt"], title=title, lang=lg,
                         source_type=(st[0] if st else "?"), n_tickers=len(tick), tagged=tagged, title_mention=mention,
                         queries="|".join(sorted(e["queries"]))))
    df = pd.DataFrame(rows)
    df["published_utc"] = pd.to_datetime(df["published_utc"], utc=True, format="ISO8601")
    df["ts_precision"] = df["published_utc"].map(lambda t: "minute" if (t.second == 0 and t.microsecond == 0) else "second")
    df["published_et"] = df["published_utc"].dt.tz_convert("America/New_York")
    df["norm_title"] = df["title"].map(norm_title)
    df = df[df["norm_title"].str.len() > 0].sort_values("published_utc").reset_index(drop=True)
    # story dedupe: same normalised title within 48h
    story_id, copies = [], {}
    last = {}
    for i, r in df.iterrows():
        k = r["norm_title"]
        if k in last and (r["published_utc"] - df.at[last[k], "published_utc"]) <= pd.Timedelta("48h"):
            sid = story_id[last[k]]
        else:
            sid = i
            last[k] = i
        story_id.append(sid)
        copies[sid] = copies.get(sid, 0) + 1
    df["story_id"] = story_id
    stories = df[df.index == df["story_id"]].copy()
    stories["n_copies"] = stories["story_id"].map(copies)
    stories["categories"] = stories["title"].map(lambda t: "|".join(classify(t, ticker)))
    stories["sentiment"] = stories["title"].map(sentiment)
    meta = dict(ticker=ticker, docs_relevant_all_langs=sum(lang_all.values()), langs_all=lang_all,
                docs_kept_langs=len(df), stories=len(stories))
    return stories.reset_index(drop=True), meta


def main(build=None):
    build = build or dt.date.today().strftime("%Y%m%d")
    DER.mkdir(parents=True, exist_ok=True)
    docs = load_all()
    metas = []
    for t in KEYWORDS:
        out = DER / f"news_{t}_{build}.parquet"
        s, m = build_target(t, docs)
        m["unique_docs_loaded"] = len(docs)
        metas.append(m)
        if not out.exists():
            s.to_parquet(out, index=False)
        print(t, m)
    (DER / f"news_meta_{build}.json").write_text(json.dumps(metas, indent=1, ensure_ascii=False))
    return metas


if __name__ == "__main__":
    main()
