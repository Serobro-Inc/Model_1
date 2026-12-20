# mh_server command: the current mentor's Epic wardrobe outfit (creator_outfit.json; built into UNP/Clothing/<NAME>_Outfits by the
# Cinematic build) -> export/<mid>/assembled_v2/Clothing/ for the app GLB (mh_glb.py):
#   outfit.fbx                       the resized, skinned outfit mesh (LOD0, every garment as a material slot)
#   tex/<slot>_<param>.tga           normalmap (folds, DirectX green), AO, Masks (colour zones R/G/B) of each slot's material
#   outfit_mats.json                 {slot: {"colors": {param: "#RRGGBB"}, "tex": {param: file}}}
import os, json
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())
OUT = EXPORT + 'assembled_v2/Clothing/'; os.makedirs(OUT + 'tex', exist_ok=True)
mel = unreal.MaterialEditingLibrary


def exp(o, path, opt=None, exporter=None):
    t = unreal.AssetExportTask(); t.object = o; t.filename = path; t.automated = True; t.prompt = False; t.replace_identical = True
    if opt: t.options = opt
    if exporter: t.exporter = exporter
    return unreal.Exporter.run_asset_export_task(t)


def hx(c):
    return '#%02X%02X%02X' % tuple(int(round(max(0, min(1, (v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055))) * 255)) for v in (c.r, c.g, c.b))


if not os.path.exists(EXPORT + 'creator_outfit.json'):
    print('no creator outfit for', MID)
else:
    import glob as _g
    for f in _g.glob(OUT + 'outfit*.fbx'): os.remove(f)   # a garment no longer worn must not stay in the app model
    # one skeletal mesh per wardrobe item: <NAME>_Outfits, <NAME>_Outfits_2, _3 ... (KADE's hoodie + cargo pants were left out)
    names = [n for n in ['%s_Outfits' % NAME] + ['%s_Outfits_%d' % (NAME, k) for k in range(2, 9)]
             if unreal.EditorAssetLibrary.does_asset_exist(UNP + '/Clothing/' + n)]
    mats = {}
    for k, nm in enumerate(names):
        sk = unreal.load_asset(UNP + '/Clothing/' + nm)
        opt = unreal.FbxExportOption(); opt.level_of_detail = False; opt.export_morph_targets = False; opt.collision = False
        print('outfit%s.fbx' % ('' if k == 0 else '_%d' % (k + 1)), exp(sk, OUT + 'outfit%s.fbx' % ('' if k == 0 else '_%d' % (k + 1)), opt, unreal.SkeletalMeshExporterFBX()))
        for sm in sk.materials:
            mi, slot = sm.material_interface, str(sm.material_slot_name)
            if not mi or slot in mats: continue
            d = {'mi': mi.get_name(), 'colors': {}, 'tex': {}}
            if isinstance(mi, unreal.MaterialInstance):
                for p in ('diffuse_color_1', 'diffuse_color_2', 'B_diffuse_color_1', 'C_color'):
                    try: d['colors'][p] = hx(mel.get_material_instance_vector_parameter_value(mi, p))
                    except Exception: pass
                for p in ('normalmap', 'AO', 'Masks'):
                    try: tx = mel.get_material_instance_texture_parameter_value(mi, p)
                    except Exception: tx = None
                    if tx:
                        f = 'tex/%s_%s.tga' % (slot, p)
                        if exp(tx, OUT + f): d['tex'][p] = f
            mats[slot] = d
    json.dump(mats, open(OUT + 'outfit_mats.json', 'w'), indent=1)
    print('meshes', names, 'slots', {k: (v['mi'], sorted(v['tex'])) for k, v in mats.items()})
