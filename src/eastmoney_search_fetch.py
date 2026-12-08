"""Eastmoney search-api (same backend as AKShare stock_news_em, but paged to 100/page, ~10 pages max).
Depth is only ~4-6 months and capped at ~1000 hits/keyword => sample only. Output data/raw/eastmoney/<ticker>.jsonl (append-only)."""
import json, os, sys, time, requests, datetime as dt
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'data/raw/eastmoney'); os.makedirs(OUT, exist_ok=True)
KW = {'LLY': ['礼来'], 'ASML': ['阿斯麦', 'ASML'], 'TTWO': ['Take-Two']}
def page(i, kw):
    inner = {"uid": "", "keyword": kw, "type": ["cmsArticleWebOld"], "client": "web", "clientType": "web", "clientVersion": "curr",
             "param": {"cmsArticleWebOld": {"searchScope": "default", "sort": "time", "pageIndex": i, "pageSize": 100, "preTag": "", "postTag": ""}}}
    r = requests.get('https://search-api-web.eastmoney.com/search/jsonp', params={'cb': 'j', 'param': json.dumps(inner)}, headers={'User-Agent': 'Mozilla/5.0'}, timeout=30)
    return json.loads(r.text[r.text.index('(') + 1:r.text.rindex(')')])['result']['cmsArticleWebOld']
if __name__ == '__main__':
    pt = dt.datetime.now(dt.timezone.utc).isoformat()
    for tk, kws in KW.items():
        with open(os.path.join(OUT, f'{tk}.jsonl'), 'a') as f:
            for kw in kws:
                for i in range(1, 12):
                    a = page(i, kw)
                    if not a: break
                    for x in a: x.update(_kw=kw, _ticker=tk, _pulled_at=pt, _tz='Asia/Shanghai (CST, naive)'); f.write(json.dumps(x, ensure_ascii=False) + '\n')
                    time.sleep(0.7)
        print(tk, 'done', flush=True)
