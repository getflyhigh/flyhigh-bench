import argparse, os, subprocess, sys, tempfile, json
from pathlib import Path

import cv2
import numpy as np

p = argparse.ArgumentParser()
p.add_argument("--in", dest="inp")
p.add_argument("--out")
p.add_argument("--serve")
p.add_argument("--size")
p.add_argument("--factor", type=int, default=2)
p.add_argument("--timing")
p.add_argument("--flow-scale", type=float, default=1.0)
p.add_argument("--cost", type=int)
a = p.parse_args()

if a.serve:
    w, h = a.size.split("x")
    os.environ.update(FHB_SERVE=a.serve, FHB_W=w, FHB_H=h, FHB_MULT=str(a.factor), FHB_FLOWSCALE_X100=str(round(a.flow_scale * 100)))
    os.execv(os.environ["FHB_LSFG_BIN"], [os.environ["FHB_LSFG_BIN"]])

frames = sorted(Path(a.inp).glob("*.png"))
h, w = cv2.imread(str(frames[0])).shape[:2]
with tempfile.TemporaryDirectory(prefix="fhb_lsfg_") as tmp:
    tin, tout = Path(tmp, "in"), Path(tmp, "out")
    tin.mkdir(); tout.mkdir()
    for i, f in enumerate(frames):
        rgba = cv2.cvtColor(cv2.imread(str(f)), cv2.COLOR_BGR2RGBA)
        with open(tin / ("%06d.dds" % i), "wb") as fh:
            fh.write(b"\0" * 128)
            fh.write(np.ascontiguousarray(rgba).tobytes())
    env = dict(os.environ, FHB_W=str(w), FHB_H=str(h), FHB_N=str(len(frames)), FHB_IN=str(tin), FHB_OUT=str(tout),
               FHB_MULT=str(a.factor), FHB_FLOWSCALE_X100=str(round(a.flow_scale * 100)))
    if a.cost:
        sys.exit(subprocess.run([os.environ["FHB_LSFG_BIN"]], env=dict(env, FHB_COST=str(a.cost), FHB_COST_DIR=str(Path(a.inp).resolve()))).returncode)
    tfile = Path(tmp, "timing.txt")
    if a.timing:
        env["FHB_TIMING"] = str(tfile)
    r = subprocess.run([os.environ["FHB_LSFG_BIN"]], env=env)
    if r.returncode != 0:
        sys.exit("fhb-lsfg failed with %d" % r.returncode)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for i in range(len(frames) - 1):
        for j in range(1, a.factor):
            raw = np.fromfile(tout / ("%06d_%d.raw" % (i, j)), np.uint8)
            img = raw[: w * h * 4].reshape(h, w, 4)
            cv2.imwrite(str(out / ("%06d_%d.png" % (i, j))), cv2.cvtColor(img, cv2.COLOR_RGBA2BGR))
    if a.timing:
        ms = [float(x) for x in tfile.read_text().split()]
        Path(a.timing).write_text(json.dumps({"wall_ms": ms[10:], "method": "presentContext + vkDeviceWaitIdle per input frame (all generated frames of the interval)"}))
