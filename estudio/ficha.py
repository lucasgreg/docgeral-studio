"""Ficha de variacao (1/jan): o que foi sorteado num roteiro / video, o que repetiu no mesmo canal, e se o comeco e o final
do texto estao parecidos com os de outro roteiro. So le arquivos salvos no computador: nenhuma IA, nenhum token."""
import json
import re
from difflib import SequenceMatcher
from pathlib import Path

import narrador as NAR

RAIZ = Path(__file__).resolve().parent.parent
SAIDA = RAIZ / "dados" / "roteirista" / "saida"
PROJETOS = RAIZ / "projetos"
TRECHO = 70          # palavras do comeco e do final
SEGUIDAS = 6         # palavras seguidas iguais = parecido
FATIA = .12          # parte dos grupos de 3 palavras em comum = parecido

NOMES = {"ritmo": "Ritmo dos cortes", "video_pct": "Filmagem x foto (% de vídeo)", "corte_hook": "Cortes da abertura (s)",
         "efeitos": "Efeitos de filme", "luz_cada": "Clarão a cada", "velho_cada": "Envelhecido a cada",
         "movimentos": "Movimentos de câmera", "fotos": "Movimento das fotos", "enquadre": "Enquadramento",
         "enquadre_cada": "Enquadramento a cada", "cor": "Cor", "grao": "Granulação", "entrada": "Entrada das marcações",
         "titulo_pos": "Posição do título", "pele": "Acabamento dos gráficos", "hook": "Abertura", "transicoes": "Transições",
         "fonte": "Letra", "par_cada": "Fotos em par a cada", "zoom_antigo": "Zoom", "posicao": "Posição das marcações",
         "traco": "Traço", "cores": "Cores", "moldura": "Moldura", "moldura_cada": "Moldura a cada", "cortina": "Cortina",
         "cortina_cada": "Cortina a cada", "ano": "Ano na tela"}
CAMPOS = {"forma": "Condução", "ordem": "Ordem do meio", "abertura": "Abertura", "final": "Final"}


def _le(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _pasta(base, nome):
    """So um nome simples de pasta que existe dentro de base (a tela manda o nome)."""
    p = base / str(nome or "")
    return p if nome and p.parent == base and p.name == str(nome) and p.is_dir() else None


# ── roteiros ────────────────────────────────────────────────────────────────────────────────────────
def _palavras(pasta):
    try:
        txt = (pasta / "roteiro.txt").read_text(encoding="utf-8")
    except OSError:
        return [], []
    txt = re.sub(r"⟦/?CTA⟧|\(F\d+\)", " ", txt)
    w = re.findall(r"[^\W_]+(?:['’][^\W_]+)?", txt.lower())
    return w[:TRECHO], w[-TRECHO:]


def _parecido(a, b):
    """-> (e parecido?, frase mais longa em comum, fatia de grupos de 3 palavras em comum)."""
    if len(a) < 12 or len(b) < 12:
        return False, "", 0.0
    m = SequenceMatcher(None, a, b, autojunk=False).find_longest_match(0, len(a), 0, len(b))
    tri = lambda w: {tuple(w[i:i + 3]) for i in range(len(w) - 2)}
    fatia = len(tri(a) & tri(b)) / max(1, len(tri(a)))
    mesmo_inicio = a[:4] == b[:4]
    return (m.size >= SEGUIDAS or fatia >= FATIA or mesmo_inicio), " ".join(a[m.a:m.a + m.size]) if m.size >= 4 else "", fatia


def _roteiros_do_canal(canal):
    for d in SAIDA.iterdir() if SAIDA.exists() else []:
        m = _le(d / "meta.json")
        if m.get("profile") == canal and not m.get("adaptado_de"):
            yield d, m


def roteiro(nome):
    d = _pasta(SAIDA, nome)
    meta = _le(d / "meta.json") if d else {}
    if not meta:
        return {"erro": "o roteiro não está mais em Roteiros"}
    quando = meta.get("created") or 0
    antes = sorted((x for x in _roteiros_do_canal(meta.get("profile")) if x[0] != d and (x[1].get("created") or 0) < quando),
                   key=lambda x: x[1].get("created") or 0, reverse=True)
    est = _le(d / "plano.json").get("estrutura") or {}
    ests = [(m.get("title") or p.name, _le(p / "plano.json").get("estrutura") or {}) for p, m in antes]
    com_est = [(t, e) for t, e in ests if e]
    itens = []
    for k, rotulo in CAMPOS.items():
        if k in est:
            onde = next(((n, t) for n, (t, e) in enumerate(com_est, 1) if e.get(k) == est[k]), None)
            itens.append({"campo": rotulo, "valor": est[k], "ha": onde[0] if onde else 0, "onde": onde[1] if onde else ""})
    igual = next((t for t, e in com_est if est and e == est), "")
    texto = []
    ini, fim = _palavras(d)
    outros = [(m.get("title") or p.name, _palavras(p)) for p, m in antes]
    for parte, meu, i in (("Começo", ini, 0), ("Final", fim, 1)):
        achados = []
        for titulo, par in outros:
            sim, frase, fatia = _parecido(meu, par[i])
            if sim:
                achados.append((len(frase.split()), fatia, titulo, frase))
        achados.sort(reverse=True)
        texto.append({"parte": parte, "total": len(achados),
                      "achados": [{"titulo": t, "frase": f} for _, _, t, f in achados[:3]]})
    try:
        corpo = (d / "roteiro.txt").read_text(encoding="utf-8")
    except OSError:
        corpo = ""
    meus, ja = NAR.frases(corpo), {}                   # frases deste roteiro que estao em 2+ dos anteriores
    for p, _ in antes:
        try:
            for k in NAR.frases((p / "roteiro.txt").read_text(encoding="utf-8")).keys() & meus.keys():
                ja[k] = ja.get(k, 0) + 1
        except OSError:
            pass
    repet = [{"frase": meus[k], "videos": n + 1} for k, n in sorted(ja.items(), key=lambda x: -x[1]) if n >= 2]
    vic = NAR.vicios(corpo)
    return {"titulo": meta.get("title") or "", "antes": len(antes), "estruturas_antes": len(com_est),
            "itens": itens, "combinacao_igual": igual, "texto": texto,
            "opinioes": _le(d / "plano.json").get("opinioes") or [],
            "repetidas": repet[:6], "repetidas_total": len(repet),
            "vicios": [{"nome": n, "trecho": t} for n, t in vic[:6]], "vicios_total": len(vic)}


# ── videos ──────────────────────────────────────────────────────────────────────────────────────────
def _canal_video(pasta):
    ped = _le(pasta / "pedido.json")
    r = _pasta(SAIDA, ped.get("roteiro_dir"))
    canal = _le(r / "meta.json").get("profile") if r else None
    estilo = ped.get("estilo") or ped.get("estilo_nome") or ""
    return ("canal", canal) if canal else ("estilo", estilo), ped


def video(slug):
    p = _pasta(PROJETOS, slug)
    if not p:
        return {"erro": "não achei o projeto deste vídeo"}
    chave, ped = _canal_video(p)
    arq = p / "diretor" / "edicao.json"
    ed = _le(arq)
    rot = roteiro(ped.get("roteiro_dir")) if ped.get("roteiro_dir") else None
    saida = {"titulo": ped.get("titulo") or ped.get("nome") or slug, "por": chave[0], "edicao": None,
             "roteiro": None if not rot or rot.get("erro") else rot}
    if not ed:
        return saida
    quando = arq.stat().st_mtime
    antes = []
    for a in PROJETOS.glob("*/diretor/edicao.json"):
        dono = a.parent.parent
        if dono != p and a.stat().st_mtime < quando and _canal_video(dono)[0] == chave:
            antes.append((a.stat().st_mtime, _le(dono / "pedido.json").get("nome") or dono.name, _le(a)))
    antes.sort(reverse=True)
    sem = lambda e: {k: v for k, v in e.items() if k != "semente"}
    ultimo = antes[0][2] if antes else {}
    itens = [{"campo": NOMES.get(k, k), "valor": str(v).replace("+", " + "), "igual": k in ultimo and ultimo[k] == v}
             for k, v in sem(ed).items()]
    saida["edicao"] = {"antes": len(antes), "anterior": antes[0][1] if antes else "", "itens": itens,
                       "combinacao_igual": next((t for _, t, e in antes if sem(e) == sem(ed)), "")}
    return saida


def ficha(tipo, nome):
    return video(nome) if tipo == "video" else roteiro(nome)
