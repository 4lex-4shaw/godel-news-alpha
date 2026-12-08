"""GDELT DOC 2.0 artlist sampler (free, no key). Date-windowed queries work for history (verified back to 2021-11).
Caps: 250 articles/query, ~1 req/5s with frequent 429 => sample only. `seendate` = when GDELT first crawled the URL (UTC, second precision),
NOT the publisher's timestamp. Output: data/raw/gdelt/<name>.jsonl (append-only, _pulled_at, _query, _window)."""
import requests, time, json, os, sys, datetime as dt
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'data/raw/gdelt'); os.makedirs(OUT, exist_ok=True)
def q(query, s, e, tries=8):
    for i in range(tries):
        time.sleep(7 + 3 * i)
        r = requests.get('https://api.gdeltproject.org/api/v2/doc/doc', params=dict(query=query, mode='artlist', format='json', maxrecords=250, sort='datedesc', startdatetime=s, enddatetime=e), timeout=90)
        if r.status_code == 200:
            try: return r.json().get('articles', [])
            except Exception: return []
        if r.status_code != 429: break
    return None
JOBS = []
for y in range(2021, 2027):
    s, e = (f'{y}1101000000', f'{y}1201000000') if y == 2021 else (f'{y}0301000000', f'{y}0401000000')
    JOBS += [('TTWO', '"Take-Two Interactive"', s, e), ('ASML', 'ASML', s, e), ('LLY', '"Eli Lilly"', s, e)]
for y in (2022, 2024, 2026):
    s, e = f'{y}0301000000', f'{y}0401000000'
    JOBS += [('LLY_zh', '礼来 sourcelang:chinese', s, e), ('ASML_zh', '阿斯麦 sourcelang:chinese', s, e), ('ASML_nl', 'ASML sourcelang:dutch', s, e), ('TTWO_zh', 'Take-Two sourcelang:chinese', s, e)]
JOBS = [j for j in JOBS if '_' in j[0] and j[2].startswith('2024')] + [j for j in JOBS if '_' not in j[0] and j[0] == 'TTWO'] + [j for j in JOBS if '_' in j[0] and not j[2].startswith('2024')] + [j for j in JOBS if '_' not in j[0] and j[0] != 'TTWO']  # priority: language checks first
if __name__ == '__main__':
    done = set()
    st = os.path.join(ROOT, 'data/state/gdelt_done.json')
    if os.path.exists(st): done = set(json.load(open(st)))
    for name, qs, s, e in JOBS:
        key = f'{name}|{s}'
        if key in done: continue
        a = q(qs, s, e)
        if a is None: print(key, 'FAILED 429', flush=True); continue
        pt = dt.datetime.now(dt.timezone.utc).isoformat()
        with open(os.path.join(OUT, f'{name}.jsonl'), 'a') as f:
            for x in a: x.update(_query=qs, _window=[s, e], _pulled_at=pt); f.write(json.dumps(x, ensure_ascii=False) + '\n')
        done.add(key); json.dump(sorted(done), open(st, 'w'))
        import collections
        print(key, len(a), dict(collections.Counter(x['language'] for x in a).most_common(4)), flush=True)
