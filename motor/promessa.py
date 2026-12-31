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
 "tema": "<the TITLE'S THEME, copied with the title's OWN WORDS (no synonyms, nothing added): the main subject - remove it and the
          title is left with a HOLE. e.g. 'Indian Food', 'Bass Boat', 'Fishing Boats', 'Sutherland'>",
 "subtema": "<the SUBTHEME, also with the title's own words: the specific thing said ABOUT the theme, one step below it (often a
             place, a time, a change) - e.g. 'Took Over Toronto', 'Nobody Buys ... Anymore', 'Disappearing in Alaska'.
             Everything else is only the title's STRUCTURE ('How', 'Why ... Are', '7 Reasons', 'What Happened to') and is left out>",
 "assunto_principal": "<the same as tema>",
 "tema_e_pessoa": <true when the THEME is a named real PERSON (an athlete, actor, politician, businessperson...) - "Harry Kane lehnte
                  100 Millionen ab" -> true; false for places, things, groups, companies or a person that is not the title's subject.
                  When true, the FIRST item of "itens" is that person, tipo "pessoa", with the spellings of the name>",
 "identidade": "<only when tema_e_pessoa: who this person is, so that nobody with the SAME NAME is shown by mistake:
                nationality, profession, clubs. e.g. 'Spanish football manager and former player, PSG and Barcelona'>",
 "contexto_nome": ["<only when tema_e_pessoa: 6-15 single words or short names that appear in the title, description or
                   category of a real photo of THIS person and not of a namesake, in English and local languages:
                   sport/profession, clubs, leagues, teams, works. e.g. football, futbol, PSG, Barcelona, Sporting Gijon>"],
 "lugar_e_cenario": <true when the place is part of the SUBTEMA (swap Toronto for London and the video's theme stays: "How Indian
                     Food Took Over Toronto", "Why Fishing Boats Are Disappearing in Alaska" -> true); false when the place IS the TEMA (remove it and nothing is left: "How People
                     Live in Sutherland", "Ireland's Wild Atlantic Way") or when there is no place>,
 "palavras_assunto": ["<6-15 short English keywords for the THING itself, as it looks on camera, e.g. food, restaurant, curry,
                       kitchen, cooking, dish, biryani. NEVER a place, street, district, city, nationality, ethnic group or
                       community name (not 'Little India', not 'South Asian', not 'Indian'): those are the setting>"],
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
of Johannesburg: not "confunde"). "itens" up to {MAX_ITENS}, the most important first. When the place
ITSELF is the subject, include its famous landmarks even if the context only implies them (a city video promises its skyline, its
famous squares, parks, stadium, streets). When the place is only the SETTING ("lugar_e_cenario": true), the items are the main
subject's own things (dishes, restaurants, markets, shops, people, events named in the context), NEVER the skyline, generic
landmarks or drone views of the city. Searches ask for REAL footage (drone, walking tour, street view, aerial, archive), never for
lists, news desks or talking heads, EXCEPT for a person who is the theme (then interviews, press conferences, matches, training
and archive photos of THEM are the footage). Never invent names.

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
         "confunde": _lista_str(o.get("confunde"), MAX_CONFUNDE, 80), "lugar": None, "itens": [],
         "assunto_principal": " ".join(str(o.get("tema") or o.get("assunto_principal") or "").split())[:80],
         "subtema": " ".join(str(o.get("subtema") or "").split())[:100],
         "palavras_assunto": [w for w in _lista_str(o.get("palavras_assunto"), 20, 30) if norm(w)]}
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
    tema = f["assunto_principal"]                  # 21/dez: a ficha do Kane nao listou a pessoa -> toda a logica de protagonista ficava desligada
    if o.get("tema_e_pessoa") is True and tema:
        tw = set(norm(tema).split())
        reais = [it for it in f["itens"] if it["tipo"] == "pessoa" and norm(it["nome"]) != norm(tema)
                 and set(norm(it["nome"]).split()) <= tw]          # "Alex Rodriguez" dentro de "Alex Rodriguez's MASSIVE Miami Empire"
        if reais:                                                  # a IA pos a frase do titulo como "pessoa": fica so o nome de verdade
            f["itens"] = [it for it in f["itens"] if not (it["tipo"] == "pessoa" and norm(it["nome"]) == norm(tema))]
            tema = f["assunto_principal"] = reais[0]["nome"]
        elif not any(it["tipo"] == "pessoa" and norm(it["nome"]) == norm(tema) for it in f["itens"]):
            f["itens"].insert(0, {"nome": tema, "tipo": "pessoa", "grafias": [tema], "buscas": []})
            f["itens"] = f["itens"][:MAX_ITENS]
    f["tema_e_pessoa"] = bool(o.get("tema_e_pessoa") is True and tema)
    f["identidade"] = " ".join(str(o.get("identidade") or "").split())[:160]
    f["contexto_nome"] = _lista_str(o.get("contexto_nome"), 20, 40)
    meus = [g for e in ([f["lugar"]] if f["lugar"] else []) + f["itens"] for g in e["grafias"]]
    f["confunde"] = [c for c in f["confunde"] if not contem(c, meus)]
    f["lugar_e_cenario"] = bool(o.get("lugar_e_cenario") is True and f["lugar"] and f["palavras_assunto"])
    if f["lugar_e_cenario"]:                       # 8/dez: no place name counts as a word of the subject (Gerrard Street,
        lugares = [f["lugar"]] + [it for it in f["itens"] if it["tipo"] == "lugar"]   # Little India: the setting, not the food)
        pl = {w for e in lugares for g in e["grafias"] for w in norm(g).split()}
        f["palavras_assunto"] = [w for w in f["palavras_assunto"] if not (set(norm(w).split()) & pl)
                                 and not re.search(r"\b(asian|indian|african|american|european|arab|latino|community|people|"
                                                   r"immigrants?|street|district|neighbou?rhood|town|city)\b", norm(w))]
        f["lugar_e_cenario"] = bool(f["palavras_assunto"])   # um bairro do proprio lugar nunca e "outro lugar"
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
            + (f" · tema: {f['assunto_principal']}" if f.get("assunto_principal") else "")
            + (f" · subtema: {f['subtema']}" if f.get("subtema") else "")
            + (" (o lugar está no subtema: é só o cenário)" if f.get("lugar_e_cenario") else "")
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
    if f.get("assunto_principal") and f.get("subtema"):            # 8/dez: tema x subtema (the student's rule)
        linhas.append(f"- THEME (never leaves the screen for long: it is what the viewer clicked for): {f['assunto_principal']}. "
                      f"SUBTHEME (the specific angle inside it): {f['subtema']}. Most pictures show the theme; the subtheme "
                      "gives them context, it does not replace them.")
    if cenario(f):
        linhas.append(f"- The video is about {f.get('assunto_principal') or 'its subject'}; {lg.get('nome')} is only the SETTING. "
                      "Most pictures show the main subject itself (its things, people at work, close-ups), in that place when "
                      "the sentence names a place. Generic city pictures (skyline, drone, downtown, walking tours) only where "
                      "the narration talks about the city itself, never as filler. The main subject's own things (a dish, "
                      "cooking, a product) look the same in any decade: mark those subjects \"atemporal\": true.")
    if protagonista(f):
        n = protagonista(f)[0]
        if f.get("identidade"):
            n = f"{n} ({f['identidade']}; never another person with the same name)"
        linhas.append(f"- PROTAGONIST: {n}. The viewer clicked to SEE this person. Create SEVERAL different subjects showing them "
                      f"(playing or working, interview, press conference, celebration, signing, with family, off the job, earlier "
                      f"career, photos), each with \"{n}\" in \"desc\", \"yt\" and \"foto\". Every sentence about what they did, "
                      f"earned, chose, said or how they live uses one of these subjects: at least half of all scenes and most of the "
                      f"hook. Generic b-roll only for a specific object or place; NEVER a stranger standing in for them "
                      f"(no anonymous athlete, family or businessman as if it were {n}).")
    loc = (f.get("idioma_local") or "").lower()
    if loc and loc != "en":
        linhas.append(f"- LANGUAGE OF THE \"yt\" SEARCHES: write each one the way people in the '{loc}' language title "
                      f"their own YouTube videos (plain words, no 'cinematic 4k' filler) when the subject is local or a local person; "
                      f"English only for generic objects. Never mix the country name into a person's search.")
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


def _citados(aid, s, f, forte=False):
    """O lugar principal / itens-lugar da ficha que o assunto cita pelo nome (ou o principal, se ele e "lugar" sem nome)."""
    if (s or {}).get("analogia") or not f or not f.get("lugar"):
        return []                                  # 29/nov: so trava quando o VIDEO e sobre um lugar real ("Bancas de camelo" nao e)
    todas = entradas(f)
    citados = [e for e in todas if e[3] and contem(_txt(aid, s or {}), e[1])]
    if not citados and (s or {}).get("lugar") and f.get("lugar"):
        citados = [todas[0]]
    if forte and cenario(f):                       # 8/dez: the place is only the setting - the city alone never locks
        citados = [e for e in citados if e is not todas[0]]       # (named streets, restaurants, markets still do)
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
    c = _citados(aid, s, f, forte=True)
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
    todas = entradas(f)
    for e in do_assunto(aid, s, f):
        if cenario(f) and todas and e is todas[0] and not generico(aid, s, f):
            continue                               # 8/dez: the city's drone searches only for the city's own subject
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


# 8/dez: ASSUNTO x CENARIO. "How Indian Food Took Over Toronto" is about FOOD; Toronto is the setting. The ficha read it as a
# city video: 30 subjects locked to Toronto footage, 63 extra city searches, and 78% of the footage was streets and drones while
# the dishes got 16 s. Now the ficha says when the place is only the setting; then the video's quota goes first to the main
# subject, the city alone never locks a subject, and generic city footage (skyline, drone, walking tour) is never filler.
CIDADE = {"skyline", "drone", "aerial", "cityscape", "downtown", "timelapse", "panorama", "panoramic", "citywide", "4k", "8k",
          "walking", "walk", "tour", "streets", "neighbourhood", "neighborhood", "neighbourhoods", "neighborhoods"}


def cenario(f):
    """True when the place of the ficha is only the SETTING of the video (the subject is a thing/activity there)."""
    return bool((f or {}).get("lugar_e_cenario") and (f or {}).get("lugar") and (f or {}).get("palavras_assunto"))


def _palavras(aid, s):
    return set(norm(_txt(aid, s or {})).split())


def generico(aid, s, f):
    """A generic picture of the setting city (skyline, drone, downtown, walking tour) - only in setting mode."""
    if not cenario(f):
        return False
    s = s or {}
    lg = f["lugar"]
    t = _txt(aid, s)
    if not (contem(t, lg.get("grafias") or [lg["nome"]]) or s.get("lugar")):
        return False
    if any(e[3] and contem(t, e[1]) for e in entradas(f)[1:]):
        return False                               # a named street/market/restaurant of the story is not "generic"
    return bool(_palavras(aid, s) & CIDADE)


def protagonista(f):
    """14/dez: a pessoa que da nome ao titulo (item "pessoa" da ficha citado nele). (nome, grafias) ou None."""
    titulo = (f or {}).get("titulo") or ""
    for it in (f or {}).get("itens") or []:
        if it.get("tipo") == "pessoa" and contem(titulo, it.get("grafias") or [it["nome"]]):
            return it["nome"], it.get("grafias") or [it["nome"]]
    return None


def e_ela(texto, f):
    """31/dez: homonimo (o cantor Luis Enrique no video do treinador). A foto que traz o nome so vale se o titulo,
    a descricao ou as categorias tambem falam do mundo dela (profissao, clube...). Sem contexto na ficha, passa."""
    p = protagonista(f)
    termos = (f or {}).get("contexto_nome") or []
    if not p or not termos:
        return True
    t = norm(texto)
    for g in p[1]:                                   # o proprio nome nao conta como contexto
        t = t.replace(norm(g), " ")
    return any(re.search(r"(?<![a-z0-9])" + re.escape(norm(w)) + r"(?![a-z0-9])", t) for w in termos if norm(w))


def outro_homonimo(c, f):
    """A foto candidata traz o nome da pessoa do titulo mas nada que mostre que e ela."""
    p = protagonista(f)
    if not p:
        return False
    texto = f"{c.get('titulo') or c.get('title') or ''} | {c.get('sobre') or ''}"
    sobrenome = norm(p[0].replace(" Jr.", "").replace(" Sr.", "")).split()[-1]
    if sobrenome not in norm(texto) or not f.get("contexto_nome"):
        return False
    inteiros = [norm(g) for g in p[1] if " " in g.strip()]         # "Enrique II", "Enrique Cerezo": nao e Luis Enrique
    if inteiros and not any(g in norm(texto) for g in inteiros):
        return True
    return not e_ela(texto, f)


def mostra_pessoa(aid, s, f):
    """O assunto e a propria pessoa do titulo (o nome dela no id, na descricao ou na busca)."""
    p = protagonista(f)
    if not p or (s or {}).get("analogia"):
        return False
    cheios = [g for g in p[1] if " " in g] or p[1]          # o nome inteiro: "Soto" sozinho tambem e o irmao
    return contem(_txt(aid, s or {}), cheios)


def principal(aid, s, f):
    """A subject that shows the video's main subject itself (its words in id/desc/yt), not a generic city picture."""
    if not cenario(f) or (s or {}).get("analogia") or generico(aid, s, f):
        return False
    meus = _palavras(aid, s)
    return any(set(norm(w).split()) <= meus for w in f.get("palavras_assunto") or [])
