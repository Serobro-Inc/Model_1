# Read-only: attach to the user's Chrome (debug port) and read the text of the tab whose URL contains a keyword.
# No clicks, no typing, no navigation of the user's tab. Linked same-site pages are read in a NEW temporary tab that is closed after.
import sys, os, re
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright
port, key = sys.argv[1], sys.argv[2]; maxp = int(sys.argv[3]) if len(sys.argv) > 3 else 15
OUT = r'C:\Temp\serocoach\research\site'; os.makedirs(OUT, exist_ok=True)
def save(pg, u):
    txt = pg.inner_text('body'); name = re.sub(r'[^a-z0-9]+', '_', urlparse(u).path.lower()).strip('_') or 'home'
    open(os.path.join(OUT, name + '.txt'), 'w', encoding='utf-8').write(u + '\n\n' + txt)
    try: pg.screenshot(path=os.path.join(OUT, name + '.png'), full_page=True)
    except Exception: pass
    print('READ', u, len(txt), 'chars'); return txt
with sync_playwright() as p:
    b = p.chromium.connect_over_cdp('http://127.0.0.1:' + port)
    tabs = [pg for c in b.contexts for pg in c.pages if key in pg.url.lower()]
    if not tabs: print('no tab with', key); sys.exit(1)
    t = tabs[0]; host = urlparse(t.url).netloc.replace('www.', '')
    save(t, t.url)
    links = []
    for h in t.eval_on_selector_all('a[href]', 'a=>a.map(x=>x.href)'):
        h = h.split('#')[0]
        if urlparse(h).netloc.replace('www.', '') == host and h not in links and h.rstrip('/') != t.url.rstrip('/') and not re.search(r'\.(pdf|jpg|png|zip|mp4)$', h, re.I): links.append(h)
    print('same-site links:', links)
    if links:
        tmp = t.context.new_page()
        try:
            for u in links[:maxp]:
                try: tmp.goto(u, wait_until='domcontentloaded', timeout=45000); tmp.wait_for_timeout(2000); save(tmp, u)
                except Exception as e: print('FAIL', u, str(e).splitlines()[0])
        finally: tmp.close()
    b.close() if False else None   # never close the user's browser; just disconnect when the script ends
