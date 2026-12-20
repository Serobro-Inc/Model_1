# mh_server command: writes the current mentor's face_combine.json / speech.json from Saved/prod_<mid>.json (the clip-library jobs)
import json, os
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())
SV = unreal.Paths.project_saved_dir(); P = json.load(open(os.path.join(SV, 'prod_%s.json' % MID)))
json.dump(P['combine'], open(os.path.join(SV, 'face_combine.json'), 'w')); json.dump(P['speech'], open(os.path.join(SV, 'speech.json'), 'w'))
print('prod cfg', MID, len(P['combine']), 'combine jobs')
