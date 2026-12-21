# Adapters

An adapter is any executable that turns a low-frame-rate sequence into the in-between frames. The harness never gives
it the ground truth: the input directory holds only the frames the method is allowed to see.

## Adding your method

You need one directory with two files. Nothing in the harness has to change.

```
adapters/my-model/
  adapter.json     what the method is and how to start it
  run.py           (or any executable) reads frames, writes the in-betweens
```

1. Copy `adapters/example` to `adapters/my-model`.
2. In `run.py`, replace `between(prev, cur, t)` with your model. Load weights once, before the loop. Any language
   works: `cmd` in `adapter.json` is the command line, and the harness appends
   `--in DIR --out DIR --factor N --timing FILE`.
3. Fill in `adapter.json`: a unique `name`, the `version` (commit and weights), the `factors` you support, the licences
   of code and weights, and your settings in plain words under `notes`.
4. Check it on the synthetic split, which needs no download:

```
fhbench synth content --w 960 --h 540 --frames 17        # small clips for a first try
fhbench run content runs/try adapters/my-model adapters/anchors/dis
fhbench score content runs/try my-model anchor-dis
fhbench report content runs/try my-model anchor-dis --ref anchor-dis
```

`anchor-dis` is classical optical flow with no learning. A method that does not beat it clearly has a bug or a
resolution problem; look at `runs/try/my-model/<task>/frames` and `adapter.log` first.

### Things that go wrong

- Frame sizes that your network cannot take (not a multiple of 32, for example): pad with edge replication and crop
  back. The output must have the input's size.
- Colour: frames are 8-bit sRGB RGB PNGs. OpenCV reads BGR; convert if your model expects RGB.
- A different interpreter or library path: put `{"cmd": [...], "env": {...}}` in `adapter.local.json` next to
  `adapter.json`. It is machine-local and not committed; `"python"` in `cmd` means the interpreter that runs fhbench.
- Fixed-phase models (t = 0.5 only): build x4 by recursion and list `"factors": [2, 4]`.
- Settings must be the same for every clip. A switch by resolution is fine when it is fixed by frame size and written
  in `notes`; a switch by content is not.

### What gets measured

`fhbench score` computes PSNR, SSIM, LPIPS and sharpness by default (`--metrics fast`); `--metrics full` adds
LPIPS-alex, DISTS and FLIP (install `fhbench[full]`; FLIP runs on the CPU and takes most of the time). Reports give
means with 95 % bootstrap intervals over clips and paired differences to the method named by `--ref`.

Set `FHB_NO_NETWORK=1` to run adapters in a network-less namespace on Linux, which is how the published runs are
made.

## The contract (FHB-0.1)

### Invocation

```
<cmd...> --in <input_dir> --out <output_dir> --factor <N> [--timing <timing.json>]
```

- `input_dir`: `000000.png, 000001.png, ...`, 8-bit sRGB RGB PNG, consecutive frames of one clip at the input rate.
  Frames are fed as a stream: a method may keep state across the clip, as it would in real use (temporal history,
  static protection, cadence detection). A method that works on pairs processes (i, i+1) for every i.
- `factor` N in {2, 3, 4}: for every interval i (between input i and i+1) and every phase j in 1..N-1, write
  `<output_dir>/<i:06d>_<j>.png`, the frame at t = j/N. Same size and format as the input. A missing file is a failed
  run, not a skipped sample.
- Exit code 0 on success. Anything on stdout and stderr is kept in the run log.

### Rules

1. No network access, no reading anything outside `input_dir` and the adapter's own directory.
2. No test-time augmentation or ensembling unless the adapter is registered with `"ensemble": true`, which makes it a
   row of its own.
3. Output is computed during the run and hashed by the harness.
4. Settings are fixed in `adapter.json` and the same for every clip.

### adapter.json

```json
{
  "name": "my-model-1.0",
  "title": "My model 1.0",
  "version": "upstream commit, weights",
  "cmd": ["python", "run.py"],
  "factors": [2, 3, 4],
  "input": "image-only",
  "ensemble": false,
  "license": "MIT",
  "notes": "settings in plain words"
}
```

`name` is the directory of the run and the key of the method everywhere; `title` is what tables and charts print.
`"env": {"NAME": "value"}` sets environment variables for the adapter's process: one binary can then be registered as
two adapters that differ in one setting, each with its own name and row.

### Stream mode (the speed column)

Speed is measured by the harness from outside the adapter, the same way for every method. An adapter that sets
`"serve": true` in `adapter.json` also accepts

```
<cmd...> --serve <dir> --factor <N> --size <W>x<H>
```

and then talks over stdin and stdout, one line each way:

1. Load the model, then print `ready`.
2. For every line `frame` on stdin: read `<dir>/in.rgba` (128 reserved bytes, then W x H RGBA8 pixels, top row
   first), treat it as the next frame of the stream, write the in-betweens of the interval that just closed as
   `<dir>/out_<j>.rgba` (W x H RGBA8, no header, j = 1..N-1) and print `ok <count>`; the first frame closes no
   interval and answers `ok 0`.
3. On `quit`, exit.

Only protocol lines belong on stdout; logs go to stderr. `<dir>` is memory-backed where the host has `/dev/shm`. The
harness times each `frame` to its `ok`, drops 10 warm-up intervals, keeps 120 and reports the median, p90 and p99 per
generated frame, the first-frame time and the start-up time, from three fresh processes. It also checks one output
against the ground truth, so a method cannot answer without doing the work. What this measures is the cost for a host
that holds frames in CPU memory (upload, the method, readback); a host that keeps frames on the GPU pays less, and
that part is method-specific and reported separately.

Copy the `--serve` block of `adapters/example/run.py`; it is fifteen lines.

### Cost mode (time per source frame by multiplier)

A real-time method keeps frames on the GPU and makes all the in-betweens of one source frame together, so what a
stream costs is the time per source frame at each multiplier. An adapter that sets `"cost": true` in `adapter.json`
also accepts

```
<cmd...> --in <dir> --factor <N> --cost <count>
```

`<dir>` holds two frames, `000000.png` and `000001.png`. The adapter loads them into the memory the method works in
and from then on generates the N - 1 in-betweens of one source frame after another, back to back, the two frames
alternating as the newest one, with nothing read back:

1. Warm up, print `ready`, keep generating.
2. When the file `<dir>/go` appears: time the next `<count>` source frames, from an idle device to the last frame
   finished, print `cost_ms <milliseconds per source frame>`, keep generating.
3. When the file `<dir>/stop` appears: exit.

`fhbench cost` starts 1, 2 and 4 of these processes at once, because one process can be held back by its own CPU
thread before the GPU is full. It writes `go` when every process is ready and `stop` when every process has answered,
so each clock runs with all the processes at work. For each count the time is 1 / (the sum of 1 / `cost_ms` over the
processes); the result is the lowest of them, the mean of two rounds. The same rule serves every method. A result
whose lowest time came from the highest count is marked `unfilled`: run it again with more processes (`--procs`).

Copy the `--cost` block of `adapters/example/run.py`.

### Timing (optional, `--timing`)

An adapter that can time itself writes `{"gpu_ms": [...], "wall_ms": [...], "method": "..."}` per generated frame
after a warm-up of at least 10 frames, with the device synchronised around each measurement (CUDA events or
`torch.cuda.synchronize`, Vulkan or wgpu timestamp queries). `fhbench perf --self-timed` reads these numbers.

## The adapters in this repository

| directory | method | what it needs |
|---|---|---|
| `adapters/example` | cross-fade, the adapter to copy | nothing |
| `adapters/anchors/{repeat,blend,dis}` | the three reference anchors | nothing |
| `adapters/flyhigh-engine` | FlyHighFG2 on FlyHigh Engine 0.24.0 | Rust; `cargo build --release` and the engine's `models` folder |
| `adapters/flyhigh-engine-fg2s` | FlyHighFG2s, the light model | the binary and the models of `adapters/flyhigh-engine` |
| `adapters/flyhigh-engine-plain` | FlyHighFG2 with precise motion off | the binary and the models of `adapters/flyhigh-engine` |
| `adapters/baselines/*` | the other methods of the published runs | the upstream checkout and the weights its `adapter.json` names |

The FlyHigh Engine adapter builds against the engine's `v0.24.0` tag and reads the models from a `models` folder next
to its `adapter.json`:

```
cd adapters/flyhigh-engine
cargo build --release
git clone --depth 1 --branch v0.24.0 https://github.com/getflyhigh/flyhigh-engine engine
cp -r engine/models models
```

A baseline adapter holds code only. Its `adapter.json` gives the upstream repository and commit, which goes into
`upstream/` inside the adapter's directory, and every weights file with its checksum, which goes into `weights/`.
Both folders stay out of the repository.
