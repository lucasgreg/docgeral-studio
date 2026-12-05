# DOC GERAL, round 3 (what the user kept): universal charts OVER the subject's own photo/footage ("img", the default look —
# "por cima da imagem" reads as documentary, flat paper read as a slide): donut, ranking bars, two crossing lines, the 1-in-N
# pictogram and the progress bar. Without "img" they fall back to light paper (theme "dia") or the dark grid ("noite").
# The rest of that round (table, maps on paper, location card, headline, before→after) was dropped by the user.
import math

import doc_pecas as P
from doc_pecas import A, H, W, cfg, fit, num, page, paper_bg, photo_full, piece, rgba, tw  # noqa: F401


def on_paper(c=None):
    """Light graph paper only in theme "dia" and only when the piece has no picture of its own behind it."""
    return P.THEME["paper"] and not (c or {}).get("img")


def ink(c=None):
    return (P.PAPER_INK, "rgba(27,26,23,.6)") if on_paper(c) else (P.IVORY, P.DIM)


def ground(c=None):
    """The subject's own photo or footage (darkened, a little soft) when given; otherwise paper by day, the grid by night."""
    if (c or {}).get("img"):
        return (photo_full(c["img"], dark=.62, blur=5, z=1.06) +
                "<div style='position:absolute;inset:0;background:linear-gradient(90deg,rgba(10,12,15,.55) 0%,rgba(10,12,15,.15) 60%,rgba(10,12,15,.35) 100%)'></div>")
    return paper_bg() if P.THEME["paper"] else "<div class='grid'></div>"


def head(title, sub, fg, dim, x=160, y=120):
    return (f"<div class='sans' {A('rise', .1)} style='left:{x}px;top:{y}px;font-size:{fit(title, 1500, 68)}px;color:{fg}'>{title}</div>"
            + (f"<div class='cond' {A('rise', .3)} style='left:{x + 4}px;top:{y + 86}px;font-size:30px;color:{dim}'>{sub}</div>" if sub else ""))


# ── charts ──────────────────────────────────────────────────────────────────────────────────────────
@piece("K31", "Rosca de porcentagem")
def k31(c):
    c = cfg(c, pct=71, label="of Earth's surface is water", title="A water planet", sub="", img="doc_ocean")
    fg, dim = ink(c)
    cx, cy, r = 700, 560, 260
    a = 2 * math.pi * c["pct"] / 100
    ex, ey = cx + r * math.sin(a), cy - r * math.cos(a)
    body = ground(c) + head(c["title"], c["sub"], fg, dim)
    body += (f"<svg width='{W}' height='{H}' style='position:absolute;left:0;top:0'>"
             f"<circle cx='{cx}' cy='{cy}' r='{r}' fill='none' stroke='{rgba('#8A8579', .22)}' stroke-width='70'/>"
             f"<path {A('draw', .4, 1.6)} d='M{cx} {cy - r} A{r} {r} 0 {1 if c['pct'] > 50 else 0} 1 {ex:.1f} {ey:.1f}' fill='none' stroke='{P.PETRO}' "
             f"stroke-width='70'/></svg>"
             f"<div class='sans' {A('count', .5, 1.5, to=c['pct'], suf='%')} style='left:{cx - 250}px;width:500px;top:{cy - 78}px;text-align:center;"
             f"font-size:150px;color:{fg}'>{c['pct']}%</div>"
             f"<div class='sans' {A('rise', 1.6, say=c['label'])} style='left:1080px;top:{cy - 60}px;width:700px;font-size:{fit(c['label'], 1400, 60)}px;"
             f"color:{fg};line-height:1.15'>{c['label']}</div>"
             f"<div {A('wipe', 1.9, .5)} style='position:absolute;left:1084px;top:{cy - 100}px;width:120px;height:6px;background:{P.PETRO}'></div>")
    return page(body)


@piece("K33", "Ranking com barras")
def k33(c):
    c = cfg(c, title="The world's tallest buildings", sub="height in metres", unit=" m", img="doc_skyline",
            rows=[("Burj Khalifa", 828), ("Merdeka 118", 679), ("Shanghai Tower", 632), ("Makkah Clock Tower", 601), ("Ping An Finance Center", 599)])
    fg, dim = ink(c)
    rows = c["rows"][:7]
    mx = max(v for _, v in rows)
    x0, x1, y0 = 620, 1640, 330
    rh = min(120, 620 / len(rows))
    body = ground(c) + head(c["title"], c["sub"], fg, dim)
    for k, (name, v) in enumerate(rows):
        y = y0 + k * rh
        t0 = round(.4 + k * .3, 2)
        col = P.AMBAR if k == 0 else (P.PETRO if on_paper(c) else "rgba(239,233,221,.45)")
        wv = (x1 - x0) * v / mx
        body += (f"<div class='mono' {A('fade', t0)} style='left:160px;top:{y + 10:.0f}px;font-size:34px;color:{dim}'>{k + 1:02d}</div>"
                 f"<div class='sans' {A('rise', t0, say=name)} style='left:240px;top:{y + 4:.0f}px;width:360px;font-size:{fit(name, 360, 40)}px;color:{fg}'>{name}</div>"
                 f"<div {A('wipe', round(t0 + .1, 2), .8)} style='position:absolute;left:{x0}px;top:{y + 8:.0f}px;width:{wv:.0f}px;height:{rh * .5:.0f}px;"
                 f"background:{col};border-radius:0 8px 8px 0'></div>"
                 f"<div class='sans' {A('count', round(t0 + .2, 2), .9, to=v, suf=c['unit'])} style='left:{x0 + wv + 20:.0f}px;top:{y + 2:.0f}px;"
                 f"font-size:42px;color:{fg}'>{v}{c['unit']}</div>")
    return page(body)


@piece("K34", "Duas linhas que se cruzam")
def k34(c):
    c = cfg(c, title="Where people live", sub="world population, billions", xs=[1950, 1980, 2007, 2020], img="doc_suburb",
            a=("CITIES", [0.75, 1.75, 3.3, 4.4]), b=("COUNTRYSIDE", [1.78, 2.71, 3.3, 3.4]), cross=2, note="2007: cities overtake the countryside")
    fg, dim = ink(c)
    xs = c["xs"]
    gx0, gx1, gy0, gy1 = 260, 1560, 880, 330
    top = max(max(c["a"][1]), max(c["b"][1])) * 1.15
    fx = lambda v: gx0 + (v - xs[0]) / (xs[-1] - xs[0]) * (gx1 - gx0)
    fy = lambda v: gy0 - v / top * (gy0 - gy1)
    body = ground(c) + head(c["title"], c["sub"], fg, dim) + (
        f"<div style='position:absolute;left:{gx0}px;top:{gy0}px;width:{gx1 - gx0}px;height:2px;background:{dim}'></div>")
    svg = ""
    for k, ((name, vals), col) in enumerate(((c["a"], P.AMBAR), (c["b"], P.PETRO))):
        d = "M" + " L".join(f"{fx(x):.0f} {fy(v):.0f}" for x, v in zip(xs, vals))
        svg += (f"<path id='l{k}' {A('draw', round(.6 + k * .3, 2), 2.0)} d='{d}' fill='none' stroke='{col}' stroke-width='7' stroke-linejoin='round' "
                f"stroke-linecap='round'/>")
        ex, ey = fx(xs[-1]), fy(vals[-1])
        body += (f"<div class='cond' {A('rise', None)} data-follow='l{k}' data-gap='2.0' style='left:{ex + 24:.0f}px;top:{ey - 22:.0f}px;font-size:36px;"
                 f"color:{col}'>{name}</div>")
    for x in xs:
        body += f"<div class='mono' {A('fade', .4)} style='left:{fx(x) - 60:.0f}px;width:120px;top:{gy0 + 16}px;text-align:center;font-size:26px;color:{dim}'>{x}</div>"
    cxp, cyp = fx(xs[c["cross"]]), fy(c["a"][1][c["cross"]])
    body += (f"<svg width='{W}' height='{H}' style='position:absolute;left:0;top:0'>{svg}</svg>"
             f"<div {A('ripple', 2.7, 1.2)} style='position:absolute;left:{cxp - 40:.0f}px;top:{cyp - 40:.0f}px;width:80px;height:80px;border-radius:50%;"
             f"border:4px solid {fg}'></div>"
             f"<div {A('pop2', 2.6, .4)} style='position:absolute;left:{cxp - 14:.0f}px;top:{cyp - 14:.0f}px;width:28px;height:28px;border-radius:50%;"
             f"background:{fg}'></div>"
             f"<div class='tag' {A('pop2', 2.9, .45, say=c['note'])} style='left:{cxp - 560:.0f}px;top:{cyp - 130:.0f}px;font-size:36px;color:{P.AMBAR}'>{c['note']}</div>")
    return page(body)


@piece("K35", "Pictograma: 1 em cada N")
def k35(c):
    c = cfg(c, total=20, hit=5, big="1 in 4", sub="people lack safely managed drinking water", source="WHO / UNICEF, 2022", img="doc_water_tap")
    fg, dim = ink(c)
    n, hit, cols = int(c["total"]), int(c["hit"]), 10
    gx = 120
    x0 = (W - cols * gx) / 2
    body = ground(c)

    def person(x, y, col, t0):
        return (f"<svg {A('pop2', t0, .35)} width='80' height='120' viewBox='0 0 80 120' style='position:absolute;left:{x:.0f}px;top:{y:.0f}px'>"
                f"<circle cx='40' cy='22' r='18' fill='{col}'/><path d='M14 118 L14 66 Q14 46 40 46 Q66 46 66 66 L66 118 Z' fill='{col}'/></svg>")
    for k in range(n):
        x, y = x0 + (k % cols) * gx + 20, 260 + (k // cols) * 170
        on = k < hit
        col = P.CORAL if on else (rgba("#1B1A17", .18) if on_paper(c) else "rgba(239,233,221,.2)")
        body += person(x, y, col, round(.2 + k * .04, 2))
    yb = 260 + ((n - 1) // cols + 1) * 170 + 30
    body += (f"<div class='sans' {A('rise', 1.4, say=c['big'])} style='left:0;width:{W}px;top:{yb}px;text-align:center;font-size:110px;color:{P.CORAL}'>{c['big']}</div>"
             f"<div class='sans' {A('rise', 1.7)} style='left:0;width:{W}px;top:{yb + 128}px;text-align:center;font-size:44px;color:{fg}'>{c['sub']}</div>"
             f"<div class='mono' {A('fade', 2.0)} style='right:80px;top:1000px;font-size:22px;color:{dim}'>{c['source']}</div>")
    return page(body)


@piece("K36", "Barra de progresso")
def k36(c):
    c = cfg(c, pct=26.1, dec=1, title="How much of the seafloor is mapped?", label="mapped in high resolution", source="Seabed 2030 project, June 2024",
            img="doc_deep_sea")
    fg, dim = ink(c)
    body = ground(c) + head(c["title"], "", fg, dim)
    x0, x1, y = 160, 1760, 560
    body += (f"<div style='position:absolute;left:{x0}px;top:{y}px;width:{x1 - x0}px;height:70px;border-radius:35px;"
             f"background:{rgba('#8A8579', .25)}'></div>"
             f"<div {A('wipe', .5, 1.6)} style='position:absolute;left:{x0}px;top:{y}px;width:{(x1 - x0) * c['pct'] / 100:.0f}px;height:70px;border-radius:35px;"
             f"background:{P.PETRO};box-shadow:0 0 24px {rgba(P.PETRO, .5)}'></div>"
             f"<div class='sans' {A('count', .5, 1.6, to=c['pct'], dec=c['dec'], suf='%')} style='left:{x0}px;top:{y + 100}px;font-size:120px;color:{fg}'>"
             f"{num(c['pct'], c['dec'])}%</div>"
             f"<div class='sans' {A('rise', 1.6)} style='left:{x0 + 6}px;top:{y + 250}px;font-size:44px;color:{fg}'>{c['label']}</div>"
             f"<div class='mono' {A('fade', 2.0)} style='right:160px;top:{y + 130}px;font-size:24px;color:{dim}'>{c['source']}</div>")
    return page(body)
