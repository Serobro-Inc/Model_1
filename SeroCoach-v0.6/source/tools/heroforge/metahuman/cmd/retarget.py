# mh_server command: mocap FBX (mh_bvh_fbx.py) -> NOVA's MetaHuman body, with Unreal's IK retargeter, all auto-configured:
# import each <export>/<mid>/mocap/<pick>.fbx (skeletal mesh + animation, own skeleton), one auto-generated IK rig per source
# skeleton family (CMU / Bandai) and one for NOVA's body, a retargeter with fuzzy chain mapping and auto-aligned retarget pose,
# then IKRetargetBatchOperation -> /Game/Mentors/Motion/<Cap>/AS_<Cap>_<pick>. Saved/retarget.json: ["squats", ...]
import json, os
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())   # MID, NAME, UNP, EXPORT, ...
SV = unreal.Paths.project_saved_dir(); picks = json.load(open(os.path.join(SV, 'retarget.json')))
MOC = EXPORT + 'mocap/'; DST = '/Game/Mentors/Motion'
eal = unreal.EditorAssetLibrary; at = unreal.AssetToolsHelpers.get_asset_tools()
for cv in ('Interchange.FeatureFlags.Import.FBX 0',): unreal.SystemLibrary.execute_console_command(None, cv)
body = unreal.load_asset(UNP + '/Body/SKM_%s_BodyMesh' % NAME)


def ik_rig(name, mesh):
    path = '%s/Rigs/%s' % (DST, name)
    if eal.does_asset_exist(path): return unreal.load_asset(path)
    rig = at.create_asset(name, DST + '/Rigs', unreal.IKRigDefinition, unreal.IKRigDefinitionFactory())
    c = unreal.IKRigController.get_controller(rig); c.set_skeletal_mesh(mesh)
    print(name, 'auto retarget def', c.apply_auto_generated_retarget_definition(), 'auto fbik', c.apply_auto_fbik())
    eal.save_loaded_asset(rig); return rig


tgt_rig = ik_rig('IK_%s_Body' % CAP, body)
for nm in picks:
    for p_ in eal.list_assets(DST + '/Src/' + nm, recursive=False): eal.delete_asset(p_)   # fresh import (a re-import skips the take)
    t = unreal.AssetImportTask(); t.filename = MOC + nm + '.fbx'; t.destination_path = DST + '/Src/' + nm; t.destination_name = 'SK_' + nm
    t.replace_existing = True; t.automated = True; t.save = True
    o = unreal.FbxImportUI(); o.import_mesh = True; o.import_as_skeletal = True; o.import_animations = True; o.import_materials = False; o.import_textures = False
    o.mesh_type_to_import = unreal.FBXImportType.FBXIT_SKELETAL_MESH; o.create_physics_asset = False
    o.anim_sequence_import_data.set_editor_property('import_bone_tracks', True)
    for k, v in (('snap_to_closest_frame_boundary', True), ('use_default_sample_rate', False), ('custom_sample_rate', 30)):   # 120 fps BVH lengths are not frame-aligned
        o.anim_sequence_import_data.set_editor_property(k, v)
    t.options = o; at.import_asset_tasks([t])
    objs = [unreal.load_asset(p) for p in eal.list_assets(DST + '/Src/' + nm, recursive=False)]
    sk = next((a for a in objs if isinstance(a, unreal.SkeletalMesh)), None); an = next((a for a in objs if isinstance(a, unreal.AnimSequence)), None)
    if sk and not an:   # the mesh import skipped the take: import the animation alone onto the new skeleton
        t = unreal.AssetImportTask(); t.filename = MOC + nm + '.fbx'; t.destination_path = DST + '/Src/' + nm; t.destination_name = 'A_' + nm
        t.replace_existing = True; t.automated = True; t.save = True
        o = unreal.FbxImportUI(); o.import_mesh = False; o.import_animations = True; o.import_materials = False; o.import_textures = False
        o.mesh_type_to_import = unreal.FBXImportType.FBXIT_ANIMATION; o.skeleton = sk.skeleton
        o.anim_sequence_import_data.set_editor_property('animation_length', unreal.FBXAnimationLengthImportType.FBXALIT_EXPORTED_TIME)
        for k, v in (('snap_to_closest_frame_boundary', True), ('use_default_sample_rate', False), ('custom_sample_rate', 30)):
            o.anim_sequence_import_data.set_editor_property(k, v)
        t.options = o; at.import_asset_tasks([t]); print('anim import ->', t.imported_object_paths)
        an = next((a for a in (unreal.load_asset(p) for p in t.imported_object_paths) if isinstance(a, unreal.AnimSequence)), None)
        print('anim', an.get_class().get_name() if an else None)
    if not sk or not an: print(nm, 'import failed', [a.get_name() for a in objs if a]); continue
    fam = 'Bandai' if sk.skeleton and any('joint_' in str(b) for b in unreal.AnimPoseExtensions.get_bone_names(unreal.AnimPoseExtensions.get_reference_pose(sk.skeleton))[:3]) else 'CMU'
    src_rig = ik_rig('IK_Src_' + nm, sk)
    rtg_name = 'RTG_%s_to_%s' % (nm, CAP); rp = '%s/Rigs/%s' % (DST, rtg_name)
    rtg = unreal.load_asset(rp) if eal.does_asset_exist(rp) else at.create_asset(rtg_name, DST + '/Rigs', unreal.IKRetargeter, unreal.IKRetargetFactory())
    rc = unreal.IKRetargeterController.get_controller(rtg)
    rc.set_ik_rig(unreal.RetargetSourceOrTarget.SOURCE, src_rig); rc.set_ik_rig(unreal.RetargetSourceOrTarget.TARGET, tgt_rig)
    # UE 5.6+ retargeters are an op stack (pelvis motion, FK chains, IK, ...): without ops nothing is mapped and the result is the
    # target's rest pose
    rc.remove_all_ops(); rc.add_default_ops(); rc.assign_ik_rig_to_all_ops(unreal.RetargetSourceOrTarget.SOURCE, src_rig)
    rc.assign_ik_rig_to_all_ops(unreal.RetargetSourceOrTarget.TARGET, tgt_rig)
    try: rc.auto_map_chains(unreal.AutoMapChainType.FUZZY, True)
    except Exception as e: print('map', e)
    # mocap fingers (CMU / Bandai) are sparse or absent and came out as claws: fingers keep the MetaHuman's relaxed rest pose
    tgc = unreal.IKRigController.get_controller(tgt_rig)
    for ch in tgc.get_retarget_chains():
        cn = str(ch.get_editor_property('chain_name'))
        if any(f in cn for f in ('Thumb', 'Index', 'Middle', 'Ring', 'Pinky')):
            try: rc.set_source_chain(unreal.Name('None'), unreal.Name(cn))
            except Exception as e: print('unmap', cn, e)
    print('ops', [rc.get_op_name(i) for i in range(rc.get_num_retarget_ops())],
          'mapped', [(str(m.get_editor_property('target_chain')), str(rc.get_source_chain(m.get_editor_property('target_chain')))) for m in rc.get_all_chain_settings()][:8])
    for side in (unreal.RetargetSourceOrTarget.SOURCE, unreal.RetargetSourceOrTarget.TARGET):
        try: rc.auto_align_all_bones(side)
        except Exception as e: print('align', e)
    eal.save_loaded_asset(rtg)
    out = unreal.IKRetargetBatchOperation.duplicate_and_retarget([eal.find_asset_data(an.get_path_name())], sk, body, rtg, search='A_', replace='',
                                                                 prefix='AS_%s_' % CAP, suffix='', target_path=MOTION, use_source_path=False,
                                                                 include_referenced_assets=False, overwrite_existing_files=True)
    print(nm, fam, 'anim %.1fs' % an.get_play_length(), '->', [str(a.asset_name) for a in out] if out else out)
eal.save_directory(DST, only_if_is_dirty=True, recursive=True)
