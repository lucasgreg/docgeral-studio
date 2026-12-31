# DOC GERAL, round 9 (Mac, 14/dez): the "CASO REAL" look (theme "casofile"), measured on a true-crime reference the user
# sent: near-black teal ground, gold + red + cream, condensed capitals, huge wide numbers, typewriter keys, and keywords
# that land lower-left on a marker stroke instead of subtitles. Everything is drawn here (no AI, no video generation).
#   K78 film strip · K79 tilted satellite · K80 fact sheet · K81 money stacks · K82 quote · K83 who-is-linked-to-what
#   K84 stamped year folders · K85 bars · K86 timeline · K87 outlined subject + figure · K88 cut-out person + name
#   K89 two portraits
# The automatic layer (selo/marca) puts captions, years, figures, date boxes, frames and wipes over footage LOCALLY.
import json
import os
import re

import doc_pecas as P
import recorte
import webdoc_assets as WA
from doc_pecas import A, H, W, cfg, fit, page, photo_full, pic, piece, url  # noqa: F401

OURO, VERM, CREME, TINTA = "#EBB437", "#D0252F", "#F0E9D2", "#14120E"
IMP, LARGA, MONO = "font-family:Impact", "font-family:\"Arial Black\";letter-spacing:-.01em", "font-family:Menlo;font-weight:700"
for _n, _f in (("Imp", "/System/Library/Fonts/Supplemental/Impact.ttf"), ("Larga", "/System/Library/Fonts/Supplemental/Arial Black.ttf")):
    from pathlib import Path as _P
    P.FACES[_n] = (_f, None) if _P(_f).exists() else P.FACES["Cond" if _n == "Imp" else "Sans"]


def _fundo():
    return ("<div style='position:absolute;inset:0;background:radial-gradient(ellipse at 42% 48%,#12252B 0%,#0A1114 52%,#040506 100%)'></div>"
            "<div style='position:absolute;inset:0;opacity:.05;background-image:linear-gradient(#9CC 1px,transparent 1px),"
            "linear-gradient(90deg,#9CC 1px,transparent 1px);background-size:90px 90px'></div>")


def _atras(img, dark=.72):
    """Footage or a photo far behind the graphic; without one, the dark ground."""
    return photo_full(img, dark=dark / max(.01, P.THEME.get("dark", 1)), blur=7, z=1.07) if img else _fundo()


def _js(corpo):
    return f"<script>(window.EXTRA=window.EXTRA||[]).push(function(t){{{corpo}}});</script>"


def _conta(valor, t0=.2, dur=1.4):
    from doc_pecas4 import _num
    n = _num(str(valor))
    if n and n[1] >= 100 and not (len(str(n[1])) == 4 and not n[0] and not n[2] and 1800 <= n[1] <= 2100):
        return A("count", t0, dur, to=n[1], pre=n[0] or None, suf=n[2] or None)
    return A("pop2", t0, .45)


def _foto(img, x, y, w, h, t0=.1, pb=False):
    """A photo with a soft glow and four corner brackets."""
    g = "filter:grayscale(1) contrast(1.12)" if pb else "filter:contrast(1.05) saturate(.9)"
    cantos = "".join(f"<div style='position:absolute;{v}:-16px;{z}:-16px;width:42px;height:42px;border-{v}:3px solid #EEE;"
                     f"border-{z}:3px solid #EEE'></div>" for v in ("top", "bottom") for z in ("left", "right"))
    return (f"<div {A('card', t0, .55)} style='position:absolute;left:{x}px;top:{y}px;width:{w}px;height:{h}px;z-index:6;"
            f"box-shadow:0 0 44px rgba(190,230,240,.22)'><div style='position:absolute;inset:0;overflow:hidden;background:#222'>"
            f"<img class='kb' data-z='1.07' src='{pic(img)}' style='position:absolute;inset:0;width:100%;height:100%;object-fit:cover;"
            f"object-position:50% 22%;{g}'></div>{cantos}</div>")


def _titulo(texto, x, y, w, size=104, t0=.25):
    t = str(texto or "").upper()
    return (f"<div {A('rise', t0, .5)} style='position:absolute;left:{x}px;top:{y}px;{IMP};font-size:{fit(t, w, size, 'Imp')}px;"
            f"line-height:1;color:{CREME};white-space:nowrap;z-index:8'>{t}</div>")


def marcado(linhas, x, y_base, size=96, cores=None, t0=.2, z=30):
    """Keywords in condensed capitals on a marker stroke (gold or red), one line after the other."""
    cores = cores or [OURO, VERM]
    linhas = [str(s).upper() for s in linhas if str(s).strip()][:3]
    out = ""
    for k, s in enumerate(linhas):
        fs = fit(s, 1500, size, "Imp")
        y = y_base - (len(linhas) - k) * int(size * 1.14)
        t = t0 + k * .28
        out += (f"<div style='position:absolute;left:{x}px;top:{y}px;z-index:{z};white-space:nowrap'>"
                f"<div class='mk' data-t='{t:.2f}' style='position:absolute;left:-10px;right:-14px;bottom:2px;height:{int(fs * .34)}px;"
                f"background:{cores[k % len(cores)]};transform:skewX(-12deg);transform-origin:left'></div>"
                f"<div class='tp' data-t='{t + .08:.2f}' style='position:relative;{IMP};font-size:{fs}px;line-height:1.1;color:{CREME};"
                f"text-shadow:0 4px 18px rgba(0,0,0,.75)'>{s}</div></div>")
    return out + _js("var c=function(v){return Math.max(0,Math.min(1,v))};"
                     "document.querySelectorAll('.mk').forEach(function(e){e.style.transform='skewX(-12deg) scaleX('+c((t-e.dataset.t)/.22)+')'});"
                     "document.querySelectorAll('.tp').forEach(function(e){e.style.clipPath='inset(-20% '+(100-c((t-e.dataset.t)/.26)*101)+'% -20% 0)'});")


def cifra(valor, rotulo="", x=90, y=690, size=200, t0=.25, nota=""):
    """The huge gold figure with its small typewriter label."""
    v = str(valor)
    s = fit(v, 1600, size, "Larga", floor=70)
    return (f"<div style='position:absolute;left:{x}px;top:{y}px;z-index:28;text-shadow:0 6px 30px rgba(0,0,0,.8)'>"
            + (f"<div {A('fade', t0, .35)} style='{MONO};font-size:36px;color:{CREME};margin-bottom:6px'>{rotulo}</div>" if rotulo else "")
            + f"<div {_conta(v, t0 + .1)} style='{LARGA};font-size:{s}px;line-height:1.02;color:{OURO};filter:drop-shadow(0 0 22px rgba(235,180,55,.35));"
              f"white-space:nowrap'>{v}</div>"
            + (f"<div {A('fade', t0 + .9, .4)} style='{MONO};font-size:30px;color:#A9A493;margin-top:4px'>{nota}</div>" if nota else "") + "</div>")


def ano_gigante(ano, sub="", t0=.2):
    return (f"<div {A('pop2', t0, .4)} style='position:absolute;left:0;width:{W}px;top:300px;text-align:center;{LARGA};font-size:330px;line-height:1;"
            f"color:{CREME};text-shadow:-12px 10px 0 {VERM},0 20px 60px rgba(0,0,0,.7);z-index:28'>{ano}</div>"
            + (f"<div {A('fade', t0 + .5, .4)} style='position:absolute;left:0;width:{W}px;top:690px;text-align:center;{MONO};font-size:34px;"
               f"color:{CREME};text-shadow:0 2px 10px #000;z-index:28'>{sub}</div>" if sub else ""))


def caixa(titulo, sub="", t0=.3):
    """The bordered date/place box, lower-left."""
    return (f"<div {A('card', t0, .4)} style='position:absolute;left:90px;top:890px;border:2px solid {CREME};background:rgba(8,11,13,.86);"
            f"padding:12px 26px 14px;z-index:28'><div style='{MONO};font-size:44px;color:{CREME}'>{str(titulo).upper()}</div>"
            + (f"<div style='{MONO};font-size:24px;color:#B9B4A4'>{sub}</div>" if sub else "") + "</div>")


# ── the pieces ────────────────────────────────────────────────────────────────────────────────────────────────
@piece("K78", "Tira de filme com destaque")
def k78(c):
    c = cfg(c, imgs=["doc_giza", "doc_giza", "doc_giza", "doc_giza"], destaque=2, legenda="The paperwork")
    imgs = [str(x) for x in (c.get("imgs") or [])][:5] or ["doc_giza"]
    imgs = (imgs * 6)[:6]
    d = int(c.get("destaque") or 0)
    furos = (f"<div style='height:34px;margin:10px 0;background:repeating-linear-gradient(90deg,transparent 0 22px,#A8844A 22px 48px,"
             f"transparent 48px 70px)'></div>")
    quadros = ""
    for k, nm in enumerate(imgs):
        circulo = ""
        if d and k == min(d, len(imgs)) - 1:
            circulo = (f"<svg width='560' height='390' style='position:absolute;left:-20px;top:-15px;overflow:visible'><ellipse {A('draw', 1.2, .7)} "
                       f"cx='280' cy='195' rx='200' ry='165' fill='none' stroke='{VERM}' stroke-width='10' transform='rotate(-7 280 195)'/></svg>")
        quadros += (f"<div style='position:relative;width:520px;height:360px;flex:0 0 520px;margin-right:24px'><img src='{pic(nm)}' "
                    f"style='width:520px;height:360px;object-fit:cover;filter:grayscale(1) contrast(1.2) sepia(.15)'>{circulo}</div>")
    body = ("<div style='position:absolute;inset:0;background:radial-gradient(ellipse at 50% 45%,#2A2012 0%,#0B0805 70%,#030202 100%)'></div>"
            f"<div id='tira' style='position:absolute;left:0;top:290px;width:{len(imgs) * 544 + 40}px;background:#120E09;transform:rotate(-4deg);"
            f"box-shadow:0 30px 70px #000'>{furos}<div style='display:flex;padding:0 20px'>{quadros}</div>{furos}</div>"
            + marcado([c.get("legenda")] if c.get("legenda") else [], 100, 1010, t0=1.0)
            + _js(f"var e=document.getElementById('tira');var u=1-Math.pow(1-Math.min(1,t/1.1),3);"
                  f"e.style.left=(1500*(1-u)-t*70-{max(0, d - 2) * 544}*u)+'px';"))
    return page(body, exit=False)


@piece("K79", "Satélite inclinado com marcadores")
def k79(c):
    c = cfg(c, lugares=[[-73.8456, 40.6571, "HOWARD BEACH", "QUEENS"]], fonte="")
    import base
    import hashlib
    import math
    import satelite as SAT
    ls = [list(p) for p in (c.get("lugares") or [])[:2] if len(p) >= 3]
    if not ls:
        return page(_fundo(), exit=False)
    lo = sum(float(p[0]) for p in ls) / len(ls)
    la = sum(float(p[1]) for p in ls) / len(ls)
    z = 12
    if len(ls) == 2:
        for zz in range(3, 13):
            xa, ya = SAT._pixel(float(ls[0][1]), float(ls[0][0]), zz)
            xb, yb = SAT._pixel(float(ls[1][1]), float(ls[1][0]), zz)
            if abs(xa - xb) < 900 and abs(ya - yb) < 520:
                z = zz
    cache = base.DADOS / "sat_rota"
    cache.mkdir(parents=True, exist_ok=True)
    f = cache / ("i" + hashlib.md5(f"{lo:.3f}{la:.3f}{z}".encode()).hexdigest()[:12] + ".jpg")
    try:
        if not f.exists():
            SAT._mosaico(la, lo, z, 2600, 1800).save(f, quality=88)
        mapa = f"<img src='{url(f)}' style='position:absolute;inset:0;width:2600px;height:1800px;filter:grayscale(.75) sepia(.2) contrast(1.15) brightness(.8)'>"
    except Exception:                                                   # noqa: BLE001 - no internet
        mapa = "<div style='position:absolute;inset:0;background:#1A2226'></div>"
    cx, cy = SAT._pixel(la, lo, z)
    pts = []
    for p in ls:
        x, y = SAT._pixel(float(p[1]), float(p[0]), z)
        pts.append((1300 + x - cx, 900 + y - cy))
    marcas = ""
    for k, (x, y) in enumerate(pts):
        t0 = .5 + k * 1.1
        marcas += "".join(f"<circle class='pulso' data-t='{t0 + j * .25:.2f}' cx='{x:.0f}' cy='{y:.0f}' r='0' fill='none' stroke='{VERM}' stroke-width='7'/>"
                          for j in range(3))
        marcas += f"<circle {A('pop2', t0, .35)} cx='{x:.0f}' cy='{y:.0f}' r='13' fill='#FFF'/>"
    if len(pts) == 2:
        (x0, y0), (x1, y1) = pts
        marcas = (f"<path {A('draw', .8, 1.2)} d='M{x0:.0f} {y0:.0f} Q{(x0 + x1) / 2:.0f} {min(y0, y1) - 220:.0f} {x1:.0f} {y1:.0f}' "
                  f"fill='none' stroke='#FFE08A' stroke-width='10' style='filter:drop-shadow(0 0 14px {OURO})'/>") + marcas
    plano = (f"<div id='plano' style='position:absolute;left:-340px;top:-360px;width:2600px;height:1800px;transform-origin:50% 50%'>{mapa}"
             f"<svg width='2600' height='1800' style='position:absolute;left:0;top:0;overflow:visible'>{marcas}</svg></div>")
    etiquetas = ""
    for k, p in enumerate(ls):
        x = 960 if len(ls) == 1 else (560 if pts[k][0] <= pts[1 - k][0] else 1360)
        y = 250 + (k * 90)
        sub = str(p[3]) if len(p) > 3 else ""
        cor, tx = (OURO, TINTA) if k == 0 else (VERM, "#FFF")
        etiquetas += (f"<div {A('card', .7 + k * 1.1, .4)} style='position:absolute;left:{x - 320}px;width:640px;top:{y}px;text-align:center;z-index:12'>"
                      f"<span style='{LARGA};font-size:40px;background:{cor};color:{tx};padding:4px 20px'>{str(p[2]).upper()}</span>"
                      + (f"<div style='{LARGA};font-size:22px;color:#FFF;margin-top:10px;text-shadow:0 2px 8px #000'>{sub.upper()}</div>" if sub else "")
                      + "</div>")
    body = ("<div style='position:absolute;inset:0;background:#06090B'></div>"
            f"<div style='position:absolute;inset:0;perspective:1500px'>{plano}</div>"
            "<div style='position:absolute;inset:0;background:radial-gradient(ellipse at 50% 55%,rgba(0,0,0,0) 35%,rgba(0,0,0,.75) 100%)'></div>"
            + etiquetas + (f"<div style='position:absolute;right:50px;bottom:30px;{MONO};font-size:15px;color:#999'>{c.get('fonte') or 'NASA EOSDIS GIBS'}</div>")
            + _js("var u=Math.min(1,t/5);document.getElementById('plano').style.transform='rotateX('+(34+6*u)+'deg) scale('+(1.02+.16*u)+')';"
                  "document.querySelectorAll('.pulso').forEach(function(e){var v=(t-e.dataset.t);if(v<0){e.setAttribute('r',0);return}"
                  "v=(v%1.5)/1.5;e.setAttribute('r',14+v*90);e.style.opacity=1-v});"))
    return page(body, exit=False)


@piece("K80", "Ficha de fatos")
def k80(c):
    c = cfg(c, img="doc_giza", titulo="On the books", sub="", linhas=[["Name", "John Gotti"], ["Job", "Salesman", "ouro"],
                                                                    ["Company", "Arc Plumbing and Heating"]])
    ls = [list(x) for x in (c.get("linhas") or []) if isinstance(x, (list, tuple)) and len(x) >= 2][:4]
    body = _fundo() + _foto(c["img"], 120, 130, 590, 820) + _titulo(c["titulo"], 810, 110, 1000)
    if c.get("sub"):
        body += f"<div {A('fade', .5, .4)} style='position:absolute;left:812px;top:222px;{MONO};font-size:26px;color:#8D897C'>{c['sub']}</div>"
    for k, ln in enumerate(ls):
        rot, val = str(ln[0]), str(ln[1])
        modo = str(ln[2]).lower() if len(ln) > 2 else ""
        cor = {"ouro": OURO, "vermelho": VERM, "nao": VERM, "sim": OURO}.get(modo, CREME)
        marca = {"nao": "✕", "sim": "✓"}.get(modo, "")
        y, t = 300 + k * 160, .7 + k * .55
        s = fit(val, 700, 84, "Imp", floor=44)
        body += (f"<div {A('fade', t, .3)} style='position:absolute;left:810px;top:{y + 40}px;{MONO};font-size:32px;color:{CREME}'>{rot}</div>"
                 f"<div {A('move', t + .15, .45, dx=50)} style='position:absolute;right:110px;top:{y + 56 - s // 2}px;{IMP};font-size:{s}px;color:{cor};white-space:nowrap'>"
                 f"{val}{f' {marca}' if marca else ''}</div>"
                 f"<div {A('fade', t, .3)} style='position:absolute;left:810px;top:{y + 132}px;width:1000px;height:2px;background:rgba(240,233,210,.28)'></div>")
    return page(body, exit=False)


@piece("K81", "Pilha de dinheiro 3D")
def k81(c):
    c = cfg(c, rotulo="Gravano's estimate of what Gotti was clearing", valor="$10 million", extra="a year", pilha="grande",
            etiqueta="")
    grande = str(c.get("pilha")) == "grande"
    cols, fileiras, alt = (9, 4, 22) if grande else (3, 1, 3)
    html_v = str(c["valor"]).upper()
    m = re.match(r"^(\D*\d[\d.,–\-]*)\s*(.*)$", html_v)
    num, resto = (m.group(1), m.group(2)) if m else (html_v, "")
    body = ("<div style='position:absolute;inset:0;background:#030405'></div>"
            "<div style='position:absolute;inset:0;background:radial-gradient(ellipse at 45% 78%,#4A5248 0%,"
            "#1A2628 34%,#030405 68%)'></div>"
            f"<canvas id='cv' width='{W}' height='{H}' style='position:absolute;left:0;top:0'></canvas>"
            + (f"<div {A('fade', .2, .35)} style='position:absolute;left:100px;top:70px;{MONO};font-size:36px;color:{CREME}'>{c['rotulo']}</div>"
               if c.get("rotulo") else "")
            + f"<div style='position:absolute;left:96px;top:128px;white-space:nowrap'><span {A('pop2', .5, .4)} style='display:inline-block;{LARGA};font-size:132px;color:{OURO}'>{num}</span>"
              f"<span {A('pop2', .65, .4)} style='display:inline-block;{LARGA};font-size:100px;color:{CREME};margin-left:26px'>{resto}</span>"
              f"<span {A('pop2', 1.3, .4)} style='display:inline-block;{IMP};font-size:136px;color:{VERM};margin-left:28px'>{str(c.get('extra') or '').upper()}</span></div>"
            + _js(f"""
var cv=document.getElementById('cv'),g=cv.getContext('2d');g.clearRect(0,0,1920,1080);
function P(x,y,z){{var k=1+0.04*Math.min(1,t/6);return [960+((x+z*0.42)-960)*k, 700+((y-z*0.26)-700)*k];}}
function face(pts,cor){{g.beginPath();pts.forEach(function(p,i){{i?g.lineTo(p[0],p[1]):g.moveTo(p[0],p[1])}});g.closePath();g.fillStyle=cor;g.fill();g.strokeStyle='rgba(0,0,0,.28)';g.lineWidth=1;g.stroke();}}
function maco(x,y,z,w,h,d){{
 face([P(x,y-h,z),P(x+w,y-h,z),P(x+w,y-h,z+d),P(x,y-h,z+d)],'#C9CFAE');
 face([P(x+w,y-h,z),P(x+w,y,z),P(x+w,y,z+d),P(x+w,y-h,z+d)],'#5F8A84');
 face([P(x,y-h,z),P(x+w,y-h,z),P(x+w,y,z),P(x,y,z)],'#DCD6B4');
 face([P(x+w*.4,y-h,z),P(x+w*.6,y-h,z),P(x+w*.6,y,z),P(x+w*.4,y,z)],'#D99A2B');
 face([P(x+w*.4,y-h,z),P(x+w*.6,y-h,z),P(x+w*.6,y-h,z+d),P(x+w*.4,y-h,z+d)],'#E0A93C');
}}
var cols={cols},fil={fileiras},alt={alt},bw={96 if grande else 250},bh={17 if grande else 34},bd={90 if grande else 150},x0={230 if grande else 560},base={850 if grande else 790};
for(var f=fil-1;f>=0;f--)for(var a=0;a<alt;a++)for(var i=0;i<cols;i++){{
 var u=(t-0.25-a*(1.2/alt)-((i*7+f*13)%11)*0.018)/0.35; if(u<=0)continue; u=Math.min(1,u); var cai=(1-u)*(1-u)*260;
 g.globalAlpha=Math.min(1,u*2); maco(x0+i*(bw+5), base-a*(bh+2)-cai, f*(bd+8), bw, bh, bd); }}
g.globalAlpha=1;
if({'true' if grande else 'false'}){{var v=Math.min(1,Math.max(0,(t-1.4)/0.5));g.globalAlpha=v;maco(1520,900,40,200,22,120);maco(1600,922,0,170,8,100);g.globalAlpha=1;}}
""")
            + (f"<div {A('card', 2.0, .4)} style='position:absolute;left:1560px;top:700px;background:{CREME};color:{TINTA};{MONO};font-size:28px;"
               f"padding:8px 18px'>{c['etiqueta']}</div>" if c.get("etiqueta") else ""))
    return page(body, exit=False)


@piece("K82", "Citação com aspas douradas")
def k82(c):
    c = cfg(c, img="doc_giza", frase="Goofy Godfather,", destaque="Dapper But Dumb", autor="The Roanoke Times",
            cargo="headline, March 1992", pessoa="")
    a, b = str(c.get("frase") or ""), str(c.get("destaque") or "")
    n = len(a) + len(b)
    size = 108 if n < 45 else 88 if n < 90 else 70
    larg = 1100 if c.get("pessoa") else 1500
    body = _atras(c.get("img"), .74)
    if c.get("pessoa"):
        body += _pessoa(c["pessoa"], 1270, 100, 620, 980, t0=.3)
    body += (f"<div {A('pop2', .15, .4)} style='position:absolute;left:100px;top:90px;{IMP};font-size:300px;line-height:1;color:{OURO}'>“</div>"
             f"<div style='position:absolute;left:104px;top:300px;width:{larg}px;{IMP};font-size:{size}px;line-height:1.18;text-shadow:0 4px 18px #000'>"
             f"<div class='tq' data-t='.4' style='color:{CREME}'>{a}</div><div class='tq' data-t='{.4 + max(.5, len(a) * .03):.2f}' style='color:{OURO}'>{b}</div></div>"
             f"<div {A('fade', 1.6, .4)} style='position:absolute;left:104px;top:800px;width:110px;height:5px;background:{VERM}'></div>"
             f"<div {A('fade', 1.7, .4)} style='position:absolute;left:104px;top:830px;{MONO}'><div style='font-size:36px;color:{CREME}'>{c.get('autor') or ''}</div>"
             f"<div style='font-size:24px;color:#8D897C'>{c.get('cargo') or ''}</div></div>"
             + _js("document.querySelectorAll('.tq').forEach(function(e){var u=Math.max(0,Math.min(1,(t-e.dataset.t)/Math.max(.4,e.textContent.length*.03)));"
                   "e.style.clipPath='inset(-20% '+(100-u*101)+'% -20% 0)'});"))
    return page(body, exit=False)


@piece("K83", "Ligação pessoa → empresa/lugar")
def k83(c):
    c = cfg(c, img="doc_giza", nome="John Gotti", icone="predio", alvo="Plumbing company", ligacao="on its books as a", palavra="Salesman")
    from doc_pecas7 import icone
    pal = str(c.get("palavra") or "").upper()
    body = (_fundo() + _foto(c["img"], 140, 140, 500, 700, pb=True)
            + f"<div {A('fade', .5, .4)} style='position:absolute;left:100px;width:580px;top:880px;text-align:center;{MONO};font-size:36px;color:{CREME}'>{c['nome']}</div>"
            f"<svg width='{W}' height='{H}' style='position:absolute;left:0;top:0'><path {A('draw', .8, .7)} d='M660 490 L1260 490' stroke='#FFF' stroke-width='5' fill='none' "
            f"style='filter:drop-shadow(0 0 8px #BEE)'/><circle {A('pop2', 1.45, .3)} cx='1264' cy='490' r='10' fill='#FFF'/></svg>"
            + (f"<div {A('fade', 1.6, .4)} style='position:absolute;left:660px;width:600px;top:430px;text-align:center;{MONO};font-size:28px;color:#BDB9AA'>{c['ligacao']}</div>"
               if c.get("ligacao") else "")
            + f"<div {A('pop2', 1.3, .45)} style='position:absolute;left:1420px;top:330px;width:320px;height:320px;border:4px solid #FFF;border-radius:50%;"
              f"display:flex;align-items:center;justify-content:center;box-shadow:0 0 40px rgba(190,230,240,.3)'>{icone(str(c.get('icone') or 'predio'), 180, OURO)}</div>"
              f"<div {A('fade', 1.6, .4)} style='position:absolute;left:1300px;width:560px;top:690px;text-align:center;{MONO};font-size:34px;color:{CREME}'>{c['alvo']}</div>"
            + (f"<div {A('rise', 2.3, .5)} style='position:absolute;right:80px;top:850px;{IMP};font-size:{fit(pal, 900, 160, 'Imp')}px;color:{OURO};"
               f"text-shadow:0 0 30px rgba(235,180,55,.4)'>{pal}</div>" if pal else ""))
    return page(body, exit=False)


def _pessoa(img, x, y, w, h, t0=.1):
    """The person cut out of the photo (black and white, a soft gold halo); no cut-out = the framed photo."""
    rec = recorte.recorta(WA.src(img))
    if not rec:
        return _foto(img, x + 60, y + 60, w - 120, h - 260, t0=t0, pb=True)
    return (f"<div {A('rise', t0, .6)} style='position:absolute;left:{x}px;top:{y}px;width:{w}px;height:{h}px;z-index:7'>"
            f"<img class='kb' data-z='1.05' src='{url(rec)}' style='width:100%;height:100%;object-fit:contain;object-position:50% 100%;"
            f"filter:grayscale(1) contrast(1.15) drop-shadow(0 0 26px rgba(235,180,55,.28))'></div>")


@piece("K84", "Pastas por ano com carimbo")
def k84(c):
    c = cfg(c, img="doc_giza", anos=["1984", "1985", "1986", "1987", "1988", "1989"], carimbo="No return", topo="Tax year")
    anos = [str(a) for a in (c.get("anos") or [])][:6]
    com = bool(c.get("img"))
    body = _fundo() + (_pessoa(c["img"], 40, 80, 720, 1000) if com else "")
    x0 = 820 if com else (W - 3 * 340) // 2
    topo = str(c.get("topo") or "").upper()
    car = str(c.get("carimbo") or "").upper()
    for k, a in enumerate(anos):
        x, y = x0 + (k % 3) * 340, 180 + (k // 3) * 400 + (0 if len(anos) > 3 else 200)
        t = .25 + k * .18
        body += (f"<div {A('card', t, .4)} style='position:absolute;left:{x}px;top:{y}px;width:300px;height:370px;z-index:8'>"
                 "<div style='position:absolute;left:0;top:0;width:150px;height:44px;background:#D8B46C;border-radius:8px 8px 0 0'></div>"
                 "<div style='position:absolute;left:0;top:30px;right:0;bottom:0;background:linear-gradient(170deg,#E3C27C,#B99352);box-shadow:0 26px 50px -18px #000'></div>"
                 f"<div style='position:absolute;left:18px;top:36px;{MONO};font-size:17px;color:#4A3A1C'>{topo}</div>"
                 f"<div style='position:absolute;left:0;right:0;top:70px;text-align:center;{LARGA};font-size:70px;color:{TINTA}'>{a}</div>"
                 "<div style='position:absolute;left:34px;right:34px;bottom:40px;height:30px;background:repeating-linear-gradient(#0000 0 8px,rgba(0,0,0,.3) 8px 10px)'></div></div>")
        if car:
            body += (f"<div {A('stampx', 1.5 + k * .28, .35)} style='position:absolute;left:{x + 20}px;top:{y + 205}px;width:260px;text-align:center;"
                     f"border:5px solid #9E1B1B;color:#9E1B1B;{IMP};font-size:{fit(car, 230, 52, 'Imp')}px;transform:rotate(-9deg);z-index:12'>{car}</div>")
    return page(body, exit=False)


@piece("K85", "Barras comparativas")
def k85(c):
    c = cfg(c, titulo="His official pay", barras=[["1986", "$11,400"], ["The same pay in 2025 money", "$33,500"]])
    from doc_pecas4 import _num

    def valor(s):
        n = _num(str(s))
        if not n:
            m = re.search(r"\d+(?:[.,]\d+)?", str(s))
            base_ = float(m.group(0).replace(",", ".")) if m else 1.0
        else:
            base_ = float(n[1])
        low = str(s).lower()
        mult = 1e9 if re.search(r"bilh|billion|miliard|milliard", low) else 1e6 if re.search(r"milh|million|mill[oó]n|milion", low) else 1
        return base_ * mult
    bs = [list(b) for b in (c.get("barras") or []) if isinstance(b, (list, tuple)) and len(b) >= 2][:4]
    top = max((valor(b[1]) for b in bs), default=1) or 1
    body = _fundo() + _titulo(c["titulo"], 140, 110, 1600)
    passo = min(260, 760 // max(1, len(bs)))
    for k, (rot, v) in enumerate((b[0], b[1]) for b in bs):
        larg = max(70, int(1350 * valor(v) / top))
        y, t = 320 + k * passo, .5 + k * .7
        cor = [f"linear-gradient(#F6F1DC,#C9C2A8)", "linear-gradient(#F6C755,#B98416)", "linear-gradient(#E0343F,#98141C)"][k % 3]
        fora = larg < 620
        body += (f"<div {A('fade', t, .3)} style='position:absolute;left:142px;top:{y}px;{MONO};font-size:32px;color:{CREME}'>{rot}</div>"
                 f"<div class='bar' data-t='{t:.2f}' data-w='{larg}' style='position:absolute;left:142px;top:{y + 56}px;height:{min(100, passo - 110)}px;width:0;background:{cor}'></div>"
                 f"<div {A('fade', t + .6, .3)} style='position:absolute;left:{142 + (larg + 28 if fora else larg - 24)}px;top:{y + 62}px;"
                 f"{'' if fora else 'transform:translateX(-100%);'}{LARGA};font-size:56px;color:{CREME if fora or k % 3 else TINTA};white-space:nowrap'>{v}</div>")
    body += _js("document.querySelectorAll('.bar').forEach(function(e){var u=Math.max(0,Math.min(1,(t-e.dataset.t)/.8));"
                "e.style.width=(e.dataset.w*(1-Math.pow(1-u,3)))+'px'});")
    return page(body, exit=False)


@piece("K86", "Linha do tempo dourada")
def k86(c):
    c = cfg(c, img="", titulo="The old Westbury house", pontos=[["1990", "John Gotti is arrested"], ["1996", "The house is built"]], atual=1)
    ps = [list(p) for p in (c.get("pontos") or []) if isinstance(p, (list, tuple)) and len(p) >= 2][:5]
    n = max(1, len(ps))
    hot = max(1, min(int(c.get("atual") or 1), n)) - 1
    passo = min(620, 1700 // n)
    x0 = 960 - passo * (n - 1) // 2
    body = _atras(c.get("img"), .8) + _titulo(c["titulo"], 140, 110, 1600)
    body += f"<div class='bar' style='position:absolute;left:0;top:600px;height:5px;width:0;background:{OURO}'></div>"
    for k, p in enumerate(ps):
        x, t = x0 + k * passo, .5 + k * .6
        s = fit(str(p[0]), passo - 60, 110, "Larga", floor=50)
        body += (f"<div {A('rise', t, .4)} style='position:absolute;left:{x - passo // 2}px;width:{passo}px;top:{560 - s - 30}px;text-align:center;"
                 f"{LARGA};font-size:{s}px;color:{CREME}'>{p[0]}</div>"
                 f"<div {A('pop2', t + .2, .3)} style='position:absolute;left:{x - 16}px;top:587px;width:32px;height:32px;border-radius:50%;"
                 f"background:{VERM if k == hot else OURO};border:4px solid #111;box-shadow:0 0 18px {VERM if k == hot else OURO}'></div>"
                 f"<div {A('fade', t + .3, .3)} style='position:absolute;left:{x - passo // 2 + 30}px;width:{passo - 60}px;top:650px;text-align:center;"
                 f"{MONO};font-size:28px;color:{CREME}'>{p[1]}</div>")
    body += _js("document.querySelector('.bar').style.width=(1920*Math.min(1,t/1.6))+'px';")
    return page(body, exit=False)


@piece("K87", "Contorno dourado no assunto + número")
def k87(c):
    c = cfg(c, img="doc_giza", rotulo="New York City's value for the house", valor="$1,094,000", nota="today")
    nm = c["img"]
    src = pic(nm)
    rec = recorte.recorta(WA.src(nm))
    ajuste = "position:absolute;inset:0;width:100%;height:100%;object-fit:cover"
    base_ = f"<img src='{src}' style='{ajuste};filter:grayscale(1) brightness(.34) contrast(1.1)'>"
    if rec:
        g = "".join(f"drop-shadow({x}px {y}px 0 {OURO}) " for x, y in ((4, 0), (-4, 0), (0, 4), (0, -4)))
        topo = f"<img class='sai' src='{url(rec)}' style='{ajuste};filter:{g}drop-shadow(0 0 22px rgba(235,180,55,.75))'>"
    else:
        topo = (f"<div class='sai' style='position:absolute;left:300px;top:90px;width:1320px;height:900px;overflow:hidden;border:6px solid {OURO};"
                f"box-shadow:0 0 34px rgba(235,180,55,.6)'><img src='{src}' style='{ajuste}'></div>")
    body = (f"<div id='zoom' style='position:absolute;inset:0;background:#000'>{base_}{topo}</div>"
            "<div style='position:absolute;inset:0;background:linear-gradient(180deg,rgba(0,0,0,0) 45%,rgba(0,0,0,.82) 100%)'></div>"
            + (cifra(c["valor"], c.get("rotulo") or "", y=700, nota=c.get("nota") or "", t0=.5) if c.get("valor") else "")
            + _js("document.getElementById('zoom').style.transform='scale('+(1+.06*Math.min(1,t/6))+')';"
                  "var u=Math.max(0,Math.min(1,(t-.15)/.5));document.querySelector('.sai').style.opacity=u;"))
    return page(body, exit=False)


@piece("K88", "Pessoa recortada + nome gigante")
def k88(c):
    c = cfg(c, img="doc_giza", bg="", palavras=["Gambino", "Family"], legendas=["Took over"])
    ws = [str(w).upper() for w in (c.get("palavras") or []) if str(w).strip()][:2]
    body = _atras(c.get("bg") or c["img"], .76)
    for k, w in enumerate(ws):
        s = fit(w, 1280, 200, "Larga", floor=80)
        body += (f"<div {A('move', .5 + k * .5, .5, dx=-90)} style='position:absolute;left:90px;top:{150 + k * 250}px;{LARGA};font-size:{s}px;"
                 f"color:{OURO if k == 0 else CREME};white-space:nowrap;z-index:5;text-shadow:0 8px 30px #000'>{w}</div>")
    body += _pessoa(c["img"], 1120, 60, 760, 1020) + marcado(c.get("legendas") or [], 100, 990, cores=[VERM, OURO], t0=.3)
    return page(body, exit=False)


@piece("K89", "Dois retratos lado a lado")
def k89(c):
    c = cfg(c, titulo="The same name", retratos=[["doc_giza", "John Gotti", "the grandfather"], ["doc_giza", "John Gotti", "23, the grandson"]])
    rs = [list(r) for r in (c.get("retratos") or []) if isinstance(r, (list, tuple)) and len(r) >= 2][:2]
    body = _fundo() + _titulo(c["titulo"], 140, 80, 1600)
    for k, r in enumerate(rs):
        x = 330 + k * 760
        body += (_foto(str(r[0]), x, 260, 500, 600, t0=.3 + k * .6, pb=True)
                 + f"<div {A('fade', .7 + k * .6, .3)} style='position:absolute;left:{x - 60}px;width:620px;top:896px;text-align:center'>"
                 f"<div style='{IMP};font-size:62px;color:{CREME}'>{r[1]}</div>"
                 f"<div style='{MONO};font-size:26px;color:{OURO}'>{r[2] if len(r) > 2 else ''}</div></div>")
    return page(body, exit=False)


# ── the automatic layer: no AI, only the words the narration already has ─────────────────────────────────────────
_PARA = set("""the a an and or but of to in on at for with from by is was are were be been it its he she they his her their this that these those
you your we our i as not no so if then than there here who what when where which had has have did do does would could should will can
o a os as um uma de do da dos das e ou mas em no na nos nas para por com que se não nao ele ela eles elas seu sua isso este esta esse essa
foi era são ser como mais quando onde
el la los las un una unos y o pero del al en con por para que se no su sus este esta esa como más cuando donde fue era son ser lo le""".split())
_NEG = {"never", "no", "not", "nothing", "none", "dead", "killed", "murder", "guilty", "nunca", "jamais", "nada", "nenhum", "morto",
        "assassinato", "culpado", "jamás", "ningún", "muerto", "culpable"}
_MESES = ("january february march april may june july august september october november december janeiro fevereiro março abril maio "
          "junho julho agosto setembro outubro novembro dezembro enero febrero marzo mayo junio julio septiembre octubre noviembre diciembre").split()
_DINHEIRO = re.compile(r"(?:(?:R\$|US\$|[$€£])\s?\d[\d.,]*(?:\s?(?:million|billion|thousand|milhões|milhão|bilhões|mil|millones))?"
                       r"|\d[\d.,]*\s(?:dollars|reais|euros|pounds|dólares))", re.I)
_GRANDE = re.compile(r"(?<![\d.,$€£])(\d{1,3}(?:[.,]\d{3})+)(?![\d])(\s?(?:sq ft|km²|km|m²))?")


def _limpa(w):
    return re.sub(r"^[^\w$€£]+|[^\w%]+$", "", str(w))


def _frase(texto, chave):
    """2-4 words around the block's key word, not starting or ending on a filler word."""
    ws = [_limpa(w) for w in texto.split()]
    ws = [w for w in ws if w]
    low = [w.lower() for w in ws]
    alvo = _limpa(str(chave).split()[0]).lower() if str(chave).strip() else ""
    if alvo not in low:
        nomes = [i for i in range(1, len(ws)) if ws[i][:1].isupper() and low[i] not in _PARA]
        if not nomes:
            return ""
        alvo = low[nomes[0]]
    i = low.index(alvo)
    a, b = i, i + 1
    while b < len(ws) and b - a < 3 and low[b] not in _PARA:
        b += 1
    while a > 0 and b - a < 3 and low[a - 1] not in _PARA:
        a -= 1
    if a > 0 and b - a < 2:
        a -= 1
        if a > 0 and low[a] in _PARA and b - a < 3:
            a -= 1
    frase = " ".join(ws[a:b])
    return frase if 3 <= len(frase) <= 30 else ws[i]


def ed(chave, padrao):
    """This video's edit (variacao.py, DG_ED); without it, the look as measured."""
    try:
        return json.loads(os.environ.get("DG_ED") or "{}").get(chave, padrao)
    except ValueError:
        return padrao


CORES_ED = {"ouro-vermelho": (OURO, VERM), "vermelho-ouro": (VERM, OURO), "ambar-carmim": ("#E8871E", "#A51D33"),
            "ouro-petroleo": (OURO, "#1F7A74")}


def marca(blocos, textos):
    """Decide, without any AI, what lands over each footage block: a figure, a year, a date box, keywords; which ones are
    shown as a framed archive tape, and where the diagonal wipe goes. Writes b["selo"] in place."""
    anos, ultimo, n_cena, n_texto = set(), -9, 0, 0
    for i, (b, t) in enumerate(zip(blocos, textos)):
        b.pop("selo", None)
        if b.get("k") != "cena":
            continue
        n_cena += 1
        s = {}
        cm, cc = int(ed("moldura_cada", 7)), int(ed("cortina_cada", 9))
        if n_cena % cm == cm // 2 + 1:
            s["moldura"] = True
        if i and i % cc == 0:
            s["wipe"] = True
        if not (b.get("manchetes") or b.get("titulo") or b.get("abertura")):
            din = _DINHEIRO.search(t)
            gr = _GRANDE.search(t)
            mes = re.search(rf"\b({'|'.join(_MESES)})\b(?:\s+(?:of\s+|de\s+)?(\d{{1,2}},?\s+)?)?((?:19|20)\d\d)", t, re.I)
            ano = re.search(r"(?<![\d$€£.,])((?:19|20)\d\d)(?![\d.,]\d)", t)
            if din or gr:
                m = din or gr
                antes = [_limpa(w) for w in t[:m.start()].split()][-6:]
                s.update(tipo="cifra", valor=m.group(0).strip(" .,"), rotulo=" ".join(antes), diz=m.group(0).split()[0])
            elif mes:
                s.update(tipo="caixa", titulo=mes.group(0).strip(), diz=mes.group(3))
            elif ano and ano.group(1) not in anos:
                anos.add(ano.group(1))
                if ed("ano", "gigante") == "caixa":
                    s.update(tipo="caixa", titulo=ano.group(1), diz=ano.group(1))
                else:
                    s.update(tipo="ano", valor=ano.group(1), diz=ano.group(1))
            elif i - ultimo >= 2:
                f = _frase(t, b.get("key"))
                if f:
                    ls = f.split()
                    if len(f) > 16 and len(ls) > 1:
                        meio = (len(ls) + 1) // 2
                        linhas = [" ".join(ls[:meio]), " ".join(ls[meio:])]
                    else:
                        linhas = [f]
                    neg = any(w.lower() in _NEG for w in ls)
                    s.update(tipo="palavras", linhas=linhas, cor=(VERM if neg or n_texto % 4 == 3 else OURO), diz=ls[0])
            if s.get("tipo"):
                ultimo, n_texto = i, n_texto + 1
        if s:
            b["selo"] = s
    return blocos


def selo(s, words, dur):
    """The overlay HTML of one footage block (timed on the spoken word)."""
    norm = lambda w: re.sub(r"[^\w]", "", str(w).lower())                # noqa: E731
    t0 = .35
    alvo = norm(s.get("diz") or "")
    for w in words or []:
        if alvo and norm(w[0]) == alvo:
            t0 = max(.1, min(float(w[1]) - .1, dur - 1.6))
            break
    t0 = round(max(.1, t0), 2)
    tipo = s.get("tipo")
    pos = ed("posicao", "esquerda")
    a, b = CORES_ED.get(ed("cores", ""), (OURO, VERM))
    sombra = "<div style='position:absolute;inset:0;background:linear-gradient(180deg,rgba(0,0,0,0) 48%,rgba(0,0,0,.6) 100%);z-index:20'></div>"
    if pos == "alto":
        sombra = "<div style='position:absolute;inset:0;background:linear-gradient(0deg,rgba(0,0,0,0) 48%,rgba(0,0,0,.6) 100%);z-index:20'></div>"
    if tipo == "cifra":
        return sombra + _lado(cifra(s["valor"], s.get("rotulo") or "", y=110 if pos == "alto" else 730, size=180, t0=t0), pos)
    entra = {"lado": "wipe", "zoom": "pop2", "surgir": "fade"}.get(ed("entrada", ""), "")
    if tipo == "ano":
        return ("<div style='position:absolute;inset:0;background:rgba(0,0,0,.28);z-index:20'></div>"
                + ano_gigante(s["valor"], t0=t0).replace(VERM, b).replace("data-a='pop2'", f"data-a='{entra or 'pop2'}'", 1))
    if tipo == "caixa":
        h = caixa(s["titulo"], t0=t0).replace("data-a='card'", f"data-a='{entra or 'card'}'", 1)
        return _lado(h.replace("top:890px", "top:90px") if pos == "alto" else h, pos)
    if tipo == "palavras":
        cor = b if s.get("cor") == VERM else a
        h = marcado(s.get("linhas") or [], 100, 420 if pos == "alto" else 1010, cores=[cor, b if cor == a else a], t0=t0)
        traco = ed("traco", "faixa")
        if traco != "faixa":
            alt = re.search(r"bottom:2px;height:(\d+)px", h)
            n = int(alt.group(1)) if alt else 30
            h = re.sub(r"bottom:2px;height:\d+px", f"bottom:-4px;height:10px" if traco == "sublinhado" else f"bottom:4px;height:{n * 3}px", h)
        return sombra + _lado(h, pos)
    return ""


def _lado(h, pos):
    """The overlay mirrored to the right side."""
    if pos != "direita":
        return h
    return re.sub(r"position:absolute;left:(90|100)px;", r"position:absolute;right:\1px;text-align:right;", h)


def moldura(body):
    """Archive footage inside a white frame, over a blurred copy of itself."""
    m = re.search(r"<div class='full'><img .*?></div>", body, re.S)
    if not m:
        return body
    cena = m.group(0)
    fundo = cena.replace("<div class='full'>", "<div class='full' style='filter:blur(26px) brightness(.45)'>", 1)
    borda = {"inclinada": "border:14px solid #EDE8DA;transform:rotate(-2.2deg)",
             "dupla": f"border:4px solid #EDE8DA;outline:3px solid {CORES_ED.get(ed('cores', ''), (OURO, VERM))[0]};outline-offset:14px"
             }.get(ed("moldura", "reta"), "border:8px solid #EDE8DA")
    frente = (f"<div style='position:absolute;left:300px;top:100px;width:1320px;height:880px;{borda};overflow:hidden;"
              f"box-shadow:0 40px 90px #000'>{cena}</div>")
    return body[:m.start()] + fundo + frente + body[m.end():]


def wipe(t0=0.0):
    """The slanted black wipe that uncovers the new scene (this video's direction)."""
    modo = ed("cortina", "diagonal")
    if modo == "de-baixo":
        return ("<div id='wipe' style='position:absolute;left:-10%;width:120%;height:130%;top:-15%;background:#000;transform:skewY(-6deg);z-index:60'></div>"
                + _js(f"var u=Math.max(0,Math.min(1,(t-{t0})/.38));var e=document.getElementById('wipe');"
                      "e.style.top=(-15-150*u*u*(3-2*u))+'%';e.style.display=u>=1?'none':'block';"))
    return ("<div id='wipe' style='position:absolute;top:-10%;height:120%;left:-20%;width:140%;background:#000;transform:skewX(-12deg);z-index:60'></div>"
            + _js(f"var u=Math.max(0,Math.min(1,(t-{t0})/.38));var e=document.getElementById('wipe');"
                  + ("e.style.left=(-20-165*u*u*(3-2*u))+'%';" if modo == "inversa" else "e.style.left=(-20+165*u*u*(3-2*u))+'%';")
                  + "e.style.display=u>=1?'none':'block';"))
