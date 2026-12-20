# Read-only: full DOM text (including hidden carousel slides), media names and headings of the user's open tab. No clicks/typing.
import sys, os, json
from playwright.sync_api import sync_playwright
port, key = sys.argv[1], sys.argv[2]
OUT = r'C:\Temp\serocoach\research\site'; os.makedirs(OUT, exist_ok=True)
with sync_playwright() as p:
    b = p.chromium.connect_over_cdp('http://127.0.0.1:' + port)
    t = [pg for c in b.contexts for pg in c.pages if key in pg.url.lower()][0]
    d = t.evaluate("""() => {
      const clean = s => (s || '').replace(/\\s+/g, ' ').trim();
      const sections = [...document.querySelectorAll('section, [class*=slide], [class*=card], [class*=mentor]')]
        .map(e => clean(e.textContent)).filter(s => s.length > 20);
      const media = [...document.querySelectorAll('img[src], video source[src], video[src], [style*=background-image]')]
        .map(e => e.getAttribute('src') || e.getAttribute('alt') || e.style.backgroundImage).filter(Boolean);
      const alts = [...document.querySelectorAll('img[alt]')].map(e => e.alt).filter(Boolean);
      return { title: document.title, all: clean(document.body.textContent), sections: [...new Set(sections)], media: [...new Set(media)], alts };
    }""")
    open(os.path.join(OUT, 'home_dom.json'), 'w', encoding='utf-8').write(json.dumps(d, indent=1, ensure_ascii=False))
    print('title:', d['title'], '| chars', len(d['all']), '| sections', len(d['sections']), '| media', len(d['media']))
