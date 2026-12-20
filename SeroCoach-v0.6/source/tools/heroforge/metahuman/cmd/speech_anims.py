# mh_server command: audio-driven facial animation for NOVA's phrase library (MetaHuman Animator speech-to-face, local): each
# export/<mid>/phrases/<key>.wav -> SoundWave /Game/Mentors/Speech/<Cap>/SW_<key> -> MetaHumanPerformance (audio input, blocking
# solve) -> face AnimSequence /Game/Mentors/Speech/<Cap>/AS_<key> on NOVA's face mesh. Keys from Saved/speech.json ["k", ...] or all.
import os, json, glob, time
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())   # MID, NAME, UNP, EXPORT, ...
PH = EXPORT + 'phrases/'; DST = SPEECH
SV = unreal.Paths.project_saved_dir(); sj = os.path.join(SV, 'speech.json')
keys = json.load(open(sj)) if os.path.exists(sj) else [os.path.basename(f)[:-4] for f in sorted(glob.glob(PH + '*.wav'))]
face = unreal.load_asset(UNP + '/Face/SKM_%s_FaceMesh' % NAME)
if not face:
    face = next((a for a in (unreal.load_asset(p) for p in unreal.EditorAssetLibrary.list_assets(UNP + '/Face', recursive=False))
                 if isinstance(a, unreal.SkeletalMesh)), None)
print('face mesh', face.get_path_name() if face else None)
at = unreal.AssetToolsHelpers.get_asset_tools(); eal = unreal.EditorAssetLibrary
for k in keys:
    t0 = time.time()
    t = unreal.AssetImportTask(); t.filename = PH + k + '.wav'; t.destination_path = DST; t.destination_name = 'SW_' + k
    t.replace_existing = True; t.automated = True; t.save = True; at.import_asset_tasks([t])
    sw = unreal.load_asset('%s/SW_%s' % (DST, k))
    pn = 'PF_' + k
    if eal.does_asset_exist('%s/%s' % (DST, pn)): eal.delete_asset('%s/%s' % (DST, pn))
    pf = at.create_asset(asset_name=pn, package_path=DST, asset_class=unreal.MetaHumanPerformance, factory=unreal.MetaHumanPerformanceFactoryNew())
    pf.set_editor_property('input_type', unreal.DataInputType.AUDIO); pf.set_editor_property('audio', sw)
    so = unreal.AudioDrivenAnimationSolveOverrides(); so.mood = unreal.AudioDrivenAnimationMood.HAPPINESS; so.mood_intensity = 0.6
    pf.set_editor_property('audio_driven_animation_solve_overrides', so)
    pf.set_editor_property('audio_driven_animation_output_controls', unreal.AudioDrivenAnimationOutputControls.FULL_FACE)
    pf.set_editor_property('head_movement_mode', unreal.PerformanceHeadMovementMode.CONTROL_RIG)
    pf.set_blocking_processing(True); err = pf.start_pipeline()
    es = unreal.MetaHumanPerformanceExportAnimationSettings(); es.show_export_dialog = False
    es.package_path = DST; es.asset_name = 'AS_' + k; es.target_skeleton_or_skeletal_mesh = face
    es.enable_head_movement = True; es.export_range = unreal.PerformanceExportRange.PROCESSING_RANGE
    if eal.does_asset_exist('%s/AS_%s' % (DST, k)): eal.delete_asset('%s/AS_%s' % (DST, k))
    an = unreal.MetaHumanPerformanceExportUtils.export_animation_sequence(pf, es)
    eal.save_directory(DST, only_if_is_dirty=True, recursive=True)
    print(k, 'solve', err, 'anim', an.get_path_name() if an else None, '%.2fs' % (an.get_play_length() if an else 0), 'in %.0fs' % (time.time() - t0))
