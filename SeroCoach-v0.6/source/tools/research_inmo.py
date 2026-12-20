# Research INMO Air3 smartglasses specs + developer info from public web pages (read-only, headless Chrome + HTTP).
import os, re, json, sys, urllib.request, urllib.parse
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
try:
    import truststore; truststore.inject_into_ssl()
except Exception: pass
OUT = r'C:\Temp\serocoach\research\inmo'; os.makedirs(OUT, exist_ok=True)
UA = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130 Safari/537.36'}
def get(u, data=None):
    r = urllib.request.urlopen(urllib.request.Request(u, data=data, headers=UA), timeout=25)
    return r.geturl(), r.read().decode('utf-8', 'replace')
def ddg(q):
    try:
        _, h = get('https://html.duckduckgo.com/html/', urllib.parse.urlencode({'q': q}).encode())
        res = re.findall(r'class="result__a" href="([^"]+)"[^>]*>(.*?)</a>', h)
        out = []
        for href, t in res:
            m = re.search(r'uddg=([^&]+)', href); u = urllib.parse.unquote(m.group(1)) if m else href
            out.append((u, re.sub('<[^>]+>', '', t)))
        return out
    except Exception as e: return [('ERR', str(e))]
def text(h):
    h = re.sub(r'(?is)<(script|style|noscript)[^>]*>.*?</\1>', ' ', h)
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', h)).strip()
qs = ['INMO Air3 specs', 'INMO Air3 SDK developer', 'INMO Air3 Android version Snapdragon', 'INMO Air3 camera resolution display 1080p',
      'INMO Air 3 ring touchpad controls', 'INMO Air3 review', 'INMO Air3 sideload apk', 'inmoxr developer documentation']
links = {}
for q in qs:
    r = ddg(q); print('Q', q, len(r))
    for u, t in r[:8]:
        print('   ', t[:80], '|', u[:110]); links.setdefault(u, t)
json.dump(links, open(os.path.join(OUT, 'links.json'), 'w'), indent=1)
pages = [u for u in links if u.startswith('http') and not re.search(r'youtube|facebook|tiktok|instagram|x\.com|twitter|reddit\.com/r/.+/comments/.+/\?', u)][:22]
for u in pages:
    try:
        fu, h = get(u); t = text(h)
        name = re.sub(r'[^a-z0-9]+', '_', urllib.parse.urlparse(fu).netloc + urllib.parse.urlparse(fu).path)[:90]
        open(os.path.join(OUT, name + '.txt'), 'w', encoding='utf-8').write(fu + '\n\n' + t[:40000])
        print('READ', len(t), fu[:110])
    except Exception as e: print('FAIL', u[:100], str(e)[:80])
