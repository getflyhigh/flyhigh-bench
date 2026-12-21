import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import PROTOCOL, __version__, envinfo


def load_adapter(adapter_dir):
    d = Path(adapter_dir)
    spec = json.loads((d / "adapter.json").read_text())
    local = d / "adapter.local.json"
    loc = json.loads(local.read_text()) if local.exists() else {}
    cmd = list(loc.get("cmd", spec["cmd"]))
    if cmd[0] == "python":
        cmd[0] = sys.executable
    env = dict(os.environ, **spec.get("env", {}), **loc.get("env", {}))
    return spec, cmd, env


def isolate(cmd):
    if os.environ.get("FHB_NO_NETWORK") == "1" and shutil.which("unshare"):
        return ["unshare", "-rn"] + list(cmd)
    return list(cmd)


def run_task(adapter_dir, task, out_root, timeout=3600):
    spec, cmd, env = load_adapter(adapter_dir)
    out = Path(out_root).resolve() / spec["name"] / task.id.replace("/", "__")
    done = out / "run.json"
    if done.exists():
        return json.loads(done.read_text())
    if out.exists():
        shutil.rmtree(out)
    work = out.parent / (out.name + ".input")
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    master = task.master_frames()
    for k, idx in enumerate(task.inputs()):
        os.link(master[idx], work / ("%06d.png" % k))
    frames_dir = out / "frames"
    frames_dir.mkdir(parents=True)
    log = out / "adapter.log"
    t0 = time.time()
    with open(log, "w") as lf:
        r = subprocess.run(
            isolate(cmd) + ["--in", str(work), "--out", str(frames_dir), "--factor", str(task.factor), "--timing", str(out / "timing.json")],
            cwd=Path(adapter_dir).resolve(), env=env, stdout=lf, stderr=subprocess.STDOUT, timeout=timeout,
        )
    wall = time.time() - t0
    shutil.rmtree(work)
    missing = [
        "%06d_%d.png" % (i, j) for i, j, *_ in task.targets() if not (frames_dir / ("%06d_%d.png" % (i, j))).exists()
    ]
    hashes = {p.name: envinfo.sha256_file(p) for p in sorted(frames_dir.glob("*.png"))}
    res = {
        "protocol": PROTOCOL,
        "fhbench": __version__,
        "adapter": spec["name"],
        "task": task.id,
        "returncode": r.returncode,
        "wall_s": round(wall, 2),
        "missing": missing,
        "ok": r.returncode == 0 and not missing,
        "output_sha256": hashes,
    }
    done.write_text(json.dumps(res, indent=1))
    return res


def run(adapter_dir, tasks, out_root):
    out_root = Path(out_root)
    out_root.mkdir(parents=True, exist_ok=True)
    spec, _, _ = load_adapter(adapter_dir)
    meta = out_root / spec["name"] / "adapter_run.json"
    meta.parent.mkdir(parents=True, exist_ok=True)
    meta.write_text(json.dumps({"env": envinfo.capture(), "adapter": envinfo.adapter_fingerprint(adapter_dir)}, indent=1))
    results = []
    for t in tasks:
        if t.factor not in spec.get("factors", [2]):
            continue
        r = run_task(adapter_dir, t, out_root)
        print("%-28s %-40s %s %6.1fs" % (spec["name"], t.id, "ok" if r["ok"] else "FAIL rc=%s missing=%d" % (r["returncode"], len(r["missing"])), r["wall_s"]), flush=True)
        results.append(r)
    return results
