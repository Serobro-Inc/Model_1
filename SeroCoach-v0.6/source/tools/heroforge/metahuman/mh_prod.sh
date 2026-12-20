#!/bin/bash
# A built + dressed MetaHuman mentor -> the app: stage + outfit, clip library (face loops, speech animations, face/body combine, MRQ
# clips, deploy) and the app GLB (DCC export, groom cards, ARKit face, mh_glb.py). Editor running mh_server.py (start_ue.ps1).
#   bash mh_prod.sh <id> [S=<scratchpad with uecmd.ps1>]
MID=$1; M="$(cd "$(dirname "$0")" && pwd -W)"; C="$M/cmd"; S=${S:-C:/Users/Spare/AppData/Local/Temp/claude/C--Users-Spare/29fc1a62-b2ac-411e-b2e3-ee627372cf48/scratchpad}
E="C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/export/$MID"; SV="C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/SeroMentors/Saved"
BL="C:/Program Files/Blender Foundation/Blender 4.2/blender.exe"; export SERO_MENTOR=$MID; printf "$MID" > "$SV/mentor.txt"
cmd() { echo "== $1"; powershell -File "$S/uecmd.ps1" "$C/$1.py" ${2:-900} | grep -vE "^\s*$" | tail -${3:-3} | cut -c1-200; }
cmd dress_basic 1200; cmd lookinit 600 1; cmd assign_wear 300 1; cmd headwear 600 1; cmd prod_cfg 120 1
[ -z "$SKIP_ANIM" ] && { cmd idle_faces 900; cmd speech_anims 3600 12; cmd face_combine 3600 4; }   # SKIP_ANIM=1: face animations already made
cmd lookinit 600 1
echo "== clips"; cd "$M"; CL=$(python -c "
import os,sys; os.environ['SERO_MENTOR']='$MID'; src=open('mh_clips.py',encoding='utf-8').read().split('def render(')[0]; g={'__file__':'mh_clips.py'}; exec(src,g); print(' '.join(k for k in g['CLIPS'] if not k.startswith('ex_')))")
for c in $CL; do python -u mh_clips.py $c 2>&1 | grep -E "frames in|FAILED|encode failed|Traceback"; done
echo "== deploy"; python -u mh_clips_deploy.py $MID 2>&1 | tail -1
if [ -z "$SKIP_EXPORT" ]; then   # SKIP_EXPORT=1: an outfit-only change (body / face / groom exports and the ARKit face are unchanged)
cmd export_app 1800 2; cmd export_v2 1800 2
mkdir -p "$E/assembled_v2/Body" "$E/assembled_v2/Face"; cap=$(python -c "print('$MID'.capitalize())")
cp "$E/built/body.fbx" "$E/assembled_v2/Body/SKM_MH_${cap}_BodyMesh.fbx"; cp "$E/built/face.fbx" "$E/assembled_v2/Face/SKM_MH_${cap}_FaceMesh.fbx"
L="$SV/mh_arkit_$MID.log"; rm -f "$L"; cmd arkit_v2 120 1
for i in $(seq 1 120); do grep -q "==== done" "$L" 2>/dev/null && break; sleep 10; done; tail -2 "$L"
fi
echo "== glb"; SERO_ASM=assembled_v2 "$BL" -b -P mh_glb.py -- $MID 2>&1 | grep -E "\[mh_glb\] (hid|wrote)|Traceback" | head -4
echo "PROD $MID DONE"
