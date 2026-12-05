# FITA VHS — our tape look for a finished video of any style: the tape's colour + a layer over the picture.
#   colour : half the detail (a tape holds ~half the lines), colour bleeding sideways and sitting off its edges, lifted
#            blacks, softer whites, a warm cast, less saturation, the slight halo of a VCR's sharpening, moving tape noise
#   layer  : scanlines + dark corners (a picture drawn here), a small side-to-side wobble, a quick colour split on every
#            cut. Nothing that crosses the picture: no white tracking band, no noisy strip at the bottom (user: not VHS).
# The captions are NOT taped: given as events they are burned after the look, clean on top (legendas=...).
# Plain ffmpeg; the scanline picture is drawn with PIL on first use (no outside assets). Sound is left as it is.
#   python vhs_fita.py IN.mp4 OUT.mp4 [--ss 12.5 --t 15] [--cortes 1.2,4.8] [--forca 1.0]
import argparse
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
import base  # noqa: E402
ASSETS = base.ASSETS / "vhs"
W, H = 1920, 1080
FONT = base.FONTS / "Inter-ExtraBold.ttf"         # the captions' face (Inter, OFL)


def _assets():
    """scanlines.png (every third line darker + dark corners), drawn once."""
    ASSETS.mkdir(parents=True, exist_ok=True)
    lines = ASSETS / "scanlines.png"
    if not lines.exists():
        a = np.zeros((H, W), np.float32)
        a[::3] = 0.20                                             # the line structure of a CRT picture
        a[1::3] = 0.07
        yy, xx = np.mgrid[0:H, 0:W]
        r = np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2)
        a = np.clip(a + np.clip((r - 0.62) / 0.75, 0, 1) ** 1.6 * 0.55, 0, 1)   # corners fall off
        rgba = np.zeros((H, W, 4), np.uint8)
        rgba[..., 3] = (a * 255).astype(np.uint8)
        Image.fromarray(rgba, "RGBA").save(lines)
    return lines


def cor(glitch="0", forca=1.0, brilho=0.0):
    """The tape colour as one -vf chain (1920x1080 in and out); glitch = when the colour splits (an ffmpeg expression)."""
    f = max(0.2, float(forca))
    return (
        f"scale={W // 2}:{H // 2}:flags=area,scale={W}:{H}:flags=bicubic,format=yuv444p,"
        f"gblur=sigma={4.5 * f:.2f}:sigmaV=0.6:planes=6,"                     # colour bleeds sideways
        f"chromashift=cbh={-round(6 * f)}:crh={round(6 * f)},"               # and sits off its edges
        f"chromashift=cbh={round(16 * f)}:crh={-round(16 * f)}:enable='{glitch}',"   # a split on every cut
        f"curves=all='0/{.05 * f:.3f} 0.5/0.52 1/{1 - .05 * f:.3f}',"
        f"eq=contrast=1.06:saturation={1 - .2 * f:.2f}:gamma=0.98:brightness={brilho:.3f},"
        f"colorbalance=rs={.05 * f:.3f}:gs=.01:bs={-.04 * f:.3f}:rh={.03 * f:.3f}:bh={-.06 * f:.3f},"
        f"unsharp=7:3:{0.7 * f:.2f}:3:3:0,"                                   # the VCR's sharpening halo
        f"noise=c0s={round(9 * f)}:c0f=t:c1s={round(5 * f)}:c1f=t:c2s={round(5 * f)}:c2f=t,"
        f"crop={W - 16}:{H}:x='8+{1.4 * f:.2f}*sin(t*7.3)*sin(t*1.7)+if({glitch},6*sin(n*2.1),0)':y=0,"   # the wobble
        f"scale={W}:{H}"
    )


def filtro(cortes=(), forca=1.0):
    """The whole-video filter graph: [0:v] the video, [1:v] scanlines.png -> [v]."""
    glitch = "+".join(f"between(t,{c - .02:.3f},{c + .10:.3f})" for c in cortes) or "0"
    return (f"[0:v]{cor(glitch, forca)},format=yuv420p[t];"
            f"[1:v]format=rgba[l];[t][l]overlay=0:0:format=auto:shortest=1,format=yuv420p[v]")   # ends with the video


def filtro_filmagem(forca=1.0):
    """For footage cut one shot at a time (a style's clip frames): the tape colour, a split on the shot's first frames, a
    touch brighter to make up for the lines (a small window or a phone averages them into a darker picture). The lines
    themselves are a layer of the page (camada_css), fixed to the screen, so the footage's slow push never moirés them."""
    return cor("lt(t,0.1)", forca, brilho=0.025) + ",format=yuv420p"


def camada_css(linhas=.12, cantos=.30):
    """The line layer over footage in a page: every third line darker, soft dark corners. Lighter than the whole-video
    layer, for the same reason as the brightness above."""
    return (f"<div style='position:absolute;inset:0;pointer-events:none;background:"
            f"repeating-linear-gradient(180deg,rgba(0,0,0,{linhas}) 0 1px,rgba(0,0,0,{linhas / 3:.3f}) 1px 2px,rgba(0,0,0,0) 2px 3px),"
            f"radial-gradient(ellipse at center,rgba(0,0,0,0) 58%,rgba(0,0,0,{cantos}) 100%)'></div>")


def _ts(t):
    t = max(0.0, t)
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def legendas_ass(events, path, key="#FFC23D", y=948, fade=.15):
    """Our clean captions as an .ass file — the Doc Geral page captions' look: Inter ExtraBold, white with a soft dark halo,
    the key word amber, one line centred low. events = [(t0, t2, [(word, is_key)], css_px)], seconds."""
    kc = f"&H{key[5:7]}{key[3:5]}{key[1:3]}&".upper()                     # ASS colours are BGR
    head = "\n".join([
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}", "WrapStyle: 2", "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, "
        "StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        "Style: Cap,Inter ExtraBold,60,&H00FFFFFF,&H00FFFFFF,&H8C000000,&H78000000,0,0,0,0,100,100,0,0,1,2.4,2.2,8,40,40,0,1", "",
        "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"])
    rows = []
    for t0, t2, words, px in events:
        txt = " ".join((f"{{\\c{kc}}}{w}{{\\c&HFFFFFF&}}" if k else w) for w, k in words)
        tags = f"{{\\an8\\pos({W // 2},{y})\\fs{round(px * 1.21)}\\blur3\\fad({int(fade * 1000)},0)}}"   # 1.21: Inter's line height
        rows.append(f"Dialogue: 0,{_ts(t0)},{_ts(t2)},Cap,,0,0,0,,{tags}{txt}")
    Path(path).write_text(head + "\n" + "\n".join(rows) + "\n", encoding="utf-8")
    return path


def aplicar(src, dst, ss=None, t=None, cortes=(), forca=1.0, legendas=None):
    """The look over src -> dst; legendas (caption events, times from src's start) are burned after it, untouched."""
    lines = _assets()
    src, dst = Path(src).resolve(), Path(dst).resolve()
    cut = (["-ss", f"{ss:.3f}"] if ss is not None else []) + (["-t", f"{t:.3f}"] if t is not None else [])
    fc, work = filtro(cortes, forca), None
    if legendas:                    # libass reads the .ass and the font from a working folder (no Windows drive colons)
        work = dst.parent / "_vhs_legendas"
        (work / "fonts").mkdir(parents=True, exist_ok=True)
        if not (work / "fonts" / FONT.name).exists():
            (work / "fonts" / FONT.name).write_bytes(FONT.read_bytes())
        legendas_ass(legendas, work / "caps.ass")
        fc = fc[:-3] + "[v0];[v0]ass=filename=caps.ass:fontsdir=fonts[v]"
    subprocess.run(["ffmpeg", "-v", "error", "-y", *cut, "-i", str(src), "-loop", "1", "-i", str(lines),
                    "-filter_complex", fc, "-map", "[v]", "-map", "0:a?",
                    "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
                    "-shortest", "-movflags", "+faststart", str(dst)], check=True, cwd=str(work) if work else None)
    return dst


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("src"), ap.add_argument("dst")
    ap.add_argument("--ss", type=float), ap.add_argument("--t", type=float)
    ap.add_argument("--cortes", default=""), ap.add_argument("--forca", type=float, default=1.0)
    a = ap.parse_args()
    aplicar(a.src, a.dst, a.ss, a.t, [float(x) for x in a.cortes.split(",") if x], a.forca)
    print(a.dst)
