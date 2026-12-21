import json
import statistics
import subprocess
from pathlib import Path

from . import envinfo, run


def gpu_busy():
    import os

    if os.environ.get("FHB_ALLOW_BUSY") == "1":
        return ""
    import time

    util = 0
    for _ in range(30):
        try:
            out = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=20).stdout
            util = max(int(x) for x in out.split())
        except Exception:
            return ""
        if util <= 10:
            return ""
        time.sleep(2)
    return "GPU utilisation %d %%" % util


def perf_serve(adapter_dirs, task, out_root, reps=3):
    from . import serve

    out_root = Path(out_root)
    out_root.mkdir(parents=True, exist_ok=True)
    rows = []
    for ad in adapter_dirs:
        spec, _, _ = run.load_adapter(ad)
        if not spec.get("serve"):
            print("%-24s no stream mode" % spec["name"], flush=True)
            continue
        got = []
        for k in range(reps):
            busy = gpu_busy()
            if busy:
                raise SystemExit("GPU not idle before %s rep %d: %s" % (spec["name"], k, busy))
            with open(out_root / ("%s.rep%d.log" % (spec["name"], k)), "wb") as lf:
                got.append(serve.time_adapter(ad, task, log=lf))
        got.sort(key=lambda r: r["median_ms"])
        row = dict(got[len(got) // 2], medians=[round(r["median_ms"], 3) for r in got])
        rows.append(row)
        print("%-24s median %8.3f ms  p90 %8.3f  p99 %8.3f  first %8.1f  startup %5.1f s  check %.2f dB  %s" % (
            row["adapter"], row["median_ms"], row["p90_ms"], row["p99_ms"], row["first_frame_ms"], row["startup_s"], row["check_psnr"] or 0, row["medians"]), flush=True)
    (out_root / "perf_serve.json").write_text(json.dumps({"env": envinfo.capture(), "task": task.id, "rows": rows}, indent=1))
    return rows


def perf(adapter_dirs, task, out_root, reps=3):
    out_root = Path(out_root)
    rows = []
    for ad in adapter_dirs:
        spec, _, _ = run.load_adapter(ad)
        samples, method = [], None
        for k in range(reps):
            busy = gpu_busy()
            if busy:
                raise SystemExit("GPU not idle before %s rep %d: %s" % (spec["name"], k, busy))
            r = run.run_task(ad, task, out_root / ("rep%d" % k))
            tf = out_root / ("rep%d" % k) / spec["name"] / task.id.replace("/", "__") / "timing.json"
            if not r["ok"] or not tf.exists():
                print("%-24s rep %d: no timing (ok=%s)" % (spec["name"], k, r["ok"]), flush=True)
                continue
            t = json.loads(tf.read_text())
            key = "gpu_ms" if t.get("gpu_ms") else "wall_ms"
            samples += [float(x) for x in t[key]]
            method = "%s: %s" % (key, t.get("method", ""))
        if not samples:
            continue
        s = sorted(samples)
        row = {
            "adapter": spec["name"],
            "n": len(s),
            "median_ms": round(statistics.median(s), 3),
            "p90_ms": round(s[int(0.9 * (len(s) - 1))], 3),
            "min_ms": round(s[0], 3),
            "method": method,
        }
        rows.append(row)
        print("%-24s median %8.3f ms  p90 %8.3f  min %8.3f  n=%d  | %s" % (row["adapter"], row["median_ms"], row["p90_ms"], row["min_ms"], row["n"], method), flush=True)
    (out_root / "perf.json").write_text(json.dumps({"env": envinfo.capture(), "task": task.id, "rows": rows}, indent=1))
    return rows
