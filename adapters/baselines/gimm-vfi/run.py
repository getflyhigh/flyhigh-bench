import dataclasses
import warnings
warnings.filterwarnings("ignore")
import importlib
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["CUPY_CACHE_DIR"] = os.path.join(HERE, ".cupy_cache")
SRC = os.path.join(HERE, "upstream", "src")
WEIGHTS = os.path.join(HERE, "weights")
sys.path.insert(0, SRC)
sys.path.insert(0, os.path.dirname(HERE))

import cupy
import cv2
import torch

if not hasattr(cupy.cuda, "compile_with_cache"):
    cupy.cuda.compile_with_cache = cupy.cuda.compiler._compile_module_with_cache
import yaml
from omegaconf import OmegaConf

import fhb_common

for name, path in (("models", "models"), ("models.generalizable_INR", "models/generalizable_INR")):
    pkg = types.ModuleType(name)
    pkg.__path__ = [os.path.join(SRC, path)]
    sys.modules[name] = pkg

_dataclass = dataclasses.dataclass


def _hashable_dataclass(cls=None, **kw):
    def wrap(c):
        if c.__module__.startswith("models."):
            kw.setdefault("unsafe_hash", True)
        return _dataclass(c, **kw)
    return wrap(cls) if cls is not None else wrap


dataclasses.dataclass = _hashable_dataclass
try:
    configs = importlib.import_module("models.generalizable_INR.configs")
    GIMMVFI_R = importlib.import_module("models.generalizable_INR.gimmvfi_r").GIMMVFI_R
finally:
    dataclasses.dataclass = _dataclass

with open(os.path.join(HERE, "upstream", "configs", "gimmvfi", "gimmvfi_r_arb.yaml")) as f:
    arch = OmegaConf.create(yaml.safe_load(f)["arch"])
arch = OmegaConf.merge(configs.GIMMVFIConfig.create(arch), arch)

cwd = os.getcwd()
os.chdir(WEIGHTS)
try:
    model = GIMMVFI_R(arch)
finally:
    os.chdir(cwd)
ckpt = torch.load(os.path.join(WEIGHTS, "pretrained_ckpt", "gimmvfi_r_arb.pt"), map_location="cpu", weights_only=True)
model.load_state_dict(ckpt["state_dict"], strict=True)
model.eval().cuda()

args = fhb_common.parse_args()
h, w = fhb_common.frame_size(args)
if h * w <= 1280 * 720:
    DS = 1.0
elif h * w <= 2048 * 1080:
    DS = 0.5
else:
    DS = 0.25


def interp(i0, i1, ts):
    xs = torch.cat((i0.unsqueeze(2), i1.unsqueeze(2)), dim=2)
    coords = [(model.sample_coord_input(1, xs.shape[-2:], [t], device=xs.device, upsample_ratio=DS), None)
              for t in ts]
    times = [torch.full((1,), t, device=xs.device) for t in ts]
    return model(xs, coords, t=times, ds_factor=DS)["imgt_pred"]


fhb_common.run(interp, multiple=int(32 / DS), rgb=True, method=f"GIMM-VFI-R (fp32, ds_factor {DS})")
