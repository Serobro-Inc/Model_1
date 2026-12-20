# mh_server command: portraits of NOVA's current state, tagged from Saved/sculpt.json ("tag")
import json, os
tag = json.load(open(os.path.join(unreal.Paths.project_saved_dir(), 'sculpt.json'))).get('tag', 'cur')
print(shot(tag, ('front', 'q34', 'side')))
