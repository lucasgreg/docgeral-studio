# -*- coding: utf-8 -*-
"""
gemini_esp.py - o LLM do ESPIRITUALIDADE STUDIO pela API oficial do Gemini (o motor do ALUNO).

POR QUE ELE EXISTE. Na casa, todo o LLM do pipeline (planner, contexto, juiz de
visao das folhas de contato e geracao de imagem) passa por uma CLI instalada na
maquina (`agy_backend.py`). Um aluno nao tem essa CLI nem a sessao de quem a
instalou. Aqui a mesma conversa acontece por HTTP, com a CHAVE DO PROPRIO ALUNO
(`GEMINI_API_KEY` do `.env`), no free tier do Google AI Studio.

O CONTRATO E' O MESMO, de proposito - quem chama nao sabe a diferenca:

    ask_text(prompt, effort, timeout, tag)            -> str
    ask_vision(frames, prompt, effort, timeout, tag)  -> str
    ask_images(...)                                   -> alias de ask_vision
    gen_image(key, prompt, out_dir, ref=None, ...)    -> (path, segundos, msg)
    roda_gen(instrucao_completa, wd, timeout)         -> (ok, saida)
    disponivel() / instala_no_vision() / smoke()

e os ERROS tambem: pendurar alem do `timeout` levanta `VisionTimeout` (que e'
`TimeoutError`, como no vision.py da casa) e uma geracao sem arquivo devolve
`(None, segundos, "SEM ARQUIVO: <motivo>")`.

TRANSPORTE: `urllib` da biblioteca padrao. Nenhuma dependencia nova, nenhum SDK
para o aluno instalar, nenhuma CLI. Endpoint REST v1beta:

    GET  /v1beta/models?key=...                        -> quais modelos a CHAVE tem
    POST /v1beta/models/<m>:generateContent?key=...    -> texto, visao e imagem

MODELO: descoberto na propria chave (`models.list`) e escolhido por FAMILIA: o
Flash mais novo primeiro (3.8 > 3.5 > 2.5 ...), depois o Pro, depois o Flash-Lite.
Assim o pacote nao envelhece quando o Google troca o nome do flash da vez. A
lista inteira vira uma CORRENTE: a cota do dia e' POR MODELO no Google, entao
quando um modelo esgota o dia, a MESMA chamada segue no proximo da lista.

IMAGEM NO FREE TIER (conferido em 22/09/2026 na pagina de precos do Google): os
modelos de imagem do Gemini NAO tem free tier. A chave gratis responde 429
"limit: 0" - isso desliga SO' a imagem (nunca o texto), e no modo `auto` a
imagem cai no proximo motor (Codex) ou o filme sai de banco de video.

COTA (429). O free tier tem teto por minuto e por dia. Toda chamada tem 1
tentativa + re-tentativas com espera exponencial, honrando o `retryDelay` que o
proprio corpo do erro manda. Quando o erro e' de QUOTA DIARIA (`QUOTA_EXHAUSTED`
com janela de um dia), o backend para de tentar naquela run: insistir contra um
429 fixo custou 15 min por geracao numa run da casa.

CHAVES: so' `GEMINI_API_KEY` (ou `GOOGLE_API_KEY`) do ambiente. A chave nunca e'
impressa, nunca vai para log, nunca entra em argv e nunca aparece numa URL de
mensagem de erro (o `_sem_segredo` limpa).

uso:
    python gemini_api_backend.py --modelos        # o que a SUA chave tem
    python gemini_api_backend.py --smoke          # 1 texto + 1 visao (barato)
    python gemini_api_backend.py --texto "..."
"""
from __future__ import annotations
import os
import re
import io
import csv
import sys
import json
import time
import base64
import random
import threading
import urllib.error
import urllib.parse
import urllib.request

PKG = os.path.dirname(os.path.abspath(__file__))
HERE = os.environ.get("ESP_MOTORES_DIR") or os.environ.get("CANALREAL_RUN_DIR") or PKG
if PKG not in sys.path:
    sys.path.insert(0, PKG)

RAIZ = os.environ.get("GEMINI_API_BASE", "https://generativelanguage.googleapis.com")
VER = os.environ.get("GEMINI_API_VER", "v1beta")
USAGE = os.path.join(HERE, "_gemini_usage.csv")
TENTATIVAS = int(os.environ.get("GEMINI_TENTATIVAS", "1"))
# 22/09 (pacote do aluno): a cota e' POR MODELO. Antes era uma porta so' para tudo, e um 429
# "limit: 0" do modelo de IMAGEM (que nao tem free tier) fechava tambem o TEXTO por 6 h.
DEADLINE_PADRAO = float(os.environ.get("GEMINI_DEADLINE", "600"))
ESPERA_MAX = float(os.environ.get("GEMINI_ESPERA_MAX", "3"))
_LOG_LOCK = threading.Lock()
_MODELOS_LOCK = threading.Lock()
_MODELOS = {"lista": None, "quando": 0.0}
_COTA = {}                                 # modelo -> {"ate": ts, "motivo": str}
_COTA_LOCK = threading.Lock()

# Preferencia PADRAO (o estilo do aluno sobrepoe). Prefixos, do melhor ao pior:
# flash e' o que o free tier serve; o pro entra so' se a chave tiver.
PREF_TEXTO = ["gemini-3-flash", "gemini-2.5-flash", "gemini-flash", "gemini-2.0-flash",
              "gemini-3-pro", "gemini-2.5-pro"]
PREF_VISAO = list(PREF_TEXTO)
PREF_IMAGEM = ["gemini-3-pro-image", "gemini-2.5-flash-image", "gemini-flash-image",
               "gemini-2.0-flash-preview-image-generation", "imagen"]

# quanto "pensar" por esforco (thinkingBudget). -1 = o modelo decide.
ORCAMENTO = {"minimal": 0, "low": 0, "medium": -1, "high": -1, "xhigh": -1}
MAX_SAIDA = {"minimal": 2048, "low": 4096, "medium": 16384, "high": 32768,
             "xhigh": 32768}
# o storyboard de um filme de 15 min e' um JSON grande: 16k de saida cortava o fim. Modelo que
# nao aceita tanto responde 400 - e ai' o `_chama` desce para MAX_SAIDA_SEGURO e repete.
MAX_SAIDA_SEGURO = 8192


class VisionTimeout(TimeoutError):
    """A chamada passou do `timeout` que o pipeline deu (mesma classe do vision)."""


class SemChave(SystemExit):
    pass


class CotaGemini(RuntimeError):
    """429 de cota DIARIA: nao adianta tentar de novo nesta run."""


# ------------------------------------------------------------------ chave / erro
# Varias chaves (GEMINI_API_KEY com virgulas): rodizio. Uma chave que responde 429 (dela) ou "chave invalida" passa
# a vez para a proxima NA HORA; so' quando todas recusam, valem as regras de antes (esperar / proximo modelo).
_KL = threading.Lock()
_K = {"i": 0, "fora": set(), "cota": {}}          # indice da vez; chaves invalidas; (chave, modelo) -> esgotada ate


def _chaves():
    raw = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or ""
    ks = []
    for k in re.split(r"[\s,;]+", raw):
        if k and k not in ks:
            ks.append(k)
    return ks


def _vivas():
    return [k for k in _chaves() if k not in _K["fora"]]


def chave():
    ks = _vivas()
    if not ks:
        raise SemChave(
            "GEMINI_API_KEY ausente. Pegue uma chave GRATIS em "
            "https://aistudio.google.com/apikey e ponha na aba Chaves do estudio.")
    return ks[_K["i"] % len(ks)]


def _proxima(mod, seg=0.0):
    """Tira a chave da vez para este modelo por `seg` segundos (ou para sempre, seg = 0: chave invalida) e passa para
    a proxima livre. False = nenhuma outra chave livre para este modelo."""
    with _KL:
        ks = _vivas()
        if not ks:
            return False
        atual = ks[_K["i"] % len(ks)]
        if seg:
            _K["cota"][(atual, mod)] = time.time() + seg
        else:
            _K["fora"].add(atual)
        ks = _vivas()
        agora = time.time()
        for passo in range(len(ks)):
            j = (_K["i"] + passo) % len(ks)
            if ks[j] != atual and _K["cota"].get((ks[j], mod), 0) <= agora:
                _K["i"] = j
                return True
        return False


def _sem_segredo(txt):
    """Nenhuma mensagem de erro pode carregar a chave (ela viaja na URL)."""
    s = str(txt or "")
    s = re.sub(r"(?i)(key=)[A-Za-z0-9_\-]{6,}", r"\1SEGREDO", s)
    try:
        for k in _chaves():
            if len(k) > 6:
                s = s.replace(k, "SEGREDO")
    except Exception:
        pass
    return s


def clean_env():
    """Mesma funcao do vision da casa: o ambiente que vai para um subprocesso sem
    as variaveis do agente que esta rodando por cima."""
    env = dict(os.environ)
    for k in list(env):
        ku = k.upper()
        if ku.startswith("CLAUDE") or ku.startswith("ANTHROPIC") or ku == "CLAUDECODE":
            env.pop(k, None)
    return env


def strip_ansi(s):
    e = chr(27)
    s = re.sub(e + r"\[[0-?]*[ -/]*[@-~]", "", s or "")
    return s.replace("\r\n", "\n").replace("\r", "\n")


# ------------------------------------------------------------------ HTTP
def _url(caminho, **q):
    q = dict(q or {})
    q["key"] = chave()
    return "%s/%s/%s?%s" % (RAIZ.rstrip("/"), VER, caminho.lstrip("/"),
                            urllib.parse.urlencode(q))


def _post(caminho, corpo, timeout):
    dados = json.dumps(corpo).encode("utf-8")
    req = urllib.request.Request(_url(caminho), data=dados, method="POST",
                                 headers={"Content-Type": "application/json",
                                          "User-Agent": "canalreal-studio/1.0"})
    import vagas                                                    # 21/dez: no máximo N chamadas juntas no computador inteiro
    with vagas.uma("gemini", int(os.environ.get("DG_GEMINI_GLOBAL", "4") or 4)):
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace"))


def _get(caminho, timeout=60, **q):
    req = urllib.request.Request(_url(caminho, **q),
                                 headers={"User-Agent": "canalreal-studio/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def _corpo_do_erro(e):
    if hasattr(e, "_dg_corpo"):                   # already read by the key rotation
        return e._dg_corpo
    try:
        e._dg_corpo = json.loads(e.read().decode("utf-8", "replace"))
    except Exception:
        e._dg_corpo = {}
    return e._dg_corpo


def _post_rodando(mod, corpo, timeout):
    """_post na chave da vez; recusa DA CHAVE (429, chave invalida/bloqueada) passa para a proxima na hora. Quando
    todas recusaram, o ultimo erro sobe e o laco de _chama aplica as regras de sempre."""
    while True:
        try:
            return _post("models/%s:generateContent" % mod, corpo, timeout=timeout)
        except urllib.error.HTTPError as e:
            cb = _corpo_do_erro(e)
            txt = json.dumps(cb).lower()
            if e.code == 429:
                if _proxima(mod, 3600 * 6 if _e_cota_do_dia(cb) else 60.0):
                    continue
            elif e.code in (400, 401, 403) and re.search(r"api.?key|permission|denied|unauthenticated|suspended", txt):
                if _proxima(mod):
                    continue
            raise


def _espera_do_429(e, corpo, n):
    """Quanto dormir antes de tentar de novo. O corpo do 429 do Gemini traz um
    `RetryInfo.retryDelay` ("21s"); o header `Retry-After` vem em alguns casos.
    Sem nenhum dos dois, escada 1-2-4-8 s com jitter."""
    seg = None
    try:
        ra = (getattr(e, "headers", {}) or {}).get("Retry-After")
        if ra:
            seg = float(ra)
    except Exception:
        seg = None
    if seg is None:
        for d in ((corpo.get("error") or {}).get("details") or []):
            rd = d.get("retryDelay")
            if isinstance(rd, str) and rd.endswith("s"):
                try:
                    seg = float(rd[:-1])
                except ValueError:
                    pass
    if seg is None:
        seg = min(ESPERA_MAX, (2.0 ** n)) * (0.8 + 0.4 * random.random())
    return max(0.5, min(ESPERA_MAX, seg))


def _e_cota_do_dia(corpo):
    """True quando o 429 e' da cota DIARIA (nao adianta esperar 20 s) - ou quando o modelo nem
    tem cota no free tier ("limit: 0", caso dos modelos de imagem)."""
    txt = json.dumps(corpo or {}).lower()
    if re.search(r"limit\W{0,3}0\b", txt):
        return True
    if "perday" in txt.replace("_", "") or "per day" in txt:
        return True
    return "quota_exhausted" in txt and "perminute" not in txt.replace("_", "")


def em_cota(mod=""):
    """O modelo `mod` esgotou a cota do dia? Sem `mod`: o modelo de TEXTO da vez."""
    mod = mod or escolhe_modelo("texto", _livre=False)
    _le_disco()
    with _COTA_LOCK:
        return (_COTA.get(mod) or {}).get("ate", 0.0) > time.time()


def motivo_cota(mod=""):
    with _COTA_LOCK:
        return (_COTA.get(mod) or {}).get("motivo", "")


def _marca_cota(seg, motivo, mod=""):
    with _COTA_LOCK:
        d = _COTA.setdefault(mod or "?", {"ate": 0.0, "motivo": ""})
        d["ate"] = max(d["ate"], time.time() + float(seg))
        d["motivo"] = motivo
        ate = d["ate"]
    if seg >= 3600 and mod:
        _grava_disco(mod, ate, motivo)
    print("   [gemini] COTA de %s: %s - este modelo fica de fora por %.0f min"
          % (mod or "?", motivo[:110], seg / 60.0), flush=True)


# 27/set (medido no teste de ponta a ponta): com as 53 chaves gratis, CADA processo de video testava as 53 em cada
# modelo de imagem antes de saber que nenhuma tem cota ("limit: 0") - uns 3 min por video. A marca de cota do DIA de um
# modelo agora vale para todos os processos deste PC (dados/gemini_cota.json), presa ao conjunto de chaves por uma
# impressao (hash): chave nova na aba Chaves = testa tudo de novo. No arquivo vao so' nomes de modelo, nunca chave.
_DISCO = {"mtime": None}


def _arq_cota():
    try:
        import base
        return base.DADOS / "gemini_cota.json"
    except Exception:
        return None


def _impressao():
    import hashlib
    return hashlib.sha256(",".join(sorted(_chaves())).encode("utf-8")).hexdigest()[:16]


def _le_disco():
    """Traz para _COTA as marcas do dia que outro processo gravou (mesmas chaves, ainda valendo)."""
    f = _arq_cota()
    if f is None:
        return
    try:
        mt = f.stat().st_mtime
    except OSError:
        return
    if _DISCO["mtime"] == mt:
        return
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        return
    _DISCO["mtime"] = mt
    if d.get("chaves") != _impressao():
        return
    agora = time.time()
    with _COTA_LOCK:
        for mod, v in (d.get("modelos") or {}).items():
            try:
                ate = float(v.get("ate") or 0)
            except (TypeError, ValueError, AttributeError):
                continue
            c = _COTA.setdefault(mod, {"ate": 0.0, "motivo": ""})
            if ate > agora and ate > c["ate"]:
                c["ate"], c["motivo"] = ate, str(v.get("motivo") or "")


def _grava_disco(mod, ate, motivo):
    f = _arq_cota()
    if f is None:
        return
    try:
        import base
        imp = _impressao()
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            d = {}
        agora = time.time()
        ms = {} if d.get("chaves") != imp else {
            m: v for m, v in (d.get("modelos") or {}).items() if isinstance(v, dict) and float(v.get("ate") or 0) > agora}
        ms[mod] = {"ate": ate, "motivo": _sem_segredo(motivo)[:200]}
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name("%s.%d.tmp" % (f.name, os.getpid()))
        tmp.write_text(json.dumps({"chaves": imp, "modelos": ms}, ensure_ascii=False, indent=1), encoding="utf-8")
        base.troca(tmp, f)
    except Exception:
        pass


# ------------------------------------------------------------------ modelos
def modelos(timeout=60, forca=False):
    """O que a CHAVE DO ALUNO tem. Cacheado por 10 min (a lista nao muda na run)."""
    with _MODELOS_LOCK:
        if (not forca and _MODELOS["lista"] is not None
                and time.time() - _MODELOS["quando"] < 600):
            return _MODELOS["lista"]
    out, tok = [], None
    try:
        for _ in range(5):
            q = {"pageSize": 200}
            if tok:
                q["pageToken"] = tok
            d = _get("models", timeout=timeout, **q)
            for m in (d.get("models") or []):
                out.append({
                    "nome": (m.get("name") or "").replace("models/", ""),
                    "metodos": [s for s in (m.get("supportedGenerationMethods") or [])],
                    "titulo": m.get("displayName") or "",
                })
            tok = d.get("nextPageToken")
            if not tok:
                break
    except SemChave:
        raise
    except Exception as e:
        print("   [gemini] nao consegui listar modelos: %s %s"
              % (type(e).__name__, _sem_segredo(e)[:120]), flush=True)
        out = []
    with _MODELOS_LOCK:
        _MODELOS["lista"] = out
        _MODELOS["quando"] = time.time()
    return out


def _ordena(nome):
    """Chave de ordenacao: versao mais alta primeiro, 'preview/exp' por ultimo."""
    nums = [int(x) for x in re.findall(r"\d+", nome)][:3]
    while len(nums) < 3:
        nums.append(0)
    penal = 1 if re.search(r"preview|exp|tuning|thinking", nome) else 0
    return (penal, [-n for n in nums], len(nome))


# o que NAO serve para texto/visao, mesmo respondendo generateContent
RX_NAO_TEXTO = re.compile(r"image|imagen|tts|audio|live|embed|veo|robotics|computer-use|"
                          r"learnlm|aqa|gemma|nano-banana|native", re.I)
RX_VERSAO = re.compile(r"^gemini-(\d+)(?:\.(\d+))?")


def _familia(nome, papel):
    """Ordem dentro da chave: Flash mais novo > Pro > Flash-Lite > o resto (menor = melhor)."""
    m = RX_VERSAO.match(nome)
    ver = (int(m.group(1)), int(m.group(2) or 0)) if m else (0, 0)
    n = nome.lower()
    if papel == "imagem":
        fam = 0 if ("flash" in n and "lite" not in n) else (1 if "pro" in n else 2)
    elif "flash" in n and "lite" not in n:
        fam = 0
    elif "-pro" in n:
        fam = 1
    elif "lite" in n:
        fam = 2
    else:
        fam = 3
    alias = 1 if n.endswith("-latest") else 0           # o apelido "latest" muda sozinho
    penal = 1 if re.search(r"preview|exp|tuning|thinking", n) else 0
    return (fam, alias, -ver[0], -ver[1], penal, len(n))


def candidatos(papel="texto", prefs=None, timeout=60):
    """TODOS os modelos da chave que servem para `papel`, do melhor ao pior.

    `prefs` (PREFIXOS vindos de um estilo, quando existe) vai na frente; o resto segue a
    ordem de familia. Sem internet para listar, devolve o primeiro prefixo padrao."""
    fixo = (os.environ.get("ESP_GEMINI_MODELO_" + papel.upper(), "") or
            os.environ.get("CANALREAL_GEMINI_MODELO_" + papel.upper(), "")).strip()
    if fixo:
        return [fixo]
    prefs_estilo = prefs if prefs is not None else _pref_do_estilo(papel)
    lista = modelos(timeout=timeout)
    if not lista:
        return list(prefs_estilo or _PADRAO[papel])[:1]
    cands = [m["nome"] for m in lista
             if (not m["metodos"]) or "generateContent" in m["metodos"]]
    if papel == "imagem":
        # so' os Gemini de imagem: o Imagen fala `predict`, que este transporte nao usa
        cands = [n for n in cands if n.startswith("gemini") and "image" in n]
    else:
        cands = [n for n in cands if n.startswith("gemini") and not RX_NAO_TEXTO.search(n)]
        if os.environ.get("DG_GEMINI_PRO") != "1":     # Mac (13/nov): o mais barato - só Flash e Flash-Lite
            cands = [n for n in cands if "-pro" not in n] or cands
    ordem = []
    if papel != "imagem" and prefs_estilo is _PADRAO[papel]:
        # Mac (14/nov): the newest Flash first, whatever its number (2.5-flash was switched off for new keys and
        # the fixed prefixes kept trying it: 404 on every call of the Titanic video)
        flash = [c for c in cands if re.search(r"flash", c) and not re.search(r"lite", c)]
        ordem += sorted(flash, key=_ordena)
    if prefs_estilo is not _PADRAO[papel]:
        for p in prefs_estilo:
            for n in sorted([c for c in cands if c.startswith(p)], key=_ordena):
                if n not in ordem:
                    ordem.append(n)
    ordem += sorted([c for c in cands if c not in ordem], key=lambda n: _familia(n, papel))
    return ordem


def escolhe_modelo(papel="texto", prefs=None, timeout=60, _livre=True):
    """O melhor modelo DA CHAVE para `papel` in (texto|visao|imagem) que ainda tem cota.

    Sem nenhum, devolve "" - e quem chamou decide o que fazer (no caso da imagem, pular a
    geracao com aviso claro, nunca travar a run)."""
    cs = candidatos(papel, prefs, timeout)
    if not _livre:
        return cs[0] if cs else ""
    _le_disco()
    for m in cs:
        with _COTA_LOCK:
            if (_COTA.get(m) or {}).get("ate", 0.0) > time.time():
                continue
        return m
    return ""


def fora(papel="texto"):
    """'' = pode tentar. Senao, por que o Gemini nao serve para `papel` agora (modo `auto`)."""
    if not disponivel():
        return "GEMINI_API_KEY vazia"
    cs = candidatos(papel)
    if not cs:
        return "a chave nao tem modelo de %s" % papel
    livres = [m for m in cs if not em_cota(m)]
    if not livres:
        return "cota do dia esgotada em %d modelo(s) de %s (%s)" % (
            len(cs), papel, motivo_cota(cs[0])[:80])
    return ""


_PADRAO = {"texto": PREF_TEXTO, "visao": PREF_VISAO, "imagem": PREF_IMAGEM}


def _pref_do_estilo(papel):
    padrao = _PADRAO[papel]
    p = os.environ.get("CANALREAL_PERFIL", "")
    if not p or not os.path.exists(p):
        return padrao
    try:
        st = json.load(io.open(p, encoding="utf-8"))
        v = ((st.get("backend") or {}).get("modelos_" + papel)) or []
        return [str(x) for x in v if str(x).strip()] or padrao
    except Exception:
        return padrao


def modelo(effort="high"):
    """Compatibilidade com o `agy_backend.modelo(effort)`: o nome que vai no log."""
    return escolhe_modelo("texto") or (PREF_TEXTO[0] + " (nao confirmado na chave)")


# ------------------------------------------------------------------ log de uso
def _loga(tag, n_img, effort, dur, usage, estado, mod=""):
    try:
        novo = not os.path.exists(USAGE)
        with _LOG_LOCK:
            with open(USAGE, "a", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                if novo:
                    w.writerow(["ts", "iso", "modelo", "images", "effort", "input",
                                "output", "thinking", "total", "dur_s", "estado", "tag"])
                w.writerow([int(time.time()), time.strftime("%Y-%m-%d %H:%M"), mod, n_img,
                            effort, usage.get("input_tokens", 0),
                            usage.get("output_tokens", 0),
                            usage.get("thinking_tokens", 0),
                            usage.get("total_tokens", 0), round(dur, 1), estado, tag])
    except Exception:
        pass
    # LIVRO-CAIXA UNICO DA RUN: o `_uso_llm.csv` e' o que o relatorio de tempos soma.
    try:
        import codex_conta as _cc
        _cc.loga_uso("gemini_api", mod or "?", tag, n_img, usage or {}, dur)
    except Exception:
        pass


def _usage(d):
    u = (d or {}).get("usageMetadata") or {}
    ent = int(u.get("promptTokenCount") or 0)
    sai = int(u.get("candidatesTokenCount") or 0)
    pen = int(u.get("thoughtsTokenCount") or u.get("thinkingTokenCount") or 0)
    return {"input_tokens": ent, "output_tokens": sai + pen, "thinking_tokens": pen,
            "cached_input_tokens": int(u.get("cachedContentTokenCount") or 0),
            "total_tokens": int(u.get("totalTokenCount") or (ent + sai + pen))}


# ------------------------------------------------------------------ resposta
RX_FENCE = re.compile(r"^\s*```[a-zA-Z]*\s*\n(.*?)\n\s*```\s*$", re.S)
RX_RABO = re.compile(r"\n\s*(?:#+\s*)?(?:\*\*)?\s*"
                     r"(summary of work|resumo do trabalho|summary:|what i did)\b.*$",
                     re.I | re.S)


def limpa(resposta):
    """Tira cerca de codigo e o rabo de 'Summary of Work'. NAO mexe no miolo: o
    juiz de visao responde em LINHAS (`ROW | 3 | KEEP | 8 | ...`) e o planner em
    JSON - os dois tem de sair daqui identicos ao que o modelo escreveu.

    A ORDEM IMPORTA, e foi um defeito real: quando o modelo devolve o JSON numa
    cerca de codigo E EMENDA um "Summary of Work" depois, a cerca deixa de ser a
    string inteira e o casamento do `^...$` falha - a resposta saia com os tres
    crases dentro e o `json.loads` do planner quebrava. Entao: corta o rabo
    PRIMEIRO, tira a cerca DEPOIS, e repete uma vez (rabo dentro da cerca)."""
    t = (resposta or "").strip()
    for _ in range(2):
        t2 = RX_RABO.sub("", t).strip()
        if t2:                       # um "Summary" no comeco nao e' rabo
            t = t2
        m = RX_FENCE.match(t)
        if m:
            t = m.group(1).strip()
    return t


def _texto_da_resposta(d):
    saida = []
    for c in (d.get("candidates") or []):
        for p in (((c.get("content") or {}).get("parts")) or []):
            if isinstance(p.get("text"), str) and not p.get("thought"):
                saida.append(p["text"])
    return "".join(saida).strip()


def _imagens_da_resposta(d):
    out = []
    for c in (d.get("candidates") or []):
        for p in (((c.get("content") or {}).get("parts")) or []):
            bl = p.get("inlineData") or p.get("inline_data") or {}
            if bl.get("data"):
                out.append((bl.get("mimeType") or bl.get("mime_type") or "image/png",
                            bl["data"]))
    return out


def _motivo_de_parada(d):
    for c in (d.get("candidates") or []):
        fr = c.get("finishReason") or ""
        if fr and fr not in ("STOP", "MAX_TOKENS"):
            return fr
    pf = (d.get("promptFeedback") or {}).get("blockReason")
    return pf or ""


# ------------------------------------------------------------------ chamada
def _config(effort, imagem=False):
    cfg = {"temperature": float(os.environ.get("GEMINI_TEMP", "0.35")),
           "maxOutputTokens": MAX_SAIDA.get(str(effort or "medium").lower(), 8192)}
    if imagem:
        cfg["responseModalities"] = ["TEXT", "IMAGE"]
        cfg.pop("maxOutputTokens", None)
    else:
        orc = ORCAMENTO.get(str(effort or "medium").lower(), -1)
        cfg["thinkingConfig"] = {"thinkingBudget": int(orc)}
    return cfg


def _chama(partes, effort, timeout, tag, n_img=0, imagem=False, valida=None,
           papel="texto"):
    """Uma pergunta ao Gemini, com re-tentativa em 429/5xx e em resposta vazia.

    Devolve (texto, imagens, modelo). Pendurar alem do `timeout` levanta
    `VisionTimeout` - exatamente como a CLI da casa."""
    if not candidatos(papel):
        raise RuntimeError("nenhum modelo de %s disponivel nesta chave do Gemini "
                           "(rode `python check.py`)" % papel)
    mod = ""
    t_inicio = time.time()
    lim = float(timeout or DEADLINE_PADRAO)
    corpo = {"contents": [{"role": "user", "parts": partes}],
             "generationConfig": _config(effort, imagem)}
    ultimo = ""
    trocas = [0]                               # Mac (14/nov): moving on to the next model costs no attempt
    n = -1
    while True:
        n += 1
        if n >= max(1, TENTATIVAS) + trocas[0]:
            break
        se_sobrou = lim - (time.time() - t_inicio)
        if se_sobrou <= 1:
            raise VisionTimeout("gemini passou de %.0fs [%s]" % (lim, tag))
        mod = escolhe_modelo(papel)
        if not mod:
            cs = candidatos(papel)
            raise CotaGemini("cota do dia esgotada nos modelos de %s (%s)"
                             % (papel, motivo_cota(cs[0] if cs else "")[:120]))
        t0 = time.time()
        rot = tag if not n else ("RETRY%d:%s" % (n, tag))
        try:
            d = _post_rodando(mod, corpo, se_sobrou)
        except urllib.error.HTTPError as e:
            cb = _corpo_do_erro(e)
            dur = time.time() - t0
            msg = _sem_segredo((cb.get("error") or {}).get("message") or str(e))
            if e.code == 429:
                _loga(rot, n_img, effort, dur, {}, "429", mod)
                if _e_cota_do_dia(cb):
                    _marca_cota(3600 * 6, "cota diaria do free tier: " + msg[:100], mod)
                    ultimo = "429 (cota do dia) " + msg[:140]
                    trocas[0] = min(trocas[0] + 1, 6)
                    continue                  # a MESMA chamada segue no proximo modelo
                esp = _espera_do_429(e, cb, n)
                print("   [gemini] 429 em %s: espero %.0fs (%d/%d)"
                      % (tag, esp, n + 1, TENTATIVAS), flush=True)
                time.sleep(min(esp, max(1.0, lim - (time.time() - t_inicio))))
                ultimo = "429 " + msg[:160]
                continue
            if (e.code == 400 and re.search(r"max.?output.?tokens", msg, re.I)
                    and corpo["generationConfig"].get("maxOutputTokens", 0) > MAX_SAIDA_SEGURO):
                corpo["generationConfig"]["maxOutputTokens"] = MAX_SAIDA_SEGURO
                ultimo = "400 max tokens: " + msg[:120]
                continue
            if e.code == 400 and "thinkingConfig" in corpo["generationConfig"] and ("thinking" in msg.lower() or "invalid argument" in msg.lower()):
                # modelo sem thinkingConfig: tira e tenta de novo, sem gastar vida
                corpo["generationConfig"].pop("thinkingConfig", None)
                ultimo = "400 thinking: " + msg[:120]
                trocas[0] = min(trocas[0] + 1, 6)     # 16/dez: com 1 tentativa só, o "continue" saía sem repetir
                continue
            if e.code == 404 or (e.code == 400 and re.search(r"no longer available|not found|deprecated", msg, re.I)):
                # Mac (14/nov): a model Google switched off - out for 30 days, the SAME call goes on to the next one
                _loga(rot, n_img, effort, dur, {}, "HTTP%d" % e.code, mod)
                _marca_cota(3600 * 24 * 30, "modelo desligado pelo Google: " + msg[:100], mod)
                ultimo = "%d %s" % (e.code, msg[:160])
                trocas[0] = min(trocas[0] + 1, 6)
                continue
            if e.code in (500, 502, 503, 504):
                _loga(rot, n_img, effort, dur, {}, str(e.code), mod)
                time.sleep(min(ESPERA_MAX, 2.0 ** n))
                ultimo = "%d %s" % (e.code, msg[:160])
                continue
            _loga(rot, n_img, effort, dur, {}, "HTTP%d" % e.code, mod)
            raise RuntimeError("gemini HTTP %d: %s" % (e.code, msg[:300]))
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            dur = time.time() - t0
            _loga(rot, n_img, effort, dur, {}, "REDE", mod)
            ultimo = "%s: %s" % (type(e).__name__, _sem_segredo(e)[:160])
            if time.time() - t_inicio >= lim:
                raise VisionTimeout("gemini pendurou %.0fs [%s]" % (lim, tag))
            time.sleep(min(ESPERA_MAX, 1.5 * (n + 1)))
            continue
        dur = time.time() - t0
        txt = limpa(_texto_da_resposta(d))
        imgs = _imagens_da_resposta(d) if imagem else []
        u = _usage(d)
        parada = _motivo_de_parada(d)
        ok = bool(imgs) if imagem else bool(txt.strip())
        if ok and valida is not None:
            ok = bool(valida(txt))
        _loga(rot, n_img, effort, dur, u, (parada or "ok") if ok else
              ("INVALIDA/" + (parada or "vazia")), mod)
        if ok:
            return txt, imgs, mod
        ultimo = "resposta vazia/invalida (%s)" % (parada or "sem motivo")
        print("   [gemini] %s em %.0fs [%s] - tentativa %d/%d"
              % (ultimo, dur, tag, n + 1, TENTATIVAS), flush=True)
    raise RuntimeError("gemini nao respondeu [%s]: %s" % (tag, ultimo or "?"))


# ------------------------------------------------------------------ TEXTO
def ask_text(prompt, effort="medium", timeout=300, tag="text"):
    """Mesma assinatura de `vision.ask_text`."""
    try:
        t, _i, _m = _chama([{"text": prompt}], effort, min(timeout, int(os.environ.get("DG_GEMINI_TIMEOUT_TEXTO", "25"))), tag or "text",
                           papel="texto")
        return t
    except CotaGemini as e:
        print("   [gemini] texto pulado por cota: %s" % str(e)[:120], flush=True)
        return ""
    except VisionTimeout:
        raise
    except SemChave:
        raise
    except Exception as e:
        print("   [gemini] texto falhou [%s]: %s" % (tag, _sem_segredo(e)[:200]),
              flush=True)
        if re.search(r"503|high demand|overloaded|UNAVAILABLE", str(e), re.I):
            raise RuntimeError("gemini sobrecarregado (503)") from None   # o llm tira o Gemini da fila por 10 min
        return ""


# ------------------------------------------------------------------ VISAO
MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
        ".webp": "image/webp", ".gif": "image/gif", ".bmp": "image/bmp"}
FOLHA_MAX_MB = float(os.environ.get("GEMINI_FOLHA_MAX_MB", "6"))


def _parte_imagem(caminho):
    ext = os.path.splitext(caminho)[1].lower()
    mime = MIME.get(ext, "image/png")
    with open(caminho, "rb") as f:
        bruto = f.read()
    if len(bruto) > FOLHA_MAX_MB * 1e6:
        # folha de contato gigante: reduz antes de subir (a decisao do juiz e'
        # sobre COMPOSICAO, nao sobre pixel - e o free tier cobra por token).
        try:
            from PIL import Image
            im = Image.open(io.BytesIO(bruto))
            im.thumbnail((2048, 2048))
            buf = io.BytesIO()
            im.convert("RGB").save(buf, "JPEG", quality=86)
            bruto, mime = buf.getvalue(), "image/jpeg"
        except Exception:
            pass
    return {"inlineData": {"mimeType": mime,
                           "data": base64.b64encode(bruto).decode("ascii")}}


def ask_vision(frames, prompt, effort="high", timeout=300, tag="images"):
    """Mesma assinatura de `vision.ask_images`: N imagens + 1 pergunta -> texto."""
    frames = [str(f) for f in (frames or []) if f and os.path.exists(str(f))]
    if not frames:
        return ""
    partes = [_parte_imagem(f) for f in frames]
    partes.append({"text": prompt})
    try:
        t, _i, _m = _chama(partes, effort, min(timeout, int(os.environ.get("DG_GEMINI_TIMEOUT", "60"))), tag or "images",
                           n_img=len(frames), papel="visao")
        return t
    except CotaGemini as e:
        print("   [gemini] visao pulada por cota: %s" % str(e)[:120], flush=True)
        return ""
    except VisionTimeout:
        raise
    except SemChave:
        raise
    except Exception as e:
        print("   [gemini] visao falhou [%s]: %s" % (tag, _sem_segredo(e)[:200]),
              flush=True)
        if re.search(r"503|high demand|overloaded|UNAVAILABLE", str(e), re.I):
            raise RuntimeError("gemini sobrecarregado (503)") from None   # o llm tira o Gemini da fila por 10 min
        return ""


ask_images = ask_vision


# ------------------------------------------------------------------ GERACAO
# O pedido de geracao chega em duas formas, e as duas sao contrato:
#   acquire_real : "...SAVE it as a PNG file named <key>.png in the current..."
#   agy_backend  : "...SAVE it as <key>.png in the current working directory."
RX_NOME = re.compile(r"(?:named|name|as)\s+([A-Za-z0-9_\-]+)\.png", re.I)


def gera_imagem_api(prompt, destino, ref=None, timeout=300, effort="high",
                    tag="gen"):
    """Gera UMA imagem e grava em `destino`. Devolve (ok, motivo)."""
    if not candidatos("imagem"):
        return False, ("sem modelo de imagem nesta chave do Gemini (geracao "
                       "desligada; a run segue com banco)")
    if not escolhe_modelo("imagem"):
        return False, "cota: " + (fora("imagem") or "modelos de imagem sem cota hoje")[:160]
    partes = []
    if ref and os.path.exists(ref):
        partes.append(_parte_imagem(ref))
    partes.append({"text": prompt})
    try:
        _t, imgs, _m = _chama(partes, effort, timeout, tag, n_img=len(partes) - 1,
                              imagem=True, papel="imagem")
    except CotaGemini as e:
        return False, "cota: %s" % str(e)[:160]
    except VisionTimeout as e:
        return False, "timeout: %s" % str(e)[:160]
    except Exception as e:
        return False, "%s: %s" % (type(e).__name__, _sem_segredo(e)[:200])
    if not imgs:
        return False, "o modelo respondeu sem imagem"
    _mime, b64 = imgs[0]
    try:
        with open(destino, "wb") as f:
            f.write(base64.b64decode(b64))
    except Exception as e:
        return False, "nao gravei o arquivo: %s" % _sem_segredo(e)[:120]
    # o piso existe so' para recusar arquivo VAZIO/quebrado; imagem pequena
    # e' imagem (um PNG chapado comprime a quase nada) - o tamanho vai no relato
    tam = os.path.getsize(destino) if os.path.exists(destino) else 0
    return tam > 100, ("ok (%.1f KB)" % (tam / 1024.0) if tam > 100
                       else "o arquivo saiu com %d bytes" % tam)


def roda_gen(instrucao, wd, timeout=900, effort="high", tag="gen"):
    """MESMO contrato do `agy_backend.roda_gen`: recebe o pedido inteiro ("Generate
    an image and SAVE it as <key>.png ...") e devolve (ok_do_transporte, saida).
    Quem confere se o arquivo existe e' o chamador."""
    os.makedirs(wd, exist_ok=True)
    m = RX_NOME.search(instrucao or "")
    nome = (m.group(1) if m else ("gen_%d" % int(time.time() * 1000))) + ".png"
    ok, msg = gera_imagem_api(instrucao, os.path.join(os.path.abspath(wd), nome),
                              timeout=timeout, effort=effort, tag=tag)
    return ok, msg


def gen_image(key, prompt, out_dir=None, ref=None, timeout=900, tentativas=2,
              effort="high"):
    """(path, segundos, msg) - o MESMO contrato do `acquire_real.gen_image`."""
    wd = os.path.abspath(out_dir or os.path.join(HERE, "img"))
    os.makedirs(wd, exist_ok=True)
    path = os.path.join(wd, "%s.png" % key)
    if os.path.exists(path):
        return path, 0.0, "cache"
    t = time.perf_counter()
    desc = (prompt or "").strip()
    motivo = ""
    for n in range(max(1, tentativas)):
        ok, motivo = gera_imagem_api(desc, path, ref=ref, timeout=timeout,
                                     effort=effort, tag="gen:%s" % key)
        if ok and os.path.exists(path):
            return path, time.perf_counter() - t, ("ok" if n == 0 else
                                                   "ok (%da tentativa)" % (n + 1))
        if "sem modelo de imagem" in motivo or motivo.startswith("cota"):
            break                      # insistir contra cota/ausencia e' queimar tempo
        desc = desc.split(". Shot on")[0]      # 2a tentativa: pedido mais curto
    return None, time.perf_counter() - t, "SEM ARQUIVO: " + (motivo or "sem mensagem")


# ------------------------------------------------------------------ saude
def disponivel():
    """Chave presente. NUNCA le' o valor em voz alta."""
    return bool((os.environ.get("GEMINI_API_KEY") or
                 os.environ.get("GOOGLE_API_KEY") or "").strip())


def instala_no_vision(mod=None):
    """Troca o `ask_text`/`ask_images` do modulo `vision` (em memoria) pelos daqui.
    E' assim que plan_real/escolhe_visao/contexto - que nao sabem de backend -
    passam a falar com a API do Gemini."""
    try:
        v = mod or __import__("vision")
    except Exception:
        return False
    v.ask_text = ask_text
    v.ask_images = ask_vision
    try:
        v.USAGE_LOG = USAGE
    except Exception:
        pass
    v.BACKEND_CANALREAL = "gemini_api"
    return True


def smoke(timeout=120):
    """1 texto + 1 visao (imagem desenhada na hora). Barato de proposito."""
    rel, ok = [], True
    rel.append("chave GEMINI_API_KEY presente: %s" % ("sim" if disponivel() else "NAO"))
    if not disponivel():
        return False, "\n".join(rel)
    ms = modelos(timeout=timeout)
    rel.append("modelos na chave: %d" % len(ms))
    mt, mv, mi = (escolhe_modelo("texto"), escolhe_modelo("visao"),
                  escolhe_modelo("imagem"))
    rel.append("texto : %s" % (mt or "NENHUM"))
    rel.append("visao : %s" % (mv or "NENHUM"))
    rel.append("imagem: %s" % (mi or "nenhum (geracao fica desligada)"))
    t0 = time.time()
    r = ask_text('Responda com exatamente isto e nada mais: {"ok":1}', effort="low",
                 timeout=timeout, tag="smoke_texto")
    bom = '"ok"' in (r or "") and "1" in (r or "")
    ok &= bom
    rel.append("texto  : %s  (%.0fs) %r" % ("OK" if bom else "FALHOU",
                                            time.time() - t0, (r or "")[:70]))
    t0 = time.time()
    try:
        from PIL import Image, ImageDraw
        p = os.path.join(HERE, "_smoke_gemini.png")
        im = Image.new("RGB", (480, 270), (245, 245, 245))
        ImageDraw.Draw(im).rectangle([120, 70, 360, 200], fill=(200, 30, 30))
        im.save(p)
        r = ask_vision([p], "Answer with one word: what COLOR is the rectangle?",
                       effort="low", timeout=timeout, tag="smoke_visao")
        bom = "red" in (r or "").lower() or "verm" in (r or "").lower()
        ok &= bom
        rel.append("visao  : %s  (%.0fs) %r" % ("OK" if bom else "FALHOU",
                                                time.time() - t0, (r or "")[:70]))
        try:
            os.remove(p)
        except OSError:
            pass
    except Exception as e:
        ok = False
        rel.append("visao  : ERRO %s: %s" % (type(e).__name__, _sem_segredo(e)[:120]))
    return ok, "\n".join(rel)


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass          # stdout pode ser um cano/objeto sem reconfigure
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--modelos", action="store_true")
    ap.add_argument("--texto", default="")
    ap.add_argument("--visao", nargs="*", default=None)
    ap.add_argument("--pergunta", default="Describe the image in one sentence.")
    ap.add_argument("--timeout", type=int, default=180)
    a = ap.parse_args()
    if a.modelos:
        for m in sorted(modelos(), key=lambda x: x["nome"]):
            print("  %-46s %s" % (m["nome"], ",".join(m["metodos"])[:60]))
        print("\nescolhido texto : %s" % (escolhe_modelo("texto") or "NENHUM"))
        print("escolhido visao : %s" % (escolhe_modelo("visao") or "NENHUM"))
        print("escolhido imagem: %s" % (escolhe_modelo("imagem") or "nenhum"))
    elif a.smoke:
        bom, rel = smoke(a.timeout)
        print(rel)
        print("RESULTADO:", "PASS" if bom else "FAIL")
        sys.exit(0 if bom else 1)
    elif a.texto:
        print(ask_text(a.texto, timeout=a.timeout))
    elif a.visao:
        print(ask_vision(a.visao, a.pergunta, timeout=a.timeout))
    else:
        print(__doc__)
