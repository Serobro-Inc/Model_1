# mh_server command: photos of the dressed stage (dress2.py), tag from Saved/sculpt.json
import json, os
snap(json.load(open(os.path.join(unreal.Paths.project_saved_dir(), 'sculpt.json'))).get('tag', 'look'))
