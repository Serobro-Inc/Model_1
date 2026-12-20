# Read a public website through Chrome (uses the system proxy settings, like the user's browser). Saves text + screenshots.
# Usage: python read_site.py https://serobro.com [max_pages]
import sys, os, re
from urllib.parse import urljoin, urlparse
from playwright.sync_api import sync_playwright
start = sys.argv[1]; maxp = int(sys.argv[2]) if len(sys.argv) > 2 else 12
OUT = r'C:\Temp\serocoach\research\site'; os.makedirs(OUT, exist_ok=True)
host = urlparse(start).netloc.replace('www.', '')
seen, todo, n = set(), [start], 0
with sync_playwright() as p:
    b = p.chromium.launch(channel='chrome', headless=True)
    pg = b.new_page(viewport={'width': 1400, 'height': 900})
    while todo and n < maxp:
        u = todo.pop(0).split('#')[0]
        if u in seen: continue
        seen.add(u)
        try: r = pg.goto(u, wait_until='domcontentloaded', timeout=45000); pg.wait_for_timeout(2500)
        except Exception as e: print('FAIL', u, str(e).splitlines()[0]); continue
        n += 1
        txt = pg.inner_text('body')
        name = re.sub(r'[^a-z0-9]+', '_', urlparse(u).path.lower()).strip('_') or 'home'
        open(os.path.join(OUT, name + '.txt'), 'w', encoding='utf-8').write(u + '\n\n' + txt)
        pg.screenshot(path=os.path.join(OUT, name + '.png'), full_page=True)
        print('OK', r.status if r else '?', u, len(txt), 'chars ->', name)
        for h in pg.eval_on_selector_all('a[href]', 'a=>a.map(x=>x.href)'):
            if urlparse(h).netloc.replace('www.', '') == host and h.split('#')[0] not in seen and not re.search(r'\.(pdf|jpg|png|zip)$', h, re.I):
                todo.append(h)
    b.close()
print('pages read:', n)
