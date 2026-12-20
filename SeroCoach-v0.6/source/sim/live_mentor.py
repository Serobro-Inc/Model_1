"""Sero Coach simulator - live mentor (2026-12-06): the MetaHuman rendered live in Unreal and streamed into the page.

Unreal (SeroMentors project, Play-In-Editor) runs:
  - the SeroLiveVoice plugin: 127.0.0.1:8821, takes the mentor's voice as raw PCM and drives Epic's realtime audio-to-face solver
    (lips, jaw, blinks, head) as Live Link subject NovaVoice, plus the mood per reply;
  - Pixel Streaming 2 with its built-in signalling server on port 80: the page plays the stream (web/livemh.html, cinema.js).
This module tells whether that is up, and forwards each sentence's voice, the reply's mood and "stop" to the plugin.
The page delays its own playback of the same audio by DELAY_MS so the voice and the streamed lips line up
(measured 330-430 ms, step test C:/Tools/live/measure2.py).
"""
import base64, os, socket, struct, subprocess, threading, time

PLUGIN = ('127.0.0.1', int(os.environ.get('SERO_LIVE_PORT', '8821')))
SIGNAL_PORT = int(os.environ.get('SERO_LIVE_SIGNAL_PORT', '80'))
DELAY_MS = int(os.environ.get('SERO_LIVE_DELAY_MS', '380'))
_UP = {'ok': False, 'at': 0.0}
_LOCK = threading.Lock()
# AI reply emotion (prompt "mascot.emotion") -> Epic's EAudioDrivenAnimationMood value + intensity
# 2026-12-07: stronger (user: "no emotions on face while speaking"); playful = Epic's Playful (17); warm / loving read as happy.
MOODS = {'happy': (1, 1.0), 'excited': (14, 1.0), 'proud': (10, 0.95), 'playful': (17, 1.0), 'concerned': (2, 0.85), 'calm': (0, 0.6),
         'thinking': (0, 0.6), 'surprised': (5, 1.0), 'sad': (2, 0.95), 'warm': (1, 0.75), 'loving': (1, 0.8), 'shy': (1, 0.6),
         'neutral': (0, 0.6)}
# the reply's emotion -> the voice's prosody profile (tts_kokoro.PROSODY), used for sentences with no tone cue of their own
VOICE_TONE = {'happy': 'happy', 'excited': 'excited', 'proud': 'happy', 'playful': 'happy', 'concerned': 'concerned', 'sad': 'concerned',
              'calm': 'calm', 'surprised': 'surprised', 'warm': 'warm', 'loving': 'warm', 'shy': 'warm'}
_MOOD = {'e': 'neutral', 'at': 0.0}


def reply_tone(max_age=180):
    """voice tone of the current reply's emotion (None when neutral or stale)"""
    return VOICE_TONE.get(_MOOD['e']) if time.time() - _MOOD['at'] < max_age else None


def _port_open(host, port, timeout=0.4):
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def active():
    """plugin and stream both reachable (re-checked every 5 s)"""
    if time.time() - _UP['at'] > 5:
        _UP['ok'] = _port_open(*PLUGIN) and _port_open('127.0.0.1', SIGNAL_PORT)
        _UP['at'] = time.time()
    return _UP['ok']


def status(host='127.0.0.1'):
    return {'active': active(), 'ss': 'ws://%s:%d' % (host, SIGNAL_PORT), 'delay_ms': DELAY_MS}


def _send(kind, payload):
    with _LOCK:
        with socket.create_connection(PLUGIN, timeout=3) as s:
            s.sendall(kind.encode() + struct.pack('<I', len(payload)) + payload)


def _ffmpeg():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return 'ffmpeg'


def say(audio_b64):
    """queue one sentence's voice (mp3/wav bytes, base64) on the live face; returns its length in seconds"""
    raw = subprocess.run([_ffmpeg(), '-hide_banner', '-loglevel', 'error', '-i', 'pipe:0', '-f', 's16le', '-ac', '1', '-ar', '16000', 'pipe:1'],
                         input=base64.b64decode(audio_b64), capture_output=True, timeout=30,
                         creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).stdout
    if not raw:
        raise ValueError('audio could not be decoded')
    if time.time() - _MOOD['at'] < 180:   # re-assert the reply's mood with every sentence so nothing in between resets her face
        m, i = MOODS.get(_MOOD['e'], MOODS['neutral'])
        _send('M', bytes([m]) + struct.pack('<f', i))
    _send('A', raw)
    return len(raw) / 2 / 16000.0


def mood(emotion):
    e = str(emotion or '').lower()
    m, i = MOODS.get(e, MOODS['neutral'])
    _MOOD.update(e=e if e in MOODS else 'neutral', at=time.time())
    _send('M', bytes([m]) + struct.pack('<f', i))
    return m


def stop():
    _send('C', b'')


# ---- framing: which Unreal camera the stream shows. full = head to feet (glasses: tilt the head to see her whole body);
# close = head to hips, same eye-level spot (a desktop's life-size view: about 3x the face resolution). topZ / bottomZ: the heights
# (cm) the frame spans at the mentor; the page scales the keyed stream with them (cinema.js).
FRAMES = {'full': {'cam': 'LiveCam', 'topZ': 205, 'bottomZ': -16, 'res': [608, 1080]},
          'close': {'cam': 'LiveCamClose', 'topZ': 192, 'bottomZ': 82, 'res': [608, 1080]}}
CMD_DIR = os.environ.get('SERO_UE_CMD', r'C:\Temp\serocoach_v06\Sero Coach v0.6\models\unreal\SeroMentors\Saved\cmd')
_FRAME = {'name': 'full', 'glasses_at': 0.0}
GLASSES_HOLD = 45   # s: one stream serves every viewer; while the glasses asked for 'full' recently, a desktop page's 'close' waits


def _clean_cmds(keep_s=600):
    """the editor leaves .py/.ran/.out/.done per command: drop old frame commands (13k files piled up on 2026-12-06)"""
    now = time.time()
    try:
        with os.scandir(CMD_DIR) as it:
            for e in it:
                if '_live_frame.' in e.name and now - e.stat().st_mtime > keep_s:
                    try: os.remove(e.path)
                    except OSError: pass
    except OSError:
        pass


def frame(name, client=''):
    """switch the streamed camera (runs in the editor's Play session through the mh_server command folder, ~2 s).
    Returns the frame actually in use: the glasses' 'full' holds for GLASSES_HOLD s against other clients' 'close'."""
    if name not in FRAMES:
        raise ValueError('unknown frame')
    now = time.time()
    if client == 'glasses' and name == 'full':
        _FRAME['glasses_at'] = now
    elif name != 'full' and now - _FRAME['glasses_at'] < GLASSES_HOLD:
        name = 'full'
    cam = FRAMES[name]['cam']
    src = ("import unreal\n"
           "w = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_game_world()\n"
           "c = [x for x in unreal.GameplayStatics.get_all_actors_of_class(w, unreal.CineCameraActor) if x.get_actor_label() == %r] if w else []\n"
           "pc = unreal.GameplayStatics.get_player_controller(w, 0) if w else None\n"
           "if c and pc: pc.set_view_target_with_blend(c[0], 0.0); print('frame -> %s')\n" % (cam, cam))
    os.makedirs(CMD_DIR, exist_ok=True)
    _clean_cmds()
    path = os.path.join(CMD_DIR, '%s_live_frame.py' % time.strftime('%Y%m%d_%H%M%S'))
    with open(path + '.part', 'w', encoding='utf-8') as f:
        f.write(src)
    os.replace(path + '.part', path)
    _FRAME['name'] = name
    return name


def status_ex(host='127.0.0.1'):
    d = status(host); d.update(frame=_FRAME['name'], frames=FRAMES); return d
