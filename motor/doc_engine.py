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
import variar_visual as _VV  # noqa: E402
_VV.fontes(DP.FACES, TEMA)                        # 31/dez: this video's title and label letters
_L = (os.environ.get("CADERNO_LANG") or "pt").strip().lower()      # every language the studio makes (the script's own)
DP.LOC = {"en": "en-US", "es": "es-ES", "pt": "pt-BR"}.get(_L, _L if re.match(r"^[a-z]{2}$", _L) else "pt-BR")
# AI image prompts: always use the natural "dia" style (bright, clean, true-to-life) so images work well
# with ANY video theme (grafite, dossie, arquivo, natureza, ciencia, noite). The theme affects the
# final render (overlays, grain, color grading), not the raw AI image generation.
STYLE = ("Bright, natural documentary photograph in full colour: clear daylight, crisp detail, "
         "true-to-life colours, calm composition. "
         "No text, no letters, no logos, no watermark, nobody's face recognisable as a real person. 16:9 landscape. Scene: ")
if TEMA == "antigo":                                             # 24/dez: the pictures must look old too, not just grey
    STYLE = ("Authentic black and white archival documentary photograph taken in the period of the scene, early large-format "
             "camera, natural film grain, soft contrast, period clothing and objects only, nothing modern, candid, not staged. "
             "No text, no letters, no logos, no watermark, nobody's face recognisable as a real person. 16:9 landscape. Scene: ")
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


_TRAVAS = {}
_TRAVA = __import__("threading").Lock()


def _trava_de(d):
    with _TRAVA:
        return _TRAVAS.setdefault(str(d), __import__("threading").Lock())


def clip_frames(shots, dur):
    """The shots cut to this block's length as numbered JPGs (cached). Too short: slowed a little, then the last frame holds.
    Mac (14/nov): thread-safe - the engine cuts every block's shots side by side before the render needs them."""
    shots = [tuple(s) for s in shots]
    n = math.ceil(dur * FPS) + 3
    have = sum(float(sh[2]) for sh in shots) * FPS
    slow = min(1.5, max(1.0, n / max(1.0, have)))
    key = hashlib.md5(repr((shots, n, round(slow, 3)) + (("vhs",) if VHS else ())).encode()).hexdigest()[:12]
    d = FRAMES / f"{shots[0][0]}_{key}"
    with _trava_de(d):
        return _clip_frames(shots, n, slow, d)


def pedidos_de_clip(b, ws, s0, dur):
    """Mac (14/nov): the (shots, length) the block's page will ask clip_frames for - the same arithmetic as build - so they
    can be cut beforehand, all blocks side by side (the VHS look costs ~3 s per 4 s shot; one at a time it held the
    render ~40 s before the first block)."""
    out = []
    sh = _shots(b)
    if sh:
        out.append((sh, dur))
    seq = b.get("seq") if b.get("k") == "cena" else None
    if seq:
        cuts = _cortes_diz(ws, s0, dur, seq) or _cortes(ws, s0, dur, len(seq))
        bounds = [0.0] + cuts
        for j, (it, t0) in enumerate(zip(seq, bounds)):
            t2 = bounds[j + 1] if j + 1 < len(bounds) else 1e9
            s = it.get("clip")
            if s:
                s = [tuple(s)] if isinstance(s[0], str) else [tuple(x) for x in s]
                out.append((s, min(t2, dur) - t0 + .1))
    return [(s, d) for s, d in out if all((CLIPS / f"{x[0]}.mp4").exists() for x in s)]


def _clip_frames(shots, n, slow, d):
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


FONTE_TXT = {"ia": {"pt": "Ilustração gerada por IA", "es": "Ilustración generada por IA", "en": "AI-generated illustration"},
             "arq": {"pt": "Arquivo público", "es": "Archivo público", "en": "Public archive"}}


def fonte_da_cena(b):
    """Where the picture of this scene comes from, for the 'Dossiê' look's SOURCE line (the reference shows it on every
    shot): the YouTube channel, Pexels/Pixabay/Internet Archive for stock, 'public archive' for real photos and, honestly,
    'AI-generated illustration' for generated pictures."""
    lg = (os.environ.get("CADERNO_LANG") or "en")[:2]
    out = []
    for sh in _shots(b):
        try:
            j = json.loads((CLIPS / f"{sh[0]}.source.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        u = f"{j.get('url', '')} {j.get('channel_url', '')}".lower()
        nome = ("Pexels" if "pexels" in u else "Pixabay" if "pixabay" in u else "Internet Archive" if "archive.org" in u
                else (j.get("channel") or j.get("uploader") or "").strip())
        tit = str(j.get("title") or "").strip()
        if nome and nome not in " ".join(out):
            out.append(nome + (f" · {tit[:60]}" if tit and "youtu" in u else ""))
    if out:
        return " / ".join(out[:2])
    import doc_pecas7 as P7                                       # the words in the narration's language (14 of them)
    img = str(b.get("img") or "")
    if img.startswith("c_"):
        return P7.tr("ia")
    if img.startswith(("r_", "mc_")):
        return P7.tr("arquivo")
    return ""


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
    import variacao
    starts = [w[1] - s0 - .05 for w in ws]
    cuts, last = [], 0.0
    r = variacao.acaso("cortes", round(s0, 2))                         # 31/dez: never equal slices
    pesos = [r.uniform(.45, 1.7) if r else 1.0 for _ in range(n)]
    for k in range(1, n):
        ok = [t for t in starts if t > last + .8 and t <= dur - .8]
        if not ok:
            break
        last = min(ok, key=lambda t: abs(t - dur * sum(pesos[:k]) / sum(pesos)))
        cuts.append(round(last, 3))
    return cuts


def _norm(w):
    import unicodedata
    w = unicodedata.normalize("NFKD", str(w or "").lower())
    return re.sub(r"[^a-z0-9]", "", "".join(ch for ch in w if not unicodedata.combining(ch)))


def _cortes_diz(ws, s0, dur, seq):
    """Mac (14/nov): the director's beats - each picture comes in ON the word that names it (the word's real start in the
    voice, from DarkPlanner's / Fish's word timings). None when a beat's word is not found: the even cuts instead."""
    if not any(it.get("diz") for it in seq[1:]):
        return None
    anc, j0, last = {0: 0.0}, 0, 0.0                          # the beats: pictures pinned to their word
    for j, it in enumerate(seq[1:], 1):
        if not it.get("diz"):
            continue
        alvo = _norm(it["diz"])
        k = next((k for k in range(j0, len(ws)) if _norm(ws[k][0]) == alvo and ws[k][1] - s0 - .08 > last + .5), None)
        if k is None:
            return None
        anc[j] = round(min(ws[k][1] - s0 - .08, dur - .6), 3)
        j0, last = k + 1, anc[j]
    cuts = []                                                 # Mac (14/nov): more pictures of the same thing between
    for j in range(1, len(seq)):                              # two beats share that stretch evenly
        if j in anc:
            cuts.append(anc[j])
            continue
        a = max(x for x in anc if x < j)
        b = min([x for x in anc if x > j], default=len(seq))
        tb = anc[b] if b in anc else dur
        cuts.append(round(anc[a] + (tb - anc[a]) * (j - a) / (b - a), 3))
    if cuts[0] < .4 or cuts[-1] > dur - .3 or any(c2 - c1 < .4 for c1, c2 in zip(cuts, cuts[1:])):
        return None
    return cuts


SOM_CORTE = os.environ.get("DG_SOM_CORTE") == "1"   # Mac 14/nov: no sound on scene changes (the student: "irritante",
                                                     # worse on fast cuts); the sounds of the motions inside a scene stay


def _som_troca(t, nome):
    """A scene-change sound (cut, transition, whip): only when DG_SOM_CORTE=1."""
    return _som(t, nome) if SOM_CORTE else ""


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
    import variar_visual as VV
    dy, entra = VV.titulo_estilo()
    s = DP.fit(txt, 1500, 150, floor=90)
    return (f"<div class='cap' data-t0='{t0}' data-t2='{t0 + fica:.2f}' style='position:absolute;inset:0;z-index:45;opacity:0;"
            f"background:radial-gradient(ellipse at center,rgba(0,0,0,.45),rgba(0,0,0,.1) 70%)'>"
            f"<div class='sans' {A(entra, t0, .8)} style='left:0;width:{DP.W}px;top:{430 + dy - s // 2}px;text-align:center;"
            f"font-size:{s}px;letter-spacing:.14em;color:#fff;text-shadow:0 6px 30px rgba(0,0,0,.7)'>{txt}</div>"
            f"<div {A('wipe', round(t0 + .35, 2), .6)} style='position:absolute;left:{DP.W // 2 - 90}px;top:{450 + dy + s // 2}px;"
            f"width:180px;height:5px;background:{DP.AMBAR}'></div>"
            f"<div class='cond' {A('rise', round(t0 + .5, 2), .7)} style='left:0;width:{DP.W}px;top:{480 + dy + s // 2}px;"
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
        return (f"<div class='cap' data-t0='{t0:.2f}' data-t2='{t2:.2f}' style='position:absolute;left:0;top:{150 if _ed('titulo_pos', '') == 'alto' else 858}px;width:{DP.W}px;"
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


# ── Mac (14/nov): transitions between scenes (the studio's "Transição entre cenas", DG_TRANSICAO) ───────────────────────
TRANSICAO = os.environ.get("DG_TRANSICAO", "corte")


def tipo_transicao(i):
    """corte | flash | zoom | misto (zoom, flash, corte in turn)."""
    import variar_visual as VV
    sorteada = VV.transicao_do_bloco(i)                       # 31/dez: this video's own set of transitions
    if sorteada:
        return sorteada
    t = TRANSICAO if TRANSICAO in ("corte", "flash", "zoom", "misto") else "corte"
    return ("zoom", "flash", "corte")[i % 3] if t == "misto" else t


def transicao(tipo, t0=0.0):
    """The scene enters with a white flash (two frames + a short tail, a swish) or a zoom punch (out of a blur, 0.35 s)."""
    import variar_visual as VV
    nova = VV.entrada(tipo, t0)
    if nova is not None:
        return nova
    if tipo == "flash":
        return (f"<div class='cut' data-t0='{t0:.3f}' data-t2='{t0 + .07:.3f}' style='position:absolute;inset:0;z-index:60;"
                f"background:#fff;opacity:0;pointer-events:none'></div>"
                f"<div class='cut' data-t0='{t0 + .07:.3f}' data-t2='{t0 + .17:.3f}' style='position:absolute;inset:0;z-index:60;"
                f"background:#fff;opacity:0;mix-blend-mode:screen;filter:opacity(.45)'></div>" + _som_troca(t0, "swish"))
    if tipo == "zoom":
        return ("<script>(window.EXTRA=window.EXTRA||[]).push(function(t){var c=document.getElementById('cam');if(!c)return;"
                f"var u=Math.max(0,Math.min(1,(t-{t0:.3f})/.35));if(t<{t0:.3f})u=1;var e=1-Math.pow(1-u,3);"
                "c.style.transform='scale('+(1.16-.16*e).toFixed(4)+')';"
                "if(u<1){c.style.filter='blur('+((1-e)*9).toFixed(2)+'px)'}else if(c.style.filter.indexOf('blur')===0&&t<1)"
                "{c.style.filter=''}});</script>" + _som_troca(t0, "whoosh"))
    return ""


def abertura_impacto(ws, s0, dur):
    """The 'Impacto' opening: the first sentence alone on black, big words landing as they are spoken, the last one in
    the accent; then the picture cuts in with a flash."""
    fim = None
    for k, w in enumerate(ws):
        if re.search(r"[.!?…]$", w[0]) or k == len(ws) - 1:
            fim = k
            break
        if w[1] - s0 > 5.5:
            fim = k
            break
    if fim is None or not ws:
        return ""
    t_fim = min(dur - .4, ws[fim][2] - s0 + .2)
    palavras = ws[:fim + 1]
    txt = " ".join(w[0] for w in palavras)
    s = DP.fit(txt, 1500 * (2 if len(palavras) > 5 else 1), 120, floor=64)
    spans = "".join(f"<span {A('rise', round(max(0.0, w[1] - s0 - .04), 2), .4)} style='display:inline-block;margin:0 .13em;"
                    f"color:{DP.AMBAR if k == len(palavras) - 1 else '#fff'}'>{_esc(w[0])}</span> "
                    for k, w in enumerate(palavras))
    return (f"<div class='cut' data-t0='0' data-t2='{t_fim:.3f}' style='position:absolute;inset:0;z-index:58;background:#08090B;"
            f"opacity:1;display:flex;align-items:center;justify-content:center;text-align:center;padding:0 170px'>"
            f"<div class='sans' style='position:static;font-size:{s}px;line-height:1.12'>{spans}</div></div>"
            + transicao("flash", t_fim))


# ── Mac (14/nov): camera moves on footage/photo scenes (the director's "fx" per block) ─────────────────────────────────
MOVIMENTOS = ("dolly", "punch", "shake", "whip", "glitch", "foco")


def _quando_chave(ws, s0, key, dur):
    """The block time of its key word (the word the director highlighted); a third of the block when there is none."""
    k = re.sub(r"\W", "", str(key or "").lower())
    for w in ws:
        if k and re.sub(r"\W", "", w[0].lower()) == k:
            return max(.15, min(dur - .5, w[1] - s0))
    return max(.3, dur * .33)


def movimento(fx, tk=1.0, dur=5.0):
    """The scene's picture moves (only the picture: captions and graphics stay still):
    dolly = a steady push-in · punch = a zoom hit on the key word · shake = a camera shake on it · whip = a whip pan in at
    the start · glitch = a digital glitch at the start · foco = the edges darken and the centre comes closer."""
    if fx not in MOVIMENTOS:
        return ""
    js = {
        "dolly": f"var u=Math.min(1,t/{dur:.2f});s=1.0+.16*u;r=.8*u;",
        "punch": f"var d=t-{tk:.3f};if(d>=0){{var a=Math.min(1,d/.12),b=Math.max(0,Math.min(1,(d-.12)/.6));"
                 "s=1+.13*a-.08*(1-Math.pow(1-b,3))*a;}",
        "shake": f"var d=t-{tk:.3f};if(d>=0&&d<.6){{var k=(1-d/.6);x=Math.sin(d*61)*22*k;y=Math.cos(d*47)*14*k;r=Math.sin(d*33)*1.2*k;s=1.05;}}"
                 "else if(d>=.6){s=1.05;}",
        "whip": "if(t<.32){var u=t/.32,q=1-Math.pow(1-u,3);x=(1-q)*-520;bl=(1-q)*22;}",
        "glitch": "if(t<.42){var f=Math.floor(t*30);x=((f*37)%7-3)*14;y=((f*53)%5-2)*6;hue=(f%3)*40;if(f%4==1)op=.55;}",
        "foco": f"var u=Math.min(1,t/{max(1.0, dur * .8):.2f});s=1.0+.10*u;vg=.9*u;",
    }[fx]
    som = {"punch": _som(tk, "thud"), "shake": _som(tk, "thud"), "whip": _som_troca(0.0, "whoosh"), "glitch": _som(0.0, "zip")}.get(fx, "")
    return ("<div class='vg-fx' style='position:absolute;inset:0;z-index:30;pointer-events:none;opacity:0;"
            "background:radial-gradient(ellipse at 50% 48%,rgba(0,0,0,0) 35%,rgba(0,0,0,.95) 100%)'></div>"
            "<script>(window.EXTRA=window.EXTRA||[]).push(function(t){var s=1,x=0,y=0,r=0,bl=0,hue=0,op=1,vg=0;"
            + js +
            "document.querySelectorAll('#cam .full').forEach(function(e){e.style.transformOrigin='50% 50%';"
            "e.style.transform='translate('+x.toFixed(1)+'px,'+y.toFixed(1)+'px) scale('+s.toFixed(4)+') rotate('+r.toFixed(3)+'deg)';"
            "e.style.filter=(bl?'blur('+bl.toFixed(1)+'px) ':'')+(hue?'hue-rotate('+hue+'deg) saturate(1.6)':'');e.style.opacity=op});"
            "var v=document.querySelector('.vg-fx');if(v)v.style.opacity=vg.toFixed(3)});</script>" + som)


def punch_nos_cortes():
    """The 'Cinema' opening: every new picture of the hook lands with a zoom punch (1.14 -> 1.0 in 0.3 s) and a swish."""
    return ("<script>(window.EXTRA=window.EXTRA||[]).push(function(t){document.querySelectorAll('.cut').forEach(function(e){"
            "if(e.dataset.punch===undefined)return;var a=+e.dataset.t0,u=Math.max(0,Math.min(1,(t-a)/.3)),q=1-Math.pow(1-u,3);"
            "e.style.transform='scale('+(1.14-.14*q).toFixed(4)+')';e.style.filter=u<1?'blur('+((1-q)*5).toFixed(2)+'px)':''})});</script>")


def flashes_nos_cortes(cuts):
    return "".join(transicao("flash", t) for t in cuts)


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


def _imagens_do_video():
    """Todas as imagens do proprio video que existem em disco (as de IA c_*, os quadros r_* e as fotos q_*)."""
    achou = []
    for d in WA.IMG_DIRS:
        try:
            achou += sorted(p.stem for p in Path(d).glob("*.png") if p.stem.startswith(("c_", "r_", "q_")) and p.stat().st_size > 5000)
        except OSError:
            pass
    return achou


def imagem_de_reserva(*candidatos, viz=()):
    """A imagem que falta vira, nesta ordem: (1) uma variacao do proprio bloco, (2) a imagem do vizinho mais proximo DO MESMO
    VIDEO, (3) qualquer imagem do video. A foto de exemplo (estrada no deserto) so entra se o video nao tem NENHUMA imagem
    (21/nov: ela foi parar num video de caca da 2a guerra porque a imagem do bloco falhou)."""
    for n in list(candidatos) + list(viz):
        if isinstance(n, str) and imagem_existe(n):
            if n != candidatos[0] if candidatos else True:
                print(f"  AVISO: imagem '{candidatos[0] if candidatos else '?'}' não existe — usei '{n}' do mesmo vídeo", flush=True)
            return str(n)
    todas = _imagens_do_video()
    if todas:
        # 28/nov: antes era SEMPRE todas[0] (a 1a em ordem alfabetica: no Kitigoma um documento cinza do censo cobriu
        # minutos). Agora: uma do mesmo assunto (c_x_2 -> c_x); senao fotos/quadros reais antes das de IA, em rodizio.
        nome0 = str(candidatos[0]) if candidatos and candidatos[0] else "?"
        raiz = re.sub(r"_\d+$", "", nome0)
        mesmas = [n for n in todas if re.fullmatch(re.escape(raiz) + r"(_\d+)?", n)]
        reais = [n for n in todas if n.startswith(("q_", "r_"))]
        pool = mesmas or reais or todas
        esc = pool[int(hashlib.md5(nome0.encode()).hexdigest(), 16) % len(pool)]
        print(f"  AVISO: imagem '{nome0}' não existe — usei '{esc}' do mesmo vídeo", flush=True)
        return esc
    print(f"  AVISO: imagem '{candidatos[0] if candidatos else '?'}' não existe e o vídeo não tem outra: foto de exemplo", flush=True)
    return "doc_mesa_road"


def _clipe_de_fora(sh):
    """Filmagem cujo titulo ou canal esta em outro idioma que o da narracao (video em ingles): costuma trazer escrita
    queimada na imagem, entao nao entra."""
    if (os.environ.get("CADERNO_LANG") or "")[:2] != "en":
        return False
    try:
        j = json.loads((CLIPS / f"{sh[0]}.source.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return not all(_titulo_no_idioma(str(j.get(k) or "")) for k in ("title", "channel"))


def _sem_estrangeiro(b):
    for it in [b] + list(b.get("seq") or []):
        shots = _shots(it)
        if not shots:
            continue
        bons = [list(x) for x in shots if not _clipe_de_fora(x)]
        if len(bons) == len(shots):
            continue
        if bons:
            it["clip"] = bons
        else:
            it.pop("clip", None)
            if it is not b and not it.get("img"):
                it["img"] = b.get("img") or "?"          # _sem_buraco finds a picture of this video
    return b


def _sem_buraco(b):
    """Mac (14/nov): never a black frame - a cut, a scene or a piece that asks for a picture that is not on disk (an AI
    image that failed) drops that cut, or takes the nearest picture that exists (this block's own variants).
    NÃO usa imagens de vizinhos (podem ser assuntos totalmente diferentes -> ruas aleatórias)."""
    b = json.loads(json.dumps(b))
    viz = [v for v in (b.pop("_viz", None) or []) if isinstance(v, str)]    # os vizinhos do MESMO video
    b = _sem_estrangeiro(b)
    if b.get("k") == "cena" and not b.get("seq") and not b.get("clip") and not b.get("img"):
        b["img"] = imagem_de_reserva(viz=viz)
    seq = b.get("seq")
    if seq:
        bons = [it for it in seq if it.get("clip") or imagem_existe(it.get("img"))]
        if len(bons) < len(seq):
            b["seq"] = bons or [{"img": imagem_de_reserva(b.get("img"), viz=viz)}]
    proprias = [it.get("img") for it in b.get("seq") or [] if it.get("img")]
    # Gera variações do próprio nome da imagem (_2, _3, etc.) como fallback
    variacoes_proprias = []
    if b.get("img"):
        base_img = b["img"]
        variacoes_proprias = [base_img] + [f"{base_img}_{i}" for i in range(2, 6)]
    if b.get("img") and not imagem_existe(b["img"]):
        b["img"] = imagem_de_reserva(*variacoes_proprias, viz=viz)
    if isinstance(b.get("c"), dict):
        falta = set(imagens_faltando(b["c"]))
        if falta:
            # Para peças (gráficos), usa variações do próprio bloco
            variacoes = variacoes_proprias or [b.get("img")]
            troca = imagem_de_reserva(*variacoes, viz=viz)

            def tira(x):
                if isinstance(x, dict):
                    return {k: tira(v) for k, v in x.items()}
                if isinstance(x, list):
                    return [tira(v) for v in x]
                return troca if isinstance(x, str) and x in falta else x
            b["c"] = tira(b["c"])
    return b


# ── blocks ───────────────────────────────────────────────────────────────────────────────────────────
def _titulo_no_idioma(t):
    """O titulo do video de origem so vai para a tela se estiver no idioma da narracao (um canal brasileiro punha
    portugues na legenda de um video em ingles). Na duvida fica so o nome do canal."""
    lg = (os.environ.get("CADERNO_LANG") or "en")[:2].lower()
    fora = {"de", "do", "da", "no", "na", "um", "uma", "em", "como", "era", "el", "la", "los", "las", "del", "le", "les",
            "des", "der", "die", "das", "und", "il", "di", "dos", "das", "vida", "passado", "historia"}
    if lg == "en":
        return not any(ch.isalpha() and ord(ch) > 127 for ch in t) and not any(w in fora for w in re.findall(r"[a-z]+", t.lower()))
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "estudio"))
        import idioma
        return (idioma.local(t) or "")[:2] == lg
    except Exception:                                            # noqa: BLE001
        return False


def _legenda_antiga(it):
    """The source line of the old-archive look: "Film: title, channel" or "what it shows · author · archive". Only what is
    really known about the file; a generated picture says it is generated."""
    for sh in _shots(it):
        try:
            j = json.loads((CLIPS / f"{sh[0]}.source.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        u = str(j.get("url") or "")
        canal = str(j.get("channel") or "").strip()
        tit = re.sub(r"\s*[|#(\[].*$", "", str(j.get("title") or "")).strip()[:80]
        tit = tit if _titulo_no_idioma(tit) else ""
        canal = canal if _titulo_no_idioma(canal) else ""
        if "pexels" in u or "pixabay" in u:
            return f"Film: {canal}" if canal else ""
        if tit or canal:
            return "Film: " + ", ".join(x for x in (tit, canal) if x)
        return ""                                       # sem nada no idioma do video: sem legenda
    nome = str(it.get("img") or "")
    for d in WA.IMG_DIRS:
        try:
            c = json.loads((Path(d) / "creditos.json").read_text(encoding="utf-8")).get(nome)
        except (OSError, ValueError, AttributeError):
            continue
        if c:
            tit = re.sub(r"^File:|\.(jpe?g|png|tiff?)$", "", str(c.get("titulo") or ""), flags=re.I).strip()[:80]
            tit = tit if _titulo_no_idioma(tit) else ""
            return " · ".join(x for x in (tit, str(c.get("autor") or "").strip()[:50], str(c.get("fonte") or "").strip()) if x)
    return fonte_da_cena(it)


def _ed(chave, padrao):
    import variacao
    return variacao.ed(chave, padrao)


def _cena_antiga(i, b, ws, s0, dur, clip, caps, fx):
    import doc_pecas10 as P10
    seq = b.get("seq")
    itens = seq or [b]
    cortes = (_cortes_diz(ws, s0, dur, seq) or _cortes(ws, s0, dur, len(seq))) if seq else []
    limites = [0.0] + cortes
    corpo = ""
    pula = -1
    parada = lambda x: not x.get("clip") and not x.get("foco") and imagem_existe(x.get("img"))          # noqa: E731
    for j, (it, t0) in enumerate(zip(itens, limites)):
        t2 = limites[j + 1] if j + 1 < len(limites) else dur
        if j == pula:
            continue
        if (i % int(_ed("par_cada", 6)) == 1 and pula < 0 and j + 1 < len(itens) and (i or j) and parada(it) and parada(itens[j + 1])
                and it.get("img") != itens[j + 1].get("img")
                and (limites[j + 2] if j + 2 < len(limites) else dur) - t0 <= 5):           # a pair side by side, now and then
            pula = j + 1
            t2 = limites[j + 2] if j + 2 < len(limites) else dur
            dois = [it["img"], itens[j + 1]["img"]]
            uma = P10.par([f"src='{DP.pic(n)}'" for n in dois], [P10._aspecto(DP.WA.src(n)) for n in dois], t0, t2,
                          fonte=_legenda_antiga(it))
            corpo += (f"<div class='cut' data-t0='{t0:.3f}' data-t2='{t2 if j + 2 < len(itens) else 1e9:.3f}' "
                      f"style='position:absolute;inset:0;opacity:{1 if t0 <= 0 else 0}'>{uma}</div>")
            continue
        shots = it.get("clip")
        if shots:
            shots = [tuple(shots)] if isinstance(shots[0], str) else [tuple(s) for s in shots]
        quadros = clip if not seq else (clip_frames(shots, t2 - t0 + .1) if shots and CLIPES
                                        and all((CLIPS / f"{s[0]}.mp4").exists() for s in shots) else None)
        if quadros:
            d, n = quadros
            src = f"class='vid' data-v0='{t0:.3f}' data-dir='{d.as_uri()}/' data-n='{n}' src='{(d / '0001.jpg').as_uri()}'"
            asp = P10._aspecto(d / "0001.jpg")
        else:
            if not imagem_existe(it.get("img")):
                raise FileNotFoundError(f"imagem ausente: {it.get('img')}")
            src = f"src='{DP.pic(it['img'])}'"
            asp = P10._aspecto(DP.WA.src(it["img"]))
        if it.get("foco") and not quadros:
            modo = "foco"
        elif i == 0 and j == 0:
            modo = "cheia"                               # the opening: full screen, a slow push into the face
        else:                                            # full screen is the rule; the frame is a short visit
            modo = "cheia"
            if (i + j) % 3 == 2:
                modo = "avanca" if t2 - t0 > 2.6 else "moldura"
        if quadros and modo != "cheia":
            asp = 4 / 3                                  # framed footage is 4:3, as in the reference
        uma = P10.vista(src, asp, modo, t0, t2, foco=it.get("foco"), fonte=_legenda_antiga(it), ws=ws, s0=s0, dur=dur,
                        zf=1.3 if i == 0 and j == 0 else _ed("zoom_antigo", 1.13))
        corpo += (f"<div class='cut' data-t0='{t0:.3f}' data-t2='{t2 if j + 1 < len(itens) else 1e9:.3f}' "
                  f"style='position:absolute;inset:0;opacity:{1 if t0 <= 0 else 0}'>{uma}</div>") if len(itens) > 1 else uma
    if b.get("titulo"):
        t0t = max(.15, dur - 3.8) if b.get("titulo_fim") else .15
        corpo += P10.titulo(*b["titulo"], t0=t0t)
    film = FX.camadas(i, fx, dur)
    return DP.page(corpo + P10.ANIM + film + caps, exit=False)


def build(i, b, ws, s0, dur, words_plan):
    import variar_visual as VV
    html = _build(i, b, ws, s0, dur, words_plan)
    return VV.veste(html, i, b, DP.THEME.get("name"))       # 31/dez: this video's layers (framing, motion, colour...)


def _build(i, b, ws, s0, dur, words_plan):
    b = _sem_buraco(b)
    plan = {"dur": round(dur, 3), "words": words_plan}
    DP.MODE["anim"], DP.MODE["plan"] = True, plan
    k = b["k"]
    clip = _clip(b, dur)
    caps = captions(ws, s0, b.get("key")) if LEGENDAS and not b.get("sem_legenda") and (k == "cena" or b.get("cap")) else ""
    fx = FXP.get(i) or {}
    velho = f" {FX.VINTAGE}" if fx.get("vint") else ""          # an aged block: less colour, warmer
    if k == "cena" and DP.THEME.get("name") == "antigo":      # Mac 24/dez: full / framed / spotlight, all black and white
        return _cena_antiga(i, b, ws, s0, dur, clip, caps, fx)
    if k == "cena":
        if b.get("seq"):                                        # the hook's fast cuts
            seq = b["seq"]
            cuts = _cortes_diz(ws, s0, dur, seq) or _cortes(ws, s0, dur, len(seq))
            bounds = [0.0] + cuts
            body = "".join(_camada(it, t, bounds[j + 1] if j + 1 < len(bounds) else 1e9, dur)
                           for j, (it, t) in enumerate(zip(seq, bounds)))
            if velho:                                           # a flashback told over cuts (effects by the narrative):
                body = f"<div style='position:absolute;inset:0;filter:{FX.VINTAGE}'>{body}</div>"   # the pictures only
            sons = [(t, it.get("som", "swish" if j % 2 == 0 else None)) for j, (t, it) in enumerate(zip(cuts, seq[1:]))] \
                if SOM_CORTE else []
            if b.get("flash_cortes"):                           # the 'Impacto' opening: every cut is a white flash
                body += flashes_nos_cortes(cuts)
                sons = []
            if b.get("punch_cortes"):                           # the 'Cinema' opening: a zoom punch + swish on every cut
                body = body.replace("<div class='cut' data-t0=", "<div class='cut' data-punch='1' data-t0=") + punch_nos_cortes()
                body = body.replace("data-a='focus' data-silent='1'", "data-silent='1'")   # a hard, sharp cut (no slow focus)
                sons = [(t, "swish") for t in cuts] if SOM_CORTE else []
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
            t0t = max(.15, dur - 3.5) if b.get("titulo_fim") else .15      # the title closes the block when it moved there
            body += titulo_manchete(*b["titulo"], t0=t0t) if b.get("titulo_estilo") == "manchete" else titulo(*b["titulo"], t0=t0t)
        if DP.THEME.get("name") == "dossie" and not b.get("seq"):  # the investigative look: the SOURCE line on every shot
            import doc_pecas7 as P7
            body += P7.fonte_rodape(fonte_da_cena(b), t0=.3)
        if b.get("fx") and not b.get("seq"):                      # the director's camera move on this scene
            body += movimento(b["fx"], _quando_chave(ws, s0, b.get("key"), dur), dur)
        if b.get("abertura") == "pergunta":
            import variar_visual as VV
            body += VV.pergunta(ws, s0, dur)
        if b.get("abertura") == "impacto":
            body += abertura_impacto(ws, s0, dur)
        elif i > 0 and not b.get("seq"):
            body += transicao(tipo_transicao(i))
        if DP.THEME.get("name") == "casofile":                     # Mac 14/dez: captions/years/figures, no AI
            import doc_pecas9 as P9
            s = b.get("selo") or {}
            if s.get("moldura") and not b.get("seq"):
                body = P9.moldura(body)
            body += P9.selo(s, words_plan, dur) + (P9.wipe() if s.get("wipe") else "")
        film = FX.camadas(i, fx, dur, fita=bool(clip and VHS and not b.get("seq")),
                          crt=bool(velho and clip and fx.get("crt", True)))   # light leak, dust or tape noise, the CRT
        if i == 0 and os.environ.get("DG_EFEITO_ABERTURA") != "1":   # 22/dez: a primeira imagem entra limpa (todo video comecava igual)
            body = body.replace("data-a='focus'", "").replace(" data-punch='1'", "", 1)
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
        tr = transicao(tipo_transicao(i)) if i > 0 else ""
        if caps or b.get("sons") or film or tr:
            h = h.replace("</div><div id='film'>", tr + film + caps + _sons(b, dur) + "</div><div id='film'>", 1)
        return h
    raise KeyError(f"tipo de bloco '{k}' não existe no Doc Geral")
