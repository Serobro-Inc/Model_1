# mh_server command: puts the current mentor's ORIGINAL face back (export/<mid>/built/face.fbx from 2026-11-18, before the body
# redo) while keeping today's neck so it still meets the body: above the chin the old face exactly, below it the current neck,
# blended over 4 cm. The face state is fitted to that hybrid (fit_state_to_target_vertices) and committed. Run after init.py.
import os, json
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())
mh = unreal.get_editor_subsystem(unreal.MetaHumanCharacterEditorSubsystem); eal = unreal.EditorAssetLibrary
CH = unreal.load_asset('%s.%s' % (CHAR_PATH, NAME)); print('edit', mh.is_object_added_for_editing(CH) or mh.try_add_object_to_edit(CH))
SRC = EXPORT + 'built/face_nov18.fbx'
D = '/Game/Mentors/Restore'; nm = 'SKM_%s_Face18' % CAP
if not eal.does_asset_exist(D + '/' + nm):
    ui = unreal.FbxImportUI(); ui.import_mesh = True; ui.import_as_skeletal = True; ui.import_materials = False; ui.import_textures = False; ui.import_animations = False
    ui.mesh_type_to_import = unreal.FBXImportType.FBXIT_SKELETAL_MESH
    sd = ui.skeletal_mesh_import_data; sd.set_editor_property('import_morph_targets', False)
    t = unreal.AssetImportTask(); t.filename = SRC; t.destination_path = D; t.destination_name = nm; t.automated = True; t.replace_existing = True; t.save = True; t.options = ui
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([t]); print('imported', t.imported_object_paths)
old = mh.get_mesh_data_for_conforming(unreal.load_asset(D + '/' + nm))
cur = mh.get_mesh_data_for_conforming(unreal.load_asset(UNP + '/Face/SKM_%s_FaceMesh' % NAME))
O = [(v.x, v.y, v.z) for v in old[0]]; Cc = [(v.x, v.y, v.z) for v in cur[0]]
print('verts old', len(O), 'cur', len(Cc), 'tris', len(old[1]) // 3, len(cur[1]) // 3)
if len(O) != len(Cc):   # same triangles, different seam splits: map each current vertex to the old vertex at the same triangle corner
    mp = {}
    for a, b in zip(cur[1], old[1]): mp.setdefault(a, b)
    O = [O[mp[i]] for i in range(len(Cc))]; print('mapped via triangles', len(mp))
# vertical axis: the larger-range one of y/z (FBX import may swap)
import statistics as st
rng = [max(p[i] for p in Cc) - min(p[i] for p in Cc) for i in range(3)]; up = 2 if rng[2] >= rng[1] else 1
L = [(p.x, p.y, p.z) for p in mh.get_face_landmarks(CH)]
chin = min(p[up] for p in L)          # lowest face landmark (chin) in the same space as the current mesh? check below
zc = [p[up] for p in Cc]; print('up axis', up, 'mesh z range', min(zc), max(zc), 'landmark chin', chin)
top = max(zc); lo = min(zc); chin_z = lo + (top - lo) * 0.40 if not (lo < chin < top) else chin
hi_w = chin_z; lo_w = chin_z - 4.0
w = [min(1.0, max(0.0, (c[up] - lo_w) / (hi_w - lo_w))) for c in Cc]          # 1 = old face, 0 = current neck
sel = [i for i, x in enumerate(w) if x >= 1.0]
off = [st.mean(Cc[i][k] - O[i][k] for i in sel) for k in range(3)]; print('old->current offset', [round(x, 2) for x in off])
H = [tuple(wi * (o[k] + off[k]) + (1 - wi) * c[k] for k in range(3)) for wi, o, c in zip(w, O, Cc)]
dev = [sum((h[k] - c[k]) ** 2 for k in range(3)) ** 0.5 for h, c in zip(H, Cc)]
print('face change vs current: max %.2f mean %.3f cm' % (max(dev), st.mean(dev)))
json.dump({'hybrid': H}, open(EXPORT + 'built/face_hybrid.json', 'w'))
p = unreal.MetaHumanCharacterFitToVerticesParams(); p.set_editor_property('head_vertices', [unreal.Vector(*h) for h in H])
print('options', p.get_editor_property('options'))
json.dump(list(mh.get_face_model_coefficients(CH)), open(EXPORT + 'built/face_coeffs_before_restore.json', 'w'))   # undo: set_face_model_coefficients
try: mh.remove_face_rig(CH)
except Exception as e: print('rig', e)
print('fit', mh.fit_state_to_target_vertices(CH, p))
mh.commit_face_state(CH); print('save', eal.save_loaded_asset(CH)); print('FACE RESTORE DONE')
