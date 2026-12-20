# Head "skirt" mask for the mentors in mh_wear.py / mh_robe.py garments: those garments run up the neck to neck_01 + 20 mm, so every
# head vertex below neck_01 + 8 mm is under cloth. In the speech clips RigLogic moves the head mesh's throat / collarbone skirt away from
# the body skeleton and it came through SAGE's shirt; cmd/neckmask_mat.py offsets the masked vertices inward (NeckPushCm).
# Blender dumps the masked triangles' UVs, system Python rasterises neck_mask.png (white = keep, black = under cloth); then mh_neckpush.py.
#   blender -b -P mh_neckmask_z.py -- <id>        then  python mh_neckmask_z.py <id> --raster ; python mh_neckpush.py <id>
import sys, json
MID = (sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else [a for a in sys.argv[1:] if not a.startswith('--')] or ['sage'])[0]
D = 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/export/%s/built/' % MID
if '--raster' in sys.argv:   # system Python
    import cv2, numpy as np
    RES = 2048; img = np.full((RES, RES), 255, np.uint8)
    for tri in json.load(open(D + 'neck_mask_tris.json')):
        cv2.fillPoly(img, [np.array([[u * RES, (1 - v) * RES] for u, v in tri], np.int32)], 0)
    cv2.imwrite(D + 'neck_mask.png', img); print('neck_mask.png: %.3f masked' % (img < 128).mean())
else:
    import bpy
    bpy.ops.wm.read_factory_settings(use_empty=True); bpy.ops.import_scene.fbx(filepath=D + 'face.fbx')
    arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
    face = max((o for o in bpy.data.objects if o.type == 'MESH'), key=lambda o: len(o.data.vertices))
    z_cut = (arm.matrix_world @ arm.data.bones['neck_01'].head_local).z + 0.008
    Z = [(face.matrix_world @ v.co).z for v in face.data.vertices]
    me = face.data; uv = me.uv_layers[0].data; me.calc_loop_triangles(); tris = []
    for t in me.loop_triangles:
        if sum(Z[i] < z_cut for i in t.vertices) >= 2: tris.append([tuple(uv[l].uv) for l in t.loops])
    json.dump(tris, open(D + 'neck_mask_tris.json', 'w')); print('[neckmask_z] %s: %d triangles below z %.3f' % (MID, len(tris), z_cut))
