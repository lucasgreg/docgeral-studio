"""Sanitizacao final do roteiro (12/dez): deterministica, sem IA, qualquer idioma.

Remove so o que e CERTAMENTE erro mecanico:
  - frase identica logo depois dela mesma;
  - paragrafo identico logo depois dele mesmo;
  - paragrafo engolido pelo seguinte (todas as frases dele reaparecem no proximo) - eco de reescrita;
  - sobreposicao literal na emenda de capitulos/paragrafos (fim de um = comeco do outro);
  - marcadores de pesquisa (F26) so na versao narravel.
Parecidos ou distantes: so REGISTRA (nunca apaga recap, retomada ou payoff).
Rodar duas vezes nao muda nada (idempotente).
"""
import difflib
import re
import unicodedata

MARCA_RX = re.compile(r"\s*\((?:F\d+)(?:\s*[,;/]\s*F\d+)*\)")
FRASE_RX = re.compile(r"(?<=[.!?…»”\"])\s+(?=\S)")
# 14/dez: nota em portugues vazada da ficha para a narracao ("..., a data confirmada na ficha.")
VAZA_RX = re.compile(r",\s*[^,.!?]{0,40}\b(confirmad[oa]s? na ficha|segundo a ficha)\b", re.I)
ROTULO_RX = re.compile(r"(?m)^(?:Re-?hook|Hook|Payoff|Open loop|CTA)\s*[.:]\s+", re.I)    # 23/dez: jargao de roteiro lido em voz alta
MIN_SOBRE = 40          # caracteres minimos para considerar sobreposicao na emenda


def _n(s):
    s = unicodedata.normalize("NFKC", s or "").lower()
    s = MARCA_RX.sub("", s)
    s = re.sub(r"[^\w\s]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def frases(p):
    return [f for f in FRASE_RX.split(p.strip()) if f.strip()]


def espacos(t):
    t = (t or "").replace("\r\n", "\n").replace("\r", "\n").replace(" ", " ")
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r" *\n *", "\n", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    t = re.sub(r" +([,.;:!?…])", r"\1", t)
    return t.strip()


def sem_marcas(t):
    return MARCA_RX.sub("", t or "")


def corta_eco(novo, ctx_antes, ctx_depois):
    """Trecho reescrito que repete o texto vizinho (dado so como contexto): tira o eco das pontas. -> (texto, cortes)"""
    cortes = []
    nv = (novo or "").strip()
    for p in [x.strip() for x in re.split(r"\n\s*\n", ctx_depois or "") if x.strip()][:2]:
        if len(p) >= 15 and nv.endswith(p) and len(nv) > len(p) + 20:
            nv = nv[: -len(p)].rstrip()
            cortes.append(("depois", p))
    fd = frases((ctx_depois or "").strip().split("\n\n")[0]) if (ctx_depois or "").strip() else []
    fn = frases(nv)
    for k in range(min(len(fd), len(fn) - 1), 1, -1):          # fim do trecho novo ~= comeco do texto que vem depois
        if "remove" in (_bloco_eco(fd[:k], fn[-k:]), _bloco_eco(fn[-k:], fd[:k])):   # uma copia fica no texto seguinte
            cortes.append(("depois_quase", " ".join(fn[-k:])))
            nv = " ".join(fn[:-k]).strip()
            break
    for p in [x.strip() for x in re.split(r"\n\s*\n", ctx_antes or "") if x.strip()][-2:][::-1]:
        if len(p) >= 15 and nv.startswith(p) and len(nv) > len(p) + 20:
            nv = nv[len(p):].lstrip()
            cortes.append(("antes", p))
    return nv, cortes


def eco_introduzido(texto_cap, antes, depois):
    """Frases do trecho novo que ja existiam no capitulo fora do trecho trocado (registro)."""
    resto = _n(texto_cap.replace(antes, " ", 1)) if antes in texto_cap else _n(texto_cap)
    velhas = set(_n(f) for f in frases(antes))
    return [f for f in frases(depois) if len(_n(f)) > 25 and _n(f) not in velhas and _n(f) in resto]


NUM_RX = re.compile(r"\d+(?:[.,]\d+)*")
SIM_BLOCO = 0.95


def _bloco_eco(fa, fb):
    """Dois blocos consecutivos de frases (mesmo tamanho, >= 2). -> "remove" | "aviso" | None.
    remove: semelhanca >= 95%, >= 2 frases identicas, e o 2o bloco nao traz numero nem palavra nova (so perde palavras)."""
    if len(fa) < 2 or len(fa) != len(fb):
        return None
    na, nb = [_n(x) for x in fa], [_n(x) for x in fb]
    if not all(na) or not all(nb):
        return None
    iguais = sum(1 for x, y in zip(na, nb) if x == y)
    r = difflib.SequenceMatcher(None, " ".join(na), " ".join(nb)).ratio()
    if iguais < 2 or r < SIM_BLOCO:
        return None
    novos_num = set(NUM_RX.findall(" ".join(fb))) - set(NUM_RX.findall(" ".join(fa)))
    novas_pal = set(" ".join(nb).split()) - set(" ".join(na).split())
    return "aviso" if (novos_num or novas_pal) else "remove"


def _tira_blocos(fs, reg):
    """Bloco de 2+ frases repetido logo em seguida, quase igual, dentro do paragrafo: sai o 2o (ou so aviso)."""
    mudou = True
    while mudou:
        mudou = False
        for k in range(len(fs) // 2, 1, -1):
            for i in range(0, len(fs) - 2 * k + 1):
                v = _bloco_eco(fs[i:i + k], fs[i + k:i + 2 * k])
                if v == "remove":
                    reg["removidos"].append({"tipo": "bloco_quase_identico", "texto": " ".join(fs[i + k:i + 2 * k]),
                                             "igual_a": " ".join(fs[i:i + k])})
                    fs = fs[:i + k] + fs[i + 2 * k:]
                    mudou = True
                    break
                if v == "aviso":
                    a = {"tipo": "bloco_parecido_com_novidade", "texto": " ".join(fs[i + k:i + 2 * k])}
                    if a not in reg["avisos"]:
                        reg["avisos"].append(a)
            if mudou:
                break
    return fs


def _contido(a, b):
    """Todas as frases do paragrafo a estao no paragrafo b (exatas ou quase: >= 0.9)."""
    fa, fb = [_n(x) for x in frases(a)], [_n(x) for x in frases(b)]
    fa = [x for x in fa if x]
    if len(fa) < 2 or len(" ".join(fa)) < 60:
        return False
    exatas = 0
    for x in fa:
        if x in fb:
            exatas += 1
        elif not any(difflib.SequenceMatcher(None, x, y).ratio() >= 0.9 for y in fb):
            return False
    return exatas >= 2


def sanitiza(texto, narravel=True):
    """-> (texto_limpo, registro). registro: removidos (o que saiu) e avisos (parecidos, nada apagado)."""
    reg = {"removidos": [], "avisos": [], "marcas": 0}
    t = espacos(texto)
    if narravel:
        reg["marcas"] = len(MARCA_RX.findall(t))
        t = espacos(sem_marcas(t))
        t = ROTULO_RX.sub("", t)
    ps = [p for p in t.split("\n\n") if p.strip()]

    # 1) paragrafo identico consecutivo / engolido pelo seguinte / sobreposicao na emenda
    out = []
    for p in ps:
        if out:
            a = out[-1]
            if _n(a) == _n(p):
                reg["removidos"].append({"tipo": "paragrafo_duplicado", "texto": p})
                continue
            fa, fb = [_n(x) for x in frases(a)], [_n(x) for x in frases(p)]   # 23/dez: mesma ponte escrita 2x na virada de capitulo
            if (len(fa) == len(fb) >= 3 and sum(x == y for x, y in zip(fa, fb)) >= 2 and set(NUM_RX.findall(a)) == set(NUM_RX.findall(p))
                    and difflib.SequenceMatcher(None, _n(a), _n(p)).ratio() >= 0.88):
                reg["removidos"].append({"tipo": "paragrafo_quase_identico", "texto": p, "igual_a": a})
                continue
            if _contido(a, p):
                reg["removidos"].append({"tipo": "paragrafo_engolido_pelo_seguinte", "texto": a})
                out[-1] = p
                continue
            k = min(len(a), len(p))
            while k >= MIN_SOBRE and a[-k:] != p[:k]:
                k -= 1
            if k >= MIN_SOBRE and (k == len(p) or p[k] in " \n") and (k == len(a) or a[-k - 1] in " \n"):
                reg["removidos"].append({"tipo": "sobreposicao_na_emenda", "texto": p[:k]})
                p = p[k:].strip()
                if not p:
                    continue
        if len(_n(p)) >= 200 and any(_n(x) == _n(p) for x in out):      # 14/dez: paragrafo longo identico, mesmo longe
            reg["removidos"].append({"tipo": "paragrafo_duplicado_longe", "texto": p})
            continue
        p = VAZA_RX.sub("", p)
        out.append(p)

    # 2) frase identica consecutiva (dentro do paragrafo e na virada de paragrafo)
    ultima = None
    novos = []
    for p in out:
        fs = []
        for f in frases(p):
            nf = _n(f)
            if nf and nf == ultima and len(nf) > 12:
                reg["removidos"].append({"tipo": "frase_duplicada", "texto": f})
                continue
            fs.append(f)
            ultima = nf or ultima
        n0 = len(fs)
        fs = _tira_blocos(fs, reg)
        if len(fs) != n0:
            ultima = _n(fs[-1]) if fs else ultima
        if fs:
            novos.append(p if len(fs) == len(frases(p)) else " ".join(fs))
    out = novos

    # 3) so registro: frases repetidas longe ou paragrafos parecidos (recap/payoff podem ser de proposito)
    vistos = {}
    for i, p in enumerate(out):
        for f in frases(p):
            nf = _n(f)
            if len(nf) > 40:
                if nf in vistos and vistos[nf] != i:
                    reg["avisos"].append({"tipo": "frase_repetida_longe", "paragrafos": [vistos[nf] + 1, i + 1], "texto": f})
                vistos.setdefault(nf, i)
    for i in range(1, len(out)):
        r = difflib.SequenceMatcher(None, _n(out[i - 1]), _n(out[i])).ratio()
        if r >= 0.75:
            reg["avisos"].append({"tipo": "paragrafos_vizinhos_parecidos", "paragrafos": [i, i + 1], "semelhanca": round(r, 2)})
    return espacos("\n\n".join(out)), reg


def texto_youtube(t):
    """Descricao do video: o YouTube mostra os sinais de markdown como estao (**, ##, *italico*). Ficam so o texto e os links."""
    t = re.sub(r"\[([^\]\n]+)\]\((https?://[^)\s]+)\)", r"\1: \2", t or "")
    t = re.sub(r"(?m)^[ \t]{0,3}#{1,6}[ \t]+", "", t)                 # titulo "## X" (hashtag "#tema" fica)
    t = re.sub(r"(?m)^[ \t]*[*][ \t]+", "- ", t)                      # marcador "* item"
    t = re.sub(r"\*\*|```|`", "", t)
    t = re.sub(r"(?<![\w*/])\*(?=\S)([^*\n]+?)(?<=\S)\*(?![\w*])", r"\1", t)
    t = re.sub(r"(?<![\w/])__(?=\S)([^\n]+?)(?<=\S)__(?![\w/])", r"\1", t)
    return t
