# Face position map for texture-space make-up painting: rasterises the head mesh's UV triangles into a 1024 x 1024 map of 3D surface
# positions (cm, MetaHuman space) + a coverage mask, and records facial landmarks (eye centres, eye corners, lip corners, mouth
# centre, nose tip, chin, brow line) from the face joints. Output: <export>/makeup/posmap.npz + landmarks.json.
#   blender -b -P mh_posmap.py -- <id>
import bpy, sys, os, json
import numpy as np

MID = (sys.argv[sys.argv.index('--') + 1:] or ['nova'])[0] if '--' in sys.argv else 'nova'
ROOT = 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/export/%s/' % MID
OUT = ROOT + 'makeup/'; os.makedirs(OUT, exist_ok=True)
R = 1024
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.fbx(filepath=ROOT + os.environ.get('SERO_GEOM', 'v3') + '/SKM_MH_%s_FaceMesh.fbx' % MID.capitalize())
arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
face = max((o for o in bpy.data.objects if o.type == 'MESH'), key=lambda o: len(o.data.vertices))
me = face.data; uv = me.uv_layers[0].data
used = sorted({p.material_index for p in me.polygons}); print('materials used', used, [me.materials[i].name for i in used])
skin_idx = max(used, key=lambda i: sum(1 for p in me.polygons if p.material_index == i))   # the skin is the largest section
M = face.matrix_world
P = np.array([M @ v.co for v in me.vertices]) * 100.0 if face.matrix_world.to_scale()[0] < 0.1 else np.array([M @ v.co for v in me.vertices])
pos = np.zeros((R, R, 3), np.float32); cov = np.zeros((R, R), bool)
me.calc_loop_triangles()
for t in me.loop_triangles:
    if me.polygons[t.polygon_index].material_index != skin_idx: continue
    uvs = np.array([uv[l].uv for l in t.loops]); xs = uvs[:, 0] * R; ys = (1 - uvs[:, 1]) * R
    x0, x1 = int(max(0, np.floor(xs.min()))), int(min(R - 1, np.ceil(xs.max()))); y0, y1 = int(max(0, np.floor(ys.min()))), int(min(R - 1, np.ceil(ys.max())))
    if x1 < x0 or y1 < y0: continue
    gx, gy = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
    d = (ys[1] - ys[2]) * (xs[0] - xs[2]) + (xs[2] - xs[1]) * (ys[0] - ys[2])
    if abs(d) < 1e-12: continue
    a = ((ys[1] - ys[2]) * (gx - xs[2]) + (xs[2] - xs[1]) * (gy - ys[2])) / d
    b = ((ys[2] - ys[0]) * (gx - xs[2]) + (xs[0] - xs[2]) * (gy - ys[2])) / d
    c = 1 - a - b; inside = (a >= -0.01) & (b >= -0.01) & (c >= -0.01)
    if not inside.any(): continue
    V = P[list(t.vertices)]
    pp = a[..., None] * V[0] + b[..., None] * V[1] + c[..., None] * V[2]
    yy, xx = np.nonzero(inside); pos[y0 + yy, x0 + xx] = pp[yy, xx]; cov[y0 + yy, x0 + xx] = True
print('coverage', cov.mean())
scale = 100.0 if face.matrix_world.to_scale()[0] < 0.1 else 1.0
J = lambda n: (list(np.array(arm.matrix_world @ arm.data.bones[n].head_local) * scale) if n in arm.data.bones else None)
names = [b.name for b in arm.data.bones if b.name.startswith('FACIAL_')]
want = {k: [n for n in names if all(w in n for w in k.split('|'))] for k in
        ['L_Eye', 'R_Eye', 'L_EyelidUpperA', 'R_EyelidUpperA', 'L_EyelidLowerA', 'R_EyelidLowerA', 'L_LipCorner', 'R_LipCorner',
         'C_LipUpper', 'C_LipLower', 'C_NoseTip', 'L_Nostril', 'R_Nostril', 'C_Jaw', 'C_Chin', 'L_Cheek', 'R_Cheek', 'L_Brow', 'R_Brow', 'C_Forehead',
         'L_Temple', 'R_Temple', 'L_EyeCornerInner', 'R_EyeCornerInner', 'L_EyeCornerOuter', 'R_EyeCornerOuter', 'C_Nose']}
lm = {k: J(v[0]) for k, v in want.items() if v}
# true eye centres from the eyeball sections of the mesh (materials 3 / 4): the eye joints sit lower than the visible eye
for side, mi in (('L_EyeMesh', 3), ('R_EyeMesh', 4)):
    vs = {v for p in me.polygons if p.material_index == mi for v in p.vertices}
    if vs: q = P[list(vs)]; lm[side] = [float(q[:, 0].mean()), float(q[:, 1].min()), float(q[:, 2].mean())]
lm['_bone_names_sample'] = [n for n in names if any(w in n for w in ('Eye', 'Lip', 'Brow', 'Nose', 'Cheek', 'Chin', 'Jaw', 'Temple'))][:400]
np.savez_compressed(OUT + 'posmap.npz', pos=pos, cov=cov)
json.dump(lm, open(OUT + 'landmarks.json', 'w'), indent=1)
print('landmarks', {k: v for k, v in lm.items() if not k.startswith('_')})
