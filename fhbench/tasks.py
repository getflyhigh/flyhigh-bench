import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Task:
    clip: str
    factor: int
    clip_dir: Path

    @property
    def id(self):
        return "%s@x%d" % (self.clip, self.factor)

    def meta(self):
        return json.loads((self.clip_dir / "clip.json").read_text())

    def master_frames(self):
        return sorted((self.clip_dir / "frames").glob("*.png"))

    def inputs(self):
        n = len(self.master_frames())
        last = (n - 1) // self.factor * self.factor
        return list(range(0, last + 1, self.factor))

    def targets(self):
        ins = self.inputs()
        out = []
        for i in range(len(ins) - 1):
            for j in range(1, self.factor):
                out.append((i, j, ins[i] + j, ins[i], ins[i + 1]))
        return out


def fingerprint(clip_dir):
    import hashlib

    h = hashlib.sha256()
    for f in sorted((Path(clip_dir) / "frames").glob("*.png")):
        h.update(hashlib.sha256(f.read_bytes()).digest())
    return h.hexdigest()


def stamp(content_root):
    for name, d in discover(content_root):
        cj = d / "clip.json"
        meta = json.loads(cj.read_text())
        if "frames_sha256" not in meta and (d / "frames").is_dir():
            meta["frames_sha256"] = fingerprint(d)
            cj.write_text(json.dumps(meta, indent=1))
            print(name, meta["frames_sha256"][:16], flush=True)


def discover(content_root, splits=None):
    root = Path(content_root)
    clips = []
    for cj in sorted(root.glob("*/*/clip.json")):
        split = cj.parent.parent.name
        if splits and split not in splits:
            continue
        clips.append(("%s/%s" % (split, cj.parent.name), cj.parent))
    return clips


def suite(content_root, splits=None, factors=(2, 3, 4)):
    tasks = []
    for name, d in discover(content_root, splits):
        meta = json.loads((d / "clip.json").read_text())
        allowed = meta.get("factors", list(factors))
        for f in factors:
            if f in allowed and meta["frames"] >= f + 1:
                tasks.append(Task(name, f, d))
    return tasks
