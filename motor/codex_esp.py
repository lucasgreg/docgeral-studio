# -*- coding: utf-8 -*-
"""codex_esp.py - o LLM da pipeline pelo CODEX CLI, com a conta do ChatGPT do PROPRIO ALUNO.

POR QUE ELE EXISTE. O dono pediu que o aluno possa usar o Codex tambem: quem assina o ChatGPT
(Plus, Pro, Business, Edu, Enterprise) ja' tem cota de Codex, e o Codex tem as tres coisas que a
pipeline pede - texto, visao (imagem anexada com `-i`) e geracao de imagem (`image_generation`).

O CONTRATO E' O MESMO do `gemini_esp` e do `agy_esp` - quem chama nao sabe a diferenca:

    ask_text(prompt, effort, timeout, tag, valida=None)  -> str
    ask_vision(frames, prompt, effort, timeout, tag)     -> str
    ask_images(...)                                      -> alias de ask_vision
    gen_image(key, prompt, out_dir, ref=None, ...)       -> (path, segundos, msg)
    disponivel() / fora(papel) / smoke()

e os ERROS tambem: pendurar alem do `timeout` levanta `VisionTimeout` (que e' `TimeoutError`) e
uma geracao sem arquivo devolve `(None, segundos, "SEM ARQUIVO: <motivo>")`.

TRANSPORTE. `codex exec` nao-interativo, com o PROMPT PELO STDIN (argumento `-`): nada de
prompt no argv (o Windows limita a ~32k e o `codex.cmd` re-interpreta aspas). Texto e visao
rodam com `-s read-only` numa pasta temporaria vazia; a geracao roda com `-s workspace-write`
DENTRO da pasta de imagens, e o pedido manda SALVAR `<key>.png` ali (sem essa frase o Codex
gera e nao grava nada - licao da casa). Se o arquivo nao aparecer, ele e' colhido na pasta
`generated_images/<id da sessao>/` DESTA chamada (nunca "o PNG mais novo da pasta", que numa
maquina com outro Codex rodando pegaria a imagem dos outros).

GUARDA DE CONTA (licao da casa, 20/09). Varios Codex MORRENDO juntos por login vencido ou cota
derrubaram o Windows da casa. Entao:
  * ate' 3 Codex ao mesmo tempo (`ESP_CODEX_PARALELO`, padrao 3 desde 23/09 - o mesmo numero
    validado ao vivo no orquestrador 2.0 com a guarda de conta; o que derrubava o Windows era a
    RAJADA de re-tentativas numa conta deslogada, que a regra abaixo impede. 1 = um por vez);
  * erro de LOGIN ou de COTA desliga o motor na hora (`fora()`), sem re-tentativa - as outras
    chamadas nem nascem, e no modo `auto` a MESMA chamada cai no proximo motor;
  * timeout mata SO' a arvore daquela chamada (um processo), nunca outro Codex.

LEI DOS MENORES. A clausula "adults only" vem do `gen.SUFFIX` (entra em todo pedido de imagem,
em qualquer motor) e o portao de visao (`qc_visao`) julga as imagens do Codex do mesmo jeito.

CHAVES: nenhuma passa por aqui. O Codex usa o login que o aluno fez com `codex login`; este
modulo so' pergunta `codex login status` e guarda "logado sim/nao" - nunca le' arquivo de
credencial, nunca imprime nada da conta.

uso:
    python codex_esp.py --qual            # achou o Codex? esta' logado?
    python codex_esp.py --smoke           # 1 texto + 1 visao (em sequencia)
    python codex_esp.py --texto "..."
"""
from __future__ import annotations
import os
import codex_leve  # noqa: E402  (10/dez: Codex sem maleta)
import re
import io
import csv
import sys
import json
import time
import shutil
import tempfile
import threading
import subprocess

HERE = os.path.abspath(os.path.dirname(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
# o livro de uso mora na pasta da run (ou onde o `ESP_MOTORES_DIR` mandar - o harness usa isso)
USAGE = os.path.join(os.environ.get("ESP_MOTORES_DIR") or HERE, "_codex_usage.csv")
TENTATIVAS = max(1, int(os.environ.get("ESP_CODEX_TENTATIVAS", "1") or "1"))   # an error: the next engine answers
PARALELO = max(1, int(os.environ.get("ESP_CODEX_PARALELO", "3") or "3"))
DEADLINE_PADRAO = float(os.environ.get("ESP_CODEX_DEADLINE", "900") or "900")
FORA_SEG = float(os.environ.get("ESP_CODEX_FORA_H", "6") or "6") * 3600.0
_SEM = threading.BoundedSemaphore(PARALELO)
_LOG_LOCK = threading.Lock()
_EFF = {"minimal": "low", "low": "low", "medium": "medium", "high": "high", "xhigh": "high"}
FOLHA_MAX_MB = float(os.environ.get("ESP_CODEX_FOLHA_MAX_MB", "6") or "6")


class VisionTimeout(TimeoutError):
    """A chamada passou do `timeout` que o pipeline deu (a arvore daquela chamada foi morta)."""


class CodexFora(RuntimeError):
    """Login vencido, cota esgotada ou recurso ausente: nao adianta insistir nesta run."""


# ------------------------------------------------------------------ estado do motor
_FORA = {"tipo": "", "motivo": "", "ate": 0.0}
_SEM_IMAGEM = {"motivo": ""}
_ESTADO_LOCK = threading.Lock()
_CACHE = {"head": None, "ajuda": None, "login": None}

RX_LOGIN = re.compile(r"not logged in|codex login|please (?:log|sign) ?in|\b401\b|unauthori[sz]ed|"
                      r"invalid[_ ]?api[_ ]?key|refresh[_ ]?token|token (?:has )?expired|"
                      r"sign in again|authentication (?:failed|required)", re.I)
RX_COTA = re.compile(r"usage limit|rate[_ ]?limit|\b429\b|quota|too many requests|"
                     r"try again (?:at|in)|you'?ve hit your|purchase more credits|"
                     r"insufficient[_ ]credits|limit reached", re.I)
RX_SEM_IMAGEM = re.compile(r"image[_ ]generation[^\n]{0,60}(?:not (?:available|supported|enabled)|"
                           r"unknown|disabled|unavailable)|unknown feature|"
                           r"(?:do not|don't|cannot|can't) (?:have access to|generate) "
                           r"(?:an )?image", re.I)
RX_MODELO = re.compile(r"model[^\n]{0,40}(?:does not exist|not found|not supported|unknown)", re.I)


def _marca_fora(tipo, motivo, seg=None):
    if seg is None:                                    # the time Codex itself gives ("try again at 4:26 PM")
        import base
        seg = base.prazo_do_aviso(motivo) or FORA_SEG
    with _ESTADO_LOCK:
        _FORA.update(tipo=tipo, motivo=(motivo or tipo)[:200], ate=time.time() + float(seg))
    print("   [codex] FORA (%s): %s - nenhuma chamada nova ao Codex nesta etapa"
          % (tipo, (motivo or "")[:140]), flush=True)


def fora(papel="texto"):
    """'' = pode tentar. Senao, a frase curta do porque o Codex nao serve para `papel`."""
    with _ESTADO_LOCK:
        if _FORA["ate"] > time.time():
            return "%s: %s" % (_FORA["tipo"], _FORA["motivo"])
        if papel == "imagem" and _SEM_IMAGEM["motivo"]:
            return "sem geracao de imagem: " + _SEM_IMAGEM["motivo"]
    if not codex_head():
        return "Codex CLI nao encontrado (instale: npm install -g @openai/codex)"
    return ""


# ------------------------------------------------------------------ o executavel
def codex_head():
    """Como chamar o Codex nesta maquina. No Windows, `node codex.js` quando a instalacao e'
    do npm (evita o `codex.cmd`); senao o `codex` do PATH (instalador oficial / .exe)."""
    if _CACHE["head"] is not None:
        return list(_CACHE["head"])
    head = []
    fixo = (os.environ.get("ESP_CODEX_BIN") or "").strip()
    if fixo:
        if fixo.lower().endswith(".js"):
            head = ["node", fixo]
        elif fixo.lower().endswith(".py"):          # duble do harness
            head = [sys.executable, fixo]
        else:
            head = [fixo]
    elif os.name == "nt":
        js = os.path.join(os.environ.get("APPDATA", ""), "npm", "node_modules", "@openai",
                          "codex", "bin", "codex.js")
        node = shutil.which("node")
        if node and os.path.exists(js):
            head = [node, js]
    if not head:
        exe = shutil.which("codex")
        head = [exe] if exe else []
    _CACHE["head"] = head
    return list(head)


def _env():
    env = dict(os.environ)
    for k in list(env):
        ku = k.upper()
        if ku.startswith("CLAUDE") or ku.startswith("ANTHROPIC") or ku == "CLAUDECODE":
            env.pop(k, None)
    env.setdefault("NO_COLOR", "1")
    return env


def _consulta(args, timeout=60):
    """Comando curto do Codex que NAO fala com modelo (--help, --version, login status)."""
    head = codex_head()
    if not head:
        return 127, ""
    try:
        r = subprocess.run(head + list(args), capture_output=True, text=True, timeout=timeout,
                           encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL,
                           env=_env(), creationflags=NOWIN)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except Exception as e:
        return 1, "%s: %s" % (type(e).__name__, e)


def _tem(flag):
    """O `codex exec` desta maquina conhece a flag? (versoes velhas nao tem --ephemeral etc.)"""
    if _CACHE["ajuda"] is None:
        _rc, txt = _consulta(["exec", "--help"], 60)
        _CACHE["ajuda"] = txt or ""
    return flag in _CACHE["ajuda"]


def versao():
    rc, txt = _consulta(["--version"], 30)
    return (txt.strip().splitlines() or [""])[0][:60] if rc == 0 else ""


def logado(forca=False):
    """(logado, como) - pelo `codex login status`. So' a CATEGORIA sai daqui, nunca o texto
    do comando (ele pode trazer pedaco de chave mascarada)."""
    if _CACHE["login"] is not None and not forca:
        return _CACHE["login"]
    if not codex_head():
        _CACHE["login"] = (False, "sem Codex")
        return _CACHE["login"]
    rc, txt = _consulta(["login", "status"], 60)
    t = (txt or "").lower()
    if rc == 0 and "logged in" in t and "not logged" not in t:
        como = "ChatGPT" if "chatgpt" in t else ("chave de API" if "api key" in t else "sim")
        _CACHE["login"] = (True, como)
    else:
        _CACHE["login"] = (False, "nao logado (rode: codex login)")
    return _CACHE["login"]


def disponivel():
    """Codex instalado E logado. Barato: 1 `codex login status` por processo."""
    return bool(codex_head()) and logado()[0] and not fora("texto")


# QUALIDADE DA IA (the studio's selector, Codex only): the model and the highest effort per kind of task. The call's own
# effort still applies when it is lower (the video pick asks medium, the shot sheets ask low).
# (A ChatGPT login in Codex takes gpt-6-astra and the gpt-5.6 family; gpt-6-sol / gpt-6-luna answer "not supported when
# using Codex with a ChatGPT account" - checked 2026-09-26. A model the plan lacks falls back to the account default.)
# The user (2026-09-26): "melhor sempre ir de Astra, mas low e tal" -> one model, the preset only sets the effort.
PRESETS = {
    "rapida": {"texto": ("gpt-6-astra", "low"), "visao": ("gpt-6-astra", "low")},
    "equilibrada": {"texto": ("gpt-6-astra", "medium"), "visao": ("gpt-6-astra", "low")},
    "maxima": {"texto": ("gpt-6-astra", "high"), "visao": ("gpt-6-astra", "low")},
}
_NIVEL = ["minimal", "low", "medium", "high", "xhigh"]
_SEM_MODELO = set()          # preset models this account does not have: the account's default model answers instead


def preset(papel, effort):
    """(model or None, effort) for one call, from DG_CODEX_QUALIDADE (default: equilibrada)."""
    q = (os.environ.get("DG_CODEX_QUALIDADE") or "equilibrada").strip().lower()
    m, teto = PRESETS.get(q, PRESETS["equilibrada"]).get(papel, (None, effort))
    e = str(effort or "high").lower()
    if teto and e in _NIVEL and teto in _NIVEL and _NIVEL.index(e) > _NIVEL.index(teto):
        e = teto
    return (None if m in _SEM_MODELO else m), e


def modelo(effort="high"):
    m = (os.environ.get("ESP_CODEX_MODELO") or "").strip()
    return m or "codex (modelo padrao da conta)"


# ------------------------------------------------------------------ processo
def _mata_arvore(p):
    """Mata SO' esta chamada (node + codex.exe dela). Nunca outro Codex."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True,
                           timeout=30, creationflags=NOWIN)
        else:                                         # Mac 14/nov: the whole tree (node + its codex), like Parar
            import processos
            processos.encerra(p.pid, espera=5)
    except Exception:
        try:
            p.kill()
        except Exception:
            pass


def _roda(argv, entrada, cwd, timeout):
    p = subprocess.Popen(argv, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                         env=(codex_leve.env(_env()) if "image_generation" not in argv else _env()), creationflags=NOWIN)
    try:
        out, err = p.communicate(input=entrada, timeout=timeout)
    except subprocess.TimeoutExpired:
        _mata_arvore(p)
        try:
            p.communicate(timeout=20)
        except Exception:
            pass
        raise VisionTimeout("codex passou de %.0fs" % timeout)
    return p.returncode, out or "", err or ""


def _eventos(stdout):
    """Le' o JSONL do `--json`: id da sessao, texto final, uso, erros e caminhos de imagem."""
    ev = {"thread": "", "texto": "", "uso": {}, "erros": [], "arquivos": []}

    def anda(o):
        if isinstance(o, dict):
            for v in o.values():
                anda(v)
        elif isinstance(o, list):
            for v in o:
                anda(v)
        elif isinstance(o, str) and re.search(r"\.(png|jpe?g|webp)$", o.strip(), re.I):
            ev["arquivos"].append(o.strip())

    for ln in (stdout or "").splitlines():
        ln = ln.strip()
        if not ln.startswith("{"):
            continue
        try:
            o = json.loads(ln)
        except Exception:
            continue
        tipo = str(o.get("type") or "")
        if tipo == "thread.started":
            ev["thread"] = str(o.get("thread_id") or o.get("id") or "")
        elif tipo == "turn.completed":
            ev["uso"] = o.get("usage") or {}
        elif tipo in ("error", "turn.failed"):
            e = o.get("error") if isinstance(o.get("error"), dict) else {}
            ev["erros"].append(str(o.get("message") or e.get("message") or o)[:400])
        item = o.get("item") if isinstance(o.get("item"), dict) else {}
        if item.get("type") in ("agent_message", "assistant_message") and item.get("text"):
            ev["texto"] = str(item["text"])
        if item.get("type") == "error":
            ev["erros"].append(str(item.get("message") or item)[:400])
        anda(o)
    return ev


def _loga(tag, papel, n_img, effort, dur, uso, estado):
    try:
        novo = not os.path.exists(USAGE)
        with _LOG_LOCK:
            with open(USAGE, "a", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                if novo:
                    w.writerow(["ts", "iso", "papel", "modelo", "images", "effort", "input",
                                "cached", "output", "reasoning", "dur_s", "estado", "tag"])
                w.writerow([int(time.time()), time.strftime("%Y-%m-%d %H:%M"), papel,
                            modelo(effort), n_img, effort, uso.get("input_tokens", 0),
                            uso.get("cached_input_tokens", 0), uso.get("output_tokens", 0),
                            uso.get("reasoning_output_tokens", 0), round(dur, 1), estado, tag])
    except Exception:
        pass


def _classifica(txt):
    t = txt or ""
    if RX_LOGIN.search(t):
        return "login"
    if RX_COTA.search(t):
        return "cota"
    if RX_SEM_IMAGEM.search(t):
        return "sem_imagem"
    if RX_MODELO.search(t):
        return "modelo"
    return ""


def _argv(wd, saida_msg, effort, sandbox, imagens=(), gera=False, modelo_preset=None):
    a = codex_head() + ["exec", "--skip-git-repo-check", "-s", sandbox, "-C", wd]
    if _tem("--color"):
        a += ["--color", "never"]
    if _tem("--json"):
        a += ["--json"]
    if _tem("--output-last-message"):
        a += ["-o", saida_msg]
    if gera and _tem("--enable"):
        a += ["--enable", "image_generation"]
    if not gera and _tem("--ephemeral"):
        a += ["--ephemeral"]
    if os.environ.get("DG_CODEX_LEVE", "1") != "0":     # 10/dez: sem os conectores/plugins do aluno (~20% menos tokens por chamada)
        a += ["-c", "mcp_servers={}", "-c", "features.plugins=false"]
    if not gera:
        a += codex_leve.args()                          # 10/dez: Codex "sem maleta" (casa limpa, instrucoes curtas)
    m = (os.environ.get("ESP_CODEX_MODELO") or "").strip() or modelo_preset
    if m:
        a += ["-m", m]
    a += ["-c", 'model_reasoning_effort="%s"' % _EFF.get(str(effort or "high").lower(), "high")]
    for im in imagens:
        a += ["-i", im]
    return a + ["-"]


def _chama(prompt, papel, effort, timeout, tag, imagens=(), cwd=None, sandbox="read-only",
           valida=None, gera=False):
    """UMA pergunta ao Codex. Devolve o texto final (ou, com `gera`, o dict de eventos).

    Login/cota levantam `CodexFora` NA PRIMEIRA vez (sem re-tentativa: e' a guarda de conta).
    Pendurar levanta `VisionTimeout`. Resposta vazia/invalida re-tenta ate' TENTATIVAS."""
    motivo = fora(papel)
    if motivo:
        raise CodexFora(motivo)
    lg, como = logado()
    if not lg:                                    # GUARDA: sem login, nem nasce processo
        _marca_fora("login", como)
        raise CodexFora("login: " + como)
    lim = float(timeout or DEADLINE_PADRAO)
    tmp = tempfile.mkdtemp(prefix="codexesp_")
    wd = os.path.abspath(cwd) if cwd else tmp
    ultimo = ""
    try:
        m_preset, effort = preset(papel, effort)
        n_max, n = (TENTATIVAS if not gera else 1), -1
        while n + 1 < n_max:
            n += 1
            rot = tag if not n else "RETRY%d:%s" % (n, tag)
            saida_msg = os.path.join(tmp, "_ultima_%d.txt" % n)
            argv = _argv(wd, saida_msg, effort, sandbox, imagens, gera, m_preset)
            t0 = time.time()
            with _SEM:
                motivo = fora(papel)            # outro fio pode ter derrubado o motor
                if motivo:
                    raise CodexFora(motivo)
                try:
                    rc, out, err = _roda(argv, prompt, wd, lim)
                except VisionTimeout:
                    _loga(rot, papel, len(imagens), effort, time.time() - t0, {}, "TIMEOUT")
                    raise
            dur = time.time() - t0
            ev = _eventos(out)
            txt = ""
            try:
                if os.path.exists(saida_msg):
                    txt = io.open(saida_msg, encoding="utf-8", errors="replace").read().strip()
            except OSError:
                txt = ""
            txt = txt or ev["texto"].strip()
            # so' diagnostica quando FALHOU: um evento de erro transitorio no meio (reconexao,
            # ferramenta recusada) numa chamada que terminou bem nao pode derrubar o motor
            if rc != 0 or not txt:
                diag = "\n".join(ev["erros"] + [err[-1500:]] + ([txt[-400:]] if rc else []))
                tipo = _classifica(diag)
                if tipo in ("login", "cota"):
                    _loga(rot, papel, len(imagens), effort, dur, ev["uso"], tipo.upper())
                    _marca_fora(tipo, _resumo(diag))
                    raise CodexFora("%s: %s" % (tipo, _resumo(diag)))
                if tipo == "sem_imagem" and papel == "imagem":
                    _SEM_IMAGEM["motivo"] = _resumo(diag)
                if tipo == "modelo" and m_preset:            # the preset's model is not on this plan: the account's
                    _SEM_MODELO.add(m_preset)                  # default answers, at once (no waiting)
                    m_preset, n_max = None, n_max + 1
                    continue
                if tipo == "modelo":
                    _loga(rot, papel, len(imagens), effort, dur, ev["uso"], "MODELO")
                    _marca_fora("modelo", _resumo(diag))
                    raise CodexFora("modelo: %s" % _resumo(diag))
            if gera:
                ev["rc"], ev["txt"], ev["diag"] = rc, txt, (err or "")[-1500:]
                _loga(rot, papel, len(imagens), effort, dur, ev["uso"], "gen rc=%s" % rc)
                return ev
            ok = rc == 0 and bool(txt) and (valida is None or bool(valida(txt)))
            _loga(rot, papel, len(imagens), effort, dur, ev["uso"],
                  "ok" if ok else "INVALIDA/rc=%s" % rc)
            if ok:
                return txt
            ultimo = "rc=%s %s" % (rc, _resumo("\n".join(ev["erros"]) or err or txt))
            print("   [codex] resposta vazia/invalida em %.0fs [%s] - tentativa %d/%d (%s)"
                  % (dur, tag, n + 1, TENTATIVAS, ultimo[:100]), flush=True)
        raise RuntimeError("codex nao respondeu [%s]: %s" % (tag, ultimo or "?"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _resumo(txt):
    """The line that says WHY Codex failed. The real cause (quota, login, model) first; the noise of an MCP connector of
    the user's own Codex config (e.g. HeyGen asking for OAuth: 'rmcp::transport') never wins - measured 27/set: the
    reason saved was the HeyGen line while the true one was 'You've hit your usage limit'."""
    linhas = [l.strip() for l in (txt or "").splitlines() if l.strip() and "rmcp::" not in l]
    for l in reversed(linhas):
        if _classifica(l):
            return l[-220:]
    for l in reversed(linhas):
        if re.search(r"error|erro|fail", l, re.I):
            return l[-220:]
    return (linhas[-1][-220:] if linhas else "sem saida do codex")


# ------------------------------------------------------------------ TEXTO
SEM_FERRAMENTA = ("Answer directly in this single reply: do not run commands, do not use tools, "
                  "do not read, create or edit any file. ")


def ask_text(prompt, effort="high", timeout=600, tag="text", valida=None):
    try:
        return _chama(SEM_FERRAMENTA + (prompt or ""), "texto", effort, timeout, tag or "text",
                      valida=valida)
    except VisionTimeout:
        raise
    except CodexFora as e:
        print("   [codex] texto pulado: %s" % str(e)[:140], flush=True)
        return ""
    except Exception as e:
        print("   [codex] texto falhou [%s]: %s" % (tag, str(e)[:200]), flush=True)
        return ""


# ------------------------------------------------------------------ VISAO
def _reduz(caminho, pasta):
    """Folha de contato gigante: JPEG de 2048 px (a decisao e' de composicao, nao de pixel)."""
    try:
        if os.path.getsize(caminho) <= FOLHA_MAX_MB * 1e6:
            return caminho
        from PIL import Image
        im = Image.open(caminho)
        im.thumbnail((2048, 2048))
        alvo = os.path.join(pasta, os.path.splitext(os.path.basename(caminho))[0] + "_2k.jpg")
        im.convert("RGB").save(alvo, "JPEG", quality=86)
        return alvo
    except Exception:
        return caminho


def ask_vision(frames, prompt, effort="medium", timeout=300, tag="visao"):
    frames = [os.path.abspath(str(f)) for f in (frames or []) if f and os.path.exists(str(f))]
    if not frames:
        return ""
    tmp = tempfile.mkdtemp(prefix="codexvis_")
    try:
        imgs = [_reduz(f, tmp) for f in frames]
        cab = ("%d image(s) are attached to this message, in order. Look at them directly. "
               % len(imgs))
        return _chama(SEM_FERRAMENTA + cab + (prompt or ""), "visao", effort, timeout,
                      tag or "visao", imagens=imgs)
    except VisionTimeout:
        raise
    except CodexFora as e:
        print("   [codex] visao pulada: %s" % str(e)[:140], flush=True)
        return ""
    except Exception as e:
        print("   [codex] visao falhou [%s]: %s" % (tag, str(e)[:200]), flush=True)
        return ""
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


ask_images = ask_vision


# ------------------------------------------------------------------ IMAGEM
ENVELOPE_GEN = ("Generate an image with your image generation tool and SAVE it as a PNG file "
                "named %s.png in the current working directory. Do NOT draw it with code, do "
                "NOT write scripts, do NOT create any other file. Answer with one short line as "
                "soon as the file exists. The image: %s")


def _pasta_codex():
    return os.environ.get("CODEX_HOME") or os.path.join(os.path.expanduser("~"), ".codex")


def _colhe(path, ev, t0):
    """O PNG desta chamada que ficou fora da pasta: pelos caminhos citados nos eventos ou
    pela pasta `generated_images/<id desta sessao>/`. Nunca o 'mais novo' de outra sessao."""
    cands = []
    for a in ev.get("arquivos") or []:
        if os.path.isfile(a):
            cands.append(a)
    th = ev.get("thread") or ""
    if th:
        base = os.path.join(_pasta_codex(), "generated_images")
        for d in [os.path.join(base, th)] + [os.path.join(base, x) for x in
                                             (os.listdir(base) if os.path.isdir(base) else [])
                                             if th in x]:
            if os.path.isdir(d):
                for f in os.listdir(d):
                    cands.append(os.path.join(d, f))
    boas = []
    for c in cands:
        try:
            if (c.lower().endswith((".png", ".jpg", ".jpeg", ".webp")) and
                    os.path.abspath(c) != os.path.abspath(path) and
                    os.path.getmtime(c) >= t0 - 2 and os.path.getsize(c) > 100):
                boas.append(c)
        except OSError:
            continue
    if not boas:
        return False
    src = max(boas, key=os.path.getmtime)
    return _para_png(src, path)


def _para_png(src, destino):
    try:
        from PIL import Image
        im = Image.open(src)
        im.load()
        if im.mode not in ("RGB", "RGBA"):
            im = im.convert("RGB")
        im.save(destino, "PNG")
        return True
    except Exception:
        try:
            shutil.copyfile(src, destino)
            return True
        except Exception:
            return False


def _imagem_valida(p):
    try:
        if os.path.getsize(p) <= 100:
            return False
        from PIL import Image
        with Image.open(p) as im:
            im.verify()
        with Image.open(p) as im:
            if (im.format or "").upper() != "PNG":
                im.load()
                im.convert("RGB").save(p + ".tmp.png", "PNG")
        if os.path.exists(p + ".tmp.png"):
            os.replace(p + ".tmp.png", p)
        return True
    except Exception:
        return False


def gen_image(key, prompt, out_dir=None, ref=None, timeout=900, tentativas=2, effort="high"):
    """(path, segundos, msg) - o MESMO contrato do `gemini_esp.gen_image`. Cache por chave."""
    wd = os.path.abspath(out_dir or os.path.join(HERE, "img"))
    os.makedirs(wd, exist_ok=True)
    path = os.path.join(wd, "%s.png" % key)
    if os.path.exists(path):
        return path, 0.0, "cache"
    t = time.perf_counter()
    desc = (prompt or "").strip()
    motivo = ""
    refs = [os.path.abspath(ref)] if ref and os.path.exists(ref) else []
    for n in range(max(1, tentativas)):
        fm = fora("imagem")
        if fm:
            return None, time.perf_counter() - t, "SEM ARQUIVO: codex fora (%s)" % fm
        t0 = time.time()
        try:
            ev = _chama(ENVELOPE_GEN % (key, desc), "imagem", effort, timeout, "gen:%s" % key,
                        imagens=refs, cwd=wd, sandbox="workspace-write", gera=True)
        except CodexFora as e:
            return None, time.perf_counter() - t, "SEM ARQUIVO: codex fora (%s)" % e
        except VisionTimeout as e:
            motivo = "timeout: %s" % e
            continue
        except Exception as e:
            motivo = "%s: %s" % (type(e).__name__, str(e)[:160])
            continue
        if not os.path.exists(path):
            _colhe(path, ev, t0)
        if os.path.exists(path) and _imagem_valida(path):
            return path, time.perf_counter() - t, ("ok" if n == 0 else "ok (%da tentativa)" % (n + 1))
        if os.path.exists(path):
            try:
                os.remove(path)          # arquivo quebrado nao pode virar cache
            except OSError:
                pass
        motivo = _resumo("\n".join(ev.get("erros") or []) or ev.get("diag") or
                         ev.get("txt") or "") or "o Codex respondeu sem gravar a imagem"
        if _SEM_IMAGEM["motivo"]:
            break
        desc = desc.split(". Shot on")[0][:900]      # 2a tentativa: pedido mais curto
    return None, time.perf_counter() - t, "SEM ARQUIVO: " + (motivo or "sem mensagem")


# ------------------------------------------------------------------ saude
def smoke(timeout=300):
    """1 texto + 1 visao, EM SEQUENCIA (nunca em paralelo). Nenhuma geracao."""
    rel, ok = [], True
    head = codex_head()
    rel.append("codex: %s" % ("encontrado (%s)" % (versao() or "?") if head else "NAO encontrado"))
    lg, como = logado()
    rel.append("login: %s" % (como if lg else "NAO logado"))
    if not (head and lg):
        return False, "\n".join(rel)
    t0 = time.time()
    r = ask_text('Responda com exatamente isto e nada mais: {"ok":1}', effort="low",
                 timeout=timeout, tag="smoke_texto")
    bom = '"ok"' in (r or "") and "1" in (r or "")
    ok &= bom
    rel.append("texto  : %s  (%.0fs) %r" % ("OK" if bom else "FALHOU", time.time() - t0,
                                            (r or "")[:70]))
    if fora("visao"):
        rel.append("visao  : PULADA (%s)" % fora("visao"))
        return False, "\n".join(rel)
    t0 = time.time()
    tmp = tempfile.mkdtemp(prefix="codexsmoke_")
    try:
        from PIL import Image, ImageDraw
        p = os.path.join(tmp, "smoke_codex.png")
        im = Image.new("RGB", (480, 270), (245, 245, 245))
        ImageDraw.Draw(im).rectangle([120, 70, 360, 200], fill=(200, 30, 30))
        im.save(p)
        r = ask_vision([p], "Answer with one word: what COLOR is the rectangle?", effort="low",
                       timeout=timeout, tag="smoke_visao")
        bom = "red" in (r or "").lower() or "verm" in (r or "").lower()
        ok &= bom
        rel.append("visao  : %s  (%.0fs) %r" % ("OK" if bom else "FALHOU", time.time() - t0,
                                                (r or "")[:70]))
    except Exception as e:
        ok = False
        rel.append("visao  : ERRO %s: %s" % (type(e).__name__, str(e)[:120]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return ok, "\n".join(rel)


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--qual", action="store_true")
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--texto", default="")
    ap.add_argument("--timeout", type=int, default=300)
    a = ap.parse_args()
    if a.qual:
        lg, como = logado()
        print("codex: %s | versao: %s | login: %s"
              % ("sim" if codex_head() else "NAO", versao() or "-", como))
        sys.exit(0 if (codex_head() and lg) else 1)
    elif a.smoke:
        bom, rel = smoke(a.timeout)
        print(rel)
        print("RESULTADO:", "PASS" if bom else "FAIL")
        sys.exit(0 if bom else 1)
    elif a.texto:
        print(ask_text(a.texto, timeout=a.timeout))
    else:
        print(__doc__)
