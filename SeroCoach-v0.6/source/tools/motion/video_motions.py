"""Licensed 3D motions from generated video: Wan 2.1 text-to-video (Apache-2.0 weights, outputs free for commercial use) films a
person doing each motion -> MediaPipe Pose (Apache-2.0) tracks the 3D joints (video_pose.py, own venv) -> cleaned and smoothed
-> reviewed -> retarget.py -> deps/avatars/motions. Replaces the research-only MoMask clips (gen_ai_motions.py) one by one.

    python video_motions.py                    # every motion in MOTIONS without a video yet (video + tracking)
    python video_motions.py jumping_jacks walk # just these (re-made)
    python video_motions.py --pose-only        # re-run tracking / cleanup on the videos already made
    python video_motions.py --publish walk run # after checking models/motion/video/<id>_check.png: into the app

Output: models/motion/video/<id>.mp4 (3 s, 16 fps, 480x832), models/motion/out_video/<id>.npy + index.json (frames x 22 joints,
HumanML3D order, 20 fps), then (--publish) deps/avatars/motions/<id>.json with source 'video'."""
import gc, json, os, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
VID = os.path.join(PKG, 'models', 'motion', 'video')
OUT = os.path.join(PKG, 'models', 'motion', 'out_video')
WAN = os.path.join(PKG, 'models', 'video', 'wan21_t2v_1.3b')
TENC = os.path.join(PKG, 'models', 'video', 'wan22_ti2v5b')          # same UMT5-XXL text encoder, stored in bf16 (half the download)
VENV_PY = os.path.join(PKG, 'models', 'motion', 'venv_mp', 'Scripts', 'python.exe')
sys.path.insert(0, HERE)
from gen_ai_motions import MOTIONS  # noqa: E402  (same ids, so a video clip replaces its AI clip)

# the film set: one person, whole body in frame, fixed camera, plain studio -> clean tracking
STYLE = ('A realistic full-body video of one adult in a fitted plain grey t-shirt, dark trousers and white sneakers. {act}, '
         'moving continuously from the very first frame to the last. '
         'Filmed in an empty bright studio with a plain light grey wall and floor. Static camera at waist height, the entire body '
         'visible from head to feet at all times, natural fluid human motion, sharp focus.')
# the small video model needs the movement spelled out for moves it confuses (it did tuck jumps for "jumping jacks")
ACT = {
    'jumping_jacks': 'A person does jumping jacks: jumps the feet wide apart while swinging both straight arms up to clap above the head, '
                     'then jumps the feet back together with the arms down at the sides, again and again in a steady rhythm',
    'squats': 'A person does bodyweight squats: bends the knees and pushes the hips back down until the thighs are level, arms reaching '
              'forward, then stands straight up, again and again',
    'lunges': 'A person does forward lunges: takes a long step forward and lowers the back knee towards the floor, then pushes back to '
              'standing, alternating legs',
    'boxing': 'A person shadow boxes in a fighting stance with fists up by the chin, throwing fast straight punches, jabs and hooks with '
              'both arms, bouncing lightly on the feet',
    'walk': 'A person walks forward at a relaxed natural pace, arms swinging gently opposite to the legs',
    'jog': 'A person jogs forward at an easy pace, elbows bent, arms swinging, light springy steps',
    'run': 'A person runs fast, leaning forward slightly, knees lifting high and arms pumping',
    'wave_hello': 'A person raises the right hand above the shoulder and waves it side to side in a friendly hello, smiling',
    'clap': 'A person claps the hands together in front of the chest again and again, applauding',
    'pushups': 'A person in a plank on the floor with straight arms does push-ups: lowers the straight body until the chest nearly '
               'touches the floor, then pushes back up, again and again, seen from the side',
    'situps': 'A person lying on the back with knees bent does sit-ups: curls the upper body up to the knees, then lowers back down, '
              'again and again, seen from the side',
    'jump_rope': 'A person skips with a jump rope, small quick hops on the balls of the feet, wrists turning the rope',
    'dance_hiphop': 'A person dances energetic hip hop, bouncing to the beat with bent knees, rolling shoulders and swinging arms',
    'stretch_arms': 'A person reaches both arms straight up above the head, rises on the toes, stretches tall, then relaxes and repeats',
    'golf_swing': 'A person holding a golf club takes the club back over the shoulder and swings it through in a full golf swing, '
                  'turning the hips and finishing high, then repeats',
    'tennis_forehand': 'A person holding a tennis racket swings a tennis forehand: turns the shoulders, swings the racket forward low to high '
                       'across the body and finishes over the shoulder, then repeats',
    'kick_ball': 'A person steps forward and kicks a football hard with the right foot, the leg swinging through, then steps back and repeats',
    'throw_ball': 'A person throws a ball overhand with the right arm: steps forward with the left foot, arm comes over the shoulder and follows through',
}
NEG = ('camera movement, zoom, panning, cropped body, feet cut off, head cut off, multiple people, extra limbs, deformed hands, '
       'blurry, motion blur, low quality, text, watermark, static image, still frame, distorted body, morphing')
# whole-body moves that travel: let the camera follow side-on so the person stays in frame (root travel comes from the feet)
TRAVEL = {'walk', 'walk_slow', 'jog', 'run', 'walk_back', 'skip', 'limp', 'march', 'tiptoe', 'sad', 'crawl', 'carry_box', 'push_cart',
          'jump_forward', 'cartwheel', 'skateboard', 'ski', 'stairs_up', 'stairs_down', 'open_door'}
SEED = 20261110
FRAMES, STEPS = 49, 25    # 3 s at 16 fps (most moves repeat within it); ~15 min a clip on an 8 GB laptop GPU


def log(*a):
    print(time.strftime('%H:%M:%S'), *a, flush=True)


def prompt_for(mid):
    act = ACT.get(mid) or MOTIONS[mid][0].upper() + MOTIONS[mid][1:]
    if mid in TRAVEL:
        act += ', seen from the side as the camera smoothly tracks alongside'
    return STYLE.format(act=act)


def embed(ids):
    """Text embeddings for every prompt in one pass (the 11 GB text encoder is then freed before the video model loads)."""
    import torch
    from transformers import AutoTokenizer, UMT5EncoderModel
    path = os.path.join(VID, 'embeds.pt'); cache = torch.load(path) if os.path.exists(path) else {}
    want = {mid: prompt_for(mid) for mid in ids}; want['__neg__'] = NEG
    todo = {k: p for k, p in want.items() if cache.get(k, {}).get('text') != p}
    if not todo:
        return cache
    log('encoding', len(todo), 'prompts')
    tok = AutoTokenizer.from_pretrained(os.path.join(TENC, 'tokenizer'))
    enc = UMT5EncoderModel.from_pretrained(os.path.join(TENC, 'text_encoder'), torch_dtype=torch.bfloat16, device_map='auto',
                                           max_memory={0: '7GiB', 'cpu': '4GiB'}, offload_folder=os.path.join(VID, '_offload'),
                                           low_cpu_mem_usage=True)   # mostly on the GPU, the rest from disk: RAM peak ~5 GB, not 12
    with torch.no_grad():
        for k, p in todo.items():
            t = tok([p], padding='max_length', max_length=512, truncation=True, add_special_tokens=True, return_attention_mask=True, return_tensors='pt')
            n = int(t.attention_mask.sum())
            e = enc(t.input_ids.to(enc.device), t.attention_mask.to(enc.device)).last_hidden_state[0, :n].to('cpu', torch.bfloat16)
            cache[k] = {'text': p, 'emb': e}
    del enc; gc.collect(); torch.cuda.empty_cache()
    torch.save(cache, path)
    return cache


def pad(e):
    import torch
    return torch.cat([e, e.new_zeros(512 - len(e), e.shape[1])])[None]   # as WanPipeline.encode_prompt pads


def make_videos(ids, cache):
    import torch
    from diffusers import AutoencoderKLWan, WanPipeline, UniPCMultistepScheduler
    from diffusers.utils import export_to_video
    vae = AutoencoderKLWan.from_pretrained(os.path.join(WAN, 'vae'), torch_dtype=torch.float32)
    pipe = WanPipeline.from_pretrained(WAN, vae=vae, text_encoder=None, torch_dtype=torch.bfloat16)
    pipe.scheduler = UniPCMultistepScheduler.from_config(pipe.scheduler.config, flow_shift=3.0)   # 480p setting
    pipe.to('cuda'); pipe.vae.enable_tiling()
    neg = pad(cache['__neg__']['emb']).to('cuda')
    for mid in ids:
        t = time.time()
        try:
            frames = pipe(prompt_embeds=pad(cache[mid]['emb']).to('cuda'), negative_prompt_embeds=neg, height=832, width=480, num_frames=FRAMES,
                          num_inference_steps=STEPS, guidance_scale=5.0, generator=torch.Generator('cuda').manual_seed(SEED)).frames[0]
            import numpy as np
            np.save(os.path.join(VID, mid + '_frames.npy'), (np.asarray(frames) * 255).round().astype(np.uint8))   # kept until the mp4 is written
            export_to_video(frames, os.path.join(VID, mid + '.mp4'), fps=16)
            os.remove(os.path.join(VID, mid + '_frames.npy'))
            log('video', mid, '%.0fs' % (time.time() - t))
        except Exception as e:
            log('FAILED video', mid, repr(e)[:300]); torch.cuda.empty_cache()
    del pipe; gc.collect(); torch.cuda.empty_cache()


def track(ids):
    subprocess.run([VENV_PY, '-I', os.path.join(HERE, 'video_pose.py'), VID, OUT] + list(ids))


if __name__ == '__main__':
    import warnings; warnings.filterwarnings('ignore')
    os.makedirs(VID, exist_ok=True); os.makedirs(OUT, exist_ok=True)
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    if '--publish' in sys.argv:   # reviewed clips (models/motion/video/<id>_check.png) -> the app, replacing their AI versions
        subprocess.run([sys.executable, os.path.join(HERE, 'retarget.py'), OUT] + args); sys.exit()
    ids = args or [m for m in MOTIONS if not os.path.exists(os.path.join(VID, m + '.mp4'))]
    if '--pose-only' not in sys.argv:
        cache = embed(ids)
        for i in range(0, len(ids), 4):   # track as we go, so a long batch can be reviewed while it runs
            make_videos(ids[i:i + 4], cache); track([m for m in ids[i:i + 4] if os.path.exists(os.path.join(VID, m + '.mp4'))])
    else:
        track(ids if args else [m for m in MOTIONS if os.path.exists(os.path.join(VID, m + '.mp4'))])
