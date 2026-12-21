import hashlib
import json
import platform
import subprocess
import sys
from pathlib import Path


def _cmd(args):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=20).stdout.strip()
    except Exception as e:
        return "unavailable: %s" % e


def sha256_file(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def capture():
    return {
        "os": platform.platform(),
        "python": sys.version.split()[0],
        "cpu": _cmd(["sh", "-c", "grep -m1 'model name' /proc/cpuinfo | cut -d: -f2"]) if sys.platform != "win32" else platform.processor(),
        "gpu": _cmd(["nvidia-smi", "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader"]),
    }


def adapter_fingerprint(adapter_dir):
    d = Path(adapter_dir)
    spec = json.loads((d / "adapter.json").read_text())
    files = {}
    for p in sorted(d.rglob("*")):
        if p.is_file() and p.suffix in {".py", ".json", ".pt", ".pth", ".pkl", ".ckpt", ".bin", ".safetensors", ".onnx"} and "upstream/.git" not in str(p) and "__pycache__" not in str(p) and "target" not in p.parts:
            if p.stat().st_size < 4 << 30:
                files[str(p.relative_to(d))] = sha256_file(p)
    return {"spec": spec, "files": files}
