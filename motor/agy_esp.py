# -*- coding: utf-8 -*-
"""agy_esp.py - o LLM da PIPELINE ESPIRITUALIDADE rodando no agy (Antigravity CLI).

ORDEM DO DONO (19/09/2026): o Codex esta' SEM COTA ate' 21-22/09. Nem o PLANO nem a
IMAGEM podem passar por ele. Entao este modulo troca os dois backends do piloto:

    plan2.ask()  -> ask_text(...)                   (Gemini 3.8 Flash, texto)
    gen.gen_one()-> gen_image(...)                  (NANO BANANA 2, imagem)

O CONTRATO E' O MESMO do Codex, de proposito - quem chama nao sabe a diferenca:

    ask_text(prompt, effort, timeout, tag)          -> str
    gen_image(key, prompt, out_dir, timeout, ...)   -> (path, segundos, msg)

A RECEITA foi copiada de `CANALREAL_STUDIO\\engine\\agy_backend.py` (transporte,
parser, resgate do brain) e de `acquire_real.gen_image` (deteccao de cota). NADA e'
importado de la': este arquivo e' auto-contido de proposito, para a pipeline
congelada nao ficar amarrada ao CANALREAL.

TRANSPORTE. O `agy -p` DROPA o stdout fora de TTY no Windows, entao toda chamada
roda dentro de um ConPTY (pywinpty). O watchdog que mata a arvore quando o agy
pendura e' o do `vision._spawn_read` do discovery_editor (SO' LEITURA: importado por
caminho, nunca editado); sem ele, cai para a copia local equivalente daqui.

PROMPT LONGO. Windows limita o argv a ~32k chars. Acima de LONG_PROMPT_CHARS o
prompt vai para `prompt.txt` no workdir e o `-p` vira "leia o prompt.txt".

O FLAG PERIGOSO. `--dangerously-skip-permissions` so' entra na GERACAO DE IMAGEM.
Texto nunca usa. A trava contra "agy vira agente de codigo" e' a regra de permissao
`deny: command(*)` no settings.json do agy (deny e' absoluto, provado 19/09) -
garantida por `ensure_permissions()` antes de cada chamada. SEM `--sandbox` (no
Windows ele pede UAC a cada chamada).

COTA. A cota do Nano Banana 2 e' de JANELA: ~60 imagens, ~1h50 fechada. Aqui a
janela fechada NAO desiste (o dono quer o video inteiro): `espera_janela()` dorme
ate' o reset anunciado e sonda de 10 em 10 min com uma geracao barata.

CHAVES. Nenhuma. A sessao do agy e' a do DONO (oauth do Antigravity); este modulo
so' confere que o arquivo de credencial EXISTE - nunca le', nunca imprime.

uso:
    python agy_esp.py --smoke            # 1 texto + 1 geracao (barato)
    python agy_esp.py --texto "..."      # uma pergunta
"""
from __future__ import annotations
import os
import re
import sys
import json
import time
import shutil
import tempfile
import threading
import subprocess

HERE = os.path.abspath(os.path.dirname(__file__))
AGY = (os.environ.get("AGY_BIN") or shutil.which("agy") or shutil.which("agy.exe")
       or os.path.join(os.path.expanduser("~"), ".local", "bin", "agy")
       or os.path.join(os.environ.get("LOCALAPPDATA", ""), "agy", "bin", "agy.exe"))
MODELO_BASE = os.environ.get("AGY_MODEL", "gemini-3.8-flash-high")
MODELO_DIRETOR = os.environ.get("AGY_MODEL_DIRETOR", "claude-sonnet-4-6")
# Pro: gemini-4-carbon não disponível → usa flash-high como reserva do diretor
MODELO_DIRETOR_RESERVA = os.environ.get("AGY_MODEL_DIRETOR_RESERVA", "gemini-3.8-flash-high")
TENTATIVAS = int(os.environ.get("AGY_TENTATIVAS", "3"))
DEADLINE_PADRAO = float(os.environ.get("AGY_DEADLINE", "900"))
USAGE = os.path.join(os.environ.get("ESP_MOTORES_DIR") or HERE, "_agy_usage.csv")
_ESC = chr(27)
_LOG_LOCK = threading.Lock()
_SONNET_FORA = {"ate": 0.0}

# o slug do agy ja' diz o esforco: gemini-3.8-flash-{low|medium|high}
_EFF = {"minimal": "low", "low": "low", "medium": "medium", "high": "high", "xhigh": "high"}

# UMA CHAMADA DE CADA VEZ? NAO: medido em 19/09 no CANALREAL, 4 geracoes em voo
# funcionam; em 21/09 o dono rodou com 8 em voo (8/8 sem 429) e esse virou o padrao.
# O semaforo existe so' para o teto nao virar rajada.
PARALELO = int(os.environ.get("AGY_PARALELO", "8"))
_SEM = threading.BoundedSemaphore(max(1, PARALELO))


def _usa_diretor(tag=""):
    t = str(tag or "")
    return any(x in t for x in ("diretor_plano", "diretor_arte", "diretor_corrige", "diretor_assuntos", "diretor_espinha"))


_MODELOS = {"lista": None, "t": 0.0}
_MODELOS_LOCK = threading.Lock()


def disponiveis():
    """2/dez: os modelos que o agy aceita HOJE (`agy models`), guardados por 6 h. O Google trocou tudo por
    gemini-4-hydrogen-* e o estudio chamava nomes que nao existiam mais ("model ... is not recognized").
    [] = nao deu para perguntar (entao nada e trocado)."""
    with _MODELOS_LOCK:
        if _MODELOS["lista"] is not None and time.time() - _MODELOS["t"] < 6 * 3600:
            return _MODELOS["lista"]
        lista = []
        try:
            r = subprocess.run([AGY, "models"], capture_output=True, text=True, timeout=45)
            lista = [ln.split()[0] for ln in (r.stdout or "").splitlines()
                     if re.match(r"^[a-z0-9][a-z0-9.\-]+\s", ln.strip() + " ") and "-" in ln.split()[0]]
        except Exception:                                      # noqa: BLE001 - sem lista = como antes
            lista = []
        _MODELOS["lista"], _MODELOS["t"] = lista, (time.time() if lista else time.time() - 6 * 3600 + 300)
        return lista


def ajusta(nome, effort="high"):
    """O nome pedido, se o agy ainda o aceita; senao o modelo disponivel mais proximo no mesmo esforco."""
    lista = disponiveis()
    if not lista or nome in lista:
        return nome
    ef = {"minimal": "low", "low": "low", "medium": "medium", "high": "high", "xhigh": "xhigh"}.get(
        str(effort or "high").lower(), "high")
    m = re.match(r"^.*-(low|medium|high|xhigh)$", nome or "")
    ef = m.group(1) if m else ef
    for alvo in (ef, "high", "medium", "low", "xhigh"):
        for x in lista:
            if x.endswith("-" + alvo) and not x.startswith("gpt-"):
                return x
    return lista[0]


def modelo(effort="high", tag=""):
    if _usa_diretor(tag) and not os.environ.get("AGY_MODEL"):
        base = MODELO_DIRETOR_RESERVA if _SONNET_FORA["ate"] > time.time() else MODELO_DIRETOR
    else:
        base = MODELO_BASE
    if base.startswith(("claude-", "gemini-pro-orchestrator")):
        return ajusta(base, effort)
    m = re.match(r"^(.*?)-(low|medium|high|xhigh)$", base)
    raiz = m.group(1) if m else base
    return ajusta("%s-%s" % (raiz, _EFF.get(str(effort or "high").lower(), "high")), effort)


# ------------------------------------------------------------------ permissoes
_PERM = {"ok": False}


def ensure_permissions():
    """Garante `deny: command(*)` + `allow: read_file/write_file` no settings.json do
    agy. Idempotente, so' ADICIONA (nunca remove regra do dono), `.bak` uma vez."""
    if _PERM["ok"]:
        return True
    try:
        p = os.path.join(os.path.expanduser("~"), ".gemini", "antigravity-cli", "settings.json")
        cfg = {}
        if os.path.isfile(p):
            with open(p, "r", encoding="utf-8") as f:
                cfg = json.load(f) or {}
        perms = cfg.get("permissions") or {}
        allow = list(perms.get("allow") or [])
        deny = list(perms.get("deny") or [])
        mudou = False
        for r in ("read_file(*)", "write_file(*)"):
            if r not in allow:
                allow.append(r)
                mudou = True
        if "command(*)" not in deny:
            deny.append("command(*)")
            mudou = True
        if mudou:
            perms["allow"], perms["deny"] = allow, deny
            perms.setdefault("ask", [])
            cfg["permissions"] = perms
            if os.path.isfile(p) and not os.path.isfile(p + ".pre_esp_deny_cmd"):
                shutil.copy2(p, p + ".pre_esp_deny_cmd")
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8") as f:
                json.dump(cfg, f, indent=2, ensure_ascii=False)
        _PERM["ok"] = True
        return True
    except Exception as e:
        print("[agy] aviso: nao consegui garantir permissoes (%s)" % type(e).__name__, flush=True)
        return False


# ------------------------------------------------------------------ transporte
# o watchdog do discovery_editor da casa (so' existe na maquina do dono; sem ele vale a copia
# local). Caminho montado a partir da pasta do usuario - nada de caminho de maquina no pacote.
_VISION_PATH = os.environ.get("ESP_VISION_PATH") or ""


class VisionTimeout(TimeoutError):
    """agy pendurou alem do timeout (arvore de processos ja' foi morta)."""


def _clean_env_local():
    env = dict(os.environ)
    for k in list(env):
        ku = k.upper()
        if ku.startswith("CLAUDE") or ku.startswith("ANTHROPIC") or ku == "CLAUDECODE":
            env.pop(k, None)
    return env


def _strip_local(s):
    s = re.sub(_ESC + r"\][^\x07\x1b]*(?:\x07|" + _ESC + r"\\)", "", s)
    s = re.sub(_ESC + r"[P_X^].*?" + _ESC + r"\\", "", s, flags=re.S)
    s = re.sub(_ESC + r"\[[0-?]*[ -/]*[@-~]", "", s)
    s = re.sub(_ESC + r"[@-Z\\-_]", "", s)
    return s.replace("\r\n", "\n").replace("\r", "\n")


_clean_env, _strip = _clean_env_local, _strip_local
_V = None
try:                                   # o watchdog PROVADO do discovery (SO' LEITURA)
    if os.path.exists(_VISION_PATH):
        import importlib.util as _iu
        _sp = _iu.spec_from_file_location("vision_discovery_esp", _VISION_PATH)
        _V = _iu.module_from_spec(_sp)
        _sp.loader.exec_module(_V)
        # rebind pelo globals(): a excecao do watchdog TEM de ser a mesma classe que o
        # `_spawn_read` levanta, senao o `except VisionTimeout` daqui nao pega.
        globals().update(VisionTimeout=_V.VisionTimeout, _clean_env=_V.clean_env,
                         _strip=_V.strip_ansi)
except Exception:
    _V = None

_PADRAO_LONGO = "24000" if os.name == "nt" else "180000"
LONG_PROMPT_CHARS = int(os.environ.get("LONG_PROMPT_CHARS", _PADRAO_LONGO) or _PADRAO_LONGO)


def _argv_prompt_para_arquivo(argv, workdir):
    """argv gigante estoura o ConPTY do Windows: o prompt vai pro prompt.txt."""
    try:
        i = argv.index("-p")
    except ValueError:
        return argv
    if i + 1 >= len(argv) or len(argv[i + 1]) < LONG_PROMPT_CHARS:
        return argv
    os.makedirs(workdir, exist_ok=True)
    with open(os.path.join(workdir, "prompt.txt"), "w", encoding="utf-8") as f:
        f.write(argv[i + 1])
    curto = ("The full task is in the file prompt.txt in the current working directory "
             "(read it with your file tool). Follow it EXACTLY and answer ONLY in the "
             "format it asks for. Do not summarize the file; produce the requested output.")
    out = list(argv)
    out[i + 1] = curto
    if "--add-dir" not in out:
        out += ["--add-dir", workdir]
    return out


def _spawn_mac(argv, workdir, timeout=None):
    """Mac (17/nov): `agy -p --output-format json` responde limpo no stdout sem precisar de winpty."""
    import subprocess
    timeout = float(timeout or DEADLINE_PADRAO)
    argv = _argv_prompt_para_arquivo(argv, workdir)
    p = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         cwd=workdir, env=_clean_env(), text=True, encoding="utf-8", errors="replace",
                         start_new_session=True)
    try:
        out, _ = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            import processos
            processos.encerra(p.pid, espera=5)
        except Exception:
            p.kill()
        raise VisionTimeout("agy pendurou %.0fs (timeout=%.0fs)" % (timeout, timeout))
    return _strip(out or "").strip()


def _spawn_local(argv, workdir, timeout=None):
    """Copia enxuta do `vision._spawn_read`. Deadline so' enquanto o processo vive;
    morto = espera o EOF."""
    if os.name != "nt":
        return _spawn_mac(argv, workdir, timeout=timeout)
    from winpty import PtyProcess
    import subprocess
    timeout = float(timeout or DEADLINE_PADRAO)
    argv = _argv_prompt_para_arquivo(argv, workdir)
    t0 = time.time()
    proc = PtyProcess.spawn(argv, cwd=workdir, env=_clean_env(), dimensions=(50, 200))
    ch, done, last = [], threading.Event(), [t0]

    def rd():
        try:
            while True:
                try:
                    d = proc.read(8192)
                except Exception:
                    break
                if d:
                    ch.append(d)
                    last[0] = time.time()
                elif not proc.isalive():
                    break
        finally:
            done.set()

    threading.Thread(target=rd, daemon=True).start()
    morto = None
    while not done.wait(0.25):
        agora = time.time()
        try:
            vivo = bool(proc.isalive())
        except Exception:
            vivo = False
        if not vivo:
            morto = morto or agora
            if agora - max(morto, last[0]) >= 6.0:
                break
            continue
        morto = None
        if agora - t0 >= timeout:
            try:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                                   capture_output=True, timeout=30)
                else:                                 # Mac 14/nov: the tree, not taskkill (it does not exist here)
                    import processos
                    processos.encerra(proc.pid, espera=5)
            except Exception:
                pass
            try:
                proc.pty.cancel_io()
                proc.close(force=True)
            except Exception:
                pass
            done.wait(3.0)
            raise VisionTimeout("agy pendurou %.0fs (timeout=%.0fs)" % (agora - t0, timeout))
    try:
        proc.pty.cancel_io()
        proc.close(force=True)
    except Exception:
        pass
    return _strip("".join(ch)).strip()


def _spawn(argv, workdir, timeout=None):
    ensure_permissions()
    if _V is not None:
        return _V._spawn_read(argv, workdir, timeout=timeout)
    return _spawn_local(argv, workdir, timeout=timeout)


# ------------------------------------------------------------------ parser
RX_ENV = re.compile(r'\{"conversation_id"')
RX_FENCE = re.compile(r"^\s*```[a-zA-Z]*\s*\n(.*?)\n\s*```\s*$", re.S)
RX_RABO = re.compile(r"\n\s*(?:#+\s*)?(?:\*\*)?\s*"
                     r"(summary of work|resumo do trabalho|summary:|what i did)\b.*$",
                     re.I | re.S)


def _envelope(texto):
    """O `--output-format json` fecha a resposta num objeto; pega o ULTIMO valido."""
    melhor = {}
    for m in RX_ENV.finditer(texto or ""):
        i = m.start()
        prof = 0
        for j in range(i, len(texto)):
            if texto[j] == "{":
                prof += 1
            elif texto[j] == "}":
                prof -= 1
                if prof == 0:
                    try:
                        d = json.loads(texto[i:j + 1])
                        if isinstance(d, dict) and ("response" in d or "usage" in d):
                            melhor = d
                    except Exception:
                        pass
                    break
    return melhor


def limpa(resposta):
    """Tira cerca de codigo e o rabo de 'Summary of Work'. A ORDEM IMPORTA: corta o
    rabo PRIMEIRO (senao a cerca deixa de casar `^...$` e os crases vazam no JSON)."""
    t = (resposta or "").strip()
    for _ in range(2):
        t2 = RX_RABO.sub("", t).strip()
        if t2:
            t = t2
        m = RX_FENCE.match(t)
        if m:
            t = m.group(1).strip()
    return t


def _loga(tag, effort, dur, usage, estado):
    try:
        import csv
        novo = not os.path.exists(USAGE)
        with _LOG_LOCK:
            with open(USAGE, "a", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                if novo:
                    w.writerow(["ts", "iso", "effort", "input", "output", "thinking",
                                "total", "dur_s", "estado", "tag"])
                w.writerow([int(time.time()), time.strftime("%Y-%m-%d %H:%M"), effort,
                            usage.get("input_tokens", 0), usage.get("output_tokens", 0),
                            usage.get("thinking_tokens", 0), usage.get("total_tokens", 0),
                            round(dur, 1), estado, tag])
    except Exception:
        pass


def _chama(argv, wd, timeout, effort, tag, valida=None):
    """1 tentativa + (TENTATIVAS-1) re-tentativas quando a resposta vem VAZIA,
    INVALIDA ou a chamada pendura. Pendurou em todas -> VisionTimeout sobe.
    QUOTA/SESSÃO: sai na primeira detecção, sem retry (troca de IA no llm.py)."""
    ultimo = None
    for n in range(max(1, TENTATIVAS)):
        t0 = time.time()
        rot = tag if not n else ("RETRY%d:%s" % (n, tag))
        try:
            with _SEM:
                bruto = _spawn(argv, wd, timeout=timeout)
        except VisionTimeout as e:
            _loga(rot, effort, time.time() - t0, {}, "TIMEOUT")
            print("  [agy] %s" % e, flush=True)
            ultimo = e
            continue
        dur = time.time() - t0
        env = _envelope(bruto)
        resp = env.get("response") if env else None
        txt = limpa(resp if resp is not None else bruto)
        usage = (env.get("usage") or {}) if env else {}
        estado = (env.get("status") or "?") if env else "SEM_ENVELOPE"
        err_msg = str((env.get("error") if env else "") or "")
        ok = bool(txt.strip()) and estado != "ERROR" and (valida is None or bool(valida(txt)))
        _loga(rot, effort, dur, usage, estado if ok else ("INVALIDA/" + str(estado)))
        if ok:
            return txt
        if RX_EXAUSTO.search(err_msg + "\n" + (bruto or "")):
            if _usa_diretor(tag) and "--model" in argv:
                mi = argv.index("--model") + 1
                if mi < len(argv) and argv[mi] == MODELO_DIRETOR and MODELO_DIRETOR != MODELO_DIRETOR_RESERVA:
                    _SONNET_FORA["ate"] = time.time() + (_prazo_reset(err_msg or bruto) or 3600)
                    argv = list(argv)
                    argv[mi] = modelo(effort, tag=tag)
                    print("  [agy] ⚡ %s sem cota -> trocando para %s agora" % (MODELO_DIRETOR, argv[mi]), flush=True)
                    continue  # tenta a reserva do diretor UMA vez
            # quota ou sessão: sai imediatamente sem mais retries
            print("  [agy] ⚡ sem cota/sessão [%s]: %s — trocando de IA" % (tag, (err_msg or _motivo(bruto))[:120]), flush=True)
            if re.search(r"\b503\b|no capacity|UNAVAILABLE|high demand|overloaded", err_msg + (bruto or "")[:600], re.I):
                try:                                    # 18/nov: Google sem capacidade: as outras chamadas não insistem por 10 min
                    import llm as _llm
                    for _papel in ("visao", "texto"):
                        _llm._marca_fora("agy", _papel, "Google sem capacidade (503): volta em 10 min", 600)
                except Exception:                       # noqa: BLE001
                    pass
            elif re.search(r"(?i)quota reached|resets in", err_msg + (bruto or "")[:600]):
                try:                                    # 4/dez: cota do plano acabou ("Resets in 126h"): o resto do vídeo
                    import llm as _llm                  # não tenta o agy de novo a cada chamada (perdia 5-10 s cada)
                    seg = _prazo_reset(err_msg or bruto) or 3600
                    for _papel in ("visao", "texto"):
                        _llm._marca_fora("agy", _papel, "agy sem cota do plano (volta em %dh)" % (seg // 3600), seg)
                except Exception:                       # noqa: BLE001
                    pass
            break
        print("  [agy] resposta vazia/invalida (%s%s) em %.0fs [%s] - tentativa %d/%d"
              % (estado, (": " + err_msg[:100]) if err_msg else "", dur, tag, n + 1, TENTATIVAS), flush=True)
    if ultimo is not None:
        raise ultimo
    return ""


# ------------------------------------------------------------------ TEXTO
SEM_FERRAMENTA_TEXTO = (
    "Answer directly in this single reply: do not use tools, do not run commands, do "
    "not write or run code, do not create or edit any file. ")
LEIA_E_RESPONDA = (
    "Read prompt.txt once and then answer directly in this reply: do not use any other "
    "tool, do not run commands, do not write or run code, do not create or edit any "
    "file. ")
TETO_TEXTO = float(os.environ.get("AGY_TETO_TEXTO", "1200"))


def _longo(prompt):
    return len(prompt or "") >= LONG_PROMPT_CHARS


def ask_text(prompt, effort="high", timeout=600, tag="text", valida=None):
    """Mesma assinatura de `vision.ask_text`. SEM flag perigoso (o agy le' o proprio
    prompt.txt sem auto-aprovacao - medido 15/09)."""
    wd = tempfile.mkdtemp(prefix="agyesp_")
    try:
        pre = LEIA_E_RESPONDA if _longo(prompt) else SEM_FERRAMENTA_TEXTO
        lim = min(float(timeout or DEADLINE_PADRAO), TETO_TEXTO)
        argv = [AGY, "-p", pre + prompt, "--model", modelo(effort, tag=tag),
                "--disable-slash-commands", "--output-format", "json",
                "--print-timeout", "%ds" % max(30, int(lim) - 20)]
        return _chama(argv, wd, lim, effort, tag or "text", valida=valida)
    finally:
        shutil.rmtree(wd, ignore_errors=True)


# ------------------------------------------------------------------ VISAO
# O QC DE VISAO do STUDIO (folha de contato dos clipes de banco) precisa DISTO, e o `agy_esp`
# do filme aprovado NAO TINHA: o `stock_ptbr.qc()` chamava `A.ask_vision`, levantava
# AttributeError e caia calado no `except` ("falhou - sigo sem QC neste lote"). Era por isso
# que o turbo deixou passar o letreiro de neon em INGLES (#142), o quadro branco (#69) e a mao
# moderna com esmalte (#58). A receita e' a do `agy_backend.ask_vision` do CANALREAL, provada
# em producao: as imagens sao COPIADAS para um workdir proprio e o agy le' dali (`--add-dir`),
# nunca um caminho da maquina dentro do prompt.
TETO_VISAO = float(os.environ.get("AGY_TETO_VISAO", "300"))
SEM_FERRAMENTA_VISAO = (
    "Do not run commands, do not write or run code, do not create or edit any file. ")


def ask_vision(frames, prompt, effort="medium", timeout=300, tag="visao"):
    """Mesma assinatura de `vision.ask_images`: N imagens + 1 pergunta -> texto."""
    frames = [str(f) for f in (frames or []) if f and os.path.exists(str(f))]
    if not frames:
        return ""
    wd = tempfile.mkdtemp(prefix="agyvis_")
    try:
        nomes = []
        for i, f in enumerate(frames):
            nm = "%02d_%s" % (i, os.path.basename(f))
            try:
                shutil.copy(f, os.path.join(wd, nm))
            except Exception:
                continue
            nomes.append(nm)
        if not nomes:
            return ""
        full = ("Image files in the current directory: %s. View every image directly and "
                "answer in a single pass. %s%s"
                % (", ".join(nomes), SEM_FERRAMENTA_VISAO, prompt))
        lim = min(float(timeout or DEADLINE_PADRAO), TETO_VISAO)
        argv = [AGY, "-p", full, "--model", modelo(effort, tag=tag),
                "--disable-slash-commands", "--dangerously-skip-permissions", "--add-dir", wd,
                "--output-format", "json",
                "--print-timeout", "%ds" % max(30, int(lim) - 20)]
        try:
            return _chama(argv, wd, lim, effort, tag or "visao")
        except VisionTimeout as e:
            print("  [agy/visao] %s" % e, flush=True)
            return ""
    finally:
        shutil.rmtree(wd, ignore_errors=True)


ask_images = ask_vision


def ask_json(prompt, effort="high", timeout=600, tag="json", tipo=list, exige=None):
    """ask_text que so' aceita resposta com JSON do tipo pedido. Devolve (obj, nota).
    `exige(obj) -> bool`: a resposta VAZIA (`[]`) tambem e' JSON valido, e sem este filtro a
    re-tentativa nao acontecia - o bloco 3 do harness voltou vazio e virou fallback a toa."""
    def _v(t):
        o = _acha_json(t, tipo)
        if o is None:
            return False
        return bool(exige(o)) if exige else bool(o)
    try:
        txt = ask_text(prompt, effort=effort, timeout=timeout, tag=tag, valida=_v)
    except VisionTimeout as e:
        return None, "timeout (%s)" % e
    obj = _acha_json(txt, tipo)
    if obj is None:
        return None, "sem JSON valido na resposta (%d chars)" % len(txt or "")
    if exige and not exige(obj):
        return None, "JSON valido mas sem o conteudo pedido"
    return obj, "ok"


def _acha_json(txt, tipo=list):
    """Pega o maior bloco JSON do tipo pedido dentro do texto."""
    if not txt:
        return None
    ab, fe = ("[", "]") if tipo is list else ("{", "}")
    i = txt.find(ab)
    while i >= 0:
        prof = 0
        for j in range(i, len(txt)):
            c = txt[j]
            if c == ab:
                prof += 1
            elif c == fe:
                prof -= 1
                if prof == 0:
                    try:
                        o = json.loads(txt[i:j + 1])
                        if isinstance(o, tipo):
                            return o
                    except Exception:
                        pass
                    break
        i = txt.find(ab, i + 1)
    return None


# ------------------------------------------------------------------ COTA (janela)
# DUAS COISAS DIFERENTES USAM O MESMO 429:
#   PICO   - muitas chamadas no mesmo segundo. Passa sozinho; backoff resolve.
#   JANELA - "You have exhausted your capacity on this model", ~1h50 de reset.
#            Backoff NAO resolve. Aqui a janela vira PORTA FECHADA global e a
#            geracao ESPERA (ordem do dono: o video tem que sair inteiro).
# Pro (18/nov): ampliado para cobrir sessão expirada, não autenticado e modelos indisponíveis
# → qualquer destes faz o llm.py trocar de IA na hora, sem ficar minutos retentando
RX_EXAUSTO = re.compile(
    r"resource[_ ]exhausted|quota|rate.?limit|429|too many requests"
    r"|not (?:logged|authenticated|authorized)|session expired|invalid.?token"
    r"|unauthenticated|unauthorized|no.?credit|overloaded|capacity|billing"
    r"|model.*not.*available|not found.*model|unknown model",
    re.I
)
RX_JANELA = re.compile(r"exhausted your capacity|quota (?:window|reset)|"
                       r"previs[aã]o de reset|reset da cota|cota for restabelecid", re.I)
RX_QUANDO = re.compile(r"(\d{1,2})\s*h\s*(\d{1,2})\s*m", re.I)
BACKOFF = [20, 40, 80]
_EXAUSTO = {"n": 0}
_PORTA = {"ate": 0.0, "fechadas": 0}
_PORTA_LOCK = threading.Lock()


def _fecha_janela(saida, key=""):
    m = RX_QUANDO.search(saida or "")
    seg = (int(m.group(1)) * 3600 + int(m.group(2)) * 60) if m else 6600   # 1h50 medido
    seg = max(300, min(seg, 6 * 3600))
    with _PORTA_LOCK:
        novo = time.time() + seg
        if novo <= _PORTA["ate"]:
            return
        _PORTA["ate"] = novo
        _PORTA["fechadas"] += 1
    print("   [gen/cota] JANELA do Nano Banana 2 esgotada (%s). Fecho a geracao por "
          "%.0f min - vou ESPERAR e sondar de 10 em 10 min." % (key or "?", seg / 60.0),
          flush=True)


def janela_fechada():
    with _PORTA_LOCK:
        return _PORTA["ate"] > time.time()


def janela_stats():
    with _PORTA_LOCK:
        return dict(_PORTA)


# 27/set (medido no teste de ponta a ponta): com a cota de imagem do agy esgotada, CADA imagem descia a corrente inteira
# (nb2 -> lite -> pro -> imagen3, ~45 s cada = ~3 min) e levava 429 em todos os degraus; a imagem seguinte fazia tudo de
# novo. Corrente inteira sem cota = o agy sai da fila de IMAGEM ate' o reset que ELE MESMO informa ("Resets in 148h0m19s"
# = 6 dias; sem aviso, 1h50 medido), para TODOS os videos deste PC (dados/agy_cota.json: so' prazo e motivo, nenhuma
# credencial). O llm pergunta aqui (fora / fora_ate) e pula direto para o proximo motor. O texto do agy nao muda.
SEM_COTA_IMG_SEG = 6600
SEM_COTA_IMG_MAX = 7 * 24 * 3600
RX_RESET = re.compile(r"resets?\s+in\s+(?:(\d+)\s*d(?:ays?)?\s*)?(?:(\d+)\s*h\s*)?(?:(\d+)\s*m)?", re.I)
_SEM_COTA_IMG = {"ate": 0.0, "motivo": ""}
_DISCO = {"mtime": None}


def _prazo_reset(motivo):
    """Seconds until the reset the agy announced ('Resets in 148h0m19s'), or None."""
    m = RX_RESET.search(motivo or "")
    if not m or not any(m.groups()):
        return None
    d, h, mi = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + 60


def _arq_cota():
    try:
        import base
        return base.DADOS / "agy_cota.json"
    except Exception:
        return None


def _le_disco():
    f = _arq_cota()
    try:
        mt = f.stat().st_mtime
    except (OSError, AttributeError):
        return
    if _DISCO["mtime"] == mt:
        return
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
        ate = float(d.get("ate") or 0)
    except Exception:
        return
    _DISCO["mtime"] = mt
    with _PORTA_LOCK:
        if ate > _SEM_COTA_IMG["ate"]:
            _SEM_COTA_IMG["ate"], _SEM_COTA_IMG["motivo"] = ate, str(d.get("motivo") or "")[:120]


def marca_sem_cota_imagem(motivo, seg=None):
    seg = max(300.0, min(float(seg or _prazo_reset(motivo) or SEM_COTA_IMG_SEG), SEM_COTA_IMG_MAX))
    with _PORTA_LOCK:
        _SEM_COTA_IMG["ate"] = max(_SEM_COTA_IMG["ate"], time.time() + seg)
        _SEM_COTA_IMG["motivo"] = str(motivo or "")[:120]
        d = dict(_SEM_COTA_IMG)
    f = _arq_cota()
    if f is None:
        return
    try:
        import base
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name("%s.%d.tmp" % (f.name, os.getpid()))
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        base.troca(tmp, f)
    except Exception:
        pass


def fora_ate(papel="imagem"):
    """Until when the IMAGE is out (epoch), 0 = can try. The text is never out here."""
    if papel != "imagem":
        return 0.0
    _le_disco()
    with _PORTA_LOCK:
        ate = _SEM_COTA_IMG["ate"]
    return ate if ate > time.time() else 0.0


def fora(papel="texto"):
    """'' = pode tentar. So' a IMAGEM sai da fila, e so' quando a corrente inteira ficou sem cota."""
    ate = fora_ate(papel)
    if not ate:
        return ""
    with _PORTA_LOCK:
        motivo = _SEM_COTA_IMG["motivo"]
    return ("sem cota de imagem em todos os modelos até %s (%s)"                     # a data na frente: o resumo corta
            % (time.strftime("%d/%m %H:%M", time.localtime(ate)), motivo[:70]))


SONDA = ("a single small smooth grey stone resting on a plain dark surface, soft "
         "single light, minimal, no text, no logo")


def espera_janela(sonda_cada=600, limite=6 * 3600):
    """Dorme ate' o reset anunciado e SONDA de 10 em 10 min com uma geracao barata.
    Devolve True quando a janela reabriu. NUNCA desiste antes de `limite`."""
    t0 = time.time()
    while janela_fechada():
        with _PORTA_LOCK:
            falta = max(0.0, _PORTA["ate"] - time.time())
        if time.time() - t0 > limite:
            print("   [gen/cota] limite de espera (%.0f min) estourado" % (limite / 60.0), flush=True)
            return False
        dorme = min(max(30.0, falta), float(sonda_cada))
        print("   [gen/cota] esperando a janela: faltam %.0f min (durmo %.0f min)"
              % (falta / 60.0, dorme / 60.0), flush=True)
        time.sleep(dorme)
        if falta - dorme > 1:
            continue
        # o relogio do reset passou: SONDA barata
        wd = os.path.join(HERE, "_sonda")
        alvo = os.path.join(wd, "sonda_cota.png")
        try:
            if os.path.exists(alvo):
                os.remove(alvo)
        except OSError:
            pass
        p, _s, m = gen_image("sonda_cota", SONDA, wd, timeout=300, tentativas=1, _sonda=True)
        if p:
            with _PORTA_LOCK:
                _PORTA["ate"] = 0.0
                _EXAUSTO["n"] = 0
            print("   [gen/cota] janela REABRIU (sonda ok em %.0f min de espera)"
                  % ((time.time() - t0) / 60.0), flush=True)
            return True
        print("   [gen/cota] sonda ainda recusada (%s); espero mais 10 min" % m[:80], flush=True)
        with _PORTA_LOCK:
            _PORTA["ate"] = time.time() + sonda_cada
    return True


# ------------------------------------------------------------------ RESGATE
# O AGY DESENHA E NAO CONSEGUE ENTREGAR (medido 19/09): copiar o PNG para a pasta
# exigiria terminal, e o nosso settings.json nega `command(*)` de proposito. A imagem
# existe o tempo todo em ~/.gemini/antigravity-cli/brain/<sessao>/<key>_<ts>.jpg.
# Entao nos buscamos - mesmo "transporte por arquivo" que a visao ja' usa.
BRAIN = os.path.join(os.path.expanduser("~"), ".gemini", "antigravity-cli", "brain")
_EXT_IMG = (".png", ".jpg", ".jpeg", ".webp")
_TOMADOS = set()
_TOM_LOCK = threading.Lock()
# BITMAP JA' ENTREGUE -> chave que ficou com ele. O `_TOMADOS` sozinho nao bastava: ele guarda o
# CAMINHO no brain, e o agy as vezes deixa o mesmo desenho em dois caminhos (sessoes diferentes,
# copia com outro nome). Com 4 geracoes em voo, duas chaves pegavam dois caminhos e recebiam o
# MESMO bitmap - foi o que aconteceu em 19/09 com `beat_23`/`beat_39` (1m46 de distancia na
# tela!) e com `khepri_solar_transformation_diagram`/`mechanical_clockwork_cosmos_diagram`.
# A lei do dono e' "cada asset aparece uma vez so'", entao o desempate final e' o CONTEUDO.
_HASHES = {}
_SEMEADO = {"dir": None}


def _md5(p):
    import hashlib
    h = hashlib.md5()
    with open(p, "rb") as f:
        for ch in iter(lambda: f.read(1 << 20), b""):
            h.update(ch)
    return h.hexdigest()


def _semeia_hashes(destino_dir):
    """le' uma vez os PNGs que ja' estao na pasta: o cache de ontem tambem conta como entregue."""
    with _TOM_LOCK:
        if _SEMEADO["dir"] == destino_dir:
            return
        _SEMEADO["dir"] = destino_dir
    try:
        arquivos = [f for f in os.listdir(destino_dir)
                    if f.lower().endswith(".png") and not f.startswith("_")]
    except OSError:
        return
    for f in arquivos:
        try:
            d = _md5(os.path.join(destino_dir, f))
        except OSError:
            continue
        with _TOM_LOCK:
            _HASHES.setdefault(d, os.path.splitext(f)[0])


def resgata(key, destino, desde):
    """Traz do `brain` do agy a imagem desta geracao. True quando `destino` existe.
    So' arquivo NOVO conta (`desde`), e o NOME e' o desempate (o agy quase sempre usa
    a `key`); o lance sem nome casado so' pega arquivo que ninguem tomou - e, desde
    19/09, nenhum lance pode entregar um BITMAP que outra chave ja' levou."""
    if os.path.exists(destino) and os.path.getsize(destino) > 1000:
        return True
    _semeia_hashes(os.path.dirname(destino) or ".")
    if not os.path.isdir(BRAIN):
        return False
    corte = float(desde) - 5.0
    casados, avulsos = [], []
    try:
        sessoes = list(os.scandir(BRAIN))
    except OSError:
        return False
    for s in sessoes:
        try:
            if not s.is_dir() or s.stat().st_mtime < corte:
                continue
            for f in os.scandir(s.path):
                if not f.is_file() or not f.name.lower().endswith(_EXT_IMG):
                    continue
                st = f.stat()
                if st.st_mtime < corte or st.st_size < 1000:
                    continue
                (casados if f.name.startswith(key) else avulsos).append((st.st_mtime, f.path))
        except OSError:
            continue
    with _TOM_LOCK:
        for lote in (casados, avulsos):
            for _mt, p in sorted(lote, reverse=True):
                if p in _TOMADOS:
                    continue
                _TOMADOS.add(p)
                try:
                    _para_png(p, destino)
                except Exception:
                    _TOMADOS.discard(p)
                    continue
                if not os.path.exists(destino):
                    continue
                try:
                    d = _md5(destino)
                except OSError:
                    return True
                dono = _HASHES.get(d)
                if dono and dono != key:
                    # este desenho ja' e' de outro beat: devolve o arquivo e tenta o proximo
                    # candidato (o `p` fica em _TOMADOS de proposito - nao serve para ninguem).
                    try:
                        os.remove(destino)
                    except OSError:
                        pass
                    print("   [gen/resgate] %s pegou o MESMO bitmap de %s - descarto e procuro "
                          "outro" % (key, dono), flush=True)
                    continue
                _HASHES[d] = key
                return True
    return False


def _para_png(src, destino):
    """O brain entrega JPEG; a pipeline inteira espera PNG no caminho pedido."""
    os.makedirs(os.path.dirname(destino) or ".", exist_ok=True)
    if src.lower().endswith(".png"):
        shutil.copyfile(src, destino)
        return
    from PIL import Image
    with Image.open(src) as im:
        im.convert("RGB").save(destino, "PNG")


# ------------------------------------------------------------------ GERACAO
# CORRENTE DE MODELOS DE IMAGEM (ordem do dono, 19/09). O teto do agy e' anunciado
# POR MODELO ("You have exhausted your capacity on THIS MODEL"), entao um 429 do Nano
# Banana 2 NAO e' motivo para parar o filme: desce um degrau da corrente e refaz o
# MESMO pedido. So' quando a corrente inteira recusa e' que se espera a janela.
# O PROMPT DE ESTILO E' O MESMO em todos os degraus - a consistencia visual entre os
# modelos depende disso (so' muda a frase que escolhe o motor).
NB2 = ("Use NANO BANANA 2 (the Gemini image model that accepts reference images, "
       "gemini-3.1-flash-image) to generate it; never the Pro image model.")
CORRENTE = [
    ("nb2", NB2),
    ("nb2-lite", "Use the NANO BANANA 2 LITE image model (the Flash-Lite Gemini image "
                 "model, gemini-3.1-flash-lite-image) to generate it."),
    ("nb-pro", "Use NANO BANANA PRO (the Gemini Pro image model, gemini-3.1-pro-image) "
               "to generate it: plain text-to-image, no reference image."),
    ("imagen3", "Use IMAGEN 3 (imagen-3.0-generate-002) to generate it."),
]
# degraus ligados (o harness mede quais existem de verdade e pode encurtar isto)
CORRENTE_ON = [d for d in (os.environ.get("AGY_CORRENTE") or "nb2,nb2-lite,nb-pro,imagen3").split(",") if d]
RX_MODELO_VISTO = re.compile(r"(gemini-[0-9.]+-(?:flash|pro)(?:-lite)?-image|"
                             r"imagen-[0-9.]+-generate-\d+|nano\s*banana(?:\s*(?:2|pro|lite))?)", re.I)
# A FRASE FINAL NAO E' ENFEITE, E' TEMPO DE RELOGIO (medido 20/09 na 1a run do STUDIO). O agy
# DESENHA a imagem em ~20 s e a deposita no proprio `brain`; depois ele passa MINUTOS tentando
# copia-la para a pasta - e nao consegue, porque a trava `deny: command(*)` existe de proposito
# (e' ela que impede o agy de virar agente de codigo). Ele entao escreve `convert_to_png.py`,
# `convert_to_png.ps1`, um `test.txt`... e so' para quando o timeout chega. Quem busca a imagem
# e' o nosso `resgata()`, que le' o brain direto. Entao o pedido agora AVISA que copiar nao e'
# tarefa dele: a imagem sai igual, a chamada acaba mais cedo.
ENVELOPE_GEN = ("Generate an image and SAVE it as a PNG file named %s.png in the current "
                "working directory. If you cannot write or copy the file, that is FINE and "
                "expected: generating the image is the whole task - do NOT write scripts, do "
                "NOT try to convert, copy or move any file, and do NOT retry. Answer with one "
                "short line as soon as the image exists. The image: %s")
RX_RUIM = re.compile(r"error|failed|refus|denied|cannot|unable|timeout|blocked|"
                     r"policy|rejected|quota|limit|\b4\d\d\b|\b5\d\d\b", re.I)


def _motivo(saida):
    linhas = [l.strip() for l in (saida or "").splitlines() if l.strip()]
    for l in reversed(linhas):
        if RX_RUIM.search(l):
            return l[-220:]
    return (linhas[-1][-220:] if linhas else "sem saida do agy")


def _modelo_visto(saida):
    """O que o transcript do agy deixou escapar sobre QUAL motor desenhou."""
    m = RX_MODELO_VISTO.search(saida or "")
    return m.group(1).lower() if m else ""


def conta_agy():
    """E-MAIL da conta agy ativa (ultimo login do cli.log). So' o e-mail, nada mais."""
    try:
        p = os.path.join(os.path.expanduser("~"), ".gemini", "antigravity-cli", "cli.log")
        if not os.path.exists(p):
            return "?"
        with open(p, encoding="utf-8", errors="replace") as f:
            txt = f.read()[-400000:]
        ms = re.findall(r"authenticated successfully as ([^\s\"']+)", txt, re.I)
        return ms[-1] if ms else "?"
    except Exception:
        return "?"


def roda_gen(instrucao, wd, timeout=900, effort="high", tag="gen", motor=None):
    """Roda UMA geracao no agy dentro de `wd` (onde o PNG nasce). Devolve
    (ok_do_transporte, saida) - quem confere o arquivo e' o chamador."""
    os.makedirs(wd, exist_ok=True)
    frase = motor if motor is not None else NB2
    texto = instrucao if (not frase or frase in instrucao) else (instrucao.rstrip() + " " + frase)
    argv = [AGY, "-p", texto, "--model", modelo(effort),
            "--dangerously-skip-permissions", "--add-dir", os.path.abspath(wd)]
    if timeout:
        argv += ["--print-timeout", "%ds" % max(60, int(timeout) - 20)]
    t0 = time.time()
    try:
        with _SEM:
            saida = _spawn(argv, os.path.abspath(wd), timeout=timeout or DEADLINE_PADRAO)
        _loga(tag, effort, time.time() - t0, {}, "gen")
        return True, saida
    except VisionTimeout as e:
        _loga(tag, effort, time.time() - t0, {}, "TIMEOUT")
        return False, "VisionTimeout: %s" % e
    except Exception as e:
        _loga(tag, effort, time.time() - t0, {}, "ERRO")
        return False, "%s: %s" % (type(e).__name__, str(e)[-300:])


def gen_image(key, prompt, out_dir=None, timeout=900, tentativas=2, effort="high",
              _sonda=False):
    """(path, segundos, msg). CACHE POR CHAVE: se img/<key>.png existe, nao gera.
    Porta fechada (janela de cota) devolve na hora - quem espera e' o chamador."""
    wd = os.path.abspath(out_dir or os.path.join(HERE, "img"))
    os.makedirs(wd, exist_ok=True)
    path = os.path.join(wd, "%s.png" % key)
    if os.path.exists(path):
        return path, 0.0, "cache"
    if janela_fechada() and not _sonda:
        return None, 0.0, "cota fechada (janela do Nano Banana 2)"
    t = time.perf_counter()
    desc = (prompt or "").strip()
    instrucao = ENVELOPE_GEN % (key, desc)
    motivo, n = "", 0
    while n < max(1, tentativas):
        n += 1
        t0 = time.time()
        ok, saida = roda_gen(instrucao, wd, timeout=timeout, effort=effort, tag="gen:%s" % key)
        if not os.path.exists(path):
            resgata(key, path, t0)
        if os.path.exists(path):
            return path, time.perf_counter() - t, ("ok" if n == 1 else "ok (%da tentativa)" % n)
        motivo = _motivo(saida)
        _loga_erro(key, motivo, saida)
        if RX_EXAUSTO.search(saida or ""):
            if RX_JANELA.search(saida or ""):
                _fecha_janela(saida, key)
                return None, time.perf_counter() - t, "cota fechada (janela do Nano Banana 2)"
            if _sonda:
                return None, time.perf_counter() - t, "SEM ARQUIVO: " + motivo
            _EXAUSTO["n"] += 1                                    # no cota: next model / next engine, no waiting
            return None, time.perf_counter() - t, "cota (quota): " + motivo
        # 2a tentativa: pedido mais curto (o estilo longo e' o que costuma travar)
        instrucao = ENVELOPE_GEN % (key, desc.split(". Shot on")[0][:900])
    return None, time.perf_counter() - t, "SEM ARQUIVO: " + (motivo or "sem mensagem")


def _loga_erro(key, motivo, saida):
    try:
        with _LOG_LOCK:
            with open(os.path.join(HERE, "_gen_erros.log"), "a", encoding="utf-8") as f:
                f.write("\n=== %s | %s | %s\n%s\n"
                        % (time.strftime("%H:%M:%S"), key, motivo, (saida or "")[-1500:]))
    except Exception:
        pass


# ------------------------------------------------------------------ saude
_CACHE_LOGIN = {}


def logado(forca=False):
    """Confere login do agy (arquivos legados OU `agy models` no agy 1.5+, onde o token fica no Keychain do Mac)."""
    if not (shutil.which(AGY) or os.path.exists(AGY)):
        return False
    g = os.path.join(os.path.expanduser("~"), ".gemini")
    if any(os.path.exists(os.path.join(g, *c)) for c in (("oauth_creds.json",),
                                                          ("antigravity-cli", "antigravity-oauth-token"))):
        return True
    if not forca and "ok" in _CACHE_LOGIN:
        return _CACHE_LOGIN["ok"]
    try:
        import subprocess
        exe = shutil.which(AGY) or AGY
        r = subprocess.run([exe, "models"], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           timeout=25, env=_clean_env(), encoding="utf-8", errors="replace")
        ok = r.returncode == 0 and "sign in" not in ((r.stdout or "") + (r.stderr or "")).lower()
    except Exception:
        ok = os.path.exists(os.path.join(g, "config", "config.json"))
    _CACHE_LOGIN["ok"] = ok
    return ok


def disponivel():
    """agy instalado + sessao do dono presente. NUNCA le' o conteudo do arquivo."""
    return logado()


def smoke(timeout=300):
    rel, ok = [], True
    rel.append("agy: %s | credencial do dono presente: %s"
               % (os.path.basename(AGY), "sim" if disponivel() else "NAO"))
    t0 = time.time()
    r = ask_text('Responda com exatamente isto e nada mais: {"ok":1}', effort="low",
                 timeout=timeout, tag="smoke_texto")
    bom = '"ok"' in (r or "") and "1" in (r or "")
    ok &= bom
    rel.append("texto  : %s  (%.0fs) %r" % ("OK" if bom else "FALHOU", time.time() - t0, (r or "")[:80]))
    t0 = time.time()
    wd = os.path.join(HERE, "_agy_smoke")
    p, s, m = gen_image("smoke_pedra", SONDA, wd, timeout=timeout, tentativas=1)
    bom = bool(p) and os.path.exists(p) and os.path.getsize(p) > 20000
    ok &= bom
    rel.append("geracao: %s  (%.0fs) %s" % ("OK" if bom else "FALHOU", s, m))
    return ok, "\n".join(rel)


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--texto", default="")
    ap.add_argument("--timeout", type=int, default=300)
    a = ap.parse_args()
    if a.smoke:
        bom, rel = smoke(a.timeout)
        print(rel)
        print("RESULTADO:", "PASS" if bom else "FAIL")
        sys.exit(0 if bom else 1)
    if a.texto:
        print(ask_text(a.texto, timeout=a.timeout))
    else:
        print(__doc__)
