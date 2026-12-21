import json
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

SS = 2


@dataclass
class Layer:
    tex: np.ndarray
    alpha: np.ndarray
    pos: tuple
    vel: tuple
    static: bool = False


@dataclass
class Scene:
    name: str
    w: int
    h: int
    layers: list = field(default_factory=list)
    tags: list = field(default_factory=list)


def _noise(rng, h, w, octaves=5):
    out = np.zeros((h, w), np.float32)
    amp = 1.0
    for o in range(octaves):
        s = 2 ** (o + 3)
        g = rng.random((max(2, h // s), max(2, w // s))).astype(np.float32)
        out += amp * cv2.resize(g, (w, h), interpolation=cv2.INTER_CUBIC)
        amp *= 0.55
    out -= out.min()
    return out / max(out.max(), 1e-6)


def _texture(rng, h, w):
    base = np.stack([_noise(rng, h, w) for _ in range(3)], -1)
    img = ((base * 0.6 + rng.random(3).astype(np.float32) * 0.4).clip(0, 1) * 255).astype(np.uint8)
    for _ in range(int(h * w / 9000)):
        x, y = int(rng.integers(0, w)), int(rng.integers(0, h))
        col = tuple(int(c) for c in rng.integers(0, 256, 3))
        kind = rng.integers(0, 4)
        if kind == 0:
            cv2.rectangle(img, (x, y), (x + int(rng.integers(8, 120)), y + int(rng.integers(8, 120))), col, -1)
        elif kind == 1:
            cv2.circle(img, (x, y), int(rng.integers(4, 60)), col, int(rng.choice([-1, 2, 4])))
        elif kind == 2:
            cv2.line(img, (x, y), (x + int(rng.integers(-200, 200)), y + int(rng.integers(-200, 200))), col, int(rng.integers(1, 4)))
        else:
            cv2.putText(img, "FHB%d" % rng.integers(0, 999), (x, y), cv2.FONT_HERSHEY_SIMPLEX, float(rng.uniform(0.6, 2.5)), col, int(rng.integers(1, 4)))
    return img.astype(np.float32) / 255.0


def _sprite(rng, size):
    tex = _texture(rng, size, size)
    alpha = np.zeros((size, size), np.float32)
    if rng.random() < 0.5:
        cv2.ellipse(alpha, (size // 2, size // 2), (size // 2 - 2, int(size * rng.uniform(0.2, 0.48))), float(rng.uniform(0, 180)), 0, 360, 1.0, -1)
    else:
        pts = (rng.random((int(rng.integers(3, 8)), 2)) * (size - 4) + 2).astype(np.int32)
        cv2.fillPoly(alpha, [cv2.convexHull(pts)], 1.0)
    return tex, alpha


def _fence(rng, h, w, period, bar):
    tex = np.zeros((h, w, 3), np.float32)
    alpha = np.zeros((h, w), np.float32)
    col = rng.random(3).astype(np.float32) * 0.5 + 0.3
    for x in range(0, w, period):
        alpha[:, x : x + bar] = 1.0
        tex[:, x : x + bar] = col * (0.8 + 0.2 * _noise(rng, h, bar, 3)[..., None])
    return tex, alpha


def _hud(rng, h, w):
    tex = np.zeros((h, w, 3), np.uint8)
    alpha = np.zeros((h, w), np.uint8)
    s = SS
    cx, cy = w // 2, h // 2
    for img, val in ((tex, (255, 255, 255)), (alpha, 255)):
        cv2.line(img, (cx - 14 * s, cy), (cx - 4 * s, cy), val, s)
        cv2.line(img, (cx + 4 * s, cy), (cx + 14 * s, cy), val, s)
        cv2.line(img, (cx, cy - 14 * s), (cx, cy - 4 * s), val, s)
        cv2.line(img, (cx, cy + 4 * s), (cx, cy + 14 * s), val, s)
        cv2.putText(img, "HP 100  AMMO 30/90", (24 * s, h - 28 * s), cv2.FONT_HERSHEY_SIMPLEX, 0.9 * s, val, 2 * s)
        cv2.putText(img, "00:42", (w // 2 - 40 * s, 40 * s), cv2.FONT_HERSHEY_SIMPLEX, 1.0 * s, val, 2 * s)
        cv2.rectangle(img, (24 * s, h - 20 * s), (240 * s, h - 12 * s), val, -1)
    x0, y0, x1, y1 = w - 220 * s, 20 * s, w - 20 * s, 220 * s
    tex[y0:y1, x0:x1] = (13, 20, 31)
    alpha[y0:y1, x0:x1] = 140
    cv2.rectangle(tex, (x0, y0), (x1, y1), (230, 230, 230), s)
    cv2.rectangle(alpha, (x0, y0), (x1, y1), 255, s)
    cv2.circle(tex, ((x0 + x1) // 2, (y0 + y1) // 2), 5 * s, (255, 77, 51), -1)
    cv2.circle(alpha, ((x0 + x1) // 2, (y0 + y1) // 2), 5 * s, 255, -1)
    return tex.astype(np.float32) / 255.0, alpha.astype(np.float32) / 255.0


def build_scene(spec, seed):
    rng = np.random.default_rng(seed)
    w, h = spec["w"], spec["h"]
    sc = Scene(spec["name"], w, h, tags=list(spec.get("tags", [])))
    pdx, pdy = spec.get("pan", (0.0, 0.0))
    travel_x, travel_y = abs(pdx) * spec["frames"], abs(pdy) * spec["frames"]
    bw, bh = int(w + travel_x) + 64, int(h + travel_y) + 64
    bg = _texture(rng, bh * SS // 2, bw * SS // 2)
    bg = cv2.resize(bg, (bw * SS, bh * SS), interpolation=cv2.INTER_LINEAR)
    x0 = -32.0 if pdx >= 0 else -(bw - w - 32.0)
    y0 = -32.0 if pdy >= 0 else -(bh - h - 32.0)
    sc.layers.append(Layer(bg, np.ones(bg.shape[:2], np.float32), (x0, y0), (-pdx, -pdy)))
    smin, smax = spec.get("sprite_speed", (2.0, 8.0))
    for _ in range(spec.get("sprites", 0)):
        size = int(rng.integers(h // 8, h // 3)) * SS
        tex, alpha = _sprite(rng, size)
        ang = rng.uniform(0, 2 * np.pi)
        sp = rng.uniform(smin, smax)
        sc.layers.append(Layer(tex, alpha, (float(rng.uniform(0, w * 0.8)), float(rng.uniform(0, h * 0.8))), (sp * np.cos(ang), sp * np.sin(ang))))
    if spec.get("fence"):
        period, bar, speed = spec["fence"]
        tex, alpha = _fence(rng, h * SS, w * 2 * SS, period * SS, bar * SS)
        sc.layers.append(Layer(tex, alpha, (-w / 2, 0.0), (speed, 0.0)))
    if spec.get("hud"):
        tex, alpha = _hud(rng, h * SS, w * SS)
        sc.layers.append(Layer(tex, alpha, (0.0, 0.0), (0.0, 0.0), static=True))
    return sc


def _place(layer, tau, w, h):
    x = layer.pos[0] + layer.vel[0] * tau
    y = layer.pos[1] + layer.vel[1] * tau
    m = np.float32([[1, 0, x * SS], [0, 1, y * SS]])
    size = (w * SS, h * SS)
    if layer.static:
        return layer.tex, layer.alpha
    col = cv2.warpAffine(layer.tex, m, size, flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
    a = cv2.warpAffine(layer.alpha, m, size, flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
    return col, a


def render(sc, tau):
    w, h = sc.w, sc.h
    acc = np.zeros((h * SS, w * SS, 3), np.float32)
    top = np.zeros((h * SS, w * SS), np.int16)
    for i, layer in enumerate(sc.layers):
        col, a = _place(layer, tau, w, h)
        acc = acc * (1 - a[..., None]) + col * a[..., None]
        top[a > 0.5] = i
    img = cv2.resize(acc, (w, h), interpolation=cv2.INTER_AREA)
    rgb = (img.clip(0, 1) * 255 + 0.5).astype(np.uint8)
    top = top[SS // 2 :: SS, SS // 2 :: SS]
    return rgb, top


def motion_occlusion(sc, tau, tau_a, tau_b, top):
    w, h = sc.w, sc.h
    vel = np.array([layer.vel for layer in sc.layers], np.float32)
    vx, vy = vel[top, 0], vel[top, 1]
    span = tau_b - tau_a
    mag = np.hypot(vx, vy) * span
    _, top_a = render(sc, tau_a)
    _, top_b = render(sc, tau_b)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    occ = np.zeros((h, w), np.uint8)
    for t_end, ids in ((tau_a, top_a), (tau_b, top_b)):
        px = np.clip(np.rint(xx + vx * (t_end - tau)), 0, w - 1).astype(np.int32)
        py = np.clip(np.rint(yy + vy * (t_end - tau)), 0, h - 1).astype(np.int32)
        occ += (ids[py, px] != top).astype(np.uint8)
    return mag.astype(np.float16), occ


SPLIT_V0 = [
    {"name": "syn_pan_slow", "pan": (3.0, 0.5), "sprites": 0, "tags": ["synthetic", "pan", "motion_small"]},
    {"name": "syn_pan_fast", "pan": (14.0, 2.0), "sprites": 0, "tags": ["synthetic", "pan", "motion_large"]},
    {"name": "syn_objects", "pan": (0.0, 0.0), "sprites": 6, "sprite_speed": (2.0, 9.0), "tags": ["synthetic", "objects", "occlusion"]},
    {"name": "syn_objects_pan", "pan": (5.0, -1.5), "sprites": 6, "sprite_speed": (3.0, 12.0), "tags": ["synthetic", "objects", "occlusion", "pan"]},
    {"name": "syn_fence", "pan": (2.0, 0.0), "sprites": 0, "fence": (36, 10, 7.0), "tags": ["synthetic", "periodic", "occlusion"]},
    {"name": "syn_hud_pan", "pan": (8.0, 1.0), "sprites": 2, "hud": True, "tags": ["synthetic", "hud", "pan"]},
    {"name": "syn_hud_flick", "pan": (30.0, 0.0), "sprites": 0, "hud": True, "tags": ["synthetic", "hud", "flick", "motion_large"]},
    {"name": "syn_hud_still", "pan": (0.0, 0.0), "sprites": 4, "sprite_speed": (2.0, 6.0), "hud": True, "tags": ["synthetic", "hud", "static_bg"]},
]


def write_clip(spec, seed, out_dir, w=1920, h=1080, frames=49, fps=120):
    spec = dict(spec, w=w, h=h, frames=frames)
    sc = build_scene(spec, seed)
    out = Path(out_dir)
    (out / "frames").mkdir(parents=True, exist_ok=True)
    for i in range(frames):
        rgb, _ = render(sc, float(i))
        cv2.imwrite(str(out / "frames" / ("%06d.png" % i)), cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
    meta = {
        "name": spec["name"],
        "fps": fps,
        "frames": frames,
        "width": w,
        "height": h,
        "tags": spec.get("tags", []),
        "source": "synthetic",
        "generator": {"module": "fhbench.synth", "seed": seed, "spec": spec},
        "license": "CC0-1.0",
        "ground_truth": "exact",
    }
    (out / "clip.json").write_text(json.dumps(meta, indent=1))
    return sc


PUBLISHED = Path(__file__).resolve().parent.parent / "results" / "fhb-0.1" / "content" / "synthetic"


def check_published(root):
    from .tasks import fingerprint

    differ = []
    for cj in sorted(PUBLISHED.glob("*/clip.json")):
        mine = Path(root) / cj.parent.name
        if (mine / "frames").is_dir() and fingerprint(mine) != json.loads(cj.read_text()).get("frames_sha256"):
            differ.append(cj.parent.name)
    return differ


def scene_from_meta(meta):
    g = meta["generator"]
    return build_scene(g["spec"], g["seed"])


def aux_maps(sc, tau, tau_a, tau_b):
    _, top = render(sc, tau)
    return motion_occlusion(sc, tau, tau_a, tau_b, top)


def hud_mask(sc):
    for layer in sc.layers:
        if layer.static:
            a = cv2.resize(layer.alpha, (sc.w, sc.h), interpolation=cv2.INTER_AREA)
            return a > 0.25
    return None
