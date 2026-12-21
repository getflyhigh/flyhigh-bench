# Scores of the published runs (FHB-0.1)

- `runs/<method>/<split>__<clip>@x<N>/scores.jsonl`: one JSON line per generated frame with every metric and, on the
  synthetic split, the squared error and the pixel count of each region.
- `runs/methods.json`: the title and version of each method and the adapter that produced it.
- `content/`: the metadata of every clip with the fingerprint of its frames (no frames).
- `speed_rtx4090.json`, `speed_rtx5090.json`: GPU time per generated frame and the timer each number was taken with,
  one file per machine.
- `cost_rtx4090_<width>x<height>.json`: GPU time per source frame at x2, x3 and x4 from `fhbench cost`, one file per
  frame size, with the time of every process of every batch.

```
fhbench report results/fhb-0.1/content results/fhb-0.1/runs flyhigh-engine-0.24.0-fg2 anchor-dis --ref anchor-dis
fhbench charts results/fhb-0.1/content results/fhb-0.1/runs --out charts \
    --highlight flyhigh-engine-0.24.0-fg2 --perf results/fhb-0.1/speed_rtx4090.json \
    --cost results/fhb-0.1/cost_rtx4090_1920x1080.json
```
