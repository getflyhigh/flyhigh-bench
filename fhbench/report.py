import json
from collections import defaultdict
from pathlib import Path

import numpy as np

METRICS = [("psnr", 1), ("ssim", 1), ("lpips_alex", -1), ("lpips_vgg", -1), ("dists", -1), ("flip", -1), ("sharpness", 0)]
SEED = 20261116


def load(run_root, adapters, tasks):
    rows = defaultdict(dict)
    for a in adapters:
        for t in tasks:
            f = Path(run_root) / a / t.id.replace("/", "__") / "scores.jsonl"
            if f.exists():
                rows[a][t.id] = [json.loads(x) for x in f.read_text().splitlines() if x]
    return rows


def clip_means(frames):
    out = {}
    for m, _ in METRICS:
        v = [f[m] for f in frames if f.get(m) is not None]
        out[m] = float(np.mean(v)) if v else None
    return out


def boot_ci(values, n=2000):
    v = np.asarray(values, np.float64)
    if len(v) < 2:
        return float(v.mean()), None, None
    idx = np.random.default_rng(SEED).integers(0, len(v), (n, len(v)))
    bs = v[idx].mean(1)
    return float(v.mean()), float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))


def region_psnr(frames_by_task):
    acc = defaultdict(lambda: [0.0, 0])
    for frames in frames_by_task:
        for f in frames:
            for k, (se, n) in f.get("regions", {}).items():
                acc[k][0] += se
                acc[k][1] += n
    return {k: (10 * np.log10(255.0**2 / (se / (3 * n))) if n and se > 0 else None, n) for k, (se, n) in acc.items()}


def group_of(task_id, tags):
    split = task_id.split("/")[0]
    factor = task_id.rsplit("@", 1)[1]
    return [("all", ""), ("split", split), ("factor", factor)] + [("tag", t) for t in tags]


def build(run_root, adapters, tasks, reference=None):
    rows = load(run_root, adapters, tasks)
    tags = {t.id: t.meta().get("tags", []) for t in tasks}
    groups = defaultdict(lambda: defaultdict(dict))
    for a, per in rows.items():
        for tid, frames in per.items():
            for g in group_of(tid, tags[tid]):
                groups[g][a][tid] = clip_means(frames)
    report = {"groups": {}, "regions": {}, "paired": {}}
    for g, per_a in sorted(groups.items()):
        gname = "%s:%s" % g if g[1] else g[0]
        common = set.intersection(*[set(v) for v in per_a.values()]) if per_a else set()
        tab = {}
        for a, per_t in per_a.items():
            tab[a] = {"n_clips": len(common)}
            for m, _ in METRICS:
                vals = [per_t[t][m] for t in sorted(common) if per_t[t][m] is not None]
                tab[a][m] = boot_ci(vals) if vals else None
        report["groups"][gname] = tab
        if reference and reference in per_a:
            pr = {}
            for a in per_a:
                if a == reference:
                    continue
                d = [per_a[a][t]["psnr"] - per_a[reference][t]["psnr"] for t in sorted(common)]
                dl = [per_a[a][t]["lpips_vgg"] - per_a[reference][t]["lpips_vgg"] for t in sorted(common)]
                pr[a] = {"psnr_delta": boot_ci(d), "psnr_wins": int(sum(x > 0 for x in d)), "lpips_vgg_delta": boot_ci(dl), "n": len(d)}
            report["paired"][gname] = pr
    for a, per in rows.items():
        report["regions"][a] = region_psnr(per.values())
    return report


def _fmt(ci, digits=3):
    if ci is None:
        return "-"
    m, lo, hi = ci
    if lo is None:
        return ("%." + str(digits) + "f") % m
    return ("%." + str(digits) + "f [%." + str(digits) + "f, %." + str(digits) + "f]") % (m, lo, hi)


def markdown(report):
    out = []
    for g, tab in report["groups"].items():
        out.append("### %s (clips: %d)\n" % (g, next(iter(tab.values()))["n_clips"]))
        out.append("| method | PSNR | SSIM | LPIPS-alex | LPIPS-vgg | DISTS | FLIP | sharpness |")
        out.append("|---|---|---|---|---|---|---|---|")
        order = sorted(tab, key=lambda a: -(tab[a]["psnr"][0] if tab[a]["psnr"] else -1e9))
        for a in order:
            r = tab[a]
            out.append("| %s | %s | %s | %s | %s | %s | %s | %s |" % (
                a, _fmt(r["psnr"], 2), _fmt(r["ssim"], 4), _fmt(r["lpips_alex"], 4), _fmt(r["lpips_vgg"], 4),
                _fmt(r["dists"], 4), _fmt(r["flip"], 4), _fmt(r["sharpness"], 3)))
        out.append("")
    if report["regions"]:
        keys = sorted({k for v in report["regions"].values() for k in v})
        out.append("### Region PSNR (synthetic clips, pooled)\n")
        out.append("| method | " + " | ".join(keys) + " |")
        out.append("|---|" + "---|" * len(keys))
        for a, v in report["regions"].items():
            out.append("| %s | %s |" % (a, " | ".join("%.2f" % v[k][0] if k in v and v[k][0] else "-" for k in keys)))
        out.append("")
    return "\n".join(out)
