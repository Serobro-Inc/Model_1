# Start-up hook: dumps the MetaHuman Creator Python API surface (subsystem methods, face / body / skin / makeup related classes and
# their properties) to Saved/mh_api_dump.txt, then quits. For finding the face-sculpt / preset-blend entry points.
import os, traceback
import unreal
OUT = os.path.join(unreal.Paths.project_saved_dir(), 'mh_api_dump.txt')
with open(OUT, 'w', encoding='utf-8') as f:
    try:
        f.write('== MetaHumanCharacterEditorSubsystem\n')
        for n in sorted(dir(unreal.MetaHumanCharacterEditorSubsystem)):
            if n.startswith('_'): continue
            doc = (getattr(unreal.MetaHumanCharacterEditorSubsystem, n).__doc__ or '').strip().replace('\n', ' ')
            f.write('  %s :: %s\n' % (n, doc[:400]))
        f.write('\n== classes\n')
        for n in sorted(dir(unreal)):
            if 'MetaHuman' in n and any(k in n for k in ('Face', 'Head', 'Body', 'Skin', 'Makeup', 'Eye', 'Blend', 'Preset', 'Sculpt', 'Character')):
                c = getattr(unreal, n); f.write('%s\n' % n)
                doc = (c.__doc__ or '').strip()
                if doc: f.write('    ' + doc[:1500].replace('\n', '\n    ') + '\n')
        mh = unreal.get_editor_subsystem(unreal.MetaHumanCharacterEditorSubsystem)
        c = unreal.load_asset('/Game/Mentors/MH_Nova.MH_Nova')
        f.write('\n== character properties\n')
        for n in sorted(dir(c)):
            if not n.startswith('_'): f.write('  ' + n + '\n')
        f.write('\n== presets\n')
        for a in unreal.EditorAssetLibrary.list_assets('/MetaHumanCharacter/Optional', recursive=True):
            if 'Preset' in a or 'Character' in a.split('/')[-1]: f.write('  ' + a + '\n')
    except Exception:
        f.write('FAILED ' + traceback.format_exc())
unreal.SystemLibrary.quit_editor()
