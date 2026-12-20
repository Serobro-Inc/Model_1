# Runs several step scripts in sequence in one editor session (env SERO_STEPS = comma list, e.g. "mh_body.py,mh_makeup.py").
import os
HERE = 'C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/'
for f in os.environ.get('SERO_STEPS', '').split(','):
    f = f.strip()
    if f: exec(compile(open(HERE + f, encoding='utf-8').read(), HERE + f, 'exec'), {'__name__': '__main__'})
