"""3D everyday objects for the mentors to hold and use: picture (SDXL-Lightning) -> background removed (rembg) -> 3D mesh with
vertex colours (TripoSR, MIT) -> decimated, real-world size, centred -> deps/objects/<id>.glb + deps/objects/catalog.json

    python make_objects.py                 # every object in CATALOG that is not built yet
    python make_objects.py watermelon cup  # just these (rebuilds)
    python make_objects.py --new "rubber duck" 0.12 one   # an object that is not in the catalogue (name, size m, grip)

Grips: one = held in one hand, two = held with both hands in front, hug = carried against the chest, wear = on the body."""
import json, os, re, sys, time
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'sim'))
sys.path.insert(0, os.path.join(PKG, 'models', 'obj3d', 'TripoSR'))
os.environ.setdefault('SERO_IMAGE_IDLE_S', '100000')   # keep the picture model loaded for the whole batch
OUT = os.path.join(PKG, 'deps', 'avatars', 'objects')    # served by the simulator at /deps/avatars/objects/

# id: (picture description, longest size in metres, grip)
CATALOG = {
    'watermelon': ('a whole uncut round striped green watermelon', 0.32, 'hug'),
    'apple': ('a red apple', 0.08, 'one'),
    'banana': ('a ripe yellow banana', 0.19, 'one'),
    'cup': ('a white ceramic coffee cup', 0.1, 'one'),
    'water_bottle': ('a reusable steel water bottle', 0.25, 'one'),
    'smartphone': ('a modern black smartphone', 0.15, 'one'),
    'book': ('a closed hardcover book with a blue cover', 0.24, 'one'),
    'umbrella': ('a closed folded black umbrella standing upright with a curved wooden handle', 0.85, 'one'),
    'basketball': ('an orange basketball', 0.24, 'two'),
    'football': ('a black and white soccer ball', 0.22, 'two'),
    'tennis_racket': ('a tennis racket', 0.68, 'one'),
    'guitar': ('an acoustic guitar', 1.0, 'two'),
    'backpack': ('a grey backpack', 0.45, 'one'),
    'shopping_bag': ('a brown paper shopping bag with handles', 0.35, 'one'),
    'flowers': ('a bouquet of flowers', 0.4, 'one'),
    'pizza_box': ('a closed pizza box', 0.35, 'two'),
    'dumbbell': ('a black dumbbell', 0.3, 'one'),
    'yoga_mat': ('a rolled purple yoga mat', 0.6, 'hug'),
    'laptop': ('a closed silver laptop', 0.33, 'two'),
    'teddy_bear': ('a brown teddy bear', 0.35, 'hug'),
}
PROMPT = ('{}, one single whole object, centred, entire object in frame, isolated on a pure white background, no shadow, no reflection, '
          'no other objects, product photography, soft studio light, photorealistic, high detail')


def log(*a):
    print(time.strftime('%H:%M:%S'), *a, flush=True)


class Maker:
    def __init__(self):
        import torch, rembg, imagegen
        from tsr.system import TSR
        self.torch = torch; self.ig = imagegen
        self.rembg = rembg.new_session('isnet-general-use')   # IS-Net / DIS, Apache-2.0 (rembg's default BRIA model is non-commercial)
        t = time.time()
        self.tsr = TSR.from_pretrained('stabilityai/TripoSR', config_name='config.yaml', weight_name='model.ckpt')
        self.tsr.renderer.set_chunk_size(8192); self.tsr.to('cuda'); log('TripoSR loaded %.0fs' % (time.time() - t))

    def picture(self, desc, seed):
        pipe = self.ig._load(); self.ig._last_use = time.time()   # keeps the idle unloader away
        g = self.torch.Generator('cuda').manual_seed(seed)
        return pipe(prompt=PROMPT.format(desc), num_inference_steps=self.ig.STEPS, guidance_scale=0, width=1024, height=1024, generator=g).images[0]

    def cutout(self, img):
        """Background removed (RGBA) + a quality score: one clean blob, not cut off by the frame, no ghosts / reflections."""
        from tsr.utils import remove_background
        from scipy import ndimage
        rgba = remove_background(img, self.rembg); a = np.asarray(rgba)[:, :, 3]
        solid = a > 128; area = solid.sum()
        if area < 0.02 * a.size:
            return rgba, 0.0
        lab, n = ndimage.label(solid); sizes = np.bincount(lab.ravel())[1:]; one = sizes.max() / sizes.sum()
        ys, xs = np.nonzero(solid); edge = ys.min() <= 2 or xs.min() <= 2 or ys.max() >= a.shape[0] - 3 or xs.max() >= a.shape[1] - 3
        ghost = ((a > 25) & (a < 200)).sum() / max(area, 1)
        return rgba, float(one ** 2 * (0.5 if edge else 1.0) * max(0.0, 1 - 2 * ghost) * min(1.0, area / (0.08 * a.size)))

    def mesh(self, rgba):
        from tsr.utils import resize_foreground
        from PIL import Image
        im = resize_foreground(rgba, 0.85)
        a = np.asarray(im).astype(np.float32) / 255.0
        a = a[:, :, :3] * a[:, :, 3:4] + (1 - a[:, :, 3:4]) * 0.5
        im = Image.fromarray((a * 255).astype(np.uint8))
        with self.torch.no_grad():
            codes = self.tsr([im], device='cuda')
        return self.tsr.extract_mesh(codes, True, resolution=256)[0], im

    def build(self, oid, desc, size, grip, tries=4):
        import trimesh, fast_simplification
        t = time.time(); os.makedirs(OUT, exist_ok=True)
        best = None
        for k in range(tries):   # a few pictures, keep the cleanest cut-out
            rgba, score = self.cutout(self.picture(desc, 11 + 97 * k))
            if best is None or score > best[1]:
                best = (rgba, score)
            if score > 0.9:
                break
        m, im = self.mesh(best[0])
        im.save(os.path.join(OUT, oid + '_input.png'))
        parts = m.split(only_watertight=False)   # drop floating fragments
        if len(parts) > 1:
            big = max(len(p.faces) for p in parts); m = trimesh.util.concatenate([p for p in parts if len(p.faces) >= 0.03 * big])
        V = np.asarray(m.vertices, np.float32); Fc = np.asarray(m.faces); C = np.asarray(m.visual.vertex_colors)
        if len(Fc) > 6000:   # decimate, then carry each kept vertex's colour from the nearest original vertex
            from scipy.spatial import cKDTree
            V2, F2 = fast_simplification.simplify(V, Fc, target_reduction=1 - 6000 / len(Fc))
            _, ix = cKDTree(V).query(V2); C = C[ix]; V, Fc = V2, F2
        V = V @ np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], np.float32).T   # TripoSR is z-up -> y-up (glTF)
        lo, hi = V.min(0), V.max(0); V = (V - (lo + hi) / 2) * (size / float((hi - lo).max()))
        lin = (np.clip(C[:, :3] / 255.0, 0, 1) ** 2.2 * 255).round().astype(np.uint8)   # glTF vertex colours are linear, TripoSR's are sRGB
        C = np.column_stack([lin, np.full(len(lin), 255, np.uint8)])
        out = trimesh.Trimesh(V, Fc, vertex_colors=C, process=True)
        p = os.path.join(OUT, oid + '.glb'); out.export(p)
        cat = load_catalog(); cat[oid] = {'file': oid + '.glb', 'name': desc, 'size': size, 'grip': grip, 'dims': [round(float(x), 3) for x in (V.max(0) - V.min(0))],
                                         'faces': int(len(Fc)), 'quality': round(best[1], 2), 'source': 'SDXL-Lightning + TripoSR (generated)'}
        save_catalog(cat); log(oid, '%d faces, %.0f KB, %.0fs' % (len(Fc), os.path.getsize(p) / 1024, time.time() - t))


def load_catalog():
    p = os.path.join(OUT, 'catalog.json')
    return json.load(open(p, encoding='utf-8')) if os.path.exists(p) else {}


def save_catalog(c):
    json.dump(c, open(os.path.join(OUT, 'catalog.json'), 'w', encoding='utf-8'), indent=1)


if __name__ == '__main__':
    import traceback, warnings
    warnings.filterwarnings('ignore'); os.environ.setdefault('HF_HUB_DISABLE_SYMLINKS_WARNING', '1'); os.environ.setdefault('HF_HUB_DISABLE_PROGRESS_BARS', '1')
    a = sys.argv[1:]
    try:
        mk = Maker()
    except Exception:
        traceback.print_exc(); sys.exit(1)
    if a[:1] == ['--new']:
        name = a[1]; mk.build(re.sub(r'\W+', '_', name.lower()).strip('_'), 'a ' + name, float(a[2]), a[3] if len(a) > 3 else 'one')
    else:
        have = load_catalog(); ids = a or [k for k in CATALOG if k not in have]
        for oid in ids:
            try:
                mk.build(oid, *CATALOG[oid])
            except Exception as e:
                log('FAILED', oid, e); traceback.print_exc()
