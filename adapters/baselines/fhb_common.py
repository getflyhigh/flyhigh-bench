import argparse
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np
import torch
import torch.nn.functional as F


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--in", dest="inp")
    p.add_argument("--out")
    p.add_argument("--factor", type=int, required=True)
    p.add_argument("--timing", default=None)
    p.add_argument("--serve", default=None)
    p.add_argument("--size", default=None)
    a = p.parse_args()
    if a.factor not in (2, 3, 4):
        sys.exit(f"unsupported factor {a.factor}")
    if not a.serve and not (a.inp and a.out):
        sys.exit("--in and --out are required")
    return a


def frame_size(a):
    if a.serve:
        w, h = a.size.split("x")
        return int(h), int(w)
    return cv2.imread(list_frames(a.inp)[0], cv2.IMREAD_COLOR).shape[:2]


def serve(a, interp, multiple, rgb, device):
    h, w = frame_size(a)
    pad = Padder(h, w, multiple)
    ts = [j / a.factor for j in range(1, a.factor)]
    torch.set_grad_enabled(False)
    proto = sys.stdout
    sys.stdout = sys.stderr
    prev = None
    print("ready", file=proto, flush=True)
    for line in sys.stdin:
        if line.strip() == "quit":
            break
        raw = np.fromfile(os.path.join(a.serve, "in.rgba"), np.uint8, offset=128).reshape(h, w, 4)
        img = raw[..., :3] if rgb else raw[..., 2::-1]
        cur = pad(torch.from_numpy(np.ascontiguousarray(img)).to(device).permute(2, 0, 1).unsqueeze(0).float().div_(255.0))
        n = 0
        if prev is not None:
            for j, o in enumerate(interp(prev, cur, ts), start=1):
                o = pad.crop(o)[0].clamp(0, 1).mul(255.0).round().byte().permute(1, 2, 0)
                if not rgb:
                    o = o.flip(-1)
                out = torch.cat((o, torch.full_like(o[..., :1], 255)), -1).cpu().numpy()
                out.tofile(os.path.join(a.serve, f"out_{j}.rgba"))
                n += 1
        prev = cur
        print(f"ok {n}", file=proto, flush=True)


def list_frames(d):
    names = sorted(n for n in os.listdir(d) if n.endswith(".png"))
    for k, n in enumerate(names):
        if n != f"{k:06d}.png":
            sys.exit(f"input frames are not consecutive at {n}")
    if len(names) < 2:
        sys.exit("need at least two input frames")
    return [os.path.join(d, n) for n in names]


def read_tensor(path, rgb, device):
    img = cv2.imread(path, cv2.IMREAD_COLOR)
    if img is None:
        sys.exit(f"cannot read {path}")
    if rgb:
        img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    t = torch.from_numpy(np.ascontiguousarray(img)).to(device)
    return t.permute(2, 0, 1).unsqueeze(0).float().div_(255.0)


class Padder:
    def __init__(self, h, w, multiple):
        self.h, self.w = h, w
        ph = (multiple - h % multiple) % multiple
        pw = (multiple - w % multiple) % multiple
        self.pad = (0, pw, 0, ph)

    def __call__(self, x):
        if self.pad[1] == 0 and self.pad[3] == 0:
            return x
        return F.pad(x, self.pad, mode="replicate")

    def crop(self, x):
        return x[..., : self.h, : self.w]


def run(interp, multiple, rgb, method, device="cuda"):
    a = parse_args()
    if a.serve:
        return serve(a, interp, multiple, rgb, device)
    os.makedirs(a.out, exist_ok=True)
    frames = list_frames(a.inp)
    ts = [j / a.factor for j in range(1, a.factor)]
    torch.set_grad_enabled(False)

    probe = cv2.imread(frames[0], cv2.IMREAD_COLOR)
    h, w = probe.shape[:2]
    pad = Padder(h, w, multiple)

    pool = ThreadPoolExecutor(4)
    pending = []

    def save(path, arr):
        if not cv2.imwrite(path, arr):
            raise RuntimeError(f"cannot write {path}")

    gpu_ms, wall_ms = [], []
    nxt = pad(read_tensor(frames[0], rgb, device))
    for i in range(len(frames) - 1):
        i0 = nxt
        i1 = pad(read_tensor(frames[i + 1], rgb, device))
        if i1.shape != i0.shape:
            sys.exit(f"frame size changed at {frames[i + 1]}")
        timed = a.timing is not None
        if timed:
            torch.cuda.synchronize()
            e0, e1 = torch.cuda.Event(enable_timing=True), torch.cuda.Event(enable_timing=True)
            w0 = time.perf_counter()
            e0.record()
        outs = interp(i0, i1, ts)
        if timed:
            e1.record()
            torch.cuda.synchronize()
            per = len(ts)
            g, wl = e0.elapsed_time(e1) / per, (time.perf_counter() - w0) * 1000.0 / per
            gpu_ms += [g] * per
            wall_ms += [wl] * per
        for j, o in enumerate(outs, start=1):
            o = pad.crop(o)[0].clamp(0, 1).mul(255.0).round().byte().permute(1, 2, 0).cpu().numpy()
            if rgb:
                o = cv2.cvtColor(o, cv2.COLOR_RGB2BGR)
            pending.append(pool.submit(save, os.path.join(a.out, f"{i:06d}_{j}.png"), np.ascontiguousarray(o)))
        nxt = i1
    for f in pending:
        f.result()
    pool.shutdown()

    if a.timing is not None:
        warm = 10
        with open(a.timing, "w") as f:
            json.dump({"gpu_ms": gpu_ms[warm:], "wall_ms": wall_ms[warm:], "method": method,
                       "note": "per pair, divided evenly over its N-1 phases; first 10 frames dropped as warm-up"}, f)
    if torch.cuda.is_available():
        print(f"{method}: {len(frames) - 1} intervals x {len(ts)} phases, {w}x{h}, "
              f"peak VRAM {torch.cuda.max_memory_allocated() / 2**20:.0f} MiB")
