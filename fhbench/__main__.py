import argparse
import json
import sys
from pathlib import Path

from . import envinfo, report, run, score, synth, tasks

USAGE = """python -m fhbench <command>

  synth   <content_root> [--w 1920 --h 1080 --frames 49]   write the synthetic split
  uvg     <content_root>                                   download UVG (5 GB) and build the public split
  run     <content_root> <runs_root> <adapter_dir>...      run adapters over the suite
  score   <content_root> <runs_root> <adapter_name>...     score finished runs (--metrics fast|full, --jobs N)
  report  <content_root> <runs_root> <adapter_name>... [--ref NAME] [--out FILE]
  fhb     <content_root> <runs_root> [--baseline RUNS_DIR] [--highlight NAME]   the FHB Score table
  charts  <content_root> <runs_root> --out DIR [--highlight NAME] [--baseline RUNS_DIR] [--perf FILE] [--cost FILE]...
                                                           the chart pack
  stamp   <content_root>                                   write the fingerprint of every clip into its clip.json
  perf    <content_root> <out_dir> <clip>@x<N> <adapter_dir>...   speed in stream mode (idle GPU required)
  cost    <content_root> <out_dir> <clip> <adapter_dir>...        time per source frame by multiplier (idle GPU required;
                                                           --count N source frames, --procs 1,2,4, --reps N, --size WxH)
  env                                                      print the environment capture
"""


def main():
    p = argparse.ArgumentParser()
    p.add_argument("cmd")
    p.add_argument("args", nargs="*")
    p.add_argument("--splits", default=None)
    p.add_argument("--factors", default="2,3,4")
    p.add_argument("--w", type=int, default=1920)
    p.add_argument("--h", type=int, default=1080)
    p.add_argument("--frames", type=int, default=49)
    p.add_argument("--count", type=int, default=2000)
    p.add_argument("--procs", default="1,2,4")
    p.add_argument("--reps", type=int, default=2)
    p.add_argument("--size", default=None)
    p.add_argument("--ref", default=None)
    p.add_argument("--out", default=None)
    p.add_argument("--jobs", type=int, default=1)
    p.add_argument("--self-timed", action="store_true")
    p.add_argument("--highlight", default=None)
    p.add_argument("--perf", default=None)
    p.add_argument("--cost", action="append", default=[])
    p.add_argument("--baseline", action="append", default=[])
    p.add_argument("--metrics", choices=["fast", "full"], default="fast")
    a = p.parse_args()
    splits = a.splits.split(",") if a.splits else None
    factors = tuple(int(x) for x in a.factors.split(","))
    if a.cmd == "env":
        print(json.dumps(envinfo.capture(), indent=1))
    elif a.cmd == "synth":
        root = Path(a.args[0]) / "synthetic"
        for k, spec in enumerate(synth.SPLIT_V0):
            d = root / spec["name"]
            if (d / "clip.json").exists():
                continue
            synth.write_clip(spec, 1000 + k, d, w=a.w, h=a.h, frames=a.frames)
            print("wrote", d, flush=True)
        published_size = (a.w, a.h, a.frames) == tuple(p.get_default(k) for k in ("w", "h", "frames"))
        differ = synth.check_published(root) if published_size else []
        if differ:
            print("these clips differ from the published ones, so their scores will not join the published board: %s\n"
                  "build them with opencv-python-headless==5.0.0.93 (pyproject.toml)" % ", ".join(differ))
            sys.exit(1)
    elif a.cmd == "uvg":
        from . import uvg

        downloads = Path(a.args[0]) / "_downloads" / "uvg"
        uvg.fetch(downloads)
        uvg.build(downloads, Path(a.args[0]) / "public")
    elif a.cmd == "stamp":
        tasks.stamp(a.args[0])
    elif a.cmd == "run":
        ts = tasks.suite(a.args[0], splits, factors)
        for ad in a.args[2:]:
            run.run(ad, ts, a.args[1])
    elif a.cmd == "score":
        ts = tasks.suite(a.args[0], splits, factors)
        score.score(a.args[1], a.args[2:], ts, jobs=a.jobs, profile=a.metrics)
    elif a.cmd == "perf":
        from . import perf

        clip, factor = a.args[2].rsplit("@x", 1)
        t = next(t for t in tasks.suite(a.args[0], None, (int(factor),)) if t.clip == clip)
        (perf.perf if a.self_timed else perf.perf_serve)(a.args[3:], t, a.args[1])
    elif a.cmd == "cost":
        from . import cost

        t = next(t for t in tasks.suite(a.args[0], None, (2,)) if t.clip == a.args[2])
        cost.cost(a.args[3:], t, a.args[1], factors=factors, frames=a.count, procs=tuple(int(x) for x in a.procs.split(",")), reps=a.reps,
                  size=tuple(int(x) for x in a.size.split("x")) if a.size else None)
    elif a.cmd == "fhb":
        from . import charts, fhbscore

        d = charts.Data(a.args[0], a.args[1], a.highlight, a.baseline)
        print(fhbscore.markdown(d, *fhbscore.compute(d)))
    elif a.cmd == "charts":
        from . import charts

        for name in charts.pack(a.args[0], a.args[1], a.out or "charts", highlight=a.highlight, perf=a.perf, baselines=a.baseline, cost_files=a.cost):
            print("wrote", name)
    elif a.cmd == "report":
        ts = tasks.suite(a.args[0], splits, factors)
        rep = report.build(a.args[1], a.args[2:], ts, reference=a.ref)
        md = report.markdown(rep)
        print(md)
        if a.out:
            Path(a.out).write_text(json.dumps(rep, indent=1))
            Path(a.out).with_suffix(".md").write_text(md)
    else:
        raise SystemExit(USAGE)


if __name__ == "__main__":
    main()
