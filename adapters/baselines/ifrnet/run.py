import os
import sys

import torch

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "upstream"))
sys.path.insert(0, os.path.dirname(HERE))

import fhb_common
from models.IFRNet_L import Model

CKPT = os.path.join(HERE, "weights", "checkpoints", "IFRNet_large", "IFRNet_L_GoPro.pth")
model = Model()
model.load_state_dict(torch.load(CKPT, map_location="cpu", weights_only=True))
model.eval().cuda()


def interp(i0, i1, ts):
    return [model.inference(i0, i1, i0.new_full((1, 1, 1, 1), t)) for t in ts]


fhb_common.run(interp, multiple=16, rgb=True, method="IFRNet-L GoPro (arbitrary t, fp32)")
