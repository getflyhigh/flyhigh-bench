import json
import shutil
import subprocess
import tempfile
import urllib.request
from pathlib import Path

NAMES = ["Beauty", "Bosphorus", "HoneyBee", "Jockey", "ReadySetGo", "ShakeNDry", "YachtRide"]
URL = "https://ultravideo.fi/video/%s_1920x1080_120fps_420_8bit_YUV_RAW.7z"
N = 97


def fetch(downloads):
    downloads = Path(downloads)
    downloads.mkdir(parents=True, exist_ok=True)
    for n in NAMES:
        dst = downloads / (URL % n).rsplit("/", 1)[1]
        if not dst.exists():
            print("downloading", dst.name, flush=True)
            tmp = dst.with_suffix(".part")
            with urllib.request.urlopen(URL % n) as r, open(tmp, "wb") as f:
                shutil.copyfileobj(r, f, 1 << 20)
            tmp.rename(dst)


def build(src, dst):
    for tool in ("7z", "ffmpeg"):
        if not shutil.which(tool):
            raise SystemExit("%s is needed to build the UVG clips and is not on the PATH" % tool)
    src, dst = Path(src), Path(dst)
    for z in sorted(src.glob("*_1920x1080_120fps_420_8bit_YUV_RAW.7z")):
        name = z.name.split("_")[0]
        with tempfile.TemporaryDirectory(dir=src) as tmp:
            subprocess.run(["7z", "x", "-y", "-o" + tmp, str(z)], check=True, stdout=subprocess.DEVNULL)
            yuv = next(Path(tmp).rglob("*.yuv"))
            total = yuv.stat().st_size // (1920 * 1080 * 3 // 2)
            for start in (0, total // 2):
                d = dst / ("uvg_%s_%03d" % (name.lower(), start))
                if (d / "clip.json").exists():
                    continue
                (d / "frames").mkdir(parents=True, exist_ok=True)
                vf = ("select=between(n\\,%d\\,%d),scale=in_color_matrix=bt709:in_range=tv:out_range=pc:"
                      "flags=bicubic+accurate_rnd+full_chroma_int,format=rgb24" % (start, start + N - 1))
                cmd = ["ffmpeg", "-v", "error", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-video_size", "1920x1080",
                       "-framerate", "120", "-i", str(yuv), "-vf", vf, "-fps_mode", "passthrough", "-start_number", "0",
                       str(d / "frames" / "%06d.png")]
                subprocess.run(cmd, check=True)
                n = len(list((d / "frames").glob("*.png")))
                meta = {"name": d.name, "fps": 120, "frames": n, "width": 1920, "height": 1080,
                        "tags": ["public", "camera", "uvg"], "source": "UVG dataset %s, frames %d-%d" % (name, start, start + n - 1),
                        "license": "CC BY-NC 3.0; cite Mercat, Viitanen, Vanne, UVG dataset, MMSys 2020; (c) Digiturk",
                        "ground_truth": "captured 120 fps frames (short exposure: not identical to a real 30/60 fps capture)",
                        "conversion": " ".join(cmd[:-1] + ["<out>/%06d.png"]),
                        "download": "https://ultravideo.fi/video/" + z.name}
                (d / "clip.json").write_text(json.dumps(meta, indent=1))
                print(d.name, n, flush=True)
