import importlib
import os
import sys

import torch

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "upstream"))
sys.path.insert(0, os.path.dirname(HERE))

import cv2

import fhb_common

model = importlib.import_module("networks.AMT-G").Model(corr_radius=3, corr_lvls=4, num_flows=5)
ckpt = torch.load(os.path.join(HERE, "weights", "amt-g.pth"), map_location="cpu", weights_only=True)
model.load_state_dict(ckpt["state_dict"])
model.eval().cuda()


args = fhb_common.parse_args()
h, w = fhb_common.frame_size(args)
SCALE = 1.0 if h * w <= 1280 * 720 else 0.5


def mid(a, b):
    return model(a, b, a.new_full((1, 1, 1, 1), 0.5), scale_factor=SCALE, eval=True)["imgt_pred"]


def bisect(a, b, depth):
    if depth == 0:
        return []
    m = mid(a, b)
    return bisect(a, m, depth - 1) + [m] + bisect(m, b, depth - 1)


def interp(i0, i1, ts):
    n = len(ts) + 1
    if n & (n - 1):
        sys.exit("AMT-G adapter supports factors 2 and 4 only (fixed t=0.5 model, recursive 2x)")
    return bisect(i0, i1, n.bit_length() - 1)


fhb_common.run(interp, multiple=int(16 / SCALE), rgb=True, method=f"AMT-G (Vimeo90K, fp32, recursive 2x, scale {SCALE})")
