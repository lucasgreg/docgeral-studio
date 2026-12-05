# -*- coding: utf-8 -*-
"""vozes.py - the Fish Audio voice library of the studio screen: the public catalog, the account's own clones, making a
clone, and the Fish keys (status, add, remove). Standard library only (urllib); the key rotation comes from motor/fish.py.

    catalogo(lang="pt", busca="", genero="", pagina=1, por_pagina=60, tom="", forcar=False)   # lang "multi" = Multilingual
        -> {"vozes": [...], "total", "pagina", "paginas", "por_pagina", "lang", "origem", "completo", "quando"}
    idiomas()                                  -> {"idiomas": [{"nome", "cod"}, ...] ("multi" first), "tons": [...]}
    minhas()                                   -> {"vozes": [...], "total", "erros": [{"mascara", "erro"}]}
    criar_clone(nome, dados_audio, nome_arquivo, texto="", conta="")
                                               -> {"ok": True, "id", "titulo", "estado", "conta"} | {"erro"}
    chaves_status(testar_voz=True)             -> [{"mascara", "credito", "ok", "erro", "status", "msg"}]  (False = credit only)
    adicionar_chaves(texto)                    -> {"ok", "adicionadas", "repetidas", "invalidas", "total"} | {"erro"}
    remover_chave(mascara)                     -> {"ok", "removida", "total"} | {"erro"}

A voice is the screen's format: {"id", "nome", "lang", "blocos", "capa", "genero" ("m"|"f"|""), "tags" (3), "langs",
"usos", "amostra", "autor"} plus "multi": True when Fish tags it Multilingual (clones add "conta", "estado", "clone").

Measured 27/set/2026 (GET, read only):
  * the language filter is `language=<2-letter code>` (the lab's rule): pt/en/de/ja each answer total 1000 (Fish's cap:
    10 pages of 100), every item carrying that language; an unknown code answers 0. "multi" = `tag=Multilingual` (162).
  * `title=<text>` searches by name (case-insensitive); `self=true` lists the key's own account (its clones).
  * the catalog answers without a key too (used when no key is saved); a private clone answers 403 to any other
    account's key: every key is a separate account, so a clone only speaks through the key that made it ("conta").
Cache: dados/cache_vozes/<one file per query>, 24 h (a partial list 10 min); when Fish fails the old file is served.
No key is ever returned, logged or put in a message: only masks (abcd…wxyz).
"""
import hashlib
import http.client
import json
import mimetypes
import os
import re
import sys
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent
if str(RAIZ / "motor") not in sys.path:
    sys.path.insert(0, str(RAIZ / "motor"))
import base  # noqa: E402  (base.troca: the file swap that waits when Windows refuses)
import fish  # noqa: E402  (the key list, the rotation pool, the mask and the real probe of one key)

API = "https://api.fish.audio"             # FISH_API_BASE (env) or api=... point it elsewhere (tests)
CAPAS = "https://public-platform.r2.fish.audio/"
CHAVES_F = RAIZ / "dados" / "chaves.json"
CACHE = RAIZ / "dados" / "cache_vozes"
TTL_S = 24 * 3600                          # a complete list is served from disk for 24 h
TTL_PARCIAL_S = 10 * 60                    # a list with missing pages only 10 min (then Fish is asked again)
PAGINA_FISH = 100                          # Fish: page_size max 100, 10 pages per query (it stops at 1000)
PAGINAS_MAX = 10
PARALELO = 10                              # the 10 pages of a query asked together (measured: fastest, no 429)
TIMEOUT = 30
TIMEOUT_CLONE = 180
ESFRIA_S = 20                              # a key that answered 429/5xx rests this long (as in fish.py)
AUDIO_MIN, AUDIO_MAX = 4 * 1024, 50 * 1024 * 1024
EXT_AUDIO = {".mp3", ".wav", ".m4a", ".mp4", ".aac", ".ogg", ".oga", ".opus", ".flac", ".webm", ".wma", ".aiff", ".aif"}
FORA = {"male", "female", "young", "middle-aged", "old", "multilingual", "clone"}   # not shown as a voice's 3 tags
# 27/set: students' NEW Fish keys were refused here. The rule was "32 hex, lowercased" (taken from the owner's 4 keys),
# but the Fish never published a key format (docs.fish.audio: create a key, send it as "Bearer"). Any token that COULD be
# a key (16-256 letters, digits, - _ .) is taken AS IS (case kept) and the Fish itself says if it works (_credito).
RX_CHAVE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\-.]{15,255}$")
_RUIDO = {"bearer", "fish_api_key", "fish_api_keys", "api_key", "api-key", "apikey", "key", "chave", "token",
          "authorization"}

_IDIOMAS_TXT = (
    "pt:Português|en:Inglês|es:Espanhol|af:Africâner|sq:Albanês|de:Alemão|am:Amárico|hy:Armênio|as:Assamês|az:Azeri|"
    "eu:Basco|ba:Basquir|bn:Bengali|be:Bielorrusso|my:Birmanês|br:Bretão|bs:Bósnio|bg:Búlgaro|kn:Canarês|ca:Catalão|"
    "kk:Cazaque|zh:Chinês|si:Cingalês|ko:Coreano|ht:Crioulo haitiano|hr:Croata|ku:Curdo|da:Dinamarquês|sk:Eslovaco|"
    "sl:Esloveno|eo:Esperanto|et:Estoniano|fo:Feroês|tl:Filipino (Tagalo)|fi:Finlandês|fr:Francês|gl:Galego|"
    "cy:Galês|ka:Georgiano|el:Grego|gu:Guzerate|he:Hebraico|hi:Hindi|nl:Holandês|hu:Húngaro|id:Indonésio|yo:Iorubá|"
    "ga:Irlandês|is:Islandês|it:Italiano|yi:Iídiche|ja:Japonês|jv:Javanês|km:Khmer|lo:Laosiano|la:Latim|lv:Letão|"
    "lt:Lituano|lb:Luxemburguês|mk:Macedônio|ml:Malaiala|ms:Malaio|mg:Malgaxe|mt:Maltês|mi:Maori|mr:Marati|"
    "mn:Mongol|ne:Nepalês|no:Norueguês|oc:Occitano|or:Oriá|ps:Pachto|pa:Panjabi|fa:Persa|pl:Polonês|"
    "rw:Quiniaruanda|ky:Quirguiz|ro:Romeno|ru:Russo|sd:Sindi|so:Somali|sw:Suaíli|sv:Sueco|sa:Sânscrito|sr:Sérvio|"
    "th:Tailandês|cs:Tcheco|bo:Tibetano|tr:Turco|ta:Tâmil|te:Télugo|uk:Ucraniano|ug:Uigur|ur:Urdu|uz:Uzbeque|"
    "vi:Vietnamita|xh:Xhosa|sn:Xona|zu:Zulu|ar:Árabe")
IDIOMAS = [{"nome": n, "cod": c} for c, n in (p.split(":", 1) for p in _IDIOMAS_TXT.split("|"))]
MULTI = {"nome": "Multilíngue (fala vários idiomas)", "cod": "multi"}
TONS = [
    {"nome": "Qualquer tom", "tags": []},
    {"nome": "Sombrio / Sério", "tags": ["authoritative", "dark", "deep", "grave", "serious", "somber"]},
    {"nome": "Calmo / Suave", "tags": ["calm", "gentle", "relaxed", "smooth", "soft", "soothing", "warm"]},
    {"nome": "Dramático / Cinemático", "tags": ["cinematic", "dramatic", "emotional", "epic", "intense"]},
    {"nome": "Enérgico", "tags": ["dynamic", "energetic", "excited", "lively", "upbeat"]},
    {"nome": "Narração / Documentário", "tags": ["announcer", "documentary", "narration", "narrator", "storytelling"]},
    {"nome": "Profissional", "tags": ["authoritative", "clear", "confident", "formal", "professional"]},
]

_LOCK_CHAVES = threading.Lock()
_LOCK_TRAVAS = threading.Lock()
_TRAVAS = {}                                # one lock per cache file: two screens asking the same list fetch it once
_MEM = {}                                   # cache file -> ((mtime, size), parsed): paging never re-reads the disk


class _Morta(Exception):     # 401 / 402 / 403: this key is out for this call
    pass


class _Limite(Exception):    # 429 / 5xx: the key rests, another one tries
    pass


# ── small helpers ─────────────────────────────────────────────────────────────────────────────────────
def _api(api=None):
    return (api or os.environ.get("FISH_API_BASE") or API).rstrip("/")


def _sem_acento(s):
    return "".join(c for c in unicodedata.normalize("NFD", str(s or "")) if unicodedata.category(c) != "Mn").lower()


def _int(v, padrao, lo, hi):
    try:
        return max(lo, min(hi, int(v)))
    except (TypeError, ValueError):
        return padrao


def _chaves():
    """The saved Fish keys (dados/chaves.json, field "fish", comma separated); the environment when the file has none."""
    try:
        d = json.loads(CHAVES_F.read_text(encoding="utf-8-sig"))
        ks = fish._lista(str(d.get("fish") or "")) if isinstance(d, dict) else []
    except (OSError, ValueError):
        ks = []
    return ks or fish._lista(os.environ.get("FISH_API_KEYS") or os.environ.get("FISH_API_KEY") or "")


def _limpo(txt, chaves):
    """No key ever leaves in a message."""
    txt = str(txt or "")
    for k in chaves:
        if k:
            txt = txt.replace(k, fish._mascara(k))
    return txt


def _http(url, k="", dados=None, cabecalhos=None, timeout=TIMEOUT, metodo=None):
    h = {"Accept": "application/json", "User-Agent": "DocGeralStudio/1"}
    h.update(cabecalhos or {})
    if k:
        h["Authorization"] = "Bearer " + k
    req = urllib.request.Request(url, data=dados, headers=h, method=metodo)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            corpo = r.read()
    except urllib.error.HTTPError as e:
        try:
            txt = e.read().decode("utf-8", "replace")[:160]
        except Exception:                               # noqa: BLE001
            txt = ""
        msg = f"HTTP {e.code} {' '.join(txt.split())}".strip()
        if e.code in (401, 402, 403):
            raise _Morta(msg) from None
        if e.code == 429 or e.code >= 500:
            raise _Limite(msg) from None
        raise RuntimeError(msg) from None
    return json.loads(corpo.decode("utf-8")) if corpo.strip() else {}


def _rodizio(pool, fazer, tentativas=None, anonimo=False):
    """fazer(key) with the keys in turn -> (result, key). 401/402/403: the key leaves (this call); 429/5xx: it rests
    and the next one tries; network: try again. anonimo=True: with no live key, ask without one (the catalog allows)."""
    n = tentativas or max(3, 2 * len(pool.k))
    ultimo = "sem resposta da Fish"
    for t in range(n):
        k = pool.proxima()
        if k is None:
            if not anonimo:
                break
            k = ""
        try:
            return fazer(k), k
        except _Morta as e:
            ultimo = str(e)
            if not k:
                break
            pool.matar(k, ultimo[:60])
        except _Limite as e:
            ultimo = str(e)
            if k:
                pool.esfriar(k, ESFRIA_S)
            time.sleep(min(0.6 * (t + 1), 3))
        except (OSError, ValueError, http.client.HTTPException) as e:   # network, timeout, broken answer: again
            ultimo = f"{type(e).__name__}: {str(e)[:120]}"
            time.sleep(min(0.6 * (t + 1), 3))
    if pool.k and not pool.vivas():
        ultimo = f"a Fish recusou as chaves ({pool.resumo_mortas()})"
    raise RuntimeError(_limpo(ultimo, pool.k))


# ── the catalog ───────────────────────────────────────────────────────────────────────────────────────
def idiomas():
    """The language list of the screen ("multi" on top, then Portuguese...) and the tone chips."""
    return {"idiomas": [dict(MULTI)] + [dict(i) for i in IDIOMAS], "tons": [dict(t, tags=list(t["tags"])) for t in TONS]}


def _idioma(lang):
    """"pt", "PT-br", "Português" -> "pt"; "", "multi", "todos" -> "multi"; unknown -> None."""
    s = _sem_acento(str(lang or "").strip())
    if s in ("", "multi", "multilingual", "multilingue", "todos", "todas", "all", "auto"):
        return "multi"
    cod = re.split(r"[-_ ]", s, maxsplit=1)[0]
    for i in IDIOMAS:
        if cod == i["cod"] or s == _sem_acento(i["nome"]):
            return i["cod"]
    return None


def _genero(g):
    s = _sem_acento(str(g or "").strip())
    if s in ("m", "male", "masculino", "masculina", "homem", "masc"):
        return "m"
    if s in ("f", "female", "feminino", "feminina", "mulher", "fem"):
        return "f"
    return ""


def _tags_do_tom(tom):
    if isinstance(tom, (list, tuple, set)):
        return {str(t).strip().lower() for t in tom if str(t).strip()}
    s = str(tom or "").strip()
    for t in TONS:
        if _sem_acento(s) == _sem_acento(t["nome"]):
            return set(t["tags"])
    return {t.strip().lower() for t in s.split(",") if t.strip()}


def _voz(it, lang):
    """One Fish item -> the screen's voice ("_t" = every tag, kept for the filters, never returned)."""
    tags = [str(t) for t in (it.get("tags") or [])]
    tl = [t.lower() for t in tags]
    autor = it.get("author") or {}
    av = str(autor.get("avatar") or "")
    capa = (CAPAS + str(it["cover_image"]) if it.get("cover_image")
            else (CAPAS + av if av.startswith("avatars/") and av.count("/") == 1 else ""))
    langs = [str(x) for x in (it.get("languages") or [])]
    if lang != "multi":                                 # the language asked comes first
        langs = [lang] + [x for x in langs if x != lang]
    v = {"id": str(it["_id"]), "nome": str(it.get("title") or "?").strip()[:48], "lang": lang, "blocos": [lang],
         "capa": capa, "genero": "m" if "male" in tl else ("f" if "female" in tl else ""),
         "tags": [t for t, low in zip(tags, tl) if low not in FORA][:3],
         "langs": langs if lang == "multi" else langs[:4],
         "usos": int(it.get("task_count") or 0),
         "amostra": str(((it.get("samples") or [{}])[0] or {}).get("audio") or ""),
         "autor": str(autor.get("nickname") or "").strip()[:40], "_t": tl}
    if "multilingual" in tl:
        v["multi"] = True
        if lang != "multi":
            v["blocos"].append("multi")
    return v


def _converte(itens, lang, vistos=None):
    """Fish items -> voices, in Fish's order (score); no taken-down voice, no repeat (same id, or same title + author)."""
    out = []
    ids, ta = (vistos or (set(), set()))
    for it in itens:
        if not isinstance(it, dict) or not it.get("_id") or it.get("dmca_taken_down"):
            continue
        if it.get("state") and it.get("state") != "trained":
            continue
        chave_ta = (str(it.get("title") or "").strip().lower(), str((it.get("author") or {}).get("nickname") or "").lower())
        if it["_id"] in ids or chave_ta in ta:
            continue
        ids.add(it["_id"])
        ta.add(chave_ta)
        out.append(_voz(it, lang))
    return out


def _arquivo(lang, busca=""):
    if not busca:
        return CACHE / f"cat_{lang}.json"
    return CACHE / f"busca_{lang}_{hashlib.sha1(busca.lower().encode('utf-8')).hexdigest()[:16]}.json"


def _trava(nome):
    with _LOCK_TRAVAS:
        return _TRAVAS.setdefault(nome, threading.Lock())


def _le_cache(arq):
    """The cache file, parsed once and kept in memory while the file does not change (paging a 1000-voice list read
    and parsed the file every time: ~100 ms a page)."""
    try:
        st = arq.stat()
        mem = _MEM.get(str(arq))
        if mem and mem[0] == (st.st_mtime_ns, st.st_size):
            return mem[1]
        c = json.loads(arq.read_text(encoding="utf-8"))
        if isinstance(c, dict) and isinstance(c.get("vozes"), list) and float(c.get("t") or 0) > 0:
            _MEM[str(arq)] = ((st.st_mtime_ns, st.st_size), c)
            return c
    except (OSError, ValueError, TypeError):
        pass
    return None


def _grava_cache(arq, c):
    tmp = arq.with_name(f"{arq.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        arq.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(c, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        base.troca(tmp, arq)
    except OSError:                                   # a cache that cannot be written never stops the list
        try:
            tmp.unlink()
        except OSError:
            pass


def _pagina(api, pool, n, params):
    q = urllib.parse.urlencode({"page_size": PAGINA_FISH, "page_number": n, "sort_by": "score", **params})
    return _rodizio(pool, lambda k: _http(f"{api}/model?{q}", k), tentativas=max(3, len(pool.k) + 1), anonimo=True)[0]


def _baixa(api, params, pool, max_paginas=PAGINAS_MAX):
    """Every page of one query, all asked at once (measured 27/set: Fish takes ~6 s for page 1 of "en" alone; page 1
    first and then the rest took 11-14 s, the 10 pages together ~4-7 s; no 429 with 10 at once over 4 keys). Page 1
    failing = the query failing; pages past the end come back empty and cost ~0.3 s.
    -> (items in Fish's order, total Fish declared, complete?)"""
    with ThreadPoolExecutor(max_workers=max(1, min(PARALELO, max_paginas))) as ex:
        futuros = [ex.submit(_pagina, api, pool, n, params) for n in range(1, max_paginas + 1)]
        p1 = futuros[0].result()                        # raises: nothing came
        itens = list(p1.get("items") or [])
        total = int(p1.get("total") or 0)
        fim, falhas = len(itens) < PAGINA_FISH, 0
        for n, f in enumerate(futuros[1:], start=2):   # in page order: the score ranking stays
            try:
                pg = list(f.result().get("items") or [])
            except Exception:                           # noqa: BLE001 - a page that had voices makes the list partial
                if not fim and (n - 1) * PAGINA_FISH < (total or PAGINA_FISH * PAGINAS_MAX):
                    falhas += 1
                continue
            if not fim:
                itens += pg
                fim = len(pg) < PAGINA_FISH
    return itens, total, falhas == 0


def _consulta(lang, busca, forcar, api):
    """One query (language, or language + name search) from the cache or from Fish."""
    arq = _arquivo(lang, busca)
    with _trava(arq.name):
        velho = _le_cache(arq)
        if velho and not forcar:
            idade = time.time() - float(velho["t"])
            if idade < (TTL_S if velho.get("completo") else TTL_PARCIAL_S):
                return dict(velho, origem="cache")
        params = {"tag": "Multilingual"} if lang == "multi" else {"language": lang}
        if busca:
            params["title"] = busca
        chaves = _chaves()
        try:
            itens, total, completo = _baixa(_api(api), params, fish._Pool(chaves), 1 if busca else PAGINAS_MAX)
        except Exception as e:                          # noqa: BLE001 - Fish failed: the old list, if there is one
            motivo = _limpo(e, chaves)[:160]
            if velho:
                return dict(velho, origem="cache_velho",
                            aviso=f"a Fish não respondeu ({motivo}); mostrando a lista guardada em "
                                  f"{time.strftime('%d/%m %H:%M', time.localtime(float(velho['t'])))}")
            return {"vozes": [], "completo": False, "t": 0, "origem": "falhou",
                    "erro": f"não consegui a lista de vozes da Fish ({motivo})"}
        novo = {"t": time.time(), "lang": lang, "busca": busca, "completo": completo, "total_fish": total,
                "vozes": _converte(itens, lang)}
        if not completo and velho and velho.get("completo") and len(velho["vozes"]) > len(novo["vozes"]):
            return dict(velho, origem="cache_velho", aviso="a Fish mandou só parte da lista; mostrando a guardada")
        _grava_cache(arq, novo)
        return dict(novo, origem="fish")


def _publica(v):
    return {k: val for k, val in v.items() if not k.startswith("_")}


def catalogo(lang="pt", busca="", genero="", pagina=1, por_pagina=60, tom="", forcar=False, api=None):
    """The public voices of one language ("multi" = Fish's Multilingual tag), filtered by name/tag search, gender and
    tone, one page at a time. The whole language (up to 1000 voices) is fetched once and served from disk for 24 h,
    so gender, tone, search and paging never wait for Fish. A search also asks Fish by title (voices past the top 1000)."""
    pagina, por_pagina = _int(pagina, 1, 1, 10_000), _int(por_pagina, 60, 1, 1000)
    cod = _idioma(lang)
    if cod is None:
        return {"vozes": [], "total": 0, "pagina": pagina, "paginas": 0, "por_pagina": por_pagina, "lang": str(lang)[:12],
                "origem": "", "completo": False, "quando": 0, "erro": f"idioma desconhecido: {str(lang)[:12]}"}
    base = _consulta(cod, "", forcar, api)
    vozes = list(base["vozes"])
    busca = " ".join(str(busca or "").split())[:80]
    if busca:
        q = _sem_acento(busca)
        vozes = [v for v in vozes if q in _sem_acento(" ".join([v["nome"], v.get("autor", "")] + v.get("_t", [])))]
        remoto = _consulta(cod, busca, forcar, api)
        ids = {v["id"] for v in vozes}
        ta = {(v["nome"].strip().lower(), v.get("autor", "").lower()) for v in vozes}
        vozes += [v for v in remoto["vozes"] if v["id"] not in ids and (v["nome"].strip().lower(), v.get("autor", "").lower()) not in ta]
    g = _genero(genero)
    if g:
        vozes = [v for v in vozes if v["genero"] == g]
    tt = _tags_do_tom(tom)
    if tt:
        vozes = [v for v in vozes if tt & set(v.get("_t", []))]
    total = len(vozes)
    ini = (pagina - 1) * por_pagina
    out = {"vozes": [_publica(v) for v in vozes[ini:ini + por_pagina]], "total": total, "pagina": pagina,
           "paginas": -(-total // por_pagina), "por_pagina": por_pagina, "lang": cod, "origem": base.get("origem", ""),
           "completo": bool(base.get("completo")), "quando": int(float(base.get("t") or 0)),
           "total_fish": int(base.get("total_fish") or 0)}
    for campo in ("aviso", "erro"):
        if base.get(campo):
            out[campo] = base[campo]
    return out


# ── the account's own voices (clones) ─────────────────────────────────────────────────────────────────
def _minhas_de(api, k):
    """Every voice of the account behind ONE key (GET /model?self=true, page by page)."""
    pool, itens = fish._Pool([k]), []
    for n in range(1, PAGINAS_MAX + 1):
        q = urllib.parse.urlencode({"self": "true", "page_size": PAGINA_FISH, "page_number": n})
        d = _rodizio(pool, lambda kk: _http(f"{api}/model?{q}", kk), tentativas=3)[0]
        pg = d.get("items") or []
        itens += pg
        if len(pg) < PAGINA_FISH:
            break
    return itens


def minhas(api=None):
    """The clones of every account behind the saved keys. Each voice carries "conta" = the mask of the key that owns it:
    a private clone answers 403 to any other account's key, so it has to speak through that one."""
    api, chaves = _api(api), _chaves()
    arq = CACHE / "minhas.json"
    if not chaves:
        return {"vozes": [], "total": 0, "erros": [], "erro": "falta a chave do Fish Audio (aba Chaves)"}
    with ThreadPoolExecutor(max_workers=min(8, len(chaves))) as ex:
        resultados = list(ex.map(lambda k: _tenta(lambda: _minhas_de(api, k)), chaves))
    por_id, erros = {}, []
    for k, (itens, erro) in zip(chaves, resultados):
        m = fish._mascara(k)
        if erro:
            erros.append({"mascara": m, "erro": _limpo(erro, chaves)[:160]})
            continue
        for it in itens:
            if not isinstance(it, dict) or not it.get("_id"):
                continue
            if it["_id"] in por_id:
                por_id[it["_id"]]["contas"].append(m)
                continue
            v = _voz(it, (it.get("languages") or [""])[0] or "multi")
            v.update(conta=m, contas=[m], clone=True, estado=str(it.get("state") or ""),
                     visibilidade=str(it.get("visibility") or ""))
            v["tags"] = v["tags"][:2] + ["clone"]
            por_id[it["_id"]] = v
    vozes = [_publica(v) for v in por_id.values()]
    if len(erros) == len(chaves):                       # no account answered: the last list we saw
        velho = _le_cache(arq)
        if velho:
            return {"vozes": [dict(v) for v in velho["vozes"]], "total": len(velho["vozes"]), "erros": erros, "origem": "cache_velho",
                    "aviso": "a Fish não respondeu; mostrando a lista guardada"}
        return {"vozes": [], "total": 0, "erros": erros, "origem": "falhou", "erro": erros[0]["erro"]}
    _grava_cache(arq, {"t": time.time(), "vozes": vozes, "completo": not erros})
    return {"vozes": vozes, "total": len(vozes), "erros": erros, "origem": "fish"}


def _tenta(f):
    try:
        return f(), ""
    except Exception as e:                              # noqa: BLE001
        return None, str(e)


# ── a new clone (free on Fish: private, fast training) ────────────────────────────────────────────────
def _multipart(campos, arquivo):
    """(body, content-type) of a multipart/form-data with text fields and one file (name, bytes, type)."""
    fronteira = "----DocGeral" + uuid.uuid4().hex
    partes = []
    for nome, valor in campos:
        partes.append(f'--{fronteira}\r\nContent-Disposition: form-data; name="{nome}"\r\n\r\n'.encode("utf-8")
                      + str(valor).encode("utf-8") + b"\r\n")
    campo, nome_arq, dados, tipo = arquivo
    partes.append(f'--{fronteira}\r\nContent-Disposition: form-data; name="{campo}"; filename="{nome_arq}"\r\n'
                  f"Content-Type: {tipo}\r\n\r\n".encode("utf-8") + bytes(dados) + b"\r\n")
    partes.append(f"--{fronteira}--\r\n".encode("utf-8"))
    return b"".join(partes), f"multipart/form-data; boundary={fronteira}"


def criar_clone(nome, dados_audio, nome_arquivo, texto="", conta="", api=None):
    """A private voice in the Fish account (POST /model: type tts, train_mode fast, visibility private, the sample in
    "voices"). conta = the mask of the key/account to use (default: the first key that accepts). A 429/5xx or a refused
    key moves to the next key; a network failure does NOT retry (the clone may exist already: see minhas())."""
    nome = " ".join(str(nome or "").split())[:80]
    if not nome:
        return {"erro": "dê um nome para a voz"}
    if not isinstance(dados_audio, (bytes, bytearray)) or len(dados_audio) < AUDIO_MIN:
        return {"erro": "o áudio veio vazio ou curto demais (grave de 10 a 30 segundos, uma voz só, sem música)"}
    if len(dados_audio) > AUDIO_MAX:
        return {"erro": "áudio maior que 50 MB: corte um trecho de 10 a 30 segundos"}
    arq = re.sub(r'[\x00-\x1f"\\/:*?<>|]+', "_", Path(str(nome_arquivo or "amostra.mp3")).name).strip(" ._") or "amostra.mp3"
    ext = Path(arq).suffix.lower()
    if ext not in EXT_AUDIO:
        return {"erro": f"formato de áudio não aceito ({ext or 'sem extensão'}): use MP3, WAV, M4A, OGG ou FLAC"}
    tipo = mimetypes.guess_type(arq)[0] or "application/octet-stream"
    chaves = _chaves()
    if conta:
        conta = str(conta).replace("...", "…").strip()
        chaves = [k for k in chaves if fish._mascara(k) == conta]
        if not chaves:
            return {"erro": "essa conta do Fish não está mais nas chaves"}
    if not chaves:
        return {"erro": "falta a chave do Fish Audio (aba Chaves)"}
    campos = [("title", nome), ("type", "tts"), ("train_mode", "fast"), ("visibility", "private"),
              ("enhance_audio_quality", "true")]
    texto = " ".join(str(texto or "").split())[:2000]
    if texto:
        campos.append(("texts", texto))
    corpo, ctipo = _multipart(campos, ("voices", arq, dados_audio, tipo))
    pool, url = fish._Pool(chaves), f"{_api(api)}/model"
    ultimo = "sem resposta da Fish"
    for t in range(len(chaves) + 1):
        k = pool.proxima()
        if k is None:
            break
        try:
            j = _http(url, k, corpo, {"Content-Type": ctipo}, TIMEOUT_CLONE, "POST")
        except _Morta as e:
            ultimo = str(e)
            pool.matar(k, ultimo[:60])
            continue
        except _Limite as e:
            ultimo = str(e)
            pool.esfriar(k, ESFRIA_S)
            time.sleep(min(1.0 * (t + 1), 4))
            continue
        except RuntimeError as e:                      # 400/422...: the sample itself was refused
            return {"erro": f"a Fish recusou o clone ({_limpo(e, chaves)[:160]})"}
        except (OSError, ValueError, http.client.HTTPException) as e:   # no answer: it may exist; never send twice
            return {"erro": f"a Fish não respondeu ({type(e).__name__}); confira em Minhas vozes antes de tentar de novo"}
        j = j if isinstance(j, dict) else {}
        vid = str(j.get("_id") or j.get("id") or "")
        if not vid:
            return {"erro": "a Fish respondeu sem o id da voz"}
        try:
            (CACHE / "minhas.json").unlink()
        except OSError:
            pass
        return {"ok": True, "id": vid, "titulo": str(j.get("title") or nome), "estado": str(j.get("state") or ""),
                "conta": fish._mascara(k)}
    return {"erro": f"a Fish recusou o clone ({_limpo(ultimo, chaves)[:160]})"}


# ── the keys ──────────────────────────────────────────────────────────────────────────────────────────
def _credito(api, k, timeout):
    """Credit only (GET /wallet/self/api-credit): nothing is generated."""
    m = fish._mascara(k)
    try:
        d = _http(f"{api}/wallet/self/api-credit", k, timeout=timeout)
        return {"mascara": m, "credito": float(d.get("credit") or 0), "ok": True, "erro": "", "status": "ok",
                "msg": "crédito lido"}
    except _Morta as e:
        st = "sem_credito" if str(e).startswith("HTTP 402") else "invalida"
        return {"mascara": m, "credito": None, "ok": False, "erro": "chave inválida" if st == "invalida" else "sem crédito",
                "status": st, "msg": _limpo(e, [k])[:80]}
    except _Limite as e:
        return {"mascara": m, "credito": None, "ok": True, "erro": "", "status": "limite",
                "msg": f"viva, mas no limite agora ({_limpo(e, [k])[:40]})"}
    except Exception as e:                              # noqa: BLE001
        return {"mascara": m, "credito": None, "ok": False, "erro": f"rede: {type(e).__name__}", "status": "erro",
                "msg": _limpo(e, [k])[:80]}


def _sonda(k, timeout):
    r = fish.sonda(k, timeout=timeout)
    ok = r.get("status") == "ok"
    motivo = {"invalida": "chave inválida", "sem_credito": "sem crédito", "limite": "no limite agora"}
    return {"mascara": fish._mascara(k), "credito": r.get("credito"), "ok": ok, "status": r.get("status") or "erro",
            "erro": "" if ok else (motivo.get(r.get("status")) or _limpo(r.get("msg"), [k])[:80] or "erro"),
            "msg": _limpo(r.get("msg"), [k])[:80]}


def chaves_status(testar_voz=True, timeout=40, api=None):
    """One line per saved key, in the file's order, all probed at once. testar_voz=True = fish.sonda (the credit AND a
    one-word take "Teste." on the free model s2.1-pro-free, like the lab's key test); False = the credit only
    (GET, nothing generated; `api` only moves this mode, fish.sonda keeps fish.py's addresses)."""
    chaves = _chaves()
    if not chaves:
        return []
    base = _api(api)
    fazer = (lambda k: _sonda(k, timeout)) if testar_voz else (lambda k: _credito(base, k, timeout))
    with ThreadPoolExecutor(max_workers=min(8, len(chaves))) as ex:
        return list(ex.map(fazer, chaves))


def _extrai(texto):
    """Keys out of anything pasted (spaces, commas, lines, "FISH_API_KEY=...", "Bearer ...", quotes), AS THEY ARE (the
    case is kept: a key is not ours to change). -> (candidates, masks of what cannot be a key)"""
    boas, ruins = [], []
    for tok in re.split(r"[\s,;]+", str(texto or "")[:20_000]):
        tok = tok.strip().strip("\"'`()[]{}<>")
        if "/" in tok:                                  # a link pasted along (fish.audio/app/api-keys), never a key
            continue
        if "=" in tok or ":" in tok:
            tok = re.split(r"[=:]", tok)[-1].strip("\"'`()[]{}<>")
        if not tok or tok.lower() in _RUIDO:
            continue
        if RX_CHAVE.match(tok):
            if tok not in boas:
                boas.append(tok)
        elif len(tok) >= 8:
            ruins.append(fish._mascara(tok))
    return boas, ruins


def _confere(chaves, timeout=20):
    """What the Fish itself says of each key: the credit, a GET (nothing is generated, nothing is spent)."""
    if not chaves:
        return {}
    base = _api()
    with ThreadPoolExecutor(max_workers=min(8, len(chaves))) as ex:
        return dict(zip(chaves, ex.map(lambda k: _credito(base, k, timeout), chaves)))


def _le_para_gravar():
    """The whole chaves.json (every service's key): a damaged file is never overwritten."""
    if not CHAVES_F.exists():
        return {}
    d = json.loads(CHAVES_F.read_text(encoding="utf-8-sig"))
    if not isinstance(d, dict):
        raise ValueError("chaves.json não é um objeto")
    return d


def _grava_chaves(d):
    CHAVES_F.parent.mkdir(parents=True, exist_ok=True)
    tmp = CHAVES_F.with_name(f"{CHAVES_F.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        for t in range(6):                              # Windows: a reader holding the file for a moment
            try:
                os.replace(tmp, CHAVES_F)
                return
            except PermissionError:
                if t == 5:
                    raise
                time.sleep(0.1 * (t + 1))
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def adicionar_chaves(texto, conferir=True):
    """Adds the Fish keys pasted (one or many, any separator) to the "fish" field; the other services' keys stay.
    Every NEW key is first shown to the Fish (_confere): the ones it refuses (401/403) are not saved and are named;
    when the Fish cannot be reached the key is saved and the answer says it was not checked."""
    boas, ruins = _extrai(texto)
    if not boas:
        return {"erro": ("isso não parece uma chave do Fish Audio: copie a chave inteira em fish.audio › API Keys"
                         if ruins else "cole pelo menos uma chave do Fish Audio"), "invalidas": ruins}
    try:
        atuais = fish._lista(str(_le_para_gravar().get("fish") or ""))
    except (OSError, ValueError):
        return {"erro": "o arquivo de chaves (dados/chaves.json) está danificado; nada foi mudado"}
    novas = [k for k in boas if k not in atuais]
    res = _confere(novas) if conferir else {}
    recusadas = [res[k]["mascara"] for k in novas if res.get(k, {}).get("status") == "invalida"]
    sem_conferir = [f'{res[k]["mascara"]} ({res[k]["erro"]})' for k in novas if res.get(k, {}).get("status") == "erro"]
    sem_credito = [res[k]["mascara"] for k in novas if res.get(k, {}).get("status") == "sem_credito"]
    novas = [k for k in novas if res.get(k, {}).get("status") != "invalida"]
    if not novas and recusadas and not [k for k in boas if k in atuais]:
        return {"erro": ("o Fish Audio recusou " + ("esta chave" if len(recusadas) == 1 else f"estas {len(recusadas)} chaves")
                         + f" ({', '.join(recusadas)}): confira se copiou a chave inteira e se ela não foi apagada ou "
                         "expirou em fish.audio › API Keys"), "recusadas": recusadas, "invalidas": ruins}
    with _LOCK_CHAVES:
        try:
            d = _le_para_gravar()
        except (OSError, ValueError):
            return {"erro": "o arquivo de chaves (dados/chaves.json) está danificado; nada foi mudado"}
        atuais = fish._lista(str(d.get("fish") or ""))
        novas = [k for k in novas if k not in atuais]
        if novas:
            d["fish"] = ",".join(atuais + novas)
            try:
                _grava_chaves(d)
            except OSError as e:
                return {"erro": f"não consegui gravar as chaves ({type(e).__name__})"}
    return {"ok": True, "adicionadas": [fish._mascara(k) for k in novas],
            "repetidas": [fish._mascara(k) for k in boas if k in atuais and k not in novas], "invalidas": ruins,
            "recusadas": recusadas, "sem_conferir": sem_conferir, "sem_credito": sem_credito,
            "total": len(atuais) + len(novas)}


def remover_chave(mascara):
    """Removes the one Fish key whose mask is this (abcd…wxyz, as chaves_status shows it)."""
    m = str(mascara or "").strip().replace("...", "…")
    if not m:
        return {"erro": "qual chave?"}
    with _LOCK_CHAVES:
        try:
            d = _le_para_gravar()
        except (OSError, ValueError):
            return {"erro": "o arquivo de chaves (dados/chaves.json) está danificado; nada foi mudado"}
        atuais = fish._lista(str(d.get("fish") or ""))
        alvo = [k for k in atuais if fish._mascara(k) == m or k == m]
        if not alvo:
            return {"erro": "essa chave não está na lista"}
        if len(alvo) > 1:
            return {"erro": "duas chaves com o mesmo começo e fim: remova pelo arquivo dados/chaves.json"}
        resto = [k for k in atuais if k != alvo[0]]
        if resto:
            d["fish"] = ",".join(resto)
        else:
            d.pop("fish", None)
        try:
            _grava_chaves(d)
        except OSError as e:
            return {"erro": f"não consegui gravar as chaves ({type(e).__name__})"}
    return {"ok": True, "removida": fish._mascara(alvo[0]), "total": len(resto)}
