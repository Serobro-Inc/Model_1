"""Builds synthetic 'eye camera' frames from a public-domain frontal portrait (tests/assets/face_conrad.jpg):
the iris discs are moved inside the eye opening (gaze left/right/up/down) or the eye opening is painted over with
lid skin (closed). Output: PNG frames + a .y4m (4:2:0) clip for Chrome --use-file-for-fake-video-capture.

  python make_eye_frames.py OUTDIR      -> OUTDIR/frame_<dx>_<dy>.png, closed.png, eyes.y4m, frames.json
"""
import json, math, os, sys
from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, 'assets', 'face_conrad.jpg')
CROP = (150, 150, 790, 630)                    # 640 x 480 around the face
IRIS = [((389.7, 419.2), 11.5), ((508.3, 416.3), 11.0)]   # measured iris centres / radii in the source photo
SCLERA = (206, 196, 190)


def is_skin(p):
    return p[0] > p[2] + 35 and p[0] > 110


def render(dx, dy, closed=False):
    im = Image.open(SRC).convert('RGB')
    src = im.copy()
    sp, dp = src.load(), im.load()
    for (cx, cy), r in IRIS:
        R = int(r + 3)
        box = range(int(cx) - R - 12, int(cx) + R + 13), range(int(cy) - R - 6, int(cy) + R + 7)
        # 1) erase the old iris -> sclera colour (only where the pixel belongs to the eye opening)
        for x in box[0]:
            for y in box[1]:
                if (x - cx) ** 2 + (y - cy) ** 2 <= (r + 1.5) ** 2 and not is_skin(sp[x, y]):
                    n = ((x * 7 + y * 13) % 9) - 4
                    dp[x, y] = (SCLERA[0] + n, SCLERA[1] + n, SCLERA[2] + n)
        # 2) paste the iris at the new position, clipped to the eye opening
        ncx, ncy = cx + dx, cy + dy
        for x in box[0]:
            for y in box[1]:
                if (x - ncx) ** 2 + (y - ncy) ** 2 <= (r + 0.5) ** 2:
                    sx, sy = int(round(x - dx)), int(round(y - dy))
                    if not is_skin(sp[x, y]) and not is_skin(sp[sx, sy]):
                        dp[x, y] = sp[sx, sy]
        if closed:
            # paint the eye opening with lid skin sampled just above the upper lid, plus a lash line
            ss = [sp[int(cx) + k, int(cy) + 26] for k in range(-10, 11)]
            skin = tuple(sum(c[i] for c in ss) // len(ss) for i in range(3))
            for x in range(int(cx) - 34, int(cx) + 35):
                for y in range(int(cy) - 16, int(cy) + 14):
                    p = sp[x, y]
                    if not is_skin(p) or (abs(x - cx) < 30 and abs(y - cy) < 10):
                        n = ((x * 5 + y * 11) % 7) - 3
                        dp[x, y] = (skin[0] + n, skin[1] + n, skin[2] + n)
            d = ImageDraw.Draw(im)
            d.arc((cx - 32, cy - 14, cx + 32, cy + 10), 20, 160, fill=(70, 50, 45), width=2)
    out = im.crop(CROP)
    return out.filter(ImageFilter.GaussianBlur(0.6))


def y4m(frames, path, fps=10):
    W, H = frames[0].size
    with open(path, 'wb') as fh:
        fh.write(('YUV4MPEG2 W%d H%d F%d:1 Ip A1:1 C420jpeg\n' % (W, H, fps)).encode())
        for f in frames:
            y, u, v = f.convert('YCbCr').split()
            fh.write(b'FRAME\n')
            fh.write(y.tobytes())
            fh.write(u.resize((W // 2, H // 2), Image.BILINEAR).tobytes())
            fh.write(v.resize((W // 2, H // 2), Image.BILINEAR).tobytes())


def main(out):
    os.makedirs(out, exist_ok=True)
    meta = {'frames': {}, 'crop': CROP}
    # 5 x 5 gaze grid: dx (iris shift in px, + = image right) x dy (+ = down)
    for dx in (-6, -3, 0, 3, 6):
        for dy in (-3, -1.5, 0, 1.5, 3):
            name = 'frame_%g_%g.png' % (dx, dy)
            render(dx, dy).save(os.path.join(out, name))
            meta['frames']['%g,%g' % (dx, dy)] = name
    render(0, 0, closed=True).save(os.path.join(out, 'closed.png'))
    meta['frames']['closed'] = 'closed.png'
    # fake webcam clip: centre 2 s, left 2 s, right 2 s, closed 0.6 s  (10 fps, loops in Chrome)
    seq = [(0, 0, False)] * 20 + [(-6, 0, False)] * 20 + [(6, 0, False)] * 20 + [(0, 0, True)] * 6
    cache = {}
    frames = []
    for dx, dy, cl in seq:
        k = (dx, dy, cl)
        if k not in cache:
            cache[k] = render(dx, dy, cl)
        frames.append(cache[k])
    y4m(frames, os.path.join(out, 'eyes.y4m'))
    meta['y4m'] = os.path.join(out, 'eyes.y4m')
    meta['y4m_sequence'] = 'centre 2 s, iris -6 px (image left) 2 s, +6 px (image right) 2 s, closed 0.6 s @10 fps, looping'
    with open(os.path.join(out, 'frames.json'), 'w') as fh:
        json.dump(meta, fh, indent=1)
    print(json.dumps(meta, indent=1))


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.environ.get('TEMP', '.'), 'sero_eyeframes'))
