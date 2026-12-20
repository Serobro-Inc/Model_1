# mh_server command: runs mh_arkit.py (ARKit face-shape bake of the current Cinematic face) into export/<mid>/assembled_v2/Face for
# the app GLB (mh_glb.py with SERO_ASM=assembled_v2). mh_arkit.py works on editor ticks; poll Saved/mh_arkit_<mid>.log for '==== done'.
import os
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/cmd/_mentor.py', encoding='utf-8').read(), globals())   # MID, NAME, UNP, EXPORT, ...
os.environ['SERO_ASM'] = 'assembled_v2'; os.environ['SERO_MENTOR'] = MID; os.environ.pop('SERO_QUIT', None)
exec(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/mh_arkit.py', encoding='utf-8').read(), {'__name__': '__main__'})
print('arkit bake started')
