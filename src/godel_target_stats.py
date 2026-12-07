"""Per-target union of symbol-tagged + multilingual phrase queries (dedupe by doc id).
Outputs docs/godel_inventory_by_target.md with docs/month/year, languages, sourceTypes, precision."""
import json, pathlib, collections
ROOT = pathlib.Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "godel"
cfg = json.load(open(ROOT / "config" / "targets.json"))
def key(q):
    if "symbols" in q: return "sym_" + q["symbols"].replace(":", "_")
    return "phrase_" + "".join(c if c.isalnum() else "_" for c in q["phrase"])[:40] + ("_" + q["language"] if "language" in q else "")
out = ["# Godel inventory by target (union of symbol + phrase queries, deduped by id)\n"]
for t in cfg["targets"]:
    keys = [key({"symbols": s}) for s in t["godel_symbols"]] + [key({"phrase": p} if isinstance(p, str) else p) for p in t.get("godel_phrases", [])]
    docs = {}
    for k in keys:
        for f in (RAW / k).glob("*.jsonl"):
            for line in f.open():
                r = json.loads(line); docs[r["doc"]["id"]] = r["doc"]
    if not docs: continue
    pa = sorted(d["publishedAt"] for d in docs.values())
    yr = collections.Counter(p[:4] for p in pa); ym = collections.Counter(p[:7] for p in pa)
    lang = collections.Counter(l for d in docs.values() for l in (d.get("languages") or ["?"]))
    st = collections.Counter(s for d in docs.values() for s in (d.get("sourceTypes") or ["?"]))
    prec = collections.Counter("ms" if "." in d["publishedAt"] else ("minute(:00)" if d["publishedAt"].endswith(":00Z") else "second") for d in docs.values())
    moji = sum(1 for d in docs.values() if "Ã" in (d.get("title") or ""))
    out += [f"\n## {t['ticker']}\n", f"- queries: {', '.join(keys)}", f"- unique docs: {len(docs)}; earliest {pa[0]}; latest {pa[-1]}",
            f"- per year: {dict(sorted(yr.items()))}", f"- per month: {dict(sorted(ym.items()))}",
            f"- languages: {dict(lang.most_common())}", f"- sourceTypes: {dict(st.most_common())}",
            f"- publishedAt precision: {dict(prec.most_common())}", f"- titles with mojibake (Ã): {moji}"]
(ROOT / "docs" / "godel_inventory_by_target.md").write_text("\n".join(out) + "\n")
print("\n".join(out))
