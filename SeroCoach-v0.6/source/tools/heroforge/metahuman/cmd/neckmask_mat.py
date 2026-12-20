# mh_server command: tucks the head mesh's lower "skirt" (it runs over the collarbones and poked through the outfit's crew neck
# as a skin ribbon) inside the garment: M_skin_unified_baked is duplicated as /Game/Mentors/Materials/M_skin_unified_baked_neckmask
# with a World Position Offset of NeckPushCm (cm, negative = inward) along the vertex normal, weighted by the soft UV mask
# NeckPush (mh_neckmask.py -> neck_push.png; 0 at the neck, 1 over the skirt). Clipping the skirt instead (opacity mask) opened
# see-through gaps inside the collar. NOVA's face skin instances are re-parented to it. Re-run after every build.
# Other mentors get their own _<mid> material (deleting one still in use by another mentor's instances would crash).
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())   # MID, NAME, UNP, EXPORT, ...
mel = unreal.MaterialEditingLibrary; eal = unreal.EditorAssetLibrary
SRC = '/MetaHumanCharacter/Lookdev_UHM/Skin/Materials/M_skin_unified_baked'; DST = '/Game/Mentors/Materials/M_skin_unified_baked_neckmask' + ('' if MID == 'nova' else '_' + MID)
MASK = EXPORT + 'built/neck_push.png'
t = unreal.AssetImportTask(); t.filename = MASK; t.destination_path = '/Game/Mentors/Materials'; t.destination_name = 'T_%s_NeckPush' % CAP
t.replace_existing = True; t.automated = True; t.save = True; unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([t])
tex = unreal.load_asset('/Game/Mentors/Materials/T_%s_NeckPush' % CAP); tex.set_editor_property('srgb', False)
tex.set_editor_property('compression_settings', unreal.TextureCompressionSettings.TC_GRAYSCALE); eal.save_loaded_asset(tex)
if eal.does_asset_exist(DST):   # re-parent users back to the original first: deleting a material in use crashes the editor
    for p_ in eal.list_assets(UNP + '/Face', recursive=True):
        a_ = unreal.load_asset(p_)
        if isinstance(a_, unreal.MaterialInstanceConstant) and a_.get_base_material().get_path_name().split('.')[0] == DST:
            mel.set_material_instance_parent(a_, unreal.load_asset(SRC)); eal.save_loaded_asset(a_)
    eal.delete_asset(DST)
m = eal.duplicate_asset(SRC, DST); FRESH = m is not None
if not FRESH: print('reusing existing', DST)   # DST could not be deleted (still loaded): its WPO graph is already built
if FRESH:
    s = mel.create_material_expression(m, unreal.MaterialExpressionTextureSampleParameter2D, -900, 1200)
    s.set_editor_property('parameter_name', 'NeckPush'); s.set_editor_property('texture', tex)
    s.set_editor_property('mip_value_mode', unreal.TextureMipValueMode.TMVM_MIP_LEVEL)   # sampled in the vertex shader
    s.set_editor_property('sampler_type', unreal.MaterialSamplerType.SAMPLERTYPE_LINEAR_GRAYSCALE)
    if m.get_editor_property('use_material_attributes'):
        # attributes graph: whatever feeds the Material Attributes output -> Break -> Make (+ OpacityMask) -> output
        src = mel.get_material_property_input_node(m, unreal.MaterialProperty.MP_MATERIAL_ATTRIBUTES)
        outn = mel.get_material_property_input_node_output_name(m, unreal.MaterialProperty.MP_MATERIAL_ATTRIBUTES) if hasattr(mel, 'get_material_property_input_node_output_name') else ''
        print('attributes from', src.get_class().get_name() if src else None, repr(outn))
        br = mel.create_material_expression(m, unreal.MaterialExpressionBreakMaterialAttributes, -500, 1000)
        mk = mel.create_material_expression(m, unreal.MaterialExpressionMakeMaterialAttributes, -250, 1000)
        print('src->break', mel.connect_material_expressions(src, outn or '', br, ''))
        pins = ['BaseColor', 'Metallic', 'Specular', 'Roughness', 'Anisotropy', 'EmissiveColor', 'Opacity', 'OpacityMask', 'Normal', 'Tangent',
                'SubsurfaceColor', 'ClearCoat', 'ClearCoatRoughness', 'AmbientOcclusion', 'Refraction', 'PixelDepthOffset', 'ShadingModel', 'Displacement']
        print('pins', [(p_, mel.connect_material_expressions(br, p_, mk, p_)) for p_ in pins])
        print('custom uvs', [mel.connect_material_expressions(br, 'CustomizedUV%d' % i, mk, 'CustomizedUV%d' % i) for i in range(8)])
        vn = mel.create_material_expression(m, unreal.MaterialExpressionVertexNormalWS, -900, 1500)
        k = mel.create_material_expression(m, unreal.MaterialExpressionScalarParameter, -900, 1600)
        k.set_editor_property('parameter_name', 'NeckPushCm'); k.set_editor_property('default_value', 0.0)   # 0 since the 2026-11-17 body (no hump): the collar sits clean; -2.5 was needed on the old body
        m1 = mel.create_material_expression(m, unreal.MaterialExpressionMultiply, -700, 1300); m2 = mel.create_material_expression(m, unreal.MaterialExpressionMultiply, -550, 1400)
        ad = mel.create_material_expression(m, unreal.MaterialExpressionAdd, -400, 1300)
        print('wpo', mel.connect_material_expressions(s, 'R', m1, 'A'), mel.connect_material_expressions(k, '', m1, 'B'),
              mel.connect_material_expressions(m1, '', m2, 'A'), mel.connect_material_expressions(vn, '', m2, 'B'),
              mel.connect_material_expressions(br, 'WorldPositionOffset', ad, 'A'), mel.connect_material_expressions(m2, '', ad, 'B'),
              mel.connect_material_expressions(ad, '', mk, 'WorldPositionOffset'))
        print('make->out', mel.connect_material_property(mk, '', unreal.MaterialProperty.MP_MATERIAL_ATTRIBUTES))
    else:
        print('connect', mel.connect_material_property(s, 'R', unreal.MaterialProperty.MP_OPACITY_MASK))
    mel.recompile_material(m); eal.save_loaded_asset(m)
m = unreal.load_asset(DST)
n = 0
for p in eal.list_assets(UNP + '/Face', recursive=True):
    a = unreal.load_asset(p)
    if isinstance(a, unreal.MaterialInstanceConstant) and a.get_base_material().get_path_name().split('.')[0] in (SRC, DST):
        mel.set_material_instance_parent(a, m); mel.set_material_instance_texture_parameter_value(a, 'NeckPush', tex)
        mel.update_material_instance(a); eal.save_loaded_asset(a); n += 1; print('re-parented', a.get_name())
print('face skin instances', n)
DEFER = 60   # shader compile
