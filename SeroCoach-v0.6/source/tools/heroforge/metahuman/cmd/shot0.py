# mh_server command: baseline portraits of NOVA (stage.py must have run)
import json
r = shot('v0', ('front', 'q34', 'side', 'body')); print(r)
json.dump({'landmarks': lm(), 'eye': r['eye']}, open(SCULPT + 'landmarks0.json', 'w'))
