# mh_server command (after lookinit): imports <id>_headwear.fbx (mh_wear.py: headband / spectacles, rigid on the body skeleton's head) as
# SKM_<Name>_Headwear with the MI_<slot> fabric instances, and puts it on the look stage attached to BP and leader-posed to the FACE
# component: the clips' face animation turns the head mesh away from the body's head bone, and pieces on the body's head floated off it
import os
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())
os.environ['SERO_MENTOR'] = MID
_H = 'C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/'
F = EXPORT + 'clothes/%s_headwear.fbx' % MID; SKM = UNP + '/Clothing/SKM_%s_Headwear' % NAME
eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem); eal = unreal.EditorAssetLibrary
for a in eas.get_all_level_actors():
    if a.get_actor_label() == UP + '_Headwear': eas.destroy_actor(a)
if not os.path.exists(F):
    print('no headwear for', MID)
else:
    for cv in ('Interchange.FeatureFlags.Import.FBX 0', 'Interchange.FeatureFlags.Import.FBX.ToLevel 0'):
        unreal.SystemLibrary.execute_console_command(None, cv)
    body_sk = unreal.load_asset('%s/Body/SKM_%s_BodyMesh' % (UNP, NAME))
    t = unreal.AssetImportTask(); t.filename = F; t.destination_path = UNP + '/Clothing'; t.destination_name = 'SKM_%s_Headwear' % NAME
    t.replace_existing = True; t.automated = True; t.save = True
    o = unreal.FbxImportUI(); o.import_mesh = True; o.import_as_skeletal = True; o.import_animations = False; o.import_materials = False
    o.import_textures = False; o.skeleton = body_sk.skeleton; o.mesh_type_to_import = unreal.FBXImportType.FBXIT_SKELETAL_MESH
    o.skeletal_mesh_import_data.set_editor_property('import_morph_targets', False)
    o.skeletal_mesh_import_data.set_editor_property('update_skeleton_reference_pose', False)
    t.options = o; unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([t])
    sk = unreal.load_asset(SKM)
    # fabric instances for its slots (mh_outfit_mats.py on this asset), then slot by slot (the bulk set does not stick on a fresh import)
    _src = open(_H + 'mh_outfit_mats.py', encoding='utf-8').read().replace("SKM_%s_Sportswear' % (name, name)", "SKM_%s_Headwear' % (name, name)") \
        .replace("MID.upper() + '_Sportswear'", "MID.upper() + '_Headwear'")
    exec(_src, {'__name__': 'mats'})
    # brass frames: a real metal (the fabric master rendered them as flat yellow cloth); lenses: thin clear glass with reflections
    def _metal_glass():
        at = unreal.AssetToolsHelpers.get_asset_tools(); mel = unreal.MaterialEditingLibrary; D = '/Game/Mentors/Materials'
        out = {}
        if not eal.does_asset_exist(D + '/M_Brass'):
            m = at.create_asset('M_Brass', D, unreal.Material, unreal.MaterialFactoryNew())
            c = mel.create_material_expression(m, unreal.MaterialExpressionConstant3Vector, -400, 0); c.set_editor_property('constant', unreal.LinearColor(0.62, 0.44, 0.18, 1))
            mt = mel.create_material_expression(m, unreal.MaterialExpressionConstant, -400, 150); mt.set_editor_property('r', 1.0)
            ro = mel.create_material_expression(m, unreal.MaterialExpressionConstant, -400, 250); ro.set_editor_property('r', 0.24)
            mel.connect_material_property(c, '', unreal.MaterialProperty.MP_BASE_COLOR); mel.connect_material_property(mt, '', unreal.MaterialProperty.MP_METALLIC)
            mel.connect_material_property(ro, '', unreal.MaterialProperty.MP_ROUGHNESS); mel.recompile_material(m); eal.save_loaded_asset(m)
        if not eal.does_asset_exist(D + '/M_LensGlass'):
            m = at.create_asset('M_LensGlass', D, unreal.Material, unreal.MaterialFactoryNew())
            m.set_editor_property('blend_mode', unreal.BlendMode.BLEND_TRANSLUCENT); m.set_editor_property('two_sided', True)
            m.set_editor_property('translucency_lighting_mode', unreal.TranslucencyLightingMode.TLM_SURFACE_PER_PIXEL_LIGHTING)
            c = mel.create_material_expression(m, unreal.MaterialExpressionConstant3Vector, -400, 0); c.set_editor_property('constant', unreal.LinearColor(0.9, 0.93, 0.95, 1))
            op = mel.create_material_expression(m, unreal.MaterialExpressionConstant, -400, 150); op.set_editor_property('r', 0.08)
            ro = mel.create_material_expression(m, unreal.MaterialExpressionConstant, -400, 250); ro.set_editor_property('r', 0.03)
            sp = mel.create_material_expression(m, unreal.MaterialExpressionConstant, -400, 350); sp.set_editor_property('r', 1.0)
            mel.connect_material_property(c, '', unreal.MaterialProperty.MP_BASE_COLOR); mel.connect_material_property(op, '', unreal.MaterialProperty.MP_OPACITY)
            mel.connect_material_property(ro, '', unreal.MaterialProperty.MP_ROUGHNESS); mel.connect_material_property(sp, '', unreal.MaterialProperty.MP_SPECULAR)
            mel.recompile_material(m); eal.save_loaded_asset(m)
        if not eal.does_asset_exist(D + '/M_HardHat'):   # glossy yellow ABS plastic
            m = at.create_asset('M_HardHat', D, unreal.Material, unreal.MaterialFactoryNew())
            c = mel.create_material_expression(m, unreal.MaterialExpressionConstant3Vector, -400, 0); c.set_editor_property('constant', unreal.LinearColor(0.85, 0.55, 0.01, 1))
            ro = mel.create_material_expression(m, unreal.MaterialExpressionConstant, -400, 150); ro.set_editor_property('r', 0.32)
            mel.connect_material_property(c, '', unreal.MaterialProperty.MP_BASE_COLOR); mel.connect_material_property(ro, '', unreal.MaterialProperty.MP_ROUGHNESS)
            mel.recompile_material(m); eal.save_loaded_asset(m)
        return {'Frame': unreal.load_asset(D + '/M_Brass'), 'Lens': unreal.load_asset(D + '/M_LensGlass'), 'Helmet': unreal.load_asset(D + '/M_HardHat')}
    SPECIAL = _metal_glass()
    # fresh SkeletalMaterial structs, one per distinct slot (editing the imported ones left slots empty; re-imports duplicated them)
    _seen = []
    for m in sk.materials:
        n = str(m.get_editor_property('material_slot_name')).split('_ncl')[0]
        if n not in _seen: _seen.append(n)
    mats = [unreal.SkeletalMaterial(material_interface=SPECIAL.get(n) or unreal.load_asset('%s/Clothing/Materials/MI_%s' % (UNP, n)), material_slot_name=n) for n in _seen]
    # the mesh's sections must point at these slots: map each section by its original slot name
    _old = [str(m.get_editor_property('material_slot_name')).split('_ncl')[0] for m in sk.materials]
    if len(_old) != len(_seen):
        mats = [unreal.SkeletalMaterial(material_interface=SPECIAL.get(n) or unreal.load_asset('%s/Clothing/Materials/MI_%s' % (UNP, n)), material_slot_name=n) for n in _old]
    sk.modify(); sk.set_editor_property('materials', mats); print('headwear asset saved', eal.save_loaded_asset(sk, False))
    HW = eas.spawn_actor_from_class(unreal.SkeletalMeshActor, unreal.Vector(0, 0, 0), unreal.Rotator(0, 0, 0))
    HW.skeletal_mesh_component.set_skeletal_mesh_asset(sk); HW.set_actor_label(UP + '_Headwear')
    for i, m in enumerate(mats): HW.skeletal_mesh_component.set_material(i, m.get_editor_property('material_interface'))
    HW.attach_to_actor(BP, '', unreal.AttachmentRule.SNAP_TO_TARGET, unreal.AttachmentRule.SNAP_TO_TARGET, unreal.AttachmentRule.SNAP_TO_TARGET, False)
    fc = next((c for c in BP.get_components_by_class(unreal.SkeletalMeshComponent) if c.does_socket_exist('FACIAL_C_FacialRoot')), None)
    # rigid pieces ride on the FACE component's head bone: attach to its 'head' socket, offset by the inverse of the head's rest
    # transform (the mesh is modelled around the rest pose). Leader pose did not follow the single-node face animation: SAGE's
    # spectacles hung in the air when he turned his head in the clips.
    attached = False
    if fc:
        try:
            smc = HW.skeletal_mesh_component
            # the head bone's rest transform in THIS mesh's component space (the shared skeleton asset's reference pose has the default
            # body's proportions: 17 cm off on SAGE)
            head_ref = smc.get_socket_transform('head', unreal.RelativeTransformSpace.RTS_COMPONENT)
            smc.attach_to_component(fc, 'head', unreal.AttachmentRule.SNAP_TO_TARGET, unreal.AttachmentRule.SNAP_TO_TARGET,
                                    unreal.AttachmentRule.SNAP_TO_TARGET, False)
            smc.set_relative_transform(head_ref.inverse(), False, True)
            # check: the headwear's own head bone (rest pose) must land on the face's head socket
            got = smc.get_socket_transform('head', unreal.RelativeTransformSpace.RTS_WORLD).translation
            want = fc.get_socket_transform('head', unreal.RelativeTransformSpace.RTS_WORLD).translation
            err = (got - want).length()
            print('headwear head-socket attach, error %.2f cm' % err)
            attached = err < 1.0
        except Exception as ex:
            print('socket attach failed:', ex)
        if not attached:                                    # fall back to the old binding
            HW.attach_to_actor(BP, '', unreal.AttachmentRule.SNAP_TO_TARGET, unreal.AttachmentRule.SNAP_TO_TARGET, unreal.AttachmentRule.SNAP_TO_TARGET, False)
            HW.skeletal_mesh_component.set_leader_pose_component(fc)
    unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).save_current_level()
    print('headwear on', fc.get_name() if fc else None, [str(m.get_editor_property('material_slot_name')) for m in mats])
# the outfit-only redo (mh_prod.sh SKIP_ANIM=1) skips face_combine: give the speech animations the idle's neck correctives here too
exec(open(_H + 'cmd/neck_from_idle.py', encoding='utf-8').read(), globals())
