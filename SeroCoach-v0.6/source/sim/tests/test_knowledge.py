"""Reference library (knowledge.py) + the lookup_reference tool + the offline-mode question reply. No network, no PDF needed:
a synthetic two-page "book" is chunked and searched.  python sim/tests/test_knowledge.py"""
import json, os, shutil, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(HERE))
import brain, knowledge  # noqa: E402

PAGES = ['Anxiety Disorders\n\nPanic Disorder\n\nA. Recurrent unexpected panic attacks. A panic attack is an abrupt surge of\nintense fear '
         'that reaches a peak within minutes, with palpitations, sweating and trembling.\nB. At least one of the attacks has been followed by '
         '1 month (or more) of persistent concern or worry about additional panic attacks.',
         'Sleep-Wake Disorders\n\nInsomnia Disorder\n\nA. A predominant complaint of dissatisfaction with sleep quantity or quality.\n'
         'C. The sleep difficulty occurs at least 3 nights per week.\nD. The sleep difficulty is present for at least 3 months.',
         'Classification\n\n300.01 (F41.0) Panic Disorder (208)\n307.42 (F51.01) Insomnia Disorder (362)\n300.02 (F41.1) Generalized (222)']
ok = 0


def check(name, cond, detail=''):
    global ok
    print(('  ok    ' if cond else '  FAIL  ') + name + ('' if cond else '  ' + str(detail)))
    ok += bool(cond)
    return cond


root = tempfile.mkdtemp(prefix='sero_kn_')
try:
    chunks = knowledge.chunk_pages(PAGES)
    check('chunks carry page + section headings', any(c['section'] == 'Panic Disorder' and c['page'] == 1 for c in chunks), chunks[:2])
    d = os.path.join(root, 'test-book'); os.makedirs(d)
    with open(os.path.join(d, 'meta.json'), 'w') as f:
        json.dump({'id': 'test-book', 'title': 'Test Manual', 'pages': 3, 'chunks': len(chunks)}, f)
    with open(os.path.join(d, 'chunks.jsonl'), 'w') as f:
        f.write('\n'.join(json.dumps(c) for c in chunks))
    lib = knowledge.Library(root)
    h = lib.search('how long does worry last after a panic attack', 3)
    check('search finds the panic criteria page first (not the code list)', h and h[0]['page'] == 1, h)
    h = lib.search('insomnia symptoms', 2)
    check('aliases + section boost: "insomnia symptoms" -> insomnia page', h and h[0]['page'] == 2, h)
    check('off-topic question scores low', lib.best_score_ratio('what is the capital of Australia') < 1.0)
    txt, urls, err = brain.run_tool('lookup_reference', {'query': 'panic attack'}, daily_ctx={'library': lib})
    check('lookup_reference tool returns cited passages', not err and 'Test Manual, p.1' in txt and 'Panic Disorder' in txt, txt[:200])
    txt, _, err = brain.run_tool('lookup_reference', {'query': 'panic'}, daily_ctx={'library': None})
    check('lookup_reference without books degrades gracefully', not err and 'No reference books' in txt)
    check('lookup_reference is offered to the model', 'lookup_reference' in [t['name'] for t in brain.TOOLS])
    t = brain.mock_turn('What are the symptoms of ADHD?', {'states': []}, False, {'name': 'Sero'}, {}, False)
    check('offline mode says it is offline for real questions (no vague canned answer)', 'offline' in t['speak'].lower(), t['speak'])
finally:
    shutil.rmtree(root, ignore_errors=True)
print('==== %d/8 passed' % ok)
sys.exit(0 if ok == 8 else 1)
