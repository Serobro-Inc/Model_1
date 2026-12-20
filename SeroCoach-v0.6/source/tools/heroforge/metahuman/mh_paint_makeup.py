# Texture-space full-glam make-up for a MetaHuman mentor (heavy bridal glam for fair / light skin), painted onto the baked head
# albedo + SRMF (specular / roughness) maps. Zones come from the face's 3D geometry: posmap.npz (texture pixel -> 3D point, from
# mh_posmap.py) + landmarks.json. Layers (bottom -> top): foundation evening, under-eye + jaw baking, cool-taupe contour (cheek
# hollows, temples, nose sides), honey bronzer, dusty-rose blush (apples -> hairline), transition shade, espresso / charcoal-plum
# outer-V + crease, cut-crease base, champagne-gold lid metallic + microglitter, pearl inner corner, smoked lower lashline, brow
# pomade gradient, mauve over-line, rosy-nude lip base, pale-pink ombre centre, pearl highlight on peaks; gloss / shimmer go into
# the roughness + specular maps.
#   python mh_paint_makeup.py <id> <albedo in> <srmf in> <albedo out> <srmf out>
import sys, json, os
import numpy as np
from PIL import Image, ImageFilter

MID, A_IN, S_IN, A_OUT, S_OUT = sys.argv[1:6]
ROOT = 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/export/%s/makeup/' % MID
pm = np.load(ROOT + 'posmap.npz'); P = pm['pos']; COV = pm['cov']; LM = json.load(open(ROOT + 'landmarks.json'))
alb = np.asarray(Image.open(A_IN).convert('RGB'), np.float32) / 255.0
H, W = alb.shape[:2]
srm = np.asarray(Image.open(S_IN).convert('RGBA').resize((W, H), Image.BILINEAR), np.float32) / 255.0   # SRMF can be a different size
print('albedo', alb.shape, 'srmf', srm.shape)

# ---- coordinates at texture resolution (upsample the 1024 position map, nearest)
iy = (np.arange(H) * P.shape[0] // H); ix = (np.arange(W) * P.shape[1] // W)
X = P[iy][:, ix, 0]; Y = P[iy][:, ix, 1]; Z = P[iy][:, ix, 2]; C = COV[iy][:, ix]
AX = np.abs(X); front = C & (Y < -4.0)
E = np.array(LM.get('L_EyeMesh') or LM['L_Eye']); EZ = E[2]; EX = abs(E[0]); EY = E[1]
print('eye centre', E, 'joint', LM['L_Eye'])
LC = np.array(LM['L_LipCorner']); MZ = (LM['L_LipCorner'][2] + LM['R_LipCorner'][2]) / 2; MW = (abs(LM['L_LipCorner'][0]) + abs(LM['R_LipCorner'][0])) / 2
ZU = LM['C_LipUpper'][2]; ZL = LM['C_LipLower'][2]
dx = AX - EX; dz = Z - EZ          # around the eye: dx > 0 = outward (temple side)


def g(v, c, s): return np.exp(-((v - c) / s) ** 2)                      # gaussian falloff
def band(v, a, b, soft): return np.clip((v - a) / soft + 0.5, 0, 1) * np.clip((b - v) / soft + 0.5, 0, 1)
def soft(m, r=3):   # r in 'mm-ish' units: ~6 px per unit at 2048 (the face spans ~1200 px of a 2048 map, ~60 px / cm)
    return np.asarray(Image.fromarray((np.clip(m, 0, 1) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(r * 6.0 * W / 2048)), np.float32) / 255.0
def col(h): return np.array([int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)], np.float32)


out = alb.copy(); rough = srm[..., 1].copy(); spec = srm[..., 0].copy()


def over(mask, c, a=1.0):   # normal blend
    global out; m = (np.clip(mask, 0, 1) * a)[..., None]; out = out * (1 - m) + col(c) * m
def mult(mask, c, a=1.0):   # multiply (shadows, contour)
    global out; m = (np.clip(mask, 0, 1) * a)[..., None]; out = out * (1 - m) + out * col(c) * m
def screen(mask, c, a=1.0):   # screen (highlights, shimmer)
    global out; m = (np.clip(mask, 0, 1) * a)[..., None]; out = out * (1 - m) + (1 - (1 - out) * (1 - col(c))) * m
def finish(mask, r=None, s=None):   # gloss / shimmer: lower roughness, raise specular
    global rough, spec; m = np.clip(mask, 0, 1)
    if r is not None: rough = rough * (1 - m) + r * m
    if s is not None: spec = spec * (1 - m) + s * m


eye_open = (np.abs(dx) < 1.45) & (np.abs(dz) < 0.45)          # never paint into the eye opening
NE = front & ~eye_open
# eye-socket frame
sock = NE & (band(dx, -1.9, 2.4, 0.4) > 0.5)

# 1. foundation evening: pull the face toward its own median skin tone (blank canvas), lighter on the T-zone
face_area = front & (Z > MZ - 4.5) & (Z < EZ + 4.0) & (AX < 7.5)
med = np.median(out[face_area], axis=0)
fnd = soft(face_area.astype(np.float32), 18) * 0.25
out = out * (1 - fnd[..., None]) + (0.5 * out + 0.5 * med) * fnd[..., None]
finish(fnd, r=0.62)   # matte locking

# 2. baking: bright under-eye triangles + jaw edge
bake = NE * band(dz, -2.6, -0.55, 0.5) * band(dx, -1.4, 1.6, 0.6) * (1 - np.clip((-dz - 0.55) / 2.4, 0, 1) * np.clip((np.abs(dx - 0.1)) / 1.8, 0, 1))
over(soft(bake, 6), '#F4E2D4', 0.0)
jaw = front & (band(Z, MZ - 5.0, MZ - 3.6, 0.5) > 0.5) & (AX > 2.5) & (AX < 6.0)
over(soft(jaw.astype(np.float32), 8), '#F3E2D6', 0.0)

# 3. contour (cool ash taupe): cheek hollow line from ear toward mouth corner, temples, nose sides
zc = np.interp(AX, [EX - 0.2, EX + 3.6], [MZ + 2.7, MZ + 4.6])   # hollow line rises toward the ear
hollow = front & (AX > EX + 0.1) & (AX < EX + 4.2) & (np.abs(Z - zc) < 0.45)
temple = C & (Y < -1.0) & (AX > EX + 2.4) & (Z > EZ + 0.6) & (Z < EZ + 3.8)
nose = front & (AX > 0.75) & (AX < 1.25) & (Z > LM['C_NoseTip'][2] + 0.6) & (Z < EZ + 0.6)
ctr = np.maximum.reduce([soft(hollow.astype(np.float32), 9), soft(temple.astype(np.float32), 14) * 0.8, soft(nose.astype(np.float32), 5) * 0.7])
mult(ctr, '#9C8276', 0.28)
# 4. bronzer: warm honey over the contour, wider and softer
mult(soft(ctr, 18), '#C48A5C', 0.15)

# 5. blush: saturated dusty rose on the apples, swept up toward the hairline
apple = front & (AX > EX - 0.8) & (AX < EX + 2.6) & (Z > MZ + 2.4) & (Z < EZ - 1.6)
sweep = np.clip(1 - np.abs((Z - (MZ + 3.2)) - 0.55 * (AX - (EX - 0.6))) / 1.3, 0, 1) * apple
over(soft(sweep, 14), '#D98A86', 0.24)

# 6. eyes: transition (dusty mauve / warm taupe) high on the orbital bone
trans = sock & (band(dz, 0.7, 2.1, 0.5) > 0.5)
mult(soft(trans.astype(np.float32), 7), '#B08A80', 0.32)
# crease carving + outer V (espresso / charcoal-plum)
crease = NE & (np.abs(dz - (0.95 - 0.12 * dx)) < 0.33) & (dx > -1.2) & (dx < 1.9)
outerv = NE & (dx > 0.5) & (dx < 2.1) & (dz > -0.35) & (dz < 1.35 - 0.25 * (dx - 0.5))
mult(np.maximum(soft(crease.astype(np.float32), 4), soft(outerv.astype(np.float32), 4) * 1.0), '#4A3128', 0.45)
mult(soft(outerv.astype(np.float32), 3), '#2A1E2C', 0.12)          # charcoal-plum deepening in the V
# cut-crease base: bright ivory across the inner two-thirds of the lid
lid = NE & (dz > 0.42) & (dz < 0.88 - 0.12 * dx) & (dx > -1.5) & (dx < 0.7)
over(soft(lid.astype(np.float32), 2), '#F2E6D8', 0.0)   # (ivory cut-crease base off: read chalky white)
# lid metallic: champagne gold pressed on the lid, microglitter at the centre
screen(soft(lid.astype(np.float32), 2), '#D9A98A', 0.3)   # champagne-rose lid
finish(soft(lid.astype(np.float32), 2), r=0.18, s=0.9)
rng = np.random.default_rng(7); glit = (rng.random((H, W)) > 0.985) * soft((lid & (np.abs(dx + 0.3) < 0.6)).astype(np.float32), 2)
screen(glit, '#FFF6E6', 0.2); finish(glit, r=0.05, s=1.0)
# inner tear-duct highlight
inner = NE & (dx > -2.0) & (dx < -1.25) & (np.abs(dz) < 0.45)
screen(soft(inner.astype(np.float32), 3), '#FFF3DC', 0.2); finish(soft(inner.astype(np.float32), 3), r=0.15, s=0.9)
# smoked lower lashline (heavier at the outer half)
lower = NE & (dz < -0.38) & (dz > -0.95) & (dx > -1.1) & (dx < 1.9)
mult(soft(lower.astype(np.float32), 2) * np.clip(0.6 + 0.35 * dx, 0.45, 1.0), '#36231D', 0.35)
# winged liner: thin along the upper lash line, thickening outward, flicked up past the outer corner (cat-eye)
top_ = 0.42 * np.clip(1 - (dx / 1.6) ** 2, 0, 1)                       # upper lid edge above the eye centre
liner = NE & (dx > -1.3) & (dx < 1.5) & (dz > top_ - 0.02) & (dz < top_ + 0.05 + 0.05 * np.clip(dx / 1.5, 0, 1))
wing = NE & (dx > 1.35) & (dx < 2.25) & (np.abs(dz - (0.05 + 0.5 * (dx - 1.35))) < 0.09 * np.clip((2.25 - dx) / 0.9, 0.15, 1))
mult(soft((liner | wing).astype(np.float32), 0.6), '#1A1312', 0.92)

# 7. brows: pomade gradient (pale hair-like at the front, dark defined at the arch / tail)
zb = EZ + 1.95 + 0.25 * np.clip(1 - np.abs(dx - 0.6) / 1.8, 0, 1)
brow = C & (Y < -5) & (np.abs(Z - zb) < 0.32) & (dx > -1.9) & (dx < 2.2)
mult(soft(brow.astype(np.float32), 2) * np.clip(0.35 + 0.35 * (dx + 1.9), 0.3, 1.0), '#5E4836', 0.35)

# 8. lips: mauve over-line, rosy-nude base, pale-pink ombre centre, gloss
ul = np.clip((Z - MZ) / max(0.72 * (ZU - MZ), 0.3), 0, None); ll = np.clip((MZ - Z) / max(0.62 * (MZ - ZL), 0.3), 0, None)
r = np.sqrt((AX / (MW * 0.98)) ** 2 + np.where(Z > MZ, ul, ll) ** 2)
lips = front & (r < 1.0) & (Y < LM['C_LipUpper'][1] + 2.2)
line = front & (r > 0.93) & (r < 1.1) & (Y < LM['C_LipUpper'][1] + 2.5)
over(soft(lips.astype(np.float32), 2), '#B86B6E', 0.55)                 # rosy-nude base (matte / satin)
finish(soft(lips.astype(np.float32), 2), r=0.45)
mult(soft(line.astype(np.float32), 1.5), '#9A5A60', 0.3)                  # deep mauve over-line just outside the border
ombre = lips & (AX < MW * 0.42) & (np.abs(Z - MZ) > 0.35) & (np.abs(Z - MZ) < 1.25)
over(soft(ombre.astype(np.float32), 5), '#E8A9A6', 0.2)                 # pale pastel pink centre
finish(soft(ombre.astype(np.float32), 5), r=0.12, s=0.85)               # pink-pearl gloss on the light zones

# 9. highlight (pearl / champagne): cheekbone tops, nose bridge + tip, cupid's bow
cheekhi = front & (AX > EX - 0.2) & (AX < EX + 2.4) & (np.abs(Z - (EZ - 1.6 + 0.25 * (AX - EX))) < 0.38)
bridge = front & (AX < 0.32) & (Z > LM['C_NoseTip'][2] - 0.3) & (Z < EZ + 0.4)
cupid = front & (AX < 0.7) & (Z > ZU - 0.1) & (Z < ZU + 0.45)
hl = np.maximum.reduce([soft(cheekhi.astype(np.float32), 5), soft(bridge.astype(np.float32), 3) * 0.8, soft(cupid.astype(np.float32), 2) * 0.7])
screen(hl, '#F6E7CF', 0.2); finish(hl, r=0.2, s=0.8)

out = np.clip(out, 0, 1)
Image.fromarray((out * 255).astype(np.uint8)).save(A_OUT)
s2 = srm.copy(); s2[..., 0] = np.clip(spec, 0, 1); s2[..., 1] = np.clip(rough, 0, 1)
Image.fromarray((s2 * 255).astype(np.uint8), 'RGBA').resize(Image.open(S_IN).size, Image.BILINEAR).save(S_OUT)
print('wrote', A_OUT, S_OUT)
