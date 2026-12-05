# -*- coding: utf-8 -*-
"""tela_idioma.py - todo texto que APARECE na tela fala o idioma da narração (18/nov).

Por que existe: a conferência por lista de palavras (diretor.texto_de_outro_idioma) só pegava português óbvio; "SEM ELECTRICIDADE",
"ANOS", "PESSOAS" passavam e iam para o vídeo em inglês. Aqui NÃO se adivinha: junta TODO texto de tela do plano (títulos,
rótulos, listas, cartões...), manda para a IA numa chamada barata e troca o que não estiver no idioma do vídeo.
Roda uma vez por plano (plano["tela_idioma"] guarda o idioma já conferido).
"""
import json
import re
from concurrent.futures import ThreadPoolExecutor

# campos que NÃO são texto (nomes de imagem, ícone, componente, cenário, números de posição...)
ESTRUTURA = {"img", "img2", "img3", "imgs", "bg", "foto", "fotos", "fundo", "comp", "veiculo", "icone", "cenario", "tipo", "objeto",
             "acao", "ambiente", "camera", "cor", "color", "reg", "id", "diz", "tema", "mot", "layers", "lat", "lon", "n", "size",
             "hit", "hot", "in", "out", "at", "to", "pct", "depth", "grid", "pins", "pts", "lf", "lm", "va", "vb", "ta", "tb", "q"}
RAIZ_EXTRA = ("titulo", "sub")


def _walk(o, chave, achados, ref):
    if isinstance(o, dict):
        for k, v in o.items():
            if k in ESTRUTURA:
                continue
            _walk(v, k, achados, (o, k))
    elif isinstance(o, list):
        for i, v in enumerate(o):
            _walk(v, chave, achados, (o, i))
    elif isinstance(o, str):
        t = o.strip()
        if len(re.findall(r"[^\W\d_]", t)) < 2 or t.startswith("@") or t.startswith("doc_"):
            return
        achados.append((ref, t))


def coleta(plano):
    """-> lista de (ref, texto): ref = (container, chave) para trocar no lugar."""
    ach = []
    for b in (plano.get("blocos") or {}).values():
        if isinstance(b, dict) and isinstance(b.get("c"), (dict, list)):
            _walk(b["c"], "", ach, None)
    for k in RAIZ_EXTRA:
        if isinstance(plano.get(k), str) and plano[k].strip():
            ach.append(((plano, k), plano[k].strip()))
    return ach


def _palavras(t):
    return {re.sub(r"\W+", "", w.lower()) for w in re.findall(r"\w+", t)}


PEDIDO = """You are the on-screen-text editor of a documentary. The narration is in {nome} ({iso}).
Below are texts that will be DRAWN ON SCREEN (titles, labels, list items, chapter cards, dates, units). Some were written in the
wrong language (often Portuguese). For EVERY text that is not already natural {nome} (fully or partly), give its {nome} version.
Rules: keep digits, numbers, currency, symbols, line breaks and HTML tags such as <br> exactly; keep UPPERCASE texts in uppercase;
keep proper names (people, towns, provinces, organisations) as they are; keep it short, about the same length, the way a {nome}
documentary would write it. Texts that are already {nome} (or are only names/numbers) must NOT appear in your answer.
Answer ONE JSON object: {{"t": {{"<id>": "<{nome} text>", ...}}}}

TEXTS:
{lista}
"""


def traduz_plano(plano, narracao, iso, nome, ask, log=print, lote=110):
    """Troca no plano (no lugar) os textos de tela que não estão no idioma do vídeo. ask(prompt) -> dict | None.
    -> quantos textos foram trocados."""
    if plano.get("tela_idioma") == iso:
        return 0
    ach = coleta(plano)
    dito = _palavras(narracao)
    unicos = {}
    for ref, t in ach:
        if _palavras(t) <= dito:                 # a narração diz exatamente isso: já está no idioma certo
            continue
        unicos.setdefault(t, []).append(ref)
    textos = list(unicos)
    if not textos:
        plano["tela_idioma"] = iso
        return 0
    partes = [textos[i:i + lote] for i in range(0, len(textos), lote)]

    def uma(parte):
        ids = {f"s{i}": t for i, t in enumerate(parte)}
        r = ask(PEDIDO.format(nome=nome, iso=iso, lista=json.dumps(ids, ensure_ascii=False, indent=0)))
        tr = (r or {}).get("t") if isinstance(r, dict) else None
        if not isinstance(tr, dict):
            return None
        return {ids[k]: v for k, v in tr.items() if k in ids and isinstance(v, str) and v.strip()}
    with ThreadPoolExecutor(min(4, len(partes))) as ex:
        resp = list(ex.map(uma, partes))
    if any(r is None for r in resp):             # alguma parte sem resposta: não marca como feito (tenta de novo na retomada)
        log(f"  idioma da tela: {sum(r is None for r in resp)} de {len(partes)} lote(s) sem resposta da IA — tento de novo na retomada")
        feito = False
    else:
        feito = True
    mapa = {}
    for r in resp:
        mapa.update(r or {})
    n = 0
    for t, novo in mapa.items():
        if novo.strip() == t:
            continue
        for cont, k in unicos.get(t, []):
            # preserva espaços do original em volta
            cont[k] = novo
            n += 1
    if feito:
        plano["tela_idioma"] = iso
    log(f"  idioma da tela ({nome}): {len(textos)} textos olhados, {n} trocados")
    return n
