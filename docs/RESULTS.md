# Results (FHB-0.1)

Twelve methods and three anchors, two splits, multipliers x2, x3 and x4. Every number was computed by the harness from
the methods' own output frames. The per-frame scores are in [results/fhb-0.1](../results/fhb-0.1), and this command
rebuilds every chart on this page:

```
fhbench charts results/fhb-0.1/content results/fhb-0.1/runs --out docs/charts \
    --highlight flyhigh-engine-0.24.0-fg2 --perf results/fhb-0.1/speed_rtx4090.json \
    --cost results/fhb-0.1/cost_rtx4090_1920x1080.json --cost results/fhb-0.1/cost_rtx4090_1280x720.json \
    --cost results/fhb-0.1/cost_rtx4090_2560x1440.json --cost results/fhb-0.1/cost_rtx4090_3840x2160.json
```

## Setup

| | |
|---|---|
| Methods | FlyHigh Engine 0.24.0 with its models FlyHighFG2 (precise motion on), FlyHighFG2 plain (the same model without precise motion) and FlyHighFG2s (the light model in one pass, without it), set as the Framegen extension runs them; LSFG 3.1, NVIDIA Smooth Motion, RIFE 4.26, FILM, AMT-G, EMA-VFI, IFRNet-L (GoPro and Vimeo weights), GIMM-VFI-R; anchors: repeat, blend, DIS flow. Version, weights and settings of each are in its `adapter.json` |
| Content | public split: 14 UVG clips, 1080p, 120 fps master; synthetic split: 8 clips, 1080p |
| Metrics | the full profile of [the protocol](PROTOCOL.md) |
| Hardware | the FlyHigh models and NVIDIA Smooth Motion on an RTX 4090; the other methods on an RTX 5090 (synthetic split) and a Tesla V100 (public split). The same method on two of these differs by at most 0.024 dB |

## FHB Score

![FHB Score](charts/fhb_score.png)

The definition is in [the protocol](PROTOCOL.md#fhb-score).

## Public split

![Results, public split, x2](charts/public_x2_summary.png)

![PSNR, public split, x2](charts/public_x2_psnr.png)

![LPIPS, public split, x2](charts/public_x2_lpips_vgg.png)

![FlyHighFG2 against each method](charts/public_x2_difference.png)

![PSNR and LPIPS by multiplier](charts/public_factors.png)

![Rank under each metric](charts/public_x2_ranks.png)

## Synthetic split

![Results, synthetic split, x2](charts/synthetic_x2_summary.png)

![PSNR, synthetic split, x2](charts/synthetic_x2_psnr.png)

![LPIPS, synthetic split, x2](charts/synthetic_x2_lpips_vgg.png)

![FlyHighFG2 against each method](charts/synthetic_x2_difference.png)

![PSNR by region](charts/synthetic_x2_regions.png)

![PSNR and LPIPS by multiplier](charts/synthetic_factors.png)

![Rank under each metric](charts/synthetic_x2_ranks.png)

## Speed

![GPU time per generated frame](charts/speed.png)

![PSNR against time](charts/quality_speed.png)

The charts time the methods on the RTX 4090. The other generating methods were timed on an RTX 5090 only; both tables
are at the end of this page.

### Time per source frame

![GPU time by multiplier](charts/cost_factors.png)

![PSNR against GPU time per source frame](charts/public_quality_cost.png)

![GPU time by frame size](charts/cost_sizes.png)

A real-time method makes all the in-betweens of one source frame together, so a stream costs the time per source
frame at its multiplier: at 60 source frames a second, 1 ms is 6 % of the GPU. `fhbench cost` takes it with one
clock for every method that has a cost mode, by [the procedure of the protocol](PROTOCOL.md#speed). The sizes other
than 1920x1080 time the same pair of frames scaled; quality was measured at 1920x1080 only. LSFG 3.1 has a flow scale
setting that is lowered for large frames: the hollow points time it at 0.75 for 2560x1440 and at 0.50 for 3840x2160.

## Reading the results

- FHB Score: 55.4 for FlyHighFG2 and 48.9 for FlyHighFG2s. The scores from 54.7 to 56.5 (LSFG 3.1, FlyHighFG2, FILM,
  the DIS anchor) lie inside each other's intervals: with 22 clips the order of neighbours is not settled.
- Public split at x2: 33.61 dB for FlyHighFG2, below the DIS anchor's 34.24. Its LPIPS (0.157), DISTS (0.032) and
  sharpness (0.804 of the ground truth's local contrast) are second among the generating methods, after RIFE 4.26.
- Synthetic split at x2: 35.00 dB for FlyHighFG2. By region it is weakest where a pixel is hidden in one of the two
  input frames (19.1 dB) and at motion of 4 to 16 px (23.4 dB); only FlyHighFG2s is lower there.
- FlyHighFG2s is the model for slower GPUs: 0.62 ms per generated 1080p frame, 0.9 dB below FlyHighFG2 on the public
  split and 3 dB on the synthetic one, where large motion costs it most.
- Precise motion is worth 5 points of FHB Score: FlyHighFG2 plain scores 50.2 against 55.4, and 33.04 dB against 33.61
  on the public split at x2, for 0.40 ms less per source frame.
- GPU time on the RTX 4090: 1.63 ms per generated 1080p frame for FlyHighFG2, 0.62 for FlyHighFG2s, 0.66 for
  LSFG 3.1 and 17.5 for RIFE 4.26. The other methods take 76 to 210 ms on an RTX 5090.
- Per source frame at 1080p, x2 / x3 / x4: 1.57 / 1.64 / 1.70 ms for FlyHighFG2, 1.18 / 1.25 / 1.30 for FlyHighFG2
  plain, 0.64 / 0.70 / 0.76 for FlyHighFG2s, 0.66 / 1.34 / 1.98 for LSFG 3.1. The FlyHigh rows estimate motion once
  per source frame and add about 0.06 ms for each further generated frame; LSFG 3.1 takes about 0.66 ms per generated
  frame at every multiplier. So LSFG 3.1 costs 0.4 of FlyHighFG2 at x2 and a sixth more at x4, while their PSNR on
  the public split stays within the intervals at each multiplier (33.84 and 33.61 dB at x2, 31.58 and 31.51 at x4).
- By frame size at x2, from 1280x720 to 3840x2160: 1.35 to 2.30 ms for FlyHighFG2, 0.51 to 1.39 for FlyHighFG2s,
  0.57 to 1.36 for LSFG 3.1. At 3840x2160 LSFG 3.1 at flow scale 0.50 is the cheapest row at x2 and x3 (0.81 and
  1.50 ms against 1.39 and 1.62 for FlyHighFG2s); at x4 FlyHighFG2s is (1.83 against 2.15).
- The methods with the highest PSNR (EMA-VFI, AMT-G, GIMM-VFI-R) have the highest LPIPS of the generating methods and
  about half the ground truth's local contrast. RIFE and FILM are the reverse. The metrics rank the methods
  differently, as the rank charts show.

## Limits

- 14 public clips: the intervals are wide and several neighbours in the tables are ties.
- GPU times come from different timers per method and order methods by magnitude only, and from two machines: the
  FlyHigh models, LSFG 3.1 and RIFE 4.26 on an RTX 4090, the other methods on an RTX 5090. Times are not compared
  across the two tables.
- LSFG 3.1 has no GPU timer of its own: its time is the wall time per source frame at x2 with the GPU at its limit,
  taken with `fhbench cost`. By that same clock FlyHighFG2 takes 1.57 ms and FlyHighFG2s 0.64.
- The time per source frame covers the methods with a cost mode and one pair of frames, generated over and over with
  nothing read back. Quality at a flow scale below 1.0 was not measured.
- In stream mode, timed by the harness, adapter transfer code dominates the fast methods, so those numbers are not
  published as results.
- The FlyHigh rows use the engine's fast render, as the Framegen extension does.
- FlyHighFG2 runs with precise motion. FlyHighFG2 plain is the same model without it, the stage the engine steps
  down to when a GPU cannot afford precise motion.
- AMT-G and IFRNet-L (Vimeo) predict the middle frame only and have no x3 rows; the FHB Score lists them as partial.
- LSFG 3.1 is measured through lsfg-vk: the frame-generation shaders of a purchased copy run headless on Vulkan, one
  context per clip, flow scale 1.0, quality mode. It is not a measurement of the Lossless Scaling application as a
  user runs it.
- NVIDIA Smooth Motion is the frame generation of the NVIDIA driver (580.159.03 on Linux). It makes one frame per
  interval, so it has x2 rows only and the FHB Score lists it as partial. The frames are the ones the driver hands to
  the presentation engine, taken by a Vulkan layer below the driver's own on a machine without a display: timing on
  a real display is not part of the result. Its output is not identical between runs: a score moves by about 0.001 dB. It has no cost mode
  here and no row in the speed tables.
- No game or animation content with a redistributable licence yet, no latency, pacing or human comparisons, no
  methods that use motion vectors and depth.

## Tables

Means over clips. `fhbench report` prints means with their intervals for every split, multiplier and tag.

### Public split (UVG), x2 (14 clips)

| method | PSNR, dB | SSIM | LPIPS-vgg | DISTS | FLIP | sharpness | FlyHighFG2 (0.24.0) minus method, dB [95 %] |
|---|---|---|---|---|---|---|---|
| EMA-VFI | 36.06 | 0.9159 | 0.2304 | 0.0952 | 0.0565 | 0.516 | -2.46 [-3.20, -1.78] |
| AMT-G | 35.97 | 0.9144 | 0.2141 | 0.0839 | 0.0558 | 0.528 | -2.37 [-3.15, -1.66] |
| GIMM-VFI-R | 35.80 | 0.9139 | 0.2227 | 0.0907 | 0.0565 | 0.501 | -2.19 [-2.88, -1.59] |
| IFRNet-L (Vimeo) | 35.42 | 0.9096 | 0.2018 | 0.0681 | 0.0604 | 0.613 | -1.81 [-2.69, -0.85] |
| FILM | 35.07 | 0.8950 | 0.1580 | 0.0335 | 0.0612 | 0.759 | -1.46 [-2.25, -0.71] |
| RIFE 4.26 | 34.43 | 0.8826 | 0.1507 | 0.0231 | 0.0622 | 0.878 | -0.82 [-1.37, -0.29] |
| anchor: DIS flow | 34.24 | 0.8946 | 0.1668 | 0.0453 | 0.0631 | 0.657 | -0.63 [-1.06, -0.20] |
| LSFG 3.1 | 33.84 | 0.8904 | 0.1692 | 0.0427 | 0.0657 | 0.668 | -0.23 [-0.55, +0.15] |
| NVIDIA Smooth Motion | 33.71 | 0.8817 | 0.1668 | 0.0395 | 0.0666 | 0.705 | -0.11 [-0.43, +0.18] |
| IFRNet-L (GoPro) | 33.66 | 0.8871 | 0.2043 | 0.0649 | 0.0723 | 0.586 | -0.05 [-0.59, +0.64] |
| **FlyHighFG2 (0.24.0)** | 33.61 | 0.8843 | 0.1571 | 0.0320 | 0.0637 | 0.804 |  |
| FlyHighFG2 plain (0.24.0) | 33.04 | 0.8776 | 0.1628 | 0.0335 | 0.0677 | 0.789 | +0.57 [+0.30, +0.86] |
| FlyHighFG2s (0.24.0) | 32.71 | 0.8748 | 0.1653 | 0.0334 | 0.0705 | 0.796 | +0.90 [+0.51, +1.31] |
| anchor: blend | 29.49 | 0.7990 | 0.2338 | 0.0570 | 0.1151 | 0.765 | +4.11 [+2.29, +6.10] |
| anchor: repeat | 27.23 | 0.7577 | 0.2267 | 0.0244 | 0.1361 | 1.002 | +6.38 [+4.38, +8.46] |

### Public split (UVG), x3 (14 clips)

| method | PSNR, dB | SSIM | LPIPS-vgg | DISTS | FLIP | sharpness | FlyHighFG2 (0.24.0) minus method, dB [95 %] |
|---|---|---|---|---|---|---|---|
| EMA-VFI | 34.92 | 0.9098 | 0.2380 | 0.0985 | 0.0624 | 0.503 | -2.19 [-2.82, -1.63] |
| GIMM-VFI-R | 34.74 | 0.9079 | 0.2296 | 0.0933 | 0.0618 | 0.495 | -2.01 [-2.61, -1.48] |
| RIFE 4.26 | 33.12 | 0.8709 | 0.1590 | 0.0225 | 0.0713 | 0.895 | -0.39 [-0.80, +0.00] |
| anchor: DIS flow | 32.99 | 0.8827 | 0.1730 | 0.0438 | 0.0710 | 0.677 | -0.26 [-0.65, +0.19] |
| **FlyHighFG2 (0.24.0)** | 32.73 | 0.8743 | 0.1634 | 0.0317 | 0.0704 | 0.807 |  |
| LSFG 3.1 | 32.59 | 0.8781 | 0.1773 | 0.0426 | 0.0741 | 0.681 | +0.15 [-0.17, +0.53] |
| IFRNet-L (GoPro) | 32.30 | 0.8709 | 0.2152 | 0.0650 | 0.0851 | 0.601 | +0.43 [-0.13, +1.15] |
| FlyHighFG2 plain (0.24.0) | 32.16 | 0.8668 | 0.1699 | 0.0337 | 0.0749 | 0.792 | +0.58 [+0.31, +0.88] |
| FILM | 31.95 | 0.8693 | 0.1801 | 0.0391 | 0.0843 | 0.768 | +0.79 [+0.17, +1.51] |
| FlyHighFG2s (0.24.0) | 31.88 | 0.8634 | 0.1734 | 0.0337 | 0.0794 | 0.797 | +0.85 [+0.49, +1.24] |
| anchor: blend | 28.54 | 0.7838 | 0.2392 | 0.0524 | 0.1267 | 0.794 | +4.19 [+2.41, +6.08] |
| anchor: repeat | 26.24 | 0.7402 | 0.2473 | 0.0288 | 0.1506 | 1.002 | +6.49 [+4.51, +8.49] |

### Public split (UVG), x4 (14 clips)

| method | PSNR, dB | SSIM | LPIPS-vgg | DISTS | FLIP | sharpness | FlyHighFG2 (0.24.0) minus method, dB [95 %] |
|---|---|---|---|---|---|---|---|
| EMA-VFI | 34.02 | 0.9038 | 0.2460 | 0.1022 | 0.0680 | 0.493 | -2.51 [-3.18, -1.90] |
| GIMM-VFI-R | 33.83 | 0.9021 | 0.2371 | 0.0964 | 0.0670 | 0.489 | -2.32 [-2.98, -1.74] |
| AMT-G | 33.72 | 0.9012 | 0.2357 | 0.0909 | 0.0695 | 0.503 | -2.21 [-2.98, -1.52] |
| IFRNet-L (Vimeo) | 32.80 | 0.8908 | 0.2116 | 0.0683 | 0.0760 | 0.610 | -1.29 [-1.94, -0.57] |
| FILM | 32.75 | 0.8776 | 0.1757 | 0.0383 | 0.0751 | 0.756 | -1.24 [-1.83, -0.64] |
| RIFE 4.26 | 32.24 | 0.8631 | 0.1669 | 0.0250 | 0.0774 | 0.893 | -0.73 [-1.19, -0.28] |
| anchor: DIS flow | 31.99 | 0.8724 | 0.1826 | 0.0456 | 0.0787 | 0.681 | -0.48 [-0.84, -0.12] |
| LSFG 3.1 | 31.58 | 0.8665 | 0.1873 | 0.0443 | 0.0820 | 0.685 | -0.07 [-0.32, +0.23] |
| **FlyHighFG2 (0.24.0)** | 31.51 | 0.8630 | 0.1712 | 0.0323 | 0.0778 | 0.839 |  |
| IFRNet-L (GoPro) | 31.21 | 0.8557 | 0.2298 | 0.0685 | 0.0948 | 0.610 | +0.30 [-0.37, +1.21] |
| FlyHighFG2 plain (0.24.0) | 30.98 | 0.8542 | 0.1784 | 0.0336 | 0.0836 | 0.829 | +0.53 [+0.30, +0.77] |
| FlyHighFG2s (0.24.0) | 30.76 | 0.8496 | 0.1819 | 0.0331 | 0.0879 | 0.834 | +0.75 [+0.47, +1.04] |
| anchor: blend | 27.89 | 0.7728 | 0.2478 | 0.0527 | 0.1358 | 0.807 | +3.62 [+2.00, +5.33] |
| anchor: repeat | 25.57 | 0.7280 | 0.2622 | 0.0323 | 0.1613 | 1.003 | +5.94 [+4.09, +7.76] |

### Synthetic split, x2 (8 clips)

| method | PSNR, dB | SSIM | LPIPS-vgg | DISTS | FLIP | sharpness | FlyHighFG2 (0.24.0) minus method, dB [95 %] |
|---|---|---|---|---|---|---|---|
| IFRNet-L (Vimeo) | 39.16 | 0.9541 | 0.0482 | 0.0195 | 0.0492 | 0.916 | -4.17 [-6.31, -1.72] |
| RIFE 4.26 | 38.60 | 0.9412 | 0.0578 | 0.0222 | 0.0611 | 0.991 | -3.60 [-5.93, -1.15] |
| FILM | 38.23 | 0.9435 | 0.0575 | 0.0249 | 0.0599 | 0.989 | -3.23 [-5.00, -1.44] |
| anchor: DIS flow | 36.96 | 0.9418 | 0.0632 | 0.0276 | 0.0537 | 0.884 | -1.96 [-3.25, -0.78] |
| EMA-VFI | 36.44 | 0.9394 | 0.0707 | 0.0357 | 0.0752 | 0.844 | -1.44 [-3.15, +0.38] |
| GIMM-VFI-R | 36.09 | 0.9478 | 0.0776 | 0.0436 | 0.0688 | 0.741 | -1.09 [-3.39, +1.69] |
| LSFG 3.1 | 36.00 | 0.9386 | 0.0676 | 0.0306 | 0.0607 | 0.843 | -1.00 [-1.97, +0.08] |
| **FlyHighFG2 (0.24.0)** | 35.00 | 0.9335 | 0.0633 | 0.0244 | 0.0657 | 0.973 |  |
| AMT-G | 34.04 | 0.9514 | 0.0650 | 0.0370 | 0.0653 | 0.806 | +0.96 [-1.67, +3.67] |
| IFRNet-L (GoPro) | 33.78 | 0.8982 | 0.1121 | 0.0517 | 0.0996 | 0.782 | +1.22 [-1.10, +4.23] |
| NVIDIA Smooth Motion | 33.01 | 0.9150 | 0.0854 | 0.0314 | 0.0898 | 0.772 | +1.98 [-0.08, +4.41] |
| FlyHighFG2 plain (0.24.0) | 32.33 | 0.9244 | 0.0692 | 0.0254 | 0.0784 | 0.950 | +2.67 [+1.57, +3.77] |
| FlyHighFG2s (0.24.0) | 32.05 | 0.9201 | 0.0706 | 0.0242 | 0.0835 | 0.961 | +2.95 [+1.73, +4.19] |
| anchor: blend | 23.36 | 0.6365 | 0.3070 | 0.1076 | 0.2668 | 0.902 | +11.64 [+6.01, +16.77] |
| anchor: repeat | 21.24 | 0.5894 | 0.2849 | 0.0396 | 0.3105 | 1.025 | +13.76 [+8.02, +18.89] |

### Synthetic split, x3 (8 clips)

| method | PSNR, dB | SSIM | LPIPS-vgg | DISTS | FLIP | sharpness | FlyHighFG2 (0.24.0) minus method, dB [95 %] |
|---|---|---|---|---|---|---|---|
| RIFE 4.26 | 35.65 | 0.9328 | 0.0636 | 0.0160 | 0.0768 | 0.981 | -1.65 [-3.60, +0.68] |
| anchor: DIS flow | 35.01 | 0.9323 | 0.0701 | 0.0232 | 0.0639 | 0.882 | -1.01 [-2.13, -0.12] |
| GIMM-VFI-R | 34.52 | 0.9313 | 0.0916 | 0.0445 | 0.0849 | 0.719 | -0.52 [-2.90, +2.59] |
| LSFG 3.1 | 34.48 | 0.9320 | 0.0723 | 0.0260 | 0.0679 | 0.856 | -0.48 [-1.76, +0.76] |
| EMA-VFI | 34.18 | 0.9203 | 0.0894 | 0.0358 | 0.0945 | 0.809 | -0.19 [-2.50, +2.47] |
| **FlyHighFG2 (0.24.0)** | 34.00 | 0.9278 | 0.0711 | 0.0238 | 0.0759 | 0.940 |  |
| FlyHighFG2 plain (0.24.0) | 31.64 | 0.9196 | 0.0774 | 0.0268 | 0.0877 | 0.932 | +2.35 [+1.32, +3.26] |
| FlyHighFG2s (0.24.0) | 30.92 | 0.9141 | 0.0793 | 0.0263 | 0.0951 | 0.936 | +3.08 [+1.75, +4.19] |
| FILM | 30.19 | 0.9000 | 0.0940 | 0.0314 | 0.1318 | 1.011 | +3.81 [+0.91, +7.43] |
| IFRNet-L (GoPro) | 29.03 | 0.8343 | 0.1702 | 0.0670 | 0.1731 | 0.762 | +4.97 [+1.56, +8.61] |
| anchor: blend | 22.37 | 0.6015 | 0.3271 | 0.0987 | 0.3012 | 0.914 | +11.62 [+6.01, +16.77] |
| anchor: repeat | 20.36 | 0.5496 | 0.3355 | 0.0478 | 0.3421 | 1.004 | +13.64 [+7.96, +19.03] |

### Synthetic split, x4 (8 clips)

| method | PSNR, dB | SSIM | LPIPS-vgg | DISTS | FLIP | sharpness | FlyHighFG2 (0.24.0) minus method, dB [95 %] |
|---|---|---|---|---|---|---|---|
| RIFE 4.26 | 34.34 | 0.9302 | 0.0650 | 0.0150 | 0.0795 | 0.998 | -1.61 [-2.92, -0.31] |
| GIMM-VFI-R | 34.18 | 0.9309 | 0.0894 | 0.0404 | 0.0797 | 0.736 | -1.45 [-3.68, +1.17] |
| anchor: DIS flow | 34.01 | 0.9309 | 0.0690 | 0.0173 | 0.0608 | 0.926 | -1.28 [-2.41, -0.30] |
| EMA-VFI | 33.40 | 0.9124 | 0.0924 | 0.0311 | 0.0972 | 0.860 | -0.67 [-3.01, +1.83] |
| IFRNet-L (Vimeo) | 33.35 | 0.8641 | 0.1414 | 0.0467 | 0.1257 | 0.892 | -0.62 [-4.03, +3.64] |
| LSFG 3.1 | 33.33 | 0.9285 | 0.0720 | 0.0195 | 0.0683 | 0.890 | -0.60 [-1.33, +0.12] |
| FILM | 33.07 | 0.8816 | 0.1114 | 0.0306 | 0.1098 | 1.008 | -0.34 [-2.87, +3.16] |
| **FlyHighFG2 (0.24.0)** | 32.73 | 0.9299 | 0.0672 | 0.0168 | 0.0741 | 1.018 |  |
| AMT-G | 31.88 | 0.9195 | 0.0898 | 0.0353 | 0.0913 | 0.797 | +0.85 [-1.16, +3.20] |
| FlyHighFG2s (0.24.0) | 29.46 | 0.9038 | 0.0823 | 0.0194 | 0.1019 | 1.012 | +3.27 [+1.85, +4.67] |
| FlyHighFG2 plain (0.24.0) | 29.32 | 0.9005 | 0.0881 | 0.0208 | 0.1033 | 1.013 | +3.41 [+1.68, +5.79] |
| IFRNet-L (GoPro) | 28.53 | 0.8127 | 0.1879 | 0.0654 | 0.1757 | 0.804 | +4.20 [+0.38, +8.86] |
| anchor: blend | 21.76 | 0.5794 | 0.3454 | 0.0946 | 0.3210 | 0.945 | +10.97 [+5.49, +16.16] |
| anchor: repeat | 19.82 | 0.5279 | 0.3675 | 0.0535 | 0.3616 | 1.026 | +12.91 [+7.29, +18.23] |

### Synthetic split, x2: PSNR by region, dB

| method | static overlay | motion under 4 px | motion 4 to 16 px | motion 16 to 48 px | motion over 48 px | visible in both inputs | hidden in one input |
|---|---|---|---|---|---|---|---|
| IFRNet-L (Vimeo) | 27.16 | 41.57 | 26.73 | 39.53 | 34.87 | 33.96 | 21.14 |
| RIFE 4.26 | 25.64 | 39.87 | 23.87 | 40.91 | 34.70 | 29.61 | 20.31 |
| GIMM-VFI-R | 26.91 | 40.79 | 25.34 | 36.19 | 33.55 | 30.65 | 21.82 |
| AMT-G | 27.39 | 37.75 | 27.39 | 33.60 | 33.50 | 31.73 | 23.94 |
| FILM | 23.70 | 38.02 | 24.44 | 39.46 | 33.38 | 30.12 | 20.64 |
| anchor: DIS flow | 21.71 | 35.94 | 24.12 | 36.73 | 32.52 | 29.30 | 20.84 |
| **FlyHighFG2 (0.24.0)** | 25.96 | 39.18 | 23.37 | 34.05 | 31.84 | 29.18 | 19.08 |
| NVIDIA Smooth Motion | 28.73 | 42.00 | 22.01 | 31.76 | 31.34 | 27.22 | 18.75 |
| LSFG 3.1 | 28.24 | 40.58 | 23.99 | 36.22 | 30.76 | 29.18 | 20.71 |
| EMA-VFI | 26.75 | 40.64 | 25.29 | 36.56 | 29.98 | 30.50 | 21.35 |
| FlyHighFG2 plain (0.24.0) | 25.08 | 38.45 | 23.11 | 32.13 | 29.17 | 28.41 | 19.00 |
| FlyHighFG2s (0.24.0) | 24.39 | 37.90 | 22.94 | 32.09 | 26.50 | 27.81 | 18.96 |
| IFRNet-L (GoPro) | 23.73 | 37.36 | 24.07 | 34.35 | 20.80 | 26.72 | 20.13 |
| anchor: blend | 26.45 | 38.93 | 21.53 | 17.63 | 16.68 | 20.14 | 20.59 |
| anchor: repeat | 24.66 | 36.50 | 19.10 | 16.01 | 14.97 | 18.30 | 18.00 |

### GPU time per generated frame, 1920x1080, x2, RTX 4090

| method | ms | timer |
|---|---|---|
| FlyHighFG2s (0.24.0) | 0.62 | wgpu timestamp queries: the pair stage and one generated frame |
| LSFG 3.1 | 0.66 | wall time per source frame with the GPU at its limit (fhbench cost) |
| **FlyHighFG2 (0.24.0)** | 1.63 | wgpu timestamp queries: the pair stage and one generated frame |
| RIFE 4.26 | 17.49 | CUDA events around the forward pass, fp32 PyTorch |

### GPU time per generated frame, 1920x1080, x2, RTX 5090

| method | ms | timer |
|---|---|---|
| RIFE 4.26 | 11.70 | CUDA events around the forward pass, fp32 PyTorch |
| IFRNet-L (GoPro) | 75.80 | CUDA events around the forward pass, fp32 PyTorch |
| IFRNet-L (Vimeo) | 76.50 | CUDA events around the forward pass, fp32 PyTorch |
| AMT-G | 77.70 | CUDA events around the forward pass, fp32 PyTorch |
| EMA-VFI | 142.00 | CUDA events around the forward pass, fp32 PyTorch |
| GIMM-VFI-R | 206.30 | CUDA events around the forward pass, fp32 PyTorch |
| FILM | 210.30 | CUDA events around the forward pass, fp32 PyTorch |

### GPU time per source frame by multiplier, 1280x720, RTX 4090

| method | x2, ms | x3, ms | x4, ms | x2 per generated frame, ms | x3 per generated frame, ms | x4 per generated frame, ms |
|---|---|---|---|---|---|---|
| FlyHighFG2s (0.24.0) | 0.51 | 0.55 | 0.58 | 0.51 | 0.27 | 0.19 |
| LSFG 3.1 | 0.57 | 1.09 | 1.70 | 0.57 | 0.54 | 0.57 |
| FlyHighFG2 plain (0.24.0) | 1.05 | 1.08 | 1.12 | 1.05 | 0.54 | 0.37 |
| **FlyHighFG2 (0.24.0)** | 1.35 | 1.40 | 1.43 | 1.35 | 0.70 | 0.48 |

### GPU time per source frame by multiplier, 1920x1080, RTX 4090

| method | x2, ms | x3, ms | x4, ms | x2 per generated frame, ms | x3 per generated frame, ms | x4 per generated frame, ms |
|---|---|---|---|---|---|---|
| FlyHighFG2s (0.24.0) | 0.64 | 0.70 | 0.76 | 0.64 | 0.35 | 0.25 |
| LSFG 3.1 | 0.66 | 1.34 | 1.98 | 0.66 | 0.67 | 0.66 |
| FlyHighFG2 plain (0.24.0) | 1.18 | 1.25 | 1.30 | 1.18 | 0.63 | 0.43 |
| **FlyHighFG2 (0.24.0)** | 1.57 | 1.64 | 1.70 | 1.57 | 0.82 | 0.57 |

### GPU time per source frame by multiplier, 2560x1440, RTX 4090

| method | x2, ms | x3, ms | x4, ms | x2 per generated frame, ms | x3 per generated frame, ms | x4 per generated frame, ms |
|---|---|---|---|---|---|---|
| LSFG 3.1, flow scale 0.75 | 0.75 | 1.47 | 2.04 | 0.75 | 0.74 | 0.68 |
| FlyHighFG2s (0.24.0) | 0.81 | 0.92 | 1.00 | 0.81 | 0.46 | 0.33 |
| LSFG 3.1 | 0.89 | 1.53 | 2.19 | 0.89 | 0.77 | 0.73 |
| FlyHighFG2 plain (0.24.0) | 1.38 | 1.46 | 1.54 | 1.38 | 0.73 | 0.51 |
| **FlyHighFG2 (0.24.0)** | 1.74 | 1.84 | 1.94 | 1.74 | 0.92 | 0.65 |

### GPU time per source frame by multiplier, 3840x2160, RTX 4090

| method | x2, ms | x3, ms | x4, ms | x2 per generated frame, ms | x3 per generated frame, ms | x4 per generated frame, ms |
|---|---|---|---|---|---|---|
| LSFG 3.1, flow scale 0.50 | 0.81 | 1.50 | 2.15 | 0.81 | 0.75 | 0.72 |
| LSFG 3.1 | 1.36 | 2.30 | 3.25 | 1.36 | 1.15 | 1.08 |
| FlyHighFG2s (0.24.0) | 1.39 | 1.62 | 1.83 | 1.39 | 0.81 | 0.61 |
| FlyHighFG2 plain (0.24.0) | 1.95 | 2.17 | 2.37 | 1.95 | 1.08 | 0.79 |
| **FlyHighFG2 (0.24.0)** | 2.30 | 2.53 | 2.74 | 2.30 | 1.26 | 0.91 |
