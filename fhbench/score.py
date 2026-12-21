import json
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

from . import PROTOCOL, __version__, metrics, synth


def _rgb(path):
    im = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if im is None:
        raise FileNotFoundError(path)
    return cv2.cvtColor(im, cv2.COLOR_BGR2RGB)


class AuxCache:

    def __init__(self):
        self.scenes = {}

    def get(self, task, gt_idx, a_idx, b_idx):
        meta = task.meta()
        if meta.get("source") != "synthetic":
            return None
        cache = task.clip_dir / "aux" / ("%06d_%06d_%06d.npz" % (gt_idx, a_idx, b_idx))
        if cache.exists():
            z = np.load(cache)
            return z["mag"], z["occ"], (z["hud"] if z["hud"].size else None)
        if task.clip not in self.scenes:
            self.scenes = {task.clip: synth.scene_from_meta(meta)}
        sc = self.scenes[task.clip]
        mag, occ = synth.aux_maps(sc, float(gt_idx), float(a_idx), float(b_idx))
        hud = synth.hud_mask(sc)
        cache.parent.mkdir(exist_ok=True)
        tmp = cache.with_suffix(".%d.tmp.npz" % os.getpid())
        np.savez_compressed(tmp, mag=mag, occ=occ, hud=hud if hud is not None else np.zeros(0, bool))
        os.replace(tmp, cache)
        return mag, occ, hud


def _done(run_dir, profile):
    meta = Path(run_dir) / "scores.meta.json"
    if not (Path(run_dir) / "scores.jsonl").exists():
        return False
    have = json.loads(meta.read_text())["profile"] if meta.exists() else "full"
    return have == "full" or have == profile


def score_task(run_dir, task, aux, profile="full"):
    run_dir = Path(run_dir)
    out_file = run_dir / "scores.jsonl"
    if _done(run_dir, profile):
        return
    master = task.master_frames()
    lines = []
    for i, j, gt_idx, a_idx, b_idx in task.targets():
        out = _rgb(run_dir / "frames" / ("%06d_%d.png" % (i, j)))
        gt, a, b = _rgb(master[gt_idx]), _rgb(master[a_idx]), _rgb(master[b_idx])
        if out.shape != gt.shape:
            raise ValueError("%s: output %s vs ground truth %s" % (run_dir, out.shape, gt.shape))
        r = {"i": i, "j": j, "t": j / task.factor, "gt": gt_idx}
        r.update(metrics.score_frame(out, gt, a, b, profile))
        maps = aux.get(task, gt_idx, a_idx, b_idx)
        if maps is not None:
            mag, occ, hud = maps
            r["regions"] = metrics.region_sse(out, gt, mag.astype(np.float32), occ, hud)
        lines.append(json.dumps(r))
    out_file.write_text("\n".join(lines) + "\n")


_aux = None


def _one(job):
    global _aux
    if _aux is None:
        _aux = AuxCache()
    d, t, name, profile = job
    score_task(d, t, _aux, profile)
    return "scored %-24s %s" % (name, t.id)


def score(run_root, adapter_names, tasks, jobs=1, profile="full"):
    work = []
    for name in adapter_names:
        for t in tasks:
            d = Path(run_root) / name / t.id.replace("/", "__")
            rj = d / "run.json"
            if rj.exists() and json.loads(rj.read_text())["ok"] and not _done(d, profile):
                work.append((d, t, name, profile))
    if jobs <= 1:
        for w in work:
            print(_one(w), flush=True)
        return
    import multiprocessing as mp
    with ProcessPoolExecutor(jobs, mp_context=mp.get_context("spawn")) as ex:
        for line in ex.map(_one, work):
            print(line, flush=True)
