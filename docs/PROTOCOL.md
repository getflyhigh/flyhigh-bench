# Protocol FHB-0.1

What a number on a FlyHigh Bench board means. Results of different protocol versions are never mixed in one table;
every run and score file carries the version.

## Task

A clip is a sequence of frames at its master rate. A task is `clip@xN`: the method receives every N-th frame, in
order, as one stream, and returns the N-1 frames between each pair; the dropped master frames are the ground truth.
N is 2, 3 or 4. A method may keep state across a clip, as it would in real use.

## What a method may see and do

1. Only the input frames of the task. The harness hands the adapter a fresh directory that holds nothing else.
2. No network access during a run (`FHB_NO_NETWORK=1` enforces it on Linux).
3. The same settings for every clip. A setting chosen by frame size is allowed when it is fixed and written in
   `adapter.json`; a setting chosen by content is not.
4. No test-time augmentation or ensembling in the main table. An ensemble is its own row, marked as one.
5. Outputs are produced during the run and hashed by the harness.

## Content

| split | source | ground truth |
|---|---|---|
| synthetic | `fhbench synth`: eight procedural 1080p scenes, 49 frames, every layer in linear motion | exact; per-pixel motion magnitude, occlusion count and overlay mask |
| public | `fhbench uvg`: UVG 1080p 120 fps, two windows of 97 frames per sequence, chosen by position (first frame and middle), never by content | captured frames |

UVG is converted from YUV 4:2:0 BT.709 limited range to 8-bit full-range RGB by a fixed ffmpeg command stored in
every `clip.json`; the result is bit-identical between machines with the same ffmpeg version. Frames are 8-bit sRGB
RGB PNG everywhere.

Known limits of the content: the 120 fps captures have a short exposure, so dropping frames is not identical to a
real 60 or 30 fps capture; the synthetic scenes use noise textures and pure translation.

## Scoring

One scorer, `fhbench score`. Methods never compute their own numbers.

| metric | definition |
|---|---|
| PSNR | RGB, 8-bit, MSE over all channels of a frame, peak 255; tables give the mean of per-frame dB |
| SSIM | per channel on [0, 255], 11 x 11 Gaussian window, sigma 1.5, valid region, C1 = (0.01 * 255)^2, C2 = (0.03 * 255)^2, mean over channels |
| LPIPS | v0.1, AlexNet and VGG, input scaled to [-1, 1] (`lpips` 0.1.4) |
| DISTS | official weights, input in [0, 1] (`DISTS_pytorch` 0.1) |
| FLIP | LDR, 67 pixels per degree, mean of the error map (`flip-evaluator` 1.7) |
| sharpness | mean absolute Laplacian of the luma over moving pixels, output divided by ground truth; moving = the two input frames differ by more than 12 levels in a channel, dilated 9 x 9. 1 = as sharp as the truth |
| region PSNR | synthetic split only: squared error pooled over the pixels of a region (motion bins, occlusion count, static overlay) across all frames |

No border crop, no colour conversion, full resolution. `--metrics fast` (the default) computes PSNR, SSIM, LPIPS-vgg
and sharpness; `--metrics full` computes all.

Reading the metrics: PSNR and SSIM reward a blurred average where the motion is ambiguous; sharpness rewards a
double image as much as a sharp one; DISTS tolerates a repeated frame. No single metric ranks methods, and the tables
show them side by side.

## Statistics

The unit is the clip-task: all generated frames of one clip at one multiplier are averaged first. Tables give the
mean over clips and a 95 % bootstrap interval (resampling clips, the same draws for every row, so an interval does not
move when a method is added). Comparisons between two methods are paired: the
difference per clip, then the same interval. An interval that contains zero is a tie.

## FHB Score

One number per method, for a first look; the tables stay the result.

For every clip-task the method is placed between two fixed points, the cross-fade of the two input frames
(`anchor-blend`, 0) and the ground truth (100):

```
fidelity   = 1 - MSE(method) / MSE(blend)
perceptual = 1 - LPIPS-vgg(method) / LPIPS-vgg(blend)
task score = 100 * sqrt(max(fidelity, 0) * max(perceptual, 0))
```

MSE and LPIPS are means over the generated frames of the clip-task. A split's score is the mean over its clip-tasks
at every multiplier, and the FHB Score is the mean over the splits. The interval resamples clips within each split.

Why this shape:

- The geometric mean of two different views of the error. A blurred average earns fidelity and no perceptual
  score, a sharp wrong frame the reverse, and neither buys the total with one of the two.
- Per clip-task normalisation: an easy clip and a hard clip weigh the same, and the score reads in words ("removes
  55 % of what a cross-fade gets wrong").
- Splits weigh the same whatever their size.
- Speed is not in it. It is reported beside the score.
- Only a method that ran every task of the board is ranked; one that lacks a multiplier is listed as partial.

The score belongs to its protocol version (`FHB-0.1 Score`): a change of content or formula is a new version, and
scores of different versions are not compared. The formula has not been checked against human judgements yet; it is
provisional until the blind comparisons exist.

## Comparing across machines

Quality scores are compared across machines; the first runs measured at most 0.024 dB between two GPU generations
for the same method, and identical values for a deterministic one. The condition is that the clips are the same
pixels: `clip.json` carries `frames_sha256`, a fingerprint of the clip's frames, and scores from another machine are
joined only where the fingerprints match. Both splits build bit-identically on Linux and Windows: UVG with ffmpeg
6.1.1, the synthetic split with opencv-python-headless 5.0.0.93, the version `pyproject.toml` pins (OpenCV 5.1 draws
the scenes with different pixels). `fhbench synth` compares the clips it wrote with the published fingerprints and
names any that differ. Speed is never compared across machines.

## Speed

Three numbers, kept apart:

- GPU time per generated frame: the method alone, frames staying on the GPU, taken with the method's own timer. Timers
  differ between methods, so this orders methods by magnitude.
- GPU time per source frame, by multiplier (`fhbench cost`): the method alone at x2, x3 and x4, one clock for every
  method. One, two and four processes generate back to back from one pair of 1080p frames, nothing read back, and
  each times the same number of source frames while all of them are at work. The time of a count is 1 / (the sum of
  1 / time over its processes); the result is the lowest of the counts, the mean of two rounds. When the lowest
  time comes from the highest count, the GPU may not have been full: the result lists that multiplier under
  `unfilled` and the run is repeated with a higher count (`--procs`). A source frame
  carries all its generated frames, so this is what a stream costs: at 60 source frames a second, 1 ms is 6 % of the
  GPU. A method that shares work between the generated frames of one source frame grows slower than the multiplier;
  a method that runs once per generated frame grows with it. `--size WxH` scales the pair to another frame size.
- Stream time (`fhbench perf`): the harness feeds frames from CPU memory and takes the generated frames back, timing
  from outside the adapter. It includes each adapter's upload and readback code, which can dominate a fast method.

Every speed run records the GPU, the driver and the resolution, and refuses to start on a busy GPU.

## Anchors

`anchor-repeat` (hold the previous frame), `anchor-blend` (cross-fade) and `anchor-dis` (OpenCV DIS optical flow,
preset medium, with the flow approximation of Jiang et al. 2018 and a bidirectional warp) are on every board.

## Not in FHB-0.1

Latency and frame pacing on a real display, blind human comparisons, methods that need motion vectors and depth
from a game, a held-out split run by the maintainers, and redistributable game and animation content.
