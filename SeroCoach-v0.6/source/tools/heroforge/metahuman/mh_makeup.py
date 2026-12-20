# Face make-up (full glam: full-coverage matte base, bright concealer, winged liner + smoky espresso, rose-mauve blush, matte overlined nude-rose lips) for a mentor (MetaHuman Creator makeup settings): soft blush, subtle eye definition, natural lip tint,
# light foundation. Logs the available styles. Log Saved/mh_makeup_<id>.log.
import os, time, traceback
import unreal

MID = os.environ.get('SERO_MENTOR', 'nova'); name = 'MH_' + MID.capitalize()
LOG = os.path.join(unreal.Paths.project_saved_dir(), 'mh_makeup_%s.log' % MID)


def log(m):
    with open(LOG, 'a', encoding='utf-8') as f: f.write(time.strftime('%H:%M:%S ') + str(m) + '\n')


def pick(enum, prefer):
    names = [n for n in dir(enum) if n.isupper()]
    log('%s: %s' % (enum.__name__, names))
    for p in prefer:
        for n in names:
            if p in n: return getattr(enum, n)
    return None


try:
    c = unreal.load_asset('/Game/Mentors/%s.%s' % (name, name))
    mh = unreal.get_editor_subsystem(unreal.MetaHumanCharacterEditorSubsystem)
    if not mh.is_object_added_for_editing(c): log('edit %s' % mh.try_add_object_to_edit(c))
    c.preview_material_type = unreal.MetaHumanCharacterSkinPreviewMaterial.EDITABLE

    blush = unreal.MetaHumanCharacterBlushMakeupProperties()
    t = pick(unreal.MetaHumanCharacterBlushMakeupType, ['HIGH_CURVE', 'ANGLED', 'APPLE'])
    if t is not None: blush.type = t
    blush.color = unreal.LinearColor(0.52, 0.2, 0.2, 1); blush.intensity = 0.5; blush.roughness = 0.3   # rose-mauve, sheen

    eyes = unreal.MetaHumanCharacterEyeMakeupProperties()
    t = pick(unreal.MetaHumanCharacterEyeMakeupType, [os.environ.get('SERO_EYE', 'CAT_EYE'), 'DRAMATIC_SMUDGE'])
    if t is not None: eyes.type = t
    eyes.primary_color = unreal.LinearColor(0.008, 0.006, 0.006, 1); eyes.secondary_color = unreal.LinearColor(0.11, 0.065, 0.05, 1)   # jet black wing, espresso shadow
    eyes.opacity = 1.0; eyes.metalness = 0.3

    lips = unreal.MetaHumanCharacterLipsMakeupProperties()
    t = pick(unreal.MetaHumanCharacterLipsMakeupType, ['HOLLYWOOD', 'CUPID'])
    if t is not None: lips.type = t
    lips.color = unreal.LinearColor(0.34, 0.13, 0.12, 1); lips.opacity = 0.95; lips.roughness = 0.75; lips.metalness = 0.0   # dusty-rose nude, matte

    found = unreal.MetaHumanCharacterFoundationMakeupProperties()
    found.apply_foundation = True; found.color = unreal.LinearColor(0.58, 0.33, 0.21, 1); found.intensity = 0.6   # matched to her skin (#C99A7A), not lighter
    found.roughness = 0.6; found.concealer = 0.7   # full coverage, matte, baked under-eyes

    ms = unreal.MetaHumanCharacterMakeupSettings(); ms.blush = blush; ms.eyes = eyes; ms.lips = lips; ms.foundation = found
    mh.commit_makeup_settings(c, ms); log('makeup committed')
    log('save %s' % unreal.EditorAssetLibrary.save_loaded_asset(c))
except Exception:
    log('FAILED ' + traceback.format_exc())
log('==== done')
