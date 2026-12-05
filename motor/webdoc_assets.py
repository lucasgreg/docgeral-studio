# Shared assets: cut-outs (rembg, local, optional) and clean plates (OpenCV) of this style's photos, cached; nothing paid.
#   cut_path(name) / plate_path(name) -> Path (made once, cached; the source folder is searched in IMG_DIRS)
import threading
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

import base  # noqa: E402  (the package's folders)

HERE = base.ASSETS
IMG_DIRS = [base.ASSETS / "img"]
CUT, PLATE = base.DADOS / "cut", base.DADOS / "plate"
for d in (CUT, PLATE):
    d.mkdir(parents=True, exist_ok=True)
_SESSION, _LOCK = {}, threading.Lock()


def src(name):
    for d in IMG_DIRS:
        if (d / f"{name}.png").exists():
            return d / f"{name}.png"
    return HERE / "img" / f"{name}.png"


def cut_path(name):
    dst = CUT / f"{name}.png"
    s = src(name)
    if not dst.exists() or dst.stat().st_mtime < s.stat().st_mtime:
        with _LOCK:
            if "s" not in _SESSION:
                try:
                    from rembg import new_session
                except ImportError:                    # rembg is optional: without it the photo stays whole
                    return s
                _SESSION["s"] = new_session("birefnet-general", providers=["CUDAExecutionProvider", "CPUExecutionProvider"])
            from rembg import remove
            remove(Image.open(s).convert("RGB"), session=_SESSION["s"], post_process_mask=True).save(dst)
    return dst


def plate_path(name):
    """The picture without its character: the hole is filled from its surroundings, then softened."""
    dst = PLATE / f"{name}.png"
    s = src(name)
    if not dst.exists() or dst.stat().st_mtime < s.stat().st_mtime:
        import cv2
        im = np.asarray(Image.open(s).convert("RGB"))
        a = np.asarray(Image.open(cut_path(name)).split()[-1])
        h, w = a.shape
        k = max(9, int(min(h, w) * 0.018)) | 1
        mask = cv2.dilate((a > 40).astype(np.uint8) * 255, np.ones((k, k), np.uint8))
        f = 3                                                          # inpaint small (fast), paste back only the hole
        small = cv2.resize(im, (w // f, h // f), interpolation=cv2.INTER_AREA)
        msmall = cv2.resize(mask, (w // f, h // f), interpolation=cv2.INTER_NEAREST)
        fill = cv2.inpaint(cv2.cvtColor(small, cv2.COLOR_RGB2BGR), msmall, 9, cv2.INPAINT_TELEA)
        fill = cv2.cvtColor(cv2.resize(fill, (w, h), interpolation=cv2.INTER_CUBIC), cv2.COLOR_BGR2RGB)
        m = np.asarray(Image.fromarray(mask).filter(ImageFilter.GaussianBlur(k / 2)), dtype=np.float32)[..., None] / 255
        out = (im * (1 - m) + fill * m).astype(np.uint8)
        Image.fromarray(out).save(dst)
    return dst


if __name__ == "__main__":
    import sys
    import time
    t0 = time.time()
    names = sys.argv[1:] or [p.stem for p in (HERE / "img").glob("wd_*.png")]
    for n in names:
        plate_path(n)
        print("ok", n, flush=True)
    print(f"{len(names)} em {time.time() - t0:.0f}s")
