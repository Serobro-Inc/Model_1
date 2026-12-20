# mh_server command: removes the Creator default garment (Outfits slot) from the current mentor (mh_no_outfit.py), so the build keeps
# the whole body (the assembly deletes the skin under a garment) and the mentor's own outfit FBX is the only clothing
import os
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())
os.environ['SERO_MENTOR'] = MID
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/mh_no_outfit.py', encoding='utf-8').read(), {'__name__': 'no_outfit'})
print(open(os.path.join(unreal.Paths.project_saved_dir(), 'mh_no_outfit_%s.log' % MID)).read().splitlines()[-4:])
