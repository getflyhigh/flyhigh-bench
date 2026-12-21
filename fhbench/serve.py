import os
import shutil
import statistics
import subprocess
import tempfile
import time
from pathlib import Path

import cv2
import numpy as np

from . import run

HEADER = 128


def _rgba(path):
    return cv2.cvtColor(cv2.imread(str(path), cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGBA)


def _readline(proc, want):
    while True:
        line = proc.stdout.readline()
        if not line:
            raise RuntimeError("adapter exited (code %s) while the harness waited for '%s'" % (proc.poll(), want))
        line = line.decode("utf-8", "replace").strip()
        if line.split(" ")[0] == want:
            return line


def time_adapter(adapter_dir, task, warm=10, timed=120, log=None):
    spec, cmd, env = run.load_adapter(adapter_dir)
    master = task.master_frames()
    idx = task.inputs()
    frames = [_rgba(master[i]) for i in idx]
    h, w = frames[0].shape[:2]
    base = "/dev/shm" if os.path.isdir("/dev/shm") else None
    work = Path(tempfile.mkdtemp(prefix="fhb_serve_", dir=base))
    blank = bytes(HEADER)
    try:
        proc = subprocess.Popen(
            run.isolate(cmd) + ["--serve", str(work), "--factor", str(task.factor), "--size", "%dx%d" % (w, h)],
            cwd=Path(adapter_dir).resolve(), env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log or subprocess.DEVNULL,
        )
        t0 = time.perf_counter()
        _readline(proc, "ready")
        startup = time.perf_counter() - t0
        samples, check, first = [], None, None
        order = list(range(len(frames)))
        seq = order + order[-2:0:-1]
        k = 0
        while len(samples) < warm + timed:
            i = seq[k % len(seq)]
            with open(work / "in.rgba", "wb") as f:
                f.write(blank)
                f.write(frames[i].tobytes())
            t = time.perf_counter()
            proc.stdin.write(b"frame\n")
            proc.stdin.flush()
            n = int(_readline(proc, "ok").split(" ")[1])
            dt = (time.perf_counter() - t) * 1000.0
            if n:
                if first is None:
                    first = dt / n
                samples.append(dt / n)
                if check is None and k < len(order) and k >= 2:
                    out = np.fromfile(work / "out_1.rgba", np.uint8)[: w * h * 4].reshape(h, w, 4)[..., :3]
                    gt = _rgba(master[idx[i - 1] + 1])[..., :3]
                    mse = float(np.mean((out.astype(np.float64) - gt.astype(np.float64)) ** 2))
                    check = 99.0 if mse == 0 else 10 * np.log10(255.0**2 / mse)
            k += 1
        proc.stdin.write(b"quit\n")
        proc.stdin.flush()
        proc.wait(timeout=60)
    finally:
        if proc.poll() is None:
            proc.kill()
        shutil.rmtree(work, ignore_errors=True)
    s = sorted(samples[warm:])
    return {
        "adapter": spec["name"], "n": len(s), "median_ms": statistics.median(s), "p90_ms": s[int(0.9 * (len(s) - 1))],
        "p99_ms": s[int(0.99 * (len(s) - 1))], "min_ms": s[0], "first_frame_ms": first, "startup_s": startup,
        "check_psnr": check, "width": w, "height": h, "factor": task.factor,
    }
