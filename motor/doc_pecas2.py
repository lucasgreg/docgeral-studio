# DOC GERAL, round 2 — more of the general documentary kit: magnifier, light map, annotated plan, bars and timeline on paper,
# expert card, quote, side claim, counter with a pulse, photo mosaic, flow of steps, colour fading to black & white, and a
# simplified cross-section. Same design system as doc_pecas.py (themes "dia"/"noite"); registered into the same PIECES.
# Example texts are true facts (moai, Nazca, Machu Picchu, Giza, Chichén Itzá, Göbekli Tepe).
import math

import doc_pecas as P
from doc_pecas import A, H, W, cfg, cut, fit, num, page, paper_bg, photo_full, pic, piece, print_photo, rgba, tw  # noqa: F401


def ink():
    """Text colours for the current ground: dark ink on paper (theme "dia"), ivory on the dark grid."""
    return (P.PAPER_INK, "rgba(27,26,23,.6)") if P.THEME["paper"] else (P.IVORY, P.DIM)


def ground():
    return paper_bg() if P.THEME["paper"] else "<div class='grid'></div>"


def tag(text, x, y, size=40, t0=None, follow=None, gap=.3, say=None, color=None):
    fl = f" data-follow='{follow}' data-gap='{gap}'" if follow else ""
    return (f"<div class='tag' {A('pop2', t0, .45, say=say)}{fl} style='left:{x:.0f}px;top:{y:.0f}px;font-size:{size}px;z-index:7;"
            f"color:{color or P.PETRO}'>{text}</div>")


# ── C · photos: look closer ──────────────────────────────────────────────────────────────────────────
@piece("K18", "Lupa num detalhe")
def k18(c):
    c = cfg(c, img="doc_nazca", at=(0.45, 0.42), zoom=2.4, label="THE HUMMINGBIRD · ~93 M LONG", grade=P.NEW)
    body = photo_full(c["img"], grade=c["grade"], dark=.18)
    cx, cy, R, z = c["at"][0] * W, c["at"][1] * H, 210, c["zoom"]
    bx, by = R - cx * z, R - cy * z
    body += (f"<div id='lens' {A('move', .4, 1.1, dx=-520, dy=260)} style='position:absolute;left:{cx - R:.0f}px;top:{cy - R:.0f}px;width:{2 * R}px;"
             f"height:{2 * R}px;z-index:6'>"
             f"<div style='position:absolute;left:{2 * R - 40}px;top:{2 * R - 40}px;width:170px;height:34px;border-radius:17px;background:#23262C;"
             f"transform-origin:0 50%;transform:rotate(45deg);box-shadow:0 10px 20px rgba(0,0,0,.5)'></div>"
             f"<div style='position:absolute;inset:0;border-radius:50%;background:url(\"{pic(c['img'])}\") {bx:.0f}px {by:.0f}px / {W * z:.0f}px {H * z:.0f}px;"
             f"filter:{c['grade']};border:9px solid {P.IVORY};box-shadow:0 30px 60px -14px rgba(0,0,0,.8),inset 0 0 40px rgba(0,0,0,.35)'></div>"
             f"<div style='position:absolute;left:30px;top:26px;width:120px;height:60px;border-radius:50%;background:rgba(255,255,255,.18);"
             f"transform:rotate(-30deg);filter:blur(6px)'></div></div>"
             + tag(c["label"], cx + R + 50, cy - 30, 44, None, "lens", 1.2, c["label"], P.AMBAR))
    return page(body)


@piece("K19", "Mapa claro com pontos")
def k19(c):
    import vitrine_mapa as VM
    c = cfg(c, box=(-118, -34, -58, 30), kicker="THE SITES", hot=["mx", "pe", "cl"],
            pins=[(-88.568, 20.683, "CHICHÉN ITZÁ", "R"), (-72.545, -13.163, "MACHU PICCHU", "R"), (-75.13, -14.74, "NAZCA", "L"),
                  (-109.35, -27.11, "RAPA NUI", "R")], lines=[], areas=[])
    lo0, la0, lo1, la1 = c["box"]
    merc = lambda la: math.log(math.tan(math.pi / 4 + math.radians(max(-84, min(84, la))) / 2))
    k = min(W / math.radians(lo1 - lo0), H * .9 / (merc(la1) - merc(la0)))          # the whole box fits, width or height
    ym, xm = (merc(la0) + merc(la1)) / 2, math.radians((lo0 + lo1) / 2)
    fx = lambda lo: W / 2 + (math.radians(lo) - xm) * k
    fy = lambda la: H / 2 - (merc(la) - ym) * k
    lo0, lo1 = math.degrees(xm - W / 2 / k), math.degrees(xm + W / 2 / k)
    step = math.degrees(2.2 / k)
    hot_ids = {VM.ISO[x] for x in c["hot"] if x in VM.ISO}
    land, hot = [], []
    for cid, cc in VM._topo().items():
        for ring in cc["rings"]:
            xs, ys = [p[0] for p in ring], [p[1] for p in ring]
            if max(xs) < lo0 - 6 or min(xs) > lo1 + 6 or max(ys) < la0 - 6 or min(ys) > la1 + 6:
                continue
            t = VM._thin(ring, step)
            if not t:
                continue
            d, last = "", None
            for a, b in t:                                      # a ring that crosses the ±180° line starts a new stroke there
                d += ("M" if last is None or abs(a - last) > 90 else "L") + f"{fx(a):.1f} {fy(b):.1f}"
                last = a
            d += "Z"
            (hot if cid in hot_ids else land).append(d)
    paper = P.THEME["paper"]
    sea, lnd, brd = ("#CFE0E6", "#F6F2EA", "#B8B0A2") if paper else ("#0E141A", "#1E2229", "rgba(239,233,221,.22)")
    fg = P.PAPER_INK if paper else P.IVORY
    svg = (f"<rect width='{W}' height='{H}' fill='{sea}'/><path d='{''.join(land)}' fill='{lnd}' stroke='{brd}' stroke-width='1.2'/>"
           f"<g {A('fade', .5, .8)}><path d='{''.join(hot)}' fill='{rgba(P.AMBAR, .5)}' stroke='#C98A0E' stroke-width='1.6'/></g>")
    if c["lines"]:                                              # borders inside a country (states, provinces): [(lon, lat), ...] each
        d = "".join("M" + "L".join(f"{fx(a):.1f} {fy(b):.1f}" for a, b in ln) for ln in c["lines"])
        svg += f"<path {A('fade', .3, .8)} d='{d}' fill='none' stroke='{brd}' stroke-width='3' stroke-dasharray='14 10'/>"
    for lo, la, name in c["areas"]:                             # the region's name, faint and spaced, under the pins
        svg += (f"<text {A('fade', .4, .9)} x='{fx(lo):.0f}' y='{fy(la):.0f}' text-anchor='middle' font-family='Cond' "
                f"font-size='54' letter-spacing='10' fill='{rgba(fg, .28)}'>{name}</text>")
    body = (f"<div class='kb' data-z='1.05' data-px='8' data-py='-6' style='position:absolute;inset:0'>"
            f"<svg width='{W}' height='{H}' style='position:absolute;left:0;top:0'>{svg}</svg>")
    for j, (lo, la, name, side) in enumerate(c["pins"]):
        x, y = fx(lo), fy(la)
        t0 = round(.9 + j * .5, 2)
        lx = x + 26 if side == "R" else x - 26 - 420
        body += (f"<div {A('pop2', t0, .45, say=name)} style='position:absolute;left:{x - 13:.0f}px;top:{y - 13:.0f}px;width:26px;height:26px;border-radius:50%;"
                 f"background:{P.CORAL};border:4px solid #fff;box-shadow:0 4px 12px rgba(0,0,0,.35);z-index:5'></div>"
                 f"<div class='cond' {A('rise', round(t0 + .15, 2))} style='left:{lx:.0f}px;width:420px;top:{y - 22:.0f}px;font-size:40px;color:{fg};"
                 f"text-align:{'left' if side == 'R' else 'right'};text-shadow:0 0 6px {lnd},0 0 12px {lnd};z-index:6'>{name}</div>")
    body += "</div>"
    body += (f"<div class='cond' {A('rise', .2)} style='left:110px;top:90px;font-size:34px;color:{fg};letter-spacing:.2em'>{c['kicker']}</div>"
             f"<div {A('wipe', .4, .6)} style='position:absolute;left:112px;top:138px;width:100px;height:5px;background:{P.AMBAR}'></div>")
    return page(body)


@piece("K20", "Planta vista de cima com marcações")
def k20(c):
    c = cfg(c, img="doc_ruins_top", grade=P.NEW,
            marks=[("circle", (0.105, 0.42, .06), "ROUND ROOM", (60, 110)), ("rect", (0.36, 0.25, .16, .14), "ROOM BLOCKS", (560, 80)),
                   ("circle", (0.585, 0.61, .075), "LARGEST CIRCLE", (1330, 900)), ("circle", (0.765, 0.42, .06), "ROUND ROOM", (1500, 150))])
    body = photo_full(c["img"], grade=c["grade"], dark=.12, z=1.03)
    svg = ""
    for k, (kind, geo, text, (lx, ly)) in enumerate(c["marks"]):
        t0 = round(.6 + k * .6, 2)
        col = P.AMBAR if kind == "rect" else P.PETRO
        if kind == "circle":
            x, y, r = geo[0] * W, geo[1] * H, geo[2] * W
            svg += (f"<path id='mk{k}' {A('draw', t0, .7)} d='M{x + r:.0f} {y:.0f} A{r:.0f} {r:.0f} 0 1 1 {x - r:.0f} {y:.0f} A{r:.0f} {r:.0f} 0 1 1 {x + r:.0f} {y:.0f}' fill='{rgba(col, .18)}' "
                    f"stroke='{col}' stroke-width='5' style='filter:drop-shadow(0 0 6px {col})'/>")
            ax, ay = x, y - r if ly < y else y + r
        else:
            x, y, w, h = geo[0] * W, geo[1] * H, geo[2] * W, geo[3] * H
            svg += (f"<path id='mk{k}' {A('draw', t0, .7)} d='M{x - w / 2:.0f} {y - h / 2:.0f} h{w:.0f} v{h:.0f} h{-w:.0f} Z' fill='{rgba(col, .16)}' "
                    f"stroke='{col}' stroke-width='5' style='filter:drop-shadow(0 0 6px {col})'/>")
            ax, ay = x, y - h / 2
        ty = ly + 28
        svg += (f"<path {A('draw', None, .4)} data-follow='mk{k}' data-gap='.5' d='M{ax:.0f} {ay:.0f} L{ax:.0f} {ty:.0f} L{lx + (0 if lx > ax else 10):.0f} {ty:.0f}' "
                f"fill='none' stroke='{P.IVORY}' stroke-width='2.5'/>")
        body += tag(text, lx, ly, 40, None, f"mk{k}", .8, text, col)
    body += f"<svg width='{W}' height='{H}' style='position:absolute;left:0;top:0;z-index:5'>{svg}</svg>"
    return page(body)


# ── D · numbers and people ───────────────────────────────────────────────────────────────────────────
@piece("K21", "Barras em papel")
def k21(c):
    c = cfg(c, title="How tall?", sub="original heights, approximate", rows=[("GREAT PYRAMID", 146, "146 m"), ("EL CASTILLO", 30, "30 m"),
                                                                              ("TALLEST MOAI", 10, "~10 m")], hot=0)
    fg, dim = ink()
    rows = c["rows"][:5]
    n, mx = len(rows), max(r[1] for r in rows)
    gx0, gx1, gb, gt = 300, 1620, 860, 420
    bw = min(260, (gx1 - gx0) / n * .5)
    body = ground() + (f"<div class='sans' {A('rise', .1)} style='left:{gx0}px;top:130px;font-size:72px;color:{fg}'>{c['title']}</div>"
                       f"<div class='cond' {A('rise', .3)} style='left:{gx0 + 4}px;top:222px;font-size:30px;color:{dim}'>{c['sub']}</div>"
                       f"<div style='position:absolute;left:{gx0 - 30}px;top:{gb}px;width:{gx1 - gx0 + 60}px;height:3px;background:{fg}'></div>")
    for k, (lab, v, disp) in enumerate(rows):
        cx = gx0 + (k + .5) * (gx1 - gx0) / n
        h = max(10, (gb - gt) * v / mx)
        col = P.AMBAR if k == c["hot"] else (P.PETRO if P.THEME["paper"] else "rgba(239,233,221,.4)")
        t0 = round(.6 + k * .45, 2)
        body += (f"<div {A('wipeup', t0, .9)} style='position:absolute;left:{cx - bw / 2:.0f}px;top:{gb - h:.0f}px;width:{bw:.0f}px;height:{h:.0f}px;"
                 f"background:{col};border-radius:8px 8px 0 0'></div>"
                 f"<div class='sans' {A('rise', round(t0 + .6, 2))} style='left:{cx - 150:.0f}px;width:300px;top:{gb - h - 74:.0f}px;text-align:center;"
                 f"font-size:56px;color:{fg}'>{disp}</div>"
                 f"<div class='cond' {A('rise', round(t0 + .1, 2), say=lab)} style='left:{cx - 200:.0f}px;width:400px;top:{gb + 22}px;text-align:center;"
                 f"font-size:34px;color:{fg}'>{lab}</div>")
    return page(body)


@piece("K22", "Linha do tempo em papel quadriculado")
def k22(c):
    c = cfg(c, items=[("c. 9600 BC", "GÖBEKLI TEPE", "doc_gobekli"), ("c. 2560 BC", "GREAT PYRAMID", "doc_giza"),
                      ("c. 600–1200", "CHICHÉN ITZÁ", "doc_chichen"), ("c. 1450", "MACHU PICCHU", "doc_machu")], note="not to scale")
    fg, dim = ink()
    items = c["items"][:5]
    n = len(items)
    x0, x1, y = 170, 1750, 700
    body = ground() + f"<div id='tl' {A('wipe', .2, 1.2)} style='position:absolute;left:{x0}px;top:{y}px;width:{x1 - x0}px;height:4px;background:{fg}'></div>"
    for k, (yr, place, img) in enumerate(items):
        x = x0 + (k + .5) * (x1 - x0) / n
        t0 = round(.7 + k * .55, 2)
        body += (f"<div {A('pop2', t0, .4)} style='position:absolute;left:{x - 16:.0f}px;top:{y - 14}px;width:32px;height:32px;border-radius:50%;"
                 f"background:{P.AMBAR};border:5px solid {fg}'></div>"
                 + print_photo(img, x - 170, 250, 340, 250, round(t0 + .1, 2), P.NEW, (-2 if k % 2 else 2), 9, "cardup") +
                 f"<div style='position:absolute;left:{x:.0f}px;top:520px;width:3px;height:{y - 526}px;background:{dim}'></div>"
                 f"<div class='sans' {A('rise', round(t0 + .2, 2), say=yr)} style='left:{x - 200:.0f}px;width:400px;top:{y + 44}px;text-align:center;"
                 f"font-size:50px;color:{fg}'>{yr}</div>"
                 f"<div class='cond' {A('rise', round(t0 + .3, 2), say=place)} style='left:{x - 200:.0f}px;width:400px;top:{y + 112}px;text-align:center;"
                 f"font-size:32px;color:{dim}'>{place}</div>")
    body += f"<div class='mono' {A('fade', 1.0)} style='right:80px;top:990px;font-size:22px;color:{dim}'>{c['note']}</div>"
    return page(body)


@piece("K23", "Cartão de especialista")
def k23(c):
    c = cfg(c, img="doc_dig", bg="doc_gobekli", name="Klaus Schmidt", role="ARCHAEOLOGIST · GERMAN ARCHAEOLOGICAL INSTITUTE",
            note="led the Göbekli Tepe excavations, 1995 – 2014")
    body = photo_full(c["bg"], grade=P.NEW, dark=.7, blur=14)
    body += (f"<div {A('cardup', .1, .8)} style='position:absolute;left:230px;top:290px;width:500px;height:500px;border-radius:22px;overflow:hidden;"
             f"border:6px solid {P.IVORY};box-shadow:0 40px 80px -24px rgba(0,0,0,.9)'><img class='kb' data-z='1.06' src='{pic(c['img'])}' "
             f"style='position:absolute;inset:0;width:100%;height:100%;object-fit:cover;filter:{P.NEW}'></div>"
             f"<div class='sans' {A('move', .6, .6, dx=-60, say=c['name'])} style='left:810px;top:380px;font-size:{fit(c['name'], 960, 96)}px'>{c['name']}</div>"
             f"<div {A('wipe', .9, .5)} style='position:absolute;left:814px;top:500px;width:120px;height:6px;background:{P.CORAL}'></div>"
             f"<div class='cond' {A('rise', 1.1)} style='left:814px;top:530px;width:960px;font-size:{fit(c['role'], 960, 36, 'Cond')}px;color:{P.IVORY}'>{c['role']}</div>"
             f"<div class='sans' {A('rise', 1.4)} style='left:814px;top:590px;width:960px;font-size:36px;color:{P.DIM}'>{c['note']}</div>")
    return page(body)


@piece("K24", "Citação sobre paisagem")
def k24(c):
    c = cfg(c, img="doc_gobekli", quote="First came the temple,<br>then the city.", who="KLAUS SCHMIDT", role="archaeologist, on Göbekli Tepe")
    body = photo_full(c["img"], grade=P.NEW, dark=.25)
    lines = c["quote"].split("<br>")
    s = min(fit(l, 1100, 92, "Ser") for l in lines)
    body += ("<div style='position:absolute;inset:0;background:linear-gradient(90deg,rgba(10,12,15,.85) 0%,rgba(10,12,15,.55) 45%,rgba(10,12,15,0) 75%)'></div>"
             f"<style>@font-face{{font-family:SerI;src:url('{P.url(P.FONTS / 'EB-Garamond-Italic.ttf')}')}}</style>"
             f"<div class='ser' {A('fade', .1, .6)} style='left:130px;top:250px;font-size:260px;color:{P.AMBAR};line-height:1'>“</div>")
    for k, l in enumerate(lines):
        body += (f"<div class='ser' {A('rise', round(.5 + k * .45, 2), .8, say=l)} style='left:170px;top:{440 + k * s * 1.2:.0f}px;font-family:SerI;"
                 f"font-size:{s}px;font-weight:500'>{l}</div>")
    yy = 440 + len(lines) * s * 1.2 + 40
    body += (f"<div {A('wipe', 1.6, .5)} style='position:absolute;left:174px;top:{yy:.0f}px;width:90px;height:5px;background:{P.AMBAR}'></div>"
             f"<div class='cond' {A('rise', 1.8)} style='left:174px;top:{yy + 26:.0f}px;font-size:36px;color:{P.IVORY}'>{c['who']}"
             f"<span style='color:{P.DIM};text-transform:none;letter-spacing:.02em'>&nbsp;&nbsp;·&nbsp;&nbsp;{c['role']}</span></div>")
    return page(body)


@piece("K25", "Afirmação lateral")
def k25(c):
    c = cfg(c, img="doc_machu", text="Built without iron tools —<br>and without the wheel.")
    body = photo_full(c["img"], grade=P.NEW, dark=.12)
    lines = c["text"].split("<br>")
    s = min(fit(l, 900, 60) for l in lines)
    hgt = len(lines) * s * 1.22 + 80
    body += (f"<div {A('move', .3, .7, dx=-160)} style='position:absolute;left:110px;top:{940 - hgt:.0f}px;width:1000px;height:{hgt:.0f}px;"
             f"background:rgba(12,14,17,.86);border-radius:16px;box-shadow:0 30px 60px -20px rgba(0,0,0,.7)'>"
             f"<div style='position:absolute;left:0;top:0;bottom:0;width:10px;background:{P.AMBAR};border-radius:16px 0 0 16px'></div>"
             + "".join(f"<div class='sans' style='left:60px;top:{40 + k * s * 1.22:.0f}px;font-size:{s}px'>{l}</div>" for k, l in enumerate(lines))
             + "</div>")
    return page(body)


@piece("K26", "Contador com ponto pulsando")
def k26(c):
    c = cfg(c, img="doc_machu", to=1.5, dec=None, pre="~", suf="M", label="VISITORS TO MACHU PICCHU IN 2019")
    if c["dec"] is None:                          # decimals only when the number has them
        c["dec"] = 0 if float(c["to"]).is_integer() else min(2, len(str(c["to"]).split(".")[1]))
    body = photo_full(c["img"], grade=P.NEW, dark=.55)
    txt = f"{c['pre']}{num(c['to'], c['dec'])}{c['suf']}"
    fs = P.fit(txt, 1480, 220, floor=100)         # the whole number on one line, however long
    body += (f"<div {A('ripple', .3, 1.4)} style='position:absolute;left:230px;top:470px;width:80px;height:80px;border-radius:50%;border:4px solid {P.PETRO}'></div>"
             f"<div {A('pop2', .2, .4)} style='position:absolute;left:250px;top:490px;width:40px;height:40px;border-radius:50%;background:{P.PETRO};"
             f"box-shadow:0 0 24px {P.PETRO}'></div>"
             f"<div class='sans' {A('count', .4, 1.4, to=c['to'], dec=c['dec'], pre=c['pre'], suf=c['suf'])} style='left:350px;top:{500 - fs // 2}px;font-size:{fs}px;white-space:nowrap'>{txt}</div>"
             f"<div class='cond' {A('rise', 1.2)} style='left:356px;top:640px;font-size:44px;color:{P.IVORY};letter-spacing:.12em'>{c['label']}</div>")
    return page(body)


@piece("K27", "Mosaico de fotos")
def k27(c):
    c = cfg(c, items=[("doc_chichen", "CHICHÉN ITZÁ"), ("doc_moai", "RAPA NUI"), ("doc_nazca", "NAZCA"), ("doc_machu", "MACHU PICCHU"),
                      ("doc_giza", "GIZA"), ("doc_gobekli", "GÖBEKLI TEPE")])
    body = ""
    cols, gw, gh, gap, x0, y0 = 3, 612, 520, 12, 12, 12
    for k, (img, lab) in enumerate(c["items"][:6]):
        x, y = x0 + (k % cols) * (gw + gap), y0 + (k // cols) * (gh + gap)
        t0 = round(.1 + k * .22, 2)
        body += (f"<div class='card' {A('pop2', t0, .5, say=lab)} style='left:{x}px;top:{y}px;width:{gw}px;height:{gh}px;border-radius:10px'>"
                 f"<img class='kb' data-z='1.08' src='{pic(img)}' style='filter:{P.NEW}'>"
                 "<div style='position:absolute;left:0;right:0;bottom:0;height:160px;background:linear-gradient(180deg,rgba(0,0,0,0),rgba(0,0,0,.7))'></div>"
                 f"<div class='cond' style='left:28px;bottom:22px;font-size:40px;color:{P.IVORY}'>{lab}</div></div>")
    return page(body)


@piece("K28", "Fluxo em etapas")
def k28(c):
    c = cfg(c, kicker="ONE THEORY: HOW A MOAI TRAVELLED", steps=["Carved at<br>Rano Raraku", "Stood<br>upright", "“Walked”<br>with ropes", "Set on<br>an ahu"], hot=2)
    fg, dim = ink()
    steps = c["steps"][:5]
    n = len(steps)
    bw, bh, gap = 330, 230, 90
    x0 = (W - (n * bw + (n - 1) * gap)) / 2
    y = 430
    card = "#FFFFFF" if P.THEME["paper"] else "rgba(9,11,13,.88)"
    body = ground() + (f"<div class='cond' {A('rise', .1)} style='left:0;width:{W}px;top:250px;text-align:center;font-size:36px;color:{fg};letter-spacing:.16em'>"
                       f"{c['kicker']}</div>")
    svg = ""
    for k, st in enumerate(steps):
        x = x0 + k * (bw + gap)
        t0 = round(.5 + k * .6, 2)
        hot = k == c["hot"]
        bd = P.AMBAR if hot else (fg if P.THEME["paper"] else "rgba(239,233,221,.85)")
        body += (f"<div {A('pop2', t0, .45, say=st.replace('<br>', ' '))} style='position:absolute;left:{x:.0f}px;top:{y}px;width:{bw}px;height:{bh}px;"
                 f"background:{card};border:{4 if hot else 2}px solid {bd};border-radius:16px;box-shadow:0 20px 40px -18px rgba(0,0,0,.45)'>"
                 f"<div class='mono' style='left:26px;top:20px;font-size:24px;color:{P.AMBAR if hot else dim}'>0{k + 1}</div>"
                 f"<div class='sans' style='left:26px;top:70px;width:{bw - 52}px;font-size:{min(fit(l, bw - 52, 44) for l in st.split('<br>'))}px;"
                 f"color:{fg};line-height:1.15'>{st}</div></div>")
        if k < n - 1:
            ax, ay = x + bw + 12, y + bh / 2
            svg += (f"<path {A('draw', round(t0 + .35, 2), .35)} d='M{ax:.0f} {ay:.0f} L{ax + gap - 34:.0f} {ay:.0f}' stroke='{fg}' stroke-width='4' fill='none'/>"
                    f"<path {A('fade', round(t0 + .6, 2), .2)} d='M{ax + gap - 44:.0f} {ay - 12:.0f} L{ax + gap - 26:.0f} {ay:.0f} L{ax + gap - 44:.0f} {ay + 12:.0f}' "
                    f"stroke='{fg}' stroke-width='4' fill='none'/>")
    body += f"<svg width='{W}' height='{H}' style='position:absolute;left:0;top:0'>{svg}</svg>"
    return page(body)


@piece("K29", "Cor que some pra P&B")
def k29(c):
    c = cfg(c, img="doc_machu", at=1.2, label="BACK IN 1911")
    body = (f"<div class='full'><img id='cs' class='kb' data-z='1.1' data-px='-20' src='{pic(c['img'])}' style='filter:{P.NEW}'></div>"
            "<div style='position:absolute;left:0;right:0;bottom:0;height:380px;background:linear-gradient(180deg,rgba(8,9,11,0),rgba(8,9,11,.75))'></div>"
            f"<div class='mono' {A('type', round(c['at'] + .9, 2), .8, say=c['label'])} style='left:120px;top:880px;font-size:64px;letter-spacing:.04em'>{c['label']}</div>"
            "<script>(function(){const T0=" + str(c["at"]) + ";(window.EXTRA=window.EXTRA||[]).push(t=>{const u=Math.max(0,Math.min(1,(t-T0)/1.1)),"
            "e=u<.5?2*u*u:1-Math.pow(-2*u+2,2)/2, im=document.getElementById('cs');"
            "if(im) im.style.filter=`grayscale(${e.toFixed(3)}) sepia(${(e*.18).toFixed(3)}) contrast(${(1+e*.08).toFixed(3)}) saturate(${(1.08-e*.08).toFixed(3)})`})})()</script>")
    return page(body)


@piece("K30", "Diagrama em corte (simplificado)")
def k30(c):
    c = cfg(c, kicker="GÖBEKLI TEPE · SIMPLIFIED CROSS-SECTION",
            layers=[("TOPSOIL", "#8A6A48", 60), ("FILL · HOW IT GOT THERE IS DEBATED", "#B89468", 330), ("BEDROCK", "#6F6A63", 150)],
            pillar="T-SHAPED PILLARS", depth="UP TO ~5.5 M")
    fg, dim = ink()
    x0, x1, top = 520, 1400, 330
    body = ground() + (f"<div class='cond' {A('rise', .1)} style='left:{x0}px;top:200px;font-size:34px;color:{fg};letter-spacing:.16em'>{c['kicker']}</div>")
    y = top
    labs = ""
    for k, (name, col, h) in enumerate(c["layers"]):
        t0 = round(.3 + k * .35, 2)
        body += (f"<div {A('unroll', t0, .6)} style='position:absolute;left:{x0}px;top:{y}px;width:{x1 - x0}px;height:{h}px;background:{col};"
                 f"background-image:repeating-linear-gradient(135deg,rgba(0,0,0,.06) 0 6px,rgba(0,0,0,0) 6px 16px)'></div>")
        labs += (f"<div {A('wipe', None, .3)} data-follow='pl' data-gap='{.5 + k * .35:.2f}' style='position:absolute;left:{x1}px;top:{y + h / 2:.0f}px;"
                 f"width:60px;height:3px;background:{fg}'></div>"
                 f"<div class='cond' {A('rise', None)} data-follow='pl' data-gap='{.6 + k * .35:.2f}' style='left:{x1 + 76}px;top:{y + h / 2 - 22:.0f}px;"
                 f"width:420px;font-size:{fit(name, 380, 36, 'Cond')}px;color:{fg}'>{name}</div>")
        y += h
    fill_top, fill_h = top + c["layers"][0][2], c["layers"][1][2]
    for k, px in enumerate(x0 + f * (x1 - x0) for f in (.22, .5, .78)):
        ph = fill_h - 40
        body += (f"<div id='{'pl' if k == 0 else f'pl{k}'}' {A('wipeup', round(1.5 + k * .2, 2), .7)} style='position:absolute;left:{px - 18}px;"
                 f"top:{fill_top + 40}px;width:36px;height:{ph}px;background:#EFE8D8;box-shadow:0 0 0 2px rgba(0,0,0,.25)'>"
                 f"<div style='position:absolute;left:-48px;top:0;width:132px;height:44px;background:#EFE8D8;box-shadow:0 0 0 2px rgba(0,0,0,.25)'></div></div>")
    body += labs + (f"<div class='tag' {A('pop2', 2.6, .4)} style='left:{x0 + 120}px;top:{fill_top - 70}px;font-size:36px;color:{P.AMBAR}'>{c['pillar']}</div>"
                    f"<div {A('wipeup', 2.4, .6)} style='position:absolute;left:{x0 - 50}px;top:{fill_top + 40}px;width:4px;height:{fill_h - 40}px;background:{P.CORAL}'></div>"
                    f"<div class='cond' {A('rise', 2.8)} style='left:{x0 - 330}px;width:240px;top:{fill_top + fill_h / 2 - 20:.0f}px;text-align:right;font-size:34px;"
                    f"color:{P.CORAL}'>{c['depth']}</div>")
    return page(body)
