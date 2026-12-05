# DOC GERAL inside the video engine (motor.py): builds each block's page.
# A general web documentary for any niche: real footage first, then real photos, Codex only as a fallback; clean captions;
# the 35 pieces of doc_pecas*.py on the words that call for them.
#   {"k": "cena", "img": "<photo>", "key": "word", "t": "..."}               full-frame photo, slow push, clean captions
#   {"k": "cena", "img": "<fallback photo>", "clip": [(src, ss, len, vf)], "t": "..."}   real footage instead (+ @channel credit if on)
#   {"k": "p", "p": "K11", "c": {...}, "cap": True, "clip": [...], "t": "..."}  a piece; with "clip" it plays over the footage
# The HOOK (a documentary opening, fast): a cena may carry
#   "seq": [{"clip": [shots]} | {"img": name}, ...]   hard cuts inside the block, each on a spoken word (~2-3 s apart);
#                                                     a swish on every other cut, the rest dry (user: "tem barulhinho, mas
#                                                     não toda hora") — "som" on an item sets its cut (a name, or None)
#   "titulo": ("CHACO CANYON", "subtitle")            the episode's title card over the picture, landing on a hit
#   "sons": [(t, "hit"), (-1.8, "riser")]             sounds at set moments (negative = seconds before the block ends)
#   "manchetes": [{"tipo": "grande"|"lugar", "texto": "MAY 9, 1980", "diz": "May 9"}]   the 'Manchetes' hook option: headlines
#                                                     on their spoken words; "titulo_estilo": "manchete" = the matching title card
# and the roteiro's HOOK (the first block after the hook) lifts the music during it (caderno10 + musica.py).
# Options (env): DOCGERAL_TEMA=dia|noite (default dia), DOCGERAL_CLIPES=1|0 (real footage on/off), DOCGERAL_LEGENDAS=1|0,
# DOCGERAL_CREDITOS=0|1 (the @channel over footage; default off — the user chose a clean picture).
# Footage lives in _docgeral/clips/<id>.mp4 (+ <id>.source.json from the studio's YouTube tool). Credit rule when on: YouTube
# footage shows its @channel; public archives (archive.org and the like) go on screen without a credit.
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from html import escape as _esc
from pathlib import Path

HERE = Path(__file__).resolve().parent
import base  # noqa: E402  (the package's folders)
import webdoc_assets as WA  # noqa: E402
import efeitos as FX  # noqa: E402  (Frontier's film effects: light leak, dust, tape noise, vintage)
import doc_pecas as DP  # noqa: E402
from doc_pecas import A  # noqa: E402

TEMA = os.environ.get("DOCGERAL_TEMA", "dia")
DP.set_theme(TEMA)
_L = (os.environ.get("CADERNO_LANG") or "pt").strip().lower()      # every language the studio makes (the script's own)
DP.LOC = {"en": "en-US", "es": "es-ES", "pt": "pt-BR"}.get(_L, _L if re.match(r"^[a-z]{2}$", _L) else "pt-BR")
STYLE = (("Bright, natural documentary photograph in full colour: clear daylight, crisp detail, true-to-life colours, calm composition. "
          if TEMA == "dia" else "Documentary photograph, moody and quiet: soft low light, deep shadows, muted colours, fine grain. ")
         + "No text, no letters, no logos, no watermark, nobody's face recognisable as a real person. 16:9 landscape. Scene: ")
FALLBACK = base.ASSETS / "img" / "doc_mesa_road.png"
SFX = True
CLIPES = os.environ.get("DOCGERAL_CLIPES", "1") != "0"
LEGENDAS = os.environ.get("DOCGERAL_LEGENDAS", "1") != "0"
CREDITOS = os.environ.get("DOCGERAL_CREDITOS", "0") == "1"
VHS = os.environ.get("CADERNO_VHS") == "1"      # VHS tape look on the YouTube footage only (vhs_fita.py); photos, graphics
if VHS:                                         # and captions stay clean
    import vhs_fita
    DP.VHS["layer"] = vhs_fita.camada_css()
CLIPS, FRAMES = base.CLIPS, Path(os.environ.get("DOCGERAL_FRAMES") or base.DADOS / "clipframes")
FXP = {}                                        # block -> its film effects (the engine sets it from efeitos.plano)
FPS = 24


def use_images(folder):
    WA.IMG_DIRS.insert(0, Path(folder))


# ── real footage ─────────────────────────────────────────────────────────────────────────────────────
def _shots(b):
    c = b.get("clip")
    if not c:
        return []
    return [tuple(c)] if isinstance(c[0], str) else [tuple(s) for s in c]


def clip_frames(shots, dur):
    """The shots cut to this block's length as numbered JPGs (cached). Too short: slowed a little, then the last frame holds."""
    n = math.ceil(dur * FPS) + 3
    have = sum(float(sh[2]) for sh in shots) * FPS
    slow = min(1.5, max(1.0, n / max(1.0, have)))
    key = hashlib.md5(repr((shots, n, round(slow, 3)) + (("vhs",) if VHS else ())).encode()).hexdigest()[:12]
    d = FRAMES / f"{shots[0][0]}_{key}"
    if (d / "ok").exists():
        return d, len(list(d.glob("[0-9]*.jpg")))
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    k = 0
    for j, shot in enumerate(shots):
        if k >= n:
            break
        src, ss, ln = shot[:3]
        pre = f"{shot[3]}," if len(shot) > 3 and shot[3] else ""      # the source's clean-up: black bars, a channel logo, a lower third
        tmp = d / f"_s{j}"
        tmp.mkdir()
        vf = f"{pre}scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,setpts={slow:.4f}*PTS,fps={FPS}"
        if VHS:
            vf += "," + vhs_fita.filtro_filmagem()
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(ss), "-t", str(float(ln)), "-i", str(CLIPS / f"{src}.mp4"),
                        "-vf", vf, "-q:v", "3", str(tmp / "%04d.jpg")], check=True)
        for f in sorted(tmp.glob("*.jpg")):
            if k >= n:
                break
            k += 1
            f.replace(d / f"{k:04d}.jpg")
        shutil.rmtree(tmp, ignore_errors=True)
    last = d / f"{k:04d}.jpg"
    while k < n:
        k += 1
        shutil.copyfile(last, d / f"{k:04d}.jpg")
    (d / "ok").write_text("1")
    return d, k


def _clip(b, dur):
    shots = _shots(b)
    if not CLIPES or not shots or not all((CLIPS / f"{sh[0]}.mp4").exists() for sh in shots):
        return None
    return clip_frames(shots, dur)


def handles(b):
    """@channel of every YouTube source in the block (from <id>.source.json); public archives get no credit."""
    out = []
    for sh in _shots(b):
        try:
            j = json.loads((CLIPS / f"{sh[0]}.source.json").read_text(encoding="utf-8"))
            yt = "youtu" in f"{j.get('url', '')} {j.get('channel_url', '')}"
            h = (j.get("handle") or j.get("channel") or "") if yt else ""
        except (OSError, ValueError):
            h = ""
        if h and h not in out:
            out.append(h if h.startswith("@") else "@" + h.replace(" ", ""))
    return " / ".join(out)


def credit(b):
    ch = handles(b) if CREDITOS else ""
    return (f"<div class='mono' {A('fade', .3, .4)} style='left:64px;top:52px;z-index:30;font-size:24px;color:{DP.IVORY};opacity:.85;"
            f"text-shadow:0 2px 10px rgba(0,0,0,.8),0 0 3px rgba(0,0,0,.8)'>{ch}</div>") if ch else ""


# ── clean captions ───────────────────────────────────────────────────────────────────────────────────
def _frases(ws):
    """The narration cut into short phrases (a caption line at most, broken on punctuation)."""
    ph, cur = [], []
    for w in ws:
        if cur and (len(" ".join(v[0] for v in cur)) + 1 + len(w[0]) > 40 or len(cur) >= 8):
            ph.append(cur)
            cur = []
        cur.append(w)
        if w[0][-1] in ".?!" or (w[0][-1] in ",;:" and len(cur) >= 4):
            ph.append(cur)
            cur = []
    if cur:
        if ph and len(" ".join(v[0] for v in cur)) < 10:
            ph[-1] += cur
        else:
            ph.append(cur)
    return ph


def captions(ws, s0, key=None, y=952):
    """Short phrases (a line at most), bold white with a soft shadow, the key word in amber; each shows when it is spoken."""
    ph = _frases(ws)
    out = ""
    kk = re.sub(r"\W", "", (key or "").lower())
    for k, p in enumerate(ph):
        t0 = max(0.0, p[0][1] - s0 - .05)
        t2 = (ph[k + 1][0][1] - s0 - .05) if k + 1 < len(ph) else 1e9
        text = " ".join(w for w, _, _ in p)
        s = DP.fit(text, 1600, 50, floor=34)
        html = " ".join((f"<span style='color:{DP.AMBAR}'>{w}</span>" if kk and re.sub(r"\W", "", w.lower()) == kk else w) for w, _, _ in p)
        out += (f"<div class='cap sans' data-t0='{t0:.2f}' data-t2='{t2:.2f}' style='left:0;width:{DP.W}px;top:{y}px;text-align:center;z-index:40;"
                f"font-size:{s}px;opacity:0;text-shadow:0 3px 14px rgba(0,0,0,.85),0 0 4px rgba(0,0,0,.7)'>{html}</div>")
    return out


def _foot():
    return "<div style='position:absolute;left:0;right:0;bottom:0;height:300px;background:linear-gradient(180deg,rgba(0,0,0,0),rgba(0,0,0,.45))'></div>"


# ── the hook: cuts inside a block, sounds on cue, the title card ──────────────────────────────────────
def _cortes(ws, s0, dur, n):
    """n-1 cut times inside a block, each where a word starts, spread as evenly as the words allow (>= .8 s apart)."""
    starts = [w[1] - s0 - .05 for w in ws]
    cuts, last = [], 0.0
    for k in range(1, n):
        ok = [t for t in starts if t > last + .8 and t <= dur - .8]
        if not ok:
            break
        last = min(ok, key=lambda t: abs(t - dur * k / n))
        cuts.append(round(last, 3))
    return cuts


def _som(t, nome):
    return f"<i {A('fade', round(max(0.0, t), 3), .1, sfx=nome)} style='position:absolute;opacity:0'></i>"


def _camada(item, t0, t2, dur):
    """One visual of a sequence, on screen from t0 to t2 (hard cuts): footage from its first frame at t0, or a photo."""
    shots = item.get("clip")
    if shots:
        shots = [tuple(shots)] if isinstance(shots[0], str) else [tuple(s) for s in shots]
    if shots and CLIPES and all((CLIPS / f"{s[0]}.mp4").exists() for s in shots):
        d, n = clip_frames(shots, min(t2, dur) - t0 + .1)
        inner = (f"<div class='full'><img class='vid kb' data-v0='{t0:.3f}' data-z='1.05' data-px='-12' data-py='-4' "
                 f"data-dir='{d.as_uri()}/' data-n='{n}' src='{(d / '0001.jpg').as_uri()}' "
                 f"style='filter:{'none' if VHS else (item.get('grade') or DP.NEW)}'></div>" + DP.VHS["layer"])
    else:
        inner = DP.photo_full(item["img"], grade=item.get("grade"), dark=.08, z=1.07, t0=round(t0 + .02, 2))
        inner = inner.replace("data-a='focus'", "data-a='focus' data-silent='1'", 1)   # the cut's sound is the sequence's call
    return (f"<div class='cut' data-t0='{t0:.3f}' data-t2='{t2:.3f}' style='position:absolute;inset:0;"
            f"opacity:{1 if t0 <= 0 else 0}'>{inner}</div>")


def titulo(txt, sub="", t0=.15, fica=3.4):
    """The episode's title card over the picture: big spaced letters, a thin amber rule, the subtitle; lands on a hit."""
    s = DP.fit(txt, 1500, 150, floor=90)
    return (f"<div class='cap' data-t0='{t0}' data-t2='{t0 + fica:.2f}' style='position:absolute;inset:0;z-index:45;opacity:0;"
            f"background:radial-gradient(ellipse at center,rgba(0,0,0,.45),rgba(0,0,0,.1) 70%)'>"
            f"<div class='sans' {A('rise', t0, .8)} style='left:0;width:{DP.W}px;top:{430 - s // 2}px;text-align:center;"
            f"font-size:{s}px;letter-spacing:.14em;color:#fff;text-shadow:0 6px 30px rgba(0,0,0,.7)'>{txt}</div>"
            f"<div {A('wipe', round(t0 + .35, 2), .6)} style='position:absolute;left:{DP.W // 2 - 90}px;top:{450 + s // 2}px;"
            f"width:180px;height:5px;background:{DP.AMBAR}'></div>"
            f"<div class='cond' {A('rise', round(t0 + .5, 2), .7)} style='left:0;width:{DP.W}px;top:{480 + s // 2}px;"
            f"text-align:center;font-size:36px;letter-spacing:.3em;color:{DP.IVORY}'>{sub}</div></div>" + _som(t0, "hit"))   # (sounds inside a .cap are ignored)


# ── the hook option 'Manchetes' (DG_HOOK=manchetes): news-documentary headlines over the fast cuts ──────────────────
VERMELHO, AMARELO = "#E0342A", "#FFD21F"


def _npal(w):
    w = unicodedata.normalize("NFKD", str(w).lower())
    return re.sub(r"[^a-z0-9]", "", "".join(c for c in w if not unicodedata.combining(c)))


def _quando(diz, ws, s0):
    """Block time where the narration says `diz` (its first word); None when this block does not say it."""
    alvo = [x for x in (_npal(w) for w in str(diz or "").split()) if x]
    pal = [_npal(w[0]) for w in ws]
    for i in range(len(pal) - len(alvo) + 1):
        if alvo and pal[i:i + len(alvo)] == alvo:
            return max(0.0, ws[i][1] - s0 - .05)
    return None


def manchete(m, ws, s0, dur):
    """A date, a number or a hard phrase in big condensed capitals with a red rule drawn under it; or the place in a yellow tag
    above the caption line. It lands on its own spoken words and leaves ~2.6 s later (never past the block)."""
    t0 = _quando(m.get("diz"), ws, s0)
    if t0 is None or t0 > dur - 1.2:
        return ""
    lugar = m.get("tipo") == "lugar"
    t2 = min(dur - .05, t0 + (3.0 if lugar else 2.6))
    txt = _esc(str(m.get("texto") or "").strip())
    if not txt:
        return ""
    if lugar:
        return (f"<div class='cap' data-t0='{t0:.2f}' data-t2='{t2:.2f}' style='position:absolute;left:0;top:858px;width:{DP.W}px;"
                f"text-align:center;z-index:44;opacity:0'><span {A('wipe', round(t0, 2), .45)} style='display:inline-block;"
                f"background:{AMARELO};color:#111;font-family:Cond;font-size:54px;line-height:1;padding:10px 22px 7px;"
                f"box-shadow:0 4px 18px rgba(0,0,0,.35)'>{txt}</span></div>")
    txt = txt.upper()
    s = DP.fit(txt, 1560, 176, face="Cond", floor=96)
    return (f"<div class='cap' data-t0='{t0:.2f}' data-t2='{t2:.2f}' style='position:absolute;inset:0;z-index:44;opacity:0;"
            f"background:radial-gradient(ellipse at 50% 42%,rgba(0,0,0,.34),rgba(0,0,0,0) 62%)'>"
            f"<div style='position:absolute;left:0;width:{DP.W}px;top:{440 - s // 2}px;text-align:center'>"
            f"<span {A('card', round(t0, 2), .5)} style='display:inline-block;position:relative;font-family:Cond;font-size:{s}px;"
            f"line-height:1;color:#fff;letter-spacing:.01em;text-shadow:0 6px 28px rgba(0,0,0,.6),0 2px 6px rgba(0,0,0,.45)'>{txt}"
            f"<i {A('wipe', round(t0 + .22, 2), .5)} style='position:absolute;left:3%;right:3%;bottom:-.1em;height:{max(6, s // 16)}px;"
            f"background:{VERMELHO}'></i></span></div></div>")


def titulo_manchete(txt, sub="", t0=.15, fica=3.4):
    """The title card of the 'Manchetes' hook: the title as a red kicker over the subtitle in big white capitals, a red rule
    drawn under it (no subtitle: the title alone, white); lands on a hit."""
    chamada, linha = (txt, sub) if sub else ("", txt)
    s = DP.fit(linha, 1600, 150, face="Cond", floor=84)
    k = DP.fit(chamada, 1400, 128, face="Cond", floor=80) if chamada else 0
    y = 480 - s // 2
    return (f"<div class='cap' data-t0='{t0}' data-t2='{t0 + fica:.2f}' style='position:absolute;inset:0;z-index:45;opacity:0;"
            f"background:radial-gradient(ellipse at center,rgba(0,0,0,.45),rgba(0,0,0,.1) 70%)'>"
            + (f"<div {A('rise', t0, .6)} style='position:absolute;left:0;width:{DP.W}px;top:{y - k - 4}px;text-align:center;"
               f"font-family:Cond;font-size:{k}px;line-height:1;color:{VERMELHO};text-shadow:0 4px 22px rgba(0,0,0,.75),0 2px 5px rgba(0,0,0,.6)'>{chamada}</div>"
               if chamada else "")
            + f"<div style='position:absolute;left:0;width:{DP.W}px;top:{y}px;text-align:center'><span {A('card', round(t0 + .12, 2), .6)} "
            f"style='display:inline-block;position:relative;font-family:Cond;font-size:{s}px;line-height:1;color:#fff;"
            f"text-shadow:0 6px 30px rgba(0,0,0,.65)'>{linha}<i {A('wipe', round(t0 + .45, 2), .6)} style='position:absolute;"
            f"left:3%;right:3%;bottom:-.12em;height:{max(6, s // 18)}px;background:{VERMELHO}'></i></span></div></div>" + _som(t0, "hit"))


# paper cards of the 'Manchetes' hook (a full-screen beat between the cuts)
PAPEL = "background:radial-gradient(ellipse at 50% 42%,#F4EEE0 0%,#EAE1CD 60%,#D6C8AA 100%);"
TINTAS = ("#5A2D82", "#1E3A5F", "#8C1D18")
TINTA_TXT, RUBRO = "#38332E", "#C8322A"
SEGURA = {"palavra": 3.6, "frase": 3.3, "cartoes": 3.4}


def _tinta(chave):
    return TINTAS[sum(map(ord, str(chave))) % len(TINTAS)]


def _foto_do_bloco(b):
    """The print's picture: the block's own photo, else a frame of its footage, else its still."""
    for it in b.get("seq") or []:
        if it.get("img"):
            return DP.pic(it["img"])
    for it in (b.get("seq") or []) + [b]:
        sh = it.get("clip")
        if sh:
            sh = [tuple(sh)] if isinstance(sh[0], str) else [tuple(s) for s in sh]
            if CLIPES and all((CLIPS / f"{s[0]}.mp4").exists() for s in sh):
                d, n = clip_frames(sh[:1], 1.0)
                return (d / f"{min(n, 12):04d}.jpg").as_uri()
    return DP.pic(b["img"]) if b.get("img") else None


def _print(foto, x, y, w, h, rot, t0, grampo=True):
    """A white-bordered print that slides up into place, tilted, with a paper clip."""
    clip = ("<svg style='position:absolute;left:47%;top:-38px' width='40' height='92' viewBox='0 0 40 92'><path d='M13 62V15a7 7 0 0 1 14 0v51"
            "a12 12 0 0 1-24 0V22' fill='none' stroke='#8a8d92' stroke-width='4' stroke-linecap='round'/></svg>") if grampo else ""
    return (f"<div style='position:absolute;left:{x}px;top:{y}px;width:{w}px;height:{h}px;transform:rotate({rot}deg)'>"
            f"<div {A('move', round(t0, 2), .75, dy=120)} style='position:absolute;inset:0;background:#FBF8F1;padding:16px 16px 50px;"
            f"box-shadow:0 34px 60px -20px rgba(45,35,20,.55),0 4px 12px rgba(45,35,20,.22)'><div style='width:100%;height:100%;"
            f"background:url({foto}) center/cover;filter:saturate(.8) contrast(1.05)'></div>{clip}</div></div>")


def _papel(t0, t2, corpo):
    return (f"<div class='cap' data-t0='{t0:.2f}' data-t2='{t2:.2f}' style='position:absolute;inset:0;z-index:44;opacity:0;{PAPEL}'>"
            f"<style>@font-face{{font-family:SerI;src:url('{DP.url(DP.FONTS / 'EB-Garamond-Italic.ttf')}')}}</style>{corpo}"
            f"<div style='position:absolute;inset:0;box-shadow:inset 0 0 220px rgba(90,70,40,.28)'></div></div>" + _som(t0, "swish"))


def papel(m, ws, s0, dur, b):
    """One of the paper cards, from the moment its words are said (earlier if the block would cut it short)."""
    tipo = m.get("tipo")
    fica = SEGURA.get(tipo, 3.3)
    t = _quando(m.get("diz"), ws, s0)
    if t is None or dur < 2.4:
        return ""
    t0 = max(0.0, min(t, dur - fica))
    t2 = min(dur - .05, t0 + fica)
    foto = _foto_do_bloco(b)
    if tipo == "palavra":
        pal = _esc(str(m.get("palavra") or "").upper())
        tinta = _tinta(pal)
        s = DP.fit(pal, 1840, 430, face="Sans", floor=170)
        y = 540 - int(s * .56)
        letra = lambda z, op: (f"<div style='position:absolute;left:0;width:{DP.W}px;top:{y}px;text-align:center;z-index:{z};opacity:{op}'>"
                               f"<span {A('move', round(t0, 2), .7, dx=-260)} style='display:inline-block;font-family:Sans;font-size:{s}px;"
                               f"letter-spacing:-.035em;line-height:1;color:{tinta}'>{pal}</span></div>")
        corpo = letra(1, 1)
        if foto:
            corpo += (f"<div style='position:absolute;inset:0;z-index:2'>{_print(foto, 610, 250, 700, 470, -3.5, t0 + .45)}</div>"
                      + letra(3, .3))
        leg = _esc(str(m.get("legenda") or ""))
        if leg:
            corpo += (f"<div style='position:absolute;left:0;width:{DP.W}px;top:{770 if foto else 540 + int(s * .5)}px;text-align:center;"
                      f"z-index:4;transform:rotate(-3deg)'><span class='hand' {A('wipe', round(t0 + 1.15, 2), .9)} style='display:inline-block;"
                      f"font-size:90px;color:{tinta}'>{leg}</span></div>")
        return _papel(t0, t2, corpo)
    if tipo == "frase":
        dest = _npal(m.get("destaque") or "")
        partes = []
        for w in str(m.get("texto") or "").split():
            if dest and _npal(w) == dest:
                partes.append(f"<span style='position:relative;display:inline-block;font-family:SerI;font-style:italic;font-weight:400;"
                              f"color:{RUBRO};font-size:1.3em;font-weight:700;margin:0 .1em;line-height:.9'>{_esc(w)}<svg viewBox='0 0 100 12' preserveAspectRatio='none' "
                              f"style='position:absolute;left:-4%;bottom:-.2em;width:108%;height:.34em;overflow:visible'><path "
                              f"{A('draw', round(t0 + .75, 2), .6)} d='M2 8 C 22 3, 48 11, 70 6 S 92 4, 98 7' fill='none' stroke='{RUBRO}' "
                              f"stroke-width='4.5' stroke-linecap='round' vector-effect='non-scaling-stroke'/></svg></span>")
                dest = ""
            else:
                partes.append(_esc(w))
        corpo = (f"<div {A('rise', round(t0, 2), .6)} style='position:absolute;left:150px;top:{330 if foto else 380}px;width:{1020 if foto else 1600}px;"
                 f"font-family:Sans;font-size:92px;line-height:1.24;color:{TINTA_TXT}'>{' '.join(partes)}</div>")
        if foto:
            corpo += _print(foto, 1230, 470, 520, 360, 4, t0 + .3, grampo=False)
        return _papel(t0, t2, corpo)
    if tipo == "cartoes":
        itens = [x for x in m.get("itens") or [] if isinstance(x, dict)][:2]
        if not itens:
            return ""
        x0 = 1000 if foto else 560
        h, gap = 176, 28
        y0 = 540 - (len(itens) * h + (len(itens) - 1) * gap) // 2
        corpo = _print(foto, 170, 250, 660, 470, -3, t0, grampo=True) if foto else ""
        for k, it in enumerate(itens):
            corpo += (f"<div {A('card', round(t0 + .25 + k * .3, 2), .6)} style='position:absolute;left:{x0}px;top:{y0 + k * (h + gap)}px;"
                      f"width:780px;height:{h}px;box-sizing:border-box;padding:22px 34px;background-color:rgba(74,64,52,.88);"
                      f"background-image:linear-gradient(rgba(255,255,255,.07) 1px,transparent 1px),linear-gradient(90deg,"
                      f"rgba(255,255,255,.07) 1px,transparent 1px);background-size:26px 26px;box-shadow:0 18px 40px -18px rgba(40,30,20,.6)'>"
                      f"<div class='ser' style='position:relative;font-size:92px;line-height:1;color:#F6F1E4'>{_esc(str(it.get('valor') or ''))}</div>"
                      f"<div style='font-family:Cond;font-size:36px;letter-spacing:.18em;text-transform:uppercase;color:rgba(246,241,228,.82);"
                      f"margin-top:10px'>{_esc(str(it.get('rotulo') or ''))}</div></div>")
        return _papel(t0, t2, corpo)
    return ""


def matchcut(m, ws, s0, dur):
    """The match cut: 6-12 real photos of one kind of place, 0.14 s each, every one placed so its summit (marked by the vision
    AI) lands on the same screen point; a tick on each cut, a hit as the last one holds. Under the captions (they stay read)."""
    fotos = [f for f in m.get("fotos") or [] if Path(str(f.get("src"))).is_file()]
    if len(fotos) < 6:
        return ""
    passo, fica = .14, .7
    total = len(fotos) * passo + fica
    t = _quando(m.get("diz"), ws, s0)
    if t is None or dur < total:
        return ""
    t0 = max(0.0, min(t, dur - total))
    alvo_x, alvo_y, alto = DP.W / 2, 1080 * .5, 1080 * .46          # every subject centred here, this tall: the "match"
    camadas = ""
    for k, f in enumerate(fotos):
        w, h = float(f["w"]), float(f["h"])
        ax, ay = min(.95, max(.05, float(f["ax"]))), min(.95, max(.05, float(f["ay"])))
        cobre = max(DP.W / w, 1080 / h)
        s = max(cobre * 1.05, alto / (float(f.get("th") or .35) * h))     # the subject brought to the same size
        s = max(s, alvo_x / (ax * w), (DP.W - alvo_x) / ((1 - ax) * w), alvo_y / (ay * h), (1080 - alvo_y) / ((1 - ay) * h))
        s = min(s, cobre * 2.6)                                          # never blown up past this (it would go soft)
        L = min(0.0, max(DP.W - w * s, alvo_x - ax * w * s))
        T = min(0.0, max(1080 - h * s, alvo_y - ay * h * s))
        a = t0 + k * passo
        b = a + passo if k < len(fotos) - 1 else t0 + total
        camadas += (f"<div class='cut' data-t0='{a:.3f}' data-t2='{b:.3f}' style='position:absolute;inset:0;opacity:0;overflow:hidden'>"
                    f"<img src='{Path(f['src']).resolve().as_uri()}' style='position:absolute;left:{L:.0f}px;top:{T:.0f}px;"
                    f"width:{w * s:.0f}px;height:{h * s:.0f}px;filter:saturate(.9) contrast(1.06)'></div>")
    sons = "".join(_som(t0 + k * passo, "tick") for k in range(1, len(fotos))) + _som(t0 + (len(fotos) - 1) * passo, "hit")
    if t0 > 1.0:
        sons += _som(t0 - .9, "riser")
    return (f"<div style='position:absolute;inset:0;z-index:39;pointer-events:none'>{camadas}"
            f"<div class='cut' data-t0='{t0:.3f}' data-t2='{t0 + total:.3f}' style='position:absolute;left:0;right:0;bottom:0;height:300px;"
            f"opacity:0;background:linear-gradient(180deg,rgba(0,0,0,0),rgba(0,0,0,.45))'></div></div>" + sons)


def satelite(m, ws, s0, dur):
    """The dive from space (NASA imagery, drawn by the director): it lands as the place is named, a pin drops on it and its
    name comes up beside it; the block's own footage follows on the cut. Under the captions."""
    d, n = Path(str(m.get("frames") or "")), int(m.get("n") or 0)
    if not n or not (d / "0001.jpg").exists() or dur < 2.5:
        return ""
    total, pouso = n / FPS, 3.7
    t = _quando(m.get("diz"), ws, s0)
    if t is None:
        return ""
    t0 = max(0.0, min(t - pouso + .25, dur - total))
    t2 = min(dur - .02, t0 + total)
    tp = min(t0 + pouso, t2 - .4)
    nome = _esc(str(m.get("nome") or "").upper())
    pino = (f"<div class='cap' data-t0='{tp:.2f}' data-t2='{t2:.2f}' style='position:absolute;inset:0;z-index:44;opacity:0'>"
            f"<div {A('pop2', round(tp, 2), .45)} style='position:absolute;left:{DP.W // 2 - 17}px;top:523px;width:34px;height:34px;"
            f"border-radius:50%;box-sizing:border-box;background:{VERMELHO};border:6px solid #fff;"
            f"box-shadow:0 0 0 12px rgba(224,52,42,.28),0 8px 20px rgba(0,0,0,.55)'></div>"
            f"<div style='position:absolute;left:{DP.W // 2 + 40}px;top:512px'><span {A('wipe', round(tp + .15, 2), .4)} "
            f"style='display:inline-block;background:{AMARELO};color:#111;font-family:Cond;font-size:52px;line-height:1;"
            f"padding:9px 20px 6px;box-shadow:0 4px 18px rgba(0,0,0,.35)'>{nome}</span></div></div>") if nome else ""
    return (f"<div class='cut' data-t0='{t0:.3f}' data-t2='{t2:.3f}' style='position:absolute;inset:0;z-index:39;opacity:0'>"
            f"<img class='vid' data-v0='{t0:.3f}' data-dir='{d.as_uri()}/' data-n='{n}' src='{(d / '0001.jpg').as_uri()}' "
            f"style='position:absolute;inset:0;width:100%;height:100%;object-fit:cover'>"
            f"<div style='position:absolute;inset:0;box-shadow:inset 0 0 240px rgba(0,0,0,.45)'></div></div>"
            + pino + _som(t0 + .05, "whoosh") + _som(tp, "pop"))


def _sons(b, dur):
    return "".join(_som(dur + t if t < 0 else t, nome) for t, nome in b.get("sons") or [])


# ── pictures that must exist ─────────────────────────────────────────────────────────────────────────────
_NOME_IMG = re.compile(r"(?:c|r|q|doc|mc)_[a-z0-9_]+")         # how the director names pictures (Codex, real, stills, examples)


def imagem_existe(nome):
    return bool(nome) and WA.src(str(nome)).exists()


def imagens_faltando(c):
    """The picture names a piece's content asks for that are not on disk."""
    falta, pilha = [], [c]
    while pilha:
        x = pilha.pop()
        if isinstance(x, dict):
            pilha += list(x.values())
        elif isinstance(x, (list, tuple)):
            pilha += list(x)
        elif isinstance(x, str) and _NOME_IMG.fullmatch(x) and not imagem_existe(x):
            falta.append(x)
    return falta


def imagem_de_reserva(*candidatos):
    """The first of these pictures that exists, else the style's own example photo (never an empty frame)."""
    return next((str(n) for n in candidatos if isinstance(n, str) and imagem_existe(n)), "doc_mesa_road")


# ── blocks ───────────────────────────────────────────────────────────────────────────────────────────
def build(i, b, ws, s0, dur, words_plan):
    plan = {"dur": round(dur, 3), "words": words_plan}
    DP.MODE["anim"], DP.MODE["plan"] = True, plan
    k = b["k"]
    clip = _clip(b, dur)
    caps = captions(ws, s0, b.get("key")) if LEGENDAS and (k == "cena" or b.get("cap")) else ""
    fx = FXP.get(i) or {}
    velho = f" {FX.VINTAGE}" if fx.get("vint") else ""          # an aged block: less colour, warmer
    if k == "cena":
        if b.get("seq"):                                        # the hook's fast cuts
            seq = b["seq"]
            cuts = _cortes(ws, s0, dur, len(seq))
            bounds = [0.0] + cuts
            body = "".join(_camada(it, t, bounds[j + 1] if j + 1 < len(bounds) else 1e9, dur)
                           for j, (it, t) in enumerate(zip(seq, bounds)))
            if velho:                                           # a flashback told over cuts (effects by the narrative):
                body = f"<div style='position:absolute;inset:0;filter:{FX.VINTAGE}'>{body}</div>"   # the pictures only
            sons = [(t, it.get("som", "swish" if j % 2 == 0 else None)) for j, (t, it) in enumerate(zip(cuts, seq[1:]))]
            body += "".join(_som(t, nome) for t, nome in sons if nome) + _foot() + credit(b)
        elif clip:
            d, n = clip
            grade = (b.get("grade") or DP.NEW) + velho
            body = (f"<div class='full'><img class='vid kb' data-z='1.04' data-px='-10' data-py='-4' data-dir='{d.as_uri()}/' data-n='{n}' "
                    f"src='{(d / '0001.jpg').as_uri()}' style='filter:{'none' if VHS else grade}'></div>" + DP.VHS["layer"] + _foot() + credit(b))
        else:
            grade = (b.get("grade") or (DP.NEW if DP.THEME["photo"] == "new" else DP.OLD)) + velho if velho else b.get("grade")
            body = DP.photo_full(b["img"], grade=grade, dark=.08, z=1.07) + _foot()
        body += "".join(manchete(m, ws, s0, dur) if m.get("tipo") in ("grande", "lugar")
                        else matchcut(m, ws, s0, dur) if m.get("tipo") == "matchcut"
                        else satelite(m, ws, s0, dur) if m.get("tipo") == "satelite" else papel(m, ws, s0, dur, b)
                        for m in b.get("manchetes") or [])
        if b.get("titulo"):
            body += titulo_manchete(*b["titulo"]) if b.get("titulo_estilo") == "manchete" else titulo(*b["titulo"])
        film = FX.camadas(i, fx, dur, fita=bool(clip and VHS and not b.get("seq")),
                          crt=bool(velho and clip and fx.get("crt", True)))   # light leak, dust or tape noise, the CRT
        return DP.page(body + film + caps + _sons(b, dur), exit=False)
    if k == "cena" and not clip and not b.get("seq") and not imagem_existe(b.get("img")):
        raise FileNotFoundError(f"imagem ausente: {b.get('img')}")   # the engine swaps in a picture that exists
    if k == "p":
        falta = imagens_faltando(b.get("c") or {})
        if falta:
            raise FileNotFoundError(f"imagem ausente: {falta[0]}")    # an empty panel never goes on screen
        DP.CLIPBG["v"] = clip                                   # a piece over real footage instead of its photo
        try:
            h = DP.html(b["p"], b.get("c"), anim=True, plan=plan)
        finally:
            DP.CLIPBG["v"] = None
        if clip:
            h = h.replace("</div><div id='film'>", credit(b) + "</div><div id='film'>", 1)
        film = FX.camadas(i, fx, dur)                                  # the dust (under the captions)
        if caps or b.get("sons") or film:
            h = h.replace("</div><div id='film'>", film + caps + _sons(b, dur) + "</div><div id='film'>", 1)
        return h
    raise KeyError(f"tipo de bloco '{k}' não existe no Doc Geral")
