import os
import sys

import torch

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "upstream"))
sys.path.insert(0, os.path.dirname(HERE))

import fhb_common
from models.IFRNet_L import Model

model = Model()
model.load_state_dict(torch.load(os.path.join(HERE, "weights", "IFRNet_L_Vimeo90K.pth"), map_location="cpu",
                                 weights_only=True))
model.eval().cuda()


def mid(a, b):
    return model.inference(a, b, a.new_full((1, 1, 1, 1), 0.5))


def bisect(a, b, depth):
    if depth == 0:
        return []
    m = mid(a, b)
    return bisect(a, m, depth - 1) + [m] + bisect(m, b, depth - 1)


def interp(i0, i1, ts):
    n = len(ts) + 1
    if n & (n - 1):
        sys.exit("IFRNet-L Vimeo90K adapter supports factors 2 and 4 only (fixed t=0.5 model, recursive 2x)")
    return bisect(i0, i1, n.bit_length() - 1)


fhb_common.run(interp, multiple=16, rgb=True, method="IFRNet-L Vimeo90K (fp32, recursive 2x)")
