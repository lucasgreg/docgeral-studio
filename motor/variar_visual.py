"""As camadas visuais da edicao de cada video (31/dez, pedido do aluno): transicoes, movimento das fotos,
enquadramento, cor, letras, aberturas e o acabamento dos graficos. Tudo sai do sorteio de variacao.py (DG_ED);
sem DG_ED o video sai como sempre. Nada aqui usa IA nem som. O estilo (tema) continua o mesmo."""
import re

import variacao as V

# ── transicoes (entrada da cena) ──────────────────────────────────────────────────────────────────────
# u vai de 0 a 1 (ja suavizado); c = #cam
_ENTRA = {
    "fade":     "c.style.opacity=u",
    "deslizar": "c.style.transform='translateX('+((1-u)*100).toFixed(2)+'%)'",
    "voltar":   "c.style.transform='translateX('+((u-1)*100).toFixed(2)+'%)'",
    "subir":    "c.style.transform='translateY('+((1-u)*100).toFixed(2)+'%)'",
    "desfoque": "c.style.filter=u<1?'blur('+((1-u)*28).toFixed(1)+'px)':''",
    "afastar":  "c.style.transform='scale('+(1.3-.3*u).toFixed(4)+')';c.style.opacity=.4+.6*u",
    "crescer":  "c.style.transform='scale('+(.86+.14*u).toFixed(4)+')';c.style.opacity=u",
    "cortina":  "c.style.clipPath=u<1?'inset(0 '+((1-u)*100).toFixed(2)+'% 0 0)':''",
    "persiana": "c.style.clipPath=u<1?'inset(0 0 '+((1-u)*100).toFixed(2)+'% 0)':''",
    "circulo":  "c.style.clipPath=u<1?'circle('+(u*75).toFixed(2)+'% at 50% 50%)':''",
    "clarear":  "c.style.filter=u<1?'brightness('+(1+(1-u)*2.2).toFixed(2)+')':''",
}


def entrada(tipo, t0=0.0, dur=.42):
    """O HTML de uma transicao nova (None = tipo desconhecido, quem chamou usa as antigas)."""
    js = _ENTRA.get(tipo)
    if js is None:
        return None
    return ("<script>(window.EXTRA=window.EXTRA||[]).push(function(t){var c=document.getElementById('cam');if(!c)return;"
            f"if(t>{t0 + dur + .25:.3f})return;var p=Math.max(0,Math.min(1,(t-{t0:.3f})/{dur})),u=1-Math.pow(1-p,3);{js};}});</script>")


def transicao_do_bloco(i):
    """Este bloco usa qual das transicoes sorteadas para o video (None = video sem sorteio)."""
    lista = V.ed("transicoes")
    if not lista:
        return None
    op = lista.split("+")
    return V.acaso("trans", i).choice(op)


# ── movimento das fotos ───────────────────────────────────────────────────────────────────────────────
_MOVS = {"aproximar": ["perto"], "afastar": ["longe"], "lados": ["esq", "dir"], "vertical": ["sobe", "desce"],
         "calmo": ["parado", "perto"], "misto": ["perto", "longe", "esq", "dir", "sobe", "desce", "parado"]}


def _fotos(i):
    op = _MOVS.get(V.ed("fotos") or "")
    if not op:
        return ""
    r = V.acaso("foto", i)
    movs = [r.choice(op) for _ in range(14)]
    forca = [round(r.uniform(.6, 1.5), 2) for _ in range(14)]
    return ("<script>(window.EXTRA=window.EXTRA||[]).push(function(t){"
            f"var M={movs},F={forca},D=(window.PLAN&&window.PLAN.dur)||6,u=Math.max(0,Math.min(1,t/D));"
            "document.querySelectorAll('#cam img.kb').forEach(function(e,j){var m=M[j%M.length],f=F[j%F.length],s=1.02,x=0,y=0,a=.11*f;"
            "if(m==='perto')s=1.02+a*u;else if(m==='longe')s=1.02+a*(1-u);"
            "else if(m==='esq'){s=1.12;x=(1-2*u)*70*f}else if(m==='dir'){s=1.12;x=(2*u-1)*70*f}"
            "else if(m==='sobe'){s=1.13;y=(1-2*u)*45*f}else if(m==='desce'){s=1.13;y=(2*u-1)*45*f}"
            "if(e.closest('.full')===null)return;"
            "e.style.transform='translate('+x.toFixed(1)+'px,'+y.toFixed(1)+'px) scale('+s.toFixed(4)+')'})});</script>")


# ── enquadramento ─────────────────────────────────────────────────────────────────────────────────────
_CHEIA = re.compile(r"<div class='full'[^>]*><img [^>]*></div>", re.S)


def _fundo(cena):
    return f"<div style='position:absolute;inset:-40px;filter:blur(28px) brightness(.42)'>{cena}</div>"


def _caixa(cena, x, y, w, h, extra=""):
    return f"<div style='position:absolute;left:{x}px;top:{y}px;width:{w}px;height:{h}px;overflow:hidden;{extra}'>{cena}</div>"


def enquadra(tipo, cena, r):
    """A cena (uma <div class='full'>) montada de outro jeito."""
    sombra = "box-shadow:0 36px 80px rgba(0,0,0,.85);"
    if tipo == "barras":                                                  # faixas de cinema
        h = r.choice([96, 132, 160])
        return (cena + f"<div style='position:absolute;left:0;right:0;top:0;height:{h}px;background:#000'></div>"
                f"<div style='position:absolute;left:0;right:0;bottom:0;height:{h}px;background:#000'></div>")
    if tipo == "moldura":
        return _fundo(cena) + _caixa(cena, 240, 110, 1440, 860, sombra + "border:6px solid #EDE8DA")
    if tipo == "polaroide":
        giro = r.choice([-3.2, -1.8, 1.8, 3.2])
        return _fundo(cena) + _caixa(cena, 320, 90, 1280, 880,
                                     sombra + f"border:22px solid #F4F1EA;border-bottom-width:74px;transform:rotate({giro}deg)")
    if tipo == "lado":
        x = r.choice([70, 690])
        return _fundo(cena) + _caixa(cena, x, 90, 1160, 900, sombra)
    if tipo == "detalhe":                                                 # o quadro inteiro e um close dele
        foco = f"{r.randint(30, 70)}% {r.randint(25, 60)}%"
        perto = f"<div style='position:absolute;inset:0;transform:scale(1.9);transform-origin:{foco}'>{cena}</div>"
        a, b = _caixa(cena, 60, 150, 1110, 780, sombra), _caixa(perto, 1220, 250, 640, 580, sombra + "border:5px solid #EDE8DA")
        if r.random() < .5:
            a, b = _caixa(cena, 750, 150, 1110, 780, sombra), _caixa(perto, 60, 250, 640, 580, sombra + "border:5px solid #EDE8DA")
        return _fundo(cena) + a + b
    if tipo == "triptico":
        out = _fundo(cena)
        for k in range(3):
            dentro = f"<div style='position:absolute;left:{-(80 + k * 600)}px;top:0;width:1920px;height:1080px'>{cena}</div>"
            y = [120, 60, 150][(k + r.randint(0, 2)) % 3]
            out += _caixa(dentro, 80 + k * 600, y, 560, 880, sombra)
        return out
    return cena


def _enquadra(html, i):
    tipos = [t for t in (V.ed("enquadre") or "nenhum").split("+") if t != "nenhum"]
    if not tipos:
        return html
    r = V.acaso("enq", i)
    if r.random() >= 1 / float(V.ed("enquadre_cada") or 5):
        return html
    m = _CHEIA.search(html)
    if not m:
        return html
    return html[:m.start()] + enquadra(r.choice(tipos), m.group(0), r) + html[m.end():]


# ── cor e granulacao ──────────────────────────────────────────────────────────────────────────────────
_CORES = {"quente": "sepia(.12) saturate(1.06)", "frio": "hue-rotate(-6deg) saturate(.93) brightness(1.01)",
          "contraste": "contrast(1.09)", "suave": "contrast(.94) brightness(1.03)", "desbotado": "saturate(.8) contrast(.97)",
          "forte": "saturate(1.14) contrast(1.04)"}


def _cor():
    css = ""
    f = _CORES.get(V.ed("cor") or "")
    if f:
        css += f"body{{filter:{f}}}"
    g = V.ed("grao")
    if g is not None:
        css += f"#film svg{{opacity:{g}!important}}"
    return f"<style>{css}</style>" if css else ""


# ── acabamento dos graficos ───────────────────────────────────────────────────────────────────────────
_TRAMAS = {"grade": "linear-gradient(rgba(255,255,255,.07) 1px,transparent 1px) 0 0/64px 64px,"
                    "linear-gradient(90deg,rgba(255,255,255,.07) 1px,transparent 1px) 0 0/64px 64px",
           "pontos": "radial-gradient(rgba(255,255,255,.13) 2px,transparent 2.6px) 0 0/34px 34px",
           "listras": "repeating-linear-gradient(115deg,rgba(255,255,255,.05) 0 3px,transparent 3px 26px)"}


def _grafico(html, i):
    pele = V.ed("pele") or "limpa"
    r = V.acaso("pele", i)
    extra = ""
    if pele in _TRAMAS:
        extra = (f"<div style='position:absolute;inset:0;z-index:40;pointer-events:none;mix-blend-mode:overlay;"
                 f"background:{_TRAMAS[pele]}'></div>")
    elif pele == "borda":
        m = r.choice([26, 40, 54])
        extra = (f"<div style='position:absolute;inset:{m}px;z-index:40;pointer-events:none;border:{r.choice([2, 3, 6])}px solid "
                 "rgba(240,234,216,.55)'></div>")
    elif pele == "cantos":
        extra = "".join(f"<div style='position:absolute;{v}:44px;{h}:44px;width:110px;height:110px;z-index:40;border-{v}:6px solid "
                        f"rgba(240,234,216,.7);border-{h}:6px solid rgba(240,234,216,.7)'></div>"
                        for v in ("top", "bottom") for h in ("left", "right"))
    entra = r.choice(["", "crescer", "desfoque", "fade", "subir"]) if V.ed("pele") else ""
    if entra and "DG_SEM_ENTRADA" not in html:
        extra += entrada(entra, 0.0, .38) or ""
    return html.replace("</div><div id='film'>", extra + "</div><div id='film'>", 1) if extra else html


# ── aberturas novas ───────────────────────────────────────────────────────────────────────────────────
def abertura_foto(html):
    """O video comeca numa foto impressa sobre o fundo e ela cresce ate a tela cheia."""
    js = ("<script>(window.EXTRA=window.EXTRA||[]).push(function(t){var p=Math.max(0,Math.min(1,(t-1.3)/.9)),u=p*p*(3-2*p),"
          "s=.62+.38*u;document.querySelectorAll('#cam .full').forEach(function(e){e.style.transform=u<1?'scale('+s.toFixed(4)+') rotate('+"
          "((1-u)*-2.5).toFixed(2)+'deg)':'';e.style.outline=u<1?Math.round(26*(1-u))+'px solid #F4F1EA':''})});</script>")
    return html.replace("</body>", js + "</body>", 1)


def pergunta(ws, s0, dur):
    """A primeira pergunta falada no bloco, grande sobre a imagem escurecida, enquanto e dita."""
    ini = 0
    for k, w in enumerate(ws):
        fim = re.search(r"[.!?…]$", w[0])
        if fim and w[0].endswith("?"):
            frase = ws[ini:k + 1]
            t0, t1 = max(0.0, frase[0][1] - s0 - .1), min(dur - .1, frase[-1][2] - s0 + .7)
            txt = " ".join(x[0] for x in frase).replace("<", "&lt;")
            size = 118 if len(txt) < 40 else (88 if len(txt) < 90 else 64)
            return (f"<div class='cut' data-t0='{t0:.3f}' data-t2='{t1:.3f}' style='position:absolute;inset:0;z-index:44;opacity:0;"
                    "background:linear-gradient(90deg,rgba(0,0,0,.82),rgba(0,0,0,.25))'><div class='sans' "
                    f"style='left:130px;top:300px;width:1300px;font-size:{size}px;line-height:1.14;color:#fff'>{txt}</div></div>")
        if fim:
            ini = k + 1
    return ""


# ── o que e aplicado na pagina de cada bloco ──────────────────────────────────────────────────────────
def veste(html, i, b, tema):
    """A pagina pronta de um bloco, com as camadas deste video. Sem DG_ED devolve igual."""
    if not V.ed("semente") or not html:
        return html
    if b.get("k") == "p":
        html = _grafico(html, i)
    elif tema != "antigo":
        livre = not (b.get("seq") or b.get("titulo") or b.get("manchetes") or b.get("abertura") or (b.get("selo") or {}).get("moldura"))
        if livre and i > 0:
            html = _enquadra(html, i)
        html = html.replace("</body>", _fotos(i) + "</body>", 1)
    if b.get("abertura") == "foto":
        html = abertura_foto(html)
    return html.replace("</head>", _cor() + "</head>", 1)


# ── letras ────────────────────────────────────────────────────────────────────────────────────────────
_FONTES = {"barlow": {"Sans": ("BarlowCondensed-Bold.ttf", None), "Cond": ("Inter-SemiBold.ttf", None)},
           "garamond": {"Sans": ("EB-Garamond.ttf", 600)},
           "maquina": {"Cond": ("CourierPrime-Bold.ttf", None)},
           "inter": {}}


def fontes(faces, tema):
    """Troca as letras dos titulos e rotulos deste video (os visuais com letra propria ficam como sao)."""
    if tema not in ("casofile", "antigo"):
        faces.update(_FONTES.get(V.ed("fonte") or "", {}))


def titulo_estilo():
    """(deslocamento vertical, entrada) do titulo e das chamadas neste video."""
    return ({"alto": -230, "baixo": 240}.get(V.ed("titulo_pos") or "", 0),
            {"lado": "wipe", "zoom": "pop2", "surgir": "fade"}.get(V.ed("entrada") or "", "rise"))
