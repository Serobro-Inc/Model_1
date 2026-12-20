# Natural skin colour for a MetaHuman head whose baked albedo comes out greyscale (the Cinematic build bakes T_Head_BC grey; NOVA's was
# replaced by her painted make-up, mh_paint_makeup.py). The grey map keeps all the detail (pores, wrinkles, stubble shadow) as
# luminance; this gives it the spec skin colour, plus the spec's local tones, without any make-up:
#   chroma    grey / its median skin value x the target base colour (SKIN[id]['base'])
#   temples   slightly darker; nostrils / nose wings mild redness; lips a little redder and darker; under-eye a touch cooler
# Zones come from the face's 3D geometry (posmap.npz + landmarks.json, mh_posmap.py). Writes <export>/makeup/head_bc.png, which
# cmd/dress_basic.py imports over T_Head_BC / T_Head_LOD2_BC (and mh_glb.py prefers for the app).
#   python mh_skin_paint.py <id> <grey albedo in (tga/png)>
import sys, json
import numpy as np
from PIL import Image, ImageFilter

MID, A_IN = sys.argv[1:3]
ROOT = 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/export/%s/makeup/' % MID
SKIN = {'kade': dict(base='#B88968', temples=0.92, nose_red=0.10, lips='#9C5F55', lips_a=0.35)}   # spec rev 4: medium warm tan, muted golden
S = SKIN[MID]
pm = np.load(ROOT + 'posmap.npz'); P = pm['pos']; COV = pm['cov']; LM = json.load(open(ROOT + 'landmarks.json'))
g = np.asarray(Image.open(A_IN).convert('L'), np.float32) / 255.0
H, W = g.shape
iy = (np.arange(H) * P.shape[0] // H); ix = (np.arange(W) * P.shape[1] // W)
X = P[iy][:, ix, 0]; Y = P[iy][:, ix, 1]; Z = P[iy][:, ix, 2]; C = COV[iy][:, ix]
col = lambda h: np.array([int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)], np.float32)
def soft(m, r=6): return np.asarray(Image.fromarray((np.clip(m, 0, 1) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(r)), np.float32) / 255
def near(p, s): return np.exp(-(((X - p[0]) ** 2 + (Y - p[1]) ** 2 + (Z - p[2]) ** 2) / (s * s)))

med = float(np.median(g[C])) if C.any() else float(np.median(g))
lum = g / max(med, 1e-3)                                  # 1.0 = average skin
out = np.clip(lum[..., None] * col(S['base'])[None, None, :], 0, 1)
# local tones (cm-scale gaussians around the landmarks)
tm = soft(np.maximum(near(LM['L_Temple'], 2.2), near(LM['R_Temple'], 2.2)) * C, 10)
out *= (1 - (1 - S['temples']) * tm)[..., None]
nr = soft(np.maximum.reduce([near(LM['L_Nostril'], 1.1), near(LM['R_Nostril'], 1.1), near(LM['C_NoseTip'], 0.9) * 0.6]) * C, 6)
out = out * (1 - S['nose_red'] * nr)[..., None] + (S['nose_red'] * nr)[..., None] * (out * np.array([1.12, 0.86, 0.84], np.float32))
lc = np.array(LM['L_LipCorner']); rc = np.array(LM['R_LipCorner']); mz = (LM['C_LipUpper'][2] + LM['C_LipLower'][2]) / 2
mw = (abs(lc[0]) + abs(rc[0])) / 2; mh = (LM['C_LipUpper'][2] - LM['C_LipLower'][2]) / 2
r = np.sqrt((X / (mw * 1.05)) ** 2 + ((Z - mz) / (mh * 1.15)) ** 2)
lips = soft(((r < 1.0) & (Y < LM['C_LipUpper'][1] + 2.5) & C).astype(np.float32), 4)
lt = lum[..., None] * col(S['lips'])[None, None, :]
out = out * (1 - S['lips_a'] * lips)[..., None] + (S['lips_a'] * lips)[..., None] * lt
ue = soft(np.maximum(near(LM['L_EyeMesh'], 1.3), near(LM['R_EyeMesh'], 1.3)) * (Z < LM['L_EyeMesh'][2] - 0.4) * C, 5)
out = out * (1 - 0.08 * ue)[..., None] + (0.08 * ue)[..., None] * (out * np.array([0.92, 0.94, 1.02], np.float32))
img = Image.fromarray((np.clip(out, 0, 1) * 255).astype(np.uint8))
img.save(ROOT + 'head_bc.png'); img.resize((512, 512)).save(ROOT + 'head_bc_preview.png')
print('wrote', ROOT + 'head_bc.png', 'median grey %.3f' % med, 'mean rgb', (np.asarray(img).reshape(-1, 3).mean(0)).round(1))
