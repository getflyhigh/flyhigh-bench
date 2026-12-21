import numpy as np

ANCHOR = "anchor-blend"


def _task(frames):
    mse = float(np.mean([255.0**2 / 10 ** (f["psnr"] / 10) for f in frames]))
    lp = [f["lpips_vgg"] for f in frames if f.get("lpips_vgg") is not None]
    return mse, (float(np.mean(lp)) if lp else None)


def compute(data, boot=2000):
    if ANCHOR not in data.rows:
        raise SystemExit("the FHB Score needs %s on the same clips: run it, or join the published scores with --baseline" % ANCHOR)
    board = {t: _task(fr) for t, fr in data.rows[ANCHOR].items()}
    board = {t: v for t, v in board.items() if v[0] > 0 and v[1]}
    splits = sorted({t.split("/")[0] for t in board})
    rng = np.random.default_rng(20261118)
    out = []
    for a, per in data.rows.items():
        vals = {s: {} for s in splits}
        n = 0
        for t, (mb, lb) in board.items():
            if t not in per:
                continue
            m, l = _task(per[t])
            if l is None:
                continue
            f, p = 1 - m / mb, 1 - l / lb
            vals[t.split("/")[0]].setdefault(t.rsplit("@", 1)[0], []).append((f, p, np.sqrt(max(f, 0.0) * max(p, 0.0))))
            n += 1
        if n == 0 or any(not vals[s] for s in splits):
            continue
        clip_means = {s: np.array([np.mean(v, 0) for v in vals[s].values()]) for s in splits}
        split_mean = {s: clip_means[s].mean(0) for s in splits}
        total = np.mean([split_mean[s] for s in splits], 0)
        bs = []
        for _ in range(boot):
            bs.append(np.mean([clip_means[s][rng.integers(0, len(clip_means[s]), len(clip_means[s])), 2].mean() for s in splits]))
        out.append({
            "method": a, "score": 100 * total[2], "lo": 100 * float(np.percentile(bs, 2.5)), "hi": 100 * float(np.percentile(bs, 97.5)),
            "fidelity": 100 * total[0], "perceptual": 100 * total[1], "splits": {s: 100 * split_mean[s][2] for s in splits},
            "tasks": n, "complete": n == len(board),
        })
    out.sort(key=lambda r: (not r["complete"], -r["score"]))
    return out, splits, len(board)


def markdown(data, rows, splits, n_board):
    lines = ["### FHB Score (%d clip-tasks)\n" % n_board,
             "| method | FHB Score [95 %] | fidelity | perceptual | " + " | ".join(splits) + " | |", "|---|---|---|---|" + "---|" * len(splits) + "---|"]
    for r in rows:
        name = data.title(r["method"])
        lines.append("| %s | %.1f [%.1f, %.1f] | %.1f | %.1f | %s | %s |" % (
            "**%s**" % name if r["method"] == data.highlight else name, r["score"], r["lo"], r["hi"], r["fidelity"], r["perceptual"],
            " | ".join("%.1f" % r["splits"][s] for s in splits), "" if r["complete"] else "partial: %d of %d tasks" % (r["tasks"], n_board)))
    lines.append("")
    lines.append("0 = the cross-fade of the two input frames, 100 = the ground truth. Fidelity and perceptual are the two halves the score is the geometric mean of; a method listed as partial did not run every multiplier and is not ranked.")
    return "\n".join(lines)
