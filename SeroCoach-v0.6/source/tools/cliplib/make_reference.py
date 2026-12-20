"""Photoreal reference stills of a mentor (SDXL-Lightning, the simulator's own free image model).

    python make_reference.py gwen [count]   -> clips/<mentor>/ref/ref_<seed>.png

The chosen reference is the first frame of every clip in that mentor's library (same face, suit, pose), so all clips
start and end in the same neutral stance and can be chained."""
import os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'sim'))
import imagegen  # noqa: E402

MENTORS = {
    'gwen': ('full body photograph of a fictional young woman superhero standing straight and facing the camera, arms relaxed at her sides, '
             'friendly calm expression, light blond hair in a ponytail, slim ice crystal tiara, fitted silver-white bodysuit with an ice-blue '
             'chevron across the chest, pale blue knee-high boots, plain light grey studio background, soft even studio lighting, '
             'photorealistic, natural skin texture, 85mm lens, sharp focus, whole figure visible from head to boots'),
}
OUT = os.path.join(HERE, '..', '..', '..', 'clips')


def main(mentor, n):
    prompt = MENTORS[mentor]; d = os.path.join(OUT, mentor, 'ref'); os.makedirs(d, exist_ok=True)
    pipe = imagegen._load()
    import torch
    for i in range(n):
        seed = 1000 + i; t = time.time()
        g = torch.Generator('cuda').manual_seed(seed)
        img = pipe(prompt=prompt, num_inference_steps=imagegen.STEPS, guidance_scale=0, width=768, height=1344, generator=g).images[0]
        p = os.path.join(d, 'ref_%d.png' % seed); img.save(p); print(p, '%.1fs' % (time.time() - t), flush=True)


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'gwen', int(sys.argv[2]) if len(sys.argv) > 2 else 6)
