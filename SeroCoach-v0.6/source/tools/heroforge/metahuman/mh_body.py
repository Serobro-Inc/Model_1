# Body measurement change for a rigged mentor (MetaHuman locks modelling while rigged): remove the rig, set the body constraints,
# commit, re-request the cloud auto-rig (joints + blend shapes), save. Values from Saved/next_body.json, e.g.
#   {"chest": 106, "hip": 108, "waist": 72}  (cm; underbust is kept so the extra size reads as bust, not a broader rib cage)
# Log Saved/mh_body_<id>.log.
import os, json, time, traceback
import unreal

MID = os.environ.get('SERO_MENTOR', 'nova'); name = 'MH_' + MID.capitalize()
LOG = os.path.join(unreal.Paths.project_saved_dir(), 'mh_body_%s.log' % MID)


def log(m):
    with open(LOG, 'a', encoding='utf-8') as f: f.write(time.strftime('%H:%M:%S ') + str(m) + '\n')


try:
    want = json.load(open(os.path.join(unreal.Paths.project_saved_dir(), 'next_body.json')))
    c = unreal.load_asset('/Game/Mentors/%s.%s' % (name, name))
    mh = unreal.get_editor_subsystem(unreal.MetaHumanCharacterEditorSubsystem)
    if not mh.is_object_added_for_editing(c): log('edit %s' % mh.try_add_object_to_edit(c))
    cons = {str(x.name).lower().replace(' ', '_'): x for x in mh.get_body_constraints(c)}
    log('before: %s' % {k: (round(cons[k].target_measurement, 1), cons[k].is_active) for k in ('height', 'chest', 'underbust', 'waist', 'hip', 'thigh', 'bicep', 'forearm', 'calf', 'fat', 'muscularity') if k in cons})
    log('remove rig: %s' % mh.remove_face_rig(c))
    for k in ('height', 'underbust'):   # pin what must not change
        if k in cons: cons[k].is_active = True
    for k in want.get('pin', []):   # keep these at their current size (e.g. limb girths: leaner + more defined, not bigger)
        if k in cons: cons[k].is_active = True
    if 'fat_frac' in want and 'fat' in cons:   # 0 = leanest, 1 = most fat (fraction of the constraint's range)
        f = cons['fat']; f.is_active = True; f.target_measurement = f.min_measurement + (f.max_measurement - f.min_measurement) * float(want['fat_frac'])
    for k, v in want.items():
        if k in cons and not isinstance(v, (list, dict)): cons[k].is_active = True; cons[k].target_measurement = float(v)
    for k in ('fat', 'muscularity'):   # applied last so a later loop entry cannot override the fraction setting
        if k == 'fat' and 'fat_frac' in want and 'fat' in cons:
            f = cons['fat']; f.is_active = True; f.target_measurement = f.min_measurement + (f.max_measurement - f.min_measurement) * float(want['fat_frac'])
    mh.set_body_constraints(c, list(cons.values())); mh.commit_body_state(c)
    after = {str(x.name).lower().replace(' ', '_'): x for x in mh.get_body_constraints(c)}
    log('after: %s' % {k: (round(after[k].target_measurement, 1), after[k].is_active) for k in ('height', 'chest', 'underbust', 'waist', 'hip', 'thigh', 'bicep', 'forearm', 'calf', 'fat', 'muscularity') if k in after})
    p = unreal.MetaHumanCharacterAutoRiggingRequestParams(); p.blocking = True; p.report_progress = False
    p.rig_type = unreal.MetaHumanRigType.JOINTS_AND_BLEND_SHAPES
    t0 = time.time(); mh.request_auto_rigging(c, p); log('re-rig done (%.0fs)' % (time.time() - t0))
    log('save %s' % unreal.EditorAssetLibrary.save_loaded_asset(c))
except Exception:
    log('FAILED ' + traceback.format_exc())
log('==== done')
