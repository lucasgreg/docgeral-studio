# DOC GERAL, round 7 (Mac, 14/nov): the INVESTIGATIVE pack, reverse-engineered from a reference documentary the user sent
# ("El Mayo Zambada"): graphite + red, cream paper labels in typewriter, halftone portraits, stamps, an evidence board with
# red string, a highlighted document, a confidential folder, a real satellite map with a route, a chapter title, and the
# RECONSTRUCTION - flat 2D illustration (never 3D) the director composes from an icon set.
#   K70 dotted giant number · K71 wanted file · K72 evidence board · K73 highlighted document · K74 confidential folder
#   K75 satellite map with route · K76 chapter title · K77 2D reconstruction
import hashlib
import json
import math
import re

import base
import doc_pecas as P
from doc_pecas import A, W, H, cfg, fit, page, photo_full, pic, piece, rgba, url  # noqa: F401

PAPEL, TINTA, VERM = "#EFE8D6", "#1B1A17", "#C8322A"
FONTES = "font-family:Doc"                            # Courier Prime: the typewriter of the labels


def _acc():
    return P.AMBAR


def etiqueta(kicker, nome, linha="", x=0, y=0, rot=-2, t0=.6, w=None, size=64):
    """A cream paper label: a tiny typewriter kicker, the name big in condensed capitals, a typewriter line under it."""
    nm = str(nome).upper()
    s = fit(nm, (w or 620) - 60, size, "Cond")
    return (f"<div {A('card', t0, .55)} style='position:absolute;left:{x}px;top:{y}px;{f'width:{w}px;' if w else ''}background:{PAPEL};"
            f"padding:14px 26px 16px;transform:rotate({rot}deg);box-shadow:0 18px 40px -14px rgba(0,0,0,.85);z-index:20'>"
            f"<div style='{FONTES};font-size:18px;letter-spacing:.18em;color:{VERM}'>{str(kicker).upper()}</div>"
            f"<div style='font-family:Cond;font-size:{s}px;line-height:1;color:{TINTA};margin-top:2px'>{nm}</div>"
            + (f"<div style='{FONTES};font-size:19px;color:#4A463E;margin-top:6px'>{linha}</div>" if linha else "") + "</div>")


def carimbo(texto, x, y, t0=1.2, size=46, rot=-7, cor=VERM):
    return (f"<div {A('stampx', t0, .45)} style='position:absolute;left:{x}px;top:{y}px;border:5px solid {cor};color:{cor};"
            f"font-family:Cond;font-size:{size}px;letter-spacing:.06em;padding:4px 18px 2px;transform:rotate({rot}deg);"
            f"background:rgba(239,232,214,.9);z-index:22;white-space:nowrap'>{str(texto).upper()}</div>")


def meio_tom(nome, w, h, extra=""):
    """A photo in newspaper halftone: black and white, hard contrast, and a dot screen over it."""
    return (f"<div style='position:relative;width:{w}px;height:{h}px;overflow:hidden;background:#ddd;{extra}'>"
            f"<img src='{pic(nome)}' style='position:absolute;inset:0;width:100%;height:100%;object-fit:cover;object-position:50% 25%;"
            f"filter:grayscale(1) contrast(1.55) brightness(1.05)'>"
            f"<div style='position:absolute;inset:0;mix-blend-mode:multiply;opacity:.55;"
            f"background-image:radial-gradient(circle,#000 38%,transparent 42%);background-size:7px 7px'></div></div>")


def fonte_rodape(texto, t0=.4):
    if not texto:
        return ""
    return (f"<div {A('fade', t0, .4)} style='position:absolute;left:64px;bottom:46px;{FONTES};font-size:17px;color:rgba(239,232,214,.8);"
            f"z-index:25;text-shadow:0 2px 8px #000'><span style='color:{_acc()};letter-spacing:.2em'>{rotulo_fonte()}</span><br>{texto}</div>")


# Mac (14/nov): every fixed word of the pack in the narration's language (the director writes the rest in it)
TXT = {
    "fonte": {"pt": "FONTE", "en": "SOURCE", "es": "FUENTE", "fr": "SOURCE", "de": "QUELLE", "it": "FONTE", "nl": "BRON",
              "pl": "ŹRÓDŁO", "cs": "ZDROJ", "ro": "SURSA", "ru": "ИСТОЧНИК", "tr": "KAYNAK", "ja": "出典", "ko": "출처"},
    "linha_reta": {"pt": "em linha reta", "en": "in a straight line", "es": "en línea recta", "fr": "à vol d'oiseau",
                   "de": "Luftlinie", "it": "in linea d'aria", "nl": "hemelsbreed", "pl": "w linii prostej", "cs": "vzdušnou čarou",
                   "ro": "în linie dreaptă", "ru": "по прямой", "tr": "kuş uçuşu", "ja": "直線距離", "ko": "직선 거리"},
    "reconstrucao": {"pt": "RECONSTRUÇÃO", "en": "RECONSTRUCTION", "es": "RECONSTRUCCIÓN", "fr": "RECONSTITUTION",
                     "de": "REKONSTRUKTION", "it": "RICOSTRUZIONE", "nl": "RECONSTRUCTIE", "pl": "REKONSTRUKCJA",
                     "cs": "REKONSTRUKCE", "ro": "RECONSTITUIRE", "ru": "РЕКОНСТРУКЦИЯ", "tr": "CANLANDIRMA", "ja": "再現", "ko": "재구성"},
    "confidencial": {"pt": "CONFIDENCIAL", "en": "CONFIDENTIAL", "es": "CONFIDENCIAL", "fr": "CONFIDENTIEL", "de": "VERTRAULICH",
                     "it": "RISERVATO", "nl": "VERTROUWELIJK", "pl": "POUFNE", "cs": "DŮVĚRNÉ", "ro": "CONFIDENȚIAL",
                     "ru": "СЕКРЕТНО", "tr": "GİZLİ", "ja": "機密", "ko": "기밀"},
    "procurado": {"pt": "PROCURADO", "en": "WANTED", "es": "SE BUSCA", "fr": "RECHERCHÉ", "de": "GESUCHT", "it": "RICERCATO",
                  "nl": "GEZOCHT", "pl": "POSZUKIWANY", "cs": "HLEDANÝ", "ro": "CĂUTAT", "ru": "РОЗЫСК", "tr": "ARANIYOR",
                  "ja": "指名手配", "ko": "수배"},
    "vulgo": {"pt": "VULGO", "en": "ALIAS", "es": "ALIAS", "fr": "ALIAS", "de": "ALIAS", "it": "ALIAS", "nl": "ALIAS",
              "pl": "PSEUDONIM", "cs": "PŘEZDÍVKA", "ro": "ZIS ȘI", "ru": "КЛИЧКА", "tr": "LAKAP", "ja": "通称", "ko": "별칭"},
    "ia": {"pt": "Ilustração gerada por IA", "en": "AI-generated illustration", "es": "Ilustración generada por IA",
           "fr": "Illustration générée par IA", "de": "KI-generierte Illustration", "it": "Illustrazione generata con IA",
           "nl": "Door AI gemaakte illustratie", "pl": "Ilustracja wygenerowana przez AI", "cs": "Ilustrace vytvořená AI",
           "ro": "Ilustrație generată de IA", "ru": "Иллюстрация, созданная ИИ", "tr": "Yapay zekâ ile üretilmiş görsel",
           "ja": "AI生成イラスト", "ko": "AI 생성 일러스트"},
    "arquivo": {"pt": "Arquivo público", "en": "Public archive", "es": "Archivo público", "fr": "Archives publiques",
                "de": "Öffentliches Archiv", "it": "Archivio pubblico", "nl": "Openbaar archief", "pl": "Archiwum publiczne",
                "cs": "Veřejný archiv", "ro": "Arhivă publică", "ru": "Открытый архив", "tr": "Kamu arşivi", "ja": "公開アーカイブ",
                "ko": "공개 기록"},
}
SEP_MILHAR = {"en": ",", "ja": ",", "ko": ",", "zh": ",", "fr": "\u202f", "pl": "\u202f", "cs": "\u202f", "ru": "\u202f", "sv": "\u202f"}


def lingua():
    import os
    return (os.environ.get("CADERNO_LANG") or "en")[:2].lower()


def tr(chave):
    """A fixed word of the pack in the narration's language (English when the language is not in the table)."""
    t = TXT[chave]
    return t.get(lingua(), t["en"])


def fmt_int(n):
    """A whole number written the way the narration's country writes it (784, 1.234 / 1,234 / 1 234)."""
    return f"{int(round(n)):,}".replace(",", SEP_MILHAR.get(lingua(), "."))


def rotulo_fonte():
    return tr("fonte")


# ── K70 · the dotted giant number ─────────────────────────────────────────────────────────────────────────────
@piece("K70", "Número pontilhado gigante")
def k70(c):
    """A giant figure printed in glowing dots on black (a dot-matrix screen), counting; a small typewriter caption."""
    c = cfg(c, value="$14,870,000", sub="U.S. reward for his capture · 2021")
    from doc_pecas4 import _num
    val = str(c["value"])
    s = fit(val, 1600, 330, "Cond", floor=140)
    n = _num(val)
    conta = A("count", .2, 2.2, to=n[1], pre=n[0] or None, suf=n[2] or None) if n and n[1] >= 10 else A("pop2", .2, .5)
    dots = "radial-gradient(circle,#000 52%,transparent 58%)"
    body = ("<div style='position:absolute;inset:0;background:#050607'></div>"
            f"<div style='position:absolute;left:0;width:{W}px;top:{470 - s * .55:.0f}px;text-align:center'>"
            f"<span {conta} style='display:inline-block;font-family:Cond;font-size:{s}px;line-height:1;color:#9FE6B0;"
            f"-webkit-mask-image:{dots};-webkit-mask-size:9px 9px;mask-image:{dots};mask-size:9px 9px;"
            f"text-shadow:0 0 18px rgba(130,230,160,.55)'>{val}</span></div>"
            + (f"<div {A('fade', 1.4, .6)} style='position:absolute;left:0;width:{W}px;top:{500 + s * .5:.0f}px;text-align:center;{FONTES};"
               f"font-size:28px;color:rgba(230,240,232,.75)'>{c['sub']}</div>" if c.get("sub") else ""))
    return page(body, exit=False)


# ── K71 · the wanted file ─────────────────────────────────────────────────────────────────────────────────────
@piece("K71", "Ficha de procurado")
def k71(c):
    """A halftone portrait pinned on a red wall of the repeated word, a paper label with the alias and the name, a stamp,
    and an optional count (e.g. '11 days in a cell')."""
    c = cfg(c, img="doc_giza", palavra=tr("procurado"), kicker=tr("vulgo"), nome="EL MAYO", linha="Ismael Zambada García · DEA wanted poster",
            carimbo="NEVER CAUGHT", numero="", rotulo_numero="")
    ac = _acc()
    pal = str(c.get("palavra") or tr("procurado")).upper()
    parede = "".join(f"<div style='white-space:nowrap;font-family:Cond;font-size:150px;line-height:.92;color:rgba(0,0,0,.18);"
                     f"margin-left:{-(k % 2) * 160}px'>{(pal + ' ') * 8}</div>" for k in range(9))
    body = (f"<div style='position:absolute;inset:0;background:{ac}'></div>"
            f"<div style='position:absolute;inset:-60px;overflow:hidden;transform:rotate(-4deg)'>{parede}</div>"
            "<div style='position:absolute;inset:0;background:radial-gradient(ellipse at 40% 45%,rgba(0,0,0,0) 30%,rgba(0,0,0,.55) 100%)'></div>"
            f"<div {A('cardup', .1, .8)} style='position:absolute;left:150px;top:110px;padding:18px 18px 22px;background:#F4F0E6;"
            f"transform:rotate(-3deg);box-shadow:0 40px 80px -25px rgba(0,0,0,.9);z-index:10'>"
            + meio_tom(c["img"], 560, 700)
            + f"<div style='position:absolute;left:-14px;top:30px;background:{VERM};color:#fff;font-family:Cond;font-size:34px;"
              f"padding:2px 16px;transform:rotate(-38deg) translate(-30px,0)'>{pal}</div></div>"
            + etiqueta(c.get("kicker") or "", c["nome"], c.get("linha") or "", x=700, y=640, t0=.7, w=640))
    if c.get("carimbo"):
        body += carimbo(c["carimbo"], 1240, 140, t0=1.3)
    if c.get("numero"):
        from doc_pecas4 import valor
        body += (f"<div style='position:absolute;left:760px;top:330px;z-index:15'>{valor(str(c['numero']), 200, 1.6, '#F4F0E6')}"
                 f"<div {A('fade', 2.0)} style='{FONTES};font-size:30px;color:#F4F0E6'>{c.get('rotulo_numero') or ''}</div></div>")
    return page(body, exit=False)


# ── K72 · the evidence board ──────────────────────────────────────────────────────────────────────────────────
@piece("K72", "Quadro de evidências")
def k72(c):
    """2-4 instant photos pinned on a dark board, red string drawn from one to the next, a name label on the last."""
    c = cfg(c, fotos=[["doc_giza", "JOAQUÍN GUZMÁN LÓPEZ"], ["doc_giza", "JOAQUÍN 'EL CHAPO' GUZMÁN"], ["doc_giza", "ISMAEL 'EL MAYO' ZAMBADA"]],
            kicker="ALIAS", nome="EL MAYO", linha="DEA wanted poster")
    fotos = [(str(a), str(b)) for a, b in (c.get("fotos") or [])[:4]]
    n = max(1, len(fotos))
    pos = [(260 + k * (1300 / max(1, n - 1) if n > 1 else 0), 200 + (90 if k % 2 else 0)) for k in range(n)]
    rot = [-6, 5, -3, 6]
    body = ("<div style='position:absolute;inset:0;background:radial-gradient(ellipse at 50% 45%,#2C2B29 0%,#161514 75%)'></div>"
            "<div style='position:absolute;inset:0;opacity:.18;background-image:radial-gradient(rgba(255,255,255,.4) 1px,transparent 1px);"
            "background-size:5px 5px'></div>")
    linhas = ""
    for k in range(n - 1):
        (x0, y0), (x1, y1) = pos[k], pos[k + 1]
        linhas += (f"<path {A('draw', round(.9 + k * .7, 2), .7)} d='M{x0 + 20:.0f} {y0 + 30:.0f} Q{(x0 + x1) / 2 + 20:.0f} "
                   f"{min(y0, y1) + 120:.0f} {x1 + 20:.0f} {y1 + 30:.0f}' fill='none' stroke='{VERM}' stroke-width='5'/>")
    body += f"<svg width='{W}' height='{H}' style='position:absolute;left:0;top:0;z-index:12'>{linhas}</svg>"
    for k, ((img, leg), (x, y)) in enumerate(zip(fotos, pos)):
        body += (f"<div {A('card', round(.2 + k * .55, 2), .55)} style='position:absolute;left:{x - 170:.0f}px;top:{y:.0f}px;width:380px;"
                 f"background:#F2EFE7;padding:16px 16px 54px;transform:rotate({rot[k % 4]}deg);box-shadow:0 30px 60px -20px #000;z-index:10'>"
                 + meio_tom(img, 348, 300)
                 + f"<div style='position:absolute;left:0;right:0;bottom:12px;text-align:center;{FONTES};font-size:19px;color:#2B2925'>{leg}</div>"
                 f"<div style='position:absolute;left:180px;top:6px;width:20px;height:20px;border-radius:50%;background:{VERM};"
                 f"box-shadow:0 3px 6px rgba(0,0,0,.6)'></div></div>")
    if c.get("nome"):
        body += etiqueta(c.get("kicker") or "", c["nome"], c.get("linha") or "", x=120, y=800, t0=round(.9 + n * .6, 2), w=560)
    return page(body, exit=False)


# ── K73 · the highlighted document ────────────────────────────────────────────────────────────────────────────
@piece("K73", "Documento com frase grifada")
def k73(c):
    """An official statement on paper; the camera drifts over it and the key sentence gets highlighted."""
    c = cfg(c, orgao="Office of Public Affairs", titulo="Justice Department statement",
            texto="The Justice Department has taken into custody two alleged leaders of the Sinaloa Cartel, one of the most violent "
                  "drug trafficking organizations in the world. Ismael Zambada Garcia, or El Mayo, cofounder of the Cartel, was "
                  "arrested today in El Paso, Texas. They are facing multiple charges in the United States.",
            grifo="Ismael Zambada Garcia, or El Mayo, cofounder of the Cartel, was arrested today", fonte="U.S. Department of Justice")
    txt, gr = str(c["texto"]), str(c.get("grifo") or "")
    i = txt.find(gr) if gr else -1
    if i >= 0:
        corpo = (txt[:i] + "<b id='grifo' style='color:#000;padding:0 4px;-webkit-box-decoration-break:clone;box-decoration-break:clone;"
                 "background:linear-gradient(#FFFFFF,#FFFFFF) no-repeat 0 0 / 0% 100%'>" + gr + "</b>" + txt[i + len(gr):]
                 + "<script>(window.EXTRA=window.EXTRA||[]).push(function(t){var g=document.getElementById('grifo');if(!g)return;"
                 "var u=Math.max(0,Math.min(1,(t-1.0)/1.1));g.style.backgroundSize=(u*100).toFixed(1)+'% 100%'});</script>")
    else:
        corpo = txt
    body = ("<div style='position:absolute;inset:0;background:#3A3A38'></div>"
            "<div class='kb' data-z='1.12' data-px='-40' data-py='-30' style='position:absolute;left:180px;top:40px;width:1560px;height:1200px;"
            "background:#BDBBB6;box-shadow:0 30px 80px #000;padding:70px 90px'>"
            f"<div style='font-family:Sans;font-size:26px;color:#666;border-bottom:2px solid #bbb;padding-bottom:12px'>{c.get('orgao') or ''}</div>"
            f"<div style='font-family:Ser;font-size:52px;color:#222;margin:26px 0 22px'>{c.get('titulo') or ''}</div>"
            f"<div style='font-family:Ser;font-size:40px;line-height:1.55;color:#4A4A48;isolation:isolate'>{corpo}</div></div>"
            "<div style='position:absolute;inset:0;background:radial-gradient(ellipse at 50% 50%,rgba(0,0,0,0) 45%,rgba(0,0,0,.6) 100%)'></div>"
            + fonte_rodape(c.get("fonte") or ""))
    return page(body, exit=False)


# ── K74 · the confidential folder ─────────────────────────────────────────────────────────────────────────────
ICONES = {   # flat silhouettes, viewBox 0 0 200 100 (side views) - white fill unless stroked
    "aviao": "M6 50 L22 50 L14 30 L26 30 L42 50 L84 50 L70 22 L88 22 L114 50 L168 50 C184 50 196 54 198 58 C196 62 184 66 168 66 "
             "L114 66 L88 90 L70 90 L84 66 L42 66 L26 76 L16 76 L22 66 L6 64 Z",
    "jato": "M10 54 L34 54 L28 26 L44 26 L60 54 L150 54 C176 54 192 58 196 62 C190 66 172 68 150 68 L40 68 L14 66 Z",
    "carro": "M14 66 L20 50 L50 46 L66 32 L126 32 L148 46 L182 50 L188 66 Z M60 70 m-12 0 a12 12 0 1 0 24 0 a12 12 0 1 0 -24 0 "
             "M150 70 m-12 0 a12 12 0 1 0 24 0 a12 12 0 1 0 -24 0",
    "van": "M10 70 L10 34 L120 30 L150 34 L176 50 L190 54 L190 70 Z M50 74 m-12 0 a12 12 0 1 0 24 0 a12 12 0 1 0 -24 0 "
           "M156 74 m-12 0 a12 12 0 1 0 24 0 a12 12 0 1 0 -24 0",
    "caminhao": "M6 70 L6 22 L126 22 L126 70 Z M130 70 L130 38 L166 38 L190 54 L194 70 Z M40 76 m-11 0 a11 11 0 1 0 22 0 "
                "a11 11 0 1 0 -22 0 M164 76 m-11 0 a11 11 0 1 0 22 0 a11 11 0 1 0 -22 0",
    "pessoa": "M100 8 a12 12 0 1 0 0.1 0 Z M84 26 L116 26 L122 60 L112 60 L110 94 L102 94 L100 64 L98 94 L90 94 L88 60 L78 60 Z",
    "predio": "M40 96 L40 10 L120 10 L120 96 Z M130 96 L130 40 L170 40 L170 96 Z",
    "hangar": "M10 96 L10 50 C10 20 190 20 190 50 L190 96 Z",
    "barco": "M6 60 L194 60 L176 84 L22 84 Z M60 60 L60 34 L120 34 L130 60 Z M90 34 L90 14 L96 14 L96 34 Z",
    "helicoptero": "M40 50 C40 34 70 30 100 34 L130 40 L190 44 L190 50 L130 52 C120 64 70 68 50 62 Z M60 26 L150 26 L150 30 L60 30 Z "
                   "M100 26 L100 34 M54 72 L120 72",
    "dinheiro": "M10 24 L190 24 L190 80 L10 80 Z",
    "casa": "M20 96 L20 50 L100 10 L180 50 L180 96 Z",
    "pergunta": "M80 30 C80 14 120 14 120 32 C120 46 100 46 100 62 L100 70 M100 80 L100 88",
    "soldado": "M100 4 C88 4 86 12 86 18 L114 18 C114 12 112 4 100 4 Z M100 20 a9 9 0 1 0 0.1 0 Z M84 32 L116 32 L120 62 L112 62 "
               "L110 96 L102 96 L100 66 L98 96 L90 96 L88 62 L80 62 Z M116 38 L140 30 L142 34 L118 44 Z",
    "tanque": "M10 78 C10 70 16 66 24 66 L176 66 C184 66 190 70 190 78 C190 86 184 90 176 90 L24 90 C16 90 10 86 10 78 Z M30 66 L40 46 "
              "L150 46 L162 66 Z M70 46 L76 28 L124 28 L130 46 Z M124 34 L196 30 L196 36 L124 40 Z",
    "trem": "M8 80 L8 30 L60 30 L60 16 L76 16 L76 30 L150 30 L150 50 L188 54 L196 80 Z M40 86 m-10 0 a10 10 0 1 0 20 0 a10 10 0 1 0 -20 0 "
            "M100 86 m-10 0 a10 10 0 1 0 20 0 a10 10 0 1 0 -20 0 M160 86 m-10 0 a10 10 0 1 0 20 0 a10 10 0 1 0 -20 0",
    "moto": "M44 80 m-18 0 a18 18 0 1 0 36 0 a18 18 0 1 0 -36 0 M156 80 m-18 0 a18 18 0 1 0 36 0 a18 18 0 1 0 -36 0 M60 74 L90 50 "
            "L130 50 L150 72 L120 72 L104 62 L80 74 Z M110 48 L120 30 L132 30",
    "cavalo": "M30 50 C30 36 50 32 80 34 L130 34 L150 18 L168 14 L178 26 L166 34 L160 52 L156 62 L152 96 L144 96 L144 66 L80 66 "
              "L76 96 L68 96 L66 64 L52 60 L46 96 L38 96 L38 60 C30 58 28 54 30 50 Z",
    "arvore": "M92 96 L92 60 L108 60 L108 96 Z M100 4 L140 52 L120 52 L150 74 L50 74 L80 52 L60 52 Z",
    "montanha": "M0 96 L60 20 L90 56 L120 12 L200 96 Z",
    "muro": "M0 96 L0 40 L200 40 L200 96 Z M0 40 L0 22 L200 22 L200 40",
    "torre": "M70 96 L82 40 M130 96 L118 40 M82 40 L118 40 L118 18 L82 18 Z M76 18 L124 18 L100 4 Z M76 70 L124 70",
    "banco": "M10 96 L10 86 L190 86 L190 96 Z M20 86 L20 40 L36 40 L36 86 Z M64 86 L64 40 L80 40 L80 86 Z M120 86 L120 40 L136 40 "
             "L136 86 Z M164 86 L164 40 L180 40 L180 86 Z M6 40 L100 6 L194 40 Z",
    "cela": "M20 96 L20 8 L180 8 L180 96 M50 8 L50 96 M80 8 L80 96 M110 8 L110 96 M140 8 L140 96 M20 52 L180 52",
    "pistola": "M20 30 L150 30 L150 50 L80 50 L72 84 L46 84 L54 50 L20 50 Z M150 34 L178 34 L178 42 L150 42 Z",
    "fuzil": "M4 44 L60 38 L170 38 L196 34 L196 42 L170 46 L120 48 L110 70 L96 70 L100 50 L60 52 L20 64 L4 60 Z",
    "celular": "M70 4 L130 4 C136 4 138 8 138 12 L138 92 C138 96 134 98 130 98 L70 98 C64 98 62 94 62 90 L62 12 C62 8 64 4 70 4 Z",
    "computador": "M30 10 L170 10 L170 74 L30 74 Z M86 74 L80 92 L120 92 L114 74 Z",
    "bomba": "M90 96 a40 40 0 1 1 0.1 0 Z M110 26 C120 10 140 8 150 16",
    "fogo": "M100 4 C130 34 150 50 150 72 C150 88 128 98 100 98 C72 98 50 88 50 72 C50 56 66 44 76 30 C80 46 88 52 96 52 C90 36 92 18 100 4 Z",
    "explosao": "M100 2 L114 36 L150 18 L136 52 L190 50 L144 70 L176 96 L126 82 L110 98 L96 80 L60 96 L70 70 L14 72 L58 52 L30 22 L80 36 Z",
    "navio": "M2 66 L198 66 L180 90 L20 90 Z M30 66 L30 50 L120 50 L120 66 Z M44 50 L44 36 L96 36 L96 50 Z M60 36 L60 22 L72 22 L72 36 Z "
             "M130 66 L130 56 L170 56 L170 66 Z",
    "submarino": "M10 60 C10 46 40 42 100 42 C160 42 192 48 192 60 C192 72 160 78 100 78 C40 78 10 74 10 60 Z M80 42 L86 24 L118 24 "
                 "L122 42 Z M100 24 L100 12 L112 12",
    "foguete": "M100 2 C120 20 126 44 126 70 L74 70 C74 44 80 20 100 2 Z M74 70 L56 92 L76 84 Z M126 70 L144 92 L124 84 Z M86 70 L100 96 L114 70 Z",
    "mala": "M20 34 L180 34 L180 92 L20 92 Z M76 34 L76 20 L124 20 L124 34",
    "chave": "M40 50 a26 26 0 1 1 0.1 0 Z M64 46 L180 46 L180 56 L166 56 L166 70 L152 70 L152 56 L64 56 Z",
    "seta": "M10 42 L150 42 L150 24 L194 50 L150 76 L150 58 L10 58 Z",
    "cadeira": "M60 6 L76 6 L76 56 L140 56 L140 96 L128 96 L128 70 L76 70 L76 96 L60 96 Z",
    "mesa": "M10 40 L190 40 L190 50 L10 50 Z M24 50 L24 96 L36 96 L36 50 Z M164 50 L164 96 L176 96 L176 50 Z",
    "holofote": "M90 96 L100 50 L110 96 Z M80 50 L120 50 L126 30 L74 30 Z",
    "documento": "M50 6 L130 6 L150 26 L150 96 L50 96 Z",
}


CAIXA_ICONE = {"pessoa": (70, 4, 60, 92), "soldado": (70, 2, 76, 96), "pergunta": (70, 10, 60, 84), "documento": (44, 2, 112, 98),
               "casa": (14, 4, 172, 96), "predio": (34, 4, 142, 96), "dinheiro": (6, 20, 188, 64), "arvore": (46, 2, 108, 96),
               "torre": (66, 2, 68, 96), "celular": (58, 2, 84, 98), "bomba": (46, 6, 110, 92), "fogo": (46, 2, 108, 98),
               "foguete": (50, 0, 100, 98), "cadeira": (56, 4, 90, 94), "holofote": (70, 28, 60, 70), "cela": (16, 6, 168, 92)}


def icone(nome, w=200, cor="#FFFFFF", contorno=False, extra="", alto=None):
    """An icon `w` wide (or `alto` tall), drawn in its own frame so a person is as visible as a plane."""
    d = ICONES.get(nome, ICONES["pergunta"])
    x, y, cw, ch = CAIXA_ICONE.get(nome, (0, 0, 200, 100))
    if alto:
        w = alto * cw / ch
    h = w * ch / cw
    traco = contorno or nome in ("pergunta", "cela", "torre")
    estilo = (f"fill='none' stroke='{cor}' stroke-width='{(3 if contorno else 6) * cw / max(1, w) * 2:.2f}'" if traco else f"fill='{cor}'")
    extra_d = ""
    if nome == "dinheiro" and not contorno:               # a banknote: the oval and the value marks in the paper's colour
        extra_d = f"<ellipse cx='100' cy='52' rx='26' ry='20' fill='none' stroke='rgba(0,0,0,.35)' stroke-width='4'/>"
    return (f"<svg viewBox='{x} {y} {cw} {ch}' width='{w:.0f}' height='{h:.0f}' style='overflow:visible;{extra}'>"
            f"<path d='{d}' {estilo} stroke-linejoin='round' stroke-linecap='round'/>{extra_d}</svg>")


@piece("K74", "Pasta confidencial")
def k74(c):
    """A kraft folder stamped CONFIDENTIAL; 1-4 question cards land on it (an icon and a '?'): what we do not know yet."""
    c = cfg(c, carimbo=tr("confidencial"), cartoes=["aviao", "pessoa"])
    ac = _acc()
    cs = [str(x) for x in (c.get("cartoes") or [])[:4]]
    body = ("<div style='position:absolute;inset:0;background:radial-gradient(ellipse at 50% 45%,#2A2621 0%,#110F0D 80%)'></div>"
            f"<div {A('cardup', .1, .8)} style='position:absolute;left:300px;top:200px;width:1320px;height:760px;z-index:5'>"
            "<div style='position:absolute;left:0;top:0;width:420px;height:80px;background:#C8A06A;border-radius:16px 16px 0 0'></div>"
            "<div style='position:absolute;left:0;top:50px;right:0;bottom:0;background:linear-gradient(180deg,#D6B07A,#C49A63);"
            "border-radius:0 16px 16px 16px;box-shadow:0 40px 90px -30px #000'></div></div>"
            + carimbo(c.get("carimbo") or tr("confidencial"), 1180, 300, t0=.7, size=50, rot=-6))
    for k, ic in enumerate(cs):
        body += (f"<div {A('card', round(1.2 + k * .5, 2), .5)} style='position:absolute;left:{420 + k * 300}px;top:{430 + (k % 2) * 30}px;"
                 f"width:250px;height:330px;background:#F4F1EA;transform:rotate({[-5, 4, -3, 6][k % 4]}deg);box-shadow:0 24px 50px -16px #000;"
                 f"z-index:12;display:flex;flex-direction:column;align-items:center;justify-content:center'>"
                 + icone(ic, 190, "#1E1E1E") +
                 f"<div style='font-family:Cond;font-size:110px;line-height:1;color:{VERM};margin-top:6px'>?</div></div>")
    return page(body, exit=False)


# ── K75 · the satellite map with a route ──────────────────────────────────────────────────────────────────────
def _haversine(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[1], a[0], b[1], b[0]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


@piece("K75", "Mapa de satélite com rota")
def k75(c):
    """Real NASA satellite imagery (public domain) framing two places; paper tags on both, a red route drawn between them
    and the straight-line distance, measured (never guessed). Without internet: the dark world map instead."""
    c = cfg(c, de=[-107.39, 24.80, "CULIACÁN"], para=[-106.69, 31.82, "SANTA TERESA"], fonte="Satellite imagery · NASA EOSDIS GIBS")
    import satelite as SAT
    a, b = list(c["de"])[:3], list(c["para"])[:3]
    lo_c, la_c = (float(a[0]) + float(b[0])) / 2, (float(a[1]) + float(b[1])) / 2
    km = _haversine(a, b)
    z = 3
    for zz in range(3, 11):                                            # the deepest level where both fit with room around
        xa, ya = SAT._pixel(float(a[1]), float(a[0]), zz)
        xb, yb = SAT._pixel(float(b[1]), float(b[0]), zz)
        if abs(xa - xb) < 1300 and abs(ya - yb) < 700:
            z = zz
    cache = base.DADOS / "sat_rota"
    cache.mkdir(parents=True, exist_ok=True)
    f = cache / (hashlib.md5(f"{lo_c:.3f}{la_c:.3f}{z}".encode()).hexdigest()[:12] + ".jpg")
    try:
        if not f.exists():
            SAT._mosaico(la_c, lo_c, z, 2200, 1240).save(f, quality=88)
        fundo = (f"<img class='kb' data-z='1.10' src='{url(f)}' style='position:absolute;left:-140px;top:-80px;width:2200px;height:1240px;"
                 f"filter:saturate(.55) contrast(1.1) brightness(.78)'>")
    except Exception:                                                   # noqa: BLE001 - no internet: a plain dark ground
        fundo = "<div style='position:absolute;inset:0;background:#1A1E22'></div>"
    cx, cy = SAT._pixel(la_c, lo_c, z)

    def xy(p):
        px, py = SAT._pixel(float(p[1]), float(p[0]), z)
        return 960 + (px - cx), 540 + (py - cy)
    (x0, y0), (x1, y1) = xy(a), xy(b)
    ac = _acc()
    rota = (f"<svg width='{W}' height='{H}' style='position:absolute;left:0;top:0;z-index:8'>"
            f"<path {A('draw', 1.0, 1.4)} d='M{x0:.0f} {y0:.0f} L{x1:.0f} {y1:.0f}' stroke='{ac}' stroke-width='5' fill='none'/>"
            f"<circle cx='{x0:.0f}' cy='{y0:.0f}' r='10' fill='{ac}' stroke='#fff' stroke-width='3'/>"
            f"<circle {A('pop2', 2.3, .4)} cx='{x1:.0f}' cy='{y1:.0f}' r='10' fill='{ac}' stroke='#fff' stroke-width='3'/></svg>")
    tag = lambda nome, x, y, t0: (f"<div {A('card', t0, .45)} style='position:absolute;left:{x + 18:.0f}px;top:{y - 58:.0f}px;background:{PAPEL};"   # noqa: E731
                                  f"padding:6px 14px;font-family:Cond;font-size:30px;color:{TINTA};box-shadow:0 10px 24px -8px #000;z-index:12'>{nome}</div>")
    km_txt = fmt_int(km)
    body = (fundo + "<div style='position:absolute;inset:0;background:radial-gradient(ellipse at 50% 50%,rgba(0,0,0,0) 40%,rgba(0,0,0,.6) 100%)'></div>"
            + rota + tag(str(a[2] if len(a) > 2 else "").upper(), x0, y0, .5) + tag(str(b[2] if len(b) > 2 else "").upper(), x1, y1, 2.3)
            + f"<div {A('rise', 2.6)} style='position:absolute;right:110px;top:90px;text-align:right;z-index:14'>"
              f"<div style='font-family:Cond;font-size:120px;line-height:1;color:{ac};text-shadow:0 6px 24px #000'>{km_txt} KM</div>"
              f"<div style='{FONTES};font-size:24px;color:#EEE;text-shadow:0 2px 8px #000'>{tr('linha_reta')}</div></div>"
            + fonte_rodape(c.get("fonte") or ""))
    return page(body, exit=False)


# ── K76 · the chapter title ───────────────────────────────────────────────────────────────────────────────────
@piece("K76", "Título de capítulo")
def k76(c):
    """A chapter opening: one huge red word, two small white words beside the halftone portrait, 'Chapter N' below."""
    c = cfg(c, img="doc_giza", grande="NOBODY", antes="THE MAN", depois="SAW", capitulo="Chapter 2")
    ac = _acc()
    g = str(c["grande"]).upper()
    s = fit(g, 1500, 300, "Cond", floor=140)
    body = ("<div style='position:absolute;inset:0;background:radial-gradient(ellipse at 50% 60%,#262626 0%,#0C0C0C 75%)'></div>"
            f"<div {A('rise', .2, .9)} style='position:absolute;left:0;width:{W}px;top:70px;text-align:center;font-family:Cond;"
            f"font-size:{s}px;line-height:1;color:{ac};text-shadow:0 10px 40px rgba(0,0,0,.7)'>{g}</div>"
            f"<div {A('focus', .6, 1.0)} style='position:absolute;left:{W // 2 - 260}px;top:430px;z-index:5;"
            "-webkit-mask-image:linear-gradient(180deg,#000 70%,transparent 100%)'>" + meio_tom(c["img"], 520, 650) + "</div>"
            f"<div {A('move', .9, .6, dx=-60)} style='position:absolute;left:{W // 2 - 760}px;top:600px;font-family:Cond;font-size:92px;color:#fff'>"
            f"{str(c.get('antes') or '').upper()}</div>"
            f"<div {A('move', 1.1, .6, dx=60)} style='position:absolute;left:{W // 2 + 330}px;top:600px;font-family:Cond;font-size:92px;color:#fff'>"
            f"{str(c.get('depois') or '').upper()}</div>"
            f"<div {A('fade', 1.4, .5)} style='position:absolute;left:{W // 2 - 760}px;top:980px;{FONTES};font-size:24px;color:#AAA'>"
            f"{c.get('capitulo') or ''}</div>")
    return page(body, exit=False)


# ── K77 · the 2D RECONSTRUCTION ───────────────────────────────────────────────────────────────────────────────
CENARIOS = ("pista", "rua", "deserto", "mar", "cidade", "fronteira", "floresta", "montanha", "interior", "prisao", "rio",
            "batalha", "vila", "ceu", "espaco")
CORES_EL = {"branco": "#F2F2F0", "vermelho": VERM, "ciano": "#5FD3E8", "amarelo": "#E8C46A", "preto": "#1A1A1A", "cinza": "#9AA3AD"}


ALIAS_ICONE = {"missil": "foguete", "missile": "foguete", "aeronave": "aviao", "carro_policia": "carro", "policial": "pessoa",
               "homem": "pessoa", "mulher": "pessoa", "barco_salva_vidas": "barco", "bote": "barco", "iceberg": "montanha",
               "predio_alto": "predio", "dinheiro_mala": "mala"}
VEICULOS = {"aviao", "jato", "helicoptero", "carro", "van", "caminhao", "moto", "trem", "tanque", "navio", "barco", "submarino",
            "cavalo", "pessoa", "soldado"}


def _quando(diz):
    """Mac (14/nov): the moment (0-1 of the block) a word is SPOKEN, from the voice's word timings (DarkPlanner's SRT). None
    when the word is not in the block."""
    try:
        import unicodedata
        import doc_pecas as DP
        pl = DP.MODE.get("plan") or {}
        nm = lambda w: re.sub(r"[^a-z0-9]", "", "".join(ch for ch in unicodedata.normalize("NFKD", str(w).lower())
                                                       if not unicodedata.combining(ch)))
        alvo, dur = nm(diz), float(pl.get("dur") or 0)
        for w in pl.get("words") or []:
            if alvo and nm(w[0]) == alvo and dur:
                return max(0.0, min(.95, float(w[1]) / dur))
    except Exception:
        pass
    return None


def limpa_reconstrucao(c):
    """The reconstruction recipe checked: known icons and scenery, positions 0-1, at most 12 elements. -> (recipe, problems)
    Mac (14/nov): it also makes the drawing MAKE SENSE - vehicles face where they go, a missile flies nose first, a plane
    climbs nose up, a ship sinks bow first - and a part tied to a spoken word ("diz") moves exactly when it is said."""
    els = []
    for e in (c.get("elementos") or [])[:12]:
        if isinstance(e, dict) and str(e.get("icone") or "") in ALIAS_ICONE:
            e = dict(e, icone=ALIAS_ICONE[str(e["icone"])])
        if not isinstance(e, dict) or str(e.get("icone") or "") not in ICONES:
            continue
        num = lambda k, d: max(-0.5, min(1.5, float(e.get(k, d)) if isinstance(e.get(k, d), (int, float)) else d))   # noqa: E731
        els.append({"icone": e["icone"], "x0": num("x0", .5), "x1": num("x1", num("x0", .5)), "y": num("y", .7),
                    "y1": num("y1", num("y", .7)), "rot0": max(-180, min(180, float(e.get("rot0") or 0))) if isinstance(e.get("rot0", 0), (int, float)) else 0,
                    "rot1": max(-180, min(180, float(e.get("rot1") or e.get("rot0") or 0))) if isinstance(e.get("rot1", 0), (int, float)) else 0,
                    "cor": CORES_EL.get(str(e.get("cor") or "branco"), "#F2F2F0"), "some": max(0, min(1.01, num("some", 1.01))),
                    "tam": max(.03, min(.6, num("tam", .18))), "ini": max(0, min(1, num("ini", 0))), "fim": max(0, min(1, num("fim", .6))),
                    "rotulo": str(e.get("rotulo") or "")[:30].upper(), "sub": str(e.get("sub") or "")[:40],
                    "virado": bool(e.get("virado")), "aparece": max(0, min(1, num("aparece", 0)))})
        el = els[-1]
        q = _quando(e.get("diz")) if e.get("diz") else None
        if q is not None:                                      # the part moves (or shows up) ON its word
            dur_ = max(.15, el["fim"] - el["ini"]) if "fim" in e else .45
            el["ini"], el["fim"] = q, min(1.0, q + dur_)
            if el["aparece"] > 0 or "aparece" in e:
                el["aparece"] = max(0.0, q - .02)
        dx, dy = (el["x1"] - el["x0"]) * 1920, (el["y1"] - el["y"]) * 1080
        if el["icone"] in VEICULOS and abs(dx) > 40 and "virado" not in e:
            el["virado"] = dx < 0                              # the drawings face right: one going left is turned around
        tem_rot = "rot0" in e or "rot1" in e
        if el["icone"] == "foguete" and (abs(dx) > 40 or abs(dy) > 40) and not tem_rot:
            ang = math.degrees(math.atan2(dy, dx)) + 90        # a missile/rocket flies nose first along its path
            el["rot0"] = el["rot1"] = round(ang, 1)
        elif el["icone"] in ("aviao", "jato", "helicoptero") and abs(dy) > 30 and abs(dx) > 40 and not tem_rot:
            ang = max(-35.0, min(35.0, math.degrees(math.atan2(dy, abs(dx)))))
            el["rot0"] = el["rot1"] = round(ang if dx > 0 else -ang, 1)      # climbing nose up, diving nose down
        elif el["icone"] in ("navio", "barco", "submarino") and dy > 30 and not tem_rot:
            el["rot1"] = -14.0 if el["virado"] else 14.0       # sinking: the bow (its front) goes down first
        if str(c.get("cenario")) in ("mar", "rio") and el["icone"] in ("navio", "barco"):
            sobe = el["y1"] - el["y"]                          # a boat floats ON the water (the Titanic hung in the sky)
            el["y"] = max(el["y"], .77)
            el["y1"] = max(el["y1"], el["y"] + max(0.0, sobe))
    corte = c.get("corte") if isinstance(c.get("corte"), dict) else None
    if corte and str(corte.get("icone") or "") in ICONES:
        corte = {"icone": corte["icone"], "quando": max(0.0, min(.95, float(corte.get("quando") or .5))),
                 "pessoas": [{"x": max(0.0, min(1.0, float(p.get("x") or .5))), "rotulo": str(p.get("rotulo") or "")[:24].upper(),
                              "destaque": bool(p.get("destaque"))} for p in (corte.get("pessoas") or [])[:6] if isinstance(p, dict)]}
    else:
        corte = None
    carimbo_ = c.get("carimbo") if isinstance(c.get("carimbo"), dict) else None
    if carimbo_ and carimbo_.get("diz") and _quando(carimbo_["diz"]) is not None:
        carimbo_ = dict(carimbo_, quando=_quando(carimbo_["diz"]))
    setas = []
    for a in (c.get("setas") or [])[:6]:
        if isinstance(a, dict) and isinstance(a.get("de"), (list, tuple)) and isinstance(a.get("para"), (list, tuple)):
            try:
                q = _quando(a["diz"]) if a.get("diz") else None
                setas.append({"de": [float(a["de"][0]), float(a["de"][1])], "para": [float(a["para"][0]), float(a["para"][1])],
                              "quando": q if q is not None else max(0.0, min(1.0, float(a.get("quando") or 0))),
                              "rotulo": str(a.get("rotulo") or "")[:24].upper()})
            except (TypeError, ValueError, IndexError):
                pass
    cen = str(c.get("cenario") or "pista")
    rec = {"cenario": cen if cen in CENARIOS else "pista", "hora": "dia" if str(c.get("hora")) == "dia" else "noite",
           "elementos": els, "corte": corte, "rotulo": str(c.get("rotulo") or tr("reconstrucao"))[:30].upper(),
           "carimbo": {"texto": str(carimbo_.get("texto") or "")[:24].upper(), "quando": float(carimbo_.get("quando") or .7)} if carimbo_ else None,
           "fonte": str(c.get("fonte") or "")[:80], "setas": setas}
    probs = [] if (els or corte) else ["a reconstrução não tem nenhum elemento"]
    acontece = setas or corte or any(abs(e["x1"] - e["x0"]) > .02 or abs(e["y1"] - e["y"]) > .02 or e["rot0"] != e["rot1"]
                                     or e["aparece"] > 0 or e["some"] < 1 for e in els)
    if els and not acontece:
        probs.append("nada se mexe na reconstrução: ela precisa MOSTRAR a ação da frase (algo que anda, afunda, cai, aparece)")
    return rec, probs


@piece("K77", "Reconstrução 2D")
def k77(c):
    """A flat 2D illustration of what happened (night by default): the place drawn in silhouettes, the vehicles and people as
    white icons moving where the narration says, paper tags on them, an optional cutaway (the vehicle in cyan lines with
    its passengers labelled) and a red stamp. 'RECONSTRUCTION' sits in the corner: it is an illustration, not footage."""
    _dado = dict(c or {})
    c = cfg(c, cenario="pista", hora="noite", rotulo=tr("reconstrucao"),
            elementos=[{"icone": "jato", "x0": -0.2, "x1": 0.42, "y": 0.66, "tam": 0.2, "ini": 0, "fim": 0.45, "rotulo": "KING AIR", "sub": "aircraft · 1970"},
                       {"icone": "van", "x0": 1.1, "x1": 0.72, "y": 0.68, "tam": 0.1, "ini": 0.2, "fim": 0.5},
                       {"icone": "van", "x0": 1.25, "x1": 0.84, "y": 0.68, "tam": 0.1, "ini": 0.25, "fim": 0.55},
                       {"icone": "pessoa", "x0": 0.2, "y": 0.58, "tam": 0.05, "aparece": 0.3, "rotulo": "AIRPORT MANAGER"}],
            corte={"icone": "jato", "quando": 0.62, "pessoas": [{"x": 0.62, "rotulo": "LATE 30S"}, {"x": 0.74, "rotulo": "PILOT"},
                                                              {"x": 0.5, "rotulo": "IN HIS 70S", "destaque": True}]},
            carimbo={"texto": "ZIP-TIED", "quando": 0.82}, fonte="")
    if _dado.get("elementos") or _dado.get("corte"):       # the director's own scene: the example's parts never leak into it
        for k in ("corte", "carimbo", "setas", "fonte", "elementos"):
            if k not in _dado:
                c.pop(k, None)
    r, _ = limpa_reconstrucao(c)
    noite = r["hora"] == "noite"
    ceu = ("#1C2430", "#3A4350") if noite else ("#9FB8CC", "#E2E6E2")
    chao = {"pista": "#4A3F33", "rua": "#2E3136", "deserto": "#8C7350", "mar": "#1D3A52", "cidade": "#2B2E33", "fronteira": "#5A4A38",
            "floresta": "#22301F", "montanha": "#3B3A33", "interior": "#191B1E", "prisao": "#3A3631", "rio": "#2E3A26", "batalha": "#4A3E2E",
            "vila": "#3F3A2E", "ceu": ceu[1], "espaco": "#05070C"}[r["cenario"]]
    W_, H_ = W, H
    gy = int(H_ * .72)
    cena = (f"<div style='position:absolute;inset:0;background:linear-gradient(180deg,{ceu[0]} 0%,{ceu[1]} {gy / H_ * 100:.0f}%)'></div>"
            f"<svg width='{W_}' height='{H_}' style='position:absolute;left:0;top:0'>"
            f"<path d='M0 {gy - 40} L180 {gy - 110} L360 {gy - 60} L560 {gy - 140} L760 {gy - 70} L980 {gy - 120} L1200 {gy - 55} "
            f"L1420 {gy - 130} L1640 {gy - 75} L1920 {gy - 115} L1920 {gy} L0 {gy} Z' fill='{'#262D37' if noite else '#8798A6'}'/>"
            f"<rect x='0' y='{gy}' width='{W_}' height='{H_ - gy}' fill='{chao}'/>")
    if r["cenario"] in ("pista", "rua"):
        cena += f"<rect x='0' y='{gy + 34}' width='{W_}' height='70' fill='{'#25272B' if noite else '#4A4D52'}'/>"
        cena += "".join(f"<rect x='{k * 160 + 30}' y='{gy + 66}' width='80' height='6' fill='#D9D2B8' opacity='.7'/>" for k in range(12))
        if r["cenario"] == "pista":
            cena += "".join(f"<circle cx='{k * 120 + 40}' cy='{gy + 120}' r='5' fill='#E8C46A'/>" for k in range(16))
    if r["cenario"] == "cidade":
        cena += "".join(f"<rect x='{k * 150 + 20}' y='{gy - 160 - (k * 53) % 150}' width='110' height='{160 + (k * 53) % 150}' "
                        f"fill='{'#20262E' if noite else '#7E8C98'}'/>" for k in range(13))
    if r["cenario"] in ("floresta", "vila", "montanha", "batalha", "rio", "prisao", "interior", "ceu", "espaco"):
        cena = cena.replace(f"<rect x='0' y='{gy}' width='{W_}' height='{H_ - gy}' fill='{chao}'/>", "", 1)
        cena += f"<rect x='0' y='{gy}' width='{W_}' height='{H_ - gy}' fill='{chao}'/>"
    if r["cenario"] == "floresta":
        cena += "".join(f"<g transform='translate({k * 105 - 30},{gy - 210 + (k * 37) % 50}) scale({1.2 + (k % 3) * .25})'>"
                        f"<path d='{ICONES['arvore']}' fill='{'#1C2A22' if noite else '#3E6B47'}' transform='translate(-46,0)'/></g>" for k in range(20))
    if r["cenario"] == "montanha":
        cena += (f"<path d='M0 {gy} L300 {gy - 420} L520 {gy - 220} L820 {gy - 520} L1180 {gy - 160} L1460 {gy - 460} L1920 {gy - 120} L1920 {gy} Z' "
                 f"fill='{'#2A3340' if noite else '#7F8E9C'}'/><path d='M820 {gy - 520} L760 {gy - 440} L800 {gy - 455} L840 {gy - 430} L880 {gy - 460} Z' fill='#E8ECEF'/>")
    if r["cenario"] == "vila":
        cena += "".join(f"<g transform='translate({k * 230 + 40},{gy - 150}) scale(1.4)'><path d='{ICONES['casa']}' fill='{'#2A2F38' if noite else '#B9A58A'}' "
                        "transform='translate(-14,-4)'/></g>" for k in range(8))
    if r["cenario"] == "batalha":
        cena += "".join(f"<ellipse cx='{k * 210 + 90}' cy='{gy + 60 + (k % 3) * 40}' rx='70' ry='14' fill='rgba(0,0,0,.35)'/>" for k in range(9))
        cena += "".join(f"<circle cx='{k * 330 + 200}' cy='{gy - 120 - (k % 2) * 60}' r='{60 + (k % 3) * 20}' fill='rgba(90,90,90,.35)'/>" for k in range(6))
    if r["cenario"] == "rio":
        cena += (f"<path d='M0 {gy + 90} C400 {gy + 40} 800 {gy + 160} 1200 {gy + 90} S1700 {gy + 60} 1920 {gy + 110} L1920 {gy + 200} "
                 f"C1500 {gy + 170} 1000 {gy + 260} 600 {gy + 200} S100 {gy + 170} 0 {gy + 210} Z' fill='{'#1D3A52' if noite else '#4F86A8'}'/>")
    if r["cenario"] == "prisao":
        cena += (f"<rect x='0' y='{gy - 300}' width='{W_}' height='300' fill='{'#3A3C40' if noite else '#8E9196'}'/>"
                 + "".join(f"<rect x='{k * 120}' y='{gy - 330}' width='60' height='40' fill='{'#3A3C40' if noite else '#8E9196'}'/>" for k in range(17))
                 + f"<path d='M0 {gy - 300} L1920 {gy - 300}' stroke='#AAA' stroke-width='3' stroke-dasharray='6 10'/>")
    if r["cenario"] == "interior":
        cena = (f"<div style='position:absolute;inset:0;background:{'#23262B' if noite else '#C9C2B4'}'></div>"
                f"<svg width='{W_}' height='{H_}' style='position:absolute;left:0;top:0'>"
                f"<rect x='0' y='{gy}' width='{W_}' height='{H_ - gy}' fill='{'#191B1E' if noite else '#8C7A62'}'/>"
                f"<rect x='1240' y='160' width='420' height='300' fill='{'#0E1622' if noite else '#9EC3DB'}' stroke='#555' stroke-width='10'/>")
    if r["cenario"] == "espaco":
        cena = (f"<div style='position:absolute;inset:0;background:#05070C'></div><svg width='{W_}' height='{H_}' style='position:absolute;left:0;top:0'>"
                + "".join(f"<circle cx='{(k * 397) % 1920}' cy='{(k * 211) % 1080}' r='{1 + k % 2}' fill='#fff' opacity='.8'/>" for k in range(160)))
    if r["cenario"] == "mar":
        cena = cena.replace(f"fill='{chao}'/>", f"fill='{chao}'/>" + "".join(
            f"<path d='M{k * 140} {gy + 40 + (k % 3) * 30} q35 -12 70 0 t70 0' stroke='rgba(255,255,255,.25)' fill='none' stroke-width='3'/>"
            for k in range(14)), 1)
    cena += "</svg>"
    els_html = ""
    for k, e in enumerate(r["elementos"]):
        w = e["tam"] * W_
        flip = "transform:scaleX(-1);" if e["virado"] else ""
        if e["icone"] in ("pessoa", "soldado", "arvore", "torre", "celular", "foguete", "fogo", "holofote"):   # tall things: by height
            svg = icone(e["icone"], alto=max(60.0, e["tam"] * H_ * 2.2), cor=e["cor"])
            hh = max(60.0, e["tam"] * H_ * 2.2)
            w = hh * 60 / 92
        else:
            x_, y_, cw_, ch_ = CAIXA_ICONE.get(e["icone"], (0, 0, 200, 100))
            svg, hh = icone(e["icone"], w, e["cor"]), w * ch_ / cw_
        els_html += (f"<div class='rc-el' data-k='{k}' style='position:absolute;left:0;top:{e['y'] * H_ - hh:.0f}px;width:{w:.0f}px;z-index:6'>"
                     f"<div style='{flip}filter:drop-shadow(0 8px 10px rgba(0,0,0,.45))'>{svg}</div>")
        if e["rotulo"]:
            els_html += (f"<div style='position:absolute;left:{w * .45:.0f}px;top:-86px;background:{PAPEL};padding:5px 12px 4px;"
                         f"font-family:Cond;font-size:26px;color:{TINTA};white-space:nowrap;box-shadow:0 8px 18px -6px #000'>{e['rotulo']}"
                         + (f"<div style='{FONTES};font-size:14px;color:#555'>{e['sub']}</div>" if e["sub"] else "")
                         + f"</div><div style='position:absolute;left:{w * .5:.0f}px;top:-30px;width:2px;height:30px;background:{PAPEL}'></div>")
        els_html += "</div>"
    if r["cenario"] in ("mar", "rio"):                       # the water in FRONT of the boats: a sinking ship goes under it
        els_html += (f"<div style='position:absolute;left:0;right:0;top:{gy + 50}px;bottom:0;z-index:7;"
                     f"background:linear-gradient(180deg,rgba(29,58,82,.55),{chao} 30%)'></div>")
    corte = ""
    if r["corte"]:
        cw = 1500
        pes = "".join(f"<div style='position:absolute;left:{p['x'] * cw - 36:.0f}px;top:170px;width:72px;text-align:center'>"
                      + icone("pessoa", alto=110, cor=VERM if p["destaque"] else "#F2F2F0")
                      + (f"<div style='position:absolute;left:30px;top:-120px;background:{PAPEL};padding:4px 10px;font-family:Cond;font-size:24px;"
                         f"color:{TINTA};white-space:nowrap'>{p['rotulo']}</div><div style='position:absolute;left:38px;top:-84px;width:2px;"
                         f"height:84px;background:{PAPEL}'></div>" if p["rotulo"] else "") + "</div>" for p in r["corte"]["pessoas"])
        pes += "".join(f"<div style='position:absolute;left:{q * cw:.0f}px;top:250px;width:44px;height:40px;border:3px solid #5FD3E8;"
                       f"border-top:none;border-radius:0 0 8px 8px;opacity:.8'></div>" for q in (.3, .38, .46, .54, .62, .7, .78))
        corte = (f"<div id='rc-corte' style='position:absolute;left:{(W_ - cw) / 2:.0f}px;top:260px;width:{cw}px;height:500px;opacity:0;z-index:9'>"
                 f"<div style='position:absolute;inset:-40px -60px;background:rgba(10,14,20,.88);border-radius:20px'></div>"
                 + icone(r["corte"]["icone"], cw, "#5FD3E8", contorno=True, extra="position:absolute;left:0;top:-80px;filter:drop-shadow(0 0 8px rgba(95,211,232,.6))")
                 + pes + "</div>")
    stamp = carimbo(r["carimbo"]["texto"], 760, 830, t0=0, size=42) if r["carimbo"] and r["carimbo"]["texto"] else ""
    if stamp:
        stamp = stamp.replace(A("stampx", 0, .45), "id='rc-stamp'", 1).replace("z-index:22;", "z-index:22;opacity:0;", 1)
    setas_html = ""
    for k, a in enumerate(r["setas"]):
        x0, y0, x1, y1 = a["de"][0] * W_, a["de"][1] * H_, a["para"][0] * W_, a["para"][1] * H_
        ang = math.degrees(math.atan2(y1 - y0, x1 - x0))
        setas_html += (f"<svg class='rc-seta' data-q='{a['quando']}' width='{W_}' height='{H_}' style='position:absolute;left:0;top:0;z-index:7;opacity:0'>"
                       f"<path d='M{x0:.0f} {y0:.0f} Q{(x0 + x1) / 2:.0f} {min(y0, y1) - 80:.0f} {x1:.0f} {y1:.0f}' stroke='{VERM}' stroke-width='6' "
                       f"fill='none' stroke-dasharray='18 12'/><path d='M0 -14 L26 0 L0 14 Z' fill='{VERM}' "
                       f"transform='translate({x1:.0f},{y1:.0f}) rotate({ang:.0f})'/></svg>")
        if a["rotulo"]:
            setas_html += (f"<div class='rc-seta' data-q='{a['quando']}' style='position:absolute;left:{(x0 + x1) / 2 - 80:.0f}px;"
                           f"top:{min(y0, y1) - 150:.0f}px;background:{PAPEL};padding:5px 12px;font-family:Cond;font-size:26px;color:{TINTA};"
                           f"z-index:8;opacity:0'>{a['rotulo']}</div>")
    body = (cena + setas_html + els_html + corte + stamp
            + f"<div style='position:absolute;right:70px;top:46px;{FONTES};font-size:20px;letter-spacing:.3em;color:rgba(239,232,214,.75);z-index:20'>"
              f"{r['rotulo']}</div>" + fonte_rodape(r["fonte"])
            + "<script>(function(){const R=" + json.dumps(r, ensure_ascii=False) + ";"
            "(window.EXTRA=window.EXTRA||[]).push(function(t){const D=(window.PLAN&&window.PLAN.dur)||6,f=t/D;"
            "const E=x=>{x=Math.max(0,Math.min(1,x));return x<.5?2*x*x:1-Math.pow(-2*x+2,2)/2};"
            "document.querySelectorAll('.rc-el').forEach(function(el){const e=R.elementos[+el.dataset.k];const u=E((f-e.ini)/Math.max(.02,e.fim-e.ini));"
            "const x=(e.x0+(e.x1-e.x0)*u)*1920-e.tam*1920/2,dy=(e.y1-e.y)*1080*u,rr=e.rot0+(e.rot1-e.rot0)*u;"
            "el.style.transform='translate('+x.toFixed(1)+'px,'+dy.toFixed(1)+'px) rotate('+rr.toFixed(2)+'deg)';"
            "if(f>=e.some){el.style.opacity=0;return}"
            "el.style.opacity=f>=e.aparece?Math.min(1,(f-e.aparece)/.05+(e.aparece?0:1)):0});"
            "document.querySelectorAll('.rc-seta').forEach(function(s){s.style.opacity=f>=+s.dataset.q?Math.min(1,(f-+s.dataset.q)/.05):0});"
            "const k=document.getElementById('rc-corte');if(k&&R.corte){const u=Math.max(0,Math.min(1,(f-R.corte.quando)/.06));k.style.opacity=u;"
            "k.style.transform='scale('+(.96+.04*u).toFixed(3)+')'}"
            "const s=document.getElementById('rc-stamp');if(s&&R.carimbo){const u=Math.max(0,Math.min(1,(f-R.carimbo.quando)/.06));s.style.opacity=u?1:0;"
            "s.style.transform='rotate(-7deg) scale('+(1.35-.35*u).toFixed(3)+')'}});})();</script>")
    return page(body, exit=False)
