# DOC GERAL, round 10 (Mac, 24/dez): the "ARQUIVO ANTIGO" look (theme "antigo"), measured on an old-west reference the
# user sent: everything black and white; photos full-screen or framed on a warm black ground with a slow push; a light that
# picks out the thing being said; a typewritten page with an amber marker; serif chapter / date cards; a flat tan map; the
# source in the lower-left corner. No sound effects, no subtitles.
#   K91 typewritten transcription · K92 chapter card · K93 date/fact card · K94 map
# Honesty: K91 only types words the narration says, and is labelled "Transcrição" - it is not a scanned document.
import html as H_
import json
from pathlib import Path

import doc_pecas as P
from doc_pecas import H, W, cfg, page, piece  # noqa: F401

SERIF = "font-family:Georgia,serif"   # no quotes: it goes inside style='...'
CREME, AMBAR, FUNDO = "#EAE3D2", "#E0A95B", "radial-gradient(ellipse at 50% 46%,#2A251E 0%,#1B1712 55%,#100D0A 100%)"
TRANSCR = {"pt": "Transcrição", "en": "Transcription", "es": "Transcripción", "fr": "Transcription", "de": "Abschrift",
           "it": "Trascrizione", "cs": "Přepis", "sk": "Prepis", "pl": "Transkrypcja", "nl": "Transcriptie", "uk": "Транскрипція",
           "ru": "Расшифровка", "ko": "전사", "ja": "書き起こし"}


def _e(s):
    return H_.escape(str(s or ""), quote=True)


def _dur():
    return float(((P.MODE.get("plan") or {}).get("dur")) or 6.0)


# one script for every moving part of this look; t = seconds inside the block
ANIM = ("<script>(window.EXTRA=window.EXTRA||[]).push(function(t){"
        "var c=function(v){return Math.max(0,Math.min(1,v))},s=function(u){return u*u*(3-2*u)};"
        # slow push: scale from z0 to z1 between t0 and t2
        "document.querySelectorAll('.a10').forEach(function(e){var d=e.dataset,u=c((t-d.t0)/(d.t2-d.t0));"
        "e.style.transform='scale('+(+d.z0+(d.z1-d.z0)*u)+')'});"
        # full screen first, then it pulls back into its frame
        "document.querySelectorAll('.ab10').forEach(function(e){var d=e.dataset,u=s(c((t-d.tm)/0.7)),z=+d.zc*(1+0.05*c((t-d.t0)/(d.tm-d.t0)));"
        "e.style.transform='scale('+(u<=0?z:z+(1-z)*u+0.035*c((t-d.tm-0.7)/(d.t2-d.tm)))+')'});"
        "document.querySelectorAll('.av10').forEach(function(e){var d=e.dataset,u=s(c((t-d.tm)/0.7));"
        "e.style.translate='0px '+(+d.dy*u)+'px';"
        "e.style.transform='scale('+(1+0.03*c((t-d.t0)/(d.tm-d.t0))+(d.zc-1)*u+0.05*c((t-d.tm-0.7)/(d.t2-d.tm)))+')'});"
        # the light on one thing at a time
        "document.querySelectorAll('.f10').forEach(function(e){var L=JSON.parse(e.dataset.l),a=null,p=null,i;"
        "for(i=0;i<L.length;i++){if(t>=L[i][0]){p=a;a=L[i]}}if(!a){e.style.opacity=0;return}var u=s(c((t-a[0])/0.6));"
        "var x=a[1],y=a[2],r=a[3];if(p){x=p[1]+(x-p[1])*u;y=p[2]+(y-p[2])*u;r=p[3]+(r-p[3])*u}"
        "e.style.opacity=p?1:u;var W=e.clientWidth,R=r*W;"
        "e.style.background='radial-gradient(circle at '+x*100+'% '+y*100+'%,rgba(255,255,255,.11) 0px,rgba(0,0,0,0) '+R+'px,rgba(0,0,0,.76) '+(R*1.75)+'px)'});"
        # a legenda da foto some quando a camera chega perto
        "document.querySelectorAll('.lg10').forEach(function(e){e.style.opacity=1-c((t-e.dataset.t)/0.5)});"
        "});</script>")


def _aspecto(path):
    from PIL import Image
    try:
        with Image.open(path) as im:
            return im.width / max(1, im.height)
    except OSError:
        return 4 / 3


def _caixa(asp):
    h = 880
    w = int(h * asp)
    if w > 1560:
        w, h = 1560, int(1560 / asp)
    return w, h


def vista(src, asp, modo, t0, t2, foco=None, fonte="", ws=None, s0=0.0, dur=6.0, zf=1.13):
    """One photo or footage shot, t0..t2 inside the block. src = the <img> attributes (class vid + data-* for footage)."""
    t2 = min(t2, dur)
    if t2 <= t0:
        t2 = t0 + .5
    if modo == "cheia":
        return (f"<div class='a10' data-t0='{t0:.3f}' data-t2='{t2 + .4:.3f}' data-z0='1.02' data-z1='{zf}' style='position:absolute;inset:0'>"
                f"<img {src} style='position:absolute;inset:0;width:100%;height:100%;object-fit:cover;filter:{P.NEW}'></div>")
    w, h = _caixa(asp)
    x, y = (W - w) // 2, 46 + (880 - h) // 2
    luz = ""
    if modo == "foco" and foco:
        import doc_engine as DE
        pts, t = [], t0 + .9
        for k, f in enumerate(foco[:3]):
            q = DE._quando(f.get("palavra"), ws, s0)          # the second the word is spoken
            t = max(t, q if q is not None and q < t2 - 1 else t0 + .9 + k * max(1.2, (t2 - t0 - 1.2) / len(foco[:3])))
            pts.append([round(t, 2), float(f["x"]), float(f["y"]), max(.07, min(.24, float(f.get("r") or .12)))])
            t += .8
        luz = f"<div class='f10' data-l='{json.dumps(pts)}' style='position:absolute;inset:0;opacity:0'></div>"
    quadro = (f"<div style='position:absolute;left:{x}px;top:{y}px;width:{w}px;height:{h}px;border:4px solid #CFC7B2;box-sizing:content-box;"
              f"margin:-4px 0 0 -4px;box-shadow:0 30px 80px rgba(0,0,0,.75);overflow:hidden'>"
              f"<img {src} style='position:absolute;inset:0;width:100%;height:100%;object-fit:cover;filter:{P.NEW}'>{luz}</div>")
    origem = f"transform-origin:{x + w / 2}px {y + h / 2}px"
    if modo == "avanca":                                # framed first, then it comes forward to the full screen
        zc = max(W / w, H / h) * 1.02
        tm = t0 + min(1.8, (t2 - t0) * .45)
        mov = (f"<div class='av10' data-t0='{t0:.3f}' data-tm='{tm:.3f}' data-t2='{t2 + .4:.3f}' data-zc='{zc:.3f}' "
               f"style='position:absolute;inset:0;{origem};translate:0 0' data-dy='{H / 2 - (y + h / 2):.1f}'>{quadro}</div>")
    elif modo == "abre" and t2 - t0 >= 2.4:
        zc = max(W / w, H / h) * 1.02
        tm = t0 + min(3.0, (t2 - t0) * .5)
        mov = (f"<div class='ab10' data-t0='{t0:.3f}' data-tm='{tm:.3f}' data-t2='{t2 + .4:.3f}' data-zc='{zc:.3f}' "
               f"style='position:absolute;inset:0;{origem}'>{quadro}</div>")
    else:
        # foco: entra na moldura e a camera chega perto ate a foto quase encher a tela (bordas aparecendo dos lados)
        z1 = max(1.12, min(1.45, W * .93 / w)) if modo == "foco" else 1.055
        fim = t0 + 2.6 if modo == "foco" else t2 + .4
        mov = (f"<div class='a10' data-t0='{t0:.3f}' data-t2='{fim:.3f}' data-z0='1.0' data-z1='{z1}' "
               f"style='position:absolute;inset:0;{origem}'>{quadro}</div>")
    leg = ""
    if fonte:
        some = f"class='lg10' data-t='{t0 + 1.1:.2f}' " if modo == "foco" else ""
        if modo == "avanca":
            some = f"class='lg10' data-t='{tm:.2f}' "
        leg = (f"<div {some}style='position:absolute;left:14px;background:rgba(0,0,0,.6);padding:5px 14px;bottom:22px;{SERIF};font-size:27px;color:{CREME};"
               f"max-width:1700px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;z-index:30'>{_e(fonte)}</div>")
    return f"<div style='position:absolute;inset:0;background:{FUNDO}'></div>{mov}{leg}"


def par(srcs, asps, t0, t2, fonte=""):
    """Two photos side by side in their frames, as the reference shows a pair of related pictures."""
    quadros = ""
    for k, (src, asp) in enumerate(zip(srcs, asps)):
        h = 860
        w = min(820, max(520, int(h * asp)))
        x = 480 - w // 2 + 960 * k + (40 if k == 0 else -40)
        quadros += (f"<div style='position:absolute;left:{x}px;top:70px;width:{w}px;height:{h}px;border:4px solid #CFC7B2;"
                    f"margin:-4px 0 0 -4px;box-shadow:0 30px 80px rgba(0,0,0,.75);overflow:hidden'>"
                    f"<img {src} style='position:absolute;inset:0;width:100%;height:100%;object-fit:cover;filter:{P.NEW}'></div>")
    leg = (f"<div style='position:absolute;left:44px;bottom:28px;{SERIF};font-size:27px;color:{CREME};max-width:1700px;white-space:nowrap;"
           f"overflow:hidden;text-overflow:ellipsis'>{_e(fonte)}</div>") if fonte else ""
    return (f"<div style='position:absolute;inset:0;background:{FUNDO}'></div>"
            f"<div class='a10' data-t0='{t0:.3f}' data-t2='{t2 + .4:.3f}' data-z0='1.0' data-z1='1.035' style='position:absolute;inset:0'>{quadros}</div>{leg}")


def titulo(txt, sub="", t0=.15, fica=3.6):
    """The film's title: serif, centred, over the darkened and blurred picture."""
    s = 96 if len(str(txt)) <= 30 else 68
    return (f"<div class='cap' data-t0='{t0}' data-t2='{t0 + fica:.2f}' style='position:absolute;inset:0;z-index:45;opacity:0;"
            f"background:rgba(0,0,0,.52);backdrop-filter:blur(6px);display:flex;flex-direction:column;align-items:center;justify-content:center;"
            f"text-align:center;padding:0 160px'><div style='{SERIF};font-weight:700;font-size:{s}px;color:{CREME};"
            f"text-shadow:0 6px 30px #000'>{_e(txt)}</div>"
            + (f"<div style='{SERIF};font-size:36px;color:#BDB6A6;margin-top:22px'>{_e(sub)}</div>" if sub else "") + "</div>")


def _linhas(partes, largura=56):
    """[(word, marked)] wrapped into typewriter lines."""
    out, cur, n = [], [], 0
    for w, m in partes:
        if cur and n + 1 + len(w) > largura:
            out.append(cur)
            cur, n = [], 0
        cur.append((w, m))
        n += len(w) + (1 if len(cur) > 1 else 0)
    if cur:
        out.append(cur)
    return out


@piece("K91", "Documento datilografado com grifo")
def k91(c):
    c = cfg(c, trecho="I have done nothing but punch cattle all my life. I never married and drifted from one place to another.",
            grifo="I have done nothing but punch cattle all my life.",
            antes="I have worked for every big cattle company in the county, and on ranches further south when the work ran out.",
            depois="When I got too old to ride the range I came to town. I do not know how I will get along from here.")
    norm = lambda x: "".join(ch for ch in x.lower() if ch.isalnum())            # noqa: E731
    antes, trecho, depois = (str(c.get(k) or "").split()[-90 if k == "antes" else 0:][:90] for k in ("antes", "trecho", "depois"))
    g = [norm(w) for w in str(c.get("grifo") or "").split()]
    tn = [norm(w) for w in trecho]
    ini = next((i for i in range(len(tn)) if g and tn[i:i + len(g)] == g), None)
    faixa = range(ini, ini + len(g)) if ini is not None else range(0, min(len(trecho), 16))
    blocos = [[(w, False) for w in antes], [(w, i in faixa) for i, w in enumerate(trecho)], [(w, False) for w in depois]]
    linhas = []
    for b in blocos:
        if b:
            linhas += _linhas(b)
    LH, TOPO_, LARG = 46, 110, 1180
    alt = max(980, TOPO_ * 2 + LH * len(linhas))
    txt, ys, k = "", [], 0
    for i, ln in enumerate(linhas):
        y = TOPO_ + i * LH
        marc = [w for w, m in ln if m]
        if marc:
            a = next(j for j, (_, m) in enumerate(ln) if m)
            pre = sum(len(w) + 1 for w, _ in ln[:a])
            tam = len(" ".join(marc))
            txt += (f"<div class='g10' data-k='{k}' style='position:absolute;left:{86 + pre * 18 - 6}px;top:{y + 3}px;height:{LH - 8}px;"
                    f"width:{tam * 18 + 12}px;background:{AMBAR};opacity:.82;transform-origin:left;transform:scaleX(0)'></div>")
            ys.append(y)
            k += 1
        txt += (f"<div style='position:absolute;left:86px;top:{y}px;white-space:pre;font:bold 30px/{LH}px \"Courier New\",monospace;"
                f"color:#1A160F'>{_e(' '.join(w for w, _ in ln))}</div>")
    cy = (ys[0] + ys[-1] + LH) / 2 if ys else alt / 2
    d = _dur()
    lang = (P.LOC or "en")[:2]
    folha = (f"<div id='pg10' style='position:absolute;left:0;top:0;width:{LARG}px;height:{alt}px;background:#E5DBC1;transform-origin:0 0;"
             f"box-shadow:0 30px 90px rgba(0,0,0,.8)'>{txt}</div>")
    js = ("<script>(window.EXTRA=window.EXTRA||[]).push(function(t){var c=function(v){return Math.max(0,Math.min(1,v))};"
          f"var u=c((t-1.1)/1.1);u=u*u*(3-2*u);var z0=Math.min(1,980/{alt}),z1=1.64+0.06*c((t-2.2)/{max(1.0, d - 2.2):.2f});"
          f"var z=z0+(z1-z0)*u,cy={alt / 2}+({cy}-{alt / 2})*u;"
          f"document.getElementById('pg10').style.transform='translate('+({W / 2}-{LARG / 2}*z)+'px,'+({H / 2}-cy*z)+'px) scale('+z+')';"
          f"var n={max(1, k)},passo=Math.min(0.75,{max(1.0, d - 2.6):.2f}/n);"
          "document.querySelectorAll('.g10').forEach(function(e){e.style.transform='scaleX('+c((t-1.9-e.dataset.k*passo)/passo)+')'})});</script>")
    rot = (f"<div style='position:absolute;left:44px;bottom:34px;{SERIF};font-size:25px;color:{CREME};background:rgba(0,0,0,.62);"
           f"padding:6px 14px;z-index:30'>{TRANSCR.get(lang, TRANSCR['en'])}</div>")
    return page(f"<div style='position:absolute;inset:0;background:{FUNDO}'></div>{folha}{rot}{js}", exit=False)


def _some(corpo, d):
    """A card that comes out of black and goes back into it."""
    js = ("<script>(window.EXTRA=window.EXTRA||[]).push(function(t){var c=function(v){return Math.max(0,Math.min(1,v))};"
          f"document.getElementById('cd10').style.opacity=Math.min(c(t/0.6),c(({d:.2f}-t)/0.45));"
          "document.querySelectorAll('.e10').forEach(function(e){e.style.opacity=c((t-e.dataset.t)/0.5)})});</script>")
    return page(f"<div style='position:absolute;inset:0;background:#050403'></div><div id='cd10' style='position:absolute;inset:0'>{corpo}</div>{js}",
                exit=False)


@piece("K92", "Cartão de capítulo")
def k92(c):
    c = cfg(c, kicker="CHAPTER TWO", titulo="George Murray")
    s = 84 if len(c["titulo"]) <= 28 else 62
    corpo = ("<div style='position:absolute;inset:0;background:radial-gradient(circle at 50% 50%,#1C1915 0%,#0B0A08 45%,#000 75%)'></div>"
             "<div style='position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;"
             f"text-align:center;padding:0 200px'><div class='e10' data-t='0.25' style='{SERIF};font-size:30px;letter-spacing:.34em;"
             f"color:#8D877A'>{_e(str(c.get('kicker') or '').upper())}</div><div class='e10' data-t='0.6' style='{SERIF};font-weight:700;"
             f"font-size:{s}px;color:{CREME};margin-top:26px'>{_e(c['titulo'])}</div></div>")
    return _some(corpo, _dur())


@piece("K93", "Cartão de data e fato")
def k93(c):
    c = cfg(c, data="1951", linha="Some regular farm and ranch hands", ambar="begin earning Social Security")
    corpo = (f"<div style='position:absolute;inset:0;background:{FUNDO}'></div><div style='position:absolute;inset:0;display:flex;"
             "flex-direction:column;align-items:center;justify-content:center;text-align:center;padding:0 180px;gap:30px'>"
             f"<div class='e10' data-t='0.2' style='{SERIF};font-weight:700;font-size:{96 if len(c['data']) <= 24 else 68}px;color:{CREME}'>"
             f"{_e(c['data'])}</div><div class='e10' data-t='0.8' style='{SERIF};font-size:48px;color:{CREME}'>{_e(c.get('linha'))}</div>"
             f"<div class='e10' data-t='1.6' style='{SERIF};font-size:48px;color:{AMBAR}'>{_e(c.get('ambar'))}</div></div>")
    return _some(corpo, _dur())


def _dentro(x, y, anel):
    dentro, j = False, len(anel) - 1
    for i in range(len(anel)):
        xi, yi = anel[i]
        xj, yj = anel[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-9) + xi:
            dentro = not dentro
        j = i
    return dentro


@piece("K94", "Mapa antigo com rota")
def k94(c):
    c = cfg(c, lugares=[[-106.6, 45.3, "Birney"], [-94.6, 47.0, "The pine country"]], rota="sim")
    pts = []
    for r in c.get("lugares") or []:
        try:
            pts.append((float(r[0]), float(r[1]), str(r[2])))
        except (TypeError, ValueError, IndexError):
            continue
    pts = pts[:3] or [(-98.0, 39.0, "")]
    import math

    import vitrine_mapa as VM
    lons, lats = [p[0] for p in pts], [p[1] for p in pts]
    lon0, lat0 = (min(lons) + max(lons)) / 2, (min(lats) + max(lats)) / 2
    k = math.cos(math.radians(lat0))
    vao = max((max(lons) - min(lons)) * k * 1.7, (max(lats) - min(lats)) * 2.4 * 16 / 9, 22.0)
    esc = W / vao
    xy = lambda lon, lat: (W / 2 + (lon - lon0) * k * esc, H / 2 - (lat - lat0) * esc)    # noqa: E731
    caminhos, nomes = "", ""
    for cid, pais in VM._topo().items():
        meu, d = False, ""
        for anel in pais["rings"]:
            if max(p[0] for p in anel) - min(p[0] for p in anel) > 180:
                continue
            q = [xy(*p) for p in anel]
            if max(x for x, _ in q) < -200 or min(x for x, _ in q) > W + 200 or max(y for _, y in q) < -200 or min(y for _, y in q) > H + 200:
                continue
            meu = meu or any(_dentro(p[0], p[1], anel) for p in pts)
            d += "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in q) + "Z"
        if d:
            caminhos += f"<path d='{d}' fill='{'#C8B594' if meu else '#8B806C'}' stroke='#4C4437' stroke-width='1.6'/>"
    marcas = ""
    for i, (lon, lat, nome) in enumerate(pts):
        x, y = xy(lon, lat)
        abaixo = any(abs(x - a) < 260 and 0 < y - b < 120 or abs(x - a) < 260 and y == b for a, b in [xy(p[0], p[1]) for j, p in enumerate(pts) if j != i])
        marcas += f"<circle class='e10' data-t='{.5 + i * .7:.2f}' cx='{x:.0f}' cy='{y:.0f}' r='7' fill='#2A2218'/>"
        nomes += (f"<text class='e10' data-t='{.6 + i * .7:.2f}' x='{x:.0f}' y='{y + (52 if abaixo else -20):.0f}' text-anchor='middle' font-family='Georgia' "
                  f"font-weight='700' font-size='40' fill='#1E1810' stroke='#E3D7BC' stroke-width='6' paint-order='stroke'>{_e(nome)}</text>")
    rota = ""
    if str(c.get("rota") or "").lower() in ("sim", "true", "1", "yes") and len(pts) > 1:
        q = [xy(p[0], p[1]) for p in pts]
        d = "M" + "L".join(f"{x:.0f} {y:.0f}" for x, y in q)
        rota = (f"<mask id='m10'><path id='r10' d='{d}' fill='none' stroke='#fff' stroke-width='14' pathLength='100' stroke-dasharray='100 100' "
                f"stroke-dashoffset='100'/></mask><path d='{d}' fill='none' stroke='#8E2F22' stroke-width='5' stroke-dasharray='12 10' mask='url(#m10)'/>")
    d = _dur()
    js = ("<script>(window.EXTRA=window.EXTRA||[]).push(function(t){var c=function(v){return Math.max(0,Math.min(1,v))};"
          f"document.getElementById('mp10').style.transform='scale('+(1+0.09*c(t/{d:.2f}))+')';"
          "var r=document.getElementById('r10');if(r)r.setAttribute('stroke-dashoffset',100*(1-c((t-1)/2.2)));"
          "document.querySelectorAll('.e10').forEach(function(e){e.style.opacity=c((t-e.dataset.t)/0.4)})});</script>")
    svg = (f"<svg id='mp10' width='{W}' height='{H}' viewBox='0 0 {W} {H}' style='position:absolute;inset:0;background:#4A4236'>"
           f"{caminhos}{rota}{marcas}{nomes}</svg>")
    return page(svg + js, exit=False)


# ── after the plan: the lines around each transcription, and where the light goes on the photos ────────────────────
def prepara(blocos, textos, img_dir, work, log=lambda *_: None, maximo=14):
    """No AI for the page text (the neighbouring narration). One vision look per chosen photo for the spotlight; kept in
    foco.json so Continue never asks again. Any failure = no spotlight on that photo."""
    for i, b in enumerate(blocos):
        if b.get("k") == "p" and b.get("p") == "K91" and isinstance(b.get("c"), dict):
            b["c"]["antes"] = " ".join(textos[max(0, i - 2):i])
            b["c"]["depois"] = " ".join(textos[i + 1:i + 4])
    alvos = []
    for i, b in enumerate(blocos):
        if b.get("k") != "cena":
            continue
        for it in (b.get("seq") or [b]):
            it.pop("foco", None)
            if it.get("img") and not it.get("clip") and str(it["img"]).startswith(("r_", "q_", "c_")):
                alvos.append((i, it))
                break
    passo = max(1, len(alvos) // maximo)
    arq = Path(work) / "foco.json"
    try:
        guardado = json.loads(arq.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        guardado = {}
    import llm
    feitos = 0
    for i, it in alvos[::passo][:maximo]:
        chave = f"{i}:{it['img']}"
        if chave not in guardado:
            foto = Path(img_dir) / f"{it['img']}.png"
            if not foto.exists():
                continue
            pedido = (f"This old photo is on screen while the narrator says: \"{textos[i]}\". Pick up to 3 things VISIBLE in the photo "
                      "that the narrator mentions (or clearly refers to), in the order said. Answer ONE JSON object: {\"itens\": "
                      "[{\"palavra\": \"<the single word of the narration, exactly as written>\", \"x\": <centre 0-1 from left>, "
                      "\"y\": <centre 0-1 from top>, \"r\": <radius as a fraction of the photo width, 0.07-0.22>}]}. If nothing "
                      "said is clearly visible, answer {\"itens\": []}. Never guess.")
            try:
                obj = llm.acha_json(llm.ask_vision([str(foto)], pedido, effort="low", timeout=120, tag="seguranca_foco"), dict)
            except Exception as e:                        # noqa: BLE001 - the light is a bonus, never stops the video
                log(f"  foco: foto {it['img']} sem resposta ({str(e)[:80]})")
                continue
            guardado[chave] = [x for x in ((obj or {}).get("itens") or []) if isinstance(x, dict)
                               and all(isinstance(x.get(k), (int, float)) and 0 <= x[k] <= 1 for k in ("x", "y"))][:3]
        if guardado.get(chave):
            it["foco"] = guardado[chave]
            feitos += 1
    arq.write_text(json.dumps(guardado, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"  visual Arquivo Antigo: luz em {feitos} foto(s)")
    return blocos
