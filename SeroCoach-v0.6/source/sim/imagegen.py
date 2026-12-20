"""FREE, OFFLINE image generator for the PC simulator: SDXL-Lightning (ByteDance, OpenRAIL++ - open weights, commercial use
allowed) on the SDXL 1.0 base (Stability AI, OpenRAIL++), run with Hugging Face diffusers on this PC's NVIDIA GPU.

Used for (1) the companion designer's "Generate portrait" and (2) "draw me ..." requests to the coach (server.py).
Files: env SERO_IMAGE_MODEL (folder), else <pkg>/models/image/sdxl (tools: see START HERE), else ../models/image/sdxl.
Needs: pip install torch (CUDA build) diffusers transformers accelerate safetensors. SERO_IMAGE=0 turns it off.

The pipeline loads on first use (~30 s) and is kept; on an 8 GB card it is offloaded part by part (peak ~5.4 GB of VRAM).
One picture at a time (GPU lock). A laptop on battery throttles its GPU hard: ~17 s per picture instead of a few seconds.
Pictures are never written to disk: they go back to the page as a JPEG data URL.
"""
import base64, io, os, re, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
STEPS = 4                      # the 4-step Lightning UNet
SIZE = 1024
# never people who exist: the request is refused before the GPU runs (DESIGN 8: no real person's likeness)
_REAL_PERSON = re.compile(r'(^|\b(of|like|as)\s+)(me|myself|us)\b|\bmy (wife|husband|partner|girlfriend|boyfriend|friend|boss|mum|mom|'
                          r'dad|mother|father|son|daughter|sister|brother|teacher|neighbou?r)\b|\b(president|prime minister|pope|'
                          r'celebrity|actor|actress|singer|rapper|politician|influencer)\b', re.I)
# the only content rule besides real people: nothing sexual involving minors (adult and violent fiction is allowed)
_SEXUAL = re.compile(r'\b(nude|naked|nsfw|sex|sexy|sexual|porn|erotic|lingerie|undress)', re.I)
_MINOR = re.compile(r'\b(child|children|kid|kids|minor|minors|teen|teens|teenager|underage|young girl|young boy|little girl|little boy|'
                    r'schoolgirl|schoolboy|loli|shota|baby|toddler|preteen|\d{1,2}[ -]?(yo|year[ -]old))\b', re.I)

_lock = threading.Lock()
_pipe = None
_load_error = None


def model_dir():
    env = os.environ.get('SERO_IMAGE_MODEL')
    for d in ([env] if env else []) + [os.path.normpath(os.path.join(HERE, '..', '..', 'models', 'image', 'sdxl')),
                                       os.path.normpath(os.path.join(HERE, '..', 'models', 'image', 'sdxl'))]:
        if d and os.path.isfile(os.path.join(d, 'model_index.json')):
            return d
    return None


def available():
    """Model files present + torch and diffusers installed. Cheap: torch (seconds, ~1-2 GB) is only imported to draw, and
    generate() says so clearly when there is no NVIDIA GPU."""
    if os.environ.get('SERO_IMAGE') == '0' or not model_dir():
        return False
    import importlib.util
    return bool(importlib.util.find_spec('torch') and importlib.util.find_spec('diffusers'))


def status():
    return {'available': available(), 'loaded': _pipe is not None, 'error': _load_error, 'model': 'SDXL-Lightning 4-step'}


_last_s = []                                     # seconds per picture, last few (the GPU is much slower on battery)
IDLE_UNLOAD_S = int(os.environ.get('SERO_IMAGE_IDLE_S', '180'))
_last_use = 0.0


def _idle_unloader():
    """The pipeline holds ~7 GB of RAM (offloaded weights) + the CUDA context: free it when nobody asked for a picture lately,
    so the on-device language model and the browser keep their memory. The next picture reloads it (~30 s)."""
    global _pipe
    while True:
        time.sleep(30)
        if _pipe is None or time.time() - _last_use < IDLE_UNLOAD_S:
            continue
        with _lock:
            if _pipe is None or time.time() - _last_use < IDLE_UNLOAD_S:
                continue
            _pipe = None
            import gc
            gc.collect()
            try:
                import torch
                torch.cuda.empty_cache()
            except Exception:
                pass
            print('[imagegen] unloaded after %d s idle' % IDLE_UNLOAD_S, flush=True)


threading.Thread(target=_idle_unloader, daemon=True, name='sero-imagegen-idle').start()


def eta_s():
    base = sum(_last_s) / len(_last_s) if _last_s else 15
    return max(2, int(round(base + (0 if _pipe is not None else 35))))


def _load():
    global _pipe, _load_error
    if _pipe is not None:
        return _pipe
    import torch
    from accelerate import init_empty_weights
    from diffusers import EulerDiscreteScheduler, StableDiffusionXLPipeline, UNet2DConditionModel, AutoencoderKL
    from safetensors.torch import load_file
    d = model_dir()
    t0 = time.time()
    # the fp16 Lightning weights go straight onto the GPU (no fp32 copy of 2.6 B parameters on the CPU first: 79 s -> ~30 s)
    with init_empty_weights():
        unet = UNet2DConditionModel.from_config(UNet2DConditionModel.load_config(os.path.join(d, 'unet')))
    unet.load_state_dict(load_file(os.path.join(d, 'unet', 'sdxl_lightning_4step_unet.safetensors'), device='cuda'), assign=True)
    unet = unet.to('cuda', torch.float16)
    vae = AutoencoderKL.from_pretrained(os.path.join(d, 'vae'), torch_dtype=torch.float16)
    pipe = StableDiffusionXLPipeline.from_pretrained(d, unet=unet, vae=vae, torch_dtype=torch.float16, variant='fp16',
                                                     use_safetensors=True)
    # Lightning needs "trailing" timesteps (ByteDance/SDXL-Lightning model card)
    pipe.scheduler = EulerDiscreteScheduler.from_config(pipe.scheduler.config, timestep_spacing='trailing')
    # all of SDXL on the GPU peaks at ~9.6 GB: on an 8 GB card that spills into shared memory. Offload keeps only the part
    # that is working on the GPU (peak ~5.4 GB), so the 3D mentor and the browser keep their video memory too.
    if torch.cuda.get_device_properties(0).total_memory < 12 * 1024 ** 3:
        pipe.enable_model_cpu_offload()
    else:
        pipe.to('cuda')
    pipe.vae.enable_tiling()
    pipe.set_progress_bar_config(disable=True)
    _pipe, _load_error = pipe, None
    print('[imagegen] SDXL-Lightning loaded in %.1fs' % (time.time() - t0), flush=True)
    return pipe


def prewarm():
    def run():
        global _load_error
        with _lock:
            try:
                _load()
            except Exception as ex:
                _load_error = str(ex)[:300]
                print('[imagegen] load failed: %s' % ex, flush=True)
    threading.Thread(target=run, daemon=True, name='sero-imagegen-prewarm').start()


def check_prompt(prompt):
    """None when the prompt may be drawn, else a short reason."""
    p = str(prompt or '').strip()
    if _SEXUAL.search(p) and _MINOR.search(p):
        return "that isn't something I can draw"
    if _REAL_PERSON.search(p):
        return "I don't draw real people, only fictional characters and things"
    if len(p) < 3:
        return 'tell me what to draw'
    return None


def generate(prompt, seed=None, size=SIZE):
    """(data_url, ms) for one picture. Raises ValueError for a refused prompt, RuntimeError when the GPU model can't run."""
    why = check_prompt(prompt)
    if why:
        raise ValueError(why)
    if not available():
        raise RuntimeError('the free image generator is not installed on this PC')
    import torch
    if not torch.cuda.is_available():
        raise RuntimeError('the image generator needs an NVIDIA graphics card')
    with _lock:
        pipe = _load()
        t0 = time.time()
        g = torch.Generator('cuda').manual_seed(int(seed) if seed is not None else int(time.time() * 1000) % 2 ** 31)
        img = pipe(prompt=str(prompt)[:400], num_inference_steps=STEPS, guidance_scale=0,   # Lightning: no CFG, so no negative
                   width=size, height=size, generator=g).images[0]
        ms = int((time.time() - t0) * 1000)
        _last_s.append(ms / 1000)
        del _last_s[:-3]
        global _last_use
        _last_use = time.time()
    buf = io.BytesIO()
    img.convert('RGB').save(buf, 'JPEG', quality=88)
    return 'data:image/jpeg;base64,' + base64.b64encode(buf.getvalue()).decode(), ms


# ---- "draw me a ..." requests to the coach
_DRAW = re.compile(r'^\s*(?:hey\s+\w+,?\s+)?(?:can you |could you |please |would you )*(?:draw|paint|sketch|illustrate|generate|create|make|show)'
                   r'(?: me)?\s+(?:(?:(?:an?|the|some)\s+)?(?:picture|image|drawing|painting|sketch|illustration|photo)s?\s+(?:of\s+)?)?(?P<what>.{2,200}?)'
                   r'\s*(?:,?\s*please)?[.!?]*\s*$', re.I)
_NEEDS_PICTURE_WORD = re.compile(r'^(generate|create|make|show)$', re.I)


def draw_request(text):
    """The subject of a drawing request ('a cat on a skateboard'), or None. 'make me a coffee' is not one: generate/create/make/
    show only count with an explicit picture word."""
    t = str(text or '').strip()
    m = _DRAW.match(t)
    if not m:
        return None
    verb = re.search(r'(draw|paint|sketch|illustrate|generate|create|make|show)', t, re.I).group(1)
    if _NEEDS_PICTURE_WORD.match(verb) and not re.search(r'\b(picture|image|drawing|painting|sketch|illustration|photo)s?\b', t, re.I):
        return None
    what = m.group('what').strip()
    return what or None


def picture_prompt(what):
    return '%s, detailed digital illustration, vivid colours, soft lighting, high quality' % what
