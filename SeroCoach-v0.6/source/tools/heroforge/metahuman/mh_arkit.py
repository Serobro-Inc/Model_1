# Bakes the 52 ARKit face shapes of an assembled mentor into a joint animation: plays Epic's AS_MetaHuman_ARKit_Mapping (one ARKit
# pose per frame) on the mentor's face mesh, whose post-process AnimBP runs the DNA rig logic, records it with Sequencer into an
# AnimSequence and exports mesh + animation as FBX (models/unreal/export/<id>/assembled/Face/<name>_ARKit.fbx). Blender then turns
# each frame into a shape key (mh_glb.py). Pose names per frame go to arkit_frames.txt next to it.
# Runs from the start-up hook (mh_run.ps1 -Script mh_arkit.py <id>); log Saved/mh_arkit_<id>.log.
import os, time, traceback, math
import unreal

MID = os.environ.get('SERO_MENTOR', 'nova')
name = 'MH_' + MID.capitalize()
FACE = '/Game/Mentors/Unpacked/%s/Face/SKM_%s_FaceMesh' % (name, name)
MAP_AS = '/MetaHumanCharacter/Face/ARKit/AS_MetaHuman_ARKit_Mapping'
MAP_PA = '/MetaHumanCharacter/Face/ARKit/PA_MetaHuman_ARKit_Mapping'
OUT = 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/export/%s/%s/Face' % (MID, os.environ.get('SERO_ASM', 'assembled'))
LOG = os.path.join(unreal.Paths.project_saved_dir(), 'mh_arkit_%s.log' % MID)


def log(m):
    with open(LOG, 'a', encoding='utf-8') as f: f.write(time.strftime('%H:%M:%S ') + str(m) + '\n')


def run():
    face = unreal.load_asset(FACE); anim = unreal.load_asset(MAP_AS); pa = unreal.load_asset(MAP_PA)
    log('face %s, skeleton %s, post ABP %s' % (face, face.skeleton, face.get_editor_property('post_process_anim_blueprint')))
    log('mapping anim %s, skeleton %s, frames %s, length %.3f' % (anim, anim.get_editor_property('skeleton'),
        unreal.AnimationLibrary.get_num_frames(anim), anim.get_play_length()))
    try:
        names = [str(n) for n in pa.get_pose_names()]
    except Exception:
        names = [str(n) for n in unreal.PoseAssetLibrary.get_pose_names(pa)] if hasattr(unreal, 'PoseAssetLibrary') else []
    log('poses (%d): %s' % (len(names), names))
    os.makedirs(OUT, exist_ok=True)
    open(OUT + '/arkit_frames.txt', 'w').write('\n'.join(names))
    if anim.get_editor_property('skeleton') != face.skeleton:
        log('mapping anim uses another skeleton: retarget by duplicating onto face skeleton')

    # level sequence with the face mesh playing the mapping anim
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    actor = unreal.get_editor_subsystem(unreal.EditorActorSubsystem).spawn_actor_from_class(unreal.SkeletalMeshActor, unreal.Vector(0, 0, 0))
    comp = actor.skeletal_mesh_component
    comp.set_skeletal_mesh_asset(face) if hasattr(comp, 'set_skeletal_mesh_asset') else comp.set_editor_property('skeletal_mesh', face)
    oldseq = unreal.load_asset('/Game/Mentors/Bake/LS_ARKit_' + MID)
    if oldseq: unreal.EditorAssetLibrary.delete_loaded_asset(oldseq)
    seq = unreal.AssetToolsHelpers.get_asset_tools().create_asset('LS_ARKit_' + MID, '/Game/Mentors/Bake', unreal.LevelSequence, unreal.LevelSequenceFactoryNew())
    nframes = unreal.AnimationLibrary.get_num_frames(anim)
    fps = seq.get_display_rate(); log('display rate %s' % fps)
    afps = nframes / max(1e-6, anim.get_play_length()); dfps = fps.numerator / max(1, fps.denominator)
    span = int(math.ceil(anim.get_play_length() * dfps)) + 1   # the whole mapping anim (24 fps) at the sequence rate (30 fps)
    open(OUT + '/arkit_rate.txt', 'w').write('%g %g' % (afps, dfps)); log('anim %.3f fps, sequence %.3f fps, %d frames' % (afps, dfps, span))
    nframes = span
    seq.set_playback_start(0); seq.set_playback_end(nframes + 1)
    binding = seq.add_possessable(actor)
    track = binding.add_track(unreal.MovieSceneSkeletalAnimationTrack)
    sec = track.add_section(); sec.set_range(0, nframes + 1)
    p = sec.get_editor_property('params'); p.set_editor_property('animation', anim); sec.set_editor_property('params', p)
    # bake the evaluated (rig-logic) pose into a new AnimSequence on the face skeleton
    fac = unreal.AnimSequenceFactory(); fac.set_editor_property('target_skeleton', face.skeleton)
    old = unreal.load_asset('/Game/Mentors/Bake/AS_%s_ARKitBaked' % name)
    if old: unreal.EditorAssetLibrary.delete_loaded_asset(old)
    baked = unreal.AssetToolsHelpers.get_asset_tools().create_asset('AS_%s_ARKitBaked' % name, '/Game/Mentors/Bake', unreal.AnimSequence, fac)
    opt = unreal.AnimSeqExportOption(); opt.export_transforms = True; opt.export_morph_targets = True
    try: opt.set_editor_property('evaluate_all_skeletal_mesh_components', True)
    except Exception: pass
    ok = unreal.SequencerTools.export_anim_sequence(world, seq, baked, opt, binding, False)
    log('baked: %s, frames %s' % (ok, unreal.AnimationLibrary.get_num_frames(baked)))
    unreal.EditorAssetLibrary.save_loaded_asset(baked)
    # FBX: face mesh + baked anim
    t = unreal.AssetExportTask(); t.object = baked; t.filename = '%s/%s_ARKit.fbx' % (OUT, name); t.automated = True; t.prompt = False
    t.replace_identical = True; t.exporter = unreal.AnimSequenceExporterFBX()
    o = unreal.FbxExportOption(); o.export_preview_mesh = True; o.export_morph_targets = True; o.level_of_detail = False; t.options = o
    face.set_editor_property('preview_mesh', face) if False else None
    log('fbx: %s' % unreal.Exporter.run_asset_export_task(t))
    unreal.get_editor_subsystem(unreal.EditorActorSubsystem).destroy_actor(actor)


t0 = time.time(); st = {'done': False}; handle = None


def tick(dt):
    global handle
    if st['done'] or time.time() - t0 < 25: return
    st['done'] = True; unreal.unregister_slate_post_tick_callback(handle)
    try: run()
    except Exception: log('FAILED ' + traceback.format_exc())
    log('==== done')
    if os.environ.get('SERO_QUIT') == '1': unreal.SystemLibrary.quit_editor()


handle = unreal.register_slate_post_tick_callback(tick)
