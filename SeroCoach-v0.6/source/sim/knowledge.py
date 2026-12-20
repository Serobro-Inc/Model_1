"""Local reference library: books / PDFs the user adds, searchable offline (BM25), used by the brain as the
`lookup_reference` tool and as auto-attached context for matching questions.

The text never leaves the PC except as the few short passages the model is shown for a question.
Imported books live in DATA_DIR/knowledge/<book_id>/ (personal data, git-ignored, never packaged):
  meta.json      {id, title, source, pages, chunks, added}
  chunks.jsonl   one {"i", "page", "section", "text"} per line

  python knowledge.py add "C:\\path\\book.pdf" [--title "..."]   import a PDF (pdftotext, PyMuPDF or pypdf, whichever is installed)
  python knowledge.py search "panic attack symptoms"            show the best passages
"""
import json, math, os, re, shutil, subprocess, sys, threading, time

STOP = frozenset('''a an and are as at be by for from has have in into is it its of on or that the this to was were will with
not no nor but if then than so such can may must should would could do does did i you he she they we me my your our their
what which who whom how when where why also other more most any all each one two three per via e.g i.e etc'''.split())
_WORD = re.compile(r"[a-z0-9]+(?:'[a-z]+)?")
CHUNK_CHARS = 1400
_LOCK = threading.Lock()
_CACHE = {}          # root -> Library


def _stem(w):
    for suf in ('ations', 'ation', 'ions', 'ion', 'ives', 'ive', 'ings', 'ing', 'ness', 'ities', 'ity', 'ies', 'ied', 'ers', 'er', 'es',
                'ed', 'ly', 's'):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return w[:-len(suf)]
    return w


# everyday words / abbreviations -> the terms books use (applied to queries only)
ALIASES = {
    'adhd': 'attention deficit hyperactivity', 'add': 'attention deficit', 'ocd': 'obsessive compulsive', 'ptsd': 'posttraumatic stress',
    'ptsd.': 'posttraumatic stress', 'gad': 'generalized anxiety', 'bpd': 'borderline personality', 'asd': 'autism spectrum',
    'autism': 'autism spectrum', 'autistic': 'autism spectrum', 'depression': 'depressive major', 'depressed': 'depressive major',
    'bipolar': 'bipolar manic', 'manic': 'manic', 'anorexia': 'anorexia nervosa', 'bulimia': 'bulimia nervosa', 'binge': 'binge eating',
    'insomnia': 'insomnia sleep', 'nightmares': 'nightmare', 'ed': 'erectile', 'dementia': 'major neurocognitive',
    'alzheimers': 'alzheimer neurocognitive', "alzheimer's": 'alzheimer neurocognitive', 'alcoholism': 'alcohol use',
    'addiction': 'use disorder', 'addicted': 'use disorder', 'schizophrenic': 'schizophrenia', 'psychosis': 'psychotic',
    'social anxiety': 'social anxiety', 'phobia': 'phobia specific', 'tourette': 'tourette tic', 'tics': 'tic',
    'dyslexia': 'specific learning reading', 'hoarding': 'hoarding', 'symptoms': 'criteria', 'signs': 'criteria',
    'diagnosed': 'criteria', 'diagnose': 'criteria', 'last': 'duration', 'long': 'duration',
}


def tokens(text):
    return [_stem(w) for w in _WORD.findall(str(text or '').lower()) if w not in STOP and len(w) > 1]


_CODE = re.compile(r'\b(?:[VZ]?\d{2,3}\.\d{1,2}|[A-Z]\d{2}(?:\.\d{1,3})?)\b|\(\d{2,3}\)')


def expand(query):
    q = str(query or '')
    low = q.lower()
    extra = [v for k, v in ALIASES.items() if re.search(r'(?<![a-z])' + re.escape(k) + r'(?![a-z])', low)]
    return q + (' ' + ' '.join(extra) if extra else '')


# ------------------------------------------------------------------ PDF -> pages
def pdf_pages(path):
    """List of page texts. Tries pdftotext (poppler), then PyMuPDF, then pypdf."""
    exe = shutil.which('pdftotext')
    if exe:
        try:
            out = subprocess.run([exe, '-layout', '-enc', 'UTF-8', path, '-'], capture_output=True, timeout=300)
            if out.returncode == 0 and out.stdout.strip():
                return out.stdout.decode('utf-8', 'replace').split('\f')
        except (OSError, subprocess.SubprocessError):
            pass
    try:
        import pymupdf
        with pymupdf.open(path) as doc:
            return [p.get_text() for p in doc]
    except ImportError:
        pass
    try:
        import fitz
        with fitz.open(path) as doc:
            return [p.get_text() for p in doc]
    except ImportError:
        pass
    try:
        import pypdf
        return [p.extract_text() or '' for p in pypdf.PdfReader(path).pages]
    except ImportError:
        raise RuntimeError('No PDF reader found: install poppler (pdftotext) or "pip install pymupdf"')


def _clean(page):
    s = page.replace('\r', '')
    s = re.sub(r'-\n\s*', '', s)                       # re-join hyphenated line breaks
    s = re.sub(r'[ \t]{2,}', ' ', s)
    s = re.sub(r'\n\s*\n+', '\n\n', s)
    return s.strip()


_HEAD = re.compile(r'^\s*([A-Z][A-Za-z,\'\-/() ]{3,80}(?:Disorder|Disorders|Disability|Dysphoria|Syndrome|Episode|Problems?|Conditions?))\s*$')


def chunk_pages(pages, size=CHUNK_CHARS):
    """~size-char chunks per page, tagged with the page number and the nearest heading above them. Works line by line, so it
    copes with pdftotext (blank lines between paragraphs) and PyMuPDF / pypdf (every line on its own) alike."""
    out, section = [], ''
    for pno, raw in enumerate(pages, 1):
        text = _clean(raw)
        if not text:
            continue
        buf, sec_at_buf, body = '', section, False      # body: the running chunk has text beyond headings
        for ln_ in text.split('\n'):
            ln_ = ln_.strip()
            if not ln_:
                continue
            m = _HEAD.match(ln_)
            if m and len(ln_) < 100:
                if body and len(buf) > size * 0.3:               # a new disorder starts: close the running chunk
                    out.append({'page': pno, 'section': sec_at_buf, 'text': buf.strip()})
                    buf, body = '', False
                section = m.group(1).strip()
                if not body:
                    sec_at_buf = section                         # the most specific heading above the text wins
            else:
                if buf and len(buf) + len(ln_) > size and re.search(r'[.:;)]$', buf.rstrip()):
                    out.append({'page': pno, 'section': sec_at_buf, 'text': buf.strip()})
                    buf, sec_at_buf = '', section
                body = True
            buf += ln_ + ' '
        if buf.strip():
            out.append({'page': pno, 'section': sec_at_buf, 'text': buf.strip()})
    for i, c in enumerate(out):
        c['i'] = i
    return out


# ------------------------------------------------------------------ library
def _slug(s):
    return re.sub(r'[^a-z0-9]+', '-', s.lower()).strip('-')[:48] or 'book'


class Library:
    def __init__(self, root):
        self.root = root
        self.books, self.chunks = [], []      # chunks: (book_id, chunk)
        self._tf, self._len, self._df, self._avg = [], [], {}, 1.0
        self.load()

    def load(self):
        books, chunks = [], []
        if os.path.isdir(self.root):
            for bid in sorted(os.listdir(self.root)):
                d = os.path.join(self.root, bid)
                try:
                    with open(os.path.join(d, 'meta.json'), encoding='utf-8') as f:
                        meta = json.load(f)
                    with open(os.path.join(d, 'chunks.jsonl'), encoding='utf-8') as f:
                        cs = [json.loads(line) for line in f if line.strip()]
                except (OSError, ValueError):
                    continue
                if meta.get('enabled', True) is False:
                    books.append(meta); continue
                books.append(meta)
                chunks += [(meta['id'], c) for c in cs]
        tf, ln, df = [], [], {}
        for bid, c in chunks:
            toks = tokens(c.get('section', '') + ' ' + c['text'])
            d = {}
            for t in toks:
                d[t] = d.get(t, 0) + 1
            for t in d:
                df[t] = df.get(t, 0) + 1
            tf.append(d); ln.append(len(toks))
        # code / index listings (classification tables, the index) match everything weakly: down-weight them
        qual = [1.0 / (1 + 6 * len(_CODE.findall(c['text'])) / max(1, len(c['text'].split()))) for _, c in chunks]
        self.books, self.chunks, self._tf, self._len, self._df, self._quality = books, chunks, tf, ln, df, qual
        self._avg = (sum(ln) / len(ln)) if ln else 1.0

    def titles(self):
        return {b['id']: b.get('title') or b['id'] for b in self.books}

    def search(self, query, n=4, k1=1.4, b=0.75, section_boost=1.6):
        """BM25 over the chunks; a query term that also appears in the chunk's section heading counts extra."""
        q = list(dict.fromkeys(tokens(expand(query))))
        if not q or not self.chunks:
            return []
        N = len(self.chunks)
        idf = {t: math.log(1 + (N - self._df.get(t, 0) + 0.5) / (self._df.get(t, 0) + 0.5)) for t in q}
        scores = []
        for j, d in enumerate(self._tf):
            s = 0.0
            for t in q:
                f = d.get(t)
                if f:
                    s += idf[t] * f * (k1 + 1) / (f + k1 * (1 - b + b * self._len[j] / self._avg))
            if s:
                s *= self._quality[j]
                sec = set(tokens(self.chunks[j][1].get('section', '')))
                s *= 1 + (section_boost - 1) * (len(sec & set(q)) / len(q))
                scores.append((s, j))
        scores.sort(reverse=True)
        titles, out, seen = self.titles(), [], set()
        for s, j in scores:
            bid, c = self.chunks[j]
            key = (bid, c['page'])
            if key in seen:
                continue
            seen.add(key)
            out.append({'book': titles.get(bid, bid), 'book_id': bid, 'page': c['page'], 'section': c.get('section', ''),
                        'text': c['text'], 'score': round(s, 2)})
            if len(out) >= n:
                break
        return out

    def best_score_ratio(self, query):
        """How strongly a query matches the library (top BM25 score / number of query terms); ~>2.5 = clearly on topic."""
        q = list(dict.fromkeys(tokens(expand(query))))
        hits = self.search(query, 1)
        return (hits[0]['score'] / max(1, len(q))) if hits else 0.0


def library(root):
    with _LOCK:
        lib = _CACHE.get(root)
        if lib is None:
            lib = _CACHE[root] = Library(root)
        return lib


_PNUM = re.compile(r'^\s*(\d{1,4})\b|\b(\d{1,4})\s*$')


def printed_pages(pages):
    """PDF page index -> the number printed on the page (what the reader sees in the book). Reads a number at the very start
    or end of each page, then takes the most common offset (pdf index - printed) and applies it to every page; a page with
    no reliable offset keeps its PDF index."""
    votes = {}
    for i, raw in enumerate(pages, 1):
        ls = [x for x in raw.split('\n') if x.strip()]
        if not ls:
            continue
        for ln_ in (ls[0], ls[-1]):
            m = _PNUM.search(ln_.strip())
            if m:
                n = int(m.group(1) or m.group(2))
                if 0 < n < i:
                    votes[i - n] = votes.get(i - n, 0) + 1
    if not votes:
        return {}
    off, cnt = max(votes.items(), key=lambda kv: kv[1])
    if cnt < max(5, len(pages) // 10):
        return {}
    return {i: i - off for i in range(off + 1, len(pages) + 1)}


def add_pdf(root, path, title=None):
    pages = pdf_pages(path)
    chunks = chunk_pages(pages)
    pmap = printed_pages(pages)
    for c in chunks:                                      # cite the page number printed in the book, as a reader would
        c['pdf_page'] = c['page']
        c['page'] = pmap.get(c['page'], c['page'])
    if not chunks:
        raise RuntimeError('No text found in %s (scanned images need OCR first)' % path)
    title = title or os.path.splitext(os.path.basename(path))[0].replace('-', ' ').replace('_', ' ')
    bid = _slug(title)
    d = os.path.join(root, bid)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, 'chunks.jsonl'), 'w', encoding='utf-8') as f:
        for c in chunks:
            f.write(json.dumps(c, ensure_ascii=False) + '\n')
    meta = {'id': bid, 'title': title, 'source': os.path.basename(path), 'pages': len(pages), 'chunks': len(chunks),
            'added': time.strftime('%Y-%m-%d %H:%M')}
    with open(os.path.join(d, 'meta.json'), 'w', encoding='utf-8') as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    with _LOCK:
        _CACHE.pop(root, None)
    return meta


def remove(root, bid):
    d = os.path.join(root, _slug(bid))
    if os.path.isdir(d) and os.path.abspath(d).startswith(os.path.abspath(root)):
        shutil.rmtree(d)
    with _LOCK:
        _CACHE.pop(root, None)


def format_hits(hits, max_chars=1200):
    """Passages as compact text for the model (book, page, section, excerpt)."""
    lines = []
    for h in hits:
        t = h['text'] if len(h['text']) <= max_chars else h['text'][:max_chars].rsplit(' ', 1)[0] + ' ...'
        lines.append('[%s, p.%s%s]\n%s' % (h['book'], h['page'], (' - ' + h['section']) if h['section'] else '', t))
    return '\n\n'.join(lines)


def _main(argv):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.join(os.environ.get('SERO_DATA_DIR') or os.path.join(here, 'data'), 'knowledge')
    if len(argv) >= 2 and argv[0] == 'add':
        title = argv[argv.index('--title') + 1] if '--title' in argv else None
        print(json.dumps(add_pdf(root, argv[1], title), indent=1))
    elif len(argv) >= 2 and argv[0] == 'search':
        for h in library(root).search(' '.join(argv[1:]), 4):
            print('\n== %s p.%s [%s] score %s\n%s' % (h['book'], h['page'], h['section'], h['score'], h['text'][:500]))
    elif argv and argv[0] == 'list':
        print(json.dumps(library(root).books, indent=1))
    else:
        print(__doc__)


if __name__ == '__main__':
    _main(sys.argv[1:])
