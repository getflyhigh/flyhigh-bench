import os
import sys

import cv2
import torch

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "upstream"))
sys.path.insert(0, os.path.join(HERE, "weights"))
sys.path.insert(0, os.path.dirname(HERE))

import fhb_common
from train_log.IFNet_HDv3 import IFNet

net = IFNet()
sd = torch.load(os.path.join(HERE, "weights", "train_log", "flownet.pkl"), map_location="cpu", weights_only=True)
res = net.load_state_dict({k.replace("module.", ""): v for k, v in sd.items()}, strict=False)
assert not res.missing_keys, res.missing_keys
net.eval().cuda()

args = fhb_common.parse_args()
h, w = fhb_common.frame_size(args)
SCALE = 1.0 if h * w <= 1920 * 1080 else 0.5
SCALE_LIST = [16 / SCALE, 8 / SCALE, 4 / SCALE, 2 / SCALE, 1 / SCALE]


def interp(i0, i1, ts):
    imgs = torch.cat((i0, i1), 1)
    return [net(imgs, t, SCALE_LIST)[2][-1] for t in ts]


fhb_common.run(interp, multiple=max(128, int(128 / SCALE)), rgb=False, method=f"Practical-RIFE 4.26 scale {SCALE}")
