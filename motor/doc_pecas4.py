# DOC GERAL, round 4 (Mac, 13/nov): the "data on screen" kit the user asked for, studied on a validated listicle channel
# (229k views): a graphite ground, one accent colour (the theme's AMBAR: orange in "grafite"), condensed uppercase labels,
# and text that keeps landing OVER the footage. Our own design, our own code; registered into the same PIECES.
#   K40 ranking position · K41 figure in the corner (lower third) · K42 sentence in a box over the picture
#   K43 big number on graphite · K44 before/after bars · K45 section title over the footage
import re

import doc_pecas as P
from doc_pecas import A, W, cfg, fit, page, photo_full, piece, print_photo, tw  # noqa: F401

SLATE = "linear-gradient(135deg,#2B323B 0%,#1B2026 55%,#121519 100%)"
BRANCO, APAGADO, CAIXA = "#FFFFFF", "rgba(255,255,255,.62)", "rgba(18,21,25,.84)"


def slate(c=None):
    """The graphite ground; with a picture, the picture far behind it (blurred, mostly covered)."""
    if (c or {}).get("img"):
        return (photo_full(c["img"], dark=.5, blur=16, z=1.04) +
                f"<div style='position:absolute;inset:0;background:{SLATE};opacity:.88'></div>")
    return f"<div style='position:absolute;inset:0;background:{SLATE}'></div>"


def _num(v):
    """('$', 470000, '') from '$470,000'; None when the text is not one whole number (then it pops instead of counting)."""
    m = re.match(r"^([^\d]*?)(\d{1,3}(?:[.,  ]\d{3})+|\d+)(\D.*)?$", str(v).strip())
    if not m:
        return None
    return m.group(1), int(re.sub(r"\D", "", m.group(2))), m.group(3) or ""


def valor(v, size, t0, color=BRANCO):
    """A figure: counts up when it is one whole number, pops in otherwise."""
    p = _num(v)
    st = f"style='display:inline-block;font-family:Cond;font-size:{size}px;line-height:1;color:{color}'"
    if p and p[1] >= 10:
        return f"<span {A('count', t0, 1.2, to=p[1], pre=p[0] or None, suf=p[2] or None)} {st}>{v}</span>"
    return f"<span {A('pop2', t0, .5, say=str(v))} {st}>{v}</span>"


def rotulo(txt, size, color, sp=".24em"):
    return f"font-family:Cond;font-size:{size}px;letter-spacing:{sp};color:{color};text-transform:uppercase"


@piece("K40", "Posição do ranking")
def k40(c):
    c = cfg(c, kicker="NUMBER", n="10", name="VICTORVILLE", sub="SAN BERNARDINO COUNTY", img="doc_giza")
    ac = P.AMBAR
    nm = str(c["name"]).upper()
    s = fit(nm, 900 if c.get("img") else 1500, 104, "Cond")
    body = slate(c)
    body += (f"<div {A('rise', .1)} style='position:absolute;left:170px;top:270px;{rotulo('', 30, ac, '.34em')}'>{c['kicker']}</div>"
             f"<div {A('pop2', .3, .55, say=str(c['n']))} style='position:absolute;left:160px;top:300px;font-family:Cond;font-size:270px;"
             f"line-height:1;color:{BRANCO}'>{c['n']}</div>"
             f"<div {A('move', .7, .6, dx=-70, say=nm)} style='position:absolute;left:170px;top:600px;font-family:Cond;font-size:{s}px;"
             f"line-height:1;color:{BRANCO}'>{nm}</div>")
    if c.get("sub"):
        body += (f"<div {A('rise', .95)} style='position:absolute;left:174px;top:{616 + s:.0f}px;{rotulo('', 28, APAGADO, '.2em')}'>"
                 f"{c['sub']}</div>")
    body += f"<div {A('wipe', 1.1, .7)} style='position:absolute;left:170px;top:{668 + s:.0f}px;width:440px;height:7px;background:{ac}'></div>"
    if c.get("img"):
        body += print_photo(c["img"], 1110, 250, 650, 520, t0=.5, border=8, kind="card")
    return page(body)


@piece("K41", "Dado no canto")
def k41(c):
    c = cfg(c, img="doc_giza", kicker="PEAK MEDIAN PRICE", value="$470,000", sub="SPRING 2022")
    ac = P.AMBAR
    val = str(c["value"])
    s = fit(val, 640, 96, "Cond")
    body = photo_full(c["img"], dark=.1, z=1.08)
    body += (f"<div {A('move', .25, .55, dx=-90)} style='position:absolute;left:110px;top:{790 - s:.0f}px;white-space:nowrap;"
             f"padding:22px 30px 24px 38px;background:{CAIXA};border-left:8px solid {ac};border-radius:3px;"
             f"box-shadow:0 24px 60px -20px rgba(0,0,0,.8)'>"
             f"<div style='{rotulo('', 24, ac, '.22em')}'>{c['kicker']}</div>"
             f"<div style='margin-top:6px'>{valor(val, s, .55)}</div>"
             + (f"<div style='margin-top:10px;{rotulo('', 22, APAGADO, '.18em')}'>{c['sub']}</div>" if c.get("sub") else "")
             + "</div>")
    return page(body)


@piece("K42", "Frase em caixa sobre a imagem")
def k42(c):
    c = cfg(c, img="doc_giza", text="At least two, you will not.")
    t = str(c["text"])
    s = fit(t, 1150, 58, "Sans", floor=40)
    body = photo_full(c["img"], dark=.12, z=1.08)
    body += (f"<div style='position:absolute;left:0;width:{W}px;top:330px;text-align:center'>"
             f"<span {A('pop2', .3, .5, say=t)} style='display:inline-block;max-width:1300px;background:{CAIXA};"
             f"border-left:9px solid {P.AMBAR};border-radius:3px;padding:24px 44px 28px;font-family:Sans;font-size:{s}px;"
             f"line-height:1.18;color:{BRANCO};box-shadow:0 24px 60px -20px rgba(0,0,0,.8)'>{t}</span></div>")
    return page(body)


@piece("K43", "Número grande em grafite")
def k43(c):
    c = cfg(c, kicker="EQUITY ERASED IN 4 YEARS", value="$114,000", sub="NO FLIP OR DAMAGE")
    ac = P.AMBAR
    val = str(c["value"])
    s = fit(val, 1400, 230, "Cond")
    body = slate(c)
    body += (f"<div {A('rise', .1)} style='position:absolute;left:170px;top:{430 - s * .55:.0f}px;{rotulo('', 32, ac, '.3em')}'>"
             f"{c['kicker']}</div>"
             f"<div style='position:absolute;left:160px;top:{470 - s * .5:.0f}px'>{valor(val, s, .35)}</div>"
             f"<div {A('wipe', 1.2, .7)} style='position:absolute;left:170px;top:{490 + s * .58:.0f}px;width:{min(tw(val, s, 'Cond'), 900):.0f}px;"
             f"height:8px;background:{ac}'></div>")
    if c.get("sub"):
        body += (f"<div {A('rise', 1.4)} style='position:absolute;left:172px;top:{520 + s * .58:.0f}px;{rotulo('', 28, APAGADO, '.2em')}'>"
                 f"{c['sub']}</div>")
    return page(body)


@piece("K44", "Antes e depois em barras")
def k44(c):
    c = cfg(c, kicker="SAME HOUSE PRICE REVISION", barras=[["MAY 2022", "$612,000"], ["THIS SPRING", "$498,000"]])
    ac = P.AMBAR
    itens = [(str(a), str(b)) for a, b in (c.get("barras") or [])[:4]]
    vals = [(_num(b) or ("", 0, ""))[1] for _, b in itens]
    mx = max(vals + [1])
    n = max(1, len(itens))
    larg, gap = 190, 150
    x0 = (W - (n * larg + (n - 1) * gap)) / 2
    base, alto = 860, 470
    body = slate(c)
    body += (f"<div {A('rise', .1)} style='position:absolute;left:0;width:{W}px;top:150px;text-align:center;"
             f"{rotulo('', 32, ac, '.3em')}'>{c['kicker']}</div>"
             f"<div style='position:absolute;left:{x0 - 60:.0f}px;top:{base}px;width:{n * larg + (n - 1) * gap + 120:.0f}px;height:3px;"
             f"background:rgba(255,255,255,.25)'></div>")
    for k, ((rot, txt), v) in enumerate(zip(itens, vals)):
        h = max(40, alto * v / mx) if v else 40
        x = x0 + k * (larg + gap)
        t0 = round(.4 + k * .55, 2)
        cor = f"linear-gradient(180deg,rgba(255,255,255,.28),rgba(255,255,255,0)),{ac}" if k == 0 else "linear-gradient(180deg,#9AA3AD,#5D6670)"
        body += (f"<div {A('wipeup', t0, .8)} style='position:absolute;left:{x:.0f}px;top:{base - h:.0f}px;width:{larg}px;height:{h:.0f}px;"
                 f"background:{cor};border-radius:6px 6px 0 0'></div>"
                 f"<div style='position:absolute;left:{x - 80:.0f}px;width:{larg + 160}px;top:{base - h - 92:.0f}px;text-align:center'>"
                 f"{valor(txt, fit(txt, larg + 150, 64, 'Cond'), round(t0 + .3, 2))}</div>"
                 f"<div {A('rise', round(t0 + .2, 2))} style='position:absolute;left:{x - 80:.0f}px;width:{larg + 160}px;top:{base + 22}px;"
                 f"text-align:center;{rotulo('', 24, APAGADO, '.16em')}'>{rot}</div>")
    return page(body)


@piece("K45", "Título sobre a filmagem")
def k45(c):
    c = cfg(c, img="doc_giza", kicker="CALIFORNIA REAL ESTATE", title="SUBURBAN HOME", sub="NOTHING STANDS OUT")
    ac = P.AMBAR
    t = str(c["title"]).upper()
    s = fit(t, 1500, 140, "Cond")
    body = photo_full(c["img"], dark=.42, z=1.08)
    body += ("<div style='position:absolute;inset:0;background:radial-gradient(ellipse at 50% 48%,rgba(10,12,15,.55) 0%,"
             "rgba(10,12,15,0) 62%)'></div>"
             f"<div {A('rise', .15)} style='position:absolute;left:0;width:{W}px;top:{470 - s * .62:.0f}px;text-align:center;"
             f"{rotulo('', 30, ac, '.34em')};text-shadow:0 2px 14px rgba(0,0,0,.9)'>{c['kicker']}</div>"
             f"<div {A('rise', .4, .8, say=t)} style='position:absolute;left:0;width:{W}px;top:{500 - s * .5:.0f}px;text-align:center;"
             f"font-family:Cond;font-size:{s}px;line-height:1;color:{BRANCO};text-shadow:0 10px 40px rgba(0,0,0,.6)'>{t}</div>"
             f"<div {A('wipe', .9, .7)} style='position:absolute;left:{W // 2 - 90}px;top:{520 + s * .62:.0f}px;width:180px;height:6px;"
             f"background:{ac}'></div>")
    if c.get("sub"):
        body += (f"<div {A('rise', 1.1)} style='position:absolute;left:0;width:{W}px;top:{548 + s * .62:.0f}px;text-align:center;"
                 f"{rotulo('', 26, 'rgba(255,255,255,.8)', '.24em')}'>{c['sub']}</div>")
    return page(body)


@piece("K46", "Tela de impacto")
def k46(c):
    """The strongest sentence alone: a plain dark (or white) screen, big words landing one by one, 1-2 in the accent."""
    c = cfg(c, text="E ninguém percebeu o que estava acontecendo.", destaque=["ninguém"], fundo="escuro")
    claro = str(c.get("fundo") or "").lower() == "claro"
    fundo, tinta = ("#F4F1EA", "#121418") if claro else ("#0B0D10", BRANCO)
    alvo = {str(x).lower().strip(".,!?;:\"'“”") for x in (c.get("destaque") or [])}
    palavras = str(c["text"]).split()
    s = fit(" ".join(palavras), 1500 * (2 if len(palavras) > 5 else 1), 132, "Sans", floor=70)
    out = ""
    for k, w in enumerate(palavras):
        cor = P.AMBAR if w.lower().strip(".,!?;:\"'“”") in alvo else tinta
        out += (f"<span {A('rise', round(.25 + k * .2, 2), .55, say=w)} style='display:inline-block;margin:0 .14em;"
                f"color:{cor}'>{w}</span> ")
    grao = "" if claro else ("<div style='position:absolute;inset:0;background:radial-gradient(ellipse at 50% 50%,"
                             "rgba(255,255,255,.05) 0%,rgba(0,0,0,0) 60%)'></div>")
    body = (f"<div style='position:absolute;inset:0;background:{fundo}'></div>{grao}"
            f"<div style='position:absolute;left:180px;right:180px;top:0;bottom:0;display:flex;align-items:center;"
            f"justify-content:center;text-align:center'><div style='font-family:Sans;font-size:{s}px;line-height:1.12;"
            f"letter-spacing:-.01em'>{out}</div></div>")
    return page(body, exit=False)
