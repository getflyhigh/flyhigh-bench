import os
import sys

import torch

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import fhb_common

model = torch.jit.load(os.path.join(HERE, "weights", "film_net_fp32.pt"), map_location="cpu")
model.eval().float().cuda()


def mid(a, b, dt):
    return model(a, b, a.new_full((1, 1), dt)).clamp(0, 1)


def bisect(a, b, depth):
    if depth == 0:
        return []
    m = mid(a, b, 0.5)
    return bisect(a, m, depth - 1) + [m] + bisect(m, b, depth - 1)


def interp(i0, i1, ts):
    n = len(ts) + 1
    if n & (n - 1) == 0:
        return bisect(i0, i1, n.bit_length() - 1)
    return [mid(i0, i1, t) for t in ts]


fhb_common.run(interp, multiple=64, rgb=True, method="FILM film_net Style (PyTorch port, fp32)")
