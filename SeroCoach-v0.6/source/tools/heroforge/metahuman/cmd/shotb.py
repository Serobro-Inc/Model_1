# mh_server command: full-body portraits (front / side / back) tagged from Saved/sculpt.json; body.py defines shotb()
import json, os
shotb(json.load(open(os.path.join(unreal.Paths.project_saved_dir(), 'sculpt.json'))).get('tag', 'body')); print('ok')
