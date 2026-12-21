import argparse
from pathlib import Path

import cv2
import numpy as np

p = argparse.ArgumentParser()
p.add_argument("kind", choices=["repeat", "blend", "dis"])
p.add_argument("--in", dest="inp", required=True)
p.add_argument("--out", required=True)
p.add_argument("--factor", type=int, default=2)
p.add_argument("--timing")
a = p.parse_args()

frames = sorted(Path(a.inp).glob("*.png"))
out = Path(a.out)
out.mkdir(parents=True, exist_ok=True)
dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM) if a.kind == "dis" else None


def warp(img, flow):
    h, w = flow.shape[:2]
    gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    return cv2.remap(img, gx + flow[..., 0], gy + flow[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


prev = cv2.imread(str(frames[0]))
for i in range(1, len(frames)):
    cur = cv2.imread(str(frames[i]))
    if dis is not None:
        ga, gb = cv2.cvtColor(prev, cv2.COLOR_BGR2GRAY), cv2.cvtColor(cur, cv2.COLOR_BGR2GRAY)
        f01, f10 = dis.calc(ga, gb, None), dis.calc(gb, ga, None)
    for j in range(1, a.factor):
        t = j / a.factor
        if a.kind == "repeat":
            o = prev
        elif a.kind == "blend":
            o = ((1 - t) * prev.astype(np.float32) + t * cur.astype(np.float32) + 0.5).astype(np.uint8)
        else:
            ft0 = -(1 - t) * t * f01 + t * t * f10
            ft1 = (1 - t) * (1 - t) * f01 - t * (1 - t) * f10
            o = ((1 - t) * warp(prev, ft0).astype(np.float32) + t * warp(cur, ft1).astype(np.float32) + 0.5).clip(0, 255).astype(np.uint8)
        cv2.imwrite(str(out / ("%06d_%d.png" % (i - 1, j))), o)
    prev = cur
