# -*- coding: utf-8 -*-
"""promessa.py - a FICHA DA PROMESSA do video (26/nov).

O titulo e a descricao que o menu Roteiros entrega dizem o que o espectador clicou para ver. Uma chamada barata le SO isso
(titulo + descricao + itens da lista + titulos dos capitulos, nunca o roteiro inteiro) e devolve o lugar exato, as coisas que
o video promete mostrar, buscas no idioma do lugar e em ingles, e o que se confunde com ele (a cidade vizinha).

A ficha GUIA a busca de b-roll, nao engessa: buscas a mais, contexto para quem escolhe e a trava do lugar (um assunto que E
um lugar da promessa so aceita filmagem cujo titulo tenha o nome dele). Blindado: qualquer erro = ficha vazia = o diretor
segue exatamente como antes. Nada aqui derruba um video.
"""
import json
import re
import unicodedata
from pathlib import Path

ARQ = "ficha_promessa.json"
MAX_ITENS, MAX_BUSCAS, MAX_CONFUNDE = 14, 3, 8
GENERICAS = {"city", "town", "village", "aerial", "cinematic", "drone", "footage", "video", "videos", "travel", "tour", "walk",
             "walking", "street", "streets", "life", "people", "view", "views", "beautiful", "amazing", "nature", "landscape",
             "documentary", "vlog", "best", "with", "from", "that", "this", "ancient", "4k", "8k", "hd", "uhd", "relaxing",
             "music", "country", "world", "places", "place", "visit", "trip", "guide", "things", "inside", "real", "daily",
             "cidade", "vista", "aerea", "viagem", "passeio", "centro", "bairro", "brasil", "brazil"}


def norm(s):
    """Sem acento, minusculo, so letras e numeros: 'Goiânia' == 'goiania'."""
    s = str(s or "")
    if _latino(s):
        s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    return " ".join(re.findall(r"\w+", s.lower()))


def _latino(s):
    """Nome em alfabeto latino (com acentos): pode tirar acento. Cirilico/arabe/etc. ficam como estao."""
    return all(ord(c) < 0x250 or not c.isalpha() for c in str(s))


def contem(texto, grafias):
    """Algum dos nomes aparece no texto como palavra inteira (sem acento, sem caixa)."""
    t = f" {norm(texto)} "
    for g in grafias or ():
        n = norm(g)
        if len(n) >= 3 and f" {n} " in t:
            return True
        if len(n) >= 6 and " " not in n and not _latino(g) and f" {n[:-2]}" in t:   # cirilico etc.: o nome declinado
            return True                                                             # ("Комори" -> "у Коморах")
    return False


def _le(p, padrao=""):
    try:
        return Path(p).read_text(encoding="utf-8")
    except OSError:
        return padrao


def contexto(work, raiz):
    """(titulo, texto curto) do video: titulo + descricao + lista + capitulos do roteiro de origem; '' quando nao ha."""
    try:
        ped = json.loads(_le(Path(work).parent / "pedido.json", "{}") or "{}")
    except ValueError:
        ped = {}
    titulo = str(ped.get("titulo") or ped.get("nome") or "").strip()
    partes = []
    pasta = Path(raiz) / "dados" / "roteirista" / "saida" / Path(str(ped.get("roteiro_dir") or "_nenhum")).name
    if pasta.is_dir():
        try:
            titulo = str(json.loads(_le(pasta / "meta.json", "{}")).get("title") or titulo)
        except ValueError:
            pass
        desc = _le(pasta / "descricao.md")
        desc = re.split(r"\n\s*(SOURCES|FONTES|FUENTES|SOURCES:|QUELLEN|FONTI)\b", desc, maxsplit=1, flags=re.I)[0]
        if desc.strip():
            partes.append("DESCRIPTION:\n" + desc.strip()[:2500])
        try:
            lista = json.loads(_le(pasta / "lista.json", "{}") or "{}")
            itens = [str(x.get("nome") or "") for x in lista.get("itens") or [] if x.get("nome")]
            if itens:
                partes.append("LIST ITEMS (the video's promise, each must be shown): " + "; ".join(itens[:40]))
        except (ValueError, AttributeError):
            pass
        caps = re.findall(r"^#{1,3}\s*(.+?)\s*(?:\(\d+ \w+\))?\s*$", _le(pasta / "capitulos.md"), flags=re.M)
        if caps:
            partes.append("CHAPTERS: " + " | ".join(c.strip() for c in caps[:20]))
    if not partes:                                        # sem roteiro de origem: o comeco da narracao
        rot = _le(Path(work).parent / "roteiro.txt")
        if rot.strip():
            partes.append("START OF THE NARRATION:\n" + rot.strip()[:1500])
    return titulo, "\n\n".join(partes)


PEDIDO = """You prepare the B-ROLL SEARCH for a documentary video. The viewer clicked because of the TITLE; the footage must
deliver exactly that promise. Read the title and the context (NOT the full script) and answer ONE JSON object:
{{
 "promessa": "<one short English sentence: what the viewer expects to SEE>",
 "lugar": {{"nome": "<the main real place, exact spelling>", "regiao": "<state/region>", "pais": "<country>",
           "grafias": ["<every spelling a YouTube title may use: with/without accents, English and local names>"]}} or null,
 "idioma_local": "<ISO code of the language people speak in that place, e.g. pt, es, en>",
 "itens": [{{"nome": "<a concrete thing the video promises to show: a named place, landmark, district, person, object, event>",
            "tipo": "lugar|pessoa|objeto|evento|outro", "grafias": ["..."],
            "buscas": ["<YouTube search in the LOCAL language for real footage of it>", "<the same in English>"]}}],
 "buscas_gerais": ["<2-4 YouTube searches for real footage of the main subject: local language AND English, e.g. 'Goiânia vista aérea', 'Goiania Brazil drone 4k'>"],
 "confunde": ["<places/things a careless editor would show by mistake: neighbouring cities, the country's other famous city, a similar landmark>"]
}}
Rules: "lugar" is null when the video is not about one real place. LANGUAGE OF THE SEARCHES: English, plus the language in
which people of THAT place title their own YouTube videos (Goiânia -> Portuguese, Johannesburg -> English only, Kyoto ->
Japanese); never the language of these instructions or of the narration unless it is that language. Names are short proper
names ("Sandton", "Praça Cívica"), not descriptions; "confunde" holds names only (max 5 words each) and NEVER a district, suburb or landmark of the place itself (Soweto is part
of Johannesburg: not "confunde"). "itens" up to {MAX_ITENS}, the most important first; include
famous landmarks of the place even if the context only implies them (a city video promises its skyline, its famous squares,
parks, stadium, streets). Searches ask for REAL footage (drone, walking tour, street view, aerial, archive), never for
lists, news desks or talking heads. Never invent names.

TITLE: {TITULO}

{CTX}
"""


def _lista_str(v, n, maxlen=90):
    out = []
    for x in v if isinstance(v, list) else []:
        s = " ".join(str(x or "").split())[:maxlen]
        if s and s not in out:
            out.append(s)
    return out[:n]


def limpa(o):
    """A resposta da IA -> ficha segura (so campos e tamanhos conhecidos)."""
    if not isinstance(o, dict):
        return {}
    f = {"promessa": " ".join(str(o.get("promessa") or "").split())[:240],
         "idioma_local": re.sub(r"[^a-z]", "", str(o.get("idioma_local") or "").lower())[:3],
         "buscas_gerais": _lista_str(o.get("buscas_gerais"), 4, 80),
         "confunde": _lista_str(o.get("confunde"), MAX_CONFUNDE, 80), "lugar": None, "itens": []}
    lg = o.get("lugar")
    if isinstance(lg, dict) and str(lg.get("nome") or "").strip():
        nome = " ".join(str(lg["nome"]).split())[:80]
        f["lugar"] = {"nome": nome, "regiao": " ".join(str(lg.get("regiao") or "").split())[:60],
                      "pais": " ".join(str(lg.get("pais") or "").split())[:60],
                      "grafias": _lista_str([nome] + (lg.get("grafias") if isinstance(lg.get("grafias"), list) else []), 8, 60)}
    for it in o.get("itens") if isinstance(o.get("itens"), list) else []:
        if not isinstance(it, dict) or not str(it.get("nome") or "").strip():
            continue
        nome = " ".join(str(it["nome"]).split())[:80]
        tipo = str(it.get("tipo") or "outro").strip().lower()
        f["itens"].append({"nome": nome, "tipo": tipo if tipo in ("lugar", "pessoa", "objeto", "evento", "outro") else "outro",
                           "grafias": _lista_str([nome] + (it.get("grafias") if isinstance(it.get("grafias"), list) else []), 6, 60),
                           "buscas": _lista_str(it.get("buscas"), MAX_BUSCAS, 80)})
        if len(f["itens"]) >= MAX_ITENS:
            break
    meus = [g for e in ([f["lugar"]] if f["lugar"] else []) + f["itens"] for g in e["grafias"]]
    f["confunde"] = [c for c in f["confunde"] if not contem(c, meus)]   # um bairro do proprio lugar nunca e "outro lugar"
    return f if (f["promessa"] or f["lugar"] or f["itens"]) else {}


def ficha(work, raiz, ask, log=print):
    """A ficha do video (guardada em <work>/ficha_promessa.json: uma retomada nao pergunta de novo). {} quando nao deu."""
    p = Path(work) / ARQ
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8")) or {}
        except ValueError:
            pass
    try:
        titulo, ctx = contexto(work, raiz)
        if not titulo and not ctx:
            return {}
        o = ask(PEDIDO.format(TITULO=titulo or "(none)", CTX=ctx or "", MAX_ITENS=MAX_ITENS))
        f = limpa(o)
        if not f:
            log("  promessa: a IA não devolveu a ficha — a busca segue como antes")
            return {}
        f["titulo"] = titulo
        p.write_text(json.dumps(f, ensure_ascii=False, indent=1), encoding="utf-8")
        lg = f.get("lugar") or {}
        log(f"  promessa: {f['promessa'][:120]}" + (f" · lugar: {lg.get('nome')}" if lg else "")
            + f" · {len(f['itens'])} itens · confunde: {', '.join(f['confunde'][:4]) or '-'}")
        return f
    except Exception as e:                                   # noqa: BLE001 - blindagem: sem ficha, tudo como antes
        log(f"  promessa: {type(e).__name__} {str(e)[:120]} — a busca segue como antes")
        return {}


def para_o_plano(f):
    """Bloco curto para o pedido do plano: a IA cria assuntos para o que a promessa pede (sem engessar o resto)."""
    if not f:
        return ""
    lg = f.get("lugar") or {}
    linhas = [f"\nTHE VIDEO'S PROMISE (from its title and description): {f.get('promessa') or ''}"]
    if lg:
        linhas.append(f"- Main real place: {lg['nome']}, {lg.get('regiao') or ''}, {lg.get('pais') or ''}. Its subjects are "
                      f"\"lugar\": true and their \"yt\" names it exactly (\"{lg['nome']} ... drone\").")
    if f.get("itens"):
        linhas.append("- Things the viewer expects to see (create a subject for each one the narration mentions, with its exact "
                      "name in \"desc\"/\"yt\"; when a sentence mentions it, that block shows it): "
                      + "; ".join(it["nome"] for it in f["itens"]))
    if f.get("confunde"):
        linhas.append("- NEVER show instead: " + "; ".join(f["confunde"]) + ".")
    linhas.append("- This guides the pictures only; follow the narration for everything else.\n")
    return "\n".join(linhas)


def entradas(f):
    """[(nome, grafias, buscas, e_lugar)] do lugar principal e dos itens."""
    out = []
    lg = (f or {}).get("lugar")
    if lg:
        out.append((lg["nome"], lg.get("grafias") or [lg["nome"]], list((f or {}).get("buscas_gerais") or []), True))
    for it in (f or {}).get("itens") or []:
        out.append((it["nome"], it.get("grafias") or [it["nome"]], it.get("buscas") or [], it.get("tipo") == "lugar"))
    return out


def _txt(aid, s):
    return " ".join([str(aid).replace("_", " "), str(s.get("desc") or ""), str(s.get("yt") or ""), str(s.get("foto") or "")])


def do_assunto(aid, s, f):
    """As entradas da ficha que este assunto mostra (o nome aparece no id, desc, yt ou foto), a mais especifica primeiro.
    Um assunto marcado "lugar" sem nome nenhum fica com o lugar principal."""
    s = s or {}
    todas = entradas(f)
    achou = [e for e in todas if contem(_txt(aid, s), e[1])]
    if not achou and s.get("lugar") and (f or {}).get("lugar"):
        achou = [todas[0]]
    principal = todas[0] if (f or {}).get("lugar") and todas else None
    return [e for e in achou if e is not principal] + [e for e in achou if e is principal]


PONTOS = {"south", "north", "east", "west", "new", "old", "great", "upper", "lower", "central", "saint", "city", "county",
          "province", "district", "national", "republic", "the", "western", "eastern", "northern", "southern"}


def nomes_proprios(aid, s, f):
    """Nomes proprios da busca do proprio assunto ("Soweto", "Moroka"), sem o pais e sem o que se confunde: um bairro
    citado pela narracao vale como o lugar certo."""
    fora = palavras_chave(" ".join([(f.get("lugar") or {}).get("pais") or ""] + list(f.get("confunde") or [])))
    out = []
    for w in re.findall(r"\b[A-ZÀ-Þ][\wÀ-ÿ'-]{3,}", str((s or {}).get("yt") or "")):
        n = norm(w)
        if n not in GENERICAS and n not in PONTOS and n not in fora and not n.isdigit() and w not in out \
                and n in norm(str(aid).replace("_", " ")).split():        # so o nome que o proprio assunto leva no id
            out.append(w)
    return out[:4]


def _citados(aid, s, f):
    """O lugar principal / itens-lugar da ficha que o assunto cita pelo nome (ou o principal, se ele e "lugar" sem nome)."""
    if (s or {}).get("analogia") or not f or not f.get("lugar"):
        return []                                  # 29/nov: so trava quando o VIDEO e sobre um lugar real ("Bancas de camelo" nao e)
    citados = [e for e in entradas(f) if e[3] and contem(_txt(aid, s or {}), e[1])]
    if not citados and (s or {}).get("lugar") and f.get("lugar"):
        citados = [entradas(f)[0]]
    return citados


def _grafias(aid, s, f, citados):
    g = []
    for e in citados:
        g += [x for x in e[1] if x not in g]
    return g + [x for x in nomes_proprios(aid, s, f) if not contem(x, g)]


def trava(aid, s, f):
    """Grafias que a filmagem deste assunto TEM de citar no titulo; [] = sem trava (assunto livre, como antes).
    Trava FORTE so para o que e o lugar da promessa: assunto marcado "lugar" ou "tema" que cita o lugar/um item-lugar
    da ficha (ou "lugar" sem nome = o lugar principal). Objeto, pessoa, analogia, generico: livres."""
    s = s or {}
    if not (s.get("lugar") or s.get("tema")):
        return []
    c = _citados(aid, s, f)
    return _grafias(aid, s, f, c) if c else []


def prefere(aid, s, f):
    """Trava LEVE: assunto comum que cita o lugar pelo nome (o caminhao de lixo DE Joanesburgo). A filmagem com o nome
    vem primeiro, mas sem ela vale a de sempre (nao engessa)."""
    s = s or {}
    if trava(aid, s, f):
        return []
    c = _citados(aid, s, f)
    return _grafias(aid, s, f, c) if c else []


def buscas_extra(aid, s, f, n=3):
    """Buscas a mais para o assunto, tiradas da ficha (idioma local + ingles), sem repetir a busca do proprio assunto."""
    ja = norm((s or {}).get("yt") or "")
    out = []
    for e in do_assunto(aid, s, f):
        for q in e[2]:
            if norm(q) != ja and q not in out:
                out.append(q)
    return out[:n]


def palavras_chave(texto):
    """Palavras que identificam um assunto (sem as genericas: 'city', 'aerial', 'cinematic'...)."""
    return {w for w in re.findall(r"[a-z]{4,}", norm(texto))} - GENERICAS


def cobertura(B, duracoes, bl, ids_lugar, fotos_lugar, h, palavras_por_s=2.75):
    """Quanto do tempo do video mostra midia REAL do lugar/itens prometidos (filmagem aprovada pela trava ou foto real do
    assunto travado). Devolve {"total": %, "hook": %, "segundos": s}."""
    tot = hook = seg_t = seg_h = 0.0
    for i, b in enumerate(B):
        d = (duracoes[i] if duracoes and i < len(duracoes) else len(bl[i].split()) / palavras_por_s) if i < len(bl) else 0
        itens = []
        if b.get("seq"):
            for it in b["seq"]:
                itens.append(("clip", it["clip"][0][0]) if it.get("clip") else ("img", it.get("img")))
        elif b.get("clip"):
            itens = [("clip", c[0]) for c in b["clip"]]
        elif b.get("k") == "cena":
            itens = [("img", b.get("img"))]
        if not itens:                              # grafico/cartao: nao conta (nao e filmagem nem foto)
            continue
        ok = sum(1 for k, v in itens if (k == "clip" and v in ids_lugar) or (k == "img" and v in fotos_lugar)) / len(itens)
        tot += d * ok
        seg_t += d
        if i < h:
            hook += d * ok
            seg_h += d
    return {"total": round(100 * tot / seg_t) if seg_t else 0, "hook": round(100 * hook / seg_h) if seg_h else 0,
            "segundos": round(tot)}
