import json
from pathlib import Path

import numpy as np

SURFACE, INK, INK2, MUTED, GRID, AXIS = "#fcfcfb", "#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#c3c2b7"
HIGHLIGHT, OTHER, ANCHOR = "#2a78d6", "#898781", "#c3c2b7"
METRICS = [("psnr", "PSNR, dB", 1, "%.2f"), ("ssim", "SSIM", 1, "%.4f"), ("lpips_alex", "LPIPS-alex", -1, "%.4f"),
           ("lpips_vgg", "LPIPS-vgg", -1, "%.4f"), ("dists", "DISTS", -1, "%.4f"), ("flip", "FLIP", -1, "%.4f"),
           ("sharpness", "sharpness", 0, "%.3f")]
REGIONS = [("hud", "static overlay"), ("m0-4", "motion under 4 px"), ("m4-16", "motion 4 to 16 px"), ("m16-48", "motion 16 to 48 px"),
           ("m48+", "motion over 48 px"), ("occ0", "visible in both inputs"), ("occ1", "hidden in one input")]


class Data:

    def __init__(self, content_root, runs_root, highlight=None, baselines=()):
        from . import tasks

        self.rows, self.meta, self.tags, self.dropped = {}, {}, {}, []
        local = {}
        for cj in Path(content_root).glob("*/*/clip.json"):
            m = json.loads(cj.read_text())
            name = "%s/%s" % (cj.parent.parent.name, cj.parent.name)
            self.tags[name] = m.get("tags", [])
            local[name] = m.get("frames_sha256") or (tasks.fingerprint(cj.parent) if (cj.parent / "frames").is_dir() else None)
        self._load(Path(runs_root), None)
        for b in baselines:
            b = Path(b)
            same = set()
            for cj in (b.parent / "content").glob("*/*/clip.json"):
                name = "%s/%s" % (cj.parent.parent.name, cj.parent.name)
                h = json.loads(cj.read_text()).get("frames_sha256")
                if h and local.get(name) == h:
                    same.add(name)
                elif name in local:
                    self.dropped.append(name)
            self._load(b, same)
        self.highlight = highlight if highlight in self.rows else None

    def _load(self, runs_root, only_clips):
        override = runs_root / "methods.json"
        override = json.loads(override.read_text()) if override.exists() else {}
        for d in sorted(p for p in runs_root.iterdir() if p.is_dir()):
            if d.name in self.rows:
                continue
            per = {}
            for f in d.glob("*/scores.jsonl"):
                task = f.parent.name.replace("__", "/", 1)
                if only_clips is None or task.rsplit("@", 1)[0] in only_clips:
                    per[task] = [json.loads(x) for x in f.read_text().splitlines() if x]
            if not per:
                continue
            spec = {}
            if (d / "adapter_run.json").exists():
                spec = json.loads((d / "adapter_run.json").read_text())["adapter"]["spec"]
            spec = dict(spec, **override.get(d.name, {}))
            self.rows[d.name] = per
            self.meta[d.name] = {"title": spec.get("title", d.name), "kind": spec.get("kind", "anchor" if d.name.startswith("anchor-") else "method")}

    def title(self, a):
        return self.meta[a]["title"]

    def colour(self, a):
        return HIGHLIGHT if a == self.highlight else ANCHOR if self.meta[a]["kind"] == "anchor" else OTHER

    def splits(self):
        return sorted({t.split("/")[0] for per in self.rows.values() for t in per})

    def factors(self, split):
        return sorted({int(t.rsplit("@x", 1)[1]) for per in self.rows.values() for t in per if t.startswith(split + "/")})

    def tasks(self, split, factor):
        return lambda t: t.startswith(split + "/") and t.endswith("@x%d" % factor)

    def per_clip(self, a, metric, ok):
        out = {}
        for t, frames in self.rows[a].items():
            if ok(t):
                v = [f[metric] for f in frames if f.get(metric) is not None]
                if v:
                    out[t] = float(np.mean(v))
        return out

    def ci(self, values):
        v = np.asarray(values, float)
        if len(v) < 2:
            return float(v.mean()), float(v.mean()), float(v.mean())
        bs = v[np.random.default_rng(20261117).integers(0, len(v), (4000, len(v)))].mean(1)
        return float(v.mean()), float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))

    def table(self, metric, ok):
        per = {a: self.per_clip(a, metric, ok) for a in self.rows}
        per = {a: v for a, v in per.items() if v}
        if not per:
            return {}, 0, {}
        common = sorted(set.intersection(*[set(v) for v in per.values()]))
        if not common:
            return {}, 0, {}
        vals = {a: [v[t] for t in common] for a, v in per.items()}
        return {a: self.ci(v) for a, v in vals.items()}, len(common), vals

    def region(self, a, ok, key):
        se = n = 0.0
        for t, frames in self.rows[a].items():
            if ok(t):
                for f in frames:
                    r = f.get("regions", {}).get(key)
                    if r:
                        se += r[0]
                        n += r[1]
        return 10 * np.log10(255.0**2 / (se / (3 * n))) if n and se > 0 else None


TINT = "#e7f0fc"
W_IN, PAD, NAME_W, ROW_H = 12.0, 0.45, 2.9, 0.42
HEAD_H, FOOT_H = 1.25, 0.62


def _plt():
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({
        "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE, "font.family": "DejaVu Sans",
        "font.size": 10.5, "text.color": INK, "axes.labelcolor": INK2, "xtick.color": MUTED, "ytick.color": MUTED,
        "axes.edgecolor": AXIS, "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False, "figure.dpi": 150,
    })
    return matplotlib, plt


class Sheet:

    def __init__(self, plt, n_rows, title, subtitle, note=None, body_h=None, header_row=True):
        self.plt, self.n = plt, n_rows
        self.top = HEAD_H + (ROW_H if header_row else 0.0)
        self.body = body_h if body_h is not None else ROW_H * n_rows
        self.h = self.top + self.body + FOOT_H + (0.25 if note else 0.0)
        self.fig = plt.figure(figsize=(W_IN, self.h))
        self.ax = self.fig.add_axes([0, 0, 1, 1])
        self.ax.set_xlim(0, W_IN)
        self.ax.set_ylim(self.h, 0)
        self.ax.axis("off")
        self.left, self.right = PAD, W_IN - PAD
        self.text(self.left, 0.5, title, size=16, weight="bold")
        self.text(self.left, 0.88, subtitle, size=10.5, colour=INK2)
        if note:
            self.text(self.left, self.h - 0.3, note, size=8.5, colour=MUTED)
        if header_row:
            self.line(self.left, self.right, self.top, AXIS, 1.0)

    def text(self, x, y, s, size=10.5, colour=INK, weight="normal", ha="left", va="center"):
        self.ax.text(x, y, s, fontsize=size, color=colour, fontweight=weight, ha=ha, va=va)

    def line(self, x0, x1, y, colour=GRID, lw=0.6, z=1):
        self.ax.plot([x0, x1], [y, y], color=colour, lw=lw, zorder=z, solid_capstyle="butt")

    def vline(self, x, y0, y1, colour=GRID, lw=0.6, z=0):
        self.ax.plot([x, x], [y0, y1], color=colour, lw=lw, zorder=z)

    def head(self, x, s, ha="left"):
        self.text(x, HEAD_H + ROW_H / 2, s, size=9.5, colour=INK2, ha=ha)

    def row_y(self, i):
        return self.top + ROW_H * i

    def rows(self, d, order, partial=()):
        self.head(self.left, "method")
        style = []
        for i, a in enumerate(order):
            y = self.row_y(i)
            hl = a == d.highlight
            if hl:
                self.ax.add_patch(self.plt.Rectangle((self.left, y), self.right - self.left, ROW_H, color=TINT, lw=0, zorder=0))
                self.ax.add_patch(self.plt.Rectangle((self.left, y), 0.055, ROW_H, color=HIGHLIGHT, lw=0, zorder=1))
            if i:
                self.line(self.left, self.right, y)
            ink = MUTED if (d.meta[a]["kind"] == "anchor" or a in partial) else INK
            weight = "bold" if hl else "normal"
            self.text(self.left + 0.2, y + ROW_H / 2, d.title(a) + ("  (partial)" if a in partial else ""), colour=ink, weight=weight)
            style.append((ink, weight))
        self.line(self.left, self.right, self.row_y(len(order)), AXIS, 1.0)
        return style

    def bar(self, x0, x1, i, colour):
        y, hgt = self.row_y(i) + 0.11, ROW_H - 0.22
        if x1 - x0 < 0.02:
            return
        r = min(0.07, (x1 - x0) / 2)
        from matplotlib.patches import FancyBboxPatch

        self.ax.add_patch(FancyBboxPatch((x0, y), x1 - x0, hgt, boxstyle="round,pad=0,rounding_size=%.3f" % r, color=colour, lw=0, zorder=2))
        self.ax.add_patch(self.plt.Rectangle((x0, y), min(r, x1 - x0), hgt, color=colour, lw=0, zorder=2))

    def scale(self, x0, x1, lo, hi, ticks, fmt="%g", log=False):
        if log:
            f = lambda v: x0 + (np.log10(v) - np.log10(lo)) / (np.log10(hi) - np.log10(lo)) * (x1 - x0)
        else:
            f = lambda v: x0 + (v - lo) / (hi - lo) * (x1 - x0)
        y0, y1 = self.top, self.top + self.body
        for t in ticks:
            self.vline(f(t), y0, y1)
            self.text(f(t), y1 + 0.2, fmt % t, size=8.5, colour=MUTED, ha="center")
        return f

    def save(self, path):
        self.fig.savefig(path, metadata={"Software": None})
        self.plt.close(self.fig)
        return path.name


def _ticks(lo, hi, n=5):
    span = hi - lo
    step = 10 ** np.floor(np.log10(span / n))
    for m in (1, 2, 2.5, 5, 10):
        if span / (step * m) <= n + 1:
            step *= m
            break
    t0 = np.ceil(lo / step) * step
    return [float(round(v, 10)) for v in np.arange(t0, hi + step * 0.001, step)]


def _dots(sh, d, order, tab, x0, x1, fmt, style, value_x, zero=None):
    lo, hi = min(v[1] for v in tab.values()), max(v[2] for v in tab.values())
    if zero is not None:
        lo, hi = min(lo, zero), max(hi, zero)
    pad = 0.06 * ((hi - lo) or 1.0)
    f = sh.scale(x0, x1, lo - pad, hi + pad, _ticks(lo, hi))
    if zero is not None:
        sh.vline(f(zero), sh.top, sh.top + sh.body, INK2, 1.0, 1)
    for i, a in enumerate(order):
        m, l, h = tab[a]
        y = sh.row_y(i) + ROW_H / 2
        c = d.colour(a)
        sh.ax.plot([f(l), f(h)], [y, y], color=c, lw=3.2, alpha=0.45, zorder=2, solid_capstyle="round")
        sh.ax.plot([f(m)], [y], "o", ms=8.5, color=c, mec=SURFACE, mew=1.6, zorder=3)
        sh.text(value_x, y, fmt % m, colour=style[i][0], weight=style[i][1], ha="right")


def score_card(d, plt, out):
    from . import fhbscore

    if fhbscore.ANCHOR not in d.rows:
        return None
    rows, splits, n_board = fhbscore.compute(d)
    if not rows:
        return None
    order = [r["method"] for r in rows]
    partial = {r["method"] for r in rows if not r["complete"]}
    sh = Sheet(plt, len(rows), "FHB Score",
               "%d clip-tasks. 0 = the cross-fade of the two input frames, 100 = the ground truth. Line: 95 %% interval over clips." % n_board,
               "Geometric mean of fidelity (squared error removed) and perceptual (LPIPS removed) per clip-task, averaged per split, then over splits. Speed is not part of it.")
    style = sh.rows(d, order, partial)
    cols = ["fidelity", "perceptual"] + splits
    col_w = 1.05
    x_cols = [sh.right - 0.15 - col_w * (len(cols) - 1 - i) for i in range(len(cols))]
    x0 = sh.left + NAME_W
    x_val = x_cols[0] - col_w - 0.05
    x1 = x_val - 0.75
    f = sh.scale(x0, x1, 0, 100, [0, 25, 50, 75, 100])
    sh.head(x0, "FHB Score")
    for x, c in zip(x_cols, cols):
        sh.head(x, c, ha="right")
    for i, r in enumerate(rows):
        y = sh.row_y(i) + ROW_H / 2
        a = r["method"]
        sh.bar(x0, f(max(r["score"], 0.0)), i, ANCHOR if a in partial else d.colour(a))
        sh.ax.plot([f(max(r["lo"], 0)), f(max(r["hi"], 0))], [y, y], color=INK, lw=1.0, zorder=3)
        sh.text(x_val, y, "%.1f" % r["score"], colour=style[i][0], weight="bold" if a == d.highlight else "normal", ha="right", size=11.5)
        for x, c in zip(x_cols, cols):
            sh.text(x, y, "%.1f" % (r[c] if c in r else r["splits"][c]), colour=style[i][0], weight=style[i][1], ha="right")
    return sh.save(out / "fhb_score.png")


def summary(d, plt, out, split, factor, perf_file=None):
    ok = d.tasks(split, factor)
    cols = [("psnr", "PSNR, dB", "%.2f"), ("ssim", "SSIM", "%.4f"), ("lpips_vgg", "LPIPS-vgg", "%.4f"), ("dists", "DISTS", "%.4f"),
            ("flip", "FLIP", "%.4f"), ("sharpness", "sharpness", "%.3f")]
    tabs = {k: d.table(k, ok)[0] for k, _, _ in cols}
    tab, n, _ = d.table("psnr", ok)
    if not tab:
        return None
    cols = [c for c in cols if tabs[c[0]]]
    sp, where = {}, ""
    if perf_file:
        perf = json.loads(Path(perf_file).read_text())
        sp = {r["adapter"]: r["median_ms"] for r in perf["rows"]}
        where = perf["env"]["gpu"].split(",")[0].replace("NVIDIA GeForce ", "")
    order = sorted(tab, key=lambda a: -tab[a][0])
    note = "Mean over clips. Higher is better for PSNR and SSIM, lower for LPIPS, DISTS and FLIP; sharpness is 1 when as sharp as the ground truth."
    sh = Sheet(plt, len(order), "Results, %s split, x%d" % (split, factor), "%d clip%s, sorted by PSNR." % (n, "" if n == 1 else "s") + (" GPU ms: per generated frame on the %s, each method's own timer." % where if sp else ""), note)
    style = sh.rows(d, order)
    heads = [c[1] for c in cols] + (["GPU ms"] if sp else [])
    x0 = sh.left + NAME_W + 0.3
    step = (sh.right - 0.15 - x0) / len(heads)
    xs = [x0 + step * (i + 1) for i in range(len(heads))]
    for x, h in zip(xs, heads):
        sh.head(x, h, ha="right")
    for i, a in enumerate(order):
        y = sh.row_y(i) + ROW_H / 2
        for x, (k, _, fmt) in zip(xs, cols):
            v = tabs[k].get(a)
            sh.text(x, y, fmt % v[0] if v else "", colour=style[i][0], weight=style[i][1], ha="right")
        if sp:
            v = sp.get(a)
            sh.text(xs[-1], y, "" if v is None else ("%.2f" if v < 10 else "%.1f" if v < 100 else "%.0f") % v, colour=style[i][0], weight=style[i][1], ha="right")
    return sh.save(out / ("%s_x%d_summary.png" % (split, factor)))


def quality(d, plt, out, split, factor, metric):
    key, label, sign, fmt = next(m for m in METRICS if m[0] == metric)
    tab, n, _ = d.table(key, d.tasks(split, factor))
    if not tab:
        return None
    order = sorted(tab, key=lambda a: tab[a][0] if sign == -1 else -tab[a][0])
    better = "higher is better" if sign == 1 else "lower is better"
    sh = Sheet(plt, len(order), "%s, %s split, x%d" % (label.split(",")[0], split, factor),
               "%d clip%s. Dot: mean over clips. Line: 95 %% bootstrap interval over clips. %s." % (n, "" if n == 1 else "s", better.capitalize()))
    style = sh.rows(d, order)
    x0, x_val = sh.left + NAME_W + 0.2, sh.right - 0.15
    sh.head(x0, label)
    _dots(sh, d, order, tab, x0, x_val - 1.0, fmt, style, x_val)
    return sh.save(out / ("%s_x%d_%s.png" % (split, factor, key)))


def difference(d, plt, out, split, factor):
    if not d.highlight:
        return None
    _, n, per = d.table("psnr", d.tasks(split, factor))
    if d.highlight not in per:
        return None
    tab = {a: d.ci(np.array(per[d.highlight]) - np.array(v)) for a, v in per.items() if a != d.highlight}
    order = sorted(tab, key=lambda a: -tab[a][0])
    me = d.title(d.highlight)
    hl, d.highlight = d.highlight, None
    sh = Sheet(plt, len(order), "%s against each method: PSNR, %s split, x%d" % (me, split, factor),
               "%d clip%s, paired per clip. Right of the line: %s is ahead. An interval that crosses the line is a tie." % (n, "" if n == 1 else "s", me))
    style = sh.rows(d, order)
    x0, x_val = sh.left + NAME_W + 0.2, sh.right - 0.15
    sh.head(x0, "PSNR of %s minus PSNR of the method, dB" % me)
    _dots(sh, d, order, tab, x0, x_val - 1.0, "%+.2f", style, x_val, zero=0.0)
    d.highlight = hl
    return sh.save(out / ("%s_x%d_difference.png" % (split, factor)))


def _heat(sh, d, order, cols, values, fmt, best_high, style, x0):
    import matplotlib

    cmap = matplotlib.colors.LinearSegmentedColormap.from_list("seq", ["#f3f7fd", "#cde2fb", "#86b6ef", "#3987e5", "#1c5cab"])
    step = (sh.right - x0) / len(cols)
    for j, c in enumerate(cols):
        sh.text(x0 + step * (j + 0.5), HEAD_H + ROW_H / 2, c, size=9, colour=INK2, ha="center")
        col = [values[a][j] for a in order]
        have = sorted((v for v in col if v is not None), reverse=best_high[j])
        for i, v in enumerate(col):
            if v is None:
                continue
            q = 1.0 - have.index(v) / max(len(have) - 1, 1)
            sh.ax.add_patch(sh.plt.Rectangle((x0 + step * j + 0.03, sh.row_y(i) + 0.03), step - 0.06, ROW_H - 0.06, color=cmap(q), lw=0, zorder=1))
            sh.text(x0 + step * (j + 0.5), sh.row_y(i) + ROW_H / 2, fmt[j] % v, colour="#ffffff" if q > 0.72 else INK, weight=style[i][1], ha="center", size=10)


def regions(d, plt, out, split, factor):
    ok = d.tasks(split, factor)
    have = [(k, name) for k, name in REGIONS if any(d.region(a, ok, k) is not None for a in d.rows)]
    if not have:
        return None
    vals = {a: [d.region(a, ok, k) for k, _ in have] for a in d.rows}
    order = sorted((a for a in vals if any(v is not None for v in vals[a])), key=lambda a: -np.mean([v for v in vals[a] if v is not None]))
    sh = Sheet(plt, len(order), "PSNR by region, %s split, x%d" % (split, factor),
               "dB. Squared error pooled over the pixels of each region; motion and occlusion are known per pixel. Darker = better in its column.")
    style = sh.rows(d, order)
    names = [n.replace("motion ", "motion\n").replace(" in ", "\nin ").replace("static ", "static\n") for _, n in have]
    _heat(sh, d, order, names, vals, ["%.1f"] * len(have), [True] * len(have), style, sh.left + NAME_W)
    return sh.save(out / ("%s_x%d_regions.png" % (split, factor)))


def ranks(d, plt, out, split, factor):
    ok = d.tasks(split, factor)
    cols, mat, ads = [], [], None
    for key, label, sign, _ in METRICS:
        tab, _, _ = d.table(key, ok)
        if len(tab) < 2:
            continue
        ads = ads or sorted(tab)
        if set(tab) != set(ads):
            continue
        o = sorted(ads, key=(lambda a: -tab[a][0]) if sign == 1 else (lambda a: tab[a][0]) if sign == -1 else (lambda a: abs(tab[a][0] - 1)))
        cols.append(label.split(",")[0])
        mat.append([o.index(a) + 1 for a in ads])
    if len(cols) < 2:
        return None
    vals = {a: [mat[j][i] for j in range(len(cols))] for i, a in enumerate(ads)}
    order = sorted(ads, key=lambda a: np.mean(vals[a]))
    sh = Sheet(plt, len(order), "Rank under each metric, %s split, x%d" % (split, factor),
               "1 = best under that metric. Rows ordered by mean rank. Sharpness ranks by distance to 1. Darker = better.")
    style = sh.rows(d, order)
    _heat(sh, d, order, cols, vals, ["%d"] * len(cols), [False] * len(cols), style, sh.left + NAME_W)
    return sh.save(out / ("%s_x%d_ranks.png" % (split, factor)))


def _panel(sh, x0, x1, y0, y1):
    ax = sh.fig.add_axes([x0 / W_IN, 1 - y1 / sh.h, (x1 - x0) / W_IN, (y1 - y0) / sh.h])
    ax.grid(True, color=GRID, lw=0.6)
    ax.set_axisbelow(True)
    ax.tick_params(length=0, labelsize=9)
    return ax


def factors(d, plt, out, split):
    fs = d.factors(split)
    if len(fs) < 2:
        return None
    sh = Sheet(plt, 0, "PSNR and LPIPS by multiplier, %s split" % split,
               "Mean over clips and over all generated phases. A higher multiplier means a lower input frame rate for the same output.",
               body_h=5.4, header_row=False)
    half = (sh.right - sh.left) / 2
    for p, (key, label) in enumerate([("psnr", "PSNR, dB (higher is better)"), ("lpips_vgg", "LPIPS-vgg (lower is better)")]):
        x0 = sh.left + half * p + 0.45
        ax = _panel(sh, x0, x0 + half - 2.6, sh.top + 0.1, sh.top + sh.body - 0.2)
        ends = []
        for a in d.rows:
            ys = [np.mean(list(v.values())) if (v := d.per_clip(a, key, d.tasks(split, f))) else np.nan for f in fs]
            if np.isnan(ys).any():
                continue
            hl = a == d.highlight
            ax.plot(fs, ys, "-o", color=d.colour(a), lw=2.6 if hl else 1.5, ms=6.5 if hl else 5, mec=SURFACE, mew=1.2, zorder=4 if hl else 3)
            ends.append((ys[-1], a))
        ax.set_xticks(fs)
        ax.set_xticklabels(["x%d" % f for f in fs])
        ax.set_xlim(fs[0] - 0.15, fs[-1] + 0.15)
        ax.set_ylabel(label, fontsize=9.5)
        ends.sort(reverse=True)
        lo, hi = ax.get_ylim()
        slots = np.linspace(hi - 0.03 * (hi - lo), lo + 0.03 * (hi - lo), len(ends)) if len(ends) > 1 else [ends[0][0]]
        for (yv, a), ys_ in zip(ends, slots):
            ax.annotate(d.title(a), (fs[-1], yv), xytext=(fs[-1] + 0.42, ys_), fontsize=9, va="center", annotation_clip=False,
                        color=INK if a == d.highlight or d.meta[a]["kind"] != "anchor" else MUTED, fontweight="bold" if a == d.highlight else "normal",
                        arrowprops=dict(arrowstyle="-", color=AXIS, lw=0.7, shrinkA=3, shrinkB=3, relpos=(0, 0.5)))
    return sh.save(out / ("%s_factors.png" % split))


def speed(d, plt, out, perf_file, split, factor):
    perf = json.loads(Path(perf_file).read_text())
    sp = {r["adapter"]: r for r in perf["rows"] if r["adapter"] in d.rows}
    if not sp:
        return []
    order = sorted(sp, key=lambda a: sp[a]["median_ms"])
    r0 = sp[order[0]]
    where = "%dx%d, x%d, %s" % (r0["width"], r0["height"], r0["factor"], perf["env"]["gpu"].split(",")[0])
    gpu = perf.get("kind") == "gpu"
    sub = ("Median of each method's own GPU timer; frames stay on the GPU. Log scale." if gpu else
           "Stream mode, timed by the harness: frame in from CPU memory, generated frame back. Median; line to the 99th percentile. Log scale.")
    note = ("The timers differ between methods (listed in the speed file): read orders of magnitude, not percent." if gpu else
            "Includes upload and readback through each adapter's own transfer code.")
    sh = Sheet(plt, len(order), ("GPU time" if gpu else "Time") + " per generated frame, %s" % where, sub, note)
    style = sh.rows(d, order)
    x0, x_val = sh.left + NAME_W + 0.2, sh.right - 0.15
    sh.head(x0, "ms per generated frame")
    lo = 10 ** np.floor(np.log10(min(r["median_ms"] for r in sp.values()) * 0.7))
    hi = max(r["p99_ms"] for r in sp.values()) * 1.6
    ticks = [10.0**e for e in range(int(np.log10(lo)), int(np.floor(np.log10(hi))) + 1)]
    f = sh.scale(x0, x_val - 1.2, lo, hi, ticks, log=True)
    for i, a in enumerate(order):
        r = sp[a]
        y = sh.row_y(i) + ROW_H / 2
        sh.bar(x0, f(r["median_ms"]), i, d.colour(a))
        if r["p99_ms"] > r["median_ms"]:
            sh.ax.plot([f(r["median_ms"]), f(r["p99_ms"])], [y, y], color=INK, lw=1.0, zorder=3)
        v = r["median_ms"]
        sh.text(x_val, y, ("%.2f ms" if v < 10 else "%.1f ms" if v < 100 else "%.0f ms") % v, colour=style[i][0], weight=style[i][1], ha="right")
    names = [sh.save(out / "speed.png")]
    tab, n, _ = d.table("psnr", d.tasks(split, factor))
    both = [a for a in sp if a in tab]
    if both:
        sh = Sheet(plt, 0, "PSNR against time per generated frame", "PSNR: %s split, x%d, %d clips. Time: %s. Up and to the left is better." % (split, factor, n, where),
                   body_h=5.4, header_row=False)
        ax = _panel(sh, sh.left + 0.6, sh.right - 0.2, sh.top + 0.1, sh.top + sh.body - 0.25)
        xs = [sp[a]["median_ms"] for a in both]
        ys = [tab[a][0] for a in both]
        span = max(ys) - min(ys) or 1
        covered = {a for a in both for b in both if 1.0 < sp[b]["median_ms"] / sp[a]["median_ms"] < 2.2 and 0 <= (tab[b][0] - tab[a][0]) / span < 0.12}
        for a in both:
            hl = a == d.highlight
            ax.plot([sp[a]["median_ms"]], [tab[a][0]], "o", ms=12 if hl else 9.5, color=d.colour(a), mec=SURFACE, mew=2, zorder=4 if hl else 3)
            ax.annotate(d.title(a), (sp[a]["median_ms"], tab[a][0]), xytext=(9, -17 if a in covered else 8), textcoords="offset points", fontsize=9.5, fontweight="bold" if hl else "normal")
        ax.set_xscale("log")
        import matplotlib.ticker as mt

        ax.xaxis.set_major_formatter(mt.FuncFormatter(lambda v, _: "%g" % v))
        ax.set_xlim(min(xs) / 2, max(xs) * 3.2)
        ax.set_ylim(min(ys) - 0.18 * span, max(ys) + 0.22 * span)
        ax.set_xlabel("ms per generated frame (log scale)", fontsize=9.5)
        ax.set_ylabel("PSNR, dB", fontsize=9.5)
        names.append(sh.save(out / "quality_speed.png"))
    return names


def _end_labels(ax, x, ends, dx, highlight):
    lo, hi = ax.get_ylim()
    gap = (hi - lo) * 0.2 / (ax.get_position().height * ax.figure.get_figheight())
    ends = sorted(ends, reverse=True)
    pos = [e[0] for e in ends]
    for i in range(1, len(pos)):
        pos[i] = min(pos[i], pos[i - 1] - gap)
    if pos and pos[-1] < lo + gap / 2:
        pos[-1] = lo + gap / 2
        for i in range(len(pos) - 2, -1, -1):
            pos[i] = max(pos[i], pos[i + 1] + gap)
    for (yv, title, a), y in zip(ends, pos):
        ax.annotate(title, (x, yv), xytext=(x + dx, y), fontsize=9, va="center", annotation_clip=False, fontweight="bold" if a == highlight else "normal",
                    arrowprops=dict(arrowstyle="-", color=AXIS, lw=0.7, shrinkA=3, shrinkB=3, relpos=(0, 0.5)))


def cost(d, plt, out, cost_file):
    c = json.loads(Path(cost_file).read_text())
    rows = {r["adapter"]: {int(k): v for k, v in r["ms"].items()} for r in c["rows"] if r["adapter"] in d.rows}
    fs = sorted(set.intersection(*(set(v) for v in rows.values()))) if rows else []
    if len(fs) < 2:
        return None
    sh = Sheet(plt, 0, "GPU time by multiplier, %dx%d, %s" % (c["width"], c["height"], c["env"]["gpu"].split(",")[0]),
               "Left: one source frame with all its generated frames. Right: the same time per generated frame. One clock for every method.",
               body_h=5.4, header_row=False)
    half = (sh.right - sh.left) / 2
    for p, (per, label) in enumerate([(lambda f: 1, "ms per source frame"), (lambda f: f - 1, "ms per generated frame")]):
        x0 = sh.left + half * p + 0.45
        ax = _panel(sh, x0, x0 + half - 2.6, sh.top + 0.1, sh.top + sh.body - 0.2)
        ends = []
        for a, ms in rows.items():
            ys = [ms[f] / per(f) for f in fs]
            hl = a == d.highlight
            ax.plot(fs, ys, "-o", color=d.colour(a), lw=2.6 if hl else 1.5, ms=6.5 if hl else 5, mec=SURFACE, mew=1.2, zorder=4 if hl else 3)
            ends.append((ys[-1], d.title(a), a))
        ax.set_xticks(fs)
        ax.set_xticklabels(["x%d" % f for f in fs])
        ax.set_xlim(fs[0] - 0.15, fs[-1] + 0.15)
        ax.set_ylim(0, ax.get_ylim()[1])
        ax.set_ylabel(label, fontsize=9.5)
        _end_labels(ax, fs[-1], ends, 0.3, d.highlight)
    return sh.save(out / "cost_factors.png")


def quality_cost(d, plt, out, cost_file, split, metric="psnr", label="PSNR, dB"):
    c = json.loads(Path(cost_file).read_text())
    rows = {r["adapter"]: {int(k): v for k, v in r["ms"].items()} for r in c["rows"] if r["adapter"] in d.rows}
    fs = [f for f in d.factors(split) if all(f in v for v in rows.values())] if rows else []
    if not fs:
        return None
    sh = Sheet(plt, 0, "%s against GPU time per source frame, %s split" % (label.split(",")[0], split),
               "One panel per multiplier. Time: %dx%d, %s, one source frame with all its generated frames. Up and to the left is better."
               % (c["width"], c["height"], c["env"]["gpu"].split(",")[0]), body_h=4.6, header_row=False)
    gap = 0.75
    w = (sh.right - sh.left - 0.6 - gap * (len(fs) - 1)) / len(fs)
    hi_x = max(v[f] for v in rows.values() for f in fs) * 1.18
    for p, f in enumerate(fs):
        tab, n, _ = d.table(metric, d.tasks(split, f))
        both = [a for a in rows if a in tab]
        if not both:
            continue
        x0 = sh.left + 0.6 + (w + gap) * p
        ax = _panel(sh, x0, x0 + w, sh.top + 0.35, sh.top + sh.body - 0.3)
        ys = [tab[a][0] for a in both]
        span = max(ys) - min(ys) or 1
        under = {a for a in both for b in both if b != a and abs(rows[b][f] - rows[a][f]) < 0.3 * hi_x and 0 <= (tab[b][0] - tab[a][0]) / span < 0.2}
        for a in both:
            hl = a == d.highlight
            ax.plot([rows[a][f]], [tab[a][0]], "o", ms=12 if hl else 9.5, color=d.colour(a), mec=SURFACE, mew=2, zorder=4 if hl else 3)
            right = rows[a][f] > hi_x * 0.62
            ax.annotate(d.title(a).split(" (")[0], (rows[a][f], tab[a][0]), xytext=(-9 if right else 9, -16 if a in under else 9), textcoords="offset points",
                        ha="right" if right else "left", fontsize=9, fontweight="bold" if hl else "normal")
        ax.set_xlim(0, hi_x)
        ax.set_ylim(min(ys) - 0.2 * span, max(ys) + 0.3 * span)
        ax.set_title("x%d, %d clips" % (f, n), fontsize=10, color=INK2, loc="left")
        ax.set_xlabel("ms per source frame", fontsize=9.5)
        if p == 0:
            ax.set_ylabel(label, fontsize=9.5)
    return sh.save(out / ("%s_quality_cost.png" % split))


def cost_sizes(d, plt, out, cost_files):
    cs = sorted((json.loads(Path(f).read_text()) for f in cost_files), key=lambda c: c["width"] * c["height"])
    rows, titles = {}, {}
    for i, c in enumerate(cs):
        for r in c["rows"]:
            rows.setdefault(r["adapter"], {})[i] = {int(k): v for k, v in r["ms"].items()}
            titles[r["adapter"]] = d.title(r["adapter"]) if r["adapter"] in d.rows else r.get("title", r["adapter"])
    fs = sorted(set.intersection(*(set(ms) for per in rows.values() for ms in per.values()))) if rows else []
    if len(cs) < 2 or not fs:
        return None
    lines = [a for a in rows if len(rows[a]) > 1]
    parent = {a: max((b for b in lines if a.startswith(b + "-")), key=len, default=None) for a in rows if a not in lines}
    size = lambda i: "%dx%d" % (cs[i]["width"], cs[i]["height"])
    single = ["%s at %s" % (titles[a], size(min(rows[a]))) for a in rows if a not in lines]
    sh = Sheet(plt, 0, "GPU time by frame size, %s" % cs[0]["env"]["gpu"].split(",")[0],
               "One source frame with all its generated frames, at the lowest and the highest multiplier. One clock for every method.",
               note="Hollow points, measured at one size: %s." % "; ".join(single) if single else None, body_h=5.4, header_row=False)
    half = (sh.right - sh.left) / 2
    for p, f in enumerate([fs[0], fs[-1]] if len(fs) > 1 else fs):
        x0 = sh.left + half * p + 0.45
        ax = _panel(sh, x0, x0 + half - 2.6, sh.top + 0.35, sh.top + sh.body - 0.2)
        ends = []
        for a in rows:
            xs = sorted(rows[a])
            ys = [rows[a][i][f] for i in xs]
            hl = a == d.highlight
            col = d.colour(a) if a in d.rows else OTHER
            if a in lines:
                ax.plot(xs, ys, "-o", color=col, lw=2.6 if hl else 1.5, ms=6.5 if hl else 5, mec=SURFACE, mew=1.2, zorder=4 if hl else 3)
                ends.append((ys[-1], titles[a], a))
                continue
            base = rows.get(parent[a], {}).get(xs[0], {}).get(f)
            if base is not None:
                ax.plot([xs[0], xs[0]], [base, ys[0]], ":", color=col, lw=1.2, zorder=2)
            ax.plot(xs, ys, "o", color=SURFACE, ms=6, mec=col, mew=1.4, zorder=3)
            if xs[0] == len(cs) - 1:
                ends.append((ys[0], titles[a], a))
        ax.set_xticks(range(len(cs)))
        ax.set_xticklabels([size(i) for i in range(len(cs))])
        ax.set_xlim(-0.35, len(cs) - 0.8)
        ax.set_ylim(0, ax.get_ylim()[1])
        ax.set_title("x%d" % f, fontsize=10, color=INK2, loc="left")
        ax.set_ylabel("ms per source frame", fontsize=9.5)
        _end_labels(ax, len(cs) - 1, ends, 0.4, d.highlight)
    return sh.save(out / "cost_sizes.png")


def pack(content_root, runs_root, out, highlight=None, perf=None, baselines=(), cost_files=()):
    _, plt = _plt()
    d = Data(content_root, runs_root, highlight, baselines)
    for name in sorted(set(d.dropped)):
        print("baseline scores of %s are not used: the local clip is not the same pixels" % name)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    made = [score_card(d, plt, out)]
    splits = d.splits()
    for split in splits:
        f0 = d.factors(split)[0]
        made.append(summary(d, plt, out, split, f0, perf if split == "public" or len(splits) == 1 else None))
        for metric in ("psnr", "lpips_vgg"):
            made.append(quality(d, plt, out, split, f0, metric))
        made.append(difference(d, plt, out, split, f0))
        made.append(regions(d, plt, out, split, f0))
        made.append(factors(d, plt, out, split))
        made.append(ranks(d, plt, out, split, f0))
    if perf:
        split = "public" if "public" in splits else splits[0]
        made += speed(d, plt, out, perf, split, d.factors(split)[0])
    if cost_files:
        made.append(cost(d, plt, out, cost_files[0]))
        made.append(quality_cost(d, plt, out, cost_files[0], "public" if "public" in splits else splits[0]))
        made.append(cost_sizes(d, plt, out, cost_files))
    return [m for m in made if m]
