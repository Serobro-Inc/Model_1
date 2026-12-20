# The classic FBX import leaves the sportswear's material slots empty (renders default white): builds one fabric master material
# (Color / Roughness / Sheen parameters) and an instance per slot in the Blender colours (mh_clothes.py C), assigns and saves.
# Run in the open editor (py console). Log Saved/mh_outfit_mats_<id>.log.
import os, time, traceback
import unreal
MID = os.environ.get('SERO_MENTOR', 'nova'); name = 'MH_' + MID.capitalize()
DST = '/Game/Mentors/Unpacked/%s/Clothing/Materials' % name
LOG = os.path.join(unreal.Paths.project_saved_dir(), 'mh_outfit_mats_%s.log' % MID)
# slot: (sRGB hex, roughness, sheen)   - mh_clothes.py: knit 0.8, sock 0.85 + sheen, plain materials their own roughness
SLOTS = {'Top': ('626F67', 0.8, 0.25), 'TopBand': ('4F5A53', 0.8, 0.25), 'Shorts': ('49C9C5', 0.75, 0.3), 'ShortsPanel': ('287E80', 0.75, 0.3),
         'Waistband': ('3FB3AF', 0.75, 0.3), 'Sock': ('C9CCCC', 0.85, 0.4), 'ShoeUpper': ('E8E9E3', 0.75, 0.2), 'ShoeRubber': ('DCDDD6', 0.5, 0.0),
         'HeelTab': ('287E80', 0.45, 0.0), 'Sole': ('F2F2EE', 0.6, 0.0), 'Lace': ('F4F4F0', 0.7, 0.2), 'Accent': ('3FB3AF', 0.4, 0.0),
         # mh_shoes.py trainers
         'Eyestay': ('B9BEB9', 0.6, 0.1), 'Collar': ('287E80', 0.8, 0.3), 'Tongue': ('E8E9E3', 0.8, 0.2), 'Outsole': ('5E6361', 0.85, 0.0),
         'Eyelet': ('8E9494', 0.35, 0.0),
         # mh_robe.py (KADE) + boots (mh_shoes.py SERO_SHOE_STYLE=boot)
         'Robe': ('62695F', 0.85, 0.25), 'RobeFacing': ('303735', 0.8, 0.2), 'Tunic': ('303735', 0.8, 0.2), 'Trousers': ('303735', 0.85, 0.2),
         'Belt': ('3A3F3A', 0.8, 0.1), 'Brass': ('A88C52', 0.45, 0.0), 'Boot': ('2B2522', 0.55, 0.05), 'BootSole': ('1C1A19', 0.8, 0.0)}

_cf = 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/export/%s/clothes/%s_slot_colors.json' % (MID, MID)   # mh_shoes.py / mh_wear.py palette
if os.path.exists(_cf):
    import json as _json
    for k, (hx, r) in _json.load(open(_cf)).items(): SLOTS[k] = (hx, r, SLOTS.get(k, (None, None, 0.1))[2])


def log(m):
    with open(LOG, 'a', encoding='utf-8') as f: f.write(time.strftime('%H:%M:%S ') + str(m) + '\n')


def lin(h):
    c = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    return unreal.LinearColor(*[(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4) for v in c], 1.0)


try:
    at = unreal.AssetToolsHelpers.get_asset_tools(); mel = unreal.MaterialEditingLibrary; eal = unreal.EditorAssetLibrary
    mpath = DST + '/M_Fabric'
    if eal.does_asset_exist(mpath): master = unreal.load_asset(mpath)
    else:
        master = at.create_asset('M_Fabric', DST, unreal.Material, unreal.MaterialFactoryNew())
        col = mel.create_material_expression(master, unreal.MaterialExpressionVectorParameter, -500, -100); col.set_editor_property('parameter_name', 'Color')
        rough = mel.create_material_expression(master, unreal.MaterialExpressionScalarParameter, -500, 100); rough.set_editor_property('parameter_name', 'Roughness'); rough.set_editor_property('default_value', 0.8)
        spec = mel.create_material_expression(master, unreal.MaterialExpressionConstant, -500, 200); spec.set_editor_property('r', 0.35)
        # soft fabric sheen: a little Fresnel brightening at grazing angles, scaled by Sheen
        sheen = mel.create_material_expression(master, unreal.MaterialExpressionScalarParameter, -700, 0); sheen.set_editor_property('parameter_name', 'Sheen')
        fres = mel.create_material_expression(master, unreal.MaterialExpressionFresnel, -700, -200)
        mul = mel.create_material_expression(master, unreal.MaterialExpressionMultiply, -350, -150)
        add = mel.create_material_expression(master, unreal.MaterialExpressionAdd, -200, -100)
        mel.connect_material_expressions(fres, '', mul, 'A'); mel.connect_material_expressions(sheen, '', mul, 'B')
        mel.connect_material_expressions(col, '', add, 'A'); mel.connect_material_expressions(mul, '', add, 'B')
        mel.connect_material_property(add, '', unreal.MaterialProperty.MP_BASE_COLOR)
        mel.connect_material_property(rough, '', unreal.MaterialProperty.MP_ROUGHNESS)
        mel.connect_material_property(spec, '', unreal.MaterialProperty.MP_SPECULAR)
        mel.recompile_material(master); eal.save_loaded_asset(master)
    sk = unreal.load_asset('/Game/Mentors/Unpacked/%s/Clothing/SKM_%s_Sportswear' % (name, name))
    mats = sk.materials
    for m in mats:
        slot = __import__('re').sub(r'_\d{3}$', '', str(m.material_slot_name)); hexc, r, sh = SLOTS.get(slot, ('C0C0C0', 0.8, 0.0))
        ipath = '%s/MI_%s' % (DST, slot)
        mi = unreal.load_asset(ipath) if eal.does_asset_exist(ipath) else at.create_asset('MI_' + slot, DST, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
        mel.set_material_instance_parent(mi, master)
        mel.set_material_instance_vector_parameter_value(mi, 'Color', lin(hexc))
        mel.set_material_instance_scalar_parameter_value(mi, 'Roughness', r)
        mel.set_material_instance_scalar_parameter_value(mi, 'Sheen', sh * 0.15)
        mel.update_material_instance(mi); eal.save_loaded_asset(mi)
        m.material_interface = mi; log('slot %s -> %s' % (slot, hexc))
    sk.set_editor_property('materials', mats); eal.save_loaded_asset(sk)
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    for a in unreal.get_editor_subsystem(unreal.EditorActorSubsystem).get_all_level_actors():
        if a.get_actor_label() == MID.upper() + '_Sportswear': a.skeletal_mesh_component.set_skeletal_mesh_asset(sk)
    unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).save_current_level()
except Exception:
    log('FAILED ' + traceback.format_exc())
log('==== done')
