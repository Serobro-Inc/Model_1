# Start-up hook script: opens a mentor in MetaHuman Creator, then applies mh_haircolor.py (groom from Saved/next_hair.txt + blonde
# melanin/redness) once the editor has settled, and leaves the editor open for looking. No keyboard/mouse input needed.
import os, time, unreal

MID = os.environ.get('SERO_MENTOR', 'nova'); name = 'MH_' + MID.capitalize()
HERE = 'C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/'
st = {'t': time.time(), 'stage': 0, 'busy': False}; handle = None


def tick(dt):
    global handle
    if st['busy']: return
    el = time.time() - st['t']
    if st['stage'] == 0 and el > 20:
        st['busy'] = True
        c = unreal.load_asset('/Game/Mentors/%s.%s' % (name, name))
        unreal.get_editor_subsystem(unreal.AssetEditorSubsystem).open_editor_for_assets([c])
        st['stage'] = 1; st['t'] = time.time(); st['busy'] = False
    elif st['stage'] == 1 and el > 90:
        st['busy'] = True; unreal.unregister_slate_post_tick_callback(handle)
        p = HERE + os.environ.get('SERO_STEP', 'mh_haircolor.py'); exec(compile(open(p, encoding='utf-8').read(), p, 'exec'), {'__name__': '__main__'})


handle = unreal.register_slate_post_tick_callback(tick)
