"""visual_spec.normalise (server side of the explainer animations) + the prompt rules are in the cached system block.
python sim/tests/test_visual.py"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(HERE))
import brain, visual_spec as V  # noqa: E402
ok = []


def check(name, cond, detail=''):
    ok.append(bool(cond)); print(('  ok    ' if cond else '  FAIL  ') + name + ('' if cond else '  ' + str(detail)))


v = V.normalise({'title': 'Kettle', 'objects': [{'id': 'K', 'obj': 'kettle', 'x': 5, 'state': {'on': 1, 'evil': 'x', 'value': 1e99}},
                 'cup', {'obj': ''}, 42], 'links': [{'from': 'k', 'to': 'cup'}, {'from': 'k', 'to': 'ghost'}, {'from': 'k', 'to': 'k'}],
                 'charts': [{'type': 'pie', 'parts': 4, 'filled': 1}, {'type': 'script', 'code': 'x'}],
                 'steps': [{'focus': 'k', 'set': {'k': {'on': True, 'x': -3}, 'ghost': {}}, 'show': ['cup', 'ghost']}] * 9})
check('objects kept with clean ids, strings become objects, empty / non-objects dropped', [o['id'] for o in v['objects']] == ['k', 'cup'], v['objects'])
check('positions and values clamped, unknown state keys dropped', v['objects'][0]['x'] == 0.96 and v['objects'][0]['state'] == {'on': True, 'value': 1e6}, v['objects'][0])
check('links only between known, different objects', v['links'] == [{'from': 'k', 'to': 'cup', 'label': '', 'style': 'flow', 'at': 0}], v['links'])
check('only known chart types', [c['type'] for c in v['charts']] == ['pie'])
check('steps capped at 6, unknown ids removed, moves clamped', len(v['steps']) == 6 and v['steps'][0]['show'] == ['cup'] and v['steps'][0]['set'] == {'k': {'on': True, 'x': 0.04}}, v['steps'][0])
check('nothing drawable -> None', V.normalise({'objects': [], 'charts': [{'type': 'nope'}]}) is None and V.normalise('x') is None)
t = brain.normalise({'speak': 'Hi.', 'visual': {'objects': ['sun']}})
check('brain.normalise passes the visual through (and None when absent)', t['visual']['objects'][0]['obj'] == 'sun' and brain.normalise({'speak': 'x'})['visual'] is None)
b = brain.build_system({}, {}, 'main', [], '', {}, '10:00', '112')
check('animation rules are in the CACHED system block', 'EXPLAINER ANIMATION' in b[0]['text'] and 'EXPLAINER ANIMATION' not in b[1]['text'])
print('==== %d/%d passed' % (sum(ok), len(ok)))
sys.exit(0 if all(ok) else 1)
