# Head "skirt" mask: the MetaHuman head mesh runs down over the collarbones, and the outfit pipeline fits the garment to the body
# only, so the head's lower edge pokes through a crew neck as a skin ribbon. This finds the garment's neckline (the boundary loop
# of the outfit around the neck), marks head vertices more than MARGIN below it (by angle around the neck) and rasterises those
# triangles into a UV mask (white = keep, black = clip) for the masked face skin material (cmd/neckmask_mat.py).
#   blender -b -P mh_neckmask.py -- [id]       in: <export>/<id>/built/{face,outfit}.fbx  out: <export>/<id>/built/neck_mask.png
import bpy, bmesh, sys, math
from mathutils import Vector
MID = sys.argv[sys.argv.index('--') + 1] if '--' in sys.argv and len(sys.argv) > sys.argv.index('--') + 1 else 'nova'
D = 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/export/%s/built/' % MID
MARGIN = 0.006; RES = 2048; NB = 72
bpy.ops.wm.read_factory_settings(use_empty=True)
def imp(n):
    before = set(bpy.data.objects); bpy.ops.import_scene.fbx(filepath=D + n + '.fbx')
    ms = [o for o in set(bpy.data.objects) - before if o.type == 'MESH']
    return max(ms, key=lambda o: len(o.data.vertices))
face, outfit = imp('face'), imp('outfit')
def world(o): return [o.matrix_world @ v.co for v in o.data.vertices]
FV, OV = world(face), world(outfit)
# neck axis: head vertices' centroid at its lower part
zs = sorted(v.z for v in FV); ztop = zs[-1]; zlow = zs[0]
print('face z %.3f..%.3f' % (zlow, ztop))
bm = bmesh.new(); bm.from_mesh(outfit.data); bm.verts.ensure_lookup_table()
bnd = [e for e in bm.edges if e.is_boundary]
pts = [(outfit.matrix_world @ v.co) for e in bnd for v in e.verts]
# neckline = boundary points near the head's lower region (within the head's xy extent and above the armpits)
cx = sum(v.x for v in FV) / len(FV); cy = sum(v.y for v in FV) / len(FV)
near = [p for p in pts if math.hypot(p.x - cx, p.y - cy) < 0.14 and p.z > zlow - 0.06]
print('outfit boundary pts', len(pts), 'neckline pts', len(near))
nx = sum(p.x for p in near) / len(near); ny = sum(p.y for p in near) / len(near)
col = [None] * NB
for p in near:
    b = int((math.atan2(p.y - ny, p.x - nx) + math.pi) / (2 * math.pi) * NB) % NB
    col[b] = p.z if col[b] is None else max(col[b], p.z)   # the collar's top edge (its band folds inward below it)
for _ in range(NB):   # fill empty bins from neighbours
    for b in range(NB):
        if col[b] is None: col[b] = col[(b - 1) % NB] if col[(b - 1) % NB] is not None else col[(b + 1) % NB]
print('neckline z by angle: %.3f .. %.3f' % (min(col), max(col)))
def ang_bin(v): return int((math.atan2(v.y - ny, v.x - nx) + math.pi) / (2 * math.pi) * NB) % NB
# the neck's own radius per angle, just above the collar; the skirt is whatever spreads out beyond it below the collar
ctop = max(col); rneck = [0.0] * NB
for v in FV:
    if ctop + 0.004 < v.z < ctop + 0.03:
        b = ang_bin(v); rneck[b] = max(rneck[b], math.hypot(v.x - nx, v.y - ny))
for b in range(NB):
    if rneck[b] == 0.0: rneck[b] = max(rneck)
print('neck radius %.3f .. %.3f' % (min(rneck), max(rneck)))
hide = [(v.z < col[ang_bin(v)] - MARGIN) or (v.z < ctop + 0.004 and math.hypot(v.x - nx, v.y - ny) > rneck[ang_bin(v)] + 0.006) for v in FV]
print('head verts hidden %d / %d' % (sum(hide), len(hide)))
# check: head vertices outside the garment surface (the visible ribbon) should all be hidden
from mathutils.bvhtree import BVHTree
dg = bpy.context.evaluated_depsgraph_get(); tree = BVHTree.FromObject(outfit, dg)
out = []
for i, v in enumerate(FV):
    if v.z > max(col) + 0.01: continue
    loc, nrm, _, dist = tree.find_nearest(outfit.matrix_world.inverted() @ v)
    if loc is None or dist > 0.04: continue
    if (outfit.matrix_world.inverted() @ v - loc).dot(nrm) > 0.0005: out.append(i)
print('head verts outside the garment: %d, of them hidden %d' % (len(out), sum(hide[i] for i in out)))
# rasterise hidden triangles in UV space
me = face.data; uv = me.uv_layers[0].data
img = bytearray(b'\xff' * RES * RES)
me.calc_loop_triangles()
for t in me.loop_triangles:
    if sum(hide[i] for i in t.vertices) < 2: continue
    P = [uv[l].uv for l in t.loops]; xs = [p.x * RES for p in P]; ys = [(1 - p.y) * RES for p in P]
    x0, x1 = max(0, int(min(xs)) - 1), min(RES - 1, int(max(xs)) + 1); y0, y1 = max(0, int(min(ys)) - 1), min(RES - 1, int(max(ys)) + 1)
    (ax, ay), (bx, by), (cx_, cy_) = zip(xs, ys)
    den = (by - cy_) * (ax - cx_) + (cx_ - bx) * (ay - cy_)
    if abs(den) < 1e-12: continue
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            px, py = x + 0.5, y + 0.5
            w0 = ((by - cy_) * (px - cx_) + (cx_ - bx) * (py - cy_)) / den; w1 = ((cy_ - ay) * (px - cx_) + (ax - cx_) * (py - cy_)) / den
            if w0 >= -0.02 and w1 >= -0.02 and 1 - w0 - w1 >= -0.02: img[y * RES + x] = 0
im = bpy.data.images.new('neck_mask', RES, RES, alpha=False)
px = [0.0] * (RES * RES * 4)
for y in range(RES):
    row = (RES - 1 - y) * RES   # Blender images are bottom-up
    for x in range(RES):
        v = img[y * RES + x] / 255.0; k = (row + x) * 4; px[k] = px[k + 1] = px[k + 2] = v; px[k + 3] = 1.0
im.pixels = px; im.filepath_raw = D + 'neck_mask.png'; im.file_format = 'PNG'; im.save()
print('wrote', D + 'neck_mask.png', 'black %.2f%%' % (100 * img.count(0) / len(img)))
# smooth the clip edge (no triangle jaggies) and grow it a little, in system Python: python mh_neckmask.py --smooth
