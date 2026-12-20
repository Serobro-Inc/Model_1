# NOVA clip library driver (system Python, editor running mh_server.py with the look stage loaded): renders each clip with
# cmd/clip.py (Movie Render Queue), waits for its frames, encodes webm (alpha) + mp4 (mh_clip_encode.py) and writes
# <export>/clips/clips.json (name -> kind, seconds, loop, text) for the app.
#   python mh_clips.py [name ...]      (no names = all)
import sys, os, json, time, re, subprocess, glob, wave
HERE = os.path.dirname(os.path.abspath(__file__)); SV = 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/SeroMentors/Saved/'
MID = os.environ.get('SERO_MENTOR', 'nova'); CAP = MID.capitalize()   # the editor's cmd/_mentor.py follows Saved/mentor.txt: keep them equal
E = 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/export/%s/' % MID
D = E + 'clips/'; os.makedirs(D, exist_ok=True)
UECMD = 'C:/Users/Spare/AppData/Local/Temp/claude/C--Users-Spare/29fc1a62-b2ac-411e-b2e3-ee627372cf48/scratchpad/uecmd.ps1'
A = '/MetaHumanCharacter/Optional/Animation/'
IDLE_B = A + 'TemplateAnimations/Technical_Loops/Idle/mhc_mh001_fmn_b_idle'; IDLE_F = A + 'TemplateAnimations/Technical_Loops/Idle/mhc_mh001_fmn_f_idle'
HAPPY_B = A + 'TemplateAnimations/Expression_Loops/HappyA/mhc_mh002_fmn_b_facialloop_happy_f_s001'
HAPPY_F = A + 'TemplateAnimations/Expression_Loops/HappyA/mhc_mh002_fmn_f_facialloop_happy_f_s001'
# men: a male standing idle retargeted from mocap (cmd/retarget.py -> /Game/Mentors/Motion/<Cap>/AS_<Cap>_SK_idle_Anim) when present
MALE = MID in ('kade', 'hale', 'sage')
if MALE and os.environ.get('SERO_MALE_IDLE') == '1': IDLE_B = HAPPY_B = '/Game/Mentors/Motion/%s/AS_%s_SK_idle_Anim' % (CAP, CAP)   # off: the 100STYLE retarget mapped no chains (splits pose)
CLIPS = {
    'idle':       {'kind': 'idle', 'loop': True, 'body': IDLE_B, 'face': '/Game/Mentors/Speech/%s/AS_face_idle20' % CAP, 'shot': 'full', 'seconds': 20.0},
    'happy':      {'kind': 'emotion', 'loop': True, 'body': HAPPY_B, 'face': '/Game/Mentors/Speech/%s/AS_face_happy' % CAP, 'shot': 'full'},
    'talk':       {'kind': 'talk', 'loop': True, 'body': IDLE_B, 'face': '/Game/Mentors/Speech/%s/AS_talkloop' % CAP, 'shot': 'full', 'seconds': 14.6},   # mouth loop under live TTS
}
# SERO_CALM=1: the listening / talking loops on calm copies of the body loops (cmd/calm_idle.py: neck / head turns x 0.35; with
# cmd/gaze_lock.py on the face the mentor keeps eye contact instead of looking around the room). The face animations must be
# combined with the same body (face_combine.json jobs -> AS_face_idle20_B / AS_face_happy_B / AS_talkloop_B).
CALM_B, HAPPY_CALM_B = '/Game/Mentors/Motion/AS_idle_calm', '/Game/Mentors/Motion/AS_happy_calm'
if os.environ.get('SERO_CALM') == '1':
    CLIPS['idle']['body'] = CLIPS['talk']['body'] = CALM_B; CLIPS['happy']['body'] = HAPPY_CALM_B
# exercise / gesture demos: mocap retargeted onto NOVA (mh_bvh_fbx.py + cmd/retarget.py); the face runs the idle face loop combined
# with that body motion (cmd/face_combine.py -> AS_face_ex_<pick>_B). Looped forward (no ping-pong: a reversed rep reads wrong).
EX = {'squats': 'exercise', 'jumping_jacks': 'exercise',   # lunges (CMU 144_17) dropped: that take is arm swings, not lunges
      'stretch_arms': 'exercise', 'wave_hello': 'gesture', 'cheer': 'gesture'}
if MALE and os.environ.get('SERO_MALE_IDLE') == '1': CLIPS['idle']['seconds'] = 16.0   # the 100STYLE idle take is 16 s
for k, kind in (EX.items() if MID == 'nova' else ()):
    CLIPS['ex_' + k] = {'kind': kind, 'loop': kind == 'exercise', 'pp': False, 'body': '/Game/Mentors/Motion/Nova/AS_Nova_SK_%s_Anim' % k,
                        'face': '/Game/Mentors/Speech/Nova/AS_face_ex_' + k, 'shot': 'full', 'body_len': True,
                        'face_cam': True, 'yaw_extra': -120.0 if kind == 'exercise' else -90.0}   # retargeted mocap renders a quarter turn off (root); exercises at 3/4
if 'ex_jumping_jacks' in CLIPS: CLIPS['ex_jumping_jacks']['seconds'] = 4.0
# film-quality library motions (mh_motion_fbx.py + cmd/motion_import.py + face_combine): SERO_MOTIONS=id,id,... -> ex_<id>, replacing
# the older IK-retargeted NOVA takes. Exercises / dances loop; gestures play once.
LOOPED = ('jumping_jacks', 'squats', 'lunges', 'march', 'jog', 'dance_hiphop', 'dance_disco', 'dance_salsa', 'stretch_arms', 'tai_chi', 'boxing', 'run')
for k in [x for x in os.environ.get('SERO_MOTIONS', '').split(',') if x]:
    CLIPS['ex_' + k] = {'kind': 'exercise' if k in LOOPED else 'gesture', 'loop': k in LOOPED, 'pp': False,
                        'body': '/Game/Mentors/Motion/%s/AS_%s_M_%s' % (CAP, CAP, k), 'face': '/Game/Mentors/Speech/%s/AS_face_m_%s' % (CAP, k),
                        'shot': 'wide', 'body_len': True, 'face_cam': False, 'yaw_extra': 0.0}   # long take: the clean first reps only (then twists / squats)
# speaking close-up (lifelike.js CLOSE): head-and-shoulders loops the app swaps to once the close-up has settled
CLIPS['close_idle'] = dict(CLIPS['idle'], kind='close', shot='close', seconds=20.0, res=[960, 1280], samples=4)   # strands fill the frame: smaller + fewer samples
CLIPS['close_talk'] = dict(CLIPS['talk'], kind='close', shot='close', res=[960, 1280], samples=4)
# emotional faces for the talking close-up (2026-12-04): Epic's expression loop on the face; the app's live lip-sync (MuseTalk)
# redraws the mouth from the voice, so brows / eyes / cheeks carry the emotion while the lips follow the words
for _emo in ('happy', 'sad', 'surprise'):   # cmd/emo_faces.py -> AS_face_<emo>_soft (40 %, eye contact) + face_combine with the talk body
    CLIPS['close_' + _emo] = dict(CLIPS['close_talk'], kind='close_emotion', face='/Game/Mentors/Speech/%s/AS_face_%s_soft' % (CAP, _emo), seconds=10.0)
PH = json.load(open(E + 'phrases/phrases.json'))
for k, v in PH.items():
    if k == 'talkloop': continue
    w = wave.open(E + 'phrases/%s.wav' % k); secs = w.getnframes() / w.getframerate(); w.close()
    CLIPS['say_' + k] = {'kind': 'phrase', 'loop': False, 'body': IDLE_B, 'face': '/Game/Mentors/Speech/%s/AS_' % CAP + k, 'shot': 'full', 'text': v['text'],
                         'seconds': round(secs, 3)}   # as long as the voice (the idle body loop is longer)


def render(name, c):
    out = D + name + '/'
    for f in glob.glob(out + '*.png'): os.remove(f)
    json.dump({'name': name, 'body': c['body'], 'face': c['face'] + '_B', 'shot': c['shot'], 'fps': 30, 'seconds': c.get('seconds', 0), 'body_len': c.get('body_len', False), 'face_cam': c.get('face_cam', False), 'yaw_extra': c.get('yaw_extra', 0.0), 'res': c.get('res', [1440, 2560]),
               'samples': c.get('samples', 6)}, open(SV + 'clip.json', 'w'))
    STOP = os.path.join(os.path.dirname(UECMD), 'stop_render.py')
    for attempt in range(2):   # a render can hang in play mode (2026-11-23: 7 h on one clip, every later clip failed): time-box + retry
        subprocess.run(['powershell', '-File', UECMD, STOP, '300'], capture_output=True, text=True)   # never start inside a stuck PIE
        for f in glob.glob(out + '*.png'): os.remove(f)
        r = subprocess.run(['powershell', '-File', UECMD, os.path.join(HERE, 'cmd', 'clip.py'), '600'], capture_output=True, text=True).stdout
        m = re.search(r'clip render started \S+ (\d+) frames', r)
        if not m: print(name, 'FAILED', r[-800:]); continue
        n = int(m.group(1)); t0 = time.time(); limit = max(900, n * 6)
        while len(glob.glob(out + "*.png")) < n and time.time() - t0 < limit: time.sleep(10)
        if len(glob.glob(out + '*.png')) >= n: break
        print(name, 'render timed out after %.0fs (attempt %d)' % (time.time() - t0, attempt + 1), flush=True)
    else:
        subprocess.run(['powershell', '-File', UECMD, STOP, '300'], capture_output=True, text=True); return None
    time.sleep(5); got = len(glob.glob(out + '*.png')); print(name, got, '/', n, 'frames in %.0fs' % (time.time() - t0), flush=True)
    if got < n: return None
    for k in range(4):   # the encoder can fail to start when memory is short (0xC0000142): retry instead of losing the render
        r = subprocess.run([sys.executable, os.path.join(HERE, 'mh_clip_encode.py'), name, '30', MID] + (['--pingpong'] if c.get('pp', c['loop']) else []))
        if r.returncode == 0: break
        print(name, 'encode failed (%s), retry' % r.returncode, flush=True); time.sleep(30)
    else: return None
    return (2 * n - 2 if c.get('pp', c['loop']) else n) / 30.0


idx = json.load(open(D + 'clips.json')) if os.path.exists(D + 'clips.json') else {}
for name in (sys.argv[1:] or list(CLIPS)):
    c = CLIPS[name]; secs = render(name, c)
    if secs: idx[name] = {k: c[k] for k in ('kind', 'loop', 'shot')} | {'seconds': round(secs, 3), 'text': c.get('text', '')} | json.load(open(D + name + '.frame.json'))
    json.dump(idx, open(D + 'clips.json', 'w'), indent=1)
