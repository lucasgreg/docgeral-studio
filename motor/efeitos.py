# -*- coding: utf-8 -*-
# EFEITOS DE FILME — the film effects of Frontier 5.1 in the Doc Geral: the same free stock overlays, the same logic.
#   luz      the film-burn light leak straddles a cut: the first half of the flash ends the outgoing block and the second
#            half opens the incoming one, so the brightest frame sits on the join. Screen blend, dimmed to 0.55. Only
#            between two picture blocks (photo or footage, never a graphic piece), on some cuts: the cut into the episode's
#            title, then every 3rd picture-to-picture cut, at least 12 s apart
#   poeira   the dust overlay screen-blended over every block (under the captions: they stay clean)
#   fita     footage in the VHS tape look gets the tape-noise overlay instead of the dust (a VHS channel's overlay)
#   vintage  every 7th picture block is aged: less colour, warmer, a touch darker; footage among them plays on an old CRT
#            screen (VINTAGE OVERLAY green screen, keyed)
# (Frontier's old-television shot was taken out at the user's request.)
# Everything is laid in the block's page under the captions. The frames are cut once from assets/efeitos into
# dados/efeitos (a few seconds, on the first video).
# DG_EFEITOS (the style's "Efeitos de filme"): contagem (= 1, v21: by count, as above) | narrativa | 0 (off).
#   narrativa (27/set): the director marks the blocks where the story TURNS ("virada": a new place, time or chapter; a
#   paragraph start when the AI could not say) and the ones told as a MEMORY or FLASHBACK ("passado"). The light leak
#   burns only the cuts into a turn (still 12 s apart); the aged look is on the flashback blocks (at most ~1/3 of the
#   film), the CRT screen on the first footage block of each flashback. The dust and the tape noise are the same.
import os
import shutil
import subprocess

import numpy as np
from PIL import Image, ImageFilter

import base

MODO = (os.environ.get("DG_EFEITOS") or "1").strip().lower()
LIGADO = MODO not in ("0", "nao", "não", "off", "desligado")
NARRATIVA = MODO == "narrativa"
VINTAGE_TETO = 1 / 3                # narrativa: at most this share of the picture blocks aged (a history film is all past)
SRC = base.ASSETS / "efeitos"
CACHE = base.DADOS / "efeitos"
FPS = 24
LEAK_DUR = 0.95                    # the file holds two flashes; the first one only (Frontier's ASTRO_LEAK_DUR)
LEAK_STRENGTH = 0.55               # dimmed at the source: full strength whites the frame out
LEAK_EVERY, LEAK_GAP = 3, 12.0     # every 3rd picture-to-picture cut, at least 12 s after the last flash
VINTAGE_EVERY = 7                  # every 7th picture block aged
VINTAGE = "saturate(.70) contrast(.945) brightness(.97) sepia(.16)"
_ok = {}


def _ff(*a):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, a)], check=True)


def _quadros(nome, src, vf, t=None, ext="jpg"):
    d = CACHE / nome
    if not (d / "ok").exists():
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir(parents=True)
        _ff(*(["-t", t] if t else []), "-i", src, "-vf", vf, "-q:v", "3", d / f"%04d.{ext}")
        (d / "ok").write_text("1")
    return d, len(list(d.glob(f"[0-9]*.{ext}")))


def _crt():
    """The vintage overlay's CRT screen keyed out (green -> transparent, the spill taken off the rim): RGBA frames."""
    d = CACHE / "crt"
    if not (d / "ok").exists():
        cru, _ = _quadros("_crt_cru", SRC / "VINTAGE OVERLAY green screen.mp4", f"fps={FPS}", t=3)
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir(parents=True)
        for f in sorted(cru.glob("[0-9]*.jpg")):
            a = np.asarray(Image.open(f).convert("RGB")).astype(np.float32)
            r, g, b = a[..., 0], a[..., 1], a[..., 2]
            verde = g - np.maximum(r, b)
            alfa = 1 - np.clip((verde - 18) / 50, 0, 1)
            a[..., 1] = np.minimum(g, np.maximum(r, b))                  # no green left on the rim
            rgba = np.dstack([a, alfa[..., None] * 255]).astype(np.uint8)
            Image.fromarray(rgba, "RGBA").filter(ImageFilter.SMOOTH).save(d / f"{f.stem}.png", optimize=False)
        shutil.rmtree(cru, ignore_errors=True)
        (d / "ok").write_text("1")
    return d, len(list(d.glob("[0-9]*.png")))


def prepara(tema="dia"):
    """Every frame set on disk (once): {name: (folder, frame count)}. Anything missing leaves that effect out."""
    if not LIGADO:
        return {}
    jobs = {"luz": lambda: _quadros("luz", SRC / "lightleak.mp4", f"fps={FPS}", t=LEAK_DUR),
            "poeira": lambda: _quadros("poeira", SRC / "overlay_dust.mp4", f"fps={FPS}"),
            "fita": lambda: _quadros("fita", SRC / "overlay_vhs.mp4", f"fps={FPS},scale=960:540"),
            "crt": _crt}
    for k, fn in jobs.items():
        try:
            _ok[k] = fn()
        except Exception as e:                                            # noqa: BLE001 - that effect is left out
            print(f"  efeitos: {k} fora ({type(e).__name__}: {str(e)[:80]})", flush=True)
    if "luz" in _ok:                                                      # the flash cut in two at its middle
        d, n = _ok.pop("luz")
        meio = n // 2
        for parte, fs in (("luz_a", range(1, meio + 1)), ("luz_b", range(meio + 1, n + 1))):
            p = CACHE / parte
            if not (p / "ok").exists():
                shutil.rmtree(p, ignore_errors=True)
                p.mkdir(parents=True)
                for j, k in enumerate(fs, 1):
                    shutil.copyfile(d / f"{k:04d}.jpg", p / f"{j:04d}.jpg")
                (p / "ok").write_text("1")
            _ok[parte] = (p, len(fs))
    return _ok


# ── which block gets what ────────────────────────────────────────────────────────────────────────────
def _camada(nome):
    """This video's edit may keep only some layers (variacao.py: nenhum | poeira | luz | poeira+luz | completo)."""
    import variacao
    ef = variacao.ed("efeitos")
    if not ef or ef == "completo":
        return True
    return nome in ef.split("+")


def plano(B, durs, hook=None, tema="dia"):
    """{block: {"in"/"out": flip, "vint": True}} — the same answer for the same roteiro (a re-render of a
    few blocks keeps its neighbours' flashes)."""
    fx = {i: {} for i in range(len(B))}
    if not LIGADO:
        return fx
    h = hook if isinstance(hook, int) else -1
    foto = lambda b: b.get("k") == "cena" and not b.get("manchetes")                         # noqa: E731
    limpo = lambda b: foto(b) and not b.get("seq") and not b.get("titulo")                   # noqa: E731
    if NARRATIVA:
        return _plano_narrativa(B, durs, h, foto, limpo, fx)
    import variacao
    luz_cada, velho_cada = int(variacao.ed("luz_cada", LEAK_EVERY)), int(variacao.ed("velho_cada", VINTAGE_EVERY))
    cands, ultimo, n_luz = 0, -1e9, 0
    t = 0.0
    for i in range(1, len(B)):
        t += durs[i - 1]
        if not (foto(B[i - 1]) and foto(B[i]) and durs[i - 1] >= 1.0 and durs[i] >= 1.0):
            continue
        cands += 1
        if _camada("luz") and (B[i].get("titulo") or (cands % luz_cada == 0 and t - ultimo >= LEAK_GAP)):
            flip = n_luz % 4
            fx[i - 1]["out"], fx[i]["in"] = flip, flip
            ultimo, n_luz = t, n_luz + 1
    n_foto = 0
    for i, b in enumerate(B):
        if i <= h or not limpo(b):
            continue
        n_foto += 1
        if _camada("velho") and n_foto % velho_cada == velho_cada - 1:
            fx[i]["vint"] = True
    return fx


def _plano_narrativa(B, durs, h, foto, limpo, fx):
    """The effects where the story calls for them (the blocks' "virada" / "passado" marks from the director)."""
    t, ultimo, n_luz = 0.0, -1e9, 0
    for i in range(1, len(B)):
        t += durs[i - 1]
        if not (foto(B[i - 1]) and foto(B[i]) and durs[i - 1] >= 1.0 and durs[i] >= 1.0):
            continue
        if B[i].get("titulo") or (B[i].get("virada") and t - ultimo >= LEAK_GAP):
            flip = n_luz % 4
            fx[i - 1]["out"], fx[i]["in"] = flip, flip
            ultimo, n_luz = t, n_luz + 1
    # measured on the first real video: with the v21 pacing a third of the blocks became cuts (seq), and a flashback on one
    # of them got no aged look; here a cut block ages too (doc_engine filters its pictures, never the captions)
    pode = lambda b: foto(b) and not b.get("titulo")          # noqa: E731
    velhos = [i for i, b in enumerate(B) if i > h and pode(b) and b.get("passado")]
    teto = max(1, int(sum(1 for i, b in enumerate(B) if i > h and pode(b)) * VINTAGE_TETO))
    if len(velhos) > teto:                                    # too many: spread evenly over the marked ones
        velhos = [velhos[round(j * len(velhos) / teto)] for j in range(teto)]
    anterior = -9
    for i in velhos:
        fx[i]["vint"] = True
        fx[i]["crt"] = i != anterior + 1                      # the old screen opens a flashback, it does not stay on
        anterior = i
    return fx


# ── the layers in the block's page ───────────────────────────────────────────────────────────────────
_FLIP = ("", "transform:scaleX(-1);", "transform:scaleY(-1);", "transform:scale(-1,-1);")
_CHEIO = "position:absolute;inset:0;width:100%;height:100%;"


def _img(nome, extra, v0=0.0, loop=False, janela=False):
    d, n = _ok[nome]
    ext = ".png" if nome == "crt" else ".jpg"
    return (f"<img class='vid' data-dir='{d.as_uri()}/' data-n='{n}' data-v0='{v0:.3f}'" + (" data-loop='1'" if loop else "")
            + (" data-win='1'" if janela else "") + (f" data-ext='{ext}'" if ext != ".jpg" else "")
            + f" src='{(d / ('0001' + ext)).as_uri()}' style='{_CHEIO}{extra}" + ("visibility:hidden;" if janela else "") + "'>")


def camadas(i, fx, dur, fita=False, crt=False):
    """The block's film layers, to be laid after its pictures and before its captions."""
    if not LIGADO:
        return ""
    out = ""
    if crt and "crt" in _ok:
        out += _img("crt", "", v0=-(i * 1.7 % 3), loop=True)
    grao = "fita" if fita else "poeira"
    if grao in _ok and _camada("poeira"):
        out += _img(grao, "mix-blend-mode:screen;", v0=-(i * 7.3 % 12 if fita else i * 7.3 % 30), loop=True)
    luz = f"mix-blend-mode:screen;filter:brightness({LEAK_STRENGTH});"
    if "in" in fx and "luz_b" in _ok:
        out += _img("luz_b", luz + _FLIP[fx["in"]], v0=0.0, janela=True)
    if "out" in fx and "luz_a" in _ok:
        out += _img("luz_a", luz + _FLIP[fx["out"]], v0=max(0.0, dur - _ok["luz_a"][1] / FPS), janela=True)
    return f"<div style='position:absolute;inset:0;pointer-events:none;overflow:hidden'>{out}</div>" if out else ""

