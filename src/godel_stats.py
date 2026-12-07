"""Summarise the raw Godel pull: docs per query x year/month, languages, sourceTypes,
publishedAt precision. Writes docs/godel_inventory.md (no document text)."""
import json, pathlib, collections, re, sys
ROOT = pathlib.Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "godel"
out = ["# Godel archive inventory (auto-generated)\n"]
for qd in sorted(p for p in RAW.iterdir() if p.is_dir()):
    docs = {}
    for f in qd.glob("*.jsonl"):
        for line in f.open():
            r = json.loads(line); docs[r["doc"]["id"]] = r["doc"]
    if not docs:
        continue
    pa = sorted(d["publishedAt"] for d in docs.values())
    ym = collections.Counter(d["publishedAt"][:7] for d in docs.values())
    yr = collections.Counter(d["publishedAt"][:4] for d in docs.values())
    lang = collections.Counter(l for d in docs.values() for l in (d.get("languages") or ["?"]))
    st = collections.Counter(s for d in docs.values() for s in (d.get("sourceTypes") or ["?"]))
    typ = collections.Counter(d.get("type") for d in docs.values())
    prec = collections.Counter("ms" if "." in d["publishedAt"] else ("minute(:00)" if d["publishedAt"].endswith(":00Z") else "second") for d in docs.values())
    out += [f"\n## {qd.name}\n", f"- docs: {len(docs)}; earliest {pa[0]}; latest {pa[-1]}",
            f"- per year: {dict(sorted(yr.items()))}", f"- per month: {dict(sorted(ym.items()))}",
            f"- languages: {dict(lang.most_common())}", f"- sourceTypes: {dict(st.most_common())}",
            f"- doc types: {dict(typ.most_common())}", f"- publishedAt precision: {dict(prec.most_common())}"]
(ROOT / "docs" / "godel_inventory.md").write_text("\n".join(out) + "\n")
print("\n".join(out))
