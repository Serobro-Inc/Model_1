# Soft "tuck" mask for the head skirt (system Python, after `blender -b -P mh_neckmask.py`): closes the front-centre notch of the
# per-vertex mask, adds the whole lower band of the head UVs (the collarbone skirt), blurs -> <export>/<id>/built/neck_push.png
# (0 at the neck, 1 over the skirt) for cmd/neckmask_mat.py, which offsets those vertices inward under the garment.
#   python mh_neckpush.py [id]
import sys, cv2, numpy as np
D = 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/export/%s/built/' % ((sys.argv[1:] or ['nova'])[0])
hid = (cv2.imread(D + 'neck_mask.png', 0) < 128).astype(np.uint8); H = hid.shape[0]
hid = cv2.morphologyEx(hid, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (181, 121)))
hid[int(0.872 * H):, :] = 1
push = np.clip(cv2.GaussianBlur(hid.astype(np.float32), (0, 0), 12) * 1.5, 0, 1)
cv2.imwrite(D + 'neck_push.png', (push * 255).astype(np.uint8)); print('neck_push.png mean %.3f' % push.mean())
