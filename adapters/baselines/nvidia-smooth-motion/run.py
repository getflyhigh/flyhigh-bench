import argparse, json, os, subprocess, sys, tempfile
from pathlib import Path

import cv2
import numpy as np

p = argparse.ArgumentParser()
p.add_argument("--in", dest="inp")
p.add_argument("--out")
p.add_argument("--factor", type=int, default=2)
p.add_argument("--timing")
p.add_argument("--fps", type=float, default=60.0)
p.add_argument("--mode", default="fifo")
p.add_argument("--lead", type=int, default=0)
a = p.parse_args()

if a.factor != 2:
    sys.exit("Smooth Motion makes one frame per interval: x2 only")

frames = sorted(Path(a.inp).glob("*.png"))
h, w = cv2.imread(str(frames[0])).shape[:2]
tmp_root = os.environ.get("FHB_SM_TMP") or ("/dev/shm" if Path("/dev/shm").is_dir() else None)
with tempfile.TemporaryDirectory(prefix="fhb_sm_", dir=tmp_root) as tmp:
    tmp = Path(tmp)
    inputs = []
    with open(tmp / "in.raw", "wb") as fh:
        for f in frames:
            bgra = cv2.cvtColor(cv2.imread(str(f)), cv2.COLOR_BGR2BGRA)
            inputs.append(bgra)
            fh.write(bgra.tobytes())
    order = [0] * a.lead + list(range(len(frames)))
    (tmp / "order.txt").write_text("\n".join(map(str, order)) + "\n")
    cap = tmp / "cap"
    cap.mkdir()
    env = dict(os.environ, FHB_CAP_DIR=str(cap), FHB_CAP_LOG=str(tmp / "layer.log"))
    r = subprocess.run([os.environ["FHB_SM_FEED"], "--wsi", "xlib", "--frames", str(tmp / "in.raw"), "--seq", str(tmp / "order.txt"),
                        "--size", "%dx%d" % (w, h), "--fps", str(a.fps), "--mode", a.mode], env=env)
    if r.returncode != 0:
        sys.exit("feeder failed with %d" % r.returncode)
    rows = [l.split() for l in (cap / "index.txt").read_text().splitlines() if l.strip()]
    if any(int(x[7]) != 44 for x in rows):
        sys.exit("unexpected swapchain format")

    def load(row):
        return np.fromfile(cap / row[8], np.uint8).reshape(h, w, 4)

    real, gens = [], {}
    for row in rows:
        if int(row[9]) > 0:
            real.append(row)
        else:
            gens.setdefault(len(real) - 1, []).append(row)
    if len(real) != len(order):
        sys.exit("%d real presents for %d frames: frame generation did not run" % (len(real), len(order)))
    for k, row in enumerate(real):
        if not np.array_equal(load(row), inputs[order[k]]):
            sys.exit("real present %d differs from input %d" % (k, order[k]))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    stats = {"intervals": len(frames) - 1, "one": 0, "none": 0, "more": 0, "lead_presents": len(gens.get(-1, [])), "real_bit_exact": len(real)}
    for i in range(len(frames) - 1):
        g = gens.get(a.lead + i, [])
        stats["one" if len(g) == 1 else "none" if not g else "more"] += 1
        img = load(g[0]) if g else inputs[i]
        cv2.imwrite(str(out / ("%06d_1.png" % i)), cv2.cvtColor(img, cv2.COLOR_BGRA2BGR))
    print(json.dumps(stats), flush=True)
