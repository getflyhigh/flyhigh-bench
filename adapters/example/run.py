import argparse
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
p.add_argument("--cost", type=int)
a = p.parse_args()


def between(prev, cur, t):
    return ((1 - t) * prev.astype(np.float32) + t * cur.astype(np.float32) + 0.5).astype(np.uint8)


if a.serve:
    import sys

    w, h = (int(v) for v in a.size.split("x"))
    prev = None
    print("ready", flush=True)
    for line in sys.stdin:
        if line.strip() == "quit":
            break
        cur = np.fromfile(Path(a.serve) / "in.rgba", np.uint8, offset=128).reshape(h, w, 4)
        n = 0
        if prev is not None:
            for j in range(1, a.factor):
                between(prev, cur, j / a.factor).tofile(Path(a.serve) / ("out_%d.rgba" % j))
                n += 1
        prev = cur
        print("ok %d" % n, flush=True)
    sys.exit(0)

frames = sorted(Path(a.inp).glob("*.png"))
if a.cost:
    import time

    pair = [cv2.imread(str(f)) for f in frames[:2]]
    go, stop = Path(a.inp, "go"), Path(a.inp, "stop")
    made = 0

    def source_frame():
        global made
        for j in range(1, a.factor):
            between(pair[made % 2], pair[1 - made % 2], j / a.factor)
        made += 1

    print("ready", flush=True)
    while not go.exists():
        source_frame()
    t0 = time.perf_counter()
    for _ in range(a.cost):
        source_frame()
    print("cost_ms %.4f" % ((time.perf_counter() - t0) * 1000 / a.cost), flush=True)
    while not stop.exists():
        source_frame()
    raise SystemExit(0)
out = Path(a.out)
out.mkdir(parents=True, exist_ok=True)
prev = cv2.imread(str(frames[0]))
for i in range(1, len(frames)):
    cur = cv2.imread(str(frames[i]))
    for j in range(1, a.factor):
        cv2.imwrite(str(out / ("%06d_%d.png" % (i - 1, j))), between(prev, cur, j / a.factor))
    prev = cur
