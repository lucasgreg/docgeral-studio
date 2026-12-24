# -*- coding: utf-8 -*-
"""previa.py - the studio's live examples (Mac, 13/nov): every graphic of the engine as a real animated page, in each look
("dia", "grafite", "noite"), so the student SEES what an option does before choosing it.

    lista()             -> [{"k", "nome", "dica", "novo"}]  every graphic the plan may use
    pagina(k, tema)     -> HTML of that graphic, animated by the engine's own runtime; loops when the screen asks
The pictures are the sample photos in dados/previa; the page's file:// links become /previa/arq/... so the browser loads them.
"""
import ast
import itertools
import json
import threading
from pathlib import Path

import base

RAIZ = base.RAIZ if hasattr(base, "RAIZ") else Path(__file__).resolve().parent.parent
PASTA = base.DADOS / "previa"
TEMAS = ("dia", "grafite", "noite", "dossie", "casofile", "antigo", "arquivo", "natureza", "ciencia")
import os as _os
_os.environ.setdefault("CADERNO_LANG", "pt")            # the gallery speaks the student's language (a video uses its own)
MAO = {"K10", "K16", "K18", "K20", "K60", "K61"}                     # placed by hand on a picture: the plan never uses them
DUR = 5.5
_LOCK = threading.Lock()                               # doc_pecas keeps the look in globals: one page at a time
NOVOS = {"K91", "K92", "K93", "K94", "K78", "K79", "K80", "K81", "K82", "K83", "K84", "K85", "K86", "K87", "K88", "K89", "K70", "K71", "K72", "K73", "K74", "K75", "K76", "K77", "K60", "K40", "K41", "K42", "K43", "K44", "K45", "K46", "K47", "K48", "K49", "K50", "K51", "K53"}
EXEMPLO = {                                            # the new ones speak Portuguese, with the car test's own figures
    "K40": {"kicker": "NÚMERO", "n": "7", "name": "BYD DOLPHIN MINI", "sub": "69 MIL UNIDADES ATÉ OUTUBRO", "img": "@"},
    "K41": {"img": "@", "kicker": "EMPLACAMENTOS EM 2026", "value": "142.291", "sub": "JANEIRO A OUTUBRO"},
    "K42": {"img": "@", "text": "E o primeiro lugar nem é um carro de passeio."},
    "K43": {"kicker": "VEÍCULOS EMPLACADOS ATÉ OUTUBRO", "value": "2.410.505", "sub": "+17% SOBRE 2025"},
    "K44": {"kicker": "OS DOIS PRIMEIROS", "barras": [["FIAT STRADA", "142.291"], ["VW POLO", "94.123"]]},
    "K45": {"img": "@", "kicker": "BRASIL · 2026", "title": "OS MAIS VENDIDOS", "sub": "RANKING FENABRAVE"},
    "K47": {"lon": -54.62, "lat": -20.47, "name": "CAMPO GRANDE", "sub": "MATO GROSSO DO SUL", "hot": ["br"]},
    "K48": {"kicker": "OS MAIS VENDIDOS ATÉ OUTUBRO", "barras": [["STRADA", "142.291"], ["POLO", "94.123"], ["ARGO", "80.401"]]},
    "K49": {"img": "@", "img2": "@", "img3": "@", "kicker": "BRASIL · 2026", "title": "O PREÇO DESPENCOU"},
    "K50": {"de": [-46.63, -23.55, "SÃO PAULO"], "para": [-9.14, 38.72, "LISBOA"], "veiculo": "aviao", "kicker": "A ROTA"},
    "K51": {"kicker": "VEÍCULOS EMPLACADOS EM 2026", "value": "2.410.505", "sub": "ATÉ OUTUBRO"},
    "K53": {"kicker": "COMO CHEGAMOS AQUI", "itens": [["2020", "Pandemia trava as fábricas"], ["2023", "Os elétricos chegam"],
                                                     ["2026", "Recorde de vendas"]]},
    "K78": {"imgs": ["@", "@", "@", "@"], "destaque": 2, "legenda": "A papelada"},
    "K79": {"lugares": [[-73.8456, 40.6571, "HOWARD BEACH", "Queens"]]},
    "K80": {"img": "@", "titulo": "Nos registros", "linhas": [["Nome", "John Gotti"], ["Cargo", "Vendedor", "ouro"], ["Era o FBI?", "Não", "nao"]]},
    "K81": {"rotulo": "Estimativa do que ele ganhava", "valor": "US$ 10 milhões", "extra": "por ano", "pilha": "grande", "etiqueta": "US$ 11.400"},
    "K82": {"img": "@", "frase": "Ele tem sorte que o avô", "destaque": "não está mais vivo.", "autor": "Lewis Kasman", "cargo": "amigo da família", "pessoa": ""},
    "K83": {"img": "@", "nome": "John Gotti", "icone": "predio", "alvo": "Empresa de encanamento", "ligacao": "registrado como", "palavra": "Vendedor"},
    "K84": {"img": "@", "anos": ["1984", "1985", "1986", "1987", "1988", "1989"], "carimbo": "Sem declaração", "topo": "Ano fiscal"},
    "K85": {"titulo": "O salário oficial", "barras": [["1986", "US$ 11.400"], ["O mesmo em dinheiro de hoje", "US$ 33.500"]]},
    "K86": {"img": "@", "titulo": "A casa de Old Westbury", "pontos": [["1990", "John Gotti é preso"], ["1996", "A casa é construída"]], "atual": 1},
    "K87": {"img": "@", "rotulo": "Valor da casa para a prefeitura", "valor": "US$ 1.094.000", "nota": "hoje"},
    "K88": {"img": "@", "bg": "@", "palavras": ["Família", "Gambino"], "legendas": ["Assumiu o comando"]},
    "K89": {"titulo": "O mesmo nome", "retratos": [["@", "John Gotti", "o avô"], ["@", "John Gotti", "o neto, 23"]]},
    "K70": {"value": "US$ 14.870.000", "sub": "recompensa dos EUA pela captura · 2021"},
    "K71": {"img": "@", "palavra": "PROCURADO", "kicker": "VULGO", "nome": "EL MAYO", "linha": "Ismael Zambada García · cartaz da DEA",
            "carimbo": "NUNCA PRESO", "numero": "", "rotulo_numero": ""},
    "K72": {"fotos": [["@", "O FILHO"], ["@", "O SÓCIO"], ["@", "EL MAYO"]], "kicker": "VULGO", "nome": "EL MAYO",
            "linha": "cartaz da DEA"},
    "K73": {"orgao": "Escritório de Assuntos Públicos", "titulo": "Nota do Departamento de Justiça",
            "texto": "O Departamento de Justiça prendeu dois supostos líderes do Cartel de Sinaloa, uma das organizações de tráfico "
                     "mais violentas do mundo. Ismael Zambada García, o El Mayo, cofundador do cartel, foi preso hoje em El Paso, "
                     "no Texas. Eles respondem a várias acusações nos Estados Unidos.",
            "grifo": "Ismael Zambada García, o El Mayo, cofundador do cartel, foi preso hoje", "fonte": "Departamento de Justiça dos EUA"},
    "K74": {"carimbo": "CONFIDENCIAL", "cartoes": ["aviao", "pessoa", "dinheiro"]},
    "K75": {"de": [-107.39, 24.80, "CULIACÁN"], "para": [-106.69, 31.82, "SANTA TERESA"], "fonte": "Imagens de satélite · NASA EOSDIS GIBS"},
    "K76": {"img": "@", "grande": "NINGUÉM", "antes": "O HOMEM QUE", "depois": "VIU", "capitulo": "Capítulo 2"},
    "K77": {"cenario": "pista", "hora": "noite", "rotulo": "RECONSTRUÇÃO",
            "elementos": [{"icone": "jato", "x0": -0.2, "x1": 0.42, "y": 0.66, "tam": 0.2, "ini": 0, "fim": 0.45, "rotulo": "KING AIR", "sub": "avião · 1970"},
                          {"icone": "van", "x0": 1.1, "x1": 0.72, "y": 0.68, "tam": 0.1, "ini": 0.2, "fim": 0.5},
                          {"icone": "van", "x0": 1.25, "x1": 0.84, "y": 0.68, "tam": 0.1, "ini": 0.25, "fim": 0.55},
                          {"icone": "pessoa", "x0": 0.2, "y": 0.58, "tam": 0.05, "aparece": 0.3, "rotulo": "GERENTE DO AEROPORTO"}],
            "corte": {"icone": "jato", "quando": 0.62, "pessoas": [{"x": 0.62, "rotulo": "UNS 38 ANOS"}, {"x": 0.74, "rotulo": "PILOTO"},
                                                                 {"x": 0.5, "rotulo": "UNS 70 ANOS", "destaque": True}]},
            "carimbo": {"texto": "AMARRADO", "quando": 0.82}, "fonte": "Carta de Zambada · promotores dos EUA"},
    "K60": {"objeto": "aviao", "acao": "decolar", "ambiente": "pista", "camera": "segue", "texto": ""},
    "K46": {"text": "E o primeiro lugar nem é um carro de passeio.", "destaque": ["primeiro", "passeio."], "fundo": "escuro"},
}


def _dicas():
    """The plan's own description of each graphic (diretor.DICAS), read from the file: the studio never imports the director."""
    try:
        arv = ast.parse((RAIZ / "motor" / "diretor.py").read_text(encoding="utf-8"))
        for no in arv.body:
            if isinstance(no, ast.Assign) and any(getattr(t, "id", "") == "DICAS" for t in no.targets):
                return ast.literal_eval(no.value)
    except (OSError, SyntaxError, ValueError):
        pass
    return {}


def _ordem(k):
    return int(k[1:]) if k[1:].isdigit() else 999


def lista():
    import doc_pecas as P
    d = _dicas()
    return [{"k": k, "nome": P.PIECES[k][0], "dica": d.get(k, ""), "novo": k in NOVOS}
            for k in sorted(P.PIECES, key=_ordem) if k not in MAO]


def _amostras():
    fotos = sorted(p.stem for p in PASTA.glob("amostra_*.png"))
    return itertools.cycle(fotos or ["doc_mesa_road"])


def _troca_fotos(v, fotos):
    if isinstance(v, str) and v.startswith("@"):
        return next(fotos)
    if isinstance(v, list):
        return [_troca_fotos(x, fotos) for x in v]
    if isinstance(v, dict):
        return {k: _troca_fotos(x, fotos) for k, x in v.items()}
    return v


def _exemplo(k):
    """The graphic's own example content (its defaults), pictures swapped for the sample photos."""
    import doc_pecas as P
    if k in EXEMPLO:
        return json.loads(json.dumps(EXEMPLO[k]))
    import inspect
    import re
    src = inspect.getsource(P.PIECES[k][1])
    m = re.search(r"cfg\(c,(.*?)\)\n", src, re.S)
    ex = {}
    if m:
        try:
            call = ast.parse("f(" + m.group(1) + ")", mode="eval").body
            for kw in call.keywords:
                try:
                    ex[kw.arg] = ast.literal_eval(kw.value)
                except ValueError:
                    pass
        except SyntaxError:
            pass
    return json.loads(re.sub(r'"doc_[a-z_]+"', '"@"', json.dumps(ex, ensure_ascii=False)))


TOCA = """<script>(function(){const D=%s;let t0=null,toca=false;const auto=location.search.indexOf('auto=1')>=0;
const Q=s=>Array.from(document.querySelectorAll(s)), K=x=>Math.max(0,Math.min(1,x));
function F(t){try{window.render(t)}catch(e){}            /* + the engine's own frame rules for hard cuts and captions */
  Q('.cap').forEach(e=>{const t2=+(e.dataset.t2||1e9); e.style.opacity=t>=t2?0:K((t-(+e.dataset.t0))/0.15)});
  Q('.cut').forEach(e=>{const a=+e.dataset.t0, b=+(e.dataset.t2||1e9); e.style.opacity=(t>=a&&t<b)?1:0})}
function quadro(ts){if(!toca)return;if(t0===null)t0=ts;const t=((ts-t0)/1000)%%(D+1.4);F(Math.min(t,D-.4));
requestAnimationFrame(quadro)}
function para(){toca=false;F(D*.72)}
window.addEventListener('load',function(){try{window.prep()}catch(e){}para();if(auto){toca=true;requestAnimationFrame(quadro)}});
window.addEventListener('message',function(e){if(e.data==='play'&&!toca){toca=true;t0=null;requestAnimationFrame(quadro)}
if(e.data==='stop')para()});})();</script>"""


def pagina(k, tema="dia", cor=""):
    import os
    import re
    import doc_pecas as P
    import webdoc_assets as WA
    if k not in P.PIECES or k in MAO:
        raise KeyError(k)
    tema = tema if tema in TEMAS else "dia"
    with _LOCK:
        if PASTA not in WA.IMG_DIRS:
            WA.IMG_DIRS.insert(0, PASTA)
        antes, cor_antes = P.THEME.get("name", "dia"), os.environ.pop("DOCGERAL_COR", None)
        if re.fullmatch(r"#[0-9A-Fa-f]{6}", cor or ""):
            os.environ["DOCGERAL_COR"] = cor
        P.set_theme(tema)
        P.LOC = "pt-BR"
        try:
            html = P.html(k, _troca_fotos(_exemplo(k), _amostras()), anim=True, plan={"dur": DUR, "words": []})
        finally:
            os.environ.pop("DOCGERAL_COR", None)
            if cor_antes:
                os.environ["DOCGERAL_COR"] = cor_antes
            P.set_theme(antes)
    html = html.replace(RAIZ.resolve().as_uri() + "/", "/previa/arq/")
    return html.replace("</body>", TOCA % DUR + "</body>")


def arquivo(rel):
    """A file a preview page may load: only inside assets/ and dados/previa/ (fonts, sample photos, film effects)."""
    p = (RAIZ / rel).resolve()
    for ok in (RAIZ / "assets", PASTA, base.DADOS / "cut", base.DADOS / "efeitos", base.DADOS / "sat_rota"):
        try:
            p.relative_to(ok.resolve())
            return p if p.is_file() else None
        except ValueError:
            continue
    return None


# ── the two openings side by side (Mac, 13/nov): the engine's own hook block, built from a made-up narration ──────────
FALA = ("Dois milhões de carros. Entre janeiro e outubro de 2026 o Brasil emplacou 2.410.505 veículos novos e só 7 modelos dominaram a garagem "
        "do brasileiro").split()


def hook(tipo="classico", legenda=True):
    """One hook block as the engine draws it: fast cuts over the sample photos with captions, plus the title card
    (clássico) or the headlines and the red title (manchetes)."""
    import doc_engine as E
    import doc_pecas as P
    import webdoc_assets as WA
    with _LOCK:
        if PASTA not in WA.IMG_DIRS:
            WA.IMG_DIRS.insert(0, PASTA)
        antes = P.THEME.get("name", "dia")
        P.set_theme("dia")
        P.LOC = "pt-BR"
        leg_antes, E.LEGENDAS = E.LEGENDAS, bool(legenda)
        try:
            ws = [(w, round(.3 + k * .33, 2), round(.3 + k * .33 + .3, 2)) for k, w in enumerate(FALA)]
            dur = round(ws[-1][2] + 1.6, 2)
            fotos = sorted(p.stem for p in PASTA.glob("amostra_*.png"))[:5] or ["doc_mesa_road"]
            b = {"k": "cena", "t": " ".join(FALA), "img": fotos[0], "seq": [{"img": f, "som": None} for f in fotos],
                 "key": "Brasil"}
            dur = round(dur + 3.2, 2)                                    # the title card lands at the end, as in a video
            if tipo == "impacto":
                b["abertura"], b["flash_cortes"] = "impacto", True
            if tipo == "cinema":
                b["punch_cortes"], b["sem_legenda"] = True, True
            if tipo in ("manchetes", "impacto"):
                b["manchetes"] = [{"tipo": "grande", "texto": "2.410.505 VEÍCULOS", "diz": "2.410.505"},
                                  {"tipo": "lugar", "texto": "BRASIL", "diz": "Brasil"}]
                tit = E.titulo_manchete("OS 7 MAIS", "VENDIDOS DE 2026", t0=round(dur - 3.6, 2), fica=3.4)
            else:
                tit = E.titulo("OS 7 MAIS VENDIDOS", "BRASIL · 2026", t0=round(dur - 3.6, 2), fica=3.4)
                if tipo == "cinema":                               # pictures only until the title
                    b["seq"] = b["seq"] + [{"img": f, "som": None} for f in fotos]
            html = E.build(0, b, ws, 0.0, dur, [[w, t] for w, t, _ in ws])
            html = html.replace("</div><div id='film'>", tit + "</div><div id='film'>", 1)
        finally:
            E.LEGENDAS = leg_antes
            P.set_theme(antes)
    html = html.replace(RAIZ.resolve().as_uri() + "/", "/previa/arq/")
    return html.replace("</body>", (TOCA % dur).replace("F(D*.72)", "F(D-1.6)") + "</body>")   # parado: o título


def transicao(tipo="flash"):
    """Scenes cutting into each other with the chosen transition (misto: zoom, flash, corte in turn)."""
    import doc_engine as E
    import doc_pecas as P
    import webdoc_assets as WA
    with _LOCK:
        if PASTA not in WA.IMG_DIRS:
            WA.IMG_DIRS.insert(0, PASTA)
        antes = P.THEME.get("name", "dia")
        P.set_theme("dia")
        try:
            fotos = sorted(p.stem for p in PASTA.glob("amostra_*.png"))[:4] or ["doc_mesa_road"]
            passo, dur = 1.6, 1.6 * len(fotos) + .6
            P.MODE["anim"], P.MODE["plan"] = True, {"dur": dur, "words": []}
            corpo = ""
            for k, f in enumerate(fotos):
                t0, t2 = k * passo, (k + 1) * passo if k + 1 < len(fotos) else 1e9
                corpo += (f"<div class='cut' data-t0='{t0:.3f}' data-t2='{t2:.3f}' style='position:absolute;inset:0;"
                          f"opacity:{1 if k == 0 else 0}'>{P.photo_full(f, dark=.05, z=1.06, t0=round(t0 + .02, 2))}</div>")
                if k:
                    tp = ("zoom", "flash", "corte")[(k - 1) % 3] if tipo == "misto" else tipo
                    corpo += E.transicao(tp, t0)
            html = P.page(corpo, exit=False)
        finally:
            P.set_theme(antes)
    html = html.replace(RAIZ.resolve().as_uri() + "/", "/previa/arq/")
    return html.replace("</body>", (TOCA % dur).replace("F(D*.72)", "F(1.2)") + "</body>")


def movimento(tipo="punch"):
    """One footage-like scene with the director's camera move (the key word lands at 1.2 s)."""
    import doc_engine as E
    import doc_pecas as P
    import webdoc_assets as WA
    with _LOCK:
        if PASTA not in WA.IMG_DIRS:
            WA.IMG_DIRS.insert(0, PASTA)
        antes = P.THEME.get("name", "dia")
        P.set_theme("dia")
        try:
            foto = {"punch": "amostra_2", "shake": "amostra_4", "whip": "amostra_5", "glitch": "amostra_3", "foco": "amostra_6",
                    "dolly": "amostra_1"}.get(tipo, "amostra_1")
            dur = 4.0
            P.MODE["anim"], P.MODE["plan"] = True, {"dur": dur, "words": []}
            html = P.page(P.photo_full(foto, dark=.05, z=1.0, t0=0) + E.movimento(tipo, 1.2, dur), exit=False)
        finally:
            P.set_theme(antes)
    html = html.replace(RAIZ.resolve().as_uri() + "/", "/previa/arq/")
    return html.replace("</body>", (TOCA % dur).replace("F(D*.72)", "F(1.3)") + "</body>")


CENAS3D = {"aviao": {"objeto": "aviao", "acao": "decolar", "ambiente": "pista", "camera": "segue"},
           "tanque": {"objeto": "tanque", "acao": "atirar", "ambiente": "deserto", "camera": "baixa"},
           "missil": {"objeto": "missil", "acao": "explodir", "ambiente": "ceu", "camera": "orbita"},
           "foguete": {"objeto": "foguete", "acao": "subir", "ambiente": "deserto", "camera": "baixa"},
           "navio": {"objeto": "navio", "acao": "passar", "ambiente": "mar", "camera": "segue"},
           "helicoptero": {"objeto": "helicoptero", "acao": "cair", "ambiente": "cidade", "camera": "fixa"},
           "carro": {"objeto": "carro", "acao": "passar", "ambiente": "cidade", "camera": "segue"},
           "moeda": {"objeto": "moeda", "acao": "orbitar", "ambiente": "espaco", "camera": "orbita"}}


def antigo(modo="abre"):
    """How the 'Arquivo Antigo' look shows a picture: the same scene code as the video, over the sample photos."""
    import doc_engine as E
    import doc_pecas as P
    import webdoc_assets as WA
    with _LOCK:
        if PASTA not in WA.IMG_DIRS:
            WA.IMG_DIRS.insert(0, PASTA)
        antes = P.THEME.get("name", "dia")
        P.set_theme("antigo")
        P.LOC = "pt-BR"
        leg_antes, E.LEGENDAS = E.LEGENDAS, False       # o visual não tem legenda
        try:
            fotos = sorted(p.stem for p in PASTA.glob("amostra_*.png"))[:3] or ["doc_mesa_road"]
            ws = [(w, round(.4 + k * .5, 2), round(.4 + k * .5 + .4, 2)) for k, w in enumerate(["um", "carro", "na", "estrada", "antiga", "aqui"])]
            dur = 7.0
            b = {"k": "cena", "img": fotos[-1]}
            if modo == "moldura":
                b = {"k": "cena", "seq": [{"img": f} for f in fotos]}
            elif modo == "luz":
                b["foco"] = [{"palavra": "carro", "x": .35, "y": .6, "r": .13}, {"palavra": "antiga", "x": .72, "y": .35, "r": .11}]
            elif modo == "titulo":
                b["titulo"] = ["O Título do Vídeo", ""]
            html = E.build(0 if modo == "abre" else 1, b, ws, 0.0, dur, [[w, t] for w, t, _ in ws])
        finally:
            E.LEGENDAS = leg_antes
            P.set_theme(antes)
    html = html.replace(RAIZ.resolve().as_uri() + "/", "/previa/arq/")
    parado = {"titulo": 1.6, "luz": 4.5, "abre": 6.0}.get(modo, 3.5)
    return html.replace("</body>", (TOCA % dur).replace("F(D*.72)", f"F({parado})") + "</body>")


def cena3d(nome="aviao", tema="dia"):
    """One recipe of the 3D scene engine (K60) or one free scene built from pieces (K61), live."""
    import doc_pecas as P
    with _LOCK:
        antes = P.THEME.get("name", "dia")
        P.set_theme(tema if tema in TEMAS else "dia")
        try:
            livres = _livres()
            if nome in livres:
                html = P.html("K61", json.loads(json.dumps(livres[nome])), anim=True, plan={"dur": 6.0, "words": []})
            else:
                html = P.html("K60", dict(CENAS3D.get(nome, CENAS3D["aviao"])), anim=True, plan={"dur": 6.0, "words": []})
        finally:
            P.set_theme(antes)
    html = html.replace(RAIZ.resolve().as_uri() + "/", "/previa/arq/")
    return html.replace("</body>", (TOCA % 6.0).replace("F(D*.72)", "F(3.4)") + "</body>")


def _livres():
    """Free scenes made of pieces, written the way the director writes them (data, never code)."""
    import doc_cena3d as C3
    f = Path(__file__).resolve().parent / "cenas_livres.json"
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d.setdefault("trem", C3.EXEMPLO_LIVRE)
    return d


def reconstrucao(nome="assalto"):
    """One 2D reconstruction from estudio/reconstrucoes.json (or the default plane landing), live."""
    import doc_pecas as P
    d = {}
    try:
        d = json.loads((Path(__file__).resolve().parent / "reconstrucoes.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    receita = d.get(nome) or EXEMPLO["K77"]
    with _LOCK:
        antes = P.THEME.get("name", "dia")
        P.set_theme("dossie")
        try:
            html = P.html("K77", json.loads(json.dumps(receita)), anim=True, plan={"dur": 7.0, "words": []})
        finally:
            P.set_theme(antes)
    html = html.replace(RAIZ.resolve().as_uri() + "/", "/previa/arq/")
    return html.replace("</body>", (TOCA % 7.0).replace("F(D*.72)", "F(5.2)") + "</body>")
