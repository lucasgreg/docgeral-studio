# -*- coding: utf-8 -*-
"""satelite.py - the dive from space onto a place (a form of the 'Manchetes' hook).

Public-domain NASA imagery from GIBS (no licence fee, credit "NASA EOSDIS GIBS"):
  Blue Marble Next Generation - the cloud-free planet, levels 2-8 (continents to ~600 m/pixel)
  Landsat WELD true colour    - levels 9-12 (regions to ~30 m/pixel: towns, fields, rivers; not rooftops)
The place's coordinates come from OpenStreetMap's geocoder (Nominatim, one request per video).
Tiles are cached in dados/sat_tiles; the dive is written as numbered JPGs (24 fps) the engine plays like footage."""
import json
import math
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path

from PIL import Image

import base

GIBS = "https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/{camada}/default/{matriz}/{z}/{y}/{x}.jpeg"
CAMADAS = [(8, "BlueMarble_NextGeneration", "GoogleMapsCompatible_Level8"),
           (12, "Landsat_WELD_CorrectedReflectance_TrueColor_Global_Annual", "GoogleMapsCompatible_Level12")]
CACHE = base.DADOS / "sat_tiles"
UA = {"User-Agent": "DocGeralStudio/1.0 (local documentary video tool)"}
CREDITO = {"titulo": "Satellite imagery (Blue Marble, Landsat WELD)", "fonte": "NASA EOSDIS GIBS", "licenca": "Public domain (NASA)",
           "autor": "NASA", "pagina": "https://gibs.earthdata.nasa.gov"}
_TRAVA = threading.Lock()
_ULTIMO_GEO = [0.0]


def geocode(q):
    """(lat, lon, short name) of a place from OpenStreetMap's Nominatim (cached; at most one request a second)."""
    f = base.DADOS / "geocode.json"
    cache = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    if q in cache:
        return tuple(cache[q]) if cache[q] else None
    with _TRAVA:
        espera = 1.1 - (time.time() - _ULTIMO_GEO[0])
        if espera > 0:
            time.sleep(espera)
        _ULTIMO_GEO[0] = time.time()
        url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode({"q": q, "format": "json", "limit": 1})
        try:
            d = json.loads(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30).read())
        except Exception:                                              # noqa: BLE001 - no place, no dive
            d = []
    r = [float(d[0]["lat"]), float(d[0]["lon"]), str(d[0].get("name") or q.split(",")[0]).strip()] if d else None
    cache[q] = r
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
    return tuple(r) if r else None


def _camada(z):
    return next((c, m) for teto, c, m in CAMADAS if z <= teto)


def _tile(z, x, y):
    n = 2 ** z
    x, y = x % n, min(n - 1, max(0, y))
    c, m = _camada(z)
    f = CACHE / c / str(z) / str(x) / f"{y}.jpg"                       # per layer: a level may change layer
    if not f.exists():
        dado = urllib.request.urlopen(urllib.request.Request(GIBS.format(camada=c, matriz=m, z=z, x=x, y=y), headers=UA),
                                      timeout=60).read()
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f"{y}.{threading.get_ident()}.part")          # written whole, then renamed: never read half-written
        tmp.write_bytes(dado)
        tmp.replace(f)
    return Image.open(f).convert("RGB")


def _pixel(lat, lon, z):
    n = 256 * 2 ** z
    return (lon + 180) / 360 * n, (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n


def _mosaico(lat, lon, z, w, h):
    """w x h pixels of level z centred on the place. Landsat has no pixels over the open sea (black): there the Blue Marble
    of the same area shows instead."""
    m = _mosaico_nivel(lat, lon, z, w, h)
    if z <= CAMADAS[0][0]:
        return m
    import numpy as np
    zb = CAMADAS[0][0]
    k = 2 ** (z - zb)
    bm = _mosaico_nivel(lat, lon, zb, max(2, int(math.ceil(w / k)) + 2), max(2, int(math.ceil(h / k)) + 2))
    bw, bh = bm.size
    bm = bm.resize((int(round(bw * k)), int(round(bh * k))), Image.BICUBIC)
    x0, y0 = (bm.width - w) // 2, (bm.height - h) // 2
    bm = np.asarray(bm.crop((x0, y0, x0 + w, y0 + h)), dtype=np.float32)
    a = np.asarray(m, dtype=np.float32)
    vazio = (a.max(axis=2) < 14).astype(np.float32)                    # no Landsat pixel here
    from PIL import ImageFilter
    vazio = np.asarray(Image.fromarray((vazio * 255).astype("uint8")).filter(ImageFilter.GaussianBlur(3)), dtype=np.float32)[..., None] / 255
    return Image.fromarray((a * (1 - vazio) + bm * vazio).clip(0, 255).astype("uint8"))


def _mosaico_nivel(lat, lon, z, w, h):
    """w x h pixels of level z centred on the place (tiles fetched side by side)."""
    cx, cy = _pixel(lat, lon, z)
    x0, y0 = cx - w / 2, cy - h / 2
    tx = range(int(math.floor(x0 / 256)), int(math.floor((x0 + w) / 256)) + 1)
    ty = range(int(math.floor(y0 / 256)), int(math.floor((y0 + h) / 256)) + 1)
    pares = [(a, b) for a in tx for b in ty]
    nz = 2 ** z
    unicos = sorted({(a % nz, min(nz - 1, max(0, b))) for a, b in pares})   # the planet wraps: one download per tile
    with ThreadPoolExecutor(8) as ex:
        tiles = dict(zip(unicos, ex.map(lambda p: _tile(z, *p), unicos)))
    m = Image.new("RGB", (w, h))
    for a, b in pares:
        m.paste(tiles[(a % nz, min(nz - 1, max(0, b)))], (int(round(a * 256 - x0)), int(round(b * 256 - y0))))
    return m


def mergulho(lat, lon, pasta, dur=4.4, pouso=3.7, z0=2.7, z1=11.2, fps=24, W=1920, H=1080):
    """The dive as numbered JPGs in `pasta`: the planet, then straight down onto (lat, lon), landing at `pouso` seconds and
    creeping on until `dur`. Drawn at 1280x720 from one mosaic per level (a level's picture is blended into the next one
    as it gets close, so no jump in sharpness shows), scaled to W x H. -> number of frames."""
    pasta = Path(pasta)
    if (pasta / "ok").exists():
        return len(list(pasta.glob("[0-9]*.jpg")))
    pasta.mkdir(parents=True, exist_ok=True)
    iw, ih, folga = 1280, 720, 1.25
    niveis = range(int(math.floor(z0)), int(math.ceil(z1)) + 1)
    mos = {z: _mosaico(lat, lon, z, int(iw * folga), int(ih * folga)) for z in niveis}
    n = int(round(dur * fps))

    def vista(z, zoom):
        """The view at a (fractional) zoom from level z's mosaic."""
        s = 2 ** (zoom - z)
        m = mos[z]
        w, h = iw / s, ih / s
        cx, cy = m.width / 2, m.height / 2
        return m.crop((round(cx - w / 2), round(cy - h / 2), round(cx + w / 2), round(cy + h / 2))).resize((iw, ih), Image.BICUBIC)

    for f in range(n):
        t = f / fps
        u = min(1.0, t / pouso)
        e = .5 - .5 * math.cos(math.pi * u)                            # slow off the planet, fast through, slow onto the place
        zoom = z0 + (z1 - z0) * e + (.25 * (t - pouso) / max(.01, dur - pouso) if t > pouso else 0)
        z = min(max(niveis), max(min(niveis), int(math.floor(zoom))))
        img = vista(z, zoom)
        frac = zoom - z
        if frac > .6 and z + 1 in mos and 2 ** (zoom - z - 1) >= 1 / folga:   # the next level's sharper picture fades in
            img = Image.blend(img, vista(z + 1, zoom), min(1.0, (frac - .6) / .4))
        img.resize((W, H), Image.BICUBIC).save(pasta / f"{f + 1:04d}.jpg", quality=90)
    (pasta / "ok").write_text("1")
    return n
