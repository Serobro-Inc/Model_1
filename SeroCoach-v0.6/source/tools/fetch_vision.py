# Download on-device perception libraries + models into C:\Temp\serocoach_deps\vision (offline use; nothing installed system-wide).
#   web\tasks-vision\  MediaPipe Tasks Vision JS bundle + WASM (simulator, and the Android WebView if wanted)
#   models\            .tflite models shared by the simulator (MediaPipe JS) and Android (MediaPipe Tasks Kotlin)
import os, shutil, tarfile, io, json, urllib.request
D = r'C:\Temp\serocoach_deps\vision'; M = os.path.join(D, 'models'); W = os.path.join(D, 'web', 'tasks-vision')
os.makedirs(M, exist_ok=True); os.makedirs(W, exist_ok=True)
def get(url, dst):
    if os.path.exists(dst) and os.path.getsize(dst) > 1000: print('have', os.path.basename(dst)); return
    print('download', url, flush=True)
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'serocoach-fetch'}), timeout=180) as r, open(dst + '.part', 'wb') as f:
        shutil.copyfileobj(r, f, 1 << 20)
    os.replace(dst + '.part', dst); print('  ok %.1f MB' % (os.path.getsize(dst) / 1e6), flush=True)
G = 'https://storage.googleapis.com/mediapipe-models/'
MODELS = {
    'efficientdet_lite0.tflite': G + 'object_detector/efficientdet_lite0/float16/latest/efficientdet_lite0.tflite',   # 80 COCO objects
    'efficientdet_lite2.tflite': G + 'object_detector/efficientdet_lite2/float16/latest/efficientdet_lite2.tflite',   # more accurate
    'efficientnet_lite0.tflite': G + 'image_classifier/efficientnet_lite0/float32/latest/efficientnet_lite0.tflite',  # 1000 ImageNet labels
    'gesture_recognizer.task': G + 'gesture_recognizer/gesture_recognizer/float16/latest/gesture_recognizer.task',    # thumbs up, open palm, ...
    'hand_landmarker.task': G + 'hand_landmarker/hand_landmarker/float16/latest/hand_landmarker.task',
    'pose_landmarker_lite.task': G + 'pose_landmarker/pose_landmarker_lite/float16/latest/pose_landmarker_lite.task',  # posture / exercise reps
    'blaze_face_short_range.tflite': G + 'face_detector/blaze_face_short_range/float16/latest/blaze_face_short_range.tflite',  # presence only, no identity
    'selfie_multiclass_256x256.tflite': G + 'image_segmenter/selfie_multiclass_256x256/float32/latest/selfie_multiclass_256x256.tflite',
    'deeplab_v3.tflite': G + 'image_segmenter/deeplab_v3/float32/latest/deeplab_v3.tflite',  # scene segmentation (road, person, ...)
    'mobilenet_v3_small_embedder.tflite': G + 'image_embedder/mobilenet_v3_small/float32/latest/mobilenet_v3_small.tflite',  # "seen this before" for the user's own objects
    'yamnet.tflite': G + 'audio_classifier/yamnet/float32/latest/yamnet.tflite',  # sounds: sirens, car horn, speech, alarms
}
for n, u in MODELS.items():
    try: get(u, os.path.join(M, n))
    except Exception as e: print('  FAILED', n, e)
# MediaPipe tasks-vision + tasks-audio npm tarballs (JS + wasm)
for pkg in ('tasks-vision', 'tasks-audio'):
    meta = json.loads(urllib.request.urlopen('https://registry.npmjs.org/@mediapipe/' + pkg + '/latest', timeout=60).read())
    tgz = os.path.join(D, '_%s-%s.tgz' % (pkg, meta['version'])); get(meta['dist']['tarball'], tgz)
    out = os.path.join(D, 'web', pkg)
    with tarfile.open(tgz) as tf:
        for m in tf.getmembers():
            if not m.isfile(): continue
            rel = m.name.split('/', 1)[1]
            if rel.endswith(('.js', '.mjs', '.wasm', '.d.ts', '.json')):
                p = os.path.join(out, *rel.split('/')); os.makedirs(os.path.dirname(p), exist_ok=True)
                with tf.extractfile(m) as s, open(p, 'wb') as f: shutil.copyfileobj(s, f)
    print(pkg, meta['version'], 'extracted')
# Tesseract.js (OCR in the simulator; Android uses ML Kit text recognition)
T = os.path.join(D, 'web', 'tesseract'); os.makedirs(T, exist_ok=True)
for n, u in [('tesseract.min.js', 'https://unpkg.com/tesseract.js@5/dist/tesseract.min.js'),
             ('worker.min.js', 'https://unpkg.com/tesseract.js@5/dist/worker.min.js'),
             ('tesseract-core-simd-lstm.wasm.js', 'https://unpkg.com/tesseract.js-core@5/tesseract-core-simd-lstm.wasm.js'),
             ('eng.traineddata.gz', 'https://tessdata.projectnaptha.com/4.0.0_best/eng.traineddata.gz')]:
    try: get(u, os.path.join(T, n))
    except Exception as e: print('  FAILED', n, e)
tot = sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(D) for f in fs)
print('DONE vision deps %.0f MB' % (tot / 1e6))
