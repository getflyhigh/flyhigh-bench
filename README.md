<div align="center">

<img src="assets/banner-light.svg#gh-light-mode-only" alt="FlyHigh Bench">
<img src="assets/banner-dark.svg#gh-dark-mode-only" alt="FlyHigh Bench">

**A reproducible benchmark for frame generation and frame interpolation.<br>A method plugs in through one small adapter; every number comes from the harness.**

[![License: Apache 2.0](https://img.shields.io/badge/license-Apache%202.0-1c1c1f?style=flat-square&labelColor=57606a)](LICENSE)
[![Protocol: FHB-0.1](https://img.shields.io/badge/protocol-FHB--0.1-1c1c1f?style=flat-square&labelColor=57606a)](docs/PROTOCOL.md)
[![Results: FlyHigh Engine 0.24.0](https://img.shields.io/badge/results-FlyHigh%20Engine%200.24.0-1c1c1f?style=flat-square&labelColor=57606a)](docs/RESULTS.md)
[![FlyHigh Engine](https://img.shields.io/badge/made%20for-FlyHigh%20Engine-1c1c1f?style=flat-square&labelColor=57606a)](https://github.com/getflyhigh/flyhigh-engine)

[**Results**](docs/RESULTS.md) / [Add your method](docs/ADAPTERS.md) / [Protocol](docs/PROTOCOL.md)

<img src="assets/divider-light.svg#gh-light-mode-only" alt="">
<img src="assets/divider-dark.svg#gh-dark-mode-only" alt="">

</div>

FlyHigh Bench measures how well a method generates the frames between the frames of a video or a game. A method gets
a low-frame-rate stream and returns the in-betweens; the harness compares them with the frames that were really there,
with one pinned scorer, and reports means with confidence intervals over clips.

<div align="center">

![FHB Score of every method](docs/charts/fhb_score.png)

<sub>Blue: the method under test. Grey: the other methods. Light grey: the reference anchors and partial runs.</sub>

</div>

## What you get

- One adapter contract: an executable that reads PNG frames and writes PNG frames, in any language. A complete Python
  adapter is fifty lines ([adapters/example](adapters/example)).
- Content with a real ground truth: captured 120 fps video with frames dropped, and synthetic scenes whose in-between
  is exact, with motion and occlusion known per pixel.
- One scorer for everyone: PSNR, SSIM, LPIPS, DISTS, FLIP and sharpness, the conventions written down in
  [the protocol](docs/PROTOCOL.md). A method never scores itself and never sees the ground truth.
- Statistics that hold: 95 % bootstrap intervals with the clip as the unit, paired differences on the same clips.
- Reference anchors on every board: frame repeat, cross-fade and classical optical flow, so a number has something to
  stand against.
- The FHB Score: one number between a cross-fade (0) and the ground truth (100), built from fidelity and perception so
  that neither blur nor sharpening alone earns it, and always shown with its parts.
- The cost of a stream: GPU time per source frame at x2, x3 and x4 and at any frame size, one clock for every method.
- A chart pack from one command, with the method under test highlighted.

## Quick start

```
git clone https://github.com/getflyhigh/flyhigh-bench && cd flyhigh-bench
pip install -e ".[full,charts]"

fhbench synth content               # synthetic split, exact ground truth, no download
fhbench uvg content                 # public split: UVG 1080p 120 fps (5 GB; needs 7z and ffmpeg)

fhbench run    content runs/v0 adapters/example adapters/anchors/blend adapters/anchors/dis
fhbench score  content runs/v0 example-blend anchor-blend anchor-dis
fhbench report content runs/v0 example-blend anchor-dis --ref anchor-dis
fhbench fhb    content runs/v0 --highlight example-blend
fhbench charts content runs/v0 --out charts --highlight example-blend
```

Runs and scores are resumable. `fhbench score` computes PSNR, SSIM, LPIPS and sharpness by default; `--metrics full`
adds LPIPS-alex, DISTS and FLIP. Linux and Windows.

## Your method

Copy [adapters/example](adapters/example), replace one function with your model, edit `adapter.json`. The guide and
the full contract, including the stream mode used for timing, are in [docs/ADAPTERS.md](docs/ADAPTERS.md).

```
adapters/my-model/
  adapter.json     name, version, command line, supported multipliers, licences
  run.py           --in DIR --out DIR --factor N
```

You run only your own method. The scores of every method of the published runs are in this repository, and quality
scores do not depend on the machine, so the chart pack puts yours on the published board:

```
fhbench run    content runs/mine adapters/my-model
fhbench score  content runs/mine my-model --metrics full
fhbench charts content runs/mine --out charts --highlight my-model --baseline results/fhb-0.1/runs
```

A published score is used only for clips that are the same pixels on your machine: every clip carries a fingerprint
of its frames, and a clip whose fingerprint differs is left out with a warning. Speed is different: it is compared
only between methods timed on the same machine, so the speed chart shows what you measured yourself (`--perf`).

## Content

| split | what it is | ground truth |
|---|---|---|
| `synthetic` | procedural 1080p scenes: pans, objects with occlusion, a fence, static overlays | exact at any phase; motion and occlusion per pixel |
| `public` | UVG, 14 clips of captured 1080p 120 fps video (CC BY-NC 3.0), built by `fhbench uvg` | the captured frames that were dropped |

A task is `clip@xN`: the method sees every N-th frame and returns the N-1 frames between each pair.

## Results

Protocol FHB-0.1, FlyHigh Engine 0.24.0 with its two models: an FHB Score of 55.4 for FlyHighFG2 with precise motion,
50.2 without it and 48.9 for FlyHighFG2s, the light model in one pass. On an RTX 4090 a 1080p source frame with all
its generated frames takes FlyHighFG2 1.57 ms at x2 and 1.70 ms at x4, and FlyHighFG2s 0.64 and 0.76 ms. The tables,
the synthetic split, the multipliers and the limits of these runs are in [docs/RESULTS.md](docs/RESULTS.md); the
per-frame scores are in [results/fhb-0.1](results/fhb-0.1).

<div align="center">

![Results on the public split, x2](docs/charts/public_x2_summary.png)

![PSNR against time per generated frame](docs/charts/quality_speed.png)

![GPU time by multiplier](docs/charts/cost_factors.png)

</div>

## Repository

```
fhbench/                 the harness: tasks, runner, scorer, report, charts, synthetic scenes, timing
adapters/example         a complete adapter to copy
adapters/anchors         frame repeat, cross-fade, DIS optical flow
adapters/flyhigh-engine  the FlyHigh Engine through its library API
adapters/baselines       the other methods of the published runs (code only; each adapter.json names its weights)
docs/                    protocol, adapter guide and contract, results
results/fhb-0.1          per-frame scores and speed numbers of the published runs
```

## Contributing

A method comes as `adapters/<name>/`: code only, with the licences of code and weights in `adapter.json`. A row on the
published board comes from a run the maintainers repeat themselves from that adapter, so open an issue with the
adapter and the numbers you measured. A change that alters a number (a metric convention, a split, the task
definition) changes the protocol version.

## License

Apache License 2.0, see [`LICENSE`](LICENSE). It covers this repository only: each wrapped method keeps the licence of
its own code and weights (stated in its `adapter.json`), and each clip keeps the licence in its `clip.json`.
