# Mouth-opening track of the talk loops, for live lip-sync (sim/web/lifelike/cinema.js retimes the talk clip so its mouth opens
# and closes with the live voice). MediaPipe's face landmarker measures the inner-lip gap of every frame of talk / close_talk
# (normalised by the face height, 0..1 over the clip) -> clips.json[<clip>]['mouth'] = {fps, v: [per-frame 0..100]} in the export library
# and the deployed copy (deps/avatars/clips/<id>/clips.json).
#   python mh_lipenv.py [id ...]     (no ids = all mentors)
import sys, os, json
import cv2, numpy as np, mediapipe as mp
from mediapipe.tasks.python import vision, BaseOptions
ROOT = 'C:/Temp/serocoach_v06/Sero Coach v0.6/'
MODEL = 'C:/Temp/serocoach_deps/vision/models/face_landmarker.task'
LM = vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(base_options=BaseOptions(model_asset_path=MODEL), num_faces=1))
UP, LO, TOP, CHIN = 13, 14, 10, 152   # inner upper / lower lip, forehead, chin


def track(path, crop_top=None):
    cap = cv2.VideoCapture(path); out = []; last = 0.0; fps = cap.get(cv2.CAP_PROP_FPS) or 30
    while True:
        ok, fr = cap.read()
        if not ok: break
        h = fr.shape[0]
        if crop_top is not None: fr = fr[:int(h * crop_top)]   # full-body clips: the head is in the top part of the frame
        img = mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(fr, cv2.COLOR_BGR2RGB))
        r = LM.detect(img)
        if r.face_landmarks:
            p = r.face_landmarks[0]
            gap = abs(p[LO].y - p[UP].y); face = abs(p[CHIN].y - p[TOP].y) or 1
            last = gap / face
        out.append(last)
    return np.array(out), round(fps, 3)


for mid in (sys.argv[1:] or ['nova', 'kade', 'hale', 'sage', 'vessa']):
    for base in (ROOT + 'models/unreal/export/%s/clips/' % mid, ROOT + 'deps/avatars/clips/%s/' % mid):
        if not os.path.exists(base + 'clips.json'): continue
        idx = json.load(open(base + 'clips.json')); changed = False
        for name in ('talk', 'close_talk'):
            vid = next((base + name + e for e in ('.webm', '.mp4') if os.path.exists(base + name + e)), None)
            if name not in idx or not vid: continue
            if base.startswith(ROOT + 'deps') and 'mouth' in idx[name] and os.environ.get('SERO_LIPENV_FORCE') != '1':
                continue
            if base.startswith(ROOT + 'deps') and getattr(track, 'cache', {}).get((mid, name)) is not None:
                m = track.cache[(mid, name)]
            else:
                g, fps = track(vid, None if name.startswith('close') else 0.35)
                lo, hi = np.percentile(g, 5), np.percentile(g, 98)
                m = [int(round(100 * min(1, max(0, (x - lo) / max(1e-6, hi - lo))))) for x in g]
                m = {'fps': fps, 'v': m}   # timed by its own rate: the glasses' mp4 runs at 25 fps, the webm at 30
                track.cache = getattr(track, 'cache', {}); track.cache[(mid, name)] = m
            idx[name]['mouth'] = m; changed = True
            print(mid, name, len(m['v']), 'frames @', m['fps'], '; open share %.0f%%' % (100 * np.mean(np.array(m['v']) > 30)), flush=True)
        if changed: json.dump(idx, open(base + 'clips.json', 'w'), indent=1)
