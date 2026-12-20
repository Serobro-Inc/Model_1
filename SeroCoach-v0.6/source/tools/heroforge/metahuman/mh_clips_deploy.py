# Copies a mentor's rendered clip library (mh_clips.py) into the app: deps/avatars/clips/<id>/ (clips.json + <name>.webm / .mp4),
# where sim/web/lifelike/cinema.js loads it.
#   python mh_clips_deploy.py [id] [--with-ex]   (exercise / gesture clips stay out until reviewed: retargeted mocap, see mh_clips.py)
import sys, os, json, shutil
EX = '--with-ex' in sys.argv; MID = ([a for a in sys.argv[1:] if not a.startswith('--')] or ['nova'])[0]; ROOT = 'C:/Temp/serocoach_v06/Sero Coach v0.6/'
SRC = ROOT + 'models/unreal/export/%s/clips/' % MID; DST = ROOT + 'deps/avatars/clips/%s/' % MID; os.makedirs(DST, exist_ok=True)
idx = json.load(open(SRC + 'clips.json')); ok = {}
_ph = SRC + '../phrases/phrases.json'   # the voice each phrase was recorded with: the app plays a phrase clip only in the current voice
PV = {k: v.get('voice') for k, v in json.load(open(_ph)).items()} if os.path.exists(_ph) else {}
for f in os.listdir(DST): os.remove(DST + f)   # the deployed set is exactly the index
for name, c in idx.items():
    if c.get('kind') in ('exercise', 'gesture') and not EX: continue
    have = [e for e in ('webm', 'mp4') if os.path.exists(SRC + name + '.' + e)]
    if 'webm' not in have: print('skip', name, have); continue   # the mp4 is only a fallback
    for e in have: shutil.copy2(SRC + name + '.' + e, DST + name + '.' + e)
    if name.startswith('say_') and PV.get(name[4:]): c = dict(c, voice=PV[name[4:]])
    ok[name] = c
json.dump(ok, open(DST + 'clips.json', 'w'), indent=1)
print('deployed', len(ok), 'clips ->', DST, '%.1f MB' % (sum(os.path.getsize(DST + f) for f in os.listdir(DST)) / 1e6))
