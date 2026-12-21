import cv2
import numpy as np
import torch
import torch.nn.functional as F

_dev = torch.device("cuda" if torch.cuda.is_available() else "cpu")
_models = {}


def _gauss_window():
    g = cv2.getGaussianKernel(11, 1.5)
    w = (g @ g.T).astype(np.float32)
    return torch.from_numpy(w)[None, None].to(_dev)


def _t(img):
    return torch.from_numpy(np.ascontiguousarray(img)).to(_dev).permute(2, 0, 1)[None].float()


def psnr(out, gt):
    d = out.astype(np.float64) - gt.astype(np.float64)
    mse = float(np.mean(d * d))
    return 99.0 if mse == 0 else 10.0 * np.log10(255.0 * 255.0 / mse)


def sse_map(out, gt):
    d = out.astype(np.float32) - gt.astype(np.float32)
    return (d * d).sum(-1)


def ssim(out, gt):
    if "gauss" not in _models:
        _models["gauss"] = _gauss_window()
    w = _models["gauss"]
    x, y = _t(out), _t(gt)
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    vals = []
    for c in range(3):
        a, b = x[:, c : c + 1], y[:, c : c + 1]
        mu_a, mu_b = F.conv2d(a, w), F.conv2d(b, w)
        s_aa = F.conv2d(a * a, w) - mu_a**2
        s_bb = F.conv2d(b * b, w) - mu_b**2
        s_ab = F.conv2d(a * b, w) - mu_a * mu_b
        m = ((2 * mu_a * mu_b + c1) * (2 * s_ab + c2)) / ((mu_a**2 + mu_b**2 + c1) * (s_aa + s_bb + c2))
        vals.append(m.mean().item())
    return float(np.mean(vals))


def _lpips(net):
    key = "lpips_" + net
    if key not in _models:
        import lpips

        _models[key] = lpips.LPIPS(net=net, version="0.1", verbose=False).to(_dev).eval()
    return _models[key]


def _dists():
    if "dists" not in _models:
        from DISTS_pytorch import DISTS

        _models["dists"] = DISTS().to(_dev).eval()
    return _models["dists"]


@torch.no_grad()
def deep(out, gt):
    x, y = _t(out) / 255.0, _t(gt) / 255.0
    r = {}
    for net in ("alex", "vgg"):
        r["lpips_" + net] = float(_lpips(net)(x * 2 - 1, y * 2 - 1).mean())
    r["dists"] = float(_dists()(x, y, batch_average=True))
    return r


def flip(out, gt):
    import flip_evaluator as fe

    err, mean, _ = fe.evaluate(gt.astype(np.float32) / 255.0, out.astype(np.float32) / 255.0, "LDR")
    return float(mean)


def moving_mask(a, b):
    m = (np.abs(b.astype(np.int16) - a.astype(np.int16)).max(-1) > 12).astype(np.uint8)
    return cv2.dilate(m, np.ones((9, 9), np.uint8)) > 0


def sharpness(out, gt, mask):
    if mask.mean() < 0.002:
        return None
    lap = lambda im: np.abs(cv2.Laplacian(cv2.cvtColor(im, cv2.COLOR_RGB2GRAY).astype(np.float32), cv2.CV_32F))
    g = float(lap(gt)[mask].mean())
    return None if g < 1e-6 else float(lap(out)[mask].mean()) / g


PROFILES = ("fast", "full")


@torch.no_grad()
def lpips_vgg(out, gt):
    x, y = _t(out) / 255.0, _t(gt) / 255.0
    return float(_lpips("vgg")(x * 2 - 1, y * 2 - 1).mean())


def score_frame(out, gt, a, b, profile="full"):
    r = {"psnr": psnr(out, gt), "ssim": ssim(out, gt)}
    if profile == "full":
        r["flip"] = flip(out, gt)
        r.update(deep(out, gt))
    else:
        r["lpips_vgg"] = lpips_vgg(out, gt)
    r["sharpness"] = sharpness(out, gt, moving_mask(a, b))
    return r


MOTION_BINS = [0, 4, 16, 48, 1e9]
MOTION_NAMES = ["m0-4", "m4-16", "m16-48", "m48+"]


def region_sse(out, gt, mag=None, occ=None, hud=None):
    se = sse_map(out, gt)
    r = {}
    if mag is not None:
        for name, lo, hi in zip(MOTION_NAMES, MOTION_BINS[:-1], MOTION_BINS[1:]):
            m = (mag >= lo) & (mag < hi)
            r[name] = (float(se[m].sum()), int(m.sum()))
    if occ is not None:
        for k in (0, 1, 2):
            m = occ == k
            r["occ%d" % k] = (float(se[m].sum()), int(m.sum()))
    if hud is not None:
        r["hud"] = (float(se[hud].sum()), int(hud.sum()))
    return r
