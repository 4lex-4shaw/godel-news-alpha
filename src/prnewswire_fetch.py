"""PR Newswire organisation-page archive scraper (public HTML, minute precision, ET). Polite: 2.5 s/page, identifies as research bot.
Output data/raw/prnewswire/<slug>.jsonl (append-only w/ _pulled_at). Dec-2021 -> now. Check PRN terms before any redistribution."""
import requests, re, time, json, os, sys, html, datetime as dt
from zoneinfo import ZoneInfo
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'data/raw/prnewswire'); os.makedirs(OUT, exist_ok=True)
H = {'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) godel-news-alpha-research'}
RX = re.compile(r'<a class="newsreleaseconsolidatelink[^>]*href="([^"]+)".*?<small>([^<]+)</small>\s*([^<]+?)\s*</h3>', re.S)
RX2 = re.compile(r'href="([^"]+)"[^>]*>(?:(?!</a>).)*?<h3>\s*<small>([^<]+)</small>\s*([^<]+?)\s*</h3>', re.S)
def pull(slug, since='2021-12-01'):
    pt = dt.datetime.now(dt.timezone.utc).isoformat(); n = 0
    with open(os.path.join(OUT, f'{slug}.jsonl'), 'a') as f:
        for p in range(1, 200):
            r = requests.get(f'https://www.prnewswire.com/news/{slug}/', params={'page': p, 'pagesize': 25}, headers=H, timeout=40)
            if r.status_code != 200: print(slug, 'HTTP', r.status_code); break
            items = RX2.findall(r.text)
            if not items: break
            stop = False
            for href, d, t in items:
                ts = dt.datetime.strptime(d.replace(' ET', ''), '%b %d, %Y, %H:%M').replace(tzinfo=ZoneInfo('America/New_York'))
                if ts.date().isoformat() < since: stop = True; continue
                f.write(json.dumps(dict(published_et=d, published_utc=ts.astimezone(dt.timezone.utc).isoformat(), title=html.unescape(t), url='https://www.prnewswire.com' + href if href.startswith('/') else href, _slug=slug, _pulled_at=pt), ensure_ascii=False) + '\n'); n += 1
            print(slug, p, n, flush=True)
            if stop: break
            time.sleep(2.5)
if __name__ == '__main__':
    for s in sys.argv[1:] or ['eli-lilly-and-company']: pull(s)
