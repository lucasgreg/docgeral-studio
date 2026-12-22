# -*- coding: utf-8 -*-
"""claude_esp.py - the Claude CLI (the student's own Claude login) as an engine for text and for looking at images.
It never makes images. Headless: `claude -p` reads the question from stdin and answers in JSON; for images the files are
copied into a clean folder and Claude may use only its Read tool there.

Same contract as the other engines: disponivel(), fora(papel), ask_text(...), ask_vision(...).
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time

CLAUDE = os.environ.get("CLAUDE_BIN") or shutil.which("claude") or shutil.which("claude.cmd") or "claude"
MODELO = os.environ.get("DG_CLAUDE_MODELO", "sonnet")            # fast and good at reading; the student may change it
PARALELO = int(os.environ.get("DG_CLAUDE_PARALELO", "4") or "4")
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_SEM = threading.BoundedSemaphore(max(1, PARALELO))
_FORA = {"motivo": "", "ate": 0.0}
_CACHE = {}
RX_FORA = re.compile(r"usage limit|rate limit|\b429\b|quota|not logged in|please run /login|invalid api key|"
                     r"authentication|unauthori[sz]ed|\b401\b|credit balance", re.I)


class VisionTimeout(TimeoutError):
    """Claude passed the time the pipeline gave it (its process tree was killed)."""


def _env():
    """The environment without the variables of a Claude session that may be running above this one (a studio started
    from inside Claude Code would hand its own session token to the child, and that token is not the student's login)."""
    e = dict(os.environ)
    dentro = "CLAUDECODE" in e or "CLAUDE_CODE_ENTRYPOINT" in e
    for k in list(e):
        ku = k.upper()
        if ku == "CLAUDECODE" or ku.startswith("CLAUDE_CODE_") or ku.startswith("CLAUDE_AGENT_") or ku in ("CLAUDE_PID", "CLAUDE_EFFORT"):
            e.pop(k, None)
        elif dentro and ku == "ANTHROPIC_BASE_URL":
            e.pop(k, None)
    return e


def logado():
    if "login" in _CACHE:
        return _CACHE["login"]
    ok = False
    try:
        r = subprocess.run([CLAUDE, "auth", "status", "--json"], capture_output=True, text=True, timeout=40,
                           env=_env(), creationflags=NOWIN, encoding="utf-8", errors="replace")
        ok = bool(json.loads(r.stdout or "{}").get("loggedIn"))
    except Exception:                                   # noqa: BLE001 - not installed / old version: not available
        ok = False
    _CACHE["login"] = ok
    return ok


def disponivel():
    return bool(shutil.which(CLAUDE) or os.path.exists(CLAUDE)) and logado()


def fora(papel="texto"):
    if papel == "imagem":
        return "o Claude não gera imagem"
    if _FORA["ate"] > time.time():
        return _FORA["motivo"]
    return ""


def _mata(p):
    import processos                        # the tree through Windows: taskkill /T hung for minutes on a busy PC (27/set)
    processos.encerra(p.pid, espera=5)


ULTIMO_USO = {}


def _anota_uso(d):
    """Mac (14/nov): what each Claude call spent (the CLI's own count), in <project>/diretor/_claude_usage.csv and in
    ULTIMO_USO for the director's log line. Tokens only - never the prompt or the answer."""
    u = d.get("usage") if isinstance(d.get("usage"), dict) else {}
    if not u:
        return
    lin = {"entrada": int(u.get("input_tokens") or 0), "cache_lido": int(u.get("cache_read_input_tokens") or 0),
           "cache_criado": int(u.get("cache_creation_input_tokens") or 0), "saida": int(u.get("output_tokens") or 0),
           "segundos": round(float(d.get("duration_ms") or 0) / 1000, 1), "modelo": MODELO}
    ULTIMO_USO.clear()
    ULTIMO_USO.update(lin)
    pasta = os.environ.get("ESP_MOTORES_DIR") or ""
    if pasta and os.path.isdir(pasta):
        f = os.path.join(pasta, "_claude_usage.csv")
        novo = not os.path.exists(f)
        try:
            with open(f, "a", encoding="utf-8") as h:
                if novo:
                    h.write("hora,modelo,entrada,cache_lido,cache_criado,saida,segundos\n")
                h.write(f"{time.strftime('%H:%M:%S')},{MODELO},{lin['entrada']},{lin['cache_lido']},{lin['cache_criado']},"
                        f"{lin['saida']},{lin['segundos']}\n")
        except OSError:
            pass


# 15/dez: o Sonnet fica so no plano; olhar imagens e tarefas pequenas vao de Haiku (poupa o limite do Claude Pro)
MODELO_LEVE = os.environ.get("DG_CLAUDE_MODELO_LEVE", "haiku")
TAGS_LEVES = ("diretor_videos", "diretor_estoque", "diretor_visual", "diretor_efeitos", "traduz_tela", "promessa",
              "seguranca", "text")


def _roda(prompt, cwd, timeout, ferramentas="", effort="", modelo=""):
    argv = [CLAUDE, "-p", "--output-format", "json", "--model", modelo or MODELO, "--tools", ferramentas]
    # 4/dez: sem isto cada chamada levava os conectores (MCP), plugins e skills do Claude do aluno: 177 mil tokens
    # antes de ler o pedido ("responda ok" custava 177k; assim ~3k). DG_CLAUDE_LEVE=0 volta ao jeito antigo.
    if os.environ.get("DG_CLAUDE_LEVE", "1") != "0":
        argv += ["--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}', "--setting-sources", "",
                 "--disable-slash-commands", "--no-session-persistence",
                 "--system-prompt", "You are a precise assistant working for a documentary video studio. "
                 "Follow the user's instructions exactly and give only the requested output."]
    ef = (os.environ.get("DG_CLAUDE_ESFORCO") or effort or "").lower()     # Mac (16/nov): the hidden thinking was ~60% of the
    if ef in ("low", "medium", "high", "xhigh", "max"):                     # tokens of a plan (56 mil escritos, 21 mil visíveis)
        argv += ["--effort", ef]
    if ferramentas:
        argv += ["--allowedTools", ferramentas, "--add-dir", cwd]
    import vagas                                                    # 21/dez: limite do computador inteiro (todos os vídeos juntos)
    with _SEM, vagas.uma("claude", int(os.environ.get("DG_CLAUDE_GLOBAL", "2") or 2)):
        p = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, cwd=cwd,
                             env=_env(), creationflags=NOWIN, text=True, encoding="utf-8", errors="replace",
                             shell=CLAUDE.lower().endswith((".cmd", ".bat")))
        try:
            out, _ = p.communicate(prompt, timeout=timeout)
        except subprocess.TimeoutExpired:
            _mata(p)
            raise VisionTimeout("claude passou de %ds" % timeout)
    try:
        d = json.loads(out[out.find("{"):])
    except ValueError:
        d = {"is_error": True, "result": out}
    txt = str(d.get("result") or "")
    _anota_uso(d)
    if d.get("is_error") or p.returncode:
        if RX_FORA.search(txt + out):
            _FORA.update(motivo="Claude sem login ou sem cota: " + txt[:120], ate=time.time() + 6 * 3600)
        raise RuntimeError("claude: " + (txt or out)[:160])
    return txt.strip()


def ask_text(prompt, effort="high", timeout=600, tag="text", valida=None):
    wd = tempfile.mkdtemp(prefix="dgclaude_")
    try:
        return _roda("Answer directly in this single reply, without using any tool.\n\n" + prompt, wd, timeout, effort=effort,
                     modelo=MODELO_LEVE if str(tag).startswith(TAGS_LEVES) else MODELO)
    finally:
        shutil.rmtree(wd, ignore_errors=True)


def ask_vision(frames, prompt, effort="medium", timeout=300, tag="visao"):
    frames = [str(f) for f in (frames or []) if f and os.path.exists(str(f))]
    if not frames:
        return ""
    wd = tempfile.mkdtemp(prefix="dgclaudev_")
    try:
        nomes = []
        for i, f in enumerate(frames):
            nm = "%02d_%s" % (i, os.path.basename(f))
            shutil.copy(f, os.path.join(wd, nm))
            nomes.append(nm)
        pedido = ("Use the Read tool to look at each of these image files in the current folder, in this order: %s. "
                  "Then answer in a single reply, without any other tool.\n\n%s" % (", ".join(nomes), prompt))
        return _roda(pedido, wd, timeout, ferramentas="Read", modelo=MODELO_LEVE)
    finally:
        shutil.rmtree(wd, ignore_errors=True)


ask_images = ask_vision
