# Body position map for texture-space detail painting (underwear removal, veins): rasterises the body mesh's UV triangles into a
# 4096 x 4096 map of 3D surface positions (metres, Z up) + coverage, and dumps the vertices with their dominant bone and the joint
# positions. Output: <export>/bodytex/body_posmap.npz + joints.json.
#   blender -b -P mh_body_posmap.py -- <id>
import bpy, sys, os, json
import numpy as np

MID = (sys.argv[sys.argv.index('--') + 1:] or ['nova'])[0] if '--' in sys.argv else 'nova'
ROOT = 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/export/%s/' % MID
OUT = ROOT + 'bodytex/'; os.makedirs(OUT, exist_ok=True)
R = 4096
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.fbx(filepath=ROOT + os.environ.get('SERO_GEOM', 'v3') + '/SKM_MH_%s_BodyMesh.fbx' % MID.capitalize())
arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
for o in [o for o in bpy.data.objects if o.type == 'MESH' and '_LOD' in o.name and not o.name.split('_LOD')[-1].startswith('0')]: bpy.data.objects.remove(o)
body = max((o for o in bpy.data.objects if o.type == 'MESH'), key=lambda o: len(o.data.vertices))
me = body.data; uv = me.uv_layers[0].data; M = body.matrix_world
P = np.array([M @ v.co for v in me.vertices], np.float32)
print('verts', len(P), 'z range %.3f..%.3f' % (P[:, 2].min(), P[:, 2].max()))
pos = np.zeros((R, R, 3), np.float32); cov = np.zeros((R, R), bool)
me.calc_loop_triangles()
for t in me.loop_triangles:
    uvs = np.array([uv[l].uv for l in t.loops]); xs = (uvs[:, 0] - 1.0) * R; ys = (1 - uvs[:, 1]) * R   # body UVs live in tile 1002 (u 1..2)
    x0, x1 = int(max(0, np.floor(xs.min()))), int(min(R - 1, np.ceil(xs.max()))); y0, y1 = int(max(0, np.floor(ys.min()))), int(min(R - 1, np.ceil(ys.max())))
    if x1 < x0 or y1 < y0: continue
    d = (ys[1] - ys[2]) * (xs[0] - xs[2]) + (xs[2] - xs[1]) * (ys[0] - ys[2])
    if abs(d) < 1e-12: continue
    gx, gy = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
    a = ((ys[1] - ys[2]) * (gx - xs[2]) + (xs[2] - xs[1]) * (gy - ys[2])) / d
    b = ((ys[2] - ys[0]) * (gx - xs[2]) + (xs[0] - xs[2]) * (gy - ys[2])) / d
    c = 1 - a - b; inside = (a >= -0.02) & (b >= -0.02) & (c >= -0.02)
    if not inside.any(): continue
    V = P[list(t.vertices)]
    pp = a[..., None] * V[0] + b[..., None] * V[1] + c[..., None] * V[2]
    yy, xx = np.nonzero(inside); pos[y0 + yy, x0 + xx] = pp[yy, xx]; cov[y0 + yy, x0 + xx] = True
print('coverage', cov.mean())
gname = {g.index: g.name for g in body.vertex_groups}
dom = [gname[max(v.groups, key=lambda g: g.weight).group] if v.groups else '' for v in me.vertices]
joints = {b.name: list(arm.matrix_world @ b.head_local) for b in arm.data.bones}
np.savez_compressed(OUT + 'body_posmap.npz', pos=pos.astype(np.float16), cov=cov, verts=P, dom=np.array(dom))
json.dump(joints, open(OUT + 'joints.json', 'w'))
print('done')
