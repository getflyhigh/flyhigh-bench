import json
import os
import shutil
import subprocess
import threading
from pathlib import Path

from . import envinfo, perf, run


def answer(p, word):
    for line in p.stdout:
        if line.startswith(word):
            return line.split()
    return None


def batch(cmd, cwd, env, n, log, work, timeout=1800):
    for name in ("go", "stop"):
        (work / name).unlink(missing_ok=True)
    ps = [subprocess.Popen(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=log, text=True) for _ in range(n)]
    guard = threading.Timer(timeout, lambda: [p.kill() for p in ps])
    guard.start()
    try:
        ready = [answer(p, "ready") for p in ps]
        (work / "go").touch()
        each = [answer(p, "cost_ms") if r else None for p, r in zip(ps, ready)]
        (work / "stop").touch()
        for p in ps:
            p.wait()
    finally:
        guard.cancel()
        for name in ("go", "stop"):
            (work / name).unlink(missing_ok=True)
    return [float(e[1]) if e else None for e in each]


def cost(adapter_dirs, task, out_root, factors=(2, 3, 4), frames=2000, procs=(1, 2, 4), reps=2, size=None):
    out_root = Path(out_root).resolve()
    work = out_root / "pair"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    import cv2

    master = task.master_frames()
    for k, idx in enumerate(task.inputs()[:2]):
        if size:
            img = cv2.imread(str(master[idx]))
            shrink = size[0] < img.shape[1]
            cv2.imwrite(str(work / ("%06d.png" % k)), cv2.resize(img, size, interpolation=cv2.INTER_AREA if shrink else cv2.INTER_CUBIC))
        else:
            os.link(master[idx], work / ("%06d.png" % k))
    h, w = cv2.imread(str(work / "000000.png")).shape[:2]
    rows = []
    for ad in adapter_dirs:
        spec, cmd, env = run.load_adapter(ad)
        if not spec.get("cost"):
            print("%-28s no cost mode" % spec["name"], flush=True)
            continue
        ms, batches, unfilled = {}, [], []
        with open(out_root / ("%s.log" % spec["name"]), "wb") as log:
            for f in [f for f in factors if f in spec.get("factors", [2])]:
                best = []
                for rep in range(reps):
                    got = []
                    for n in procs:
                        busy = perf.gpu_busy()
                        if busy:
                            raise SystemExit("GPU not idle before %s x%d: %s" % (spec["name"], f, busy))
                        each = batch(run.isolate(cmd) + ["--in", str(work), "--factor", str(f), "--cost", str(frames)], Path(ad).resolve(), env, n, log, work)
                        if None in each:
                            print("%-28s x%d, %d processes: failed" % (spec["name"], f, n), flush=True)
                            continue
                        v = 1 / sum(1 / x for x in each)
                        got.append((v, n))
                        batches.append({"factor": f, "rep": rep, "processes": n, "each_ms": each, "ms": round(v, 4)})
                    if got:
                        best.append(min(got))
                if best:
                    ms[str(f)] = round(sum(v for v, _ in best) / len(best), 3)
                    more = len(procs) > 1 and any(n == max(procs) for _, n in best)
                    if more:
                        unfilled.append(f)
                    print("%-28s x%d  %8.3f ms per source frame  %s%s" % (spec["name"], f, ms[str(f)], ["%.3f" % v for v, _ in best],
                                                                         "  lowest at %d processes: try more" % max(procs) if more else ""), flush=True)
        if ms:
            rows.append({"adapter": spec["name"], "title": spec.get("title", spec["name"]), "ms": ms, "unfilled": unfilled, "batches": batches})
    res = {"env": envinfo.capture(), "kind": "source", "clip": task.clip, "width": w, "height": h, "frames": frames, "processes": list(procs), "rows": rows}
    (out_root / "cost.json").write_text(json.dumps(res, indent=1))
    return rows
