# Run in the open editor (py console): exports the card atlases (attribute maps) of the grooms named in Saved/atlas.txt
# (one per line, e.g. Hair_S_Updo) from MetaHuman's optional groom library to <export>/<id>/assembled/Grooms/Textures, for mh_glb.py.
# Log Saved/mh_atlas.log.
import os, time, traceback
import unreal
MID = os.environ.get('SERO_MENTOR', 'nova')
OUT = 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/export/%s/assembled/Grooms/Textures' % MID
SAVED = unreal.Paths.project_saved_dir(); LOG = os.path.join(SAVED, 'mh_atlas.log')


def log(m):
    with open(LOG, 'a', encoding='utf-8') as f: f.write(time.strftime('%H:%M:%S ') + str(m) + '\n')


try:
    grooms = [l.strip() for l in open(os.path.join(SAVED, 'atlas.txt')) if l.strip()]
    found = []
    for a in unreal.EditorAssetLibrary.list_assets('/MetaHumanCharacter/Optional/Grooms', recursive=True):
        base = a.split('/')[-1].split('.')[0]
        if not base.endswith('_CardsAtlas_Attribute') or base.replace('_CardsAtlas_Attribute', '') not in grooms: continue
        t = unreal.AssetExportTask(); t.object = unreal.load_asset(a); t.filename = '%s/%s.tga' % (OUT, base)
        t.automated = True; t.prompt = False; t.replace_identical = True
        log('atlas %s: %s' % (base, unreal.Exporter.run_asset_export_task(t))); found.append(base)
    log('missing %s' % [g for g in grooms if g + '_CardsAtlas_Attribute' not in found])
except Exception:
    log('FAILED ' + traceback.format_exc())
log('==== done')
