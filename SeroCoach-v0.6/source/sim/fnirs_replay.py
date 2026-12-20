"""Sero Coach simulator - REAL fNIRS replay (DESIGN.md section 4 + section 10 item 5).

Streams real prefrontal fNIRS recordings in real time (looping) and derives the section-4 `fnirs` block
({load, stress, asym, quality} + extras) from the REAL signal with a causal, device-style pipeline:

  raw -> [short-separation regression, HOT-2000 only: SD3cm - beta*SD1cm, beta from running cov/var]
      -> band-pass 0.01-0.2 Hz (2nd-order RBJ high-pass + 2nd-order low-pass biquads, pure Python, causal)
      -> per-session channel scaling (session std of the filtered signal = "calibration")
      -> 30 s sliding window features per channel: mean, slope, std
      -> load   = ridge regression on n-back level + Platt sigmoid (trained on Tufts n-back labels, see --train)
         stress = heuristic arousal index from HbT/HbO amplitude (10 s rolling std vs session median) and pulse rate
                  vs the session baseline (HOT-2000 preliminary sessions have pulse; others have none)
         asym   = (L-R)/(|L|+|R|) on 5 s moving averages (laterality index, like the HOT-2000 neurofeedback LI)
         quality= SNR of the band (0.01-0.2 Hz power vs >0.2 Hz residual) + head motion (gyro), good/fair/poor/none

Datasets (CC BY 4.0), read straight from the zips in SERO_FNIRS_DIR (default C:\\Temp\\serocoach_deps\\fnirs):
  tufts   tufts_whole_data.zip   Tufts fNIRS2MW (Huang et al., NeurIPS 2021 Datasets & Benchmarks), 68 subjects, 5.2 Hz,
          AB/CD = 2 forehead locations (treated as left/right PFC), I/PHI = intensity/phase, O/DO = HbO/HbR, label = n-back 0..3
  hot2000 neurofeedback_asym.zip  Hiyama, Hirata & Sato, "Prefrontal Cortex Asymmetry Modulation during Neurofeedback
          Training: fNIRS Dataset", Zenodo 10.5281/zenodo.15022477 (2025). HOT-2000 2-channel headset, 10 Hz, HbT SD3cm/SD1cm
          left/right, pulse rate, accelerometer, gyro, Mark 0 = rest / 1 = feedback. Each trial = 60 s, a session = one day.

  python sim/fnirs_replay.py --train      fit + cross-validate the load model -> sim/fnirs_model.json (prints honest accuracy)
  python sim/fnirs_replay.py --demo       print a few derived blocks from a replay

No numpy needed (pure Python); numpy is not used.
"""
import bisect, csv, io, json, math, os, re, sys, threading, time, zipfile
import paths  # offline deps location (packaged or dev)
from collections import deque

HERE = os.path.dirname(os.path.abspath(__file__))
FNIRS_DIR = os.environ.get('SERO_FNIRS_DIR', paths.dep('fnirs'))
MODEL_PATH = os.path.join(HERE, 'fnirs_model.json')
TUFTS_ZIP = 'tufts_whole_data.zip'
HOT_ZIP = 'neurofeedback_asym.zip'
TUFTS_FS = 5.2          # dataset page: "All measurements are recorded at a regular sampling rate of 5.2 Hz"
HOT_FS = 10.0           # headset time column steps 0.1 s
WINDOW_S = 30.0         # Tufts benchmark window length (30 s)
LAG_S = 5.0             # hemodynamic lag: training windows start >= 5 s into a block
TUFTS_CH = ['AB_I_O', 'AB_PHI_O', 'AB_I_DO', 'AB_PHI_DO', 'CD_I_O', 'CD_PHI_O', 'CD_I_DO', 'CD_PHI_DO']

CITATIONS = {
    'tufts': {'name': 'Tufts fNIRS to Mental Workload (fNIRS2MW)', 'license': 'CC BY 4.0',
              'cite': 'Huang Z., Wang L., Blaney G., Slaughter C., McKeon D., Zhou Z., Jacob R., Hughes M. C. '
                      'The Tufts fNIRS Mental Workload Dataset & Benchmark for Brain-Computer Interfaces that Generalize. '
                      'NeurIPS 2021 Datasets and Benchmarks Track.',
              'url': 'https://tufts-hci-lab.github.io/code_and_datasets/fNIRS2MW.html'},
    'hot2000': {'name': 'Prefrontal Cortex Asymmetry Modulation during Neurofeedback Training: fNIRS Dataset (HOT-2000)',
                'license': 'CC BY 4.0',
                'cite': 'Hiyama R., Hirata T., Sato H. (2025). Zenodo. doi:10.5281/zenodo.15022477',
                'url': 'https://doi.org/10.5281/zenodo.15022477'},
}


# ------------------------------------------------------------------ filters (pure Python, causal)
class Biquad:
    """RBJ cookbook 2nd-order low/high-pass, Direct Form I, one channel. Initialised to steady state on the first sample."""

    def __init__(self, kind, f0, fs, q=0.7071):
        w = 2 * math.pi * f0 / fs
        c, a = math.cos(w), math.sin(w) / (2 * q)
        b = [(1 - c) / 2, 1 - c, (1 - c) / 2] if kind == 'lp' else [(1 + c) / 2, -(1 + c), (1 + c) / 2]
        a0 = 1 + a
        self.b = [x / a0 for x in b]
        self.a1, self.a2 = -2 * c / a0, (1 - a) / a0
        self.kind = kind
        self.init = False

    def __call__(self, x):
        if not self.init:
            self.init = True
            self.x1 = self.x2 = x
            self.y1 = self.y2 = (x if self.kind == 'lp' else 0.0)
        b = self.b
        y = b[0] * x + b[1] * self.x1 + b[2] * self.x2 - self.a1 * self.y1 - self.a2 * self.y2
        self.x2, self.x1, self.y2, self.y1 = self.x1, x, self.y1, y
        return y


class BandPass:
    def __init__(self, fs, lo=0.01, hi=0.2):
        self.hp, self.lp = Biquad('hp', lo, fs), Biquad('lp', hi, fs)

    def __call__(self, x):
        return self.lp(self.hp(x))


def gain_at(filt_factory, f, fs, secs=None):
    """Measured steady-state amplitude gain of a filter at frequency f (used by tests)."""
    flt = filt_factory()
    n = int((secs or max(20 / f, 400)) * fs)
    out = []
    for i in range(n):
        out.append(flt(math.sin(2 * math.pi * f * i / fs)))
    tail = out[n // 2:]
    return (max(tail) - min(tail)) / 2


# ------------------------------------------------------------------ data sources
def _zip(name):
    p = os.path.join(FNIRS_DIR, name)
    return zipfile.ZipFile(p) if os.path.isfile(p) else None


def _zip_required(name):
    """Like _zip, but a missing dataset is a clear OSError (the API answers 400), not a None used as a context manager."""
    z = _zip(name)
    if z is None:
        raise FileNotFoundError('dataset not installed: %s (expected in %s)' % (name, FNIRS_DIR))
    return z


_CACHE = {}
_CACHE_LOCK = threading.Lock()


def _cached(key, fn):
    with _CACHE_LOCK:
        if key in _CACHE:
            return _CACHE[key]
    v = fn()
    with _CACHE_LOCK:
        _CACHE[key] = v
        if len(_CACHE) > 12:
            _CACHE.pop(next(iter(_CACHE)))
    return v


def tufts_subjects():
    z = _zip(TUFTS_ZIP)
    if not z:
        return []
    with z:
        ids = [int(m.group(1)) for n in z.namelist() for m in [re.search(r'sub_(\d+)\.csv$', n)] if m]
    return sorted(ids)


def load_tufts(sub):
    """-> dict(fs, names, rows=[[8 floats]], labels=[int])"""
    def ld():
        with _zip_required(TUFTS_ZIP) as z:
            txt = z.read('whole_data/sub_%d.csv' % int(sub)).decode('utf-8')
        rd = csv.reader(io.StringIO(txt))
        hdr = next(rd)
        idx = [hdr.index(c) for c in TUFTS_CH]
        li = hdr.index('label')
        rows, labels = [], []
        for r in rd:
            if len(r) < len(hdr):
                continue
            rows.append([float(r[i]) for i in idx])
            labels.append(int(float(r[li])))
        return {'dataset': 'tufts', 'subject': str(sub), 'session': 'whole', 'fs': TUFTS_FS, 'names': list(TUFTS_CH),
                'rows': rows, 'labels': labels}
    return _cached(('tufts', int(sub)), ld)


def hot_index():
    """{'main/ID1': ['Day1','Day2'], 'prelim/ID1': [...]}"""
    def ld():
        z = _zip(HOT_ZIP)
        if not z:
            return {}
        out = {}
        with z:
            for n in z.namelist():
                m = re.match(r'(Main|Preliminary)_Experiment/(ID\d+)/\2_(Day\d+)/\2_\3_(\d+)\.csv$', n)
                if m:
                    key = ('main' if m.group(1) == 'Main' else 'prelim') + '/' + m.group(2)
                    out.setdefault(key, set()).add(m.group(3))
        # prelim/* first: those sessions have the pulse channel
        return {k: sorted(v) for k, v in sorted(out.items(), key=lambda kv: (kv[0].split('/')[0] != 'prelim', int(kv[0].split('ID')[1])))}
    return _cached('hot_index', ld)


HOT_COLS = {'hbt_l3': 'HbT change(left SD3cm)', 'hbt_l1': 'HbT change(left SD1cm)', 'hbt_r3': 'HbT change(right SD3cm)',
            'hbt_r1': 'HbT change(right SD1cm)', 'pulse': 'Pulse Rate', 'gx': 'Gyro-X', 'gy': 'Gyro-Y', 'gz': 'Gyro-Z',
            'ax': 'ACC-X', 'ay': 'ACC-Y', 'az': 'ACC-Z', 'mark': 'Mark'}
HOT_NAMES = ['hbt_l3', 'hbt_l1', 'hbt_r3', 'hbt_r1', 'pulse', 'ax', 'ay', 'az', 'gx', 'gy', 'gz']


def load_hot(subject, session):
    """subject 'main/ID1' | 'prelim/ID3', session 'Day1'. Trials 1..N concatenated in order (each 60 s)."""
    def ld():
        exp, sid = subject.split('/')
        folder = ('Main' if exp == 'main' else 'Preliminary') + '_Experiment'
        with _zip_required(HOT_ZIP) as z:
            pre = '%s/%s/%s_%s/' % (folder, sid, sid, session)
            trials = sorted((n for n in z.namelist() if n.startswith(pre) and n.endswith('.csv')),
                            key=lambda n: int(re.search(r'_(\d+)\.csv$', n).group(1)))
            rows, labels, trial_of = [], [], []
            for ti, n in enumerate(trials):
                lines = z.read(n).decode('utf-8', 'replace').splitlines()
                hi = next(i for i, l in enumerate(lines) if l.startswith('Device time'))
                hdr = lines[hi].split(',')
                idx = {k: hdr.index(v) for k, v in HOT_COLS.items()}
                for l in lines[hi + 1:]:
                    r = l.split(',')
                    if len(r) < len(hdr) - 1:
                        continue
                    try:
                        v = [float(r[idx[k]]) for k in HOT_NAMES]
                    except ValueError:
                        continue
                    if v[0] == 0.0 and v[2] == 0.0 and v[1] == 0.0:   # headset warm-up zeros at trial start
                        continue
                    rows.append(v)
                    labels.append(int(float(r[idx['mark']] or 0)))
                    trial_of.append(ti + 1)
        if not rows:
            raise ValueError('no data for %s %s' % (subject, session))
        # each 60 s trial is a separate recording whose HbT baseline restarts: stitch the 4 HbT channels so the
        # concatenated session is continuous (shift = last sample of the previous trial - first sample of this one)
        off = [0.0] * 4
        for i in range(1, len(rows)):
            if trial_of[i] != trial_of[i - 1]:
                off = [rows[i - 1][c] - rows[i][c] for c in range(4)]
            if any(off):
                for c in range(4):
                    rows[i][c] += off[c]
            if i + 1 < len(rows) and trial_of[i + 1] != trial_of[i]:
                off = [0.0] * 4
        return {'dataset': 'hot2000', 'subject': subject, 'session': session, 'fs': HOT_FS, 'names': list(HOT_NAMES),
                'rows': rows, 'labels': labels, 'trials': trial_of}
    return _cached(('hot', subject, session), ld)


def load_source(dataset, subject, session=None):
    if dataset == 'tufts':
        return load_tufts(int(re.sub(r'\D', '', str(subject)) or 1))
    if dataset == 'hot2000':
        idx = hot_index()
        if subject not in idx:
            raise ValueError('unknown HOT-2000 subject %r' % subject)
        return load_hot(subject, session or idx[subject][0])
    raise ValueError('unknown dataset %r' % dataset)


def sources():
    hot = hot_index()
    return {'datasets': [
        {'id': 'tufts', 'label': 'Real replay (Tufts n-back)', 'fs': TUFTS_FS, 'available': bool(tufts_subjects()),
         'subjects': [str(s) for s in tufts_subjects()], 'sessions': {'*': ['whole']},
         'channels': TUFTS_CH, 'ground_truth': 'n-back level 0..3', 'modes': ['replay', 'scenario'],
         'credit': CITATIONS['tufts']},
        {'id': 'hot2000', 'label': 'Real replay (HOT-2000 headset)', 'fs': HOT_FS, 'available': bool(hot),
         'subjects': list(hot.keys()), 'sessions': hot, 'channels': HOT_NAMES,
         'ground_truth': 'task mark 0 = rest, 1 = neurofeedback', 'modes': ['replay', 'scenario'],
         'note': 'pulse rate is recorded only in the prelim/* sessions (main/* have zeros)',
         'credit': CITATIONS['hot2000']}]}


# ------------------------------------------------------------------ pipeline
class Window:
    """Trailing window of equally spaced samples (per channel) with O(1) running sums for mean / slope / std."""

    def __init__(self, n, nch):
        self.n, self.nch = n, nch
        self.buf = deque()
        self.s = [0.0] * nch
        self.s2 = [0.0] * nch
        self.st = [0.0] * nch     # sum of k*x with k = absolute sample index
        self.k = 0

    def push(self, v):
        k = self.k
        self.buf.append((k, v))
        for c in range(self.nch):
            x = v[c]
            self.s[c] += x; self.s2[c] += x * x; self.st[c] += k * x
        if len(self.buf) > self.n:
            k0, o = self.buf.popleft()
            for c in range(self.nch):
                x = o[c]
                self.s[c] -= x; self.s2[c] -= x * x; self.st[c] -= k0 * x
        self.k += 1

    def full(self):
        return len(self.buf) >= self.n

    def stats(self, fs):
        """-> (means, slopes per WINDOW_S seconds, stds)"""
        m = len(self.buf)
        if m < 2:
            return [0.0] * self.nch, [0.0] * self.nch, [0.0] * self.nch
        k0 = self.buf[0][0]
        # k runs k0..k0+m-1; centre it
        kbar = k0 + (m - 1) / 2.0
        skk = m * (m * m - 1) / 12.0
        means, slopes, stds = [], [], []
        for c in range(self.nch):
            mu = self.s[c] / m
            var = max(0.0, self.s2[c] / m - mu * mu)
            cov = self.st[c] - kbar * self.s[c]       # sum (k-kbar) x
            means.append(mu)
            slopes.append(cov / skk * fs * WINDOW_S)  # change per 30 s
            stds.append(math.sqrt(var))
        return means, slopes, stds


class RunStd:
    """Short trailing window mean/std of one or more channels (no slope)."""

    def __init__(self, n, nch):
        self.w = Window(n, nch)

    def push(self, v):
        self.w.push(v)

    def mean_std(self):
        m = len(self.w.buf) or 1
        mu = [s / m for s in self.w.s]
        sd = [math.sqrt(max(0.0, s2 / m - u * u)) for s2, u in zip(self.w.s2, mu)]
        return mu, sd


def _sig(x):
    x = max(-30.0, min(30.0, x))
    return 1.0 / (1.0 + math.exp(-x))


def _median(v):
    v = sorted(v)
    return v[len(v) // 2] if v else 0.0


class Pipeline:
    """Causal per-sample processing of one source. push(raw_row, label) -> filtered sample dict; derived() -> fnirs block."""

    def __init__(self, src, model=None, model_note=''):
        self.src, self.ds, self.fs = src, src['dataset'], src['fs']
        self.model, self.model_note = model, model_note
        fs = self.fs
        if self.ds == 'tufts':
            self.nfeat_ch = 8
        else:
            self.nfeat_ch = 2               # HbT brain left/right (after short-separation regression)
        nf = self.nfeat_ch
        self.bp = [BandPass(fs) for _ in range(nf if self.ds == 'tufts' else 4)]
        self.snr_ch = list(range(8)) if self.ds == 'tufts' else [0, 2]    # raw channels used for SNR (HOT: long SD3cm)
        self.hf = [Biquad('lp', 0.2, fs) for _ in self.snr_ch]           # for SNR: raw minus low-passed = >0.2 Hz residual
        self.snr_bp = [BandPass(fs) for _ in self.snr_ch]
        self.win = Window(int(round(WINDOW_S * fs)), nf)
        self.snr_sig = RunStd(int(round(WINDOW_S * fs)), len(self.snr_ch))
        self.snr_noise = RunStd(int(round(WINDOW_S * fs)), len(self.snr_ch))
        self.amp = RunStd(int(round(10 * fs)), 1)
        self.ma5 = RunStd(int(round(5 * fs)), 2)
        self.motion = RunStd(int(round(5 * fs)), 1)
        self.pulse = deque(maxlen=int(10 * fs))
        self.amp_hist = deque(maxlen=600)   # one entry per second of signal, 10 min
        self.pulse_hist = deque(maxlen=600)
        self.cov = [[0.0, 0.0, 0.0], [0.0, 0.0, 0.0]]                 # EWMA (var1, cov13, n) per hemisphere
        self.alpha = 1.0 / (60 * fs)
        self.scale = src.get('_scale') or session_scale(src)
        self.n = 0
        self.load_s = None
        self.last = {}
        self.label = None

    # -- per sample
    def push(self, row, label=None):
        self.label = label
        ds = self.ds
        if ds == 'tufts':
            f = [self.bp[c](row[c]) / self.scale[c] for c in range(8)]
            feat = f
            hbo_l, hbr_l, hbo_r, hbr_r = f[0], f[2], f[4], f[6]
            hbt_l, hbt_r = hbo_l + hbr_l, hbo_r + hbr_r
            plot = {'hbo_l': hbo_l, 'hbr_l': hbr_l, 'hbo_r': hbo_r, 'hbr_r': hbr_r}
            pulse, gyro = None, None
            asym_in = (hbo_l, hbo_r)
        else:
            l3, l1, r3, r1 = (self.bp[i](row[i]) for i in range(4))
            brain = []
            for h, (a3, a1) in enumerate(((l3, l1), (r3, r1))):
                c = self.cov[h]
                if self.n == 0:
                    c[0], c[1] = a1 * a1, a1 * a3
                else:
                    c[0] += self.alpha * (a1 * a1 - c[0]); c[1] += self.alpha * (a1 * a3 - c[1])
                beta = max(0.0, min(4.0, c[1] / c[0])) if c[0] > 1e-12 and self.n > 10 * self.fs else 0.0
                c[2] = beta
                brain.append(a3 - beta * a1)
            hbt_l, hbt_r = brain[0] / self.scale[0], brain[1] / self.scale[1]
            feat = [hbt_l, hbt_r]
            plot = {'hbt_l': hbt_l, 'hbt_r': hbt_r, 'skin_l': l1 / self.scale[2], 'skin_r': r1 / self.scale[3]}
            p = row[4]
            pulse = p if 35 <= p <= 200 else None
            gyro = math.sqrt(row[8] ** 2 + row[9] ** 2 + row[10] ** 2)
            asym_in = (hbt_l, hbt_r)
        self.win.push(feat)
        rs = [row[c] for c in self.snr_ch]
        self.snr_sig.push([b(x) for x, b in zip(rs, self.snr_bp)])
        self.snr_noise.push([x - lpf(x) for x, lpf in zip(rs, self.hf)])
        self.amp.push([hbt_l + hbt_r])
        self.ma5.push(list(asym_in))
        if gyro is not None:
            self.motion.push([gyro])
        if pulse is not None:
            self.pulse.append(pulse)
        self.n += 1
        if self.n % max(1, int(round(self.fs))) == 0:     # once per second of signal
            _, sd = self.amp.mean_std()
            self.amp_hist.append(sd[0])
            if self.pulse:
                self.pulse_hist.append(_median(self.pulse))
        return plot

    # -- features / model
    def features(self):
        means, slopes, stds = self.win.stats(self.fs)
        return means + slopes + stds

    def derived(self):
        fs = self.fs
        out = {}
        # load
        feats = self.features()
        note = ''
        if self.ds == 'tufts' and self.model and self.win.full():
            p = apply_model(self.model, feats)
            note = 'ridge+Platt on n-back labels' + (' (' + self.model_note + ')' if self.model_note else '')
        else:
            # HOT-2000 has no workload labels: heuristic = mean bilateral activation in the last 30 s (z units) -> sigmoid
            means = feats[:self.nfeat_ch]
            act = sum(means) / max(1, len(means)) if self.ds != 'tufts' else (feats[0] + feats[4]) / 2
            p = _sig(1.5 * act)
            note = 'heuristic: bilateral activation (no workload labels in this dataset)' if self.ds != 'tufts' else ('warming up: first %d s of the 30 s window (heuristic until full)' % int(WINDOW_S) if self.model else 'heuristic (no fnirs_model.json - run fnirs_replay.py --train)')
        a = 1.0 / max(1.0, 5.0)        # derived() runs about once per second -> 5 s smoothing
        self.load_s = p if self.load_s is None else self.load_s + a * (p - self.load_s)
        out['load'] = round(max(0.0, min(1.0, self.load_s)), 3)
        # stress / arousal
        _, sd = self.amp.mean_std()
        base_amp = _median(self.amp_hist) or sd[0] or 1.0
        r_amp = sd[0] / base_amp if base_amp > 1e-9 else 1.0
        s_amp = _sig(2.0 * (r_amp - 1.0) - 0.4)
        pr = _median(self.pulse) if self.pulse else None
        if pr is not None and len(self.pulse_hist) >= 10:
            base_pr = _median(self.pulse_hist)
            s_pr = _sig((pr - base_pr) / 6.0 - 0.4)
            stress = 0.5 * s_amp + 0.5 * s_pr
            out['pulse_bpm'] = round(pr, 1)
            out['pulse_base'] = round(base_pr, 1)
            snote = 'HbT amplitude + pulse rate vs session baseline (heuristic)'
        else:
            stress = s_amp
            if pr is not None:
                out['pulse_bpm'] = round(pr, 1)
            snote = ('HbO+HbR' if self.ds == 'tufts' else 'HbT') + ' amplitude vs session median (heuristic, no pulse)'
        out['stress'] = round(stress, 3)
        # asymmetry (laterality index on 5 s moving averages)
        mu, _ = self.ma5.mean_std()
        L, R = mu[0], mu[1]
        den = abs(L) + abs(R)
        out['asym'] = round((L - R) / den, 3) if den > 1e-6 else 0.0
        # quality
        _, s_sd = self.snr_sig.mean_std()
        _, n_sd = self.snr_noise.mean_std()
        sig_raw = s_sd
        snr = [20 * math.log10(max(1e-9, a_) / max(1e-9, b_)) for a_, b_ in zip(sig_raw, n_sd)]
        snr_db = _median(snr) if snr else 0.0      # 0.01-0.2 Hz band vs >0.2 Hz residual, 30 s, median over channels
        mot = None
        if self.ds == 'hot2000':
            _, msd = self.motion.mean_std()
            mot = msd[0]
        flat = all(s < 1e-6 for s in sig_raw)
        if flat or self.n < fs * 5:
            q = 'none' if flat else 'fair'
        elif snr_db >= 4 and (mot is None or mot < 3.0):
            q = 'good'
        elif snr_db >= 0 and (mot is None or mot < 8.0):
            q = 'fair'
        else:
            q = 'poor'
        out['quality'] = q
        out['snr_db'] = round(snr_db, 1)
        if mot is not None:
            out['motion_dps'] = round(mot, 2)
        if self.ds == 'hot2000':
            out['ssr_beta'] = [round(self.cov[0][2], 3), round(self.cov[1][2], 3)]
        out['notes'] = {'load': note, 'stress': snote}
        return out


def session_scale(src):
    """Per-channel std of the band-passed signal over the whole session ("calibration" constants)."""
    rows, fs = src['rows'], src['fs']
    if src['dataset'] == 'tufts':
        idx = list(range(8))
    else:
        idx = [0, 2, 1, 3]   # l3, r3, l1, r1 -> scale order: brain-left, brain-right, skin-left, skin-right
    out = []
    for c in idx:
        bp = BandPass(fs)
        s = s2 = 0.0
        n = 0
        for i, r in enumerate(rows):
            y = bp(r[c])
            if i > 60 * fs:            # skip the filter start-up
                s += y; s2 += y * y; n += 1
        sd = math.sqrt(max(0.0, s2 / max(1, n) - (s / max(1, n)) ** 2)) if n else 1.0
        out.append(sd if sd > 1e-9 else 1.0)
    src['_scale'] = out
    return out


# ------------------------------------------------------------------ load model (ridge + Platt), pure Python linear algebra
def feature_names():
    return ['%s_%s' % (k, c) for k in ('mean', 'slope', 'std') for c in TUFTS_CH]


def apply_model(m, feats):
    z = [(f - mu) / sd for f, mu, sd in zip(feats, m['mean'], m['std'])]
    y = sum(w * x for w, x in zip(m['w'], z)) + m['b']
    a, c = m['platt']
    return _sig(a * y + c)


def _solve(A, b):
    n = len(b)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(M[r][i]))
        M[i], M[p] = M[p], M[i]
        piv = M[i][i] or 1e-12
        for r in range(i + 1, n):
            f = M[r][i] / piv
            if f:
                Mr, Mi = M[r], M[i]
                for c in range(i, n + 1):
                    Mr[c] -= f * Mi[c]
    x = [0.0] * n
    for i in range(n - 1, -1, -1):
        x[i] = (M[i][n] - sum(M[i][c] * x[c] for c in range(i + 1, n))) / (M[i][i] or 1e-12)
    return x


def fit_ridge(X, y, lam=10.0):
    d = len(X[0])
    mean = [sum(r[j] for r in X) / len(X) for j in range(d)]
    std = [math.sqrt(sum((r[j] - mean[j]) ** 2 for r in X) / len(X)) or 1.0 for j in range(d)]
    Z = [[(r[j] - mean[j]) / std[j] for j in range(d)] for r in X]
    ym = sum(y) / len(y)
    A = [[0.0] * d for _ in range(d)]
    bvec = [0.0] * d
    for z, t in zip(Z, y):
        tt = t - ym
        for i in range(d):
            zi = z[i]
            if zi:
                Ai = A[i]
                for j in range(i, d):
                    Ai[j] += zi * z[j]
                bvec[i] += zi * tt
    for i in range(d):
        for j in range(i):
            A[i][j] = A[j][i]
        A[i][i] += lam
    w = _solve(A, bvec)
    m = {'mean': mean, 'std': std, 'w': w, 'b': ym, 'platt': [1.0, 0.0]}
    # Platt scaling on the training predictions: target = high load (n-back >= 2)
    preds = [sum(wi * zi for wi, zi in zip(w, z)) + ym for z in Z]
    m['platt'] = fit_platt(preds, [1 if t >= 2 / 3 - 1e-9 else 0 for t in y])
    return m


def fit_platt(p, t, it=60):
    a, c = 1.0, 0.0
    for _ in range(it):     # Newton steps on the 2-parameter logistic loss
        ga = gc = haa = hac = hcc = 0.0
        for x, y in zip(p, t):
            q = _sig(a * x + c)
            e, w = q - y, q * (1 - q)
            ga += e * x; gc += e; haa += w * x * x; hac += w * x; hcc += w
        haa += 1e-6; hcc += 1e-6
        det = haa * hcc - hac * hac
        if abs(det) < 1e-12:
            break
        da = (hcc * ga - hac * gc) / det
        dc = (haa * gc - hac * ga) / det
        a, c = a - da, c - dc
        if abs(da) + abs(dc) < 1e-8:
            break
    return [a, c]


def tufts_windows(sub, hop_s=5.0):
    """Feature windows from one Tufts subject using the SAME causal Pipeline as the replay.
    A window is used when it lies fully inside one n-back block, starting >= LAG_S after the block start."""
    src = load_tufts(sub)
    pl = Pipeline(src)
    fs, W = src['fs'], int(round(WINDOW_S * src['fs']))
    lag, hop = int(round(LAG_S * fs)), max(1, int(round(hop_s * fs)))
    labels = src['labels']
    starts = [0] + [i for i in range(1, len(labels)) if labels[i] != labels[i - 1]]
    block_of = []
    b = -1
    for i in range(len(labels)):
        if b + 1 < len(starts) and i == starts[b + 1]:
            b += 1
        block_of.append(b)
    out = []
    for i, r in enumerate(src['rows']):
        pl.push(r, labels[i])
        bs = starts[block_of[i]]
        if i - W + 1 >= bs + lag and (i - bs - lag - W + 1) % hop == 0:
            out.append((pl.features(), labels[i], block_of[i]))
    return out


def train(lam=10.0, folds=5, seed=7, verbose=True):
    import random
    t0 = time.time()
    subs = tufts_subjects()
    if not subs:
        raise SystemExit('Tufts zip not found in ' + FNIRS_DIR)
    data = {}
    for k, s in enumerate(subs):
        data[s] = tufts_windows(s)
        if verbose and k % 10 == 0:
            print('  features: subject %d/%d' % (k + 1, len(subs)), flush=True)
    rnd = random.Random(seed)
    order = subs[:]
    rnd.shuffle(order)
    fold_of = {s: i % folds for i, s in enumerate(order)}

    def evaluate(model, rows):
        p = [apply_model(model, f) for f, _, _ in rows]
        y = [lab for _, lab, _ in rows]
        hi = [(pi >= 0.5) == (yi >= 2) for pi, yi in zip(p, y)]
        e03 = [(pi >= 0.5) == (yi == 3) for pi, yi in zip(p, y) if yi in (0, 3)]
        return sum(hi), len(hi), sum(e03), len(e03), p, y

    fold_models, tot = [], [0, 0, 0, 0]
    allp, ally = [], []
    for f in range(folds):
        tr = [w for s in subs if fold_of[s] != f for w in data[s]]
        te = [w for s in subs if fold_of[s] == f for w in data[s]]
        m = fit_ridge([w[0] for w in tr], [w[1] / 3.0 for w in tr], lam)
        a, b, c, d, p, y = evaluate(m, te)
        tot = [tot[0] + a, tot[1] + b, tot[2] + c, tot[3] + d]
        allp += p; ally += y
        m['test_subjects'] = sorted(s for s in subs if fold_of[s] == f)
        fold_models.append(m)
        if verbose:
            print('  fold %d: low/high acc %.3f  0v3 acc %.3f  (%d test windows)' % (f, a / b, c / d, b), flush=True)
    rho = _spearman(allp, ally)
    # within-subject (per-user calibration): leave-one-block-out ridge per subject
    ws = [0, 0, 0, 0]
    for s in subs:
        rows = data[s]
        blocks = sorted(set(b for _, _, b in rows))
        for bk in blocks:
            tr = [w for w in rows if w[2] != bk]
            te = [w for w in rows if w[2] == bk]
            if not te:
                continue
            m = fit_ridge([w[0] for w in tr], [w[1] / 3.0 for w in tr], lam)
            a, b, c, d, _, _ = evaluate(m, te)
            ws = [ws[0] + a, ws[1] + b, ws[2] + c, ws[3] + d]
    glob = fit_ridge([w[0] for s in subs for w in data[s]], [w[1] / 3.0 for s in subs for w in data[s]], lam)
    cv = {'scheme': '%d-fold cross-SUBJECT (test subjects never seen in training)' % folds,
          'low_vs_high_acc': round(tot[0] / tot[1], 4), 'nback0_vs_3_acc': round(tot[2] / tot[3], 4),
          'spearman_rho_level': round(rho, 4), 'chance': 0.5, 'n_windows': tot[1],
          'within_subject_lobo': {'scheme': 'per subject, leave-one-n-back-block-out (16 blocks/subject)',
                                  'low_vs_high_acc': round(ws[0] / max(1, ws[1]), 4),
                                  'nback0_vs_3_acc': round(ws[2] / max(1, ws[3]), 4)}}
    out = {'version': 1, 'trained_at': time.strftime('%Y-%m-%d %H:%M:%S'), 'dataset': 'tufts fNIRS2MW whole_data (68 subjects)',
           'pipeline': {'bandpass_hz': [0.01, 0.2], 'filter': 'causal RBJ biquads (2nd-order HP + 2nd-order LP)',
                        'scaling': 'per-session std of band-passed channel', 'window_s': WINDOW_S, 'lag_s': LAG_S, 'hop_s': 5.0,
                        'features': feature_names(), 'target': 'n-back level / 3 (ridge, lambda=%g), Platt on level>=2' % lam},
           'cv': cv, 'folds': fold_models, 'global': glob, 'secs': round(time.time() - t0, 1)}
    with open(MODEL_PATH, 'w', encoding='utf-8') as fh:
        json.dump(out, fh, indent=1)
    if verbose:
        print(json.dumps(cv, indent=1))
        print('saved', MODEL_PATH, 'in %.1f s' % (time.time() - t0))
    return out


def _spearman(a, b):
    def rank(v):
        o = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        i = 0
        while i < len(o):
            j = i
            while j + 1 < len(o) and v[o[j + 1]] == v[o[i]]:
                j += 1
            for k in range(i, j + 1):
                r[o[k]] = (i + j) / 2.0
            i = j + 1
        return r
    ra, rb = rank(a), rank(b)
    n = len(a)
    ma, mb = sum(ra) / n, sum(rb) / n
    cov = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    va = math.sqrt(sum((x - ma) ** 2 for x in ra)); vb = math.sqrt(sum((y - mb) ** 2 for y in rb))
    return cov / (va * vb) if va and vb else 0.0


_MODEL = None


def model_file():
    global _MODEL
    if _MODEL is None and os.path.isfile(MODEL_PATH):
        try:
            with open(MODEL_PATH, encoding='utf-8') as fh:
                _MODEL = json.load(fh)
        except Exception:
            _MODEL = {}
    return _MODEL or {}


def model_for(subject):
    """The cross-validation fold model whose training set did NOT include this subject (honest replay)."""
    mf = model_file()
    for m in mf.get('folds', []):
        if int(subject) in m.get('test_subjects', []):
            return m, 'fold model, subject %s unseen in training' % subject
    if mf.get('global'):
        return mf['global'], 'global model'
    return None, ''


# ------------------------------------------------------------------ real-time replay
def scenario_plan(src):
    """Demo story from real blocks: rest (0-back) -> 1 -> 2 -> 3-back (two blocks = sustained high load) -> 1 -> 0 (recovery).
    Returns [(start, end, label)] sample ranges. HOT-2000: rest/feedback trials as recorded."""
    labels = src['labels']
    starts = [0] + [i for i in range(1, len(labels)) if labels[i] != labels[i - 1]] + [len(labels)]
    blocks = [(starts[i], starts[i + 1], labels[starts[i]]) for i in range(len(starts) - 1)]
    if src['dataset'] != 'tufts':
        return blocks
    used, plan = set(), []
    for want in (0, 1, 2, 3, 3, 1, 0):
        for k, b in enumerate(blocks):
            if b[2] == want and k not in used:
                used.add(k); plan.append(b); break
    return plan or blocks


class Replay:
    def __init__(self):
        self.lock = threading.Lock()
        self.active = False
        self.cfg = {}
        self.src = None

    def select(self, dataset='tufts', subject=None, session=None, speed=1.0, mode='replay', start_s=0.0):
        if dataset in (None, '', 'off', 'sliders'):
            with self.lock:
                self.active = False
                self.cfg = {'dataset': 'off'}
            return self.status()
        if subject in (None, ''):
            subject = (tufts_subjects() or [1])[0] if dataset == 'tufts' else next(iter(hot_index()), None)
        src = load_source(dataset, subject, session)
        if '_scale' not in src:
            session_scale(src)
        model, note = model_for(src['subject']) if dataset == 'tufts' else (None, '')
        speed = max(0.1, min(60.0, float(speed or 1.0)))
        plan = scenario_plan(src) if mode == 'scenario' else [(0, len(src['rows']), None)]
        with self.lock:
            self.src, self.active = src, True
            self.cfg = {'dataset': dataset, 'subject': src['subject'], 'session': src['session'], 'speed': speed,
                        'mode': mode if mode in ('replay', 'scenario') else 'replay', 'fs': src['fs']}
            self.pl = Pipeline(src, model, note)
            self.plan = plan
            self.seg, self.pos = 0, plan[0][0]
            self.offset = [0.0] * len(src['rows'][0])
            self.prev_raw = None
            self.t_signal = 0.0                     # seconds of signal played
            self.t0 = time.time()
            self.played = 0
            self.samples = deque(maxlen=int(src['fs'] * 120))
            self.block = None
            self.derived_at = -1
            self.loops = 0
            # optional fast-forward to start_s (warms the filters and windows)
            if start_s:
                self._advance(int(float(start_s) * src['fs']))
                self.t0 = time.time() - self.played / (src['fs'] * speed)
        return self.status()

    def _next_index(self):
        """Advance through the plan; on a splice/loop shift the raw signal so it continues without a jump."""
        s, e, _ = self.plan[self.seg]
        if self.pos >= e:
            self.seg += 1
            if self.seg >= len(self.plan):
                self.seg = 0
                self.loops += 1
            self.pos = self.plan[self.seg][0]
            if self.prev_raw is not None:
                first = self.src['rows'][self.pos]
                self.offset = [pr - f for pr, f in zip(self.prev_raw, first)]
                if self.src['dataset'] == 'hot2000':     # do not offset pulse / motion channels
                    self.offset[4:] = [0.0] * (len(first) - 4)
        i = self.pos
        self.pos += 1
        return i

    def _advance(self, n):
        src, fs = self.src, self.src['fs']
        for _ in range(max(0, n)):
            i = self._next_index()
            raw = [x + o for x, o in zip(src['rows'][i], self.offset)]
            self.prev_raw = raw
            lab = src['labels'][i]
            plot = self.pl.push(raw, lab)
            self.played += 1
            t = round(self.played / fs, 3)
            smp = {'t': t, 'label': lab}
            smp.update({k: round(v, 4) for k, v in plot.items()})
            if src['dataset'] == 'tufts':
                smp['raw'] = [round(x, 4) for x in raw]
            else:
                smp['raw'] = [round(x, 4) for x in raw[:5]]
            if self.played % max(1, int(round(fs))) == 0:
                self.block = self.pl.derived()
                self.derived_at = t
            self.samples.append(smp)

    def tick(self):
        if not self.active:
            return
        fs, sp = self.src['fs'], self.cfg['speed']
        target = int((time.time() - self.t0) * fs * sp)
        n = target - self.played
        if n > fs * 600:      # nobody polled for a long time: jump ahead, keep the last 2 min of processing
            skip = n - int(fs * 120)
            self.t0 += skip / (fs * sp)
            n -= skip
        self._advance(n)

    def stream(self, since=None, max_n=None):
        with self.lock:
            if not self.active:
                return {'active': False, 'cfg': self.cfg}
            self.tick()
            since = float(since) if since not in (None, '') else -1.0
            smp = [s for s in self.samples if s['t'] > since]
            if max_n:
                smp = smp[-int(max_n):]
            return {'active': True, 'cfg': self.cfg, 't': round(self.played / self.src['fs'], 3), 'samples': smp,
                    'fnirs': self.fnirs_block(), 'loops': self.loops,
                    'segment': {'index': self.seg, 'count': len(self.plan), 'label': self.plan[self.seg][2]}}

    def fnirs_block(self):
        """Section-4 fnirs block (+ extras) from the replay, or None when the replay is off."""
        if not self.active or not self.block:
            return None
        b = dict(self.block)
        lab = self.pl.label
        out = {'load': b['load'], 'stress': b['stress'], 'asym': b['asym'], 'quality': b['quality'],
               'source': 'replay:%s/%s/%s' % (self.cfg['dataset'], self.cfg['subject'], self.cfg['session']),
               'snr_db': b.get('snr_db')}
        if self.cfg['dataset'] == 'tufts':
            out['nback_truth'] = lab
        else:
            out['task_truth'] = 'feedback' if lab == 1 else 'rest'
        for k in ('pulse_bpm', 'pulse_base', 'motion_dps', 'ssr_beta'):
            if k in b:
                out[k] = b[k]
        out['notes'] = b.get('notes')
        return out

    def status(self):
        with self.lock:
            return {'active': self.active, 'cfg': dict(self.cfg),
                    'model_cv': (model_file().get('cv') if self.cfg.get('dataset') == 'tufts' else None)}


REPLAY = Replay()


# ------------------------------------------------------------------ HTTP hook helpers (used by server.py)
def handle_get(path, query):
    """-> (obj, code) or None if the path is not ours."""
    if path == '/api/fnirs/sources':
        s = sources()
        s['model_cv'] = model_file().get('cv')
        s['status'] = REPLAY.status()
        return s, 200
    if path == '/api/fnirs/stream':
        q = urllib_parse_qs(query)
        return REPLAY.stream(q.get('since', [None])[0], q.get('max', [None])[0]), 200
    if path == '/api/fnirs/status':
        return REPLAY.status(), 200
    return None


def handle_post(path, body):
    if path == '/api/fnirs/select':
        try:
            return REPLAY.select(body.get('dataset', 'tufts'), body.get('subject'), body.get('session'),
                                 body.get('speed', 1.0), body.get('mode', 'replay'), body.get('start_s', 0.0)), 200
        except (ValueError, KeyError, OSError) as e:
            return {'error': str(e)}, 400
    return None


def urllib_parse_qs(q):
    import urllib.parse
    return urllib.parse.parse_qs(q or '')


if __name__ == '__main__':
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass
    if '--train' in sys.argv:
        train()
    elif '--demo' in sys.argv:
        print(json.dumps(REPLAY.select('tufts', 1, speed=20, mode='scenario', start_s=60), indent=1))
        for _ in range(3):
            time.sleep(1)
            r = REPLAY.stream(max_n=2)
            print(r['t'], json.dumps(r['fnirs']))
        print(json.dumps(REPLAY.select('hot2000', 'prelim/ID1', 'Day1', speed=20, start_s=60)['cfg']))
        for _ in range(3):
            time.sleep(1)
            r = REPLAY.stream(max_n=1)
            print(r['t'], json.dumps(r['fnirs']), r['samples'][-1])
    else:
        print(__doc__)
