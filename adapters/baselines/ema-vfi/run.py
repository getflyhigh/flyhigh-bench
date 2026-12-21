import os
import sys
import warnings

import cv2
import torch
import torch.nn.functional as F

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "upstream"))
sys.path.insert(0, os.path.dirname(HERE))
warnings.filterwarnings("ignore", category=FutureWarning)

import fhb_common
from config import init_model_config
from model import feature_extractor, flow_estimation

backbone_cfg, multiscale_cfg = init_model_config(F=32, depth=[2, 2, 2, 4, 4])
net = flow_estimation(feature_extractor(**backbone_cfg), **multiscale_cfg)
sd = torch.load(os.path.join(HERE, "weights", "ckpt", "ours_t.pkl"), map_location="cpu", weights_only=True)
net.load_state_dict({k.replace("module.", ""): v for k, v in sd.items()
                     if "module." in k and "attn_mask" not in k and "HW" not in k})
net.eval().cuda()

args = fhb_common.parse_args()
h, w = fhb_common.frame_size(args)
if h * w <= 1280 * 720:
    DS = 1.0
elif h * w <= 2048 * 1080:
    DS = 0.5
else:
    DS = 0.25


def interp(i0, i1, ts):
    imgs = torch.cat((i0, i1), 1)
    af, mf = net.feature_bone(i0, i1)
    if DS != 1.0:
        imgs_d = F.interpolate(imgs, scale_factor=DS, mode="bilinear", align_corners=False)
        afd, mfd = net.feature_bone(imgs_d[:, :3], imgs_d[:, 3:6])
    out = []
    for t in ts:
        if DS == 1.0:
            flow, mask = net.calculate_flow(imgs, t, af, mf)
        else:
            flow, mask = net.calculate_flow(imgs_d, t, afd, mfd)
            flow = F.interpolate(flow, scale_factor=1 / DS, mode="bilinear", align_corners=False) * (1 / DS)
            mask = F.interpolate(mask, scale_factor=1 / DS, mode="bilinear", align_corners=False)
        out.append(net.coraseWarp_and_Refine(imgs, af, flow, mask))
    return out


fhb_common.run(interp, multiple=int(32 / DS), rgb=False, method=f"EMA-VFI ours_t (no TTA, fp32, down_scale {DS})")
