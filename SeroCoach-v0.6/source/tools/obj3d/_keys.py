import os, sys, warnings
warnings.filterwarnings('ignore')
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'models', 'obj3d', 'TripoSR'))
import torch
from huggingface_hub import hf_hub_download
from omegaconf import OmegaConf
from tsr.system import TSR
cfg_path = hf_hub_download('stabilityai/TripoSR', 'config.yaml'); ck_path = hf_hub_download('stabilityai/TripoSR', 'model.ckpt')
cfg = OmegaConf.load(cfg_path); OmegaConf.resolve(cfg)
m = TSR(cfg)
mk = [k for k in m.state_dict() if k.startswith('image_tokenizer')]
ck = torch.load(ck_path, map_location='cpu'); ckk = [k for k in ck if k.startswith('image_tokenizer')]
print('model', len(mk), mk[:8]); print('ckpt', len(ckk), ckk[:8])
print('MODEL L0', [k for k in mk if '.0.' in k or 'layernorm' in k and 'layers' not in k]); print('CKPT L0', [k for k in ckk if '.0.' in k or 'layernorm' in k and 'layer.' not in k])
print('missing in model', [k for k in ckk if k not in m.state_dict()][:6]); print('missing in ckpt', [k for k in mk if k not in ck][:6])
