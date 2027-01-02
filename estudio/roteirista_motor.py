"""Motor de roteiros: provedores + pipeline paralelo.
pesquisa (paralela) -> plano -> [capitulo -> revisao -> correcao] em paralelo -> montagem.
Sem dependencias externas (so biblioteca padrao do Python)."""
import glob
import hashlib
import estruturas as ESTR
import narrador as NAR
import random
import json, math, os, re, shutil, subprocess, sys, tempfile, threading, time, urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

BASE = os.path.dirname(os.path.abspath(__file__))
DADOS = os.path.join(os.path.dirname(BASE), "dados", "roteirista")          # tudo do Roteirista fica aqui (dados/roteirista)
DIRS = {"profiles": os.path.join(DADOS, "canais"), "blueprints": os.path.join(DADOS, "referencias"), "output": os.path.join(DADOS, "saida")}
CONFIG_PATH = os.path.join(DADOS, "config.json")
CHAVES = lambda: {}          # o estudio liga aqui a leitura de dados/chaves.json (liga() em roteirista.py)
for d in DIRS.values():
    os.makedirs(d, exist_ok=True)

DEFAULT_CONFIG = {
    # papel -> "provedor:modelo".  Provedores: agy-cli, claude-cli, codex-cli, anthropic, deepseek, openai, mock
    "roles": {
        "plan": "agy-cli:sonnet",
        "draft": "agy-cli:sonnet",
        "qa": "agy-cli:carbon",
        "desc": "agy-cli:flash",
        "blueprint": "agy-cli:carbon",
        "research": "agy-cli:flash",  # busca na web: agy-cli, codex-cli ou claude-cli
    },
    "effort": {"plan": "medium", "draft": "medium", "qa": "medium", "desc": "low", "blueprint": "high", "research": "high"},
    "keys": {"anthropic": "", "deepseek": "", "openai": ""},
    "concurrency": {"agy-cli": 8, "claude-cli": 8, "codex-cli": 6, "anthropic": 8, "deepseek": 16, "openai": 8, "mock": 50},
    "max_parallel_jobs": 8,
}
_cfg_lock = threading.Lock()


class _Pula(Exception):
    pass


def rapido():
    """15/dez: modo rapido (padrao): sem verificacao independente, sem revisao por IA que reescreve capitulo, sem auditoria criativa do Claude e sem conferencia da promessa por IA. DG_ROT_RAPIDO=0 volta ao completo."""
    return os.environ.get("DG_ROT_RAPIDO", "1") != "0"


def load_config():
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    if os.path.exists(CONFIG_PATH):
        try:
            user = json.load(open(CONFIG_PATH, encoding="utf-8"))
            for k, v in user.items():
                if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                    cfg[k].update(v)
                else:
                    cfg[k] = v
        except Exception:
            pass
    try:
        for p, v in CHAVES().items():          # as chaves do proprio estudio (Configuracoes > Chaves)
            if p in cfg["keys"] and v:
                cfg["keys"][p] = v
    except Exception:  # noqa: BLE001
        pass
    if not os.path.exists(CONFIG_PATH):
        cfg["roles"] = {"plan": "codex-cli:default", "draft": "deepseek:deepseek-chat", "qa": "deepseek:deepseek-chat", "desc": "deepseek:deepseek-chat", "blueprint": "codex-cli:default", "research": "codex-cli:default"}         # AGY Google Ultra na frente; Claude CLI guardado de reserva
    return cfg


def save_config(new):
    with _cfg_lock:
        cur = {}
        if os.path.exists(CONFIG_PATH):
            try:
                cur = json.load(open(CONFIG_PATH, encoding="utf-8"))
            except Exception:
                cur = {}
        for k, v in new.items():
            if k == "keys":
                cur.setdefault("keys", {})
                for p, val in v.items():
                    if val and not val.startswith("••"):
                        cur["keys"][p] = val
                    elif val == "":
                        cur["keys"][p] = ""
            elif isinstance(v, dict):
                cur.setdefault(k, {}).update(v)
            else:
                cur[k] = v
        json.dump(cur, open(CONFIG_PATH, "w", encoding="utf-8"), indent=2, ensure_ascii=False)


# ---------------------------------------------------------------- uso de tokens
_use_lock = threading.Lock()


def _track(cfg, provider, tin=0, tout=0, cache=0):
    u = cfg.get("_usage")
    if u is None:
        return
    with _use_lock:
        r = u.setdefault(provider, {"calls": 0, "in": 0, "out": 0, "cache": 0})
        r["calls"] += 1
        r["in"] += tin
        r["out"] += tout
        r["cache"] += cache


# ---------------------------------------------------------------- provedores
_sems = {}
_sem_lock = threading.Lock()


def _sem(provider, cfg):
    with _sem_lock:
        if provider not in _sems:
            _sems[provider] = threading.BoundedSemaphore(int(cfg["concurrency"].get(provider, 4)))
        return _sems[provider]


def _http_json(url, headers, body, timeout=600):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"content-type": "application/json", **headers})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def _anota_claude(cfg, model, effort, chars, d):
    """11/dez: consumo DETALHADO de cada chamada do Claude nos roteiros -> dados/roteirista/_claude_usage.csv (nunca o texto).
    Separa tokens novos, cache gravado, cache lido, saida, raciocinio e idas ao modelo (iterations); etapa vem de cfg['_etapa_ia']."""
    try:
        import uuid
        u = d.get("usage") or {}
        its = u.get("iterations") or []
        det = u.get("output_tokens_details") or {}
        mu = d.get("modelUsage") or {}
        arq = os.path.join(DADOS, "_claude_usage.csv")
        novo = not os.path.exists(arq)
        with open(arq, "a", encoding="utf-8") as f:
            if novo:
                f.write("id,hora,roteiro,etapa,modelo,esforco,chars_pedido,tokens_novos,cache_gravado,cache_lido,saida,raciocinio,idas,"
                        "idas_cache_gravado,idas_cache_lido,modelos,custo_usd,segundos_api\n")
            f.write(",".join(str(x).replace(",", " ") for x in (
                uuid.uuid4().hex[:12], time.strftime("%Y-%m-%d %H:%M:%S"), cfg.get("_rot_tag", ""), cfg.get("_etapa_ia", ""), model, effort or "",
                chars, u.get("input_tokens", 0), u.get("cache_creation_input_tokens", 0), u.get("cache_read_input_tokens", 0),
                u.get("output_tokens", 0), det.get("thinking_tokens", ""), len(its) or "",
                "+".join(str(i.get("cache_creation_input_tokens", 0)) for i in its), "+".join(str(i.get("cache_read_input_tokens", 0)) for i in its),
                "|".join(f"{k}:{(v or {}).get('inputTokens', '')}/{(v or {}).get('outputTokens', '')}" for k, v in mu.items()),
                d.get("total_cost_usd", ""), d.get("duration_api_ms", ""))) + "\n")
    except Exception:                                  # noqa: BLE001 - anotar nunca derruba o roteiro
        pass


class RoteiroCancelado(BaseException):
    """18/dez: o aluno apertou Cancelar. BaseException: nenhum "except Exception" do meio do caminho engole."""


def confere_cancelado(cfg):
    if ((cfg or {}).get("_job") or {}).get("_cancelado"):
        raise RoteiroCancelado()


def _roda_cli(cfg, cmd, input, cwd, timeout, env=None):
    """Como subprocess.run, mas o Cancelar consegue encerrar o processo (so os que este trabalho abriu)."""
    confere_cancelado(cfg)
    job = (cfg or {}).get("_job")
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=cwd, env=env, start_new_session=True)
    if job is not None:
        job.setdefault("_procs", set()).add(p)
        if job.get("_cancelado"):
            encerra_cli(p)
    try:
        out, err = p.communicate(input, timeout=timeout)
    except subprocess.TimeoutExpired:
        encerra_cli(p)
        p.communicate()
        raise
    finally:
        if job is not None:
            job.get("_procs", set()).discard(p)
    confere_cancelado(cfg)
    return subprocess.CompletedProcess(cmd, p.returncode, out, err)


def encerra_cli(p):
    try:
        os.killpg(p.pid, 9) if hasattr(os, "killpg") else p.kill()
    except Exception:  # noqa: BLE001 - ja terminou
        pass


def _call_claude_cli(model, system, prompt, effort, cfg, timeout=900, web=False):
    cwd = tempfile.mkdtemp(prefix="rot_")
    try:
        cmd = ["claude", "-p", "--model", model, "--output-format", "json",
               "--tools", "WebSearch,WebFetch" if web else "",
               "--system-prompt", system or "Voce e um roteirista profissional.",
               "--no-session-persistence", "--setting-sources", ""]
        if effort:
            cmd += ["--effort", effort]
        if web:
            cmd += ["--allowedTools", "WebSearch", "WebFetch"]
        r = _roda_cli(cfg, cmd, prompt, cwd, timeout)
        if r.returncode != 0 and effort and "effort" in (r.stderr or "").lower():
            cmd = [c for i, c in enumerate(cmd) if c != "--effort" and cmd[i - 1] != "--effort"]
            r = _roda_cli(cfg, cmd, prompt, cwd, timeout)
        try:
            d = json.loads(r.stdout)
        except Exception:
            d = None
        if r.returncode != 0 or (isinstance(d, dict) and d.get("is_error")):
            msg = str(d.get("result") or d.get("terminal_reason") or "") if isinstance(d, dict) else ""
            raise RuntimeError("claude-cli: " + (msg or (r.stderr or r.stdout))[:400])     # 30/nov: so a mensagem, nunca o JSON cru
        if not isinstance(d, dict):
            return r.stdout.strip()
        u = d.get("usage") or {}
        _anota_claude(cfg, model, effort, len(system or "") + len(prompt), d)
        _track(cfg, "claude-cli", (u.get("input_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0),
               u.get("output_tokens") or 0, u.get("cache_read_input_tokens") or 0)
        return (d.get("result") or "").strip()
    finally:
        shutil.rmtree(cwd, ignore_errors=True)


_AGY_BIN = lambda: os.environ.get("AGY_BIN") or shutil.which("agy") or os.path.join(os.path.expanduser("~"), ".local", "bin", "agy")
_AGY_MODEL_FORA = {}
_AGY_ENV_RX = re.compile(r'\{"conversation_id"')
_AGY_RABO_RX = re.compile(r"\n\s*(?:#+\s*)?(?:\*\*)?\s*(summary of work|resumo do trabalho|summary:|what i did)\b.*$", re.I | re.S)


def _agy_cadeia(model, effort):
    # AGY Pro: gemini-3.8-flash-{high/medium/low} + claude-sonnet-4-6 + claude-opus-4-6-thinking + gpt-oss-120b-medium
    # gemini-4-carbon e gemini-4-argon NÃO estão no Pro
    # IMPORTANTE: claude-sonnet-4-6 gasta a cota do Claude Pro do aluno — EVITAR como primeira opção
    ef = effort if effort in ("low", "medium", "high") else "high"
    m = (model or "flash").strip().lower()
    if m in ("sonnet", "claude-sonnet-4-6", "default", ""):
        # Pro: usa Flash-High primeiro (grátis no Google), só cai no Sonnet se Flash falhar
        c = [f"gemini-3.8-flash-{ef}", "gemini-3.8-flash-medium", "claude-sonnet-4-6"]
    elif m in ("opus", "claude-opus-4-6-thinking"):
        # máxima qualidade: Opus → Flash-High → Sonnet
        c = ["claude-opus-4-6-thinking", f"gemini-3.8-flash-{ef}", "claude-sonnet-4-6"]
    elif m in ("carbon", "gemini-4", "pro"):
        # Pro não tem carbon/argon → Flash-High
        c = [f"gemini-3.8-flash-{ef}", "gemini-3.8-flash-medium", "claude-sonnet-4-6"]
    elif m in ("flash", "gemini-3.8-flash"):
        # tarefas leves: Flash no effort pedido, fallback para medium
        c = [f"gemini-3.8-flash-{ef}", "gemini-3.8-flash-medium", "gemini-3.8-flash-low"]
    else:
        c = [model, f"gemini-3.8-flash-{ef}", "claude-sonnet-4-6"]
    try:                                       # 2/dez: so nomes que o agy aceita hoje (o Google troca os modelos)
        import sys as _sys
        _m = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "motor")
        if _m not in _sys.path:
            _sys.path.append(_m)
        import agy_esp as _agy
        c = [_agy.ajusta(x, ef) for x in c]
    except Exception:                          # noqa: BLE001 - sem a lista, como antes
        pass
    out = []
    for x in c:
        if x not in out:
            out.append(x)
    return out


def _agy_envelope(texto):
    melhor = {}
    for m in _AGY_ENV_RX.finditer(texto or ""):
        i, prof = m.start(), 0
        for j in range(i, len(texto)):
            if texto[j] == "{":
                prof += 1
            elif texto[j] == "}":
                prof -= 1
                if prof == 0:
                    try:
                        d = json.loads(texto[i:j + 1])
                        if isinstance(d, dict) and ("response" in d or "usage" in d or "error" in d):
                            melhor = d
                    except Exception:
                        pass
                    break
    return melhor


def _agy_prazo(txt):
    m = re.search(r"resets?\s+in\s+(?:(\d+)\s*d(?:ays?)?\s*)?(?:(\d+)\s*h\s*)?(?:(\d+)\s*m)?", txt or "", re.I)
    if m and any(m.groups()):
        d, h, mi = (int(x or 0) for x in m.groups())
        return max(300, d * 86400 + h * 3600 + mi * 60 + 60)
    return 3600


def _call_agy_cli(model, system, prompt, effort, cfg, timeout=900, web=False):
    exe = _AGY_BIN()
    if not (shutil.which(exe) or os.path.exists(exe)):
        raise RuntimeError("agy-cli: programa agy não encontrado")
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(("CLAUDE", "ANTHROPIC"))}
    env["PATH"] = f"{os.path.expanduser('~/.local/bin')}:/opt/homebrew/bin:/usr/local/bin:{env.get('PATH', '')}"
    pre = ("Use search_web to verify facts and sources on the web, then answer directly in this reply: "
           "do not run commands, do not write or run code, do not create or edit any file.\n\n" if web else
           "Answer directly in this single reply: do not use tools, do not run commands, "
           "do not write or run code, do not create or edit any file.\n\n")
    full = pre + ((system + "\n\n") if system else "") + prompt
    now = time.time()
    with _FORA_L:
        modelos = [m for m in _agy_cadeia(model, effort) if _AGY_MODEL_FORA.get(m, 0) <= now]
    if not modelos:
        raise RuntimeError("agy-cli: todos os modelos internos estão em pausa de limite agora")
    ult_erro = ""
    for m_slug in modelos:
        cwd = tempfile.mkdtemp(prefix="rotagy_")
        try:
            arg_p = full
            extra = []
            if len(full) >= 180000:
                with open(os.path.join(cwd, "prompt.txt"), "w", encoding="utf-8") as f:
                    f.write(((system + "\n\n") if system else "") + prompt)
                arg_p = ("Read prompt.txt once with read_file and follow its instructions exactly. "
                         "Answer directly in this reply: do not run commands, do not create or edit any file.")
                extra = ["--add-dir", cwd, "--settings",
                         '{"permissions":{"allow":["read_file(*)"],"deny":["command(*)","write_file(*)","edit_file(*)"]}}']
            cmd = [exe, "-p", arg_p, "--model", m_slug, "--disable-slash-commands",
                   "--output-format", "json", "--print-timeout", f"{max(60, int(timeout) - 20)}s"] + extra
            r = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                               cwd=cwd, env=env, timeout=timeout, encoding="utf-8", errors="replace")
            bruto = (r.stdout or "") + ("\n" + r.stderr if r.stderr else "")
            d = _agy_envelope(bruto)
            err = str((d.get("error") if d else "") or "")
            if d.get("status") == "ERROR" or (r.returncode != 0 and not d.get("response")):
                msg = err or bruto[-350:]
                ult_erro = f"{m_slug}: {msg[:220]}"
                if LIMITE_RX.search(msg):
                    with _FORA_L:
                        _AGY_MODEL_FORA[m_slug] = time.time() + _agy_prazo(msg)
                    continue
                raise RuntimeError("agy-cli: " + ult_erro)
            u = d.get("usage") or {}
            _track(cfg, "agy-cli", u.get("input_tokens") or 0, u.get("output_tokens") or 0, u.get("cache_read_tokens") or 0)
            txt = (d.get("response") if d else bruto) or ""
            txt = _AGY_RABO_RX.sub("", txt).strip()
            txt = re.sub(r"^\s*```[a-zA-Z]*\s*\n(.*?)\n\s*```\s*$", r"\1", txt, flags=re.S).strip()
            if txt:
                return txt
            ult_erro = f"{m_slug}: resposta vazia"
        finally:
            shutil.rmtree(cwd, ignore_errors=True)
    raise RuntimeError("agy-cli sem limite: " + (ult_erro or "sem resposta"))


def _codex_leve():
    import importlib.util
    m = sys.modules.get("codex_leve")
    if m is None:
        sp = importlib.util.spec_from_file_location("codex_leve", os.path.join(os.path.dirname(BASE), "motor", "codex_leve.py"))
        m = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(m)
        sys.modules["codex_leve"] = m
    return m


def _anota_codex(cmd, stdout, web, chars, ok):
    """10/dez: grava o consumo de CADA chamada do Codex dos roteiros em dados/roteirista/_codex_usage.csv (nunca o texto)."""
    try:
        u, buscas = {}, 0
        for ln in str(stdout or "").splitlines():
            if '"turn.completed"' in ln:
                u = (json.loads(ln).get("usage") or {})
            elif "web_search" in ln:
                buscas += 1
        modelo = cmd[cmd.index("-m") + 1] if "-m" in cmd else "padrao"
        arq = os.path.join(DADOS, "_codex_usage.csv")
        novo = not os.path.exists(arq)
        with open(arq, "a", encoding="utf-8") as f:
            if novo:
                f.write("hora,modelo,busca,chars_pedido,lidos,cache,escritos,pensamento,buscas,ok\n")
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')},{modelo},{int(web)},{chars},{u.get('input_tokens', 0)},{u.get('cached_input_tokens', 0)},"
                    f"{u.get('output_tokens', 0)},{u.get('reasoning_output_tokens', 0)},{buscas},{int(ok)}\n")
    except Exception:                                  # noqa: BLE001 - anotar nunca derruba o roteiro
        pass


def _call_codex_cli(model, system, prompt, cfg, timeout=900, web=False):
    cwd = tempfile.mkdtemp(prefix="rot_")
    out = os.path.join(cwd, "out.txt")
    try:
        full = (system + "\n\n" if system else "") + prompt
        cmd = ["codex"] + (["--search"] if web else []) + ["exec", "--skip-git-repo-check", "-s", "read-only", "--ephemeral", "--json", "-o", out]
        cmd += ["-c", 'model_reasoning_effort="%s"' % os.environ.get("DG_CODEX_ESFORCO", "low")]   # 9/dez: pesquisa = buscar e anotar; raciocinio baixo gasta menos do limite do ChatGPT
        cmd += _codex_leve().args()                        # 10/dez: Codex "sem maleta" (casa limpa: ~19 mil -> ~7,4 mil tokens por chamada)
        if (not model or model == "default") and web:      # 10/dez: pesquisa no modelo leve (mesmas fontes no teste, gasta bem menos do limite)
            model = os.environ.get("DG_CODEX_MODELO_PESQUISA", "gpt-6-luna")
        if model and model != "default":
            cmd += ["-m", model]
        cmd.append("-")
        r = _roda_cli(cfg, cmd, full, cwd, timeout, env=_codex_leve().env())
        txt = open(out, encoding="utf-8").read().strip() if os.path.exists(out) else ""
        _anota_codex(cmd, r.stdout, web, len(full), bool(txt))
        if txt:
            _track(cfg, "codex-cli")
            return txt
        # 28/nov: sem cota o Codex sai com o arquivo VAZIO: isso e ERRO (antes virava "resposta" e o roteiro saia sem nenhuma pesquisa)
        raise RuntimeError("codex-cli sem resposta: " + (r.stderr or r.stdout or "")[-400:])
    finally:
        shutil.rmtree(cwd, ignore_errors=True)


def _call_anthropic(model, system, prompt, key, cfg, max_tokens=8000):
    d = _http_json("https://api.anthropic.com/v1/messages", {"x-api-key": key, "anthropic-version": "2023-06-01"},
                   {"model": model, "max_tokens": max_tokens, "system": system or "", "messages": [{"role": "user", "content": prompt}]})
    u = d.get("usage") or {}
    _track(cfg, "anthropic", u.get("input_tokens", 0), u.get("output_tokens", 0))
    return "".join(b.get("text", "") for b in d["content"]).strip()


def _call_openai_like(name, url, model, system, prompt, key, cfg, max_tokens=8000):
    msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
    d = _http_json(url, {"authorization": "Bearer " + key}, {"model": model, "messages": msgs, "max_tokens": max_tokens})
    u = d.get("usage") or {}
    _track(cfg, name, u.get("prompt_tokens", 0), u.get("completion_tokens", 0), u.get("prompt_cache_hit_tokens", 0))
    return d["choices"][0]["message"]["content"].strip()


def _mock(kind, prompt):
    time.sleep(0.4)
    if kind == "plan":
        n = int((re.search(r"EXATAMENTE (\d+) capitulos", prompt) or [0, 3])[1])
        return json.dumps({"title_promise": "p", "hook": {"type": "x", "idea": "x"}, "adaptation_map": [], "chapters": [
            {"n": i + 1, "title": f"Cap {i+1}", "job": "f", "beats": ["a"], "facts": ["F1"], "open_loop": "?", "payoff": "p",
             "rehook_end": "e", "opens_with": "o", "words": 200} for i in range(n)]})
    if kind in ("blueprint", "master"):
        return json.dumps({"hook": {"type": "x"}, "structure": [], "rehooks": [], "language_detected": "inglês"})
    if kind == "qa":
        return json.dumps({"ok": True, "issues": []})
    if kind == "research":
        return "\n".join(f"- fato {i} | FONTE: fonte {i} | CONFIANCA: alta" for i in range(6))
    return " ".join(["palavra"] * 220)


RANK = {"agy-cli": 3, "claude-cli": 3, "anthropic": 3, "codex-cli": 2, "openai": 2, "deepseek": 1, "mock": 3}
NOME_IA = {"agy-cli": "AGY Ultra", "claude-cli": "Claude", "anthropic": "Claude (API)", "codex-cli": "ChatGPT", "openai": "OpenAI", "deepseek": "DeepSeek", "mock": "Teste"}
ORDEM_RESERVA = ["claude-cli:sonnet", "codex-cli:default", "deepseek:deepseek-chat"]     # 18/nov: Claude Pro → Codex (GPT Go) → DeepSeek (AGY Ultra é o principal, não entra na reserva)
LIMITE_RX = re.compile(r"(?<!time )limit|quota|resets?\b(?! by peer)|usage limit|rate.?limit|429|credit|insufficient|overload|capacity|billing|exhaust|too many|high demand|\b402\b|payment required", re.I)
REDE_RX = re.compile(r"reset by peer|connection (reset|refused|aborted)|timed? ?out|remote end closed|temporarily unavailable|urlopen error|\b50[234]\b|bad gateway|ssl", re.I)
LOGIN_RX = re.compile(r"failed to authenticate|auth(entication)? (failed|error)|auth login|not logged in|please (log|sign) ?in|login (expired|reached)|invalid (api key|token)|unauthorized|\b401\b", re.I)   # 30/nov
_FORA, _FORA_L = {}, threading.Lock()                  # IA -> {"ate": hora em que volta, "motivo": ...}


def prov_de(spec):
    return str(spec).partition(":")[0]


def marca_fora(prov, texto="", minutos=None):
    """Tira a IA de cena ate a hora em que ela mesma diz que volta (ex.: 'resets 2:10am'); sem hora, 60 min."""
    ate = None
    m = re.search(r"resets?\s*(?:at\s*)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)", texto or "", re.I)
    if m:
        h = int(m.group(1)) % 12 + (12 if m.group(3).lower() == "pm" else 0)
        n = time.localtime()
        t = time.mktime((n.tm_year, n.tm_mon, n.tm_mday, h, int(m.group(2) or 0), 0, 0, 0, -1))
        ate = t if t > time.time() else t + 86400
    if ate is None:
        ate = time.time() + 60 * (minutos or 60)
    with _FORA_L:
        _FORA[prov] = {"ate": ate, "motivo": (texto or "")[:160]}


def esta_fora(prov):
    with _FORA_L:
        f = _FORA.get(prov)
        if f and f["ate"] <= time.time():
            _FORA.pop(prov, None)
            f = None
        now = time.time()
        pausados = {m: ate for m, ate in _AGY_MODEL_FORA.items() if ate > now}
    # AGY: so fica fora quando TODOS os modelos da cadeia dele estao em pausa. 7/dez: a conta estava invertida
    # (nenhum modelo pausado = "todos em pausa") e o AGY nunca era usado: o plano e a pesquisa caiam no Claude.
    if prov == "agy-cli" and not f and pausados:
        try:
            cadeia = set(_agy_cadeia("sonnet", "high")) | set(_agy_cadeia("flash", "high"))
        except Exception:  # noqa: BLE001
            cadeia = set()
        if cadeia and cadeia <= set(pausados):
            f = {"ate": min(pausados[m] for m in cadeia), "motivo": "todos os modelos AGY em pausa de limite"}
    return f


def fora_agora():
    with _FORA_L:
        return {k: dict(v) for k, v in _FORA.items() if v["ate"] > time.time()}


def limpa_fora(exceto=()):
    with _FORA_L:
        for k in [k for k in _FORA if k not in exceto]:
            _FORA.pop(k, None)
        _AGY_MODEL_FORA.clear()


# 7/dez: o Claude CLI divide o limite de 5 h do Claude Pro do aluno. Um roteiro de lista com o ChatGPT e o AGY sem cota
# mandou 12 pesquisas na web para o Claude (10,9 mi de tokens) e acabou com a janela. Agora o Claude SO entra como reserva
# com o "sim" do aluno: o trabalho pausa e a tela pergunta "tentar de novo" (ele renovou o GPT) ou "continuar com o Claude".
_PERG = threading.Condition()
NOME_ETAPA = {"research": "pesquisa na web", "plan": "plano", "draft": "escrita", "qa": "revisão", "desc": "descrição", "blueprint": "análise de referência"}
PERGUNTA_MAX_S = 12 * 3600


def _avisa_mac(titulo, texto):
    try:
        t = str(texto).replace('"', "'").replace("\\", " ")[:200]
        subprocess.run(["osascript", "-e", f'display notification "{t}" with title "{titulo}" sound name "Glass"'], timeout=10, capture_output=True)
    except Exception:  # noqa: BLE001 - sem notificacao, a tela ainda mostra
        pass


def _pode_claude(cfg, role, falhas, log):
    """'claude' = pode usar, 'tentar' = refaz a fila (o aluno renovou outra IA), 'cancelar', 'nao' = sem ninguem para perguntar.
    Bloqueia ate o aluno escolher; varias chamadas do mesmo trabalho esperam a MESMA pergunta."""
    job = cfg.get("_job")
    if job is None:
        if log:
            log("⏸ as outras IAs não responderam e não há tela para perguntar: o Claude NÃO é usado como reserva aqui")
        return "nao"
    with _PERG:
        if job.get("claude_ok"):
            return "claude"
        p = job.get("pede_claude")
        if not p:
            motivos = list(falhas[-4:]) or [f"{NOME_IA.get(k, k)} sem limite até {time.strftime('%H:%M', time.localtime(f['ate']))}"
                                            for k, f in fora_agora().items() if k != "claude-cli"]
            job["_rodada_claude"] = job.get("_rodada_claude", 0) + 1
            p = job["pede_claude"] = {"rodada": job["_rodada_claude"], "etapa": NOME_ETAPA.get(role, role), "motivos": motivos[:4], "desde": time.time()}
            if log:
                log(f"⏸ PAUSADO na {p['etapa']}: as outras IAs não responderam. Escolha na tela: «Continuar com o GPT», «Tentar de novo» ou «Continuar com o Claude»")
            threading.Thread(target=_avisa_mac, args=("Roteiro pausado", f"{job.get('titulo', '')[:60]}: sem ChatGPT/AGY. Tentar de novo ou usar o Claude?"), daemon=True).start()
        rodada, fim = p["rodada"], time.time() + PERGUNTA_MAX_S
        while True:
            r = job.get("resposta_claude")
            if r and r[0] == rodada:
                return r[1]
            if job.get("_apagado") or time.time() > fim:
                return "cancelar"
            _PERG.wait(5)


def responde_claude(job, escolha):
    """Resposta da tela: 'tentar' (limpa a marca de sem-cota das outras IAs e refaz), 'claude' (vale ate o fim deste trabalho) ou 'cancelar'."""
    if escolha not in ("tentar", "claude", "gpt", "cancelar"):
        return False
    with _PERG:
        p = job.get("pede_claude")
        if not p:
            return False
        job["resposta_claude"] = (p["rodada"], escolha)
        job["pede_claude"] = None
        if escolha == "claude":
            job["claude_ok"] = True
        if escolha == "gpt":
            job["usa_gpt"] = True
        if escolha in ("tentar", "gpt"):
            limpa_fora(exceto=("claude-cli",))
        _PERG.notify_all()
    return True


def acorda_perguntas():
    with _PERG:
        _PERG.notify_all()


def _chama(prov, model, role, system, prompt, cfg, kind):
    key = cfg["keys"].get(prov, "")
    if prov == "agy-cli":
        return _call_agy_cli(model, system, prompt, cfg["effort"].get(role), cfg, web=(role == "research"))
    if prov == "claude-cli":
        return _call_claude_cli(model, system, prompt, cfg["effort"].get(role), cfg, web=(role == "research"))
    if prov == "codex-cli":
        return _call_codex_cli(model, system, prompt, cfg, web=(role == "research"))
    if prov == "anthropic":
        return _call_anthropic(model, system, prompt, key, cfg)
    if prov == "deepseek":
        return _call_openai_like("deepseek", "https://api.deepseek.com/chat/completions", model or "deepseek-chat", system, prompt, key, cfg)
    if prov == "openai":
        return _call_openai_like("openai", "https://api.openai.com/v1/chat/completions", model or "gpt-4.1", system, prompt, key, cfg)
    if prov == "mock":
        return _mock(kind or role, prompt)
    raise RuntimeError("provedor desconhecido: " + prov)


def call(role, system, prompt, cfg, kind=None, log=None, used=None, only=None):
    """Chama a IA da etapa; se ela estiver sem limite/fora, a MESMA chamada vai para a proxima da reserva (AGY Ultra -> DeepSeek -> ChatGPT -> Claude).
    used: lista onde fica registrado quem respondeu. only='prov:modelo': so essa IA, sem reserva (usado para refazer com a melhor)."""
    spec = cfg["roles"][role]
    if prov_de(spec) == "mock":
        cand = [spec]
    elif only:
        cand = [only]
    else:
        cand = [spec] + [s for s in ORDEM_RESERVA if prov_de(s) != prov_de(spec)]
    if role == "research" and prov_de(spec) != "mock":
        cand = [s for s in cand if prov_de(s) in ("agy-cli", "codex-cli", "claude-cli")] or ["agy-cli:flash"]
        if not only and not any(prov_de(s) == "agy-cli" for s in cand):       # 28/nov: o AGY (com busca) e a 1a reserva da pesquisa
            cand.insert(1, "agy-cli:flash")
    cand = [s for s in cand if not (prov_de(s) in ("anthropic", "deepseek", "openai") and not cfg["keys"].get(prov_de(s)))]
    if prov_de(spec) != "claude-cli":                    # 7/dez: Claude sempre por ultimo (e so com o "sim" do aluno)
        cand = [s for s in cand if prov_de(s) != "claude-cli"] + [s for s in cand if prov_de(s) == "claude-cli"]
    if role != "research" and prov_de(spec) not in ("codex-cli", "mock") and not only:
        # 9/dez: o Codex (ChatGPT Go, limite mensal pequeno) fica SO para a pesquisa; texto que falhar vai para as outras IAs
        cand = [s for s in cand if prov_de(s) != "codex-cli"] or cand
        if not any(prov_de(s) == "agy-cli" for s in cand):
            cand.insert(1, "agy-cli:flash")
    if os.environ.get("DG_ROT_AGY") != "1":              # 10/dez: o aluno nao usa mais o AGY; ele so atrasava a fila
        cand = [s for s in cand if prov_de(s) != "agy-cli"] or ["codex-cli:default"]
    falhas = []
    job = cfg.get("_job") or {}
    while True:
        if job.get("usa_gpt") and not only and prov_de(spec) != "mock":   # o aluno escolheu o GPT para este roteiro
            gpt = next((s for s in cand if prov_de(s) == "codex-cli"), "codex-cli:default")
            resto = [s for s in cand if prov_de(s) != "codex-cli"]
            cand = resto[:1] + [gpt] + resto[1:] if resto and prov_de(resto[0]) != "claude-cli" else [gpt] + resto
        livres = [s for s in cand if not esta_fora(prov_de(s))]
        if not livres:
            quando = min([f["ate"] for p, f in fora_agora().items() if p in [prov_de(s) for s in cand]] or [time.time() + 3600])
            raise RuntimeError("as IAs desta etapa estão sem limite agora (a primeira volta às %s)" % time.strftime("%H:%M", time.localtime(quando)))
        last = None
        refaz = False
        for s in livres:
            prov, _, model = s.partition(":")
            if prov == "claude-cli" and prov_de(spec) not in ("claude-cli", "mock"):     # 7/dez: Claude de reserva so com o "sim" do aluno
                esc = _pode_claude(cfg, role, falhas, log)
                if esc == "gpt":
                    if log:
                        log("↻ continuando com o ChatGPT até o fim deste roteiro")
                    refaz = True
                    break
                if esc == "tentar":
                    if log:
                        log("↻ tentando de novo com as outras IAs (o Claude continua fora)")
                    refaz = True
                    break
                if esc == "cancelar":
                    raise RuntimeError("roteiro cancelado: as outras IAs estavam sem cota e o Claude não foi liberado")
                if esc == "nao":
                    last = last or RuntimeError("as outras IAs não responderam e o Claude não foi liberado")
                    continue
            for tent in range(4):
                confere_cancelado(cfg)
                try:
                    t_ia = time.time()
                    try:
                        with _sem(prov, cfg):
                            out = _chama(prov, model, role, system, prompt, dict(cfg, _etapa_ia=f"{role}/{kind or ''}"), kind)
                    except Exception:
                        _uso_etapa(cfg, role, kind, prov, model, t_ia, len(system or "") + len(prompt), 0, False)
                        raise
                    _uso_etapa(cfg, role, kind, prov, model, t_ia, len(system or "") + len(prompt), len(str(out or "")))
                    if not str(out or "").strip():          # resposta vazia nunca vale: tenta a proxima IA
                        raise RuntimeError(f"{prov}: resposta vazia")
                    if used is not None:
                        used.append(prov)
                    if log and prov != prov_de(spec) and not only:
                        log(f"{NOME_IA.get(prov_de(spec), prov_de(spec))} indisponível: '{role}' feito pelo {NOME_IA.get(prov, prov)}")
                    return out
                except Exception as ex:  # noqa: BLE001
                    last = ex
                    txt = str(ex)
                    falhas.append(f"{NOME_IA.get(prov, prov)}: {txt[:100]}")
                    if LOGIN_RX.search(txt):              # 30/nov: login expirado NAO e cota; fica fora 30 min e o aviso diz o que fazer
                        marca_fora(prov, f"LOGIN EXPIRADO — abra o Terminal e rode: {prov.replace('-cli', '')} auth login", 30)
                        if log:
                            log(f"⚠ {NOME_IA.get(prov, prov)}: o login expirou (não é cota). Rode no Terminal: {prov.replace('-cli', '')} auth login — trocando de IA agora")
                        break
                    if LIMITE_RX.search(txt):
                        # quota/sessão esgotada: marca fora e troca IMEDIATAMENTE sem esperar
                        # AGY tem controle próprio por modelo (_AGY_MODEL_FORA), não marca o provider inteiro
                        if prov != "agy-cli":
                            marca_fora(prov, txt)
                        if log:
                            log(f"⚡ {NOME_IA.get(prov, prov)} sem cota — trocando de IA agora ({txt[:90]})")
                        break  # passa para o próximo da fila sem sleep
                    if log:
                        log(f"falha ({role}, {prov}, tentativa {tent+1}): {txt[:140]}")
                    rede = bool(REDE_RX.search(txt))      # 9/dez: queda de conexao nao e cota: tenta a MESMA IA de novo (ate 4x, espera crescente)
                    if tent >= (3 if rede else 1):
                        if only:
                            marca_fora(prov, txt, 15)
                        break
                    time.sleep(5 * (tent + 1) if rede else 2)
                    # 2ª tentativa falhou: passa para próxima IA sem sleep adicional
        if refaz:
            continue
        raise RuntimeError(f"{role} falhou: {last}")


def parse_json(text):
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M)
    a, b = text.find("{"), text.rfind("}")
    if a < 0 or b < 0:
        raise ValueError("sem JSON")
    return json.loads(text[a:b + 1])


def call_json(role, system, prompt, cfg, kind=None, log=None, used=None, only=None):
    for _ in range(2):
        t = call(role, system, prompt, cfg, kind, log, used, only)
        try:
            return parse_json(t)
        except Exception:
            prompt += "\n\nATENCAO: responda SOMENTE com JSON valido, sem texto fora do JSON."
    raise RuntimeError(f"{role}: resposta nao veio em JSON")


# ---------------------------------------------------------------- prompts
CRAFT = """Voce e um roteirista de elite de YouTube, especialista em RETENCAO DE AUDIENCIA. O roteiro sera NARRADO (voice-over), entao escreva para o OUVIDO.

REGRAS DE RETENCAO (inegociaveis):
- HOOK: os primeiros 15-30s criam uma promessa concreta + uma pergunta que o espectador PRECISA ver respondida. Nunca comece com saudacao, apresentacao do canal ou "neste video".
- LOOPS ABERTOS: sempre ha pelo menos uma pergunta em aberto. Todo payoff entregue ja abre a proxima pergunta (o espectador nunca sente "acabou").
- REHOOK: ao fim de cada capitulo, um gancho que empurra para o proximo (revelacao parcial, virada, contradicao, promessa especifica).
- MICROTENSOES: a cada 3-5 frases, um micro-gancho: detalhe inesperado, contraste, numero concreto, pergunta, consequencia anunciada.
- ESPECIFICIDADE: nomes, numeros, cenas, objetos, datas. Proibido generico ("muitas pessoas", "algo incrivel", "de repente").
- RITMO: alterne frases curtas e medias; frases curtas nos momentos de impacto. Sem paragrafos-bloco. Sem enrolacao, sem repetir o que ja foi dito, sem resumo no fim de cada capitulo.
- Mostre em cena (detalhe sensorial, acao) em vez de explicar em abstrato. Explicacoes tecnicas entram como resposta a uma pergunta que o espectador acabou de fazer.
- NUNCA invente fatos. Se nao tiver certeza de um dado, use formulacao cautelosa ou omita.
- NUMEROS: escreva SEMPRE em ALGARISMOS (7, 1928, 2.750, 15 milhoes -> "15 milhoes"; nunca "sete", "mil novecentos e vinte e oito"). O estudio de video le os numeros do texto para montar os graficos.
- Saida: texto corrido de narracao, paragrafos separados por linha em branco. SEM titulos, SEM markdown, SEM marcacoes de direcao, SEM comentarios sobre o que voce fez."""


def venda_ok(v):
    """A venda so vale com o minimo preenchido: o que e, a promessa e onde acessar."""
    v = v or {}
    return bool((v.get("produto") or "").strip() and (v.get("promessa") or v.get("descricao") or "").strip() and (v.get("acesso") or "").strip())


# 22/dez: logica da venda ditada pelo dono.
COPY_DOR = """LOGICA DA VENDA (obrigatoria, no idioma do canal, falando direto com "voce"):
1) A dor, necessidade ou desejo que move a copy e do PUBLICO da oferta, nao do assunto do video. Escolha UMA necessidade que o roteiro ja despertou naturalmente e que tenha conexao com os beneficios reais da oferta.
2) Faca a ponte dessa necessidade ate o mecanismo ou beneficio central da oferta PELA FALTA DE UM PLANO SIMPLES, nunca pelo problema nem pelo tema do video. NUNCA diga nem sugira que o metodo resolve suor, cheiro, doenca ou qualquer outro problema do video, e nao atribua ao produto capacidade que ele nao tem.
3) Cite SO beneficios escritos nos campos da oferta.
4) Dor, cena e REDACAO novas neste roteiro, inclusive na ficha do produto, no aviso (ex.: nao e tratamento) e no como acessar: mesmas informacoes, numeros e nome do produto, com outras palavras e outra ordem. Os campos da oferta sao informacao, NAO texto pronto: nunca copie uma frase deles nem das copias anteriores."""


def venda_block(v):
    if not v:
        return ("SEM VENDA: este video NAO vende nada. E PROIBIDO qualquer oferta, produto, preco, link, 'compre', 'acesse', curso, mentoria, "
                "lista de espera, desconto ou chamada comercial, MESMO que apareca nas referencias. Pedido de inscricao ou comentario so onde "
                "a instrucao do capitulo mandar.")
    campos = (("produto", "PRODUTO/OFERTA"), ("descricao", "O QUE E E O QUE PROMETE"), ("promessa", "PROMESSA REAL"), ("publico", "PARA QUEM / DOR QUE RESOLVE"),
              ("acesso", "COMO ACESSAR (dito na narracao)"), ("preco", "PRECO"), ("bonus", "BONUS/GARANTIA"), ("prova", "PROVA VERIFICAVEL"))
    s = "VENDA ATIVADA PARA ESTE VIDEO. Use SOMENTE as informacoes abaixo; NUNCA invente preco, resultado, depoimento, escassez ou garantia que nao esteja aqui.\n"
    s += "\n".join(f"- {lab}: {v[k]}" for k, lab in campos if (v.get(k) or "").strip())
    s += f"\n- TOM DA VENDA: {'suave (curiosidade e convite natural, sem pressao)' if v.get('tom') == 'suave' else 'direto (convite claro e objetivo)'}"
    s += "\n" + COPY_DOR
    s += "\nREGRAS: CTA transparente (o espectador sabe que e uma oferta); nada de promessa de ganho, cura ou resultado garantido."
    return s


# a lista de "referencias reconhecidas" do guia virava fato inventado no roteiro
SEM_REF_RX = re.compile(r"(?ims)^\*\*\s*(REFER[ÊE]NCIAS|REFERENCES)[^\n]*\*\*.*?(?=^\*\*|\Z)")
GANCHO_GUIA_RX = re.compile(r"(?i)^\s*[-*•]?\s*(gancho|hook)\b")
COTA_RX = re.compile(r"(?i)^\s*[-*].*(pergunta|rehook|gancho|cta|inscri)[^.]*\b(a cada|every)\s+\d")


def _chaves_fato(f):
    t = re.sub(r"^(\s*\[[^\]]*\])+", "", str(f.get("claim") or f.get("text") or ""))
    nums = {re.sub(r"[.,]", "", n) for n in re.findall(r"\d+(?:[.,]\d+)*", t)}
    nomes = {w.lower() for w in re.findall(r"(?<!^)(?<![.!?] )\b[A-Z][A-Za-z]{3,}", t.strip())}
    return nums, nomes


def sem_fatos_repetidos(facts, log=None):
    """O mesmo fato chegava 3-4 vezes (pesquisa por item + pesquisa da promessa, as vezes em outro idioma) e o escritor contava cada uma.
    Sai o fato cujos numeros estao TODOS em outro e cujos nomes quase todos tambem."""
    ks = [_chaves_fato(f) for f in facts]
    ordem = sorted(range(len(facts)), key=lambda i: ("[promessa" in str(facts[i].get("claim", ""))[:60], -(len(ks[i][0]) * 2 + len(ks[i][1]))))     # o da ficha e o mais completo ficam
    fica = []
    for i in ordem:
        nums, nomes = ks[i]
        rep = len(nums) >= 2 and any(nums <= ks[j][0] and len(nomes & ks[j][1]) >= 0.7 * len(nomes)
                                     and facts[i].get("item") in (facts[j].get("item"), None) for j in fica)
        # o fato da pesquisa da promessa costuma so juntar o que dois ou tres da ficha ja dizem
        if not rep and len(nums) >= 2 and "[promessa" in str(facts[i].get("claim", ""))[:60]:
            todos_n = set().union(*(ks[j][0] for j in fica)) if fica else set()
            todos_p = set().union(*(ks[j][1] for j in fica)) if fica else set()
            rep = nums <= todos_n and len(nomes & todos_p) >= 0.7 * len(nomes)
        if not rep:
            fica.append(i)
    if log and len(fica) < len(facts):
        log(f"ficha: {len(facts) - len(fica)} fato(s) repetido(s) retirado(s)")
    return [facts[i] for i in sorted(fica)]


def profile_block(p, bps=None, venda=None):
    lines = [f"CANAL: {p.get('name','')}",
             f"IDIOMA DE SAIDA: {p.get('language','')}  (escreva 100% neste idioma, soando nativo, como um criador local falaria, nunca como traducao)",
             f"PUBLICO-ALVO: {p.get('audience') or p.get('target_culture','')}"]
    if p.get("culture_guide"):
        lines.append("GUIA CULTURAL E DE FALA DO PUBLICO (siga):\n" + "\n".join(
            l for l in SEM_REF_RX.sub("", p["culture_guide"]).split("\n") if not COTA_RX.search(l) and not GANCHO_GUIA_RX.search(l) and "\u2705" not in l))
    srcs = {b.get("language_detected") or b.get("language") for b in (bps or [])} - {None, "", p.get("language")}
    if srcs:
        lines.append("ADAPTACAO CULTURAL: as referencias estruturais vem de videos em " + ", ".join(sorted(srcs)) +
                     f". O video final e para {p.get('language')}: NAO traduza. Reconstrua exemplos, instituicoes, medidas, moeda, humor, expressoes e referencias culturais para o que o publico-alvo reconhece e sente como proprio.")
    for k, lab in (("narrator_voice", "VOZ DO NARRADOR"), ("format", "FORMATO DO VIDEO"), ("style_rules", "REGRAS DE ESTILO"),
                   ("banned", "PROIBIDO (palavras/estruturas/cliches)"), ("cta", "REGRAS DE CTA (engajamento)"), ("instructions", "OBSERVACOES DO DONO DO CANAL")):
        if p.get(k):
            lines.append(f"{lab}:\n{p[k]}")
    lines.append(venda_block(venda))
    return "\n".join(lines)


# 30/dez: a estrutura tirada das referencias trazia "CTA de produto em 36-40%", "pedido de inscricao em 75%"...:
# posicao de CTA tem um dono so (o estudio), entao esses momentos saem antes de qualquer IA ler.
CTA_ESTRUTURA_RX = re.compile(r"(?i)\bCTAs?\b|inscri[cç]|inscrev|subscri|suscri|pivot comercial|oferta (?:de produto|comercial)|insere (?:a )?oferta")


def sem_cta(x):
    """Tira momentos de CTA/inscricao/venda de uma estrutura de referencia (item de lista sai inteiro; texto perde a oracao)."""
    if isinstance(x, dict):
        return {k: sem_cta(v) for k, v in x.items()}
    if isinstance(x, list):
        return [sem_cta(v) for v in x if not CTA_ESTRUTURA_RX.search(json.dumps(v, ensure_ascii=False))]
    if isinstance(x, str) and CTA_ESTRUTURA_RX.search(x):
        return " ".join(o for o in re.split(r"(?<=[.;,])\s+", x) if not CTA_ESTRUTURA_RX.search(o))
    return x


def blueprint_block(bps, venda=False, sorteado=False):
    if not bps:
        return ""
    s = "BLUEPRINT ESTRUTURAL (padroes de retencao extraidos de videos de referencia que funcionam; aplique os PRINCIPIOS e crie estrutura PROPRIA, nunca imite cena, ordem de exemplos ou frases):\n"
    for b in bps:                              # a venda da referencia NUNCA entra aqui ("venda" so existe por copias antigas do codigo)
        d = {k: v for k, v in b.items() if k not in ("id", "name", "sources", "motor", "motor_rank", "sales")}
        if sorteado:                           # 1/jan: abertura e final sao do sorteio; os da referencia puxavam o mesmo molde
            d = {k: v for k, v in d.items() if k not in ("hook", "ending")}
            if isinstance(d.get("structure"), list) and len(d["structure"]) > 2:
                d["structure"] = d["structure"][1:-1]
        s += json.dumps(sem_cta(d), ensure_ascii=False) + "\n"
    if sorteado:
        s = "BLUEPRINT ESTRUTURAL (mecanismos dos videos de referencia):\n" + s.split("\n", 1)[1]
    return s


# ---------------------------------------------------------------- referencias
def _uniq_id(base):
    bid, n = base, 2
    while os.path.exists(os.path.join(DIRS["blueprints"], bid + ".json")):
        bid, n = f"{base}-{n}", n + 1
    return bid


def analyze_reference(name, text, language, cfg, log=print, ref_id=None, only=None):
    sys_ = "Voce e um analista de estrutura narrativa de videos do YouTube. Extrai PADROES ESTRUTURAIS, jamais conteudo copiavel."
    prompt = f"""Analise o roteiro de referencia abaixo ({language or 'idioma a detectar'}) e extraia seu BLUEPRINT ESTRUTURAL.
NAO cite frases do roteiro. NAO inclua fatos/nomes especificos do tema, so a mecanica narrativa.
IMPORTANTE: o blueprint narrativo deve ser PURAMENTE narrativo (hook, tensao, payoff...), sem nenhuma venda. Tudo que for oferta/CTA comercial vai SOMENTE no campo "sales".

Responda SOMENTE com JSON neste formato:
{{
 "hook": {{"type": "...", "technique": "como prende nos primeiros 30s", "duration_pct": 3, "promise_style": "..."}},
 "structure": [{{"act": "nome", "pct_range": "0-10", "function": "o que cumpre", "tension_level": 1-10}}],
 "rehooks": [{{"at_pct": 15, "technique": "..."}}],
 "microtension_techniques": ["..."],
 "tension_curve": "descricao da curva ao longo do video",
 "payoff_pattern": "como e quando entrega respostas e reabre perguntas",
 "pacing": {{"avg_sentence_words": 0, "rhythm": "...", "paragraph_style": "..."}},
 "voice": "tom, atitude, relacao com o espectador",
 "transitions": ["tipos de ponte entre secoes"],
 "ending": {{"type": "...", "technique": "... (sem a parte de venda)"}},
 "retention_devices": ["demais recursos de retencao"],
 "culture_bound_elements": [{{"element": "...", "why": "...", "adaptation_hint": "como transpor para outra cultura"}}],
 "sales": {{"present": true/false, "where": "em que pontos (percentuais) aparece oferta/CTA comercial", "technique": "como constroi a venda (ponte, prova, escassez...)", "cta_style": "estilo do convite"}},
 "language_detected": "idioma em que o roteiro esta escrito (nome por extenso, em portugues)",
 "estimated_words": 0
}}

ROTEIRO:
{text[:250000]}"""
    used = []
    bp = call_json("blueprint", sys_, prompt, cfg, "blueprint", log, used, only)
    prov = used[-1] if used else ""
    bid = ref_id or _uniq_id(re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "ref")
    bp["id"], bp["name"], bp["language"], bp["ref_words"] = bid, name, (bp.get("language_detected") or language), len(text.split())
    bp["motor"], bp["motor_rank"] = prov, RANK.get(prov, 1)
    json.dump(bp, open(os.path.join(DIRS["blueprints"], bid + ".json"), "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    return bp


def consolidate(bps, cfg, log=print, only=None):
    """Funde varias referencias em UM blueprint mestre (mais preciso e muito mais barato por roteiro)."""
    if not bps:
        return None
    clean = [{k: v for k, v in b.items() if k not in ("id", "name", "ref_words", "language", "motor", "motor_rank")} for b in bps]
    langs = [b.get("language_detected") or b.get("language") for b in bps if b.get("language_detected") or b.get("language")]
    lang = max(set(langs), key=langs.count) if langs else ""
    rank_partes = min(b.get("motor_rank", 3) for b in bps)
    if len(bps) == 1:
        m = dict(clean[0])
        m.update({"n_refs": 1, "language": lang, "motor_rank": rank_partes, "motor": bps[0].get("motor", "")})
        return m
    prompt = f"""Voce recebe {len(bps)} BLUEPRINTS estruturais de videos de referencia do MESMO canal. Sintetize um UNICO BLUEPRINT MESTRE, mais preciso que qualquer um deles:
- Mantenha o que se REPETE entre os videos (o DNA do canal) e use faixas de percentual quando variar.
- Registre variacoes uteis como opcoes em "variations".
- Mesmo formato dos blueprints de entrada, mais: "dna_summary" (5-8 linhas com o DNA narrativo do canal) e "variations" (lista).
- O campo "sales" continua SEPARADO (so como as referencias vendem); o restante e puramente narrativo.
- Sem repetir fatos de temas especificos.

BLUEPRINTS:
{json.dumps(clean, ensure_ascii=False)}

Responda SOMENTE com JSON."""
    used = []
    m = call_json("blueprint", "Voce e um editor-chefe de narrativa para YouTube.", prompt, cfg, "master", log, used, only)
    prov = used[-1] if used else ""
    m["n_refs"] = len(bps)
    m["language"] = lang
    m.setdefault("language_detected", lang)
    m["motor"], m["motor_rank"] = prov, min(rank_partes, RANK.get(prov, 1))
    return m


def build_culture_guide(language, audience, cfg, log=print, only=None, used=None):
    prompt = f"""Crie um GUIA CULTURAL E DE FALA curto (maximo 350 palavras, em portugues) para um roteirista que vai escrever videos narrados de YouTube em {language} para este publico: {audience or 'publico geral desse idioma'}.
Cubra de forma pratica e especifica: registro e formalidade da fala (como esse publico realmente fala/narra), expressoes e construcoes que soam NATIVAS vs. as que soam traduzidas do ingles, humor e tom que funcionam, referencias culturais/historicas que o publico reconhece, unidades de medida/moeda/datas, tabus e sensibilidades, tamanho e ritmo de frase tipicos em narracoes nativas, e erros classicos de quem escreve nesse idioma sem ser nativo. Sem introducao, direto em topicos."""
    return call("blueprint", "Voce e um linguista e especialista em localizacao cultural para YouTube.", prompt, cfg, "culture", log, used, only)


# ---------------------------------------------------------------- pipeline
def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:50] or "roteiro"


def local_issues(text, banned):
    out = []
    for line in (banned or "").splitlines():
        w = line.strip(" -*\t")
        if len(w) > 2 and re.search(re.escape(w), text, re.I) and len(w.split()) <= 6:
            out.append(f"contem termo proibido: '{w}'")
    return out[:6]


def parse_facts(parts):
    """Numera os fatos da pesquisa (F1, F2...) para entregar a cada capitulo so o que ele usa.
    Suporta dois formatos:
    - Legado: "- FATO | FONTE: ... | CONFIANCA: alta/media/baixa"
    - Novo: JSON estruturado por linha com campos completos"""
    facts, n = [], 0
    for part in parts:
        for line in part.splitlines():
            line = line.strip()
            if not line or len(line) < 15:
                continue
            # Tenta parsear JSON estruturado primeiro
            if line.startswith("{"):
                try:
                    d = json.loads(line)
                    if not isinstance(d, dict):
                        continue
                    n += 1
                    fact = {
                        "id": f"F{n}",
                        "claim": d.get("claim", ""),
                        "url": d.get("url", ""),
                        "publication": d.get("publication", ""),
                        "excerpt": d.get("excerpt", ""),
                        "source_type": d.get("source_type", ""),
                        "date": d.get("date", ""),
                        "confidence": d.get("confidence", "baixa"),
                        "confidence_reasoning": d.get("confidence_reasoning", ""),
                        "status": "NAO_COMPROVADO",  # será classificado no audit_facts
                        "verification_status": "pendente",
                    }
                    facts.append(fact)
                    continue
                except Exception:
                    pass  # cai pro formato legado
            # Formato legado: "- FATO | FONTE: ... | CONFIANCA: ..."
            if line.startswith(("-", "•", "*")) and len(line) > 15:
                n += 1
                txt = line.lstrip("-•* ").strip()
                m = re.search(r"FONTE:\s*(.*?)\s*\|\s*CONFIAN", txt, re.I)
                facts.append({
                    "id": f"F{n}",
                    "claim": txt.split("|")[0].strip(),
                    "url": "",
                    "publication": (m.group(1) if m else "").strip(),
                    "excerpt": "",
                    "source_type": "desconhecido",
                    "date": "",
                    "confidence": re.search(r"CONFIANCA:\s*(\w+)", txt, re.I).group(1) if re.search(r"CONFIANCA:\s*(\w+)", txt, re.I) else "baixa",
                    "confidence_reasoning": "formato legado sem reasoning",
                    "status": "NAO_COMPROVADO",
                    "verification_status": "pendente",
                })
    return facts


def dedup_and_number_facts(facts):
    """Dedup simples por claim normalizado + numeração F1, F2..."""
    if not facts:
        return []
    def norm(c):
        return re.sub(r"[\s\.,;:!?]+", " ", c.lower().strip())
    seen = {}
    for f in facts:
        key = norm(f.get("claim", ""))
        if key not in seen:
            seen[key] = f
    # Renumera F1, F2...
    out = list(seen.values())
    for i, f in enumerate(out, 1):
        f["id"] = f"F{i}"
    return out


def audit_facts(facts, title):
    """Pós-processamento simples: apenas dedup + numeração F1, F2..."""
    return dedup_and_number_facts(facts)


def transcricao_youtube(url, log=None):
    """Baixa a legenda (a original, falada) de um video do YouTube com o yt-dlp e devolve (titulo, texto corrido)."""
    exe = shutil.which("yt-dlp")
    if not exe:
        raise RuntimeError("o yt-dlp não está instalado (precisa dele para ler o vídeo original)")
    url = str(url).strip()
    if not re.match(r"^https?://(www\.|m\.)?(youtube\.com|youtu\.be)/", url):
        raise RuntimeError("o link precisa ser de um vídeo do YouTube")
    with tempfile.TemporaryDirectory() as td:
        r = subprocess.run([exe, "--skip-download", "--no-warnings", "--no-playlist", "--dump-json", url], capture_output=True, text=True, timeout=90)
        if r.returncode != 0 or not r.stdout.strip():
            raise RuntimeError("não consegui abrir o vídeo: " + (r.stderr.strip().splitlines() or ["erro"])[-1][:140])
        info = json.loads(r.stdout.strip().splitlines()[-1])
        manual, auto = info.get("subtitles") or {}, info.get("automatic_captions") or {}
        lang0 = (info.get("language") or "").split("-")[0]
        cand = [k for k in auto if k.endswith("-orig")] if not manual else []
        pick = (list(manual)[:1] if manual else []) or cand[:1] or ([lang0] if lang0 in auto else []) or (["en"] if "en" in auto else [])
        if not pick:
            raise RuntimeError("esse vídeo não tem legenda para eu ler")
        subprocess.run([exe, "--skip-download", "--no-warnings", "--no-playlist", "--write-subs", "--write-auto-subs", "--sub-langs", pick[0],
                        "--sub-format", "vtt", "-o", os.path.join(td, "v.%(ext)s"), url], capture_output=True, text=True, timeout=120)
        arqs = [f for f in os.listdir(td) if f.endswith(".vtt")]
        if not arqs:
            raise RuntimeError("não consegui baixar a legenda desse vídeo")
        linhas, ant = [], ""
        for ln in open(os.path.join(td, arqs[0]), encoding="utf-8", errors="ignore").read().splitlines():
            ln = re.sub(r"<[^>]+>", "", ln).strip()
            if not ln or ln.startswith(("WEBVTT", "Kind:", "Language:", "NOTE")) or "-->" in ln or ln.isdigit():
                continue
            if ln != ant:
                linhas.append(ln)
            ant = ln
        texto = re.sub(r"\s+", " ", " ".join(linhas)).strip()
    if len(texto.split()) < 200:
        raise RuntimeError("a legenda desse vídeo veio curta demais")
    if log:
        log(f"original lido: {len(texto.split())} palavras (legenda {pick[0]})")
    return info.get("title") or "", texto


FIDELIDADE = """MODO FIDELIDADE NARRATIVA (prioridade MAXIMA, vale mais que qualquer outra regra de estilo abaixo):
Voce recebe o roteiro de REFERENCIA de um video que explodiu em views. Isso NAO e uma traducao e NAO e para copiar frases: e para entender POR QUE ele funcionou e levar essa mesma FORMULA para outro idioma e outro publico, escrevendo como um narrador NATIVO desse publico escreveria.
O que se PRESERVA (a arquitetura que gerou as views):
- a sequencia de cenas, revelacoes e viradas, na mesma ordem e com o mesmo peso no tempo;
- o MECANISMO do hook (o que prende nos primeiros segundos), dos ganchos abertos e dos payoffs, nos mesmos pontos;
- o ritmo (onde acelera, onde respira), o tipo de tensao, a progressao de ideias, o tom e a relacao com o espectador;
- os fatos, numeros e o raciocinio que sustentam cada etapa.
- o CONFLITO CENTRAL do roteiro de referencia (o motor dramatico que move a historia);
- a TESE e a PERSPECTIVA NARRATIVA (o ponto de vista, o angulo de ataque: critica, investigacao, denuncia, decadencia, revelacao, etc.);
- a mesma NATUREZA DE ABORDAGEM (se a referencia e uma denuncia, o novo roteiro NAO vira uma historia de inovacao ou sucesso; se e sobre decadencia, nao vira superacao — a FUNCAO DRAMATICA dos acontecimentos se preserva);
- a PROGRESSAO DRAMATICA e a ESCALADA EMOCIONAL (como a tensao sobe, onde estao os picos, como o espectador e levado do incio ao fim);
- a PROMESSA criada pelo TITULO e THUMBNAIL (a expectativa que o video cria e COMO ela e cumprida, traida ou superada);
- a LOGICA DOS ACONTECIMENTOS que conduz ao CLIMAX e a CONCLUSAO (a cadeia causal, as revelacoes encadeadas, o payoff final).
O que se ADAPTA (porque o publico e outro):
- as palavras, as frases, as expressoes e o humor: nada pode soar traduzido nem seguir a sintaxe do original frase por frase;
- exemplos, comparacoes, unidades, moeda, lugares e referencias culturais: troque por EQUIVALENTES que o publico-alvo reconhece na hora e que cumpram a MESMA funcao narrativa naquele ponto;
- a forma de abrir e fechar cada trecho, se o publico responde melhor a outro jeito, sem mudar a funcao do trecho.
Regra fundamental: preservar a FUNCAO NARRATIVA dos acontecimentos, nao copiar os acontecimentos em si.
O sistema deve encontrar fatos, situacoes e evidencias proprios do novo assunto que cumpram funcoes dramaticas equivalentes as da referencia.
NAO transforme, por exemplo, uma historia de denuncia e insatisfacao dos consumidores em uma historia de inovacao, sucesso ou reconhecimento empresarial apenas porque encontrou mais informacoes sobre esses temas.
NAO invente fatos ou force equivalencias. Quando nao houver evidencias suficientes para sustentar o conflito original, SINALIZE A LIMITACAO em vez de substituir silenciosamente a narrativa.
O resultado deve manter a mesma engenharia dramatica e a experiencia narrativa da referencia, mas com acontecimentos, informacoes, exemplos e redacao completamente originais.
Nao pule etapas, nao antecipe revelacoes, nao junte cenas nem acrescente cenas novas que mudem a estrutura.
"""


def divide_original(texto, n):
    pal = texto.split()
    tam = max(1, len(pal) // n)
    return [" ".join(pal[i * tam: (i + 1) * tam if i < n - 1 else len(pal)]) for i in range(n)]


def generate(job, cfg):
    cfg = dict(cfg)
    cfg["_usage"] = {}
    log, stage = job["log"], job["stage"]
    p, title = job["profile"], job["title"]
    total = int(job.get("words") or p.get("target_words") or 6000)
    cw = int(p.get("chapter_words") or 1400)
    n = max(2, round(total / cw))
    per = round(total / n)
    bps = job.get("blueprints") or []
    venda = job.get("venda") if venda_ok(job.get("venda")) else None          # padrao: SEM venda
    ctx = profile_block(p, bps, venda) + "\n\n" + blueprint_block(bps, bool(venda))
    extra = job.get("extra") or ""
    t0 = time.time()
    original, orig_chunks = "", []
    if job.get("fidelidade") and (job.get("base_texto") or job.get("original_url")):
        if job.get("base_texto"):
            original = re.sub(r"\s+", " ", str(job["base_texto"])).strip()
            log(f"referência-base: {len(original.split())} palavras")
        else:
            stage("lendo o vídeo original")
            _tit0, original = transcricao_youtube(job["original_url"], log)
        if not job.get("words"):
            total = max(total, len(original.split()))          # fiel: mesmo tamanho do original, a menos que voce escolha a duracao
            n = max(2, round(total / cw))
            per = round(total / n)
        orig_chunks = divide_original(original, n)
    fid = bool(job.get("fidelidade"))
    if fid:
        ctx = FIDELIDADE + "\n" + ctx

    # 0) PESQUISA em paralelo (so quando ligada)
    facts = []
    if job.get("research", True):
        stage("pesquisa")
        # 3 ângulos essenciais - paralelos, rápidos
        angles = [
            "CONTEXTO E CRONOLOGIA: datas exatas, sequência de eventos, local, contexto politico/economico/social.",
            "PERSONAGENS E NÚMEROS: personagens centrais (nomes, papéis, decisões), cifras, quantidades, valores exatos.",
            "CONTROVÉRSIAS E DETALHES: versões conflitantes, erros comuns, o que especialistas contestam, detalhes sensoriais documentados.",
        ]

        def research(a):
            return call("research", "Pesquisador rigoroso. Use busca na web. Nunca invente: se não achar, não liste.",
                        f"""TEMA: {title}
{('NOTAS: ' + extra) if extra else ''}
Público: {p.get('language','')} / {p.get('audience','')}

ÂNGULO: {a}

Regra: máx 3 buscas, 2 melhores páginas. 8 a 10 fatos, UM JSON POR LINHA:
{{"claim": "fato com números/datas", "url": "http...", "publication": "BBC/Reuters/Arquivo...", "excerpt": "trecho da fonte (50-200 chars)", "source_type": "primaria|institucional|academica|jornalismo|testemunhal|secundaria", "date": "YYYY-MM-DD", "confidence": "alta|media|baixa"}}

Regras: NÃO invente. Confiança 'alta' SÓ com URL+excerpt>50+fonte primária/institucional/testemunhal. Divergências = 2 linhas. Priorize primárias/institucionais/testemunhais e veículos sérios (BBC, Reuters, AP, AFP, Arquivos Nacionais). Sem intro/conclusão. 1 LINHA = 1 JSON = 1 FATO.""", cfg, "research", log)

        parts = []
        with ThreadPoolExecutor(max_workers=len(angles)) as ex:
            futs = {ex.submit(research, a): a for a in angles}
            for f in as_completed(futs):
                try:
                    parts.append(f.result())
                except Exception as e:
                    log(f"pesquisa ângulo falhou: {str(e)[:120]}")
        facts = parse_facts(parts)
        # Dedup simples + numeração F1, F2...
        facts = dedup_and_number_facts(facts)

        log(f"pesquisa pronta: {len(facts)} fatos ({int(time.time()-t0)}s)")
    facts_by_id = {f["id"]: f for f in facts}
    # facts_all enriquecido para o plano: inclui status, URL, excerpt
    facts_all = "\n".join(
        f"[{f['id']}] {f.get('claim', f.get('text', ''))} | STATUS: {f.get('status', 'NAO_COMPROVADO')} | FONTE: {f.get('publication', '')} | URL: {f.get('url', '')} | EXCERTO: {f.get('excerpt', '')[:120]}"
        for f in facts
    )

    # 1) PLANO
    stage("plano")
    facts_in_plan = (f"\nFICHA DE PESQUISA NUMERADA (fatos verificados na web; confianca 'baixa' so com ressalva; onde as fontes divergem, use a divergencia como tensao):\n{facts_all}\n" if facts else "")
    plan_prompt = f"""{ctx}
{facts_in_plan}
TITULO DO VIDEO: {title}
{('NOTAS DO PRODUTOR: ' + extra) if extra else ''}
DURACAO ALVO: ~{total} palavras narradas.
{('ROTEIRO DE REFERENCIA (o video que viralizou; base da FORMULA, nao para traduzir):' + chr(10) + original + chr(10) + 'Antes dos capitulos, preencha "winning_formula": 6 a 10 itens curtos dizendo O QUE faz esse roteiro funcionar (mecanismo do hook, como a tensao sobe, onde estao as viradas, que expectativa e criada e quebrada, o tom, o ritmo). No plano, o capitulo k cobre o k-esimo bloco de ~' + str(per) + ' palavras da referencia, na MESMA ordem; em "beats" liste as batidas reais daquele bloco (o que acontece, qual numero, qual virada) ja ADAPTADAS ao publico do canal; "adaptation_map" diz o que trocou e por que. Mesmo mecanismo de hook do original, com palavras e exemplos do publico-alvo.') if original else ''}

Crie o PLANO COMPLETO do roteiro com EXATAMENTE {n} capitulos (~{per} palavras cada). Pense como estrategista de retencao: a curva de tensao precisa subir, com payoffs que abrem novas perguntas. Se ha adaptacao de outra cultura, crie o mapa de adaptacao (original -> equivalente na cultura-alvo).
{('VENDA ATIVADA: inclua no JSON o campo "ctas" com as chamadas de venda e em que capitulo entram. Posicao: ' + ('so no ultimo capitulo (tipo principal)' if venda.get('onde') == 'fim' else 'uma ponte no meio do video e a principal no ultimo capitulo') + f'; no maximo {int(venda.get("n_ctas") or 2)} chamadas no total, nenhuma nos 2 primeiros capitulos.') if venda else ''}
{'Em cada capitulo, liste em "facts" os IDs (ex.: "F3") dos fatos da ficha que ele vai usar (5 a 12 por capitulo; o mesmo fato pode aparecer em mais de um se necessario). Cada capitulo so recebera os fatos que voce listar.' if facts else ''}

Responda SOMENTE com JSON:
{{"title_promise": "o que o titulo promete e o que sera entregue",
 "hook": {{"type": "...", "idea": "como abrir em 30s"}},
 "winning_formula": ["..."],
 "adaptation_map": [{{"original": "...", "adapted": "..."}}],
 {'"ctas": [{"chapter": 3, "tipo": "ponte|principal", "objetivo": "o que essa chamada faz"}],' if venda else ''}
 "chapters": [{{"n": 1, "title": "nome interno", "job": "funcao narrativa", "beats": ["batidas em ordem"], "facts": ["F1"], "open_loop": "pergunta aberta no capitulo",
   "payoff": "o que e entregue", "rehook_end": "gancho final p/ o proximo", "opens_with": "como abre (ponte do anterior)", "words": {per}}}]}}"""
    plan = call_json("plan", CRAFT, plan_prompt, cfg, "plan", log)
    chs = plan["chapters"]
    log(f"plano pronto: {len(chs)} capitulos ({int(time.time()-t0)}s)")
    cta_map = {}
    if venda:
        for c_ in plan.get("ctas") or []:
            try:
                n_ = int(c_.get("chapter"))
                if 1 <= n_ <= len(chs):
                    cta_map[n_] = {"tipo": "principal" if str(c_.get("tipo")) == "principal" else "ponte", "objetivo": str(c_.get("objetivo") or "")}
            except (TypeError, ValueError):
                pass
        if not any(v["tipo"] == "principal" for v in cta_map.values()) or len(chs) not in cta_map:
            cta_map[len(chs)] = {"tipo": "principal", "objetivo": "convidar para a oferta, dizer como acessar e fechar"}
        for k_ in [k for k in cta_map if k < 3 and k != len(chs)]:
            cta_map.pop(k_)
        if venda.get("onde") == "fim":
            cta_map = {k: v for k, v in cta_map.items() if k == len(chs)}
        elif len(cta_map) < 2 and len(chs) >= 4:
            cta_map.setdefault(max(3, len(chs) // 2), {"tipo": "ponte", "objetivo": "ponte suave para a oferta, ligada ao ponto da historia"})
        plan["ctas"] = [{"chapter": k, **v} for k, v in sorted(cta_map.items())]
    plan_compact = json.dumps({k: plan[k] for k in plan if k not in ("chapters", "ctas")}, ensure_ascii=False)
    outline = "\n".join(f"{c['n']}. {c.get('title','')} — {c.get('job','')} | gancho final: {c.get('rehook_end','')}" for c in chs)

    def chapter_facts(c):
        ids = [i for i in (c.get("facts") or []) if i in facts_by_id]
        sel = [facts_by_id[i] for i in ids] or facts[:12]
        lines = []
        for f in sel:
            base = f"[{f['id']}] {f.get('claim', f.get('text', ''))}"
            meta = []
            if f.get('status'): meta.append(f"STATUS: {f['status']}")
            if f.get('url'): meta.append(f"URL: {f['url']}")
            if f.get('publication'): meta.append(f"FONTE: {f['publication']}")
            if f.get('excerpt'): meta.append(f"EXCERTO: {f['excerpt'][:200]}")
            if f.get('confidence'): meta.append(f"CONFIANCA: {f['confidence']}")
            if f.get('confidence_reasoning'): meta.append(f"RAZAO: {f['confidence_reasoning'][:150]}")
            if f.get('contradictions'): meta.append(f"CONTRADICAO: {json.dumps(f['contradictions'], ensure_ascii=False)[:200]}")
            if meta:
                base += " | " + " | ".join(meta)
            lines.append(base)
        return "\n".join(lines)

    def facts_block(c):
        if not facts:
            return ""
        return ("\nFATOS PESQUISADOS PARA ESTE CAPITULO — USE ESTES DADOS COM EVIDÊNCIA:\n"
                "• NÃO afirme números, datas, nomes que não estejam aqui ou sem certeza absoluta.\n"
                "• Status CONTROVERSO: contextualize a divergência relevante; NÃO é obrigatório narrar todas as versões — contextualize o que for relevante para a narrativa e omita detalhes secundários. Não transforme versão controversa em fato definitivo.\n"
                "• Status NAO_COMPROVADO / FONTE_NAO_VERIFICADA = NÃO use como fato afirmativo; use 'segundo...' ou omita.\n"
                "• Status CONFIRMADO/BEM_FUNDAMENTADO: pode afirmar; cite a publicação quando fortalecer a narrativa (não precisa citar em toda frase).\n"
                "• RASTREABILIDADE INTERNA vs ATRIBUIÇÃO NARRATIVA: cada afirmação factual deve ter correspondência com evidência (rastreabilidade interna), mas a atribuição narrativa ('segundo X', 'documento Y mostra') é opcional e a critério do ritmo narrativo.\n" + chapter_facts(c) + "\n")

    def cta_instr(n_):
        if not venda or n_ not in cta_map:
            return ""
        t_ = cta_map[n_]
        return (f"CTA DE VENDA NESTE CAPITULO ({t_['tipo']}; objetivo: {t_['objetivo']}): escreva UM trecho de "
                f"{'80-150' if t_['tipo'] == 'principal' else '40-100'} palavras, natural e ligado ao que acabou de ser contado, usando SOMENTE as informacoes da OFERTA. "
                "Envolva exatamente esse trecho com os marcadores ⟦CTA⟧ e ⟦/CTA⟧ (eles serao removidos da narracao).")

    def orig_block(idx):
        if not orig_chunks:
            return ""
        pal = original.split()
        ini = sum(len(x.split()) for x in orig_chunks[:idx])
        antes = " ".join(pal[max(0, ini - 40):ini])
        depois = " ".join(pal[ini + len(orig_chunks[idx].split()): ini + len(orig_chunks[idx].split()) + 40])
        return (f"TRECHO DA REFERENCIA QUE ESTE CAPITULO RECONTA PARA OUTRO PUBLICO (mesma ordem e mesmas batidas; NAO traduza nem siga as frases dele: escreva do zero, nativo, com exemplos do publico-alvo):\n{orig_chunks[idx]}\n"
                f"(so para contexto, NAO reconte: logo antes o original diz «{antes}»; logo depois diz «{depois}». O trecho pode comecar ou terminar no meio de uma frase: "
                "comece e termine no ponto mais natural, sem repetir o que o capitulo vizinho cobre e sem deixar nada de fora.)\n")

    def chapter_prompt(c, idx, extra_fix=""):
        prev_c = chs[idx - 1] if idx > 0 else None
        next_c = chs[idx + 1] if idx < len(chs) - 1 else None
        first, last = idx == 0, idx == len(chs) - 1
        
        # NOVO: Instrução CTA por capítulo
        CHAPTER_CTA = ""
        if cta_agressiva and cta_valor:
            chapter_num = c['n']
            total_chapters = len(chs)
            is_hook = idx == 0
            is_final = idx == len(chs) - 1
            is_mid1 = idx == max(1, total_chapters // 4)
            is_mid2 = idx == max(2, total_chapters // 2)
            is_final_third = idx >= total_chapters - 2
            
            if is_hook:
                CHAPTER_CTA = f"""
=== CTA HOOK (Capítulo {chapter_num}) - SUTIL ===
- NÃO use CTA direta no hook
- APENAS plante a curiosidade/benefício: "O que vou te mostrar hoje vai te dar acesso a {cta_valor[:60]}..."
- MÁXIMO: uma frase plantando a semente, SEM "inscreva-se"
- Objetivo: reter, não converter ainda"""
            elif is_mid1 or is_mid2:
                CHAPTER_CTA = f"""
=== CTA MEIO (Capítulo {chapter_num}) - DIRETA ===
- {'PRIMEIRA' if is_mid1 else 'SEGUNDA'} CTA DIRETA após payoff/clímax
- Frase: "Se você quer {cta_valor}, inscreva-se agora."
- Varie naturalmente: "Quer {cta_valor}? Inscreva-se." / "Não perca {cta_valor} — inscreva-se."
- Sincronize com palavra "inscrever" para QR Code visual"""
            elif is_final or is_final_third:
                CHAPTER_CTA = f"""
=== CTA FECHO (Capítulo {chapter_num}) - FORTE ===
- CTA FINAL FORTE no fecho circular
- Referencie o hook: "Voltando ao início: [referência hook]. Se você quer {cta_valor}, inscreva-se AGORA."
- CTA final deve ser a MAIS FORTE de todas
- Sincronize com palavra "inscrever" para QR Code visual"""
            else:
                CHAPTER_CTA = ""
        
        CHAPTER_CTA += """

REGRAS GERAIS:
- Use EXATAMENTE a proposta: "{cta_valor}"
- Sincronize com palavra "inscrever" para QR Code visual
- CTA deve soar NATURAL na narração, não forçada
- Hook: SUTIL | Meio: DIRETA | Fecho: FORTE"""

        if cta_agressiva and cta_valor:
            CHAPTER_CTA_BLOCK = "\n" + CHAPTER_CTA + "\n"
        else:
            CHAPTER_CTA_BLOCK = ""

        return f"""{ctx}
{facts_block(c)}
TITULO: {title}
PLANO GERAL: {plan_compact}
ROTEIRO COMPLETO (resumo dos capitulos):
{outline}

VOCE ESCREVE SOMENTE O CAPITULO {c['n']} de {len(chs)}: "{c.get('title','')}"
Funcao: {c.get('job','')}
Batidas (em ordem): {json.dumps(c.get('beats',[]), ensure_ascii=False)}
Pergunta em aberto: {c.get('open_loop','')}
Payoff: {c.get('payoff','')}
Termina com gancho: {c.get('rehook_end','')}
Abertura/ponte: {c.get('opens_with','')}
{orig_block(idx)}
{('Capitulo anterior termina com: ' + prev_c.get('rehook_end','')) if prev_c else ''}
{('Proximo capitulo abre com: ' + next_c.get('opens_with','')) if next_c else ''}
{{'ESTE E O CAPITULO DE ABERTURA: aplique a regra de HOOK com maxima forca; nada de saudacao.' if first else 'Continue direto da ponte, sem recapitular nem cumprimentar.'}}
{{'ESTE E O ULTIMO CAPITULO: entregue o payoff final, uma conclusao com peso emocional e o CTA conforme as regras do canal. Nao resuma o video.' if last else 'Nao conclua o video; termine no gancho indicado.'}}
{CHAPTER_CTA_BLOCK}
{extra_fix}
TAMANHO: {c.get('words', per)} palavras (±15%). DENSIDADE DE INFORMAÇÃO > CONTAGEM DE PALAVRAS.
PROIBIDO: repetir informações já ditas, recapitular o óbvio, encher linguiça para atingir contagem.
Cada frase deve avançar a narrativa ou trazer fato novo. Escreva apenas a narracao."""

    use_qa = job.get("qa", True)

    def cycle(i):
        """Escreve -> revisa -> corrige (so se grave) tudo no mesmo trabalhador: sem esperar os outros capitulos."""
        c = chs[i]
        t = call("draft", CRAFT, chapter_prompt(c, i), cfg, "draft", log)
        log(f"capitulo {i+1}/{len(chs)} escrito ({len(t.split())} palavras)")
        if not use_qa:
            return i, t
        issues = local_issues(t, p.get("banned"))
        tw = int(c.get("words", per))
        wc = len(t.split())
        if wc < 0.75 * tw:
            issues.append(f"curto demais: {wc} palavras, alvo {tw} (±15%); expanda com NOVOS fatos/cenas, não repetição")
        elif wc > 1.2 * tw:
            issues.append(f"longo demais: {wc} palavras, alvo {tw} (±15%); corte redundâncias e foque na densidade informativa")
        # Verifica redundância simples (frases repetidas)
        sentences = [s.strip() for s in re.split(r"[.!?]+", t) if len(s.strip()) > 20]
        if len(sentences) > 3:
            seen = set()
            duplicates = 0
            for s in sentences:
                key = " ".join(s.split()[:8]).lower()
                if key in seen:
                    duplicates += 1
                seen.add(key)
            if duplicates > len(sentences) * 0.15:
                issues.append(f"redundância detectada: {duplicates} frases com início idêntico; varie a estrutura e evite repetir ideias")
        try:
            q = call_json("qa", "Voce e editor de retencao de YouTube, rigoroso e objetivo. TAREFA EXTRA: AUDITORIA FATUAL + ANTI-REDUNDÂNCIA.",
                          f"""Avalie este capitulo (idioma: {p.get('language','')}) contra o plano. Aponte SO problemas reais, classificando a gravidade:
"alta" = quebra a retencao ou a verdade (hook/rehook ausente, tensao despenca, trecho que soa traduzido/nao nativo, FATO SEM EVIDENCIA OU CONTRARIO A PESQUISA, REDUNDÂNCIA EXCESSIVA, ENCHIMENTO DE LINGUIÇA, nao cumpre payoff ou gancho)
"media"/"baixa" = ajustes de gosto (nao serao corrigidos)

=== AUDITORIA FATUAL + QUALIDADE NARRATIVA ===
Para CADA afirmação factual no texto (números, datas, nomes, cifras, responsabilidades, causalidades):
1. Identifique o fato correspondente na pesquisa (F1, F2...).
2. Verifique: o texto respeita o status do fato? Há correspondência interna (rastreabilidade) entre afirmação e evidência?
   - Status CONFIRMADO/BEM_FUNDAMENTADO: pode afirmar; a atribuição narrativa ('segundo X', 'documento Y') é OPCIONAL — use quando fortalecer a narrativa, não em toda frase.
   - Status CONTROVERSO: contextualize a divergência RELEVANTE; NÃO é obrigatório narrar todas as versões — contextualize o que importa para a narrativa, omita detalhes secundários, NÃO transforme versão controversa em fato definitivo.
   - Status NAO_COMPROVADO/FONTE_NAO_VERIFICADA: NÃO afirme como fato; use 'segundo X' ou omita.
   - Status FONTE_NAO_VERIFICADA: trata-se como NAO_COMPROVADA para fins de afirmação.
3. Se o texto afirma número/data/nome NÃO presente na pesquisa → PROBLEMA ALTA.
4. Se o texto contradiz excerto/URL da pesquisa → PROBLEMA ALTA.
5. Alegações sensíveis (crime, tortura, responsabilidade, morte, deportação) exigem status CONFIRMADO/BEM_FUNDAMENTADO com URL + excerto verificado.
6. RASTREABILIDADE INTERNA vs ATRIBUIÇÃO NARRATIVA: cada afirmação factual deve ter correspondência com evidência na pesquisa (rastreabilidade interna), mas a atribuição narrativa ('segundo X', 'documento Y mostra') é OPCIONAL e a critério do ritmo narrativo — NÃO cite a publicação em toda frase.

=== ANTI-REDUNDÂNCIA (OBRIGATÓRIO) ===
- PROBLEMA ALTA se: repete a mesma informação 2+ vezes no mesmo capítulo
- PROBLEMA ALTA se: recapitula o que já foi dito no capítulo anterior sem necessidade narrativa
- PROBLEMA ALTA se: usa frases de enchimento ("é importante notar que", "vale ressaltar que", "como vimos anteriormente") para encher linguiça
- PROBLEMA ALTA se: repete o mesmo fato com palavras diferentes só para atingir contagem de palavras
- EXIGIDO: cada frase deve trazer NOVA informação, avançar a narrativa ou aprofundar o fato anterior
- DENSIDADE > CONTAGEM: preferir 800 palavras densas a 1200 com repetição

Capitulo {c['n']}/{len(chs)} — funcao: {c.get('job','')}; gancho final previsto: {c.get('rehook_end','')}
{('FIDELIDADE NARRATIVA: compare com o trecho de referencia abaixo. E problema "alta" se: (1) omitir, reordenar ou resumir uma batida/virada/numero da referencia; (2) acrescentar cena que muda a estrutura; (3) antecipar uma revelacao; (4) o texto soar como traducao/copia frase a frase em vez de narracao nativa adaptada ao publico; (5) NAO preservar a FUNCAO NARRATIVA do beat correspondente (ex.: se a referencia tem beat de "revelacao que quebra expectativa", o novo deve ter beat com mesma funcao dramatica usando fatos do novo assunto); (6) mudar o CONFLITO CENTRAL, a TESE/PERSPECTIVA, a NATUREZA DA ABORDAGEM (denuncia->inovacao, decadencia->superacao), a PROGRESSAO EMOCIONAL, a PROMESSA DO TITULO ou a LOGICA DO CLIMAX da referencia. ' + chr(10) + 'ORIGINAL:' + chr(10) + orig_chunks[i]) if orig_chunks else ''}
{facts_block(c)}
TEXTO:
{t}

Responda SOMENTE JSON: {{"ok": true/false, "issues": [{{"sev": "alta|media|baixa", "text": "problema concreto e como corrigir"}}]}}""", cfg, "qa", log)
            issues += [x.get("text", "") for x in q.get("issues", []) if isinstance(x, dict) and x.get("sev") == "alta"]
        except Exception as e:
            log(f"qa do capitulo {i+1} falhou: {str(e)[:100]}")
        if issues:
            log(f"capitulo {i+1}: corrigindo {len(issues)} problema(s) grave(s)")
            fx = "ESTE CAPITULO JA FOI ESCRITO E TEVE PROBLEMAS GRAVES. Reescreva-o INTEIRO corrigindo:\n- " + "\n- ".join(issues) + "\n\nVERSAO ATUAL:\n" + t
            try:
                t2 = call("draft", CRAFT, chapter_prompt(c, i, fx), cfg, "draft", log)
                if len(t2.split()) > 0.6 * len(t.split()):
                    t = t2
            except Exception as e:
                log(f"correcao do capitulo {i+1} falhou: {str(e)[:100]}")
        return i, t

    def desc():
        sources = []
        for f in facts:
            pub = f.get("publication") or f.get("source")
            if pub and pub not in sources:
                sources.append(pub)
        # Fontes só como títulos limpos (sem URLs) pro YouTube
        sources_clean = []
        for s in sources[:40]:
            clean = re.sub(r'\s*[-\(]\s*https?://[^\s)]+[\)]?\s*', '', s)
            clean = clean.strip()
            if clean and clean not in sources_clean:
                sources_clean.append(clean)
        pr = f"""{profile_block(p, [], venda)}
TITULO: {title}
PLANO: {plan_compact}
{p.get('description_template','')}
Escreva a descricao do video no idioma do canal: 2-3 linhas de gancho direto, sem marcacao de capitulos nem timestamps.
{'Na secao FONTES use SOMENTE estes titulos (sem URLs, sem links):' + chr(10) + chr(10).join('- ' + s for s in sources_clean) if sources_clean else 'Sem pesquisa web: liste fontes provaveis como titulos limpos (sem URLs), marque [verificar] ao lado de qualquer fonte de que nao tenha certeza.'}
NAO inclua links, URLs, marcadores de tempo, numeros de capitulo ou timestamps na descricao."""
        return call("desc", "Voce e especialista em descricoes de YouTube (sem links, sem timestamps).", pr, cfg, "draft", log)

    # 2) CAPITULOS + REVISAO em paralelo (pipeline por capitulo) e descricao junto
    stage("escrita e revisao" if use_qa else "escrita")
    results = {}
    with ThreadPoolExecutor(max_workers=len(chs) + 1) as ex:
        fd = ex.submit(desc)
        futs = {ex.submit(cycle, i): i for i in range(len(chs))}
        for f in as_completed(futs):
            try:
                i, t = f.result()
                results[i] = t
            except Exception as e:
                log(f"capitulo {futs[f]+1} falhou: {str(e)[:120]}")
        try:
            description = fd.result()
        except Exception as e:
            description = f"(falha ao gerar descricao: {e})"
    for i in range(len(chs)):
        if i not in results:
            log(f"capitulo {i+1} falhou, tentando de novo")
            results[i] = call("draft", CRAFT, chapter_prompt(chs[i], i), cfg, "draft", log)

    # 3) MONTAGEM
    stage("montagem")
    ctas, antes, total_w = [], 0, sum(len(results[i].split()) for i in range(len(chs))) or 1
    for i in range(len(chs)):
        txt = results[i]
        for m_ in re.finditer(r"⟦CTA⟧(.*?)⟦/CTA⟧", txt, re.S):
            pos = antes + len(txt[:m_.start()].split())
            ctas.append({"cap": i + 1, "tipo": (cta_map.get(i + 1) or {}).get("tipo", "?"), "pos": round(100 * pos / total_w), "texto": m_.group(1).strip()})
        results[i] = re.sub(r"\s*⟦/?CTA⟧\s*", " ", txt).replace("  ", " ").strip() if "⟦" in txt else txt
        antes += len(results[i].split())
    script = "\n\n".join(results[i].strip() for i in range(len(chs)))
    out = os.path.join(DIRS["output"], time.strftime("%Y%m%d-%H%M%S") + "-" + slug(title))
    os.makedirs(out, exist_ok=True)
    open(os.path.join(out, "roteiro.txt"), "w", encoding="utf-8").write(script)
    open(os.path.join(out, "descricao.md"), "w", encoding="utf-8").write(_so_texto(description))
    json.dump(plan, open(os.path.join(out, "plano.json"), "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    if facts:
        open(os.path.join(out, "pesquisa.md"), "w", encoding="utf-8").write(facts_all)
    with open(os.path.join(out, "capitulos.md"), "w", encoding="utf-8") as f:
        for i, c in enumerate(chs):
            f.write(f"## {c['n']}. {c.get('title','')}  ({len(results[i].split())} palavras)\n\n{results[i]}\n\n")
    if venda:
        with open(os.path.join(out, "ctas.md"), "w", encoding="utf-8") as f:
            f.write(f"# CTAs de venda — {venda.get('produto','')}\n\nJá estão dentro do roteiro (roteiro.txt), nos pontos abaixo.\n\n")
            if not ctas:
                f.write("(nenhuma CTA foi marcada pela IA: confira o capítulo final.)\n")
            for n_, c_ in enumerate(ctas, 1):
                f.write(f"## CTA {n_} — {c_['tipo']} · capítulo {c_['cap']} · ~{c_['pos']}% do vídeo\n\n{c_['texto']}\n\n")
    words = len(script.split())
    log(f"PRONTO: {words} palavras em {int(time.time()-t0)}s")
    return {"dir": out, "words": words, "seconds": int(time.time() - t0), "usage": cfg["_usage"],
            "venda": bool(venda), "files": ["roteiro.txt", "descricao.md", "capitulos.md", "plano.json"] + (["pesquisa.md"] if facts else []) + (["ctas.md"] if venda else [])}


# ── ADAPTACAO CULTURAL de um roteiro pronto para outro idioma/publico (barata: 1 chamada esperta curta + DeepSeek + correcoes pontuais) ──
def adapta(job, cfg):
    """1) IA esperta (role 'plan') le o roteiro uma vez e devolve a DIRECAO (trocas culturais, tom, glossario, titulo).
    2) IA barata (role 'draft') escreve cada bloco ja no idioma e publico novos, seguindo a direcao.
    3) IA esperta revisa so o texto novo e devolve CORRECOES PONTUAIS (achar/trocar), aplicadas aqui: nada e reescrito por inteiro."""
    cfg = dict(cfg)
    cfg["_usage"] = {}
    log, stage = job["log"], job["stage"]
    p = job["profile"]
    src, src_title = job["src_text"], job["src_title"]
    lang = p.get("language") or "o idioma de destino"
    pub = p.get("audience") or p.get("target_culture") or f"publico nativo de {lang}"
    guia = (p.get("culture_guide") or "")[:1800]
    t0 = time.time()

    # NOVO: CTA config para adaptação
    cta_config = job.get("cta_config", {})
    cta_agressiva = cta_config.get("cta_agressiva", False)
    cta_destaque = cta_config.get("cta_destaque", False)
    alvo = f"IDIOMA DE DESTINO: {lang}\nPUBLICO DE DESTINO: {pub}" + (f"\nGUIA CULTURAL DO PUBLICO:\n{guia}" if guia else "") + \
        (f"\nOBSERVACOES DO DONO: {p['instructions']}" if p.get("instructions") else "") + (f"\nPROIBIDO: {p['banned']}" if p.get("banned") else "")

    stage("direção da adaptação")
    brief = call_json("plan", "Voce e um editor de roteiros de YouTube e especialista em adaptacao cultural entre publicos.",
                      f"""{alvo}

Abaixo esta um roteiro que JA funciona (idioma de origem: {job.get('src_lang') or 'detecte'}). Ele sera levado para outro publico. NAO e traducao literal: o publico de destino deve sentir que foi feito para ele.
Leia o roteiro e devolva a DIRECAO DA ADAPTACAO, curta e objetiva (e ela que guiara um tradutor barato, que so ve um bloco por vez). SOMENTE JSON:
{{"titulo": "titulo do video adaptado, no idioma de destino, forte e natural (nao traduzido ao pe da letra), mantendo a mesma promessa",
 "tom": "como esse publico fala e confia: formalidade, tratamento (tu/voce/Sie...), humor, ritmo, o que soa artificial",
 "trocas": [{{"original": "exemplo/unidade/comparacao/lugar/referencia/expressao do original", "adaptado": "equivalente que o publico de destino reconhece e que cumpre a MESMA funcao", "porque": "curto"}}],
 "manter": ["nomes proprios, numeros e fatos que ficam exatamente como estao"],
 "glossario": [{{"origem": "termo", "destino": "termo preciso"}}],
 "evitar": ["o que no original soaria estranho, ofensivo ou sem sentido para esse publico"],
 "estrutura": "em 1 frase: a estrutura narrativa (hook, viradas, payoffs) que NAO pode mudar"}}
No maximo 40 trocas, so as que realmente importam. Unidades e moeda: converta para o padrao do publico quando o numero for citado de forma aproximada; mantenha exato quando for dado tecnico.

TITULO ORIGINAL: {src_title}
ROTEIRO:
{src}""", cfg, "plan", log)
    log(f"direção pronta: {len(brief.get('trocas') or [])} trocas culturais ({int(time.time()-t0)}s)")
    brief_txt = json.dumps({k: brief.get(k) for k in ("tom", "trocas", "manter", "glossario", "evitar", "estrutura")}, ensure_ascii=False)

    paras = [x.strip() for x in re.split(r"\n\s*\n", src) if x.strip()]
    blocos, atual, n = [], [], 0
    for x in paras:
        w = len(x.split())
        if atual and n + w > 450:
            blocos.append(atual)
            atual, n = [], 0
        atual.append(x)
        n += w
    if atual:
        blocos.append(atual)
    stage("tradução adaptada")

    def traduz(i):
        ant = blocos[i - 1][-1] if i else ""
        dep = blocos[i + 1][0] if i + 1 < len(blocos) else ""
        pr = f"""{alvo}

DIRECAO DA ADAPTACAO (obrigatoria):
{brief_txt}

Voce escreve o BLOCO {i+1} de {len(blocos)} de um roteiro NARRADO para YouTube. Reescreva-o no idioma de destino, para o publico de destino, soando como um narrador nativo (nao como traducao): mesma ordem de ideias, mesmas revelacoes e mesmo ritmo, mas com as trocas culturais e o tom da direcao. Mantenha os paragrafos. Nao acrescente nem corte ideias. Nao cumprimente nem recapitule.
{('(contexto, NAO traduza) paragrafo anterior: ' + ant) if ant else 'ESTE E O COMECO DO VIDEO.'}
{('(contexto, NAO traduza) proximo paragrafo: ' + dep) if dep else 'ESTE E O FIM DO VIDEO.'}

BLOCO A ADAPTAR:
{chr(10).join(blocos[i])}

Responda SOMENTE com o texto adaptado, sem comentarios."""
        t = call("draft", "Voce e um narrador e adaptador nativo, preciso e natural. Escreva apenas a narracao pedida.", pr, cfg, "draft", log)
        log(f"bloco {i+1}/{len(blocos)} adaptado")
        return i, t.strip()

    res = {}
    with ThreadPoolExecutor(max_workers=min(len(blocos), 6)) as ex:
        for f in as_completed([ex.submit(traduz, i) for i in range(len(blocos))]):
            i, t = f.result()
            res[i] = t
    texto = "\n\n".join(res[i] for i in range(len(blocos)))

    stage("curadoria")
    patches = []
    try:
        q = call_json("plan", "Voce e um revisor nativo de adaptacao cultural, rigoroso e economico.",
                      f"""{alvo}

DIRECAO DA ADAPTACAO usada:
{brief_txt}

Abaixo esta o roteiro JA adaptado. Procure SO problemas reais: trecho que soa traduzido ou nao nativo, referencia/unidade/exemplo que o publico de destino nao reconhece, tratamento ou tom errado, sobra de palavra do idioma de origem, erro de glossario, frase estranha ou sem sentido.
NAO reescreva o texto. Devolva CORRECOES PONTUAIS. SOMENTE JSON:
{{"correcoes": [{{"achar": "trecho EXATO copiado do texto (de 3 a 40 palavras)", "trocar": "como deve ficar", "porque": "curto"}}]}}
No maximo 30 correcoes; nenhuma se o texto estiver bom.

TEXTO ADAPTADO:
{texto}""", cfg, "plan", log)
        for c_ in q.get("correcoes") or []:
            if isinstance(c_, dict) and c_.get("achar") and c_.get("trocar") and texto.count(c_["achar"]) == 1:
                texto = texto.replace(c_["achar"], c_["trocar"], 1)
                patches.append(c_)
        log(f"curadoria: {len(patches)} correção(ões) aplicada(s) de {len(q.get('correcoes') or [])} sugerida(s)")
    except Exception as e:  # noqa: BLE001
        log(f"curadoria falhou (o texto adaptado segue sem ela): {str(e)[:120]}")

    ratio = len(texto.split()) / max(1, len(src.split()))
    if not 0.6 < ratio < 1.6:
        log(f"AVISO: o texto adaptado tem {len(texto.split())} palavras contra {len(src.split())} do original")

    descricao = ""
    if job.get("src_desc"):
        try:
            descricao = call("draft", "Voce e especialista em descricoes de YouTube.",
                             f"""{alvo}
Adapte (nao traduza literalmente) esta descricao de video para o idioma e publico de destino. Titulo do video adaptado: {brief.get('titulo') or src_title}.
Mantenha a estrutura (gancho, capitulos com marcacao de tempo, fontes); mantenha as fontes e URLs como estao; adapte o texto. Responda so com a descricao.

{job['src_desc']}""", cfg, "draft", log)
        except Exception as e:  # noqa: BLE001
            log(f"descrição não adaptada: {str(e)[:100]}")

    titulo = str(brief.get("titulo") or src_title).strip()
    out = os.path.join(DIRS["output"], time.strftime("%Y%m%d-%H%M%S") + "-" + slug(titulo))
    os.makedirs(out, exist_ok=True)
    open(os.path.join(out, "roteiro.txt"), "w", encoding="utf-8").write(texto)
    files = ["roteiro.txt"]
    if descricao:
        open(os.path.join(out, "descricao.md"), "w", encoding="utf-8").write(_so_texto(descricao))
        files.append("descricao.md")
    json.dump({"origem": src_title, "idioma": lang, "publico": pub, "direcao": brief, "correcoes": patches}, open(os.path.join(out, "adaptacao.json"), "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    files.append("adaptacao.json")
    log(f"PRONTO: {len(texto.split())} palavras em {int(time.time()-t0)}s")
    return {"dir": out, "words": len(texto.split()), "seconds": int(time.time() - t0), "usage": cfg["_usage"], "venda": False, "files": files, "title": titulo, "idioma": lang}



PRESETS = {
    "agy_ultra": {"label": "AGY Google Ultra (Recomendado) — 100% no AGY, Zero Claude externo",
                  "desc": "Distribui entre os modelos do seu Google Ultra: Claude Sonnet 4.6 planeja e escreve, Gemini 4 Carbon lê referências e revisa, Gemini 3.8 Flash pesquisa na web e faz a descrição. Seu Claude CLI externo fica 100% poupado de reserva.",
                  "roles": {"plan": "agy-cli:sonnet", "draft": "agy-cli:sonnet", "qa": "agy-cli:carbon", "desc": "agy-cli:flash", "blueprint": "agy-cli:carbon", "research": "agy-cli:flash"}},
    "agy_escala": {"label": "AGY Google Ultra + DeepSeek — Escala Extrema (dezenas de roteiros/dia)",
                   "desc": "AGY Ultra faz referências (Gemini 4), pesquisa web (Flash), plano (Sonnet 4.6) e revisão (Gemini 4); DeepSeek escreve os capítulos em paralelo. Zero Claude externo.",
                   "roles": {"plan": "agy-cli:sonnet", "draft": "deepseek:deepseek-chat", "qa": "agy-cli:carbon", "desc": "agy-cli:flash", "blueprint": "agy-cli:carbon", "research": "agy-cli:flash"}},
    "claude_tudo": {"label": "Qualidade máxima — Claude CLI em tudo",
                    "desc": "Gasta mais da assinatura Claude CLI externa. Bom só para comparar.",
                    "roles": {"plan": "claude-cli:sonnet", "draft": "claude-cli:sonnet", "qa": "claude-cli:haiku", "desc": "claude-cli:haiku", "blueprint": "claude-cli:sonnet", "research": "claude-cli:sonnet"}},
    "equilibrado": {"label": "Equilibrado (antigo) — ChatGPT pesquisa, Claude planeja e revisa, DeepSeek escreve",
                    "desc": "Usa Claude CLI no plano e na revisão.",
                    "roles": {"plan": "claude-cli:sonnet", "draft": "deepseek:deepseek-chat", "qa": "claude-cli:haiku", "desc": "deepseek:deepseek-chat", "blueprint": "claude-cli:sonnet", "research": "codex-cli:default"}},
    "economia": {"label": "Economia de Claude (antigo) — Claude CLI só no plano",
                 "desc": "Por roteiro o Claude CLI faz o plano; escrita e revisão no DeepSeek, pesquisa no ChatGPT.",
                 "roles": {"plan": "claude-cli:sonnet", "draft": "deepseek:deepseek-chat", "qa": "deepseek:deepseek-chat", "desc": "deepseek:deepseek-chat", "blueprint": "claude-cli:sonnet", "research": "codex-cli:default"}},
    "turbo": {"label": "Velocidade máxima — ChatGPT + DeepSeek",
              "desc": "Plano e pesquisa no ChatGPT, escrita e revisão no DeepSeek, referências no AGY Ultra.",
              "roles": {"plan": "codex-cli:default", "draft": "deepseek:deepseek-chat", "qa": "deepseek:deepseek-chat", "desc": "deepseek:deepseek-chat", "blueprint": "agy-cli:carbon", "research": "codex-cli:default"}},
}


def cli_status():
    out = {}
    agy_exe = _AGY_BIN()
    if not (shutil.which(agy_exe) or os.path.exists(agy_exe)):
        out["agy"] = {"ok": False, "msg": "programa agy não instalado"}
    else:
        try:
            r = subprocess.run([shutil.which(agy_exe) or agy_exe, "models"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=25)
            txt = (r.stdout + r.stderr).strip()
            ok = r.returncode == 0 and "sign in" not in txt.lower()
            out["agy"] = {"ok": ok, "msg": "conectado (Claude Sonnet 4.6 · Gemini 4 Carbon · Flash)" if ok else "sem login (rode no Terminal: agy)"}
        except Exception as ex:
            out["agy"] = {"ok": False, "msg": str(ex)[:100]}
    for name, cmd in (("claude", ["claude", "auth", "status"]), ("codex", ["codex", "login", "status"])):
        if not shutil.which(cmd[0]):
            out[name] = {"ok": False, "msg": "programa não instalado"}
            continue
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
            txt = (r.stdout + r.stderr).strip()
            ok = r.returncode == 0 and ('loggedIn": true' in txt or "Logged in" in txt)
            out[name] = {"ok": ok, "msg": "conectado" if ok else "não está logado (rode no Terminal: %s login)" % cmd[0]}
        except Exception as ex:
            out[name] = {"ok": False, "msg": str(ex)[:100]}
    return out



def transcricao_youtube(url, log=None):
    """Baixa a legenda (a original, falada) de um video do YouTube com o yt-dlp e devolve (titulo, texto corrido)."""
    exe = shutil.which("yt-dlp")
    if not exe:
        raise RuntimeError("o yt-dlp não está instalado (precisa dele para ler o vídeo original)")
    url = str(url).strip()
    if not re.match(r"^https?://(www\.|m\.)?(youtube\.com|youtu\.be)/", url):
        raise RuntimeError("o link precisa ser de um vídeo do YouTube")
    with tempfile.TemporaryDirectory() as td:
        r = subprocess.run([exe, "--skip-download", "--no-warnings", "--no-playlist", "--dump-json", url], capture_output=True, text=True, timeout=90)
        if r.returncode != 0 or not r.stdout.strip():
            raise RuntimeError("não consegui abrir o vídeo: " + (r.stderr.strip().splitlines() or ["erro"])[-1][:140])
        info = json.loads(r.stdout.strip().splitlines()[-1])
        manual, auto = info.get("subtitles") or {}, info.get("automatic_captions") or {}
        lang0 = (info.get("language") or "").split("-")[0]
        cand = [k for k in auto if k.endswith("-orig")] if not manual else []
        pick = (list(manual)[:1] if manual else []) or cand[:1] or ([lang0] if lang0 in auto else []) or (["en"] if "en" in auto else [])
        if not pick:
            raise RuntimeError("esse vídeo não tem legenda para eu ler")
        subprocess.run([exe, "--skip-download", "--no-warnings", "--no-playlist", "--write-subs", "--write-auto-subs", "--sub-langs", pick[0],
                        "--sub-format", "vtt", "-o", os.path.join(td, "v.%(ext)s"), url], capture_output=True, text=True, timeout=120)
        arqs = [f for f in os.listdir(td) if f.endswith(".vtt")]
        if not arqs:
            raise RuntimeError("não consegui baixar a legenda desse vídeo")
        linhas, ant = [], ""
        for ln in open(os.path.join(td, arqs[0]), encoding="utf-8", errors="ignore").read().splitlines():
            ln = re.sub(r"<[^>]+>", "", ln).strip()
            if not ln or ln.startswith(("WEBVTT", "Kind:", "Language:", "NOTE")) or "-->" in ln or ln.isdigit():
                continue
            if ln != ant:
                linhas.append(ln)
            ant = ln
        texto = re.sub(r"\s+", " ", " ".join(linhas)).strip()
    if len(texto.split()) < 200:
        raise RuntimeError("a legenda desse vídeo veio curta demais")
    if log:
        log(f"original lido: {len(texto.split())} palavras (legenda {pick[0]})")
    return info.get("title") or "", texto


FIDELIDADE = """MODO FIDELIDADE NARRATIVA (prioridade MAXIMA, vale mais que qualquer outra regra de estilo abaixo):
Voce recebe o roteiro de REFERENCIA de um video que explodiu em views. Isso NAO e uma traducao e NAO e para copiar frases: e para entender POR QUE ele funcionou e levar essa mesma FORMULA para outro idioma e outro publico, escrevendo como um narrador NATIVO desse publico escreveria.
O que se PRESERVA (a arquitetura que gerou as views):
- a sequencia de cenas, revelacoes e viradas, na mesma ordem e com o mesmo peso no tempo;
- o MECANISMO do hook (o que prende nos primeiros segundos), dos ganchos abertos e dos payoffs, nos mesmos pontos;
- o ritmo (onde acelera, onde respira), o tipo de tensao, a progressao de ideias, o tom e a relacao com o espectador;
- os fatos, numeros e o raciocinio que sustentam cada etapa.
- o CONFLITO CENTRAL do roteiro de referencia (o motor dramatico que move a historia);
- a TESE e a PERSPECTIVA NARRATIVA (o ponto de vista, o angulo de ataque: critica, investigacao, denuncia, decadencia, revelacao, etc.);
- a mesma NATUREZA DE ABORDAGEM (se a referencia e uma denuncia, o novo roteiro NAO vira uma historia de inovacao ou sucesso; se e sobre decadencia, nao vira superacao — a FUNCAO DRAMATICA dos acontecimentos se preserva);
- a PROGRESSAO DRAMATICA e a ESCALADA EMOCIONAL (como a tensao sobe, onde estao os picos, como o espectador e levado do incio ao fim);
- a PROMESSA criada pelo TITULO e THUMBNAIL (a expectativa que o video cria e COMO ela e cumprida, traida ou superada);
- a LOGICA DOS ACONTECIMENTOS que conduz ao CLIMAX e a CONCLUSAO (a cadeia causal, as revelacoes encadeadas, o payoff final).
O que se ADAPTA (porque o publico e outro):
- as palavras, as frases, as expressoes e o humor: nada pode soar traduzido nem seguir a sintaxe do original frase por frase;
- exemplos, comparacoes, unidades, moeda, lugares e referencias culturais: troque por EQUIVALENTES que o publico-alvo reconhece na hora e que cumpram a MESMA funcao narrativa naquele ponto;
- a forma de abrir e fechar cada trecho, se o publico responde melhor a outro jeito, sem mudar a funcao do trecho.
Regra fundamental: preservar a FUNCAO NARRATIVA dos acontecimentos, nao copiar os acontecimentos em si.
O sistema deve encontrar fatos, situacoes e evidencias proprios do novo assunto que cumpram funcoes dramaticas equivalentes as da referencia.
NAO transforme, por exemplo, uma historia de denuncia e insatisfacao dos consumidores em uma historia de inovacao, sucesso ou reconhecimento empresarial apenas porque encontrou mais informacoes sobre esses temas.
NAO invente fatos ou force equivalencias. Quando nao houver evidencias suficientes para sustentar o conflito original, SINALIZE A LIMITACAO em vez de substituir silenciosamente a narrativa.
O resultado deve manter a mesma engenharia dramatica e a experiencia narrativa da referencia, mas com acontecimentos, informacoes, exemplos e redacao completamente originais.
Nao pule etapas, nao antecipe revelacoes, nao junte cenas nem acrescente cenas novas que mudem a estrutura.
"""


def divide_original(texto, n):
    pal = texto.split()
    tam = max(1, len(pal) // n)
    return [" ".join(pal[i * tam: (i + 1) * tam if i < n - 1 else len(pal)]) for i in range(n)]


def generate(job, cfg):
    cfg = dict(cfg)
    cfg["_usage"] = {}
    log, stage = job["log"], job["stage"]
    p, title = job["profile"], job["title"]
    total = int(job.get("words") or p.get("target_words") or 6000)
    cw = int(p.get("chapter_words") or 1400)
    n = max(2, round(total / cw))
    per = round(total / n)
    bps = job.get("blueprints") or []
    venda = job.get("venda") if venda_ok(job.get("venda")) else None          # padrao: SEM venda
    ctx = profile_block(p, bps, venda) + "\n\n" + blueprint_block(bps, bool(venda))
    extra = job.get("extra") or ""
    t0 = time.time()
    original, orig_chunks = "", []
    if job.get("fidelidade") and (job.get("base_texto") or job.get("original_url")):
        if job.get("base_texto"):
            original = re.sub(r"\s+", " ", str(job["base_texto"])).strip()
            log(f"referência-base: {len(original.split())} palavras")
        else:
            stage("lendo o vídeo original")
            _tit0, original = transcricao_youtube(job["original_url"], log)
        if not job.get("words"):
            total = max(total, len(original.split()))          # fiel: mesmo tamanho do original, a menos que voce escolha a duracao
            n = max(2, round(total / cw))
            per = round(total / n)
        orig_chunks = divide_original(original, n)
    fid = bool(job.get("fidelidade"))
    if fid:
        ctx = FIDELIDADE + "\n" + ctx

    # 0) PESQUISA em paralelo (so quando ligada)
    facts = []
    if job.get("research", True):
        stage("pesquisa")
        # 3 ângulos essenciais - paralelos, rápidos
        angles = [
            "CONTEXTO E CRONOLOGIA: datas exatas, sequência de eventos, local, contexto politico/economico/social.",
            "PERSONAGENS E NÚMEROS: personagens centrais (nomes, papéis, decisões), cifras, quantidades, valores exatos.",
            "CONTROVÉRSIAS E DETALHES: versões conflitantes, erros comuns, o que especialistas contestam, detalhes sensoriais documentados.",
        ]

        def research(a):
            return call("research", "Pesquisador rigoroso. Use busca na web. Nunca invente: se não achar, não liste.",
                        f"""TEMA: {title}
{('NOTAS: ' + extra) if extra else ''}
Público: {p.get('language','')} / {p.get('audience','')}

ÂNGULO: {a}

Regra: máx 3 buscas, 2 melhores páginas. 8 a 10 fatos, UM JSON POR LINHA:
{{"claim": "fato com números/datas", "url": "http...", "publication": "BBC/Reuters/Arquivo...", "excerpt": "trecho da fonte (50-200 chars)", "source_type": "primaria|institucional|academica|jornalismo|testemunhal|secundaria", "date": "YYYY-MM-DD", "confidence": "alta|media|baixa"}}

Regras: NÃO invente. Confiança 'alta' SÓ com URL+excerpt>50+fonte primária/institucional/testemunhal. Divergências = 2 linhas. Priorize primárias/institucionais/testemunhais e veículos sérios (BBC, Reuters, AP, AFP, Arquivos Nacionais). Sem intro/conclusão. 1 LINHA = 1 JSON = 1 FATO.""", cfg, "research", log)

        parts = []
        with ThreadPoolExecutor(max_workers=len(angles)) as ex:
            futs = {ex.submit(research, a): a for a in angles}
            for f in as_completed(futs):
                try:
                    parts.append(f.result())
                except Exception as e:
                    log(f"pesquisa ângulo falhou: {str(e)[:120]}")
        facts = parse_facts(parts)
        # Dedup simples + numeração F1, F2...
        facts = dedup_and_number_facts(facts)

        log(f"pesquisa pronta: {len(facts)} fatos ({int(time.time()-t0)}s)")
    facts_by_id = {f["id"]: f for f in facts}
    # facts_all enriquecido para o plano: inclui status, URL, excerpt
    facts_all = "\n".join(
        f"[{f['id']}] {f.get('claim', f.get('text', ''))} | STATUS: {f.get('status', 'NAO_COMPROVADO')} | FONTE: {f.get('publication', '')} | URL: {f.get('url', '')} | EXCERTO: {f.get('excerpt', '')[:120]}"
        for f in facts
    )

    # 1) PLANO
    stage("plano")
    facts_in_plan = (f"\nFICHA DE PESQUISA NUMERADA (fatos verificados na web; confianca 'baixa' so com ressalva; onde as fontes divergem, use a divergencia como tensao):\n{facts_all}\n" if facts else "")
    plan_prompt = f"""{ctx}
{facts_in_plan}
TITULO DO VIDEO: {title}
{('NOTAS DO PRODUTOR: ' + extra) if extra else ''}
DURACAO ALVO: ~{total} palavras narradas.
{('ROTEIRO DE REFERENCIA (o video que viralizou; base da FORMULA, nao para traduzir):' + chr(10) + original + chr(10) + 'Antes dos capitulos, preencha "winning_formula": 6 a 10 itens curtos dizendo O QUE faz esse roteiro funcionar (mecanismo do hook, como a tensao sobe, onde estao as viradas, que expectativa e criada e quebrada, o tom, o ritmo). No plano, o capitulo k cobre o k-esimo bloco de ~' + str(per) + ' palavras da referencia, na MESMA ordem; em "beats" liste as batidas reais daquele bloco (o que acontece, qual numero, qual virada) ja ADAPTADAS ao publico do canal; "adaptation_map" diz o que trocou e por que. Mesmo mecanismo de hook do original, com palavras e exemplos do publico-alvo.') if original else ''}

Crie o PLANO COMPLETO do roteiro com EXATAMENTE {n} capitulos (~{per} palavras cada). Pense como estrategista de retencao: a curva de tensao precisa subir, com payoffs que abrem novas perguntas. Se ha adaptacao de outra cultura, crie o mapa de adaptacao (original -> equivalente na cultura-alvo).
{('VENDA ATIVADA: inclua no JSON o campo "ctas" com as chamadas de venda e em que capitulo entram. Posicao: ' + ('so no ultimo capitulo (tipo principal)' if venda.get('onde') == 'fim' else 'uma ponte no meio do video e a principal no ultimo capitulo') + f'; no maximo {int(venda.get("n_ctas") or 2)} chamadas no total, nenhuma nos 2 primeiros capitulos. Escolha capitulos em que a historia mostra um PROBLEMA, erro, perda ou dificuldade que sirva de gancho para a dor da oferta, e diga em "objetivo" qual e esse gancho.') if venda else ''}
{'Em cada capitulo, liste em "facts" os IDs (ex.: "F3") dos fatos da ficha que ele vai usar (5 a 12 por capitulo; o mesmo fato pode aparecer em mais de um se necessario). Cada capitulo so recebera os fatos que voce listar.' if facts else ''}

Responda SOMENTE com JSON:
{{"title_promise": "o que o titulo promete e o que sera entregue",
 "hook": {{"type": "...", "idea": "como abrir em 30s"}},
 "winning_formula": ["..."],
 "adaptation_map": [{{"original": "...", "adapted": "..."}}],
 {'"ctas": [{"chapter": 3, "tipo": "ponte|principal", "objetivo": "o que essa chamada faz"}],' if venda else ''}
 "chapters": [{{"n": 1, "title": "nome interno", "job": "funcao narrativa", "beats": ["batidas em ordem"], "facts": ["F1"], "open_loop": "pergunta aberta no capitulo",
   "payoff": "o que e entregue", "rehook_end": "gancho final p/ o proximo", "opens_with": "como abre (ponte do anterior)", "words": {per}}}]}}"""
    plan = call_json("plan", CRAFT, plan_prompt, cfg, "plan", log)
    chs = plan["chapters"]
    log(f"plano pronto: {len(chs)} capitulos ({int(time.time()-t0)}s)")
    cta_map = {}
    if venda:
        for c_ in plan.get("ctas") or []:
            try:
                n_ = int(c_.get("chapter"))
                if 1 <= n_ <= len(chs):
                    cta_map[n_] = {"tipo": "principal" if str(c_.get("tipo")) == "principal" else "ponte", "objetivo": str(c_.get("objetivo") or "")}
            except (TypeError, ValueError):
                pass
        if not any(v["tipo"] == "principal" for v in cta_map.values()) or len(chs) not in cta_map:
            cta_map[len(chs)] = {"tipo": "principal", "objetivo": "convidar para a oferta, dizer como acessar e fechar"}
        for k_ in [k for k in cta_map if k < 3 and k != len(chs)]:
            cta_map.pop(k_)
        if venda.get("onde") == "fim":
            cta_map = {k: v for k, v in cta_map.items() if k == len(chs)}
        elif len(cta_map) < 2 and len(chs) >= 4:
            cta_map.setdefault(max(3, len(chs) // 2), {"tipo": "ponte", "objetivo": "ponte suave para a oferta, ligada ao ponto da historia"})
        plan["ctas"] = [{"chapter": k, **v} for k, v in sorted(cta_map.items())]
    plan_compact = json.dumps({k: plan[k] for k in plan if k not in ("chapters", "ctas")}, ensure_ascii=False)
    outline = "\n".join(f"{c['n']}. {c.get('title','')} — {c.get('job','')} | gancho final: {c.get('rehook_end','')}" for c in chs)

    def chapter_facts(c):
        ids = [i for i in (c.get("facts") or []) if i in facts_by_id]
        sel = [facts_by_id[i] for i in ids] or facts[:12]
        lines = []
        for f in sel:
            base = f"[{f['id']}] {f.get('claim', f.get('text', ''))}"
            meta = []
            if f.get('status'): meta.append(f"STATUS: {f['status']}")
            if f.get('url'): meta.append(f"URL: {f['url']}")
            if f.get('publication'): meta.append(f"FONTE: {f['publication']}")
            if f.get('excerpt'): meta.append(f"EXCERTO: {f['excerpt'][:200]}")
            if f.get('confidence'): meta.append(f"CONFIANCA: {f['confidence']}")
            if f.get('confidence_reasoning'): meta.append(f"RAZAO: {f['confidence_reasoning'][:150]}")
            if f.get('contradictions'): meta.append(f"CONTRADICAO: {json.dumps(f['contradictions'], ensure_ascii=False)[:200]}")
            if meta:
                base += " | " + " | ".join(meta)
            lines.append(base)
        return "\n".join(lines)

    def facts_block(c):
        if not facts:
            return ""
        return ("\nFATOS PESQUISADOS PARA ESTE CAPITULO — USE ESTES DADOS COM EVIDÊNCIA:\n"
                "• NÃO afirme números, datas, nomes que não estejam aqui ou sem certeza absoluta.\n"
                "• Status CONTROVERSO: contextualize a divergência relevante; NÃO é obrigatório narrar todas as versões — contextualize o que for relevante para a narrativa e omita detalhes secundários. Não transforme versão controversa em fato definitivo.\n"
                "• Status NAO_COMPROVADO / FONTE_NAO_VERIFICADA = NÃO use como fato afirmativo; use 'segundo...' ou omita.\n"
                "• Status CONFIRMADO/BEM_FUNDAMENTADO: pode afirmar; cite a publicação quando fortalecer a narrativa (não precisa citar em toda frase).\n"
                "• RASTREABILIDADE INTERNA vs ATRIBUIÇÃO NARRATIVA: cada afirmação factual deve ter correspondência com evidência (rastreabilidade interna), mas a atribuição narrativa ('segundo X', 'documento Y mostra') é opcional e a critério do ritmo narrativo.\n" + chapter_facts(c) + "\n")

    def cta_instr(n_):
        if not venda or n_ not in cta_map:
            return ""
        t_ = cta_map[n_]
        return (f"CTA DE VENDA NESTE CAPITULO ({t_['tipo']}; objetivo: {t_['objetivo']}): escreva UM trecho de "
                f"{'170-260' if t_['tipo'] == 'principal' else '130-200'} palavras, encaixado LOGO DEPOIS da passagem deste capitulo que mostra um problema ou dificuldade (se preciso, crie essa passagem ligada ao tema), "
                "seguindo a LINHA DE COPY DA VENDA e usando SOMENTE as informacoes da OFERTA; depois dele, volte para a historia. "
                "Envolva exatamente esse trecho com os marcadores ⟦CTA⟧ e ⟦/CTA⟧ (eles serao removidos da narracao).")

    def orig_block(idx):
        if not orig_chunks:
            return ""
        pal = original.split()
        ini = sum(len(x.split()) for x in orig_chunks[:idx])
        antes = " ".join(pal[max(0, ini - 40):ini])
        depois = " ".join(pal[ini + len(orig_chunks[idx].split()): ini + len(orig_chunks[idx].split()) + 40])
        return (f"TRECHO DA REFERENCIA QUE ESTE CAPITULO RECONTA PARA OUTRO PUBLICO (mesma ordem e mesmas batidas; NAO traduza nem siga as frases dele: escreva do zero, nativo, com exemplos do publico-alvo):\n{orig_chunks[idx]}\n"
                f"(so para contexto, NAO reconte: logo antes o original diz «{antes}»; logo depois diz «{depois}». O trecho pode comecar ou terminar no meio de uma frase: "
                "comece e termine no ponto mais natural, sem repetir o que o capitulo vizinho cobre e sem deixar nada de fora.)\n")

    def chapter_prompt(c, idx, extra_fix=""):
        prev_c = chs[idx - 1] if idx > 0 else None
        next_c = chs[idx + 1] if idx < len(chs) - 1 else None
        first, last = idx == 0, idx == len(chs) - 1
        return f"""{ctx}
{facts_block(c)}
TITULO: {title}
PLANO GERAL: {plan_compact}
ROTEIRO COMPLETO (resumo dos capitulos):
{outline}

VOCE ESCREVE SOMENTE O CAPITULO {c['n']} de {len(chs)}: "{c.get('title','')}"
Funcao: {c.get('job','')}
Batidas (em ordem): {json.dumps(c.get('beats',[]), ensure_ascii=False)}
Pergunta em aberto: {c.get('open_loop','')}
Payoff: {c.get('payoff','')}
Termina com gancho: {c.get('rehook_end','')}
Abertura/ponte: {c.get('opens_with','')}
{orig_block(idx)}
{('Capitulo anterior termina com: ' + prev_c.get('rehook_end','')) if prev_c else ''}
{('Proximo capitulo abre com: ' + next_c.get('opens_with','')) if next_c else ''}
{'ESTE E O CAPITULO DE ABERTURA: aplique a regra de HOOK com maxima forca; nada de saudacao.' if first else 'Continue direto da ponte, sem recapitular nem cumprimentar.'}
{'ESTE E O ULTIMO CAPITULO: entregue o payoff final, uma conclusao com peso emocional e o CTA conforme as regras do canal. Nao resuma o video.' if last else 'Nao conclua o video; termine no gancho indicado.'}
{cta_instr(c['n'])}
{extra_fix}
TAMANHO: {c.get('words', per)} palavras (±15%). DENSIDADE DE INFORMAÇÃO > CONTAGEM DE PALAVRAS.
PROIBIDO: repetir informações já ditas, recapitular o óbvio, encher linguiça para atingir contagem.
Cada frase deve avançar a narrativa ou trazer fato novo. Escreva apenas a narracao."""

    use_qa = job.get("qa", True)

    def cycle(i):
        """Escreve -> revisa -> corrige (so se grave) tudo no mesmo trabalhador: sem esperar os outros capitulos."""
        c = chs[i]
        t = call("draft", CRAFT, chapter_prompt(c, i), cfg, "draft", log)
        log(f"capitulo {i+1}/{len(chs)} escrito ({len(t.split())} palavras)")
        if not use_qa:
            return i, t
        issues = local_issues(t, p.get("banned"))
        tw = int(c.get("words", per))
        wc = len(t.split())
        if wc < 0.75 * tw:
            issues.append(f"curto demais: {wc} palavras, alvo {tw} (±15%); expanda com NOVOS fatos/cenas, não repetição")
        elif wc > 1.2 * tw:
            issues.append(f"longo demais: {wc} palavras, alvo {tw} (±15%); corte redundâncias e foque na densidade informativa")
        # Verifica redundância simples (frases repetidas)
        sentences = [s.strip() for s in re.split(r"[.!?]+", t) if len(s.strip()) > 20]
        if len(sentences) > 3:
            seen = set()
            duplicates = 0
            for s in sentences:
                key = " ".join(s.split()[:8]).lower()
                if key in seen:
                    duplicates += 1
                seen.add(key)
            if duplicates > len(sentences) * 0.15:
                issues.append(f"redundância detectada: {duplicates} frases com início idêntico; varie a estrutura e evite repetir ideias")
        try:
            q = call_json("qa", "Voce e editor de retencao de YouTube, rigoroso e objetivo. TAREFA EXTRA: AUDITORIA FATUAL + ANTI-REDUNDÂNCIA.",
                          f"""Avalie este capitulo (idioma: {p.get('language','')}) contra o plano. Aponte SO problemas reais, classificando a gravidade:
"alta" = quebra a retencao ou a verdade (hook/rehook ausente, tensao despenca, trecho que soa traduzido/nao nativo, FATO SEM EVIDENCIA OU CONTRARIO A PESQUISA, REDUNDÂNCIA EXCESSIVA, ENCHIMENTO DE LINGUIÇA, nao cumpre payoff ou gancho)
"media"/"baixa" = ajustes de gosto (nao serao corrigidos)

=== AUDITORIA FATUAL + QUALIDADE NARRATIVA ===
Para CADA afirmação factual no texto (números, datas, nomes, cifras, responsabilidades, causalidades):
1. Identifique o fato correspondente na pesquisa (F1, F2...).
2. Verifique: o texto respeita o status do fato? Há correspondência interna (rastreabilidade) entre afirmação e evidência?
   - Status CONFIRMADO/BEM_FUNDAMENTADO: pode afirmar; a atribuição narrativa ('segundo X', 'documento Y') é OPCIONAL — use quando fortalecer a narrativa, não em toda frase.
   - Status CONTROVERSO: contextualize a divergência RELEVANTE; NÃO é obrigatório narrar todas as versões — contextualize o que importa para a narrativa, omita detalhes secundários, NÃO transforme versão controversa em fato definitivo.
   - Status NAO_COMPROVADO/FONTE_NAO_VERIFICADA: NÃO afirme como fato; use 'segundo X' ou omita.
   - Status FONTE_NAO_VERIFICADA: trata-se como NAO_COMPROVADA para fins de afirmação.
3. Se o texto afirma número/data/nome NÃO presente na pesquisa → PROBLEMA ALTA.
4. Se o texto contradiz excerto/URL da pesquisa → PROBLEMA ALTA.
5. Alegações sensíveis (crime, tortura, responsabilidade, morte, deportação) exigem status CONFIRMADO/BEM_FUNDAMENTADO com URL + excerto verificado.
6. RASTREABILIDADE INTERNA vs ATRIBUIÇÃO NARRATIVA: cada afirmação factual deve ter correspondência com evidência na pesquisa (rastreabilidade interna), mas a atribuição narrativa ('segundo X', 'documento Y mostra') é OPCIONAL e a critério do ritmo narrativo — NÃO cite a publicação em toda frase.

=== ANTI-REDUNDÂNCIA (OBRIGATÓRIO) ===
- PROBLEMA ALTA se: repete a mesma informação 2+ vezes no mesmo capítulo
- PROBLEMA ALTA se: recapitula o que já foi dito no capítulo anterior sem necessidade narrativa
- PROBLEMA ALTA se: usa frases de enchimento ("é importante notar que", "vale ressaltar que", "como vimos anteriormente") para encher linguiça
- PROBLEMA ALTA se: repete o mesmo fato com palavras diferentes só para atingir contagem de palavras
- EXIGIDO: cada frase deve trazer NOVA informação, avançar a narrativa ou aprofundar o fato anterior
- DENSIDADE > CONTAGEM: preferir 800 palavras densas a 1200 com repetição

Capitulo {c['n']}/{len(chs)} — funcao: {c.get('job','')}; gancho final previsto: {c.get('rehook_end','')}
{('FIDELIDADE NARRATIVA: compare com o trecho de referencia abaixo. E problema "alta" se: (1) omitir, reordenar ou resumir uma batida/virada/numero da referencia; (2) acrescentar cena que muda a estrutura; (3) antecipar uma revelacao; (4) o texto soar como traducao/copia frase a frase em vez de narracao nativa adaptada ao publico; (5) NAO preservar a FUNCAO NARRATIVA do beat correspondente (ex.: se a referencia tem beat de "revelacao que quebra expectativa", o novo deve ter beat com mesma funcao dramatica usando fatos do novo assunto); (6) mudar o CONFLITO CENTRAL, a TESE/PERSPECTIVA, a NATUREZA DA ABORDAGEM (denuncia->inovacao, decadencia->superacao), a PROGRESSAO EMOCIONAL, a PROMESSA DO TITULO ou a LOGICA DO CLIMAX da referencia. ' + chr(10) + 'ORIGINAL:' + chr(10) + orig_chunks[i]) if orig_chunks else ''}
{facts_block(c)}
TEXTO:
{t}

Responda SOMENTE JSON: {{"ok": true/false, "issues": [{{"sev": "alta|media|baixa", "text": "problema concreto e como corrigir"}}]}}""", cfg, "qa", log)
            issues += [x.get("text", "") for x in q.get("issues", []) if isinstance(x, dict) and x.get("sev") == "alta"]
        except Exception as e:
            log(f"qa do capitulo {i+1} falhou: {str(e)[:100]}")
        if issues:
            log(f"capitulo {i+1}: corrigindo {len(issues)} problema(s) grave(s)")
            fx = "ESTE CAPITULO JA FOI ESCRITO E TEVE PROBLEMAS GRAVES. Reescreva-o INTEIRO corrigindo:\n- " + "\n- ".join(issues) + "\n\nVERSAO ATUAL:\n" + t
            try:
                t2 = call("draft", CRAFT, chapter_prompt(c, i, fx), cfg, "draft", log)
                if len(t2.split()) > 0.6 * len(t.split()):
                    t = t2
            except Exception as e:
                log(f"correcao do capitulo {i+1} falhou: {str(e)[:100]}")
        return i, t

    def desc():
        sources = []
        for f in facts:
            pub = f.get("publication") or f.get("source")
            if pub and pub not in sources:
                sources.append(pub)
        # Fontes só como títulos limpos (sem URLs) pro YouTube
        sources_clean = []
        for s in sources[:40]:
            clean = re.sub(r'\s*[-\(]\s*https?://[^\s)]+[\)]?\s*', '', s)
            clean = clean.strip()
            if clean and clean not in sources_clean:
                sources_clean.append(clean)
        pr = f"""{profile_block(p, [], venda)}
TITULO: {title}
PLANO: {plan_compact}
{p.get('description_template','')}
Escreva a descricao do video no idioma do canal: 2-3 linhas de gancho direto, sem marcacao de capitulos nem timestamps.
{'Na secao FONTES use SOMENTE estes titulos (sem URLs, sem links):' + chr(10) + chr(10).join('- ' + s for s in sources_clean) if sources_clean else 'Sem pesquisa web: liste fontes provaveis como titulos limpos (sem URLs), marque [verificar] ao lado de qualquer fonte de que nao tenha certeza.'}
NAO inclua links, URLs, marcadores de tempo, numeros de capitulo ou timestamps na descricao."""
        return call("desc", "Voce e especialista em descricoes de YouTube (sem links, sem timestamps).", pr, cfg, "draft", log)

    # 2) CAPITULOS + REVISAO em paralelo (pipeline por capitulo) e descricao junto
    stage("escrita e revisao" if use_qa else "escrita")
    results = {}
    with ThreadPoolExecutor(max_workers=len(chs) + 1) as ex:
        fd = ex.submit(desc)
        futs = {ex.submit(cycle, i): i for i in range(len(chs))}
        for f in as_completed(futs):
            try:
                i, t = f.result()
                results[i] = t
            except Exception as e:
                log(f"capitulo {futs[f]+1} falhou: {str(e)[:120]}")
        try:
            description = fd.result()
        except Exception as e:
            description = f"(falha ao gerar descricao: {e})"
    for i in range(len(chs)):
        if i not in results:
            log(f"capitulo {i+1} falhou, tentando de novo")
            results[i] = call("draft", CRAFT, chapter_prompt(chs[i], i), cfg, "draft", log)

    # 3) MONTAGEM
    stage("montagem")
    ctas, antes, total_w = [], 0, sum(len(results[i].split()) for i in range(len(chs))) or 1
    for i in range(len(chs)):
        txt = results[i]
        for m_ in re.finditer(r"⟦CTA⟧(.*?)⟦/CTA⟧", txt, re.S):
            pos = antes + len(txt[:m_.start()].split())
            ctas.append({"cap": i + 1, "tipo": (cta_map.get(i + 1) or {}).get("tipo", "?"), "pos": round(100 * pos / total_w), "texto": m_.group(1).strip()})
        results[i] = re.sub(r"\s*⟦/?CTA⟧\s*", " ", txt).replace("  ", " ").strip() if "⟦" in txt else txt
        antes += len(results[i].split())
    script = "\n\n".join(results[i].strip() for i in range(len(chs)))
    out = os.path.join(DIRS["output"], time.strftime("%Y%m%d-%H%M%S") + "-" + slug(title))
    os.makedirs(out, exist_ok=True)
    open(os.path.join(out, "roteiro.txt"), "w", encoding="utf-8").write(script)
    open(os.path.join(out, "descricao.md"), "w", encoding="utf-8").write(_so_texto(description))
    json.dump(plan, open(os.path.join(out, "plano.json"), "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    if facts:
        open(os.path.join(out, "pesquisa.md"), "w", encoding="utf-8").write(facts_all)
    with open(os.path.join(out, "capitulos.md"), "w", encoding="utf-8") as f:
        for i, c in enumerate(chs):
            f.write(f"## {c['n']}. {c.get('title','')}  ({len(results[i].split())} palavras)\n\n{results[i]}\n\n")
    if venda:
        with open(os.path.join(out, "ctas.md"), "w", encoding="utf-8") as f:
            f.write(f"# CTAs de venda — {venda.get('produto','')}\n\nJá estão dentro do roteiro (roteiro.txt), nos pontos abaixo.\n\n")
            if not ctas:
                f.write("(nenhuma CTA foi marcada pela IA: confira o capítulo final.)\n")
            for n_, c_ in enumerate(ctas, 1):
                f.write(f"## CTA {n_} — {c_['tipo']} · capítulo {c_['cap']} · ~{c_['pos']}% do vídeo\n\n{c_['texto']}\n\n")
    words = len(script.split())
    log(f"PRONTO: {words} palavras em {int(time.time()-t0)}s")
    return {"dir": out, "words": words, "seconds": int(time.time() - t0), "usage": cfg["_usage"],
            "venda": bool(venda), "files": ["roteiro.txt", "descricao.md", "capitulos.md", "plano.json"] + (["pesquisa.md"] if facts else []) + (["ctas.md"] if venda else [])}


# ── ADAPTACAO CULTURAL de um roteiro pronto para outro idioma/publico (barata: 1 chamada esperta curta + DeepSeek + correcoes pontuais) ──
def adapta(job, cfg):
    """1) IA esperta (role 'plan') le o roteiro uma vez e devolve a DIRECAO (trocas culturais, tom, glossario, titulo).
    2) IA barata (role 'draft') escreve cada bloco ja no idioma e publico novos, seguindo a direcao.
    3) IA esperta revisa so o texto novo e devolve CORRECOES PONTUAIS (achar/trocar), aplicadas aqui: nada e reescrito por inteiro."""
    cfg = dict(cfg)
    cfg["_usage"] = {}
    log, stage = job["log"], job["stage"]
    p = job["profile"]
    src, src_title = job["src_text"], job["src_title"]
    lang = p.get("language") or "o idioma de destino"
    pub = p.get("audience") or p.get("target_culture") or f"publico nativo de {lang}"
    guia = (p.get("culture_guide") or "")[:1800]
    t0 = time.time()
    alvo = f"IDIOMA DE DESTINO: {lang}\nPUBLICO DE DESTINO: {pub}" + (f"\nGUIA CULTURAL DO PUBLICO:\n{guia}" if guia else "") + \
        (f"\nOBSERVACOES DO DONO: {p['instructions']}" if p.get("instructions") else "") + (f"\nPROIBIDO: {p['banned']}" if p.get("banned") else "")

    stage("direção da adaptação")
    brief = call_json("plan", "Voce e um editor de roteiros de YouTube e especialista em adaptacao cultural entre publicos.",
                      f"""{alvo}

Abaixo esta um roteiro que JA funciona (idioma de origem: {job.get('src_lang') or 'detecte'}). Ele sera levado para outro publico. NAO e traducao literal: o publico de destino deve sentir que foi feito para ele.
Leia o roteiro e devolva a DIRECAO DA ADAPTACAO, curta e objetiva (e ela que guiara um tradutor barato, que so ve um bloco por vez). SOMENTE JSON:
{{"titulo": "titulo do video adaptado, no idioma de destino, forte e natural (nao traduzido ao pe da letra), mantendo a mesma promessa",
 "tom": "como esse publico fala e confia: formalidade, tratamento (tu/voce/Sie...), humor, ritmo, o que soa artificial",
 "trocas": [{{"original": "exemplo/unidade/comparacao/lugar/referencia/expressao do original", "adaptado": "equivalente que o publico de destino reconhece e que cumpre a MESMA funcao", "porque": "curto"}}],
 "manter": ["nomes proprios, numeros e fatos que ficam exatamente como estao"],
 "glossario": [{{"origem": "termo", "destino": "termo preciso"}}],
 "evitar": ["o que no original soaria estranho, ofensivo ou sem sentido para esse publico"],
 "estrutura": "em 1 frase: a estrutura narrativa (hook, viradas, payoffs) que NAO pode mudar"}}
No maximo 40 trocas, so as que realmente importam. Unidades e moeda: converta para o padrao do publico quando o numero for citado de forma aproximada; mantenha exato quando for dado tecnico.

TITULO ORIGINAL: {src_title}
ROTEIRO:
{src}""", cfg, "plan", log)
    log(f"direção pronta: {len(brief.get('trocas') or [])} trocas culturais ({int(time.time()-t0)}s)")
    brief_txt = json.dumps({k: brief.get(k) for k in ("tom", "trocas", "manter", "glossario", "evitar", "estrutura")}, ensure_ascii=False)

    paras = [x.strip() for x in re.split(r"\n\s*\n", src) if x.strip()]
    blocos, atual, n = [], [], 0
    for x in paras:
        w = len(x.split())
        if atual and n + w > 450:
            blocos.append(atual)
            atual, n = [], 0
        atual.append(x)
        n += w
    if atual:
        blocos.append(atual)
    stage("tradução adaptada")

    def traduz(i):
        ant = blocos[i - 1][-1] if i else ""
        dep = blocos[i + 1][0] if i + 1 < len(blocos) else ""
        pr = f"""{alvo}

DIRECAO DA ADAPTACAO (obrigatoria):
{brief_txt}

Voce escreve o BLOCO {i+1} de {len(blocos)} de um roteiro NARRADO para YouTube. Reescreva-o no idioma de destino, para o publico de destino, soando como um narrador nativo (nao como traducao): mesma ordem de ideias, mesmas revelacoes e mesmo ritmo, mas com as trocas culturais e o tom da direcao. Mantenha os paragrafos. Nao acrescente nem corte ideias. Nao cumprimente nem recapitule.
{('(contexto, NAO traduza) paragrafo anterior: ' + ant) if ant else 'ESTE E O COMECO DO VIDEO.'}
{('(contexto, NAO traduza) proximo paragrafo: ' + dep) if dep else 'ESTE E O FIM DO VIDEO.'}

BLOCO A ADAPTAR:
{chr(10).join(blocos[i])}

Responda SOMENTE com o texto adaptado, sem comentarios."""
        t = call("draft", "Voce e um narrador e adaptador nativo, preciso e natural. Escreva apenas a narracao pedida.", pr, cfg, "draft", log)
        log(f"bloco {i+1}/{len(blocos)} adaptado")
        return i, t.strip()

    res = {}
    with ThreadPoolExecutor(max_workers=min(len(blocos), 6)) as ex:
        for f in as_completed([ex.submit(traduz, i) for i in range(len(blocos))]):
            i, t = f.result()
            res[i] = t
    texto = "\n\n".join(res[i] for i in range(len(blocos)))

    stage("curadoria")
    patches = []
    try:
        q = call_json("plan", "Voce e um revisor nativo de adaptacao cultural, rigoroso e economico.",
                      f"""{alvo}

DIRECAO DA ADAPTACAO usada:
{brief_txt}

Abaixo esta o roteiro JA adaptado. Procure SO problemas reais: trecho que soa traduzido ou nao nativo, referencia/unidade/exemplo que o publico de destino nao reconhece, tratamento ou tom errado, sobra de palavra do idioma de origem, erro de glossario, frase estranha ou sem sentido.
NAO reescreva o texto. Devolva CORRECOES PONTUAIS. SOMENTE JSON:
{{"correcoes": [{{"achar": "trecho EXATO copiado do texto (de 3 a 40 palavras)", "trocar": "como deve ficar", "porque": "curto"}}]}}
No maximo 30 correcoes; nenhuma se o texto estiver bom.

TEXTO ADAPTADO:
{texto}""", cfg, "plan", log)
        for c_ in q.get("correcoes") or []:
            if isinstance(c_, dict) and c_.get("achar") and c_.get("trocar") and texto.count(c_["achar"]) == 1:
                texto = texto.replace(c_["achar"], c_["trocar"], 1)
                patches.append(c_)
        log(f"curadoria: {len(patches)} correção(ões) aplicada(s) de {len(q.get('correcoes') or [])} sugerida(s)")
    except Exception as e:  # noqa: BLE001
        log(f"curadoria falhou (o texto adaptado segue sem ela): {str(e)[:120]}")

    ratio = len(texto.split()) / max(1, len(src.split()))
    if not 0.6 < ratio < 1.6:
        log(f"AVISO: o texto adaptado tem {len(texto.split())} palavras contra {len(src.split())} do original")

    descricao = ""
    if job.get("src_desc"):
        try:
            descricao = call("draft", "Voce e especialista em descricoes de YouTube.",
                             f"""{alvo}
Adapte (nao traduza literalmente) esta descricao de video para o idioma e publico de destino. Titulo do video adaptado: {brief.get('titulo') or src_title}.
Mantenha a estrutura (gancho, capitulos com marcacao de tempo, fontes); mantenha as fontes e URLs como estao; adapte o texto. Responda so com a descricao.

{job['src_desc']}""", cfg, "draft", log)
        except Exception as e:  # noqa: BLE001
            log(f"descrição não adaptada: {str(e)[:100]}")

    titulo = str(brief.get("titulo") or src_title).strip()
    out = os.path.join(DIRS["output"], time.strftime("%Y%m%d-%H%M%S") + "-" + slug(titulo))
    os.makedirs(out, exist_ok=True)
    open(os.path.join(out, "roteiro.txt"), "w", encoding="utf-8").write(texto)
    files = ["roteiro.txt"]
    if descricao:
        open(os.path.join(out, "descricao.md"), "w", encoding="utf-8").write(_so_texto(descricao))
        files.append("descricao.md")
    json.dump({"origem": src_title, "idioma": lang, "publico": pub, "direcao": brief, "correcoes": patches}, open(os.path.join(out, "adaptacao.json"), "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    files.append("adaptacao.json")
    log(f"PRONTO: {len(texto.split())} palavras em {int(time.time()-t0)}s")
    return {"dir": out, "words": len(texto.split()), "seconds": int(time.time() - t0), "usage": cfg["_usage"], "venda": False, "files": files, "title": titulo, "idioma": lang}



PRESETS = {
    "agy_ultra": {"label": "AGY Google Ultra (Recomendado) — 100% no AGY, Zero Claude externo",
                  "desc": "Distribui entre os modelos do seu Google Ultra: Claude Sonnet 4.6 planeja e escreve, Gemini 4 Carbon lê referências e revisa, Gemini 3.8 Flash pesquisa na web e faz a descrição. Seu Claude CLI externo fica 100% poupado de reserva.",
                  "roles": {"plan": "agy-cli:sonnet", "draft": "agy-cli:sonnet", "qa": "agy-cli:carbon", "desc": "agy-cli:flash", "blueprint": "agy-cli:carbon", "research": "agy-cli:flash"}},
    "agy_escala": {"label": "AGY Google Ultra + DeepSeek — Escala Extrema (dezenas de roteiros/dia)",
                   "desc": "AGY Ultra faz referências (Gemini 4), pesquisa web (Flash), plano (Sonnet 4.6) e revisão (Gemini 4); DeepSeek escreve os capítulos em paralelo. Zero Claude externo.",
                   "roles": {"plan": "agy-cli:sonnet", "draft": "deepseek:deepseek-chat", "qa": "agy-cli:carbon", "desc": "agy-cli:flash", "blueprint": "agy-cli:carbon", "research": "agy-cli:flash"}},
    "claude_tudo": {"label": "Qualidade máxima — Claude CLI em tudo",
                    "desc": "Gasta mais da assinatura Claude CLI externa. Bom só para comparar.",
                    "roles": {"plan": "claude-cli:sonnet", "draft": "claude-cli:sonnet", "qa": "claude-cli:haiku", "desc": "claude-cli:haiku", "blueprint": "claude-cli:sonnet", "research": "claude-cli:sonnet"}},
    "equilibrado": {"label": "Equilibrado (antigo) — ChatGPT pesquisa, Claude planeja e revisa, DeepSeek escreve",
                    "desc": "Usa Claude CLI no plano e na revisão.",
                    "roles": {"plan": "claude-cli:sonnet", "draft": "deepseek:deepseek-chat", "qa": "claude-cli:haiku", "desc": "deepseek:deepseek-chat", "blueprint": "claude-cli:sonnet", "research": "codex-cli:default"}},
    "economia": {"label": "Economia de Claude (antigo) — Claude CLI só no plano",
                 "desc": "Por roteiro o Claude CLI faz o plano; escrita e revisão no DeepSeek, pesquisa no ChatGPT.",
                 "roles": {"plan": "claude-cli:sonnet", "draft": "deepseek:deepseek-chat", "qa": "deepseek:deepseek-chat", "desc": "deepseek:deepseek-chat", "blueprint": "claude-cli:sonnet", "research": "codex-cli:default"}},
    "turbo": {"label": "Velocidade máxima — ChatGPT + DeepSeek",
              "desc": "Plano e pesquisa no ChatGPT, escrita e revisão no DeepSeek, referências no AGY Ultra.",
              "roles": {"plan": "codex-cli:default", "draft": "deepseek:deepseek-chat", "qa": "deepseek:deepseek-chat", "desc": "deepseek:deepseek-chat", "blueprint": "agy-cli:carbon", "research": "codex-cli:default"}},
}


def cli_status():
    out = {}
    agy_exe = _AGY_BIN()
    if not (shutil.which(agy_exe) or os.path.exists(agy_exe)):
        out["agy"] = {"ok": False, "msg": "programa agy não instalado"}
    else:
        try:
            r = subprocess.run([shutil.which(agy_exe) or agy_exe, "models"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=25)
            txt = (r.stdout + r.stderr).strip()
            ok = r.returncode == 0 and "sign in" not in txt.lower()
            out["agy"] = {"ok": ok, "msg": "conectado (Claude Sonnet 4.6 · Gemini 4 Carbon · Flash)" if ok else "sem login (rode no Terminal: agy)"}
        except Exception as ex:
            out["agy"] = {"ok": False, "msg": str(ex)[:100]}
    for name, cmd in (("claude", ["claude", "auth", "status"]), ("codex", ["codex", "login", "status"])):
        if not shutil.which(cmd[0]):
            out[name] = {"ok": False, "msg": "programa não instalado"}
            continue
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
            txt = (r.stdout + r.stderr).strip()
            ok = r.returncode == 0 and ('loggedIn": true' in txt or "Logged in" in txt)
            out[name] = {"ok": ok, "msg": "conectado" if ok else "não está logado (rode no Terminal: %s login)" % cmd[0]}
        except Exception as ex:
            out[name] = {"ok": False, "msg": str(ex)[:100]}
    return out



def transcricao_youtube(url, log=None):
    """Baixa a legenda (a original, falada) de um video do YouTube com o yt-dlp e devolve (titulo, texto corrido)."""
    exe = shutil.which("yt-dlp")
    if not exe:
        raise RuntimeError("o yt-dlp não está instalado (precisa dele para ler o vídeo original)")
    url = str(url).strip()
    if not re.match(r"^https?://(www\.|m\.)?(youtube\.com|youtu\.be)/", url):
        raise RuntimeError("o link precisa ser de um vídeo do YouTube")
    with tempfile.TemporaryDirectory() as td:
        r = subprocess.run([exe, "--skip-download", "--no-warnings", "--no-playlist", "--dump-json", url], capture_output=True, text=True, timeout=90)
        if r.returncode != 0 or not r.stdout.strip():
            raise RuntimeError("não consegui abrir o vídeo: " + (r.stderr.strip().splitlines() or ["erro"])[-1][:140])
        info = json.loads(r.stdout.strip().splitlines()[-1])
        manual, auto = info.get("subtitles") or {}, info.get("automatic_captions") or {}
        lang0 = (info.get("language") or "").split("-")[0]
        cand = [k for k in auto if k.endswith("-orig")] if not manual else []
        pick = (list(manual)[:1] if manual else []) or cand[:1] or ([lang0] if lang0 in auto else []) or (["en"] if "en" in auto else [])
        if not pick:
            raise RuntimeError("esse vídeo não tem legenda para eu ler")
        subprocess.run([exe, "--skip-download", "--no-warnings", "--no-playlist", "--write-subs", "--write-auto-subs", "--sub-langs", pick[0],
                        "--sub-format", "vtt", "-o", os.path.join(td, "v.%(ext)s"), url], capture_output=True, text=True, timeout=120)
        arqs = [f for f in os.listdir(td) if f.endswith(".vtt")]
        if not arqs:
            raise RuntimeError("não consegui baixar a legenda desse vídeo")
        linhas, ant = [], ""
        for ln in open(os.path.join(td, arqs[0]), encoding="utf-8", errors="ignore").read().splitlines():
            ln = re.sub(r"<[^>]+>", "", ln).strip()
            if not ln or ln.startswith(("WEBVTT", "Kind:", "Language:", "NOTE")) or "-->" in ln or ln.isdigit():
                continue
            if ln != ant:
                linhas.append(ln)
            ant = ln
        texto = re.sub(r"\s+", " ", " ".join(linhas)).strip()
    if len(texto.split()) < 200:
        raise RuntimeError("a legenda desse vídeo veio curta demais")
    if log:
        log(f"original lido: {len(texto.split())} palavras (legenda {pick[0]})")
    return info.get("title") or "", texto


FIDELIDADE = """MODO FIDELIDADE NARRATIVA (prioridade MAXIMA, vale mais que qualquer outra regra de estilo abaixo):
Voce recebe o roteiro de REFERENCIA de um video que explodiu em views. Isso NAO e uma traducao e NAO e para copiar frases: e para entender POR QUE ele funcionou e levar essa mesma FORMULA para outro idioma e outro publico, escrevendo como um narrador NATIVO desse publico escreveria.
O que se PRESERVA (a arquitetura que gerou as views):
- a sequencia de cenas, revelacoes e viradas, na mesma ordem e com o mesmo peso no tempo;
- o MECANISMO do hook (o que prende nos primeiros segundos), dos ganchos abertos e dos payoffs, nos mesmos pontos;
- o ritmo (onde acelera, onde respira), o tipo de tensao, a progressao de ideias, o tom e a relacao com o espectador;
- os fatos, numeros e o raciocinio que sustentam cada etapa.
- o CONFLITO CENTRAL do roteiro de referencia (o motor dramatico que move a historia);
- a TESE e a PERSPECTIVA NARRATIVA (o ponto de vista, o angulo de ataque: critica, investigacao, denuncia, decadencia, revelacao, etc.);
- a mesma NATUREZA DE ABORDAGEM (se a referencia e uma denuncia, o novo roteiro NAO vira uma historia de inovacao ou sucesso; se e sobre decadencia, nao vira superacao — a FUNCAO DRAMATICA dos acontecimentos se preserva);
- a PROGRESSAO DRAMATICA e a ESCALADA EMOCIONAL (como a tensao sobe, onde estao os picos, como o espectador e levado do incio ao fim);
- a PROMESSA criada pelo TITULO e THUMBNAIL (a expectativa que o video cria e COMO ela e cumprida, traida ou superada);
- a LOGICA DOS ACONTECIMENTOS que conduz ao CLIMAX e a CONCLUSAO (a cadeia causal, as revelacoes encadeadas, o payoff final).
O que se ADAPTA (porque o publico e outro):
- as palavras, as frases, as expressoes e o humor: nada pode soar traduzido nem seguir a sintaxe do original frase por frase;
- exemplos, comparacoes, unidades, moeda, lugares e referencias culturais: troque por EQUIVALENTES que o publico-alvo reconhece na hora e que cumpram a MESMA funcao narrativa naquele ponto;
- a forma de abrir e fechar cada trecho, se o publico responde melhor a outro jeito, sem mudar a funcao do trecho.
Regra fundamental: preservar a FUNCAO NARRATIVA dos acontecimentos, nao copiar os acontecimentos em si.
O sistema deve encontrar fatos, situacoes e evidencias proprios do novo assunto que cumpram funcoes dramaticas equivalentes as da referencia.
NAO transforme, por exemplo, uma historia de denuncia e insatisfacao dos consumidores em uma historia de inovacao, sucesso ou reconhecimento empresarial apenas porque encontrou mais informacoes sobre esses temas.
NAO invente fatos ou force equivalencias. Quando nao houver evidencias suficientes para sustentar o conflito original, SINALIZE A LIMITACAO em vez de substituir silenciosamente a narrativa.
O resultado deve manter a mesma engenharia dramatica e a experiencia narrativa da referencia, mas com acontecimentos, informacoes, exemplos e redacao completamente originais.
Nao pule etapas, nao antecipe revelacoes, nao junte cenas nem acrescente cenas novas que mudem a estrutura.
"""


def divide_original(texto, n):
    pal = texto.split()
    tam = max(1, len(pal) // n)
    return [" ".join(pal[i * tam: (i + 1) * tam if i < n - 1 else len(pal)]) for i in range(n)]


def generate(job, cfg):
    cfg = dict(cfg)
    cfg["_usage"] = {}
    log, stage = job["log"], job["stage"]
    p, title = job["profile"], job["title"]
    total = int(job.get("words") or p.get("target_words") or 6000)
    cw = int(p.get("chapter_words") or 1400)
    n = max(2, round(total / cw))
    per = round(total / n)
    bps = job.get("blueprints") or []
    venda = job.get("venda") if venda_ok(job.get("venda")) else None          # padrao: SEM venda
    ctx = profile_block(p, bps, venda) + "\n\n" + blueprint_block(bps, bool(venda))
    extra = job.get("extra") or ""
    t0 = time.time()
    original, orig_chunks = "", []
    if job.get("fidelidade") and (job.get("base_texto") or job.get("original_url")):
        if job.get("base_texto"):
            original = re.sub(r"\s+", " ", str(job["base_texto"])).strip()
            log(f"referência-base: {len(original.split())} palavras")
        else:
            stage("lendo o vídeo original")
            _tit0, original = transcricao_youtube(job["original_url"], log)
        if not job.get("words"):
            total = max(total, len(original.split()))          # fiel: mesmo tamanho do original, a menos que voce escolha a duracao
            n = max(2, round(total / cw))
            per = round(total / n)
        orig_chunks = divide_original(original, n)
    fid = bool(job.get("fidelidade"))
    if fid:
        ctx = FIDELIDADE + "\n" + ctx

    # 0) PESQUISA em paralelo (so quando ligada)
    facts = []
    if job.get("research", True):
        stage("pesquisa")
        # 3 ângulos essenciais - paralelos, rápidos
        angles = [
            "CONTEXTO E CRONOLOGIA: datas exatas, sequência de eventos, local, contexto politico/economico/social.",
            "PERSONAGENS E NÚMEROS: personagens centrais (nomes, papéis, decisões), cifras, quantidades, valores exatos.",
            "CONTROVÉRSIAS E DETALHES: versões conflitantes, erros comuns, o que especialistas contestam, detalhes sensoriais documentados.",
        ]

        def research(a):
            return call("research", "Pesquisador rigoroso. Use busca na web. Nunca invente: se não achar, não liste.",
                        f"""TEMA: {title}
{('NOTAS: ' + extra) if extra else ''}
Público: {p.get('language','')} / {p.get('audience','')}

ÂNGULO: {a}

Regra: máx 3 buscas, 2 melhores páginas. 8 a 10 fatos, UM JSON POR LINHA:
{{"claim": "fato com números/datas", "url": "http...", "publication": "BBC/Reuters/Arquivo...", "excerpt": "trecho da fonte (50-200 chars)", "source_type": "primaria|institucional|academica|jornalismo|testemunhal|secundaria", "date": "YYYY-MM-DD", "confidence": "alta|media|baixa"}}

Regras: NÃO invente. Confiança 'alta' SÓ com URL+excerpt>50+fonte primária/institucional/testemunhal. Divergências = 2 linhas. Priorize primárias/institucionais/testemunhais e veículos sérios (BBC, Reuters, AP, AFP, Arquivos Nacionais). Sem intro/conclusão. 1 LINHA = 1 JSON = 1 FATO.""", cfg, "research", log)

        parts = []
        with ThreadPoolExecutor(max_workers=len(angles)) as ex:
            futs = {ex.submit(research, a): a for a in angles}
            for f in as_completed(futs):
                try:
                    parts.append(f.result())
                except Exception as e:
                    log(f"pesquisa ângulo falhou: {str(e)[:120]}")
        facts = parse_facts(parts)
        # Dedup simples + numeração F1, F2...
        facts = dedup_and_number_facts(facts)

        log(f"pesquisa pronta: {len(facts)} fatos ({int(time.time()-t0)}s)")
    facts_by_id = {f["id"]: f for f in facts}
    # facts_all enriquecido para o plano: inclui status, URL, excerpt
    facts_all = "\n".join(
        f"[{f['id']}] {f.get('claim', f.get('text', ''))} | STATUS: {f.get('status', 'NAO_COMPROVADO')} | FONTE: {f.get('publication', '')} | URL: {f.get('url', '')} | EXCERTO: {f.get('excerpt', '')[:120]}"
        for f in facts
    )

    # 1) PLANO
    stage("plano")
    facts_in_plan = (f"\nFICHA DE PESQUISA NUMERADA (fatos verificados na web; confianca 'baixa' so com ressalva; onde as fontes divergem, use a divergencia como tensao):\n{facts_all}\n" if facts else "")
    plan_prompt = f"""{ctx}
{facts_in_plan}
TITULO DO VIDEO: {title}
{('NOTAS DO PRODUTOR: ' + extra) if extra else ''}
DURACAO ALVO: ~{total} palavras narradas.
{('ROTEIRO DE REFERENCIA (o video que viralizou; base da FORMULA, nao para traduzir):' + chr(10) + original + chr(10) + 'Antes dos capitulos, preencha "winning_formula": 6 a 10 itens curtos dizendo O QUE faz esse roteiro funcionar (mecanismo do hook, como a tensao sobe, onde estao as viradas, que expectativa e criada e quebrada, o tom, o ritmo). No plano, o capitulo k cobre o k-esimo bloco de ~' + str(per) + ' palavras da referencia, na MESMA ordem; em "beats" liste as batidas reais daquele bloco (o que acontece, qual numero, qual virada) ja ADAPTADAS ao publico do canal; "adaptation_map" diz o que trocou e por que. Mesmo mecanismo de hook do original, com palavras e exemplos do publico-alvo.') if original else ''}

Crie o PLANO COMPLETO do roteiro com EXATAMENTE {n} capitulos (~{per} palavras cada). Pense como estrategista de retencao: a curva de tensao precisa subir, com payoffs que abrem novas perguntas. Se ha adaptacao de outra cultura, crie o mapa de adaptacao (original -> equivalente na cultura-alvo).
{('VENDA ATIVADA: inclua no JSON o campo "ctas" com as chamadas de venda e em que capitulo entram. Posicao: ' + ('so no ultimo capitulo (tipo principal)' if venda.get('onde') == 'fim' else 'uma ponte no meio do video e a principal no ultimo capitulo') + f'; no maximo {int(venda.get("n_ctas") or 2)} chamadas no total, nenhuma nos 2 primeiros capitulos. Escolha capitulos em que a historia mostra um PROBLEMA, erro, perda ou dificuldade que sirva de gancho para a dor da oferta, e diga em "objetivo" qual e esse gancho.') if venda else ''}
{'Em cada capitulo, liste em "facts" os IDs (ex.: "F3") dos fatos da ficha que ele vai usar (5 a 12 por capitulo; o mesmo fato pode aparecer em mais de um se necessario). Cada capitulo so recebera os fatos que voce listar.' if facts else ''}

Responda SOMENTE com JSON:
{{"title_promise": "o que o titulo promete e o que sera entregue",
 "hook": {{"type": "...", "idea": "como abrir em 30s"}},
 "winning_formula": ["..."],
 "adaptation_map": [{{"original": "...", "adapted": "..."}}],
 {'"ctas": [{"chapter": 3, "tipo": "ponte|principal", "objetivo": "o que essa chamada faz"}],' if venda else ''}
 "chapters": [{{"n": 1, "title": "nome interno", "job": "funcao narrativa", "beats": ["batidas em ordem"], "facts": ["F1"], "open_loop": "pergunta aberta no capitulo",
   "payoff": "o que e entregue", "rehook_end": "gancho final p/ o proximo", "opens_with": "como abre (ponte do anterior)", "words": {per}}}]}}"""
    plan = call_json("plan", CRAFT, plan_prompt, cfg, "plan", log)
    chs = plan["chapters"]
    log(f"plano pronto: {len(chs)} capitulos ({int(time.time()-t0)}s)")
    cta_map = {}
    if venda:
        for c_ in plan.get("ctas") or []:
            try:
                n_ = int(c_.get("chapter"))
                if 1 <= n_ <= len(chs):
                    cta_map[n_] = {"tipo": "principal" if str(c_.get("tipo")) == "principal" else "ponte", "objetivo": str(c_.get("objetivo") or "")}
            except (TypeError, ValueError):
                pass
        if not any(v["tipo"] == "principal" for v in cta_map.values()) or len(chs) not in cta_map:
            cta_map[len(chs)] = {"tipo": "principal", "objetivo": "convidar para a oferta, dizer como acessar e fechar"}
        for k_ in [k for k in cta_map if k < 3 and k != len(chs)]:
            cta_map.pop(k_)
        if venda.get("onde") == "fim":
            cta_map = {k: v for k, v in cta_map.items() if k == len(chs)}
        elif len(cta_map) < 2 and len(chs) >= 4:
            cta_map.setdefault(max(3, len(chs) // 2), {"tipo": "ponte", "objetivo": "ponte suave para a oferta, ligada ao ponto da historia"})
        plan["ctas"] = [{"chapter": k, **v} for k, v in sorted(cta_map.items())]
    plan_compact = json.dumps({k: plan[k] for k in plan if k not in ("chapters", "ctas")}, ensure_ascii=False)
    outline = "\n".join(f"{c['n']}. {c.get('title','')} — {c.get('job','')} | gancho final: {c.get('rehook_end','')}" for c in chs)

    def chapter_facts(c):
        ids = [i for i in (c.get("facts") or []) if i in facts_by_id]
        sel = [facts_by_id[i] for i in ids] or facts[:12]
        lines = []
        for f in sel:
            base = f"[{f['id']}] {f.get('claim', f.get('text', ''))}"
            meta = []
            if f.get('status'): meta.append(f"STATUS: {f['status']}")
            if f.get('url'): meta.append(f"URL: {f['url']}")
            if f.get('publication'): meta.append(f"FONTE: {f['publication']}")
            if f.get('excerpt'): meta.append(f"EXCERTO: {f['excerpt'][:200]}")
            if f.get('confidence'): meta.append(f"CONFIANCA: {f['confidence']}")
            if f.get('confidence_reasoning'): meta.append(f"RAZAO: {f['confidence_reasoning'][:150]}")
            if f.get('contradictions'): meta.append(f"CONTRADICAO: {json.dumps(f['contradictions'], ensure_ascii=False)[:200]}")
            if meta:
                base += " | " + " | ".join(meta)
            lines.append(base)
        return "\n".join(lines)

    def facts_block(c):
        if not facts:
            return ""
        return ("\nFATOS PESQUISADOS PARA ESTE CAPITULO — USE ESTES DADOS COM EVIDÊNCIA:\n"
                "• NÃO afirme números, datas, nomes que não estejam aqui ou sem certeza absoluta.\n"
                "• Status CONTROVERSO: contextualize a divergência relevante; NÃO é obrigatório narrar todas as versões — contextualize o que for relevante para a narrativa e omita detalhes secundários. Não transforme versão controversa em fato definitivo.\n"
                "• Status NAO_COMPROVADO / FONTE_NAO_VERIFICADA = NÃO use como fato afirmativo; use 'segundo...' ou omita.\n"
                "• Status CONFIRMADO/BEM_FUNDAMENTADO: pode afirmar; cite a publicação quando fortalecer a narrativa (não precisa citar em toda frase).\n"
                "• RASTREABILIDADE INTERNA vs ATRIBUIÇÃO NARRATIVA: cada afirmação factual deve ter correspondência com evidência (rastreabilidade interna), mas a atribuição narrativa ('segundo X', 'documento Y mostra') é opcional e a critério do ritmo narrativo.\n" + chapter_facts(c) + "\n")

    def cta_instr(n_):
        if not venda or n_ not in cta_map:
            return ""
        t_ = cta_map[n_]
        return (f"CTA DE VENDA NESTE CAPITULO ({t_['tipo']}; objetivo: {t_['objetivo']}): escreva UM trecho de "
                f"{'170-260' if t_['tipo'] == 'principal' else '130-200'} palavras, encaixado LOGO DEPOIS da passagem deste capitulo que mostra um problema ou dificuldade (se preciso, crie essa passagem ligada ao tema), "
                "seguindo a LINHA DE COPY DA VENDA e usando SOMENTE as informacoes da OFERTA; depois dele, volte para a historia. "
                "Envolva exatamente esse trecho com os marcadores ⟦CTA⟧ e ⟦/CTA⟧ (eles serao removidos da narracao).")

    def orig_block(idx):
        if not orig_chunks:
            return ""
        pal = original.split()
        ini = sum(len(x.split()) for x in orig_chunks[:idx])
        antes = " ".join(pal[max(0, ini - 40):ini])
        depois = " ".join(pal[ini + len(orig_chunks[idx].split()): ini + len(orig_chunks[idx].split()) + 40])
        return (f"TRECHO DA REFERENCIA QUE ESTE CAPITULO RECONTA PARA OUTRO PUBLICO (mesma ordem e mesmas batidas; NAO traduza nem siga as frases dele: escreva do zero, nativo, com exemplos do publico-alvo):\n{orig_chunks[idx]}\n"
                f"(so para contexto, NAO reconte: logo antes o original diz «{antes}»; logo depois diz «{depois}». O trecho pode comecar ou terminar no meio de uma frase: "
                "comece e termine no ponto mais natural, sem repetir o que o capitulo vizinho cobre e sem deixar nada de fora.)\n")

    def chapter_prompt(c, idx, extra_fix=""):
        prev_c = chs[idx - 1] if idx > 0 else None
        next_c = chs[idx + 1] if idx < len(chs) - 1 else None
        first, last = idx == 0, idx == len(chs) - 1
        return f"""{ctx}
{facts_block(c)}
TITULO: {title}
PLANO GERAL: {plan_compact}
ROTEIRO COMPLETO (resumo dos capitulos):
{outline}

VOCE ESCREVE SOMENTE O CAPITULO {c['n']} de {len(chs)}: "{c.get('title','')}"
Funcao: {c.get('job','')}
Batidas (em ordem): {json.dumps(c.get('beats',[]), ensure_ascii=False)}
Pergunta em aberto: {c.get('open_loop','')}
Payoff: {c.get('payoff','')}
Termina com gancho: {c.get('rehook_end','')}
Abertura/ponte: {c.get('opens_with','')}
{orig_block(idx)}
{('Capitulo anterior termina com: ' + prev_c.get('rehook_end','')) if prev_c else ''}
{('Proximo capitulo abre com: ' + next_c.get('opens_with','')) if next_c else ''}
{'ESTE E O CAPITULO DE ABERTURA: aplique a regra de HOOK com maxima forca; nada de saudacao.' if first else 'Continue direto da ponte, sem recapitular nem cumprimentar.'}
{'ESTE E O ULTIMO CAPITULO: entregue o payoff final, uma conclusao com peso emocional e o CTA conforme as regras do canal. Nao resuma o video.' if last else 'Nao conclua o video; termine no gancho indicado.'}
{cta_instr(c['n'])}
{extra_fix}
TAMANHO: {c.get('words', per)} palavras (±15%). DENSIDADE DE INFORMAÇÃO > CONTAGEM DE PALAVRAS.
PROIBIDO: repetir informações já ditas, recapitular o óbvio, encher linguiça para atingir contagem.
Cada frase deve avançar a narrativa ou trazer fato novo. Escreva apenas a narracao."""

    use_qa = job.get("qa", True)

    def cycle(i):
        """Escreve -> revisa -> corrige (so se grave) tudo no mesmo trabalhador: sem esperar os outros capitulos."""
        c = chs[i]
        t = call("draft", CRAFT, chapter_prompt(c, i), cfg, "draft", log)
        log(f"capitulo {i+1}/{len(chs)} escrito ({len(t.split())} palavras)")
        if not use_qa:
            return i, t
        issues = local_issues(t, p.get("banned"))
        tw = int(c.get("words", per))
        wc = len(t.split())
        if wc < 0.75 * tw:
            issues.append(f"curto demais: {wc} palavras, alvo {tw} (±15%); expanda com NOVOS fatos/cenas, não repetição")
        elif wc > 1.2 * tw:
            issues.append(f"longo demais: {wc} palavras, alvo {tw} (±15%); corte redundâncias e foque na densidade informativa")
        # Verifica redundância simples (frases repetidas)
        sentences = [s.strip() for s in re.split(r"[.!?]+", t) if len(s.strip()) > 20]
        if len(sentences) > 3:
            seen = set()
            duplicates = 0
            for s in sentences:
                key = " ".join(s.split()[:8]).lower()
                if key in seen:
                    duplicates += 1
                seen.add(key)
            if duplicates > len(sentences) * 0.15:
                issues.append(f"redundância detectada: {duplicates} frases com início idêntico; varie a estrutura e evite repetir ideias")
        try:
            q = call_json("qa", "Voce e editor de retencao de YouTube, rigoroso e objetivo. TAREFA EXTRA: AUDITORIA FATUAL + ANTI-REDUNDÂNCIA.",
                          f"""Avalie este capitulo (idioma: {p.get('language','')}) contra o plano. Aponte SO problemas reais, classificando a gravidade:
"alta" = quebra a retencao ou a verdade (hook/rehook ausente, tensao despenca, trecho que soa traduzido/nao nativo, FATO SEM EVIDENCIA OU CONTRARIO A PESQUISA, REDUNDÂNCIA EXCESSIVA, ENCHIMENTO DE LINGUIÇA, nao cumpre payoff ou gancho)
"media"/"baixa" = ajustes de gosto (nao serao corrigidos)

=== AUDITORIA FATUAL + QUALIDADE NARRATIVA ===
Para CADA afirmação factual no texto (números, datas, nomes, cifras, responsabilidades, causalidades):
1. Identifique o fato correspondente na pesquisa (F1, F2...).
2. Verifique: o texto respeita o status do fato? Há correspondência interna (rastreabilidade) entre afirmação e evidência?
   - Status CONFIRMADO/BEM_FUNDAMENTADO: pode afirmar; a atribuição narrativa ('segundo X', 'documento Y') é OPCIONAL — use quando fortalecer a narrativa, não em toda frase.
   - Status CONTROVERSO: contextualize a divergência RELEVANTE; NÃO é obrigatório narrar todas as versões — contextualize o que importa para a narrativa, omita detalhes secundários, NÃO transforme versão controversa em fato definitivo.
   - Status NAO_COMPROVADO/FONTE_NAO_VERIFICADA: NÃO afirme como fato; use 'segundo X' ou omita.
   - Status FONTE_NAO_VERIFICADA: trata-se como NAO_COMPROVADA para fins de afirmação.
3. Se o texto afirma número/data/nome NÃO presente na pesquisa → PROBLEMA ALTA.
4. Se o texto contradiz excerto/URL da pesquisa → PROBLEMA ALTA.
5. Alegações sensíveis (crime, tortura, responsabilidade, morte, deportação) exigem status CONFIRMADO/BEM_FUNDAMENTADO com URL + excerto verificado.
6. RASTREABILIDADE INTERNA vs ATRIBUIÇÃO NARRATIVA: cada afirmação factual deve ter correspondência com evidência na pesquisa (rastreabilidade interna), mas a atribuição narrativa ('segundo X', 'documento Y mostra') é OPCIONAL e a critério do ritmo narrativo — NÃO cite a publicação em toda frase.

=== ANTI-REDUNDÂNCIA (OBRIGATÓRIO) ===
- PROBLEMA ALTA se: repete a mesma informação 2+ vezes no mesmo capítulo
- PROBLEMA ALTA se: recapitula o que já foi dito no capítulo anterior sem necessidade narrativa
- PROBLEMA ALTA se: usa frases de enchimento ("é importante notar que", "vale ressaltar que", "como vimos anteriormente") para encher linguiça
- PROBLEMA ALTA se: repete o mesmo fato com palavras diferentes só para atingir contagem de palavras
- EXIGIDO: cada frase deve trazer NOVA informação, avançar a narrativa ou aprofundar o fato anterior
- DENSIDADE > CONTAGEM: preferir 800 palavras densas a 1200 com repetição

Capitulo {c['n']}/{len(chs)} — funcao: {c.get('job','')}; gancho final previsto: {c.get('rehook_end','')}
{('FIDELIDADE NARRATIVA: compare com o trecho de referencia abaixo. E problema "alta" se: (1) omitir, reordenar ou resumir uma batida/virada/numero da referencia; (2) acrescentar cena que muda a estrutura; (3) antecipar uma revelacao; (4) o texto soar como traducao/copia frase a frase em vez de narracao nativa adaptada ao publico; (5) NAO preservar a FUNCAO NARRATIVA do beat correspondente (ex.: se a referencia tem beat de "revelacao que quebra expectativa", o novo deve ter beat com mesma funcao dramatica usando fatos do novo assunto); (6) mudar o CONFLITO CENTRAL, a TESE/PERSPECTIVA, a NATUREZA DA ABORDAGEM (denuncia->inovacao, decadencia->superacao), a PROGRESSAO EMOCIONAL, a PROMESSA DO TITULO ou a LOGICA DO CLIMAX da referencia. ' + chr(10) + 'ORIGINAL:' + chr(10) + orig_chunks[i]) if orig_chunks else ''}
{facts_block(c)}
TEXTO:
{t}

Responda SOMENTE JSON: {{"ok": true/false, "issues": [{{"sev": "alta|media|baixa", "text": "problema concreto e como corrigir"}}]}}""", cfg, "qa", log)
            issues += [x.get("text", "") for x in q.get("issues", []) if isinstance(x, dict) and x.get("sev") == "alta"]
        except Exception as e:
            log(f"qa do capitulo {i+1} falhou: {str(e)[:100]}")
        if issues:
            log(f"capitulo {i+1}: corrigindo {len(issues)} problema(s) grave(s)")
            fx = "ESTE CAPITULO JA FOI ESCRITO E TEVE PROBLEMAS GRAVES. Reescreva-o INTEIRO corrigindo:\n- " + "\n- ".join(issues) + "\n\nVERSAO ATUAL:\n" + t
            try:
                t2 = call("draft", CRAFT, chapter_prompt(c, i, fx), cfg, "draft", log)
                if len(t2.split()) > 0.6 * len(t.split()):
                    t = t2
            except Exception as e:
                log(f"correcao do capitulo {i+1} falhou: {str(e)[:100]}")
        return i, t

    def desc():
        sources = []
        for f in facts:
            pub = f.get("publication") or f.get("source")
            if pub and pub not in sources:
                sources.append(pub)
        # Fontes só como títulos limpos (sem URLs) pro YouTube
        sources_clean = []
        for s in sources[:40]:
            clean = re.sub(r'\s*[-\(]\s*https?://[^\s)]+[\)]?\s*', '', s)
            clean = clean.strip()
            if clean and clean not in sources_clean:
                sources_clean.append(clean)
        pr = f"""{profile_block(p, [], venda)}
TITULO: {title}
PLANO: {plan_compact}
{p.get('description_template','')}
Escreva a descricao do video no idioma do canal: 2-3 linhas de gancho direto, sem marcacao de capitulos nem timestamps.
{'Na secao FONTES use SOMENTE estes titulos (sem URLs, sem links):' + chr(10) + chr(10).join('- ' + s for s in sources_clean) if sources_clean else 'Sem pesquisa web: liste fontes provaveis como titulos limpos (sem URLs), marque [verificar] ao lado de qualquer fonte de que nao tenha certeza.'}
NAO inclua links, URLs, marcadores de tempo, numeros de capitulo ou timestamps na descricao."""
        return call("desc", "Voce e especialista em descricoes de YouTube (sem links, sem timestamps).", pr, cfg, "draft", log)

    # 2) CAPITULOS + REVISAO em paralelo (pipeline por capitulo) e descricao junto
    stage("escrita e revisao" if use_qa else "escrita")
    results = {}
    with ThreadPoolExecutor(max_workers=len(chs) + 1) as ex:
        fd = ex.submit(desc)
        futs = {ex.submit(cycle, i): i for i in range(len(chs))}
        for f in as_completed(futs):
            try:
                i, t = f.result()
                results[i] = t
            except Exception as e:
                log(f"capitulo {futs[f]+1} falhou: {str(e)[:120]}")
        try:
            description = fd.result()
        except Exception as e:
            description = f"(falha ao gerar descricao: {e})"
    for i in range(len(chs)):
        if i not in results:
            log(f"capitulo {i+1} falhou, tentando de novo")
            results[i] = call("draft", CRAFT, chapter_prompt(chs[i], i), cfg, "draft", log)

    # 3) MONTAGEM
    stage("montagem")
    ctas, antes, total_w = [], 0, sum(len(results[i].split()) for i in range(len(chs))) or 1
    for i in range(len(chs)):
        txt = results[i]
        for m_ in re.finditer(r"⟦CTA⟧(.*?)⟦/CTA⟧", txt, re.S):
            pos = antes + len(txt[:m_.start()].split())
            ctas.append({"cap": i + 1, "tipo": (cta_map.get(i + 1) or {}).get("tipo", "?"), "pos": round(100 * pos / total_w), "texto": m_.group(1).strip()})
        results[i] = re.sub(r"\s*⟦/?CTA⟧\s*", " ", txt).replace("  ", " ").strip() if "⟦" in txt else txt
        antes += len(results[i].split())
    script = "\n\n".join(results[i].strip() for i in range(len(chs)))
    out = os.path.join(DIRS["output"], time.strftime("%Y%m%d-%H%M%S") + "-" + slug(title))
    os.makedirs(out, exist_ok=True)
    open(os.path.join(out, "roteiro.txt"), "w", encoding="utf-8").write(script)
    open(os.path.join(out, "descricao.md"), "w", encoding="utf-8").write(_so_texto(description))
    json.dump(plan, open(os.path.join(out, "plano.json"), "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    if facts:
        open(os.path.join(out, "pesquisa.md"), "w", encoding="utf-8").write(facts_all)
    with open(os.path.join(out, "capitulos.md"), "w", encoding="utf-8") as f:
        for i, c in enumerate(chs):
            f.write(f"## {c['n']}. {c.get('title','')}  ({len(results[i].split())} palavras)\n\n{results[i]}\n\n")
    if venda:
        with open(os.path.join(out, "ctas.md"), "w", encoding="utf-8") as f:
            f.write(f"# CTAs de venda — {venda.get('produto','')}\n\nJá estão dentro do roteiro (roteiro.txt), nos pontos abaixo.\n\n")
            if not ctas:
                f.write("(nenhuma CTA foi marcada pela IA: confira o capítulo final.)\n")
            for n_, c_ in enumerate(ctas, 1):
                f.write(f"## CTA {n_} — {c_['tipo']} · capítulo {c_['cap']} · ~{c_['pos']}% do vídeo\n\n{c_['texto']}\n\n")
    words = len(script.split())
    log(f"PRONTO: {words} palavras em {int(time.time()-t0)}s")
    return {"dir": out, "words": words, "seconds": int(time.time() - t0), "usage": cfg["_usage"],
            "venda": bool(venda), "files": ["roteiro.txt", "descricao.md", "capitulos.md", "plano.json"] + (["pesquisa.md"] if facts else []) + (["ctas.md"] if venda else [])}


# ── ADAPTACAO CULTURAL de um roteiro pronto para outro idioma/publico (barata: 1 chamada esperta curta + DeepSeek + correcoes pontuais) ──
def adapta(job, cfg):
    """1) IA esperta (role 'plan') le o roteiro uma vez e devolve a DIRECAO (trocas culturais, tom, glossario, titulo).
    2) IA barata (role 'draft') escreve cada bloco ja no idioma e publico novos, seguindo a direcao.
    3) IA esperta revisa so o texto novo e devolve CORRECOES PONTUAIS (achar/trocar), aplicadas aqui: nada e reescrito por inteiro."""
    cfg = dict(cfg)
    cfg["_usage"] = {}
    log, stage = job["log"], job["stage"]
    p = job["profile"]
    src, src_title = job["src_text"], job["src_title"]
    lang = p.get("language") or "o idioma de destino"
    pub = p.get("audience") or p.get("target_culture") or f"publico nativo de {lang}"
    guia = (p.get("culture_guide") or "")[:1800]
    t0 = time.time()
    alvo = f"IDIOMA DE DESTINO: {lang}\nPUBLICO DE DESTINO: {pub}" + (f"\nGUIA CULTURAL DO PUBLICO:\n{guia}" if guia else "") + \
        (f"\nOBSERVACOES DO DONO: {p['instructions']}" if p.get("instructions") else "") + (f"\nPROIBIDO: {p['banned']}" if p.get("banned") else "")

    stage("direção da adaptação")
    brief = call_json("plan", "Voce e um editor de roteiros de YouTube e especialista em adaptacao cultural entre publicos.",
                      f"""{alvo}

Abaixo esta um roteiro que JA funciona (idioma de origem: {job.get('src_lang') or 'detecte'}). Ele sera levado para outro publico. NAO e traducao literal: o publico de destino deve sentir que foi feito para ele.
Leia o roteiro e devolva a DIRECAO DA ADAPTACAO, curta e objetiva (e ela que guiara um tradutor barato, que so ve um bloco por vez). SOMENTE JSON:
{{"titulo": "titulo do video adaptado, no idioma de destino, forte e natural (nao traduzido ao pe da letra), mantendo a mesma promessa",
 "tom": "como esse publico fala e confia: formalidade, tratamento (tu/voce/Sie...), humor, ritmo, o que soa artificial",
 "trocas": [{{"original": "exemplo/unidade/comparacao/lugar/referencia/expressao do original", "adaptado": "equivalente que o publico de destino reconhece e que cumpre a MESMA funcao", "porque": "curto"}}],
 "manter": ["nomes proprios, numeros e fatos que ficam exatamente como estao"],
 "glossario": [{{"origem": "termo", "destino": "termo preciso"}}],
 "evitar": ["o que no original soaria estranho, ofensivo ou sem sentido para esse publico"],
 "estrutura": "em 1 frase: a estrutura narrativa (hook, viradas, payoffs) que NAO pode mudar"}}
No maximo 40 trocas, so as que realmente importam. Unidades e moeda: converta para o padrao do publico quando o numero for citado de forma aproximada; mantenha exato quando for dado tecnico.

TITULO ORIGINAL: {src_title}
ROTEIRO:
{src}""", cfg, "plan", log)
    log(f"direção pronta: {len(brief.get('trocas') or [])} trocas culturais ({int(time.time()-t0)}s)")
    brief_txt = json.dumps({k: brief.get(k) for k in ("tom", "trocas", "manter", "glossario", "evitar", "estrutura")}, ensure_ascii=False)

    paras = [x.strip() for x in re.split(r"\n\s*\n", src) if x.strip()]
    blocos, atual, n = [], [], 0
    for x in paras:
        w = len(x.split())
        if atual and n + w > 450:
            blocos.append(atual)
            atual, n = [], 0
        atual.append(x)
        n += w
    if atual:
        blocos.append(atual)
    stage("tradução adaptada")

    def traduz(i):
        ant = blocos[i - 1][-1] if i else ""
        dep = blocos[i + 1][0] if i + 1 < len(blocos) else ""
        pr = f"""{alvo}

DIRECAO DA ADAPTACAO (obrigatoria):
{brief_txt}

Voce escreve o BLOCO {i+1} de {len(blocos)} de um roteiro NARRADO para YouTube. Reescreva-o no idioma de destino, para o publico de destino, soando como um narrador nativo (nao como traducao): mesma ordem de ideias, mesmas revelacoes e mesmo ritmo, mas com as trocas culturais e o tom da direcao. Mantenha os paragrafos. Nao acrescente nem corte ideias. Nao cumprimente nem recapitule.
{('(contexto, NAO traduza) paragrafo anterior: ' + ant) if ant else 'ESTE E O COMECO DO VIDEO.'}
{('(contexto, NAO traduza) proximo paragrafo: ' + dep) if dep else 'ESTE E O FIM DO VIDEO.'}

BLOCO A ADAPTAR:
{chr(10).join(blocos[i])}

Responda SOMENTE com o texto adaptado, sem comentarios."""
        t = call("draft", "Voce e um narrador e adaptador nativo, preciso e natural. Escreva apenas a narracao pedida.", pr, cfg, "draft", log)
        log(f"bloco {i+1}/{len(blocos)} adaptado")
        return i, t.strip()

    res = {}
    with ThreadPoolExecutor(max_workers=min(len(blocos), 6)) as ex:
        for f in as_completed([ex.submit(traduz, i) for i in range(len(blocos))]):
            i, t = f.result()
            res[i] = t
    texto = "\n\n".join(res[i] for i in range(len(blocos)))

    stage("curadoria")
    patches = []
    try:
        q = call_json("plan", "Voce e um revisor nativo de adaptacao cultural, rigoroso e economico.",
                      f"""{alvo}

DIRECAO DA ADAPTACAO usada:
{brief_txt}

Abaixo esta o roteiro JA adaptado. Procure SO problemas reais: trecho que soa traduzido ou nao nativo, referencia/unidade/exemplo que o publico de destino nao reconhece, tratamento ou tom errado, sobra de palavra do idioma de origem, erro de glossario, frase estranha ou sem sentido.
NAO reescreva o texto. Devolva CORRECOES PONTUAIS. SOMENTE JSON:
{{"correcoes": [{{"achar": "trecho EXATO copiado do texto (de 3 a 40 palavras)", "trocar": "como deve ficar", "porque": "curto"}}]}}
No maximo 30 correcoes; nenhuma se o texto estiver bom.

TEXTO ADAPTADO:
{texto}""", cfg, "plan", log)
        for c_ in q.get("correcoes") or []:
            if isinstance(c_, dict) and c_.get("achar") and c_.get("trocar") and texto.count(c_["achar"]) == 1:
                texto = texto.replace(c_["achar"], c_["trocar"], 1)
                patches.append(c_)
        log(f"curadoria: {len(patches)} correção(ões) aplicada(s) de {len(q.get('correcoes') or [])} sugerida(s)")
    except Exception as e:  # noqa: BLE001
        log(f"curadoria falhou (o texto adaptado segue sem ela): {str(e)[:120]}")

    ratio = len(texto.split()) / max(1, len(src.split()))
    if not 0.6 < ratio < 1.6:
        log(f"AVISO: o texto adaptado tem {len(texto.split())} palavras contra {len(src.split())} do original")

    descricao = ""
    if job.get("src_desc"):
        try:
            descricao = call("draft", "Voce e especialista em descricoes de YouTube.",
                             f"""{alvo}
Adapte (nao traduza literalmente) esta descricao de video para o idioma e publico de destino. Titulo do video adaptado: {brief.get('titulo') or src_title}.
Mantenha a estrutura (gancho, capitulos com marcacao de tempo, fontes); mantenha as fontes e URLs como estao; adapte o texto. Responda so com a descricao.

{job['src_desc']}""", cfg, "draft", log)
        except Exception as e:  # noqa: BLE001
            log(f"descrição não adaptada: {str(e)[:100]}")

    titulo = str(brief.get("titulo") or src_title).strip()
    out = os.path.join(DIRS["output"], time.strftime("%Y%m%d-%H%M%S") + "-" + slug(titulo))
    os.makedirs(out, exist_ok=True)
    open(os.path.join(out, "roteiro.txt"), "w", encoding="utf-8").write(texto)
    files = ["roteiro.txt"]
    if descricao:
        open(os.path.join(out, "descricao.md"), "w", encoding="utf-8").write(_so_texto(descricao))
        files.append("descricao.md")
    json.dump({"origem": src_title, "idioma": lang, "publico": pub, "direcao": brief, "correcoes": patches}, open(os.path.join(out, "adaptacao.json"), "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    files.append("adaptacao.json")
    log(f"PRONTO: {len(texto.split())} palavras em {int(time.time()-t0)}s")
    return {"dir": out, "words": len(texto.split()), "seconds": int(time.time() - t0), "usage": cfg["_usage"], "venda": False, "files": files, "title": titulo, "idioma": lang}



PRESETS = {
    "agy_ultra": {"label": "AGY Google Ultra (Recomendado) — 100% no AGY, Zero Claude externo",
                  "desc": "Distribui entre os modelos do seu Google Ultra: Claude Sonnet 4.6 planeja e escreve, Gemini 4 Carbon lê referências e revisa, Gemini 3.8 Flash pesquisa na web e faz a descrição. Seu Claude CLI externo fica 100% poupado de reserva.",
                  "roles": {"plan": "agy-cli:sonnet", "draft": "agy-cli:sonnet", "qa": "agy-cli:carbon", "desc": "agy-cli:flash", "blueprint": "agy-cli:carbon", "research": "agy-cli:flash"}},
    "agy_escala": {"label": "AGY Google Ultra + DeepSeek — Escala Extrema (dezenas de roteiros/dia)",
                   "desc": "AGY Ultra faz referências (Gemini 4), pesquisa web (Flash), plano (Sonnet 4.6) e revisão (Gemini 4); DeepSeek escreve os capítulos em paralelo. Zero Claude externo.",
                   "roles": {"plan": "agy-cli:sonnet", "draft": "deepseek:deepseek-chat", "qa": "agy-cli:carbon", "desc": "agy-cli:flash", "blueprint": "agy-cli:carbon", "research": "agy-cli:flash"}},
    "claude_tudo": {"label": "Qualidade máxima — Claude CLI em tudo",
                    "desc": "Gasta mais da assinatura Claude CLI externa. Bom só para comparar.",
                    "roles": {"plan": "claude-cli:sonnet", "draft": "claude-cli:sonnet", "qa": "claude-cli:haiku", "desc": "claude-cli:haiku", "blueprint": "claude-cli:sonnet", "research": "claude-cli:sonnet"}},
    "equilibrado": {"label": "Equilibrado (antigo) — ChatGPT pesquisa, Claude planeja e revisa, DeepSeek escreve",
                    "desc": "Usa Claude CLI no plano e na revisão.",
                    "roles": {"plan": "claude-cli:sonnet", "draft": "deepseek:deepseek-chat", "qa": "claude-cli:haiku", "desc": "deepseek:deepseek-chat", "blueprint": "claude-cli:sonnet", "research": "codex-cli:default"}},
    "economia": {"label": "Economia de Claude (antigo) — Claude CLI só no plano",
                 "desc": "Por roteiro o Claude CLI faz o plano; escrita e revisão no DeepSeek, pesquisa no ChatGPT.",
                 "roles": {"plan": "claude-cli:sonnet", "draft": "deepseek:deepseek-chat", "qa": "deepseek:deepseek-chat", "desc": "deepseek:deepseek-chat", "blueprint": "claude-cli:sonnet", "research": "codex-cli:default"}},
    "turbo": {"label": "Velocidade máxima — ChatGPT + DeepSeek",
              "desc": "Plano e pesquisa no ChatGPT, escrita e revisão no DeepSeek, referências no AGY Ultra.",
              "roles": {"plan": "codex-cli:default", "draft": "deepseek:deepseek-chat", "qa": "deepseek:deepseek-chat", "desc": "deepseek:deepseek-chat", "blueprint": "agy-cli:carbon", "research": "codex-cli:default"}},
}


def cli_status():
    out = {}
    agy_exe = _AGY_BIN()
    if not (shutil.which(agy_exe) or os.path.exists(agy_exe)):
        out["agy"] = {"ok": False, "msg": "programa agy não instalado"}
    else:
        try:
            r = subprocess.run([shutil.which(agy_exe) or agy_exe, "models"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=25)
            txt = (r.stdout + r.stderr).strip()
            ok = r.returncode == 0 and "sign in" not in txt.lower()
            out["agy"] = {"ok": ok, "msg": "conectado (Claude Sonnet 4.6 · Gemini 4 Carbon · Flash)" if ok else "sem login (rode no Terminal: agy)"}
        except Exception as ex:
            out["agy"] = {"ok": False, "msg": str(ex)[:100]}
    for name, cmd in (("claude", ["claude", "auth", "status"]), ("codex", ["codex", "login", "status"])):
        if not shutil.which(cmd[0]):
            out[name] = {"ok": False, "msg": "programa não instalado"}
            continue
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
            txt = (r.stdout + r.stderr).strip()
            ok = r.returncode == 0 and ('loggedIn": true' in txt or "Logged in" in txt)
            out[name] = {"ok": ok, "msg": "conectado" if ok else "não está logado (rode no Terminal: %s login)" % cmd[0]}
        except Exception as ex:
            out[name] = {"ok": False, "msg": str(ex)[:100]}
    return out



def transcricao_youtube(url, log=None):
    """Baixa a legenda (a original, falada) de um video do YouTube com o yt-dlp e devolve (titulo, texto corrido)."""
    exe = shutil.which("yt-dlp")
    if not exe:
        raise RuntimeError("o yt-dlp não está instalado (precisa dele para ler o vídeo original)")
    url = str(url).strip()
    if not re.match(r"^https?://(www\.|m\.)?(youtube\.com|youtu\.be)/", url):
        raise RuntimeError("o link precisa ser de um vídeo do YouTube")
    with tempfile.TemporaryDirectory() as td:
        r = subprocess.run([exe, "--skip-download", "--no-warnings", "--no-playlist", "--dump-json", url], capture_output=True, text=True, timeout=90)
        if r.returncode != 0 or not r.stdout.strip():
            raise RuntimeError("não consegui abrir o vídeo: " + (r.stderr.strip().splitlines() or ["erro"])[-1][:140])
        info = json.loads(r.stdout.strip().splitlines()[-1])
        manual, auto = info.get("subtitles") or {}, info.get("automatic_captions") or {}
        lang0 = (info.get("language") or "").split("-")[0]
        cand = [k for k in auto if k.endswith("-orig")] if not manual else []
        pick = (list(manual)[:1] if manual else []) or cand[:1] or ([lang0] if lang0 in auto else []) or (["en"] if "en" in auto else [])
        if not pick:
            raise RuntimeError("esse vídeo não tem legenda para eu ler")
        subprocess.run([exe, "--skip-download", "--no-warnings", "--no-playlist", "--write-subs", "--write-auto-subs", "--sub-langs", pick[0],
                        "--sub-format", "vtt", "-o", os.path.join(td, "v.%(ext)s"), url], capture_output=True, text=True, timeout=120)
        arqs = [f for f in os.listdir(td) if f.endswith(".vtt")]
        if not arqs:
            raise RuntimeError("não consegui baixar a legenda desse vídeo")
        linhas, ant = [], ""
        for ln in open(os.path.join(td, arqs[0]), encoding="utf-8", errors="ignore").read().splitlines():
            ln = re.sub(r"<[^>]+>", "", ln).strip()
            if not ln or ln.startswith(("WEBVTT", "Kind:", "Language:", "NOTE")) or "-->" in ln or ln.isdigit():
                continue
            if ln != ant:
                linhas.append(ln)
            ant = ln
        texto = re.sub(r"\s+", " ", " ".join(linhas)).strip()
    if len(texto.split()) < 200:
        raise RuntimeError("a legenda desse vídeo veio curta demais")
    if log:
        log(f"original lido: {len(texto.split())} palavras (legenda {pick[0]})")
    return info.get("title") or "", texto


FIDELIDADE = """MODO FIDELIDADE NARRATIVA (manda na ESTRUTURA do video):
- Se a referencia repete uma informacao, resume ou pede inscricao varias vezes, NAO copie a repeticao: a fidelidade e da estrutura, nao das redundancias.
Voce recebe o roteiro de REFERENCIA de um video que explodiu em views. Isso NAO e uma traducao e NAO e para copiar frases: e para entender POR QUE ele funcionou e levar essa mesma FORMULA para outro idioma e outro publico, escrevendo como um narrador NATIVO desse publico escreveria.
O que se PRESERVA (a arquitetura que gerou as views):
- a sequencia de cenas, revelacoes e viradas, na mesma ordem e com o mesmo peso no tempo;
- o MECANISMO do hook (o que prende nos primeiros segundos), dos ganchos abertos e dos payoffs, nos mesmos pontos;
- o ritmo (onde acelera, onde respira), o tipo de tensao, a progressao de ideias, o tom e a relacao com o espectador;
- os fatos, numeros e o raciocinio que sustentam cada etapa.
- o CONFLITO CENTRAL do roteiro de referencia (o motor dramatico que move a historia);
- a TESE e a PERSPECTIVA NARRATIVA (o ponto de vista, o angulo de ataque: critica, investigacao, denuncia, decadencia, revelacao, etc.);
- a mesma NATUREZA DE ABORDAGEM (se a referencia e uma denuncia, o novo roteiro NAO vira uma historia de inovacao ou sucesso; se e sobre decadencia, nao vira superacao — a FUNCAO DRAMATICA dos acontecimentos se preserva);
- a PROGRESSAO DRAMATICA e a ESCALADA EMOCIONAL (como a tensao sobe, onde estao os picos, como o espectador e levado do incio ao fim);
- a PROMESSA criada pelo TITULO e THUMBNAIL (a expectativa que o video cria e COMO ela e cumprida, traida ou superada);
- a LOGICA DOS ACONTECIMENTOS que conduz ao CLIMAX e a CONCLUSAO (a cadeia causal, as revelacoes encadeadas, o payoff final).
O que se ADAPTA (porque o publico e outro):
- as palavras, as frases, as expressoes e o humor: nada pode soar traduzido nem seguir a sintaxe do original frase por frase;
- exemplos, comparacoes, unidades, moeda, lugares e referencias culturais: troque por EQUIVALENTES que o publico-alvo reconhece na hora e que cumpram a MESMA funcao narrativa naquele ponto;
- a forma de abrir e fechar cada trecho, se o publico responde melhor a outro jeito, sem mudar a funcao do trecho.
Regra fundamental: preservar a FUNCAO NARRATIVA dos acontecimentos, nao copiar os acontecimentos em si.
O sistema deve encontrar fatos, situacoes e evidencias proprios do novo assunto que cumpram funcoes dramaticas equivalentes as da referencia.
NAO transforme, por exemplo, uma historia de denuncia e insatisfacao dos consumidores em uma historia de inovacao, sucesso ou reconhecimento empresarial apenas porque encontrou mais informacoes sobre esses temas.
NAO invente fatos ou force equivalencias. Quando nao houver evidencias suficientes para sustentar o conflito original, SINALIZE A LIMITACAO em vez de substituir silenciosamente a narrativa.
O resultado deve manter a mesma engenharia dramatica e a experiencia narrativa da referencia, mas com acontecimentos, informacoes, exemplos e redacao completamente originais.
Nao pule etapas, nao antecipe revelacoes, nao junte cenas nem acrescente cenas novas que mudem a estrutura.
O tamanho e teto: onde a ficha nao sustenta o peso que a referencia deu a um trecho, encurte o trecho.
"""


def divide_original(texto, n):
    pal = texto.split()
    tam = max(1, len(pal) // n)
    return [" ".join(pal[i * tam: (i + 1) * tam if i < n - 1 else len(pal)]) for i in range(n)]


# 31/dez: a fidelidade e um APOIO. Media (padrao) guarda o motor; Leve so a promessa e o tom; Forte = FIDELIDADE acima.
FIDELIDADE_APOIO = """MODO FIDELIDADE NARRATIVA {nivel} (a referencia e APOIO, nao molde):
Voce recebe o roteiro de REFERENCIA de um video que explodiu em views. Entenda POR QUE ele funcionou; nao traduza, nao copie frases.
FICA: {fica}
MUDA (e proprio deste video): {muda}
Fatos, exemplos, lugares, numeros e redacao sao SEMPRE os do novo assunto, tirados da ficha. NAO invente nem force equivalencias.
"""
FIDELIDADE_MEDIA = FIDELIDADE_APOIO.format(
    nivel="MEDIA", fica="a promessa do titulo e como ela e cumprida; o conflito central, a tese e a natureza da abordagem (denuncia continua "
    "denuncia, decadencia continua decadencia); o que prende o espectador; a tensao crescendo ate uma revelacao.",
    muda="o tipo de abertura, o tipo de final, as viradas e os exemplos - siga a ESTRUTURA sorteada para este video; a ordem das partes do meio e a que ela indicar.")
FIDELIDADE_LEVE = FIDELIDADE_APOIO.format(
    nivel="LEVE", fica="somente a promessa do titulo, o tom e o tipo de curiosidade que prende o espectador.",
    muda="todo o desenho: conducao, abertura, sequencia, viradas, ritmo e final - siga a ESTRUTURA sorteada para este video.")


# ============================================================ LISTA DO TITULO (24/nov)
# Titulo com numero ("9 aldeias...", "7 coisas...") PROMETE uma lista. Antes: 3 pesquisas genericas e a IA montava os itens com o
# que aparecesse (juntava 2 em 1, incluia lugares que nao cumpriam o titulo). Agora: lista verificada ANTES de escrever, pesquisa
# por item, plano preso aos itens, conferencia final; se a pesquisa nao sustenta o titulo, PARA e diz o que achou.
class RoteiroParado(Exception):
    """O roteiro foi parado de proposito: a mensagem diz ao dono do canal o que aconteceu (aparece no erro do trabalho).
    `dados` guarda o que ja foi pesquisado, para a tela oferecer 'ajustar e continuar de onde parou'."""
    def __init__(self, msg, dados=None):
        super().__init__(msg)
        self.dados = dados


def _norm_nome(t):
    import unicodedata
    t = unicodedata.normalize("NFKD", str(t).casefold())
    return re.sub(r"[^\w]+", " ", "".join(c for c in t if not unicodedata.combining(c))).strip()


def _tem_numero_de_lista(title):
    for m in re.finditer(r"(?<![\w.,/$€£¥-])(?<!\w\s\$)(\d{1,2})(?![\w.,/-]?\d)(?![kKmMbB]\b)(?!\s*(?:%|mil\b|thousand|million|billion|mi\b|bi\b|bn\b|bilh))", title or ""):   # 30/nov: "12k" nao e lista
        if 3 <= int(m.group(1)) <= 40:
            return True
    return False


def _linhas_json(txt):
    out = []
    for ln in str(txt or "").splitlines():
        ln = ln.strip().rstrip(",")
        if ln.startswith("{") and ln.endswith("}"):
            try:
                d = json.loads(ln)
                if isinstance(d, dict):
                    out.append(d)
            except ValueError:
                pass
    return out


def _fonte_boa(f):
    return isinstance(f, dict) and str(f.get("url") or "").startswith("http") and len(str(f.get("excerpt") or "")) >= 30


# ============================================================ LISTA DE PERSPECTIVA (28/nov)
# "6 sapatos que depois dos 50 fazem voce parecer milionaria" nao e algo que se comprova: e a curadoria do canal. Antes a busca exigia
# prova de que cada item "cumpre o titulo", achava 0 e parava. Agora uma chamada barata decide a natureza do titulo.
PERSPECTIVA = ("LISTA DE PERSPECTIVA (opiniao/curadoria do canal): os itens do titulo sao uma ESCOLHA EDITORIAL, nao um fato comprovado. "
               "Defenda cada item com argumentos concretos (como e, por que causa essa impressao, como usar, o erro comum) e entregue a promessa do titulo "
               "com conviccao, em linguagem de ponto de vista ('costuma', 'passa a impressao de', 'na nossa selecao'). NUNCA invente estudo, estatistica, "
               "especialista, citacao ou preco, e NUNCA prometa resultado de saude, dinheiro ou cura. Dado concreto so se estiver na ficha de pesquisa.")


def natureza_do_titulo(title, p, extra, cfg, log):
    """-> {"lista", "n", "natureza": "factual"|"perspectiva", "tipo_do_item", "criterio"} ou {} se a IA nao respondeu (vale o rigor)."""
    try:
        d = call_json("qa", "Voce classifica titulos de video. Responda so JSON.", f"""TITULO: {title}
{('NOTAS: ' + extra) if extra else ''}
Idioma/publico: {p.get('language', '')} / {p.get('audience', '')}
1) O titulo promete uma LISTA de N itens distintos que o video percorre? (anos, idades e duracoes NAO contam)
2) Natureza do criterio que o titulo exige de cada item:
 "perspectiva" = julgamento, gosto, estilo, aparencia, conselho, habito, erro, ideia ou sensacao ("sapatos que fazem parecer rica", "habitos de quem envelhece bem", "erros na cozinha"): ninguem comprova, e a curadoria do canal.
 "factual" = cada item precisa ser verdadeiro no mundo real (lugares, aldeias, acontecimentos, recordes, pessoas, historia, leis, numeros, "o que X estranhou em Y").
 Na duvida, "factual".
No "criterio" deixe de fora o angulo de publico do titulo (idade, "clientes acima de 50/60", "aposentados"): e ponto de vista do canal, nao exigencia de cada item. Fica so a acao verificavel.
JSON: {{"lista": true|false, "n": 0, "natureza": "factual|perspectiva", "tipo_do_item": "...", "criterio": "em 1 frase"}}""", cfg, "natureza", log)
        return d if isinstance(d, dict) else {}
    except Exception as e:                             # noqa: BLE001
        log(f"não deu para classificar o título ({str(e)[:80]}): sigo com o rigor de fatos")
        return {}


def curadoria(title, p, extra, N, tipo, crit, cfg, log):
    """Escolhe os N itens de uma lista de perspectiva (com busca na web; sem ela, pela propria IA)."""
    itens, vistos, erro = [], set(), ""
    for papel in ("research", "plan", "plan"):
        if len(itens) >= N:
            break
        ja = ", ".join(i["nome"] for i in itens)
        try:
            txt = call(papel, "Voce e curador editorial de um canal de YouTube. Nunca invente fontes.", f"""TITULO DO VIDEO: {title}
{('NOTAS: ' + extra) if extra else ''}
Publico: {p.get('language', '')} / {p.get('audience', '')}
Escolha {N - len(itens)} {tipo} DISTINTOS que entreguem a promessa do titulo ({crit}), os mais convincentes e reconheciveis para ESTE publico.{(' Ja escolhidos (nao repita): ' + ja) if ja else ''}
E uma selecao de opiniao: use recomendacoes atuais de quem entende do assunto quando puder pesquisar, sem exigir prova.
UM JSON POR LINHA, sem mais nada: {{"nome": "nome CURTO do item (1 a 3 palavras, como se fala) no idioma do canal", "aliases": [], "por_que": "por que entrega a promessa", "url": "http... (opcional)"}}""", cfg, "research" if papel == "research" else "plan", log)
        except Exception as e:                         # noqa: BLE001
            erro = str(e)[:140]
            log(f"curadoria da lista falhou: {erro}")
            continue
        for d in _linhas_json(txt):
            k = _norm_nome(d.get("nome", ""))
            if k and k not in vistos and len(itens) < N:
                vistos.add(k)
                u = str(d.get("url") or "")
                itens.append({"nome": str(d["nome"]).strip(), "aliases": [str(a) for a in (d.get("aliases") or []) if a][:6],
                              "cumpre_criterio": str(d.get("por_que") or ""), "confianca": "media",
                              "fontes": [{"url": u, "publication": "", "excerpt": ""}] if u.startswith("http") else []})
    if len(itens) < N:
        raise RoteiroParado(f"A IA não conseguiu montar os {N} itens da lista (veio {len(itens)}). {('Último erro: ' + erro) if erro else ''} Gere de novo ou cole a sua lista em «Lista obrigatória».")
    log(f"lista de perspectiva: {', '.join(i['nome'] for i in itens)}")
    return itens


def descobre_lista(title, p, extra, lista_txt, cfg, log, stage):
    """-> (itens, info). itens = [] quando o titulo NAO promete lista. Levanta RoteiroParado quando nao ha itens verificados suficientes."""
    nomes_dados = []
    for ln in str(lista_txt or "").splitlines():
        ln = re.sub(r"^\s*(?:[\-\*•]|\d{1,2}[\.\)\-:]?)\s*", "", ln).strip()
        if ln:
            nomes_dados.append(ln)
    if not nomes_dados and not _tem_numero_de_lista(title):
        return [], {}
    stage("lista do titulo")
    pub = f"{p.get('language', '')} / {p.get('audience', '')}"
    nat = natureza_do_titulo(title, p, extra, cfg, log)
    persp = str(nat.get("natureza")) == "perspectiva"
    if not nomes_dados and nat.get("lista") is False:   # 30/nov: a IA ja disse que nao e lista: nao gasta 3 buscas para descobrir isso de novo
        log("título não é lista: segue sem descoberta de itens")
        return [], {}
    if nomes_dados:
        itens = []
        for ln in nomes_dados:
            partes = re.split(r"\s+[\u2014\u2013-]\s+|\s*:\s*", ln, maxsplit=1)
            nome = partes[0].strip()
            nota = partes[1].strip() if len(partes) > 1 else ""
            itens.append({"nome": nome, "aliases": [], "cumpre_criterio": nota, "fontes": [], "confianca": "dada", "dada": True})
        mnum = re.search(r"(?<![\w.,/-])(\d{1,2})(?![\w.,/-]?\d)", title)
        n_t = int(mnum.group(1)) if mnum and 3 <= int(mnum.group(1)) <= 40 else len(itens)
        if len(itens) != n_t:
            raise RoteiroParado(f"A lista obrigatória tem {len(itens)} itens e o título promete {n_t}. Ajuste o título ou a lista e gere de novo.")
        log(f"lista obrigatória do dono: {len(itens)} itens")
        return itens, {"n": n_t, "tipo": "item", "criterio": "os itens da lista obrigatória", "dada": True, "perspectiva": persp}
    if persp:
        mnum = re.search(r"(?<![\w.,/-])(\d{1,2})(?![\w.,/-]?\d)", title)
        n_p = int(mnum.group(1)) if mnum and 3 <= int(mnum.group(1)) <= 40 else 0
        if not nat.get("lista") or not n_p:
            return [], {}
        tipo_p, crit_p = str(nat.get("tipo_do_item") or "itens"), str(nat.get("criterio") or title)
        log("título de perspectiva (opinião/curadoria): a IA escolhe os itens, sem exigir prova")
        return curadoria(title, p, extra, n_p, tipo_p, crit_p, cfg, log), {"n": n_p, "tipo": tipo_p, "criterio": crit_p, "perspectiva": True}
    ANGULOS = [
        "Busque reportagens e artigos jornalisticos (nacionais e regionais) sobre o tema do titulo.",
        "Busque NO IDIOMA LOCAL do tema (e em ingles) paginas de blogs, museus, historia local, relatos de viagem e ONGs que citem casos concretos.",
        "Busque dados oficiais e estatisticos (censos, listas de localidades, prefeituras/municipios, ministerios, mapas) para achar casos que cumpram o criterio.",
    ]

    def uma(angulo, ja):
        nao = ("\nJA ACHEI (nao repita; ache OUTROS diferentes): " + ", ".join(ja[:30])) if ja else ""
        pr = f"""TITULO DO VIDEO: {title}
{('NOTAS: ' + extra) if extra else ''}
Publico: {pub}
ANGULO DESTA BUSCA: {angulo}{nao}

Primeiro decida: o titulo promete uma LISTA de N itens distintos que o video vai percorrer (ex.: "9 aldeias...", "7 coisas...")? Numeros que sao anos, idades, duracoes ou quantidades DENTRO da historia NAO sao lista.
LINHA 1 (JSON): {{"cabecalho": true, "lista": true|false, "n": N, "tipo_do_item": "aldeia|cidade|fato|...", "criterio": "o criterio EXATO que o titulo exige de cada item, em 1 frase curta"}}
Se lista=true, depois, de 6 a 12 CANDIDATOS, UM JSON POR LINHA:
{{"nome": "nome do item na grafia local/oficial", "aliases": ["outras grafias ou transliteracao"], "cumpre_criterio": "por que cumpre o criterio, com NUMERO ou FATO verificavel", "fontes": [{{"url": "http...", "publication": "...", "excerpt": "trecho da fonte (30-200 chars)"}}], "confianca": "alta|media|baixa"}}
REGRAS: so itens REAIS e DISTINTOS (nunca dois itens num so); NUNCA um item que claramente nao cumpre o criterio do titulo; cada candidato com pelo menos 1 fonte com URL; use ate 8 buscas; liste tambem os que voce acha provaveis mesmo com confianca 'baixa' (a etapa seguinte pesquisa cada um e descarta os fracos); NAO invente nomes nem fontes. Sem introducao nem conclusao.
ANGULO DE PUBLICO (idade, "clientes acima de 50/60", "aposentados", "a classe media"): e o PONTO DE VISTA do canal, NAO um criterio a provar. O criterio e so a ACAO verificavel da empresa/item (ex.: "pos o self-checkout e depois voltou atras"); NUNCA exija fonte dizendo que a empresa mirou essa faixa de idade. Recuo PARCIAL (limitar, reduzir, reabrir caixas, testar em algumas lojas) tambem cumpre: diga a extensao real em cumpre_criterio."""
        return call("research", "Pesquisador rigoroso. Use busca na web. Nunca invente: se nao achar, nao liste.", pr, cfg, "research", log)

    # candidatos ja achados em tentativas anteriores deste mesmo titulo (a pesquisa so melhora, nunca piora)
    arq = os.path.join(DADOS, "descobertas.json")
    chave = _norm_nome(re.sub(r"(?<![\w.,/-])\d{1,2}(?![\w.,/-]?\d)", "#", title))
    try:
        cache = json.load(open(arq, encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    cands, vistos, cab_ok, N, tipo, crit = [], set(), None, 0, "item", title

    def junta(d):
        nonlocal cands
        k = _norm_nome(d.get("nome", ""))
        al = {_norm_nome(a_) for a_ in (d.get("aliases") or [])}
        if not k or k in vistos or (al & vistos):
            return
        fts = [f for f in (d.get("fontes") or []) if isinstance(f, dict) and str(f.get("url") or "").startswith("http")]
        if not fts:
            return
        vistos.add(k)
        vistos.update(a_ for a_ in al if a_)
        d["fontes"], d["aliases"] = fts, [str(a_) for a_ in (d.get("aliases") or []) if a_][:6]
        cands.append(d)
    for d in (cache.get(chave) or []):
        junta(d)
    if cands:
        log(f"lista do título: {len(cands)} candidatos já achados em tentativas anteriores")
    respostas, ultimo_erro = 0, ""
    for rodada in range(2):
        ja = [d["nome"] for d in cands]
        # 10/dez: os 3 angulos numa chamada so (antes 3 chamadas = 3 "bagagens" do Codex); DG_ROT_ANGULOS_JUNTOS=0 volta
        angs = ([" ".join(f"({i + 1}) {a_}" for i, a_ in enumerate(ANGULOS)) + " Cubra os 3 angulos nesta mesma pesquisa."]
                if os.environ.get("DG_ROT_ANGULOS_JUNTOS", "1") != "0" else ANGULOS)
        with ThreadPoolExecutor(max_workers=len(angs)) as ex:
            futs = [ex.submit(uma, ang, ja) for ang in angs]
            textos = []
            for f in futs:
                try:
                    textos.append(f.result())
                    respostas += 1
                except Exception as e:             # noqa: BLE001
                    ultimo_erro = str(e)[:140]
                    log(f"busca de candidatos falhou: {str(e)[:100]}")
        for txt in textos:
            linhas = _linhas_json(txt)
            cab = next((d for d in linhas if d.get("cabecalho")), None)
            if cab is not None:
                if cab.get("lista") is False and not cab_ok:
                    cab_ok = False
                elif cab.get("lista"):
                    cab_ok = True
                    try:
                        N = N or int(cab.get("n") or 0)
                    except (TypeError, ValueError):
                        pass
                    tipo = str(cab.get("tipo_do_item") or tipo)
                    crit = str(cab.get("criterio") or crit)
            for d in linhas:
                if not d.get("cabecalho") and d.get("nome"):
                    junta(d)
        log(f"lista do título (rodada {rodada + 1}): {len(cands)} candidatos")
        if not cands and textos:       # 23/dez: busca vazia deixava zero rastro; agora a resposta crua fica no log
            log("resposta da busca sem candidatos: " + " ".join(" ".join(textos).split())[:500])
        if cab_ok is False and not cands:
            log("o numero do titulo nao e uma lista: pesquisa normal")
            return [], {}
        if N and len(cands) >= N + 1:      # 9/dez: ja tem os N + 1 de folga: nao gasta a 2a rodada de buscas
            break
    if not N:
        mnum = re.search(r"(?<![\w.,/-])(\d{1,2})(?![\w.,/-]?\d)", title)
        N = int(mnum.group(1)) if mnum else 0
    cands.sort(key=lambda d: (-(len(d["fontes"]) >= 2), str(d.get("confianca")).lower() not in ("alta", "media", "média")))
    try:
        cache[chave] = cands
        json.dump(cache, open(arq, "w", encoding="utf-8"), ensure_ascii=False)
    except OSError:
        pass
    if N and not cands and not respostas:
        raise RoteiroParado(f"A pesquisa não respondeu (IA sem limite ou com erro: {ultimo_erro}). O título não tem problema: gere de novo daqui a pouco.")
    if N and len(cands) < 2 and len(cands) < N:
        raise RoteiroParado(f"PESQUISA PAROU: não achei itens com fonte para os {N} {tipo} deste título. Cole a sua lista em «Lista obrigatória» ou gere de novo.")
    if N and len(cands) < N:
        nomes = ", ".join(d["nome"] for d in cands[:8]) or "nenhum"
        raise RoteiroParado(f"PESQUISA PAROU: o título promete {N} {tipo} ({crit[:90]}), mas só achei {len(cands)} com fonte: {nomes}. "
                            f"Mude o número do título para {len(cands)} ou cole a lista certa em «Lista obrigatória». (Gerar de novo soma novos achados.)",
                            {"tipo": "lista_curta", "n_titulo": N, "achados": len(cands), "item": tipo, "criterio": crit,
                             "nomes": [d["nome"] for d in cands], "candidatos": cands})
    return cands, {"n": N, "tipo": tipo, "criterio": crit}


def pesquisa_por_item(itens, info, title, p, cfg, log, prontos=None, com_contexto=True):
    """Uma pesquisa por item (em paralelo) + 1 de contexto. -> lista de fatos. Levanta RoteiroParado se um item nao tem base."""
    pub = f"{p.get('language', '')} / {p.get('audience', '')}"

    def um(k_it):
        k, it = k_it
        ja = "; ".join(f"{f.get('publication', '')} {f.get('url', '')}" for f in it.get("fontes") or [])
        return k, call("research", "Pesquisador rigoroso. Use busca na web. Nunca invente: se nao achar, nao liste.",
                       f"""TEMA DO VIDEO: {title}
ITEM A PESQUISAR: {it['nome']} {('(' + ', '.join(it.get('aliases') or []) + ')') if it.get('aliases') else ''}
CRITERIO DO TITULO que o item cumpre: {info.get('criterio', '')}
{('NOTA DO DONO: ' + it['cumpre_criterio']) if it.get('cumpre_criterio') else ''}
{('FONTES JA ACHADAS: ' + ja) if ja else ''}
Publico: {pub}

Regra: ate 4 buscas, 3 melhores paginas (no idioma local tambem). 6 a 8 fatos SOBRE ESTE ITEM ({'como e, materiais, como usar e combinar, o que quem entende recomenda, erros comuns, origem, detalhes sensoriais' if info.get('perspectiva') else 'localizacao e distancias, populacao/numeros, historia, o que acontece hoje, pessoas citadas, detalhes sensoriais'}), UM JSON POR LINHA:
{{"claim": "fato com numeros/datas", "url": "http...", "publication": "...", "excerpt": "trecho da fonte (50-200 chars)", "source_type": "primaria|institucional|academica|jornalismo|testemunhal|secundaria", "date": "YYYY-MM-DD", "confidence": "alta|media|baixa"}}
NAO invente. Confianca 'alta' SO com URL+excerpt+fonte primaria/institucional/testemunhal. Divergencia entre fontes = 2 linhas. Sem intro/conclusao.""", cfg, "research", log)

    def contexto():
        return call("research", "Pesquisador rigoroso. Use busca na web. Nunca invente: se nao achar, nao liste.",
                    f"""TEMA: {title}
Publico: {pub}
ANGULO: CONTEXTO GERAL (a regiao/tema como um todo: geografia, historia, numeros gerais, por que esses itens existem). Ate 3 buscas. 6 a 8 fatos, UM JSON POR LINHA:
{{"claim": "...", "url": "http...", "publication": "...", "excerpt": "50-200 chars", "source_type": "...", "date": "YYYY-MM-DD", "confidence": "alta|media|baixa"}}
NAO invente.""", cfg, "research", log)
    facts = []
    por_chamada = int(os.environ.get("DG_ROT_ITENS_POR_CHAMADA", "3") or 1)
    pend = [(k, it) for k, it in enumerate(itens) if not (prontos or {}).get(it["nome"])]

    def lote(grupo, com_ctx):
        # 10/dez: VARIOS itens numa chamada so. Cada chamada do Codex carrega ~20-30 mil tokens de "bagagem" (instrucoes + ferramentas):
        # 9 itens + contexto = 10 bagagens; em lotes de 3 = 3 bagagens. As buscas e os fatos por item continuam os mesmos.
        linhas = []
        for k, it in grupo:
            ja = "; ".join(f"{f.get('publication', '')} {f.get('url', '')}" for f in it.get("fontes") or [])
            linhas.append(f"ITEM {k}: {it['nome']} {('(' + ', '.join(it.get('aliases') or []) + ')') if it.get('aliases') else ''}"
                          f"{(' | NOTA DO DONO: ' + it['cumpre_criterio']) if it.get('cumpre_criterio') else ''}{(' | FONTES JA ACHADAS: ' + ja) if ja else ''}")
        if com_ctx:
            linhas.append('ITEM "contexto": CONTEXTO GERAL (a regiao/tema como um todo: geografia, historia, numeros gerais, por que esses itens existem)')
        assunto = ('como e, materiais, como usar e combinar, o que quem entende recomenda, erros comuns, origem, detalhes sensoriais' if info.get('perspectiva')
                   else 'localizacao e distancias, populacao/numeros, historia, o que acontece hoje, pessoas citadas, detalhes sensoriais')
        return call("research", "Pesquisador rigoroso. Use busca na web. Nunca invente: se nao achar, nao liste.",
                    f"""TEMA DO VIDEO: {title}
CRITERIO DO TITULO que cada item cumpre: {info.get('criterio', '')}
Publico: {pub}
PESQUISE CADA UM DESTES ITENS, um de cada vez:
""" + "\n".join(linhas) + f"""

Regra: ate 2 buscas POR ITEM, as melhores paginas (no idioma local tambem). 6 a 8 fatos POR ITEM ({assunto}), UM JSON POR LINHA, sempre com o campo "item" (o numero do ITEM acima, ou "contexto"):
{{"item": 0, "claim": "fato com numeros/datas", "url": "http...", "publication": "...", "excerpt": "trecho da fonte (50-200 chars)", "source_type": "primaria|institucional|academica|jornalismo|testemunhal|secundaria", "date": "YYYY-MM-DD", "confidence": "alta|media|baixa"}}
NUNCA misture itens: cada fato e SOBRE o item do seu numero. NAO invente. Confianca 'alta' SO com URL+excerpt+fonte primaria/institucional/testemunhal. Divergencia entre fontes = 2 linhas. Sem intro/conclusao.""", cfg, "research", log)
    if por_chamada > 1 and pend:
        grupos = [pend[i:i + por_chamada] for i in range(0, len(pend), por_chamada)]
        resultados, ctx_partes = {}, []
        with ThreadPoolExecutor(max_workers=4) as ex:
            futs = [ex.submit(lote, g, com_contexto and i == len(grupos) - 1) for i, g in enumerate(grupos)]
            for g, f in zip(grupos, futs):
                try:
                    txt = f.result()
                except Exception as e:             # noqa: BLE001
                    log(f"pesquisa de um lote de itens falhou: {str(e)[:100]}")
                    continue
                for ln in str(txt or "").splitlines():
                    d = _linhas_json(ln)
                    if not d:
                        continue
                    alvo = d[0].get("item")
                    if str(alvo).strip().lower() == "contexto":
                        ctx_partes.append(ln)
                    else:
                        try:
                            resultados.setdefault(int(alvo), []).append(ln)
                        except (TypeError, ValueError):
                            pass
        resultados = {k: "\n".join(v) for k, v in resultados.items()}
        ctx_txt = "\n".join(ctx_partes)
        log(f"pesquisa por item: {len(pend)} itens em {len(grupos)} chamadas (lotes de {por_chamada})")
    else:
      with ThreadPoolExecutor(max_workers=4) as ex:
        futs = [ex.submit(um, (k, it)) for k, it in enumerate(itens) if not (prontos or {}).get(it["nome"])]
        fctx = ex.submit(contexto) if com_contexto else None
        resultados = {}
        for f in futs:
            try:
                k, txt = f.result()
                resultados[k] = txt
            except Exception as e:             # noqa: BLE001
                log(f"pesquisa de um item falhou: {str(e)[:100]}")
        try:
            ctx_txt = fctx.result() if fctx else ""
        except Exception as e:                 # noqa: BLE001
            ctx_txt = ""
            log(f"pesquisa de contexto falhou: {str(e)[:100]}")
    fracos = []
    por_item = {}
    for k, it in enumerate(itens):
        if (prontos or {}).get(it["nome"]):          # ja pesquisado numa tentativa anterior: aproveita
            for f in prontos[it["nome"]]:
                f = dict(f)
                f["item"] = k
                facts.append(f)
            por_item[it["nome"]] = [f for f in facts if f.get("item") == k]
            continue
        fs = parse_facts([resultados.get(k, "")])
        for fo in it.get("fontes") or []:      # as fontes da descoberta tambem sao fatos
            fs.append({"id": "", "claim": it.get("cumpre_criterio") or it["nome"], "url": fo.get("url", ""), "publication": fo.get("publication", ""),
                       "excerpt": fo.get("excerpt", ""), "source_type": "jornalismo", "date": "", "confidence": it.get("confianca", "media"),
                       "confidence_reasoning": "", "status": "NAO_COMPROVADO", "verification_status": "pendente"})
        boos = [f for f in fs if f.get("claim") and (f.get("url") or f.get("excerpt"))]
        if len(boos) < 3 and not info.get("perspectiva"):       # opiniao/curadoria nunca e reprovada por falta de prova
            fracos.append(it["nome"])
        for f in boos:
            f["claim"] = f"[{it['nome']}] {f['claim']}"
            f["item"] = k
            facts.append(f)
        por_item[it["nome"]] = boos
    for f in facts:
        f["item_nome"] = itens[f["item"]]["nome"] if isinstance(f.get("item"), int) and 0 <= f["item"] < len(itens) else ""
    pf = {"por_item": por_item, "fracos": fracos}
    for f in parse_facts([ctx_txt]):
        f["item"] = -1
        f["item_nome"] = ""
        facts.append(f)
    return facts, pf




# ============================================================ VERIFICACAO INDEPENDENTE DOS FATOS (24/nov)
# Antes: todo fato ficava "NAO_COMPROVADO" (ninguem classificava) e o que o GPT leu errado ia direto para o texto. Agora: (1) fato com
# URL+trecho de fonte primaria/institucional e confianca alta sobe para BEM_FUNDAMENTADO; (2) os fatos com NUMERO/DATA passam por OUTRA IA
# (a que nao pesquisou) com busca na web, que procura uma fonte DIFERENTE: confirmada -> CONFIRMADO; contradita -> CONTRADITO (o texto nao
# afirma o numero; usa o valor da 2a fonte ou fala de forma aproximada); sem como verificar -> fica NAO_COMPROVADO (o texto atribui: "segundo ...").
def classifica_local(facts):
    for f in facts:
        if (f.get("url") and len(str(f.get("excerpt") or "")) >= 50 and str(f.get("confidence")) == "alta"
                and str(f.get("source_type")) in ("primaria", "institucional", "testemunhal", "academica")):
            f["status"] = "BEM_FUNDAMENTADO"


def _cache_verif():
    arq = os.path.join(DADOS, "verificados.json")
    try:
        return arq, json.load(open(arq, encoding="utf-8"))
    except (OSError, ValueError):
        return arq, {}


def _chave_fato(f):
    return _norm_nome(re.sub(r"\[[^\]]*\]", "", str(f.get("claim", "")).split("⚠", 1)[0]))[:160]


def verifica_fatos(facts, title, cfg, log, quem_pesquisou=None, maximo=20):
    """Segunda opiniao independente nos fatos com numero/data. Barata de proposito (25/nov): so os numericos que NAO sao fonte primaria forte,
    no maximo `maximo`, com cache (fato ja verificado em outro roteiro nao gasta de novo) e sem travar se a IA estiver sem cota.
    -> (confirmados, contraditos, sem_verificar)."""
    arq, cache = _cache_verif()
    alvo = []
    c = x = 0
    for f in facts:
        if not re.search(r"\d", str(f.get("claim", ""))) or f.get("status") in ("CONFIRMADO", "BEM_FUNDAMENTADO"):
            continue
        hit = cache.get(_chave_fato(f))
        if hit and time.time() - hit.get("t", 0) < 30 * 86400:                 # ja verificado antes (ate 30 dias)
            if hit["v"] == "confirmada":
                f["status"], f["verif"] = "CONFIRMADO", hit.get("url", "")
                c += 1
            elif hit["v"] == "contradita":
                f["status"], f["verif"] = "CONTRADITO", hit.get("valor", "")
                f["claim"] += f"  ⚠ CONTRADITO por 2ª fonte: {hit.get('valor', '')[:160]}"
                x += 1
            continue
        alvo.append(f)
    alvo = alvo[:maximo]
    if not alvo:
        return c, x, 0
    prim = prov_de(cfg["roles"].get("research", "agy-cli:flash"))
    outro = "agy-cli:flash" if prim != "agy-cli" else "codex-cli:default"
    escolha = next((sp for sp in (outro, cfg["roles"].get("research", "agy-cli:flash")) if not esta_fora(prov_de(sp))), None)
    if not escolha:
        log("verificação independente: nenhuma IA de pesquisa disponível agora — segue; os números ficam atribuídos à fonte")
        return c, x, len(alvo)
    linhas = "\n".join(f'{f["id"]}: {str(f.get("claim"))[:300]}  [fonte citada: {f.get("publication", "")} {f.get("url", "")}]' for f in alvo)
    pr = f"""Voce e um VERIFICADOR INDEPENDENTE e CETICO de um documentario sobre: {title}.
Abaixo, afirmacoes com numeros/datas tiradas por outro pesquisador. Para CADA uma, use a busca na web e procure uma fonte DIFERENTE da citada (no idioma local tambem). Decida:
- "confirmada": uma fonte diferente (ou a oficial) mostra o mesmo valor (aceite arredondamento);
- "contradita": uma fonte confiavel mostra OUTRO valor/ano/nome — diga o valor certo;
- "nao_verificavel": nao achou 2a fonte nem contradicao.
UM JSON POR LINHA: {{"id": "F10", "veredito": "confirmada|contradita|nao_verificavel", "valor_correto": "so se contradita", "url": "fonte que voce usou"}}
Nao invente URLs. Sem introducao. Seja BREVE (nada alem das linhas JSON).

{linhas}"""
    try:
        txt = call("research", "Verificador independente. Use busca na web. Nunca confirme sem achar a fonte.", pr, cfg, "research", log, only=escolha)
    except Exception as e:                       # noqa: BLE001
        log(f"verificação independente indisponível ({str(e)[:90]}) — os dados seguem atribuídos à fonte")
        return c, x, len(alvo)
    por_id = {d.get("id"): d for d in _linhas_json(txt) if d.get("id")}
    n = 0
    for f in alvo:
        d = por_id.get(f["id"])
        v = str((d or {}).get("veredito") or "")
        if v == "confirmada":
            f["status"], f["verif"] = "CONFIRMADO", str((d or {}).get("url") or "")
            cache[_chave_fato(f)] = {"v": v, "url": f["verif"], "t": time.time()}
            c += 1
        elif v == "contradita":
            val = str((d or {}).get("valor_correto") or "")[:160]
            f["status"], f["verif"] = "CONTRADITO", val
            f["claim"] += f"  ⚠ CONTRADITO por 2ª fonte: {val}"
            cache[_chave_fato(f)] = {"v": v, "valor": val, "t": time.time()}
            x += 1
        else:
            n += 1
    try:
        json.dump(cache, open(arq, "w", encoding="utf-8"), ensure_ascii=False)
    except OSError:
        pass
    return c, x, n


# ============================================================ PRECISAO DOS DADOS (24/nov)
# O roteiro do Polissia saiu com "5 mil aldeias na Tchernihivshchyna" (nao estava na pesquisa), numeros de 2 anos misturados no mesmo
# item e um resumo final que esqueceu itens. Regra: numero SO da ficha; sem fonte = forma aproximada/atribuida ou sem numero.
# Auditoria LOCAL (sem IA) acha os numeros que nao estao na ficha; 1 chamada barata conserta so essas frases.
PRECISAO = """REGRA DE PRECISAO DOS DADOS (nada de fake news, mas sem travar a narracao):
1) Numero, data, nome ou percentual SO se estiver na FICHA de fatos. Estatistica geral (quantas aldeias/habitantes tem uma regiao ou pais, rankings) que NAO esteja na ficha com confianca alta: NAO escreva; diga de forma qualitativa ("milhares de aldeias", "uma das regioes mais florestadas").
2) Dado impreciso ou conflitante: use a forma aproximada e atribuida ("cerca de", "algo entre X e Y", "segundo a reportagem de <ano>...", "as fontes divergem: A diz X, B diz Y"). Isso e honesto e nao enfraquece o texto.
3) NUNCA misture numeros de fontes/anos diferentes como se fossem do mesmo momento: cada numero leva o seu ano ou a sua fonte quando houver mais de um para o mesmo item.
5) O guia cultural, as referencias e os exemplos do canal valem so para ESTILO: nunca tire deles evento, data, pessoa ou comparacao historica.
6) Nao deduza: nao conclua causa, prejuizo, lucro, sobra, falta ou ordem no tempo que a ficha nao diga com essas palavras (ex.: uma divida de DOIS imoveis nao se compara com a venda de um).
4) O que voce nao sabe, nao afirme: omita, ou troque por pergunta. Nunca invente nome, cargo, citacao ou numero para dar cor."""

_MULT = r"(?:тис\w*|млн\w*|мільйон\w*|млрд\w*|thousand|million|billion|mil\b|milh\w*|mill\w*|tausend\w*|тыс\w*)"


def _digitos(t):
    return re.sub(r"[\s  .,]", "", t)


def _numeros_da_ficha(facts):
    def base(f):                                   # fato CONTRADITO: o numero original nao vale; vale so o que a 2a fonte indicou
        if f.get("status") == "CONTRADITO":
            return str(f.get("claim", "")).split("⚠ CONTRADITO", 1)[-1]
        return str(f.get("claim", "")) + " " + str(f.get("excerpt", ""))
    txt = " ".join(base(f) + " " + str(f.get("date", "")) for f in facts)
    nums = {_digitos(m) for m in re.findall(r"\d[\d\s  .,]*\d|\d", txt)}
    pares = {(_digitos(m.group(1)), _norm_nome(m.group(2))[:4]) for m in re.finditer(r"(\d[\d\s  .,]*\d|\d)\s+(" + _MULT + ")", txt, re.I)}
    return nums, pares


def audita_dados(results, facts, n_itens=0):
    """-> {cap_idx: [(frase, motivo)]}. Numeros fora da ficha, estatistica com 'mil/milhoes' fora da ficha e palavras do alfabeto errado."""
    if not facts:
        return {}
    nums, pares = _numeros_da_ficha(facts)
    out = {}
    cir = sum(1 for t in results.values() for c in t if "Ѐ" <= c <= "ӿ")
    lat = sum(1 for t in results.values() for c in t if c.isascii() and c.isalpha())
    cirilico = cir > 3 * max(1, lat)
    for i, txt in results.items():
        achados = []
        for fr in re.split(r"(?<=[.!?…])\s+|\n+", txt):
            fr = fr.strip()
            if len(fr) < 12:
                continue
            motivo = None
            for m in re.finditer(r"(?<![\w])(\d[\d\s  .,]*\d|\d)(?:\s+(" + _MULT + "))?", fr, re.I):
                d = _digitos(m.group(1))
                if not d or d == str(n_itens):
                    continue
                pre = fr[max(0, m.start() - 12):m.start()].lower()
                if re.search(r"(номер|№|#|n[ºo°.]|place|lugar|posi)\s*$", pre):
                    continue
                if m.group(2):
                    if (d, _norm_nome(m.group(2))[:4]) not in pares:
                        motivo = f"estatística «{m.group(0).strip()}» não está na ficha"
                        break
                elif len(d) >= 2 and d not in nums and not (len(d) == 4 and d.startswith(("19", "20")) and d in nums):
                    motivo = f"número «{m.group(1).strip()}» não está na ficha"
                    break
            if not motivo and cirilico:
                w = re.search(r"\b[a-z]{4,}\b", fr)
                if w:
                    motivo = f"palavra em alfabeto latino «{w.group(0)}» no meio do texto"
            if motivo:
                achados.append((fr, motivo))
        if achados:
            out[i] = achados[:25]
    return out


def repara_dados(achados, results, facts, chs, cfg, log, lang):
    """Uma chamada barata por capitulo: so as frases suspeitas voltam, com a ficha; troca por forma aproximada/atribuida ou tira o numero."""
    def um(i):
        lista = achados[i]
        ids = set(chs[i].get("facts") or []) if i < len(chs) else set()
        ficha = "\n".join(f"- {f.get('claim', '')[:260]} [{f.get('publication', '')} {f.get('date', '')}]" for f in facts
                          if not ids or f.get("id") in ids or f.get("item") == -1)[:9000]
        frs = "\n".join(f'{k + 1}. «{fr}»  (suspeita: {mot})' for k, (fr, mot) in enumerate(lista))
        pr = f"""Voce confere a PRECISAO DOS DADOS de um roteiro de documentario em {lang}. FICHA DE FATOS verificados deste capitulo:
{ficha}

FRASES SUSPEITAS do roteiro (cada uma tem um numero/estatistica/palavra que a ficha nao sustenta):
{frs}

Para cada frase: (a) se o dado esta sustentado pela ficha (inclusive escrito por extenso, arredondado ou noutro formato) ou a palavra e nome proprio/marca/citacao legitima, NAO inclua; (b) se nao esta: reescreva a frase NO MESMO IDIOMA, mesmo tom e tamanho parecido, trocando o dado por forma aproximada e atribuida («cerca de», «segundo a reportagem de <ano>», «dezenas») ou tirando o numero e falando de forma qualitativa; nunca acrescente fato novo; palavra em alfabeto errado: troque pela palavra correta no idioma do roteiro.
SOMENTE JSON: {{"fix": [{{"achar": "a frase EXATA como esta acima (sem as aspas)", "trocar": "a frase corrigida"}}]}}"""
        return i, call_json("qa", "Editor de precisao factual. Cuidadoso e economico.", pr, cfg, "qa", log)
    n_fix = 0
    with ThreadPoolExecutor(max_workers=min(4, max(1, len(achados)))) as ex:
        futs = [ex.submit(um, i) for i in achados]
        for f in futs:
            try:
                i, r = f.result()
            except Exception as e:                 # noqa: BLE001
                log(f"conferencia de dados falhou num capitulo: {str(e)[:100]}")
                continue
            for x in (r or {}).get("fix", []) if isinstance(r, dict) else []:
                a, b = str(x.get("achar") or "").strip(), str(x.get("trocar") or "").strip()
                pa, pb = set(re.findall(r"\w{3,}", a.lower())), set(re.findall(r"\w{3,}", b.lower()))
                if a and b and len(pb & pa) < 0.3 * len(pb):       # 25/dez: a "correcao" voltou em outro idioma
                    log("conferencia de dados: correcao recusada (mudou de idioma ou reescreveu tudo)")
                    continue
                if a and b and a != b and a in results[i]:
                    results[i] = results[i].replace(a, b, 1)
                    n_fix += 1
    return n_fix


def ajusta_pronto(pasta, cfg, log=print):
    """Conferencia de dados num roteiro JA PRONTO (sem gerar de novo): verifica os fatos por uma 2a IA, audita os numeros e corrige so as frases
    suspeitas. Guarda o texto antigo em roteiro_antes_ajuste.txt. -> dict com o resumo."""
    pasta = str(pasta)
    facts = []
    for ln in open(os.path.join(pasta, "pesquisa.md"), encoding="utf-8"):
        m = re.match(r"\[(F\d+)\] (.*?) \| STATUS: (\S+) \| FONTE: (.*?) \| URL: (.*?) \| EXCERTO: (.*)$", ln.rstrip("\n"))
        if m:
            facts.append({"id": m.group(1), "claim": m.group(2), "status": m.group(3), "publication": m.group(4), "url": m.group(5),
                          "excerpt": m.group(6), "confidence": "media", "source_type": "jornalismo", "date": ""})
    if not facts:
        raise RoteiroParado("Esse roteiro não tem a pesquisa salva (pesquisa.md): não dá para conferir os dados dele.")
    cap = open(os.path.join(pasta, "capitulos.md"), encoding="utf-8").read()
    partes = re.split(r"^## \d+\..*$", cap, flags=re.M)
    cabs = re.findall(r"^## \d+\..*$", cap, flags=re.M)
    results = {i: partes[i + 1].strip() for i in range(len(cabs))}
    plano = json.load(open(os.path.join(pasta, "plano.json"), encoding="utf-8"))
    chs = plano.get("chapters") or []
    titulo = plano.get("title_promise") or os.path.basename(pasta)
    classifica_local(facts)
    c_, x_, n_ = verifica_fatos(facts, titulo, cfg, log)
    log(f"verificação independente: {c_} confirmados, {x_} contraditos, {n_} sem como verificar")
    nitens = 0
    try:
        nitens = int(json.load(open(os.path.join(pasta, "lista.json"), encoding="utf-8")).get("n") or 0)
    except (OSError, ValueError):
        pass
    aud = audita_dados(results, facts, nitens)
    n_susp = sum(len(v) for v in aud.values())
    n_fix = repara_dados(aud, results, facts, chs or [{} for _ in results], cfg, log, "o idioma do roteiro") if aud else 0
    log(f"conferência de dados: {n_susp} frase(s) suspeitas, {n_fix} corrigidas")
    antigo = open(os.path.join(pasta, "roteiro.txt"), encoding="utf-8").read()
    open(os.path.join(pasta, "roteiro_antes_ajuste.txt"), "w", encoding="utf-8").write(antigo)
    novo = "\n\n".join(results[i].strip() for i in sorted(results))
    open(os.path.join(pasta, "roteiro.txt"), "w", encoding="utf-8").write(novo)
    with open(os.path.join(pasta, "capitulos.md"), "w", encoding="utf-8") as f:
        for i, h in enumerate(cabs):
            f.write(f"{h}\n\n{results[i].strip()}\n\n")
    _grava_sanitizacao(pasta, novo, log)
    json.dump([{k: v for k, v in f.items()} for f in facts], open(os.path.join(pasta, "fatos_verificados.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return {"confirmados": c_, "contraditos": x_, "sem_verificar": n_, "suspeitas": n_susp, "corrigidas": n_fix,
            "verificado": bool(c_ + x_ > 0 or n_ == 0), "fatos": len(facts), "itens": nitens,
            "contraditos_lista": [f"{f['id']}: {f['claim'][-200:]}" for f in facts if f.get("status") == "CONTRADITO"]}


def retitula(pasta, novo_titulo, cfg, log=print):
    """Troca o TITULO de um roteiro JA PRONTO e ajusta o texto a ele SEM escrever de novo (9/dez): UMA chamada esperta le o roteiro e
    devolve CORRECOES PONTUAIS (achar/trocar) so onde o texto carrega a promessa antiga (hook, tom, genero/publico, fecho); o resto fica igual.
    Guarda roteiro_antes_titulo.txt. -> dict com o resumo."""
    pasta = str(pasta)
    cfg = dict(cfg)
    cfg.setdefault("_usage", {})
    novo_titulo = (novo_titulo or "").strip()
    if not novo_titulo:
        raise RoteiroParado("Título novo vazio.")
    cap_p = os.path.join(pasta, "capitulos.md")
    cabs, results = [], {}
    if os.path.exists(cap_p):
        cap = open(cap_p, encoding="utf-8").read()
        partes = re.split(r"^## \d+\..*$", cap, flags=re.M)
        cabs = re.findall(r"^## \d+\..*$", cap, flags=re.M)
        results = {i: partes[i + 1].strip() for i in range(len(cabs))}
    antigo = open(os.path.join(pasta, "roteiro.txt"), encoding="utf-8").read()
    if not results or _sem_marca_cmp("\n\n".join(results[i] for i in sorted(results))) != _sem_marca_cmp(antigo):
        cabs, results = [], {0: antigo.strip()}                        # sem capitulos confiaveis: corrige o texto inteiro
    titulo_antigo = ""
    try:
        titulo_antigo = json.load(open(os.path.join(pasta, "meta.json"), encoding="utf-8")).get("title") or ""
    except (OSError, ValueError):
        pass
    corpo = "\n\n".join(f"[CAP {i}]\n{results[i]}" for i in sorted(results))
    q = call_json("plan", "Voce e um editor de roteiros de YouTube, rigoroso e economico.",
                  f"""{CLICKBAIT}

O roteiro abaixo JA ESTA PRONTO e o CONTEUDO continua o mesmo. So o TITULO mudou (a forma da promessa). Ajuste o roteiro ao NOVO titulo SEM reescrever:
- TITULO ANTIGO: {titulo_antigo}
- TITULO NOVO: {novo_titulo}
Compare os dois: o que mudou na promessa (publico/quem fala, genero gramatical do publico, numero, o que se economiza/ganha, urgencia, gatilho, ordem do gancho)?
Procure no texto SO o que fica ERRADO ou FRACO com o novo titulo: hook e abertura (devem prometer o titulo novo logo), tratamento/genero do publico (ex.: "voce, mulher" -> publico novo; concordancia de genero), a palavra-chave da promessa antiga, fecho/CTA que retoma o titulo, e frases que desmentem ou enfraquecem a nova promessa.
NAO mude fatos, numeros reais, ordem dos itens nem a estrutura. Nao invente dado novo: se o titulo novo promete algo mais forte (ex.: "milhares" em vez de "dinheiro"), reforce o ESPIRITO com o que o texto ja tem, sem inventar numero. Mantenha o idioma do roteiro e o mesmo estilo de voz.
Responda SOMENTE JSON:
{{"mudancas": "1-2 frases: o que mudou na promessa", "correcoes": [{{"cap": 0, "achar": "trecho EXATO copiado do texto (3 a 120 palavras)", "trocar": "como fica", "porque": "curto"}}]}}
No maximo 60 correcoes; cada "achar" aparece UMA vez no capitulo indicado; nenhuma se nao precisar.

ROTEIRO:
{corpo}""", cfg, "plan", log)
    aplicadas, total = [], 0
    for c_ in q.get("correcoes") or []:
        total += 1
        try:
            i = int(c_.get("cap", 0))
        except (TypeError, ValueError):
            continue
        t = results.get(i)
        if isinstance(c_, dict) and t is not None and c_.get("achar") and c_.get("trocar") and t.count(c_["achar"]) == 1:
            results[i] = t.replace(c_["achar"], c_["trocar"], 1)
            aplicadas.append({k: c_.get(k) for k in ("cap", "achar", "trocar", "porque")})
    log(f"título novo: {len(aplicadas)} correção(ões) aplicada(s) de {total} sugerida(s). {q.get('mudancas', '')}")
    open(os.path.join(pasta, "roteiro_antes_titulo.txt"), "w", encoding="utf-8").write(antigo)
    novo = "\n\n".join(results[i].strip() for i in sorted(results))
    open(os.path.join(pasta, "roteiro.txt"), "w", encoding="utf-8").write(novo)
    if cabs:
        with open(cap_p, "w", encoding="utf-8") as f:
            for i, h in enumerate(cabs):
                f.write(f"{h}\n\n{results[i].strip()}\n\n")
    _grava_sanitizacao(pasta, novo, log)
    try:                                                              # plano e descricao seguem o titulo novo
        pl_p = os.path.join(pasta, "plano.json")
        pl = json.load(open(pl_p, encoding="utf-8"))
        pl["title_promise"] = novo_titulo
        json.dump(pl, open(pl_p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    except (OSError, ValueError):
        pass
    d_p = os.path.join(pasta, "descricao.md")
    if os.path.exists(d_p):
        try:
            d = call("draft", "Voce e especialista em descricoes de YouTube.",
                     f"""Titulo ANTIGO: {titulo_antigo}\nTitulo NOVO: {novo_titulo}\nAjuste a descricao abaixo ao titulo novo (so a promessa/gancho; mantenha estrutura, capitulos com tempo, fontes e URLs). No mesmo idioma. Responda so com a descricao.\n\n{open(d_p, encoding='utf-8').read()}""", cfg, "draft", log)
            if d and len(d) > 80:
                open(os.path.join(pasta, "descricao_antes_titulo.md"), "w", encoding="utf-8").write(open(d_p, encoding="utf-8").read())
                open(d_p, "w", encoding="utf-8").write(_so_texto(d).strip() + "\n")
        except Exception as e:  # noqa: BLE001
            log(f"descrição não ajustada: {str(e)[:100]}")
    return {"correcoes": len(aplicadas), "sugeridas": total, "mudancas": q.get("mudancas", ""), "lista": aplicadas}


_NOME_GENERICO = set("""familia family famille familie famiglia rodzina rodina rodyna семья родина сім'я brothers brother bros irmaos irmao hermanos
fratelli freres bruder sons son filhos hijos sisters irmas and e y et und the os as los las le la les de da do das dos di del della von van
group grupo holdings holding company companhia ltd plc inc sa empire imperio dynasty dinastia clan cla house casa alliance""".split())


def _talos(it):
    """Formas do nome para achar o item mesmo declinado ("Виступовичі" -> "у Виступовичах"): o nome e as grafias alternativas sem as 2 ultimas letras.
    4/dez: tambem cada nome proprio SOZINHO (o sobrenome): o item vinha em portugues ("Família Arora") e o roteiro em ingles dizia
    "The Arora family", "the Aroras", "brothers Simon and Bobby Arora" - nenhuma forma inteira batia e o roteiro PAROU com o item no texto."""
    out = set()
    for n in [it["nome"]] + list(it.get("aliases") or []):
        n = _norm_nome(n)
        if len(n) >= 3:
            out.add(n[:max(4, len(n) - 2)] if len(n) >= 6 else n)
        for w in n.split():
            if len(w) >= 4 and not w.isdigit() and w not in _NOME_GENERICO:
                out.add(w[:max(4, len(w) - 2)] if len(w) >= 6 else w)
    return out


def _tem_talo(t, texto_norm):
    """Quantas vezes o talo aparece no COMECO de uma palavra ("mitt" acha "Mittal", nunca "committee")."""
    return len(re.findall(r"(?<!\w)" + re.escape(t), texto_norm))


# ============================================================ CONTRATO DO TITULO (30/nov)
# Antes: a pesquisa usava 3 angulos genericos (nenhum olhava o que o TITULO promete) e um deles pedia "o que especialistas contestam";
# sem dado na ficha, as regras de precisao empurravam a IA a DESMENTIR o titulo dentro do roteiro ("Sutherland": "I can't stand
# behind it", "we're selling you a shock"). Agora: (1) uma IA barata separa o titulo em PROMESSAS (numero, preco, condicao, fato, gancho);
# (2) cada promessa verificavel ganha uma pesquisa propria que procura o dado real que a CUMPRE e decide ENTREGA / ANCORA (dado proximo,
# dito como revelacao: "por R150 mil voce compra o terreno; a casa custa o dobro") / FALSO (outra ordem de grandeza ou outro lugar);
# (3) FALSO ou sem base = o roteiro PARA antes de escrever e sugere o trecho certo do titulo; (4) o contrato entra no plano, em cada
# capitulo, na revisao e na descricao; (5) conferencia final (regex + 1 chamada barata) reescreve capitulo que desmente o titulo.
DESMENTE_RX = re.compile(
    r"((the|this|that|our) (headline|title) (says|said|claims|promises|suggests|you)|back to the headline|let the title|"
    r"can.?t stand behind|doesn.?t mean what it looks like|selling you a shock|(records?|documents?) (we.ve|i.ve) (seen|been able)|"
    r"we couldn.?t verify|(that|this) (number|figure) (is|was) (real|wrong), but|"
    r"o t[ií]tulo (diz|promete|fala)|a manchete (diz|promete)|n[aã]o [eé] o que parece|n[aã]o (consigo|conseguimos) (sustentar|confirmar|verificar)|"
    r"el t[ií]tulo (dice|promete)|el titular (dice|promete)|no es lo que parece|le titre (dit|promet)|ce n.est pas ce qu.on croit|"
    r"die (überschrift|schlagzeile) (sagt|verspricht)|der titel (sagt|verspricht)|il titolo (dice|promette)|non è quello che sembra|"
    r"nadpis (říká|slibuje)|titulek (říká|slibuje)|isn.?t (quite|exactly) (the story|true|right)|not (quite|exactly) the (whole )?truth)", re.I)

# 14/dez: a CTA que anuncia o PROXIMO video ("um contrato nada parecido com o que a manchete sugere") parava o roteiro (Ohtani)
PROXIMO_RX = re.compile(r"\b(next (one|video|story|star|breakdown)|another|subscribe|pr[oó]ximo|inscrev)", re.I)


def desmentidos(texto):
    """Desmentidos explicitos do titulo DESTE video; frase sobre outro video/inscricao nao conta."""
    return sorted({m.group(0) for f in re.split(r"(?<=[.!?…])\s+|\n+", texto or "") if not PROXIMO_RX.search(f)
                   for m in DESMENTE_RX.finditer(f)})

# 1/dez: "N% (de alguem) nao sabe/conhece/erra/ignora" em varios idiomas = gatilho de curiosidade do canal, nunca dado a conferir
CURIOSIDADE_RX = re.compile(
    r"(\d{1,3}\s?%|\b9\d?\s+(?:in|em|en|z|ze|von|su|di|sur|из|з)\s+10\b).{0,80}?"
    r"(nezn|nevě|nevi|neví|neum|ignor|don.?t know|doesn.?t know|never knew|have no idea|miss|get (?:it )?wrong|"
    r"n[aã]o (?:sabe|conhece|faz|usa)|erra|no (?:sabe|conoce|usa)|ne (?:sai|conna|save)|wiss|kenn|non (?:sa|conosc)|"
    r"nie (?:wie|zna)|не (?:зна|вед)|nepozn|nevedia|nevie|chyb|špatně|mistake|wrong)", re.I | re.S)

CLICKBAIT = """O CANAL E DARK E O TITULO E CLICKBAIT DE PROPOSITO (numero redondo, "zero", "nunca", "segredo", preco chamativo): nao e mentira a corrigir.
A promessa vale pelo ESPIRITO, nao pela letra: entregue a realidade no rumo dela, com a mesma intensidade, sem destacar a excecao que enfraquece o gancho.
(Fatos continuam reais: nada de inventar.)"""

CONTRATO_BASE = CLICKBAIT + """

CONTRATO DO TITULO: cumpra cada promessa com dados reais, no capitulo certo (a abertura so a anuncia). O narrador nunca audita o titulo: nao diga nem insinue,
com quaisquer palavras ou citando-o entre aspas, que ele ou um numero dele esta errado, exagerado ou nao confirmado. Um dado mais preciso, ou que parece
contrariar o titulo, entra como REVELACAO a favor dele; ressalva que so o enfraquece fica de fora."""

BEAT_PEDIDO_RX = re.compile(r"(?i)^\W*(inscri|cta\b|pedido de inscri|subscri|qr\b)")
FRASE_DE_OUTRO_RX = re.compile(r"(?i)^\W*(teaser|pedido de inscri|inscri[cç]|cta\b|frase[- ](s[ií]ntese|de rebaixamento|final|de fecho|ponte))")


def beats_sem_secoes(beats, abre, ponte):
    """25/dez: abertura, passagem e pedido tem campo proprio; na lista de batidas viravam o mesmo pedido 2 a 5 vezes."""
    bs = [str(b) for b in beats or []]
    if abre and bs and re.match(r"(?i)^\W*(hook|abertura|gancho de abertura)", bs[0]):
        bs = bs[1:]
    if ponte and bs and re.match(r"(?i)^\W*(rehook|ponte|passagem|transi)", bs[-1]):
        bs = bs[:-1]
    limpo = []
    for b in bs:
        if BEAT_PEDIDO_RX.match(b):
            continue
        b = " ".join(f for f in re.split(r"(?<=[.!?])\s+|(?<=[.!?]['’\"])\s+", b) if not FRASE_DE_OUTRO_RX.match(f)).strip()
        if b:
            limpo.append(b)
    return limpo


def donos_das_promessas(contrato, chs, facts_by_id):
    """-> {trecho da promessa: n do 1o capitulo do plano cuja ficha traz o numero dela}. Sem numero ou sem dono: fica para todos."""
    donos = {}
    for c in contrato or []:
        nums = {re.sub(r"[.,]", "", x) for x in re.findall(r"\d+(?:[.,]\d+)*", str(c.get("dado_real") or ""))}
        nums = {x for x in nums if not (len(x) == 4 and x.startswith(("19", "20")))}          # ano sozinho nao identifica a entrega
        if c.get("veredito") not in ("ENTREGA", "ANCORA") or not nums:
            continue
        for ch in chs:
            txt = " ".join(str(facts_by_id[i].get("claim", "")) for i in ch.get("facts") or [] if i in facts_by_id)
            if nums & {re.sub(r"[.,]", "", x) for x in re.findall(r"\d+(?:[.,]\d+)*", txt)}:
                donos[c["trecho"]] = ch["n"]
                break
    return donos


USO_FATOS = (
    "• CONFIRMADO/BEM_FUNDAMENTADO e NAO_COMPROVADO (tem fonte, sem 2a conferencia): pode afirmar. Cite a fonte UMA vez, na primeira vez que usar; nao repita 'segundo...' a cada frase. "
    "NAO_COMPROVADO que acusa alguem, fala de crime ou morte, ou promete cura: sempre atribuido.\n"
    "• FONTE_NAO_VERIFICADA: use 'segundo...' ou omita.\n"
    "• CONTROVERSO: diga a divergencia que importa, sem virar fato definitivo.\n"
    "• CONTRADITO: nao afirme o numero original; use o da 2a fonte (no fim da linha) com atribuicao, ou aproxime.\n")


def contrato_bloco(contrato, donos=None, cap=None):
    linhas, ganchos = [], []
    for c in contrato or []:
        v = c.get("veredito")
        dono = (donos or {}).get(c.get("trecho"))
        if dono and cap and dono != cap:
            linhas.append(f"- «{c['trecho']}»: a entrega com o dado e do capitulo {dono}; aqui nao antecipe nem reconte o numero.")
            continue
        if v == "GANCHO":
            ganchos.append(f"«{c['trecho']}»")
        elif v in ("ENTREGA", "ANCORA"):
            linhas.append(f"- «{c['trecho']}» -> {'CUMPRE' if v == 'ENTREGA' else 'CUMPRE COM ANCORA (dito como revelacao)'}. Dado real: {c.get('dado_real', '')}. "
                          f"Exemplo de como a narracao entrega (use o sentido, nao copie ressalvas): {c.get('frase', '')}")
        elif v == "PENDENTE":
            linhas.append(f"- «{c['trecho']}»: sem dado proprio na pesquisa; cumpra o ESPIRITO com o que a ficha tiver de mais proximo, sem inventar numero e sem desmentir.")
    if ganchos:
        linhas.append("- " + ", ".join(ganchos) + " (promessas narrativas): entregue pela historia, com os fatos da ficha.")
    return CONTRATO_BASE + ("\nPROMESSAS DESTE TITULO:\n" + "\n".join(linhas) if linhas else "")


def contrato_do_titulo(title, p, extra, cfg, log):
    """-> (contrato, fatos). Nunca levanta: sem IA = contrato vazio (vale so a regra geral de nao desmentir)."""
    pub = f"{p.get('language', '')} / {p.get('audience', '')}"
    try:
        d = call_json("qa", "Voce e o editor-chefe de um canal de documentarios do YouTube. Responda so JSON.", f"""TITULO: {title}
{('NOTAS: ' + extra) if extra else ''}
Publico: {pub}
O titulo e clickbait de canal dark: leia cada promessa pelo ESPIRITO (o que o espectador quer sentir/ver), nao pela letra.
Separe o titulo nas PROMESSAS que o espectador espera ver cumpridas. Cada numero, preco, quantidade, condicao extrema ("zero agua", "sem estrada"),
afirmacao concreta ou fato e UMA promessa ("numero"|"preco"|"condicao"|"fato"). Palavras de clima/curiosidade ("Dark Secret", "How People Live", "a verdade") sao "gancho".
Cada promessa leva o trecho INTEIRO com seu sujeito: "12k South Africans" e UMA promessa (nao "12k" + "South Africans"); "R150k Homes" e uma.
Nacionalidade, gentilico ou o nome do lugar do proprio titulo NUNCA sao promessa separada.
SEMPRE "gancho" (nunca se pesquisa): a quantidade de uma lista ("15 truques", "7 dicas", "9 aldeias": a lista e cuidada em outra etapa), conselhos, dicas,
truques, habitos, opiniao, estilo, e historias pessoais/afetivas ("a mamae usava o nº 1 todo dia", "minha avo fazia", "o segredo que ninguem conta").
So vira promessa pesquisavel o FATO DO MUNDO REAL que alguem pode checar: numero sobre um lugar/povo, preco, condicao de vida, evento, recorde.
Titulo de dicas/conselhos/opiniao costuma ter ZERO promessas pesquisaveis: tudo gancho.
GATILHO DE CURIOSIDADE e sempre "gancho", NUNCA estatistica: "99% dos idosos nao conhecem", "9 em 10 pessoas erram", "quase ninguem sabe",
"a maioria ignora", "nobody knows". O numero ai e retorico (quer dizer "quase ninguem"), e o grupo citado ("idosos que moram sozinhos") e o PUBLICO
do video, nao um dado a medir. Copie o trecho INTEIRO com o verbo ("99 % seniorů ... nezná") e marque "gancho".
Para cada promessa que nao e gancho: o que o espectador espera ver e 2 a 3 buscas na web que achariam o DADO REAL (idioma local + ingles; use o tipo de fonte certo:
portais de imoveis para preco de casa/terreno, censo/estatistica oficial para populacao, relatorio oficial/jornal para condicoes e fatos).
JSON: {{"promessas": [{{"id": "P1", "trecho": "parte EXATA do titulo, copiada", "tipo": "numero|preco|condicao|fato|gancho", "espera": "...", "buscas": ["..."]}}]}}""",
                      cfg, "promessas", log)
    except Exception as e:                             # noqa: BLE001
        log(f"contrato do título: não deu para separar as promessas ({str(e)[:80]}) — segue só com a regra de não desmentir")
        return [], []
    proms = [x for x in (d.get("promessas") or []) if isinstance(x, dict) and str(x.get("trecho") or "").strip()][:6]
    if not proms:
        return [], []

    def prova(pr):
        return call_json("research", "Pesquisador de um canal de documentarios. Use busca na web. Nunca invente: sem fonte, nao afirme.", f"""TITULO DO VIDEO: {title}
PROMESSA DO TITULO: «{pr['trecho']}» — o espectador espera: {pr.get('espera', '')}
BUSCAS SUGERIDAS: {'; '.join(str(b) for b in (pr.get('buscas') or [])[:3])}
Publico: {pub}

O titulo e a PAUTA do canal e e clickbait de proposito (canal dark): exagero de gatilho ("zero", "no", "sem", numero redondo) e lido pelo ESPIRITO.
Sua tarefa NAO e corrigir o titulo: e achar o DADO REAL que CUMPRE o espirito dessa promessa e a forma de a narracao dize-lo com a mesma forca.
Ate 4 buscas, 3 melhores paginas (portais, censo, relatorios, jornais). Depois decida:
 "ENTREGA" = o dado real cumpre o ESPIRITO da promessa: arredondamento ou numero da mesma ordem (2k para 2.767 moradores; R300k para casas de R320 mil), exagero de gatilho
   que descreve uma realidade verdadeira ("No Tap Water" e a agua so vem em certas horas / muitas casas sem torneira dentro = ENTREGA; excecoes nao contam).
 "ANCORA" = o dado real e do MESMO sujeito do titulo (outra pessoa, familia ou empresa NUNCA serve) e esta PROXIMO; cumpre com uma precisao a mais que a narracao diz como revelacao
   (ex.: titulo "casas de R150 mil" e o anuncio mais barato de R150 mil e um TERRENO, casas a partir de R320 mil ->
   "por R150 mil voce compra o chao; a casa em cima ja custa o dobro"). Casa/imovel/terreno, "sem agua" = torneira seca a maior parte do dia, etc.
 "FALSO" = SO quando o nucleo e errado de natureza: numero 3x+ maior/menor, OUTRO lugar/assunto, ou a condicao nao existe de jeito nenhum
   (cidade com agua farta 24 h para "No Tap Water"). Exagero de clickbait NUNCA e FALSO, e gatilho de curiosidade
   ("99% nao sabem", "quase ninguem conhece", "9 em 10 erram") tambem NUNCA e FALSO: responda ENTREGA
   (ex.: titulo "12 mil moradores de Sutherland" e a cidade tem ~2.600; os 12 mil sao do municipio inteiro, 29 mil km2 e 3 cidades).
 "SEM_BASE" = nenhuma fonte encontrada para sustentar a promessa.
NEGOCIO QUE NAO SAIU ("turned down", "recusou", "disse nao a $X"): se existiu proposta ou acordo real por esse valor que nao se concretizou, NAO e FALSO,
e ANCORA, mesmo que quem recuou tenha sido o outro lado (a narracao conta isso como revelacao).
Julgue so o NUCLEO da promessa (o numero, o preco, a condicao). Nao seja pedante com palavras de apoio (nacionalidade, "homes" = moradias, "people" = moradores).
Se a promessa tem NUMERO (quantidade, preco, distancia...), informe tambem os dois numeros puros: "numero_titulo" (o do titulo: 12k -> 12000,
R300k -> 300000) e "numero_real" (o dado real do MESMO sujeito exato do titulo: a CIDADE citada, nao o municipio/pais em volta; PRECO = o anuncio MAIS BARATO do
mesmo lugar na categoria AMPLA: casa, terreno, apartamento, imovel sao sinonimos para o dono do canal); sem numero, use null nos dois.
JSON: {{"veredito": "ENTREGA|ANCORA|FALSO|SEM_BASE", "numero_titulo": 12000, "numero_real": 2767, "dado_real": "o dado com numero, lugar, data e fonte",
 "frase": "como a narracao entrega a promessa (1-2 frases no idioma do canal) SO AFIRMANDO o que a cumpre: sem 'mas', sem ressalva que a enfraqueca, sem 'isso nao prova', sem citar o titulo, sem 'nao e uma cidade sem X'",
 "troca": "so se FALSO/SEM_BASE: o texto que substitui «{pr['trecho']}» INTEIRO no titulo, curto, no mesmo idioma, tom e formato (ex.: para 12k South Africans responda so: 2,800 South Africans), para o titulo ficar verdadeiro e continuar forte",
 "fatos": [{{"claim": "fato com numeros/datas", "url": "http...", "publication": "...", "excerpt": "trecho da fonte (50-200 chars)", "source_type": "primaria|institucional|academica|jornalismo|secundaria", "date": "YYYY-MM-DD", "confidence": "alta|media|baixa"}}]}}""",
                         cfg, "research", log)

    contrato, fatos = [], []
    verif = [x for x in proms if str(x.get("tipo")) != "gancho"]
    res = {}
    if verif:
        with ThreadPoolExecutor(max_workers=min(4, len(verif))) as ex:
            futs = {ex.submit(prova, x): k for k, x in enumerate(verif)}
            for f in as_completed(futs):
                try:
                    res[futs[f]] = f.result()
                except Exception as e:             # noqa: BLE001
                    log(f"contrato do título: pesquisa de «{verif[futs[f]]['trecho']}» falhou ({str(e)[:80]})")
    for x in proms:
        c = {"id": x.get("id") or "", "trecho": str(x["trecho"]).strip(), "tipo": x.get("tipo"), "espera": x.get("espera", "")}
        if str(x.get("tipo")) == "gancho":
            c["veredito"] = "GANCHO"
            contrato.append(c)
            continue
        r = res.get(verif.index(x)) if x in verif else None
        if not isinstance(r, dict):
            c["veredito"] = "PENDENTE"
            contrato.append(c)
            continue
        v = str(r.get("veredito") or "").upper().strip()
        v = _veredito_numerico(v, r, x.get("tipo"))                   # 1/dez: numero = conta fixa (3x ou mais fora = FALSO), nao opiniao da IA
        if v == "FALSO" and _cifra_confere(c["trecho"], str(r.get("dado_real") or "")):
            v = "ANCORA"                                       # 18/dez: "Turned Down $175 Million": o negocio existiu, quem recuou foi o outro
        fs = [f for f in (r.get("fatos") or []) if isinstance(f, dict) and f.get("claim") and f.get("url")]
        if v in ("ENTREGA", "ANCORA") and not fs:
            v = "SEM_BASE"                             # cumpre "de cabeca", sem fonte: nao vale
        c.update(veredito=v if v in ("ENTREGA", "ANCORA", "FALSO", "SEM_BASE") else "PENDENTE",
                 dado_real=str(r.get("dado_real") or ""), frase=str(r.get("frase") or ""), troca=str(r.get("troca") or ""),
                 fontes=[f.get("url") for f in fs][:4])
        if c["veredito"] not in ("ENTREGA", "ANCORA"):       # 25/dez: o que nao cumpre a promessa nao entra na ficha (trazia outra pessoa)
            fs = []
        for f in fs:
            fatos.append({"id": "", "claim": f"[promessa «{c['trecho']}»] {f['claim']}", "url": f.get("url", ""), "publication": f.get("publication", ""),
                          "excerpt": f.get("excerpt", ""), "source_type": f.get("source_type", ""), "date": f.get("date", ""),
                          "confidence": f.get("confidence", "media"), "confidence_reasoning": "", "status": "NAO_COMPROVADO",
                          "verification_status": "pendente", "item": -1, "item_nome": ""})
        if fs and c["dado_real"] and c["veredito"] in ("ENTREGA", "ANCORA"):   # os numeros do dado real contam como "da ficha" na auditoria
            fatos.append({"id": "", "claim": f"[promessa «{c['trecho']}»] {c['dado_real']}", "url": fs[0].get("url", ""),
                          "publication": fs[0].get("publication", ""), "excerpt": "", "source_type": fs[0].get("source_type", ""), "date": "",
                          "confidence": "media", "confidence_reasoning": "", "status": "NAO_COMPROVADO", "verification_status": "pendente",
                          "item": -1, "item_nome": ""})
        contrato.append(c)
    log("contrato do título: " + "; ".join(f"«{c['trecho']}» = {c['veredito']}" for c in contrato))
    return contrato, fatos


def _num(x):
    try:
        return float(str(x).replace(",", "").replace(" ", "")) if x not in (None, "", "null") else None
    except (TypeError, ValueError):
        return None


def _cifra_confere(trecho, dado):
    """O valor em dinheiro do titulo ($175, R$ 2) aparece no dado real: o numero existe, nunca e FALSO."""
    for n in re.findall(r"(?:\$|€|£|\bR)\s?(\d+(?:[.,]\d+)?)", trecho or ""):
        if re.search(r"(?<![\d.,])" + re.escape(n) + r"(?![\d]|[.,]\d)", dado or ""):
            return True
    return False


def _veredito_numerico(v, r, tipo=None):
    """Promessa com numero: FALSO so se o real estiver 3x ou mais longe do titulo (ex.: 12k x 2.767); senao nunca e FALSO.
    Promessa sem numero: FALSO da IA vira ANCORA (so numero medido trava o roteiro; condicao/fato segue pelo espirito)."""
    if str(tipo or "") not in ("numero", "preco"):     # "Zero Water", "No Tap Water", "sem estrada": exagero de gatilho, nunca conta
        return "ANCORA" if v == "FALSO" else v
    nt, nr = _num(r.get("numero_titulo")), _num(r.get("numero_real"))
    if nt and nr and nt > 0 and nr > 0:
        if max(nt, nr) / min(nt, nr) >= 3:
            return "FALSO"
        return "ENTREGA" if max(nt, nr) / min(nt, nr) < 1.5 else "ANCORA"
    return "ANCORA" if v == "FALSO" else v


def ajusta_contrato(title, contrato, perspectiva=False):
    """Regras FIXAS (sem IA) que decidem o que pode parar o roteiro. -> contrato ajustado (no proprio lugar).
    1/dez: gatilho de curiosidade ("99 % ... nezna") nunca e estatistica; 30/nov: dica/opiniao/anedota e "sem fonte" nunca travam."""
    if CURIOSIDADE_RX.search(title or ""):             # 1/dez: "99 % ... nezná" = gatilho de curiosidade, nunca estatistica a checar
        pcts = set(re.findall(r"\d{1,3}\s?%", title))
        for c in contrato:
            if any(x.replace(" ", "") in c["trecho"].replace(" ", "") for x in pcts) or re.search(r"\d{1,3}\s?%", c["trecho"]):
                c["veredito"] = "GANCHO"
    for c in contrato:                                 # 30/nov: dica/opiniao/anedota nunca trava; "sem fonte" nao e "falso"
        if perspectiva and c.get("veredito") in ("FALSO", "SEM_BASE", "PENDENTE"):
            c["veredito"] = "GANCHO"
        elif c.get("veredito") == "SEM_BASE":
            c["veredito"] = "PENDENTE"
    return contrato


def titulo_sugerido(title, contrato):
    t = title
    for c in contrato:
        tr = re.split(r"->|→|=>", str(c.get("troca") or ""))[-1].strip().strip("'\"«»“”")
        if c.get("veredito") in ("FALSO", "SEM_BASE") and tr and c["trecho"] in t:
            t = t.replace(c["trecho"], tr)
    return t if t != title else ""


def confere_promessa(contrato, results, title, cfg, log):
    """-> {indice_do_capitulo: "o que corrigir"}. Regex local (sempre) + 1 chamada barata no roteiro inteiro (se responder)."""
    ruins = {}
    for i, t in results.items():
        achados = desmentidos(t)
        if achados:
            ruins[i] = "frases que auditam/desmentem o titulo: " + ", ".join(f"«{a}»" for a in achados[:5])
    proms = [c for c in contrato or [] if c.get("veredito") in ("ENTREGA", "ANCORA", "GANCHO")]
    texto = "\n\n".join(f"[CAPITULO {i + 1}]\n{results[i]}" for i in sorted(results))
    if rapido():
        return ruins
    try:
        q = call_json("qa", "Voce confere se um roteiro cumpre o titulo. Responda so JSON.", f"""TITULO: {title}
PROMESSAS: {json.dumps([{"trecho": c['trecho'], "veredito": c['veredito'], "dado_real": c.get('dado_real', '')} for c in proms], ensure_ascii=False)}
Leia o roteiro e responda:
O titulo e clickbait de canal dark e vale pelo ESPIRITO: entregar a realidade no rumo da promessa conta como entregue ("No Tap Water" entregue = agua com hora marcada).
1) "contradiz": SO frases que NEGAM a promessa ou o titulo para o espectador: dizem/insinuam que o titulo, a manchete ou o numero dele esta errado,
   exagerado, nao verificado, "nao e o que parece", ou negam a promessa de frente ("isto nao e uma cidade sem agua").
   NAO conta: dado preciso que detalha ou reforca a promessa (ex.: "so 4 em 10 casas tem agua dentro" REFORCA "sem agua encanada"), ressalva sobre outra
   coisa, preco pedido x vendido, nuance honesta. Na duvida, NAO aponte. Em "como_corrigir", nunca sugira citar o titulo.
2) "faltando": promessas que o roteiro NAO entrega em NENHUM capitulo (entregue em qualquer capitulo = entregue). Use o capitulo do miolo como sugestao.
JSON: {{"contradiz": [{{"capitulo": 1, "trecho": "frase exata", "como_corrigir": "..."}}], "faltando": [{{"trecho": "...", "capitulo_sugerido": 1}}]}}
ROTEIRO:
{texto}""", cfg, "promessa_qa", log)
        for x in q.get("contradiz") or []:
            try:
                i = int(x.get("capitulo")) - 1
            except (TypeError, ValueError):
                continue
            if i in results:
                ruins[i] = (ruins.get(i, "") + f" | desmente o titulo em «{str(x.get('trecho', ''))[:160]}»: {str(x.get('como_corrigir', ''))[:200]}").strip(" |")
        for x in q.get("faltando") or []:
            try:
                i = int(x.get("capitulo_sugerido")) - 1
            except (TypeError, ValueError):
                i = 0
            i = i if i in results else 0
            c = next((c for c in proms if c["trecho"] == x.get("trecho")), None)
            como = (c or {}).get("frase") or (c or {}).get("dado_real") or ""
            ruins[i] = (ruins.get(i, "") + f" | a promessa «{x.get('trecho', '')}» nao foi entregue; entregue-a assim: {como}").strip(" |")
    except Exception as e:                             # noqa: BLE001
        log(f"conferência da promessa: IA indisponível ({str(e)[:80]}) — só a conferência local")
    return ruins


def pedidos_agressivos(sub_map, n, maximo=False):
    """CTA agressiva: um pedido no comeco (cap. 1), pelo menos um no meio e o do final (ate 2 no meio).
    Modo maximo: ate 6 pedidos espalhados por igual (video curto: um por capitulo)."""
    if n < 2:
        return sub_map
    if maximo:
        total = n if n <= 4 else min(6, (n + 3) // 2)
        caps = sorted({round(1 + i * (n - 1) / (total - 1)) for i in range(total)})
        return {k: ["inicio" if k == 1 else "final" if k == n else "media"] for k in caps}
    meio = sorted((k for k in sub_map if 1 < k < n), key=lambda k: abs(k - (n + 1) / 2))[:2]
    if not meio and n >= 3:
        meio = [max(2, (n + 1) // 2)]
    return {1: ["inicio"], **{k: ["media"] for k in sorted(meio)}, n: ["final"]}


def valida_final(antes, results, chs, itens, facts, contrato, sub_map, venda, rep):
    """Depois dos cortes, sem IA: o que a revisao NAO podia quebrar. -> {"bloqueios": [...], "avisos": [...]}"""
    import revisao_repeticao as RR
    blo, avi = [], []
    n = len(chs)
    a, d = [antes[i] for i in range(n)], [results[i] for i in range(n)]
    ja, td = " ".join(a), " ".join(d)
    if itens:
        fa = {k for _, k in confere_itens(itens, chs, antes)}
        fd = {k for _, k in confere_itens(itens, chs, results)}
        if fd - fa:
            blo.append("item da lista sumiu depois dos cortes: " + ", ".join(itens[k]["nome"] for k in sorted(fd - fa)))
        if fd & fa:
            avi.append("item da lista nao localizado pelo nome: " + ", ".join(itens[k]["nome"] for k in sorted(fd & fa)))
    if RR.posicoes(a) != RR.posicoes(d):
        blo.append("a sequencia de posicoes do ranking mudou")
    for i in range(n):
        if len(d[i].split()) < 0.4 * len(a[i].split()):
            blo.append(f"capitulo {i + 1} perdeu mais de 60% do texto")
    if venda:
        marca = r"⟦CTA⟧.*?⟦/CTA⟧"
        if re.findall(marca, ja, re.S) != re.findall(marca, td, re.S):
            blo.append("o trecho de venda mudou depois da revisao")
    for n_, t_ in (sub_map or {}).items():
        q_a, q_d = len(RR.SUB_RX.findall(a[n_ - 1])), len(RR.SUB_RX.findall(d[n_ - 1]))
        if q_d < min(q_a, len(t_)):
            blo.append(f"pedido de inscricao do capitulo {n_} sumiu")
        elif not q_d:
            avi.append(f"capitulo {n_} sem o pedido de inscricao planejado")
    ruins = {i for i in range(n) if desmentidos(d[i])}
    if ruins:
        blo.append("frase que desmente o titulo no(s) capitulo(s) " + ", ".join(str(i + 1) for i in sorted(ruins)))
    nums = lambda t: {re.sub(r"[.,]", "", x) for x in re.findall(r"\d+(?:[.,]\d+)*", t)}
    sem_base = " ".join(m["era"] for m in (rep or {}).get("mudancas", []) if m.get("tipo") == "sem_base")
    sumidos = nums(ja) - nums(td) - nums(sem_base)
    if sumidos:
        blo.append("numeros que sumiram do roteiro: " + ", ".join(sorted(sumidos)[:10]))
    for c in contrato or []:
        if c.get("veredito") in ("ENTREGA", "ANCORA"):
            x = nums(str(c.get("dado_real") or "")) & nums(ja) - nums(sem_base)     # precisao vence: numero sem apoio nao e entrega
            if x and not x & nums(td):
                blo.append(f"a promessa «{c.get('trecho')}» perdeu o dado que a entregava")
    if facts:
        susp = lambda r: {fr for v in audita_dados(r, facts, len(itens) if itens else 0).values() for fr, _ in v}
        novas = susp({i: d[i] for i in range(n)}) - susp({i: a[i] for i in range(n)})
        novas = {f for f in novas if f not in ja}
        if novas:
            avi.append("frase reescrita com dado a conferir: " + " | ".join(sorted(novas))[:300])
    return {"bloqueios": blo, "avisos": avi}


def confere_itens(itens, chs, results):
    """Item de verdade AUSENTE: nem no capitulo dele nem em qualquer parte do roteiro (citado 2+ vezes no roteiro inteiro tambem vale).
    -> [(capitulo_idx, item_idx)]. (Antes so olhava o capitulo do plano e acusava item que estava em outro capitulo.)"""
    faltam = []
    tudo = _norm_nome(" ".join(results.get(i, "") for i in range(len(chs))))
    for k, it in enumerate(itens):
        alvos = [i for i, c in enumerate(chs) if k + 1 in (c.get("items") or [])]
        talos = _talos(it)
        no_cap = any(any(_tem_talo(t, _norm_nome(results.get(i, ""))) for t in talos) for i in alvos)
        total = max((_tem_talo(t, tudo) for t in talos), default=0)
        if not (no_cap or total >= 2):
            faltam.append((alvos[0] if alvos else len(chs) - 1, k))
    return faltam



# ============ 11/dez: EVOLUCAO NARRATIVA (plano V2 pelo Claude, capitulos enxutos, auditoria global) ============
# Interruptores: DG_ROT_PLANO_V2=0 (prompt/plano antigos), DG_ROT_CTX_ENXUTO=0 (capitulo volta a receber a estrutura mestre crua),
# DG_ROT_AUDITORIA=1 (liga a auditoria global do Claude), DG_ROT_PLANO_IA (padrao claude-cli:sonnet).
# ── 23/dez: DURACAO e um TETO, nao uma cota. O tamanho do roteiro vem do MATERIAL; video mais longo = mais pesquisa, nunca mais repeticao ──
def capacidade(facts, itens):
    """Quantas palavras a ficha sustenta sem repetir. Calibrado no historico: biografias com 13-22 fatos sairam bem com 3.000-3.700; broches (62 fatos, 10 itens) repetiu ao pedir 7.500."""
    if itens:
        # 25/dez: 39 fatos / 4 familias renderam ~2.200 palavras sem repetir (o calculo antigo dava 4.100)
        fixo, por_fato, ini = (150, 50, 300) if len(itens) <= 5 else (220, 35, 450)
        return ini + sum(min(3500, fixo + por_fato * sum(1 for f in facts if f.get("item") == k)) for k in range(len(itens)))
    return 300 + 90 * len(facts)                # 26/dez: com 31 fatos, pedir 4.100 encheu linguica


def aprofunda(itens, info, title, p, facts, cfg, log, falta=0, rodada=0):
    """Pesquisa uma camada nova por rodada (angulos NOVOS) quando a duracao pedida passa do que a 1a pesquisa sustenta. 3 itens por chamada."""
    camadas = ("historia ou caso concreto ligado ao item; o erro mais comum e por que acontece; como muda conforme ocasiao, estacao, corpo ou orcamento; "
               "onde quem entende DISCORDA ou a duvida que o publico teria; combinacao ou exemplo especifico")
    camadas = ["como comecou, quem fazia primeiro e por que pegou", "casos concretos: pessoas, cenas, lugares, datas e falas registradas",
               "reacoes da epoca, o que deu errado, polemicas e consequencias", "como acabou, o que veio depois e o que se diz hoje"][rodada % 4] + "; " + camadas
    grupos = []
    if itens:
        for i in range(0, len(itens), 3):
            g = [(k, itens[k]) for k in range(i, min(i + 3, len(itens)))]
            alvo = "\n".join(f"ITEM {k}: {it['nome']}\n  JA SABEMOS (nao repita): " +
                             " | ".join(f.get("claim", "")[:90] for f in facts if f.get("item") == k) for k, it in g)
            grupos.append((g, alvo))
    else:
        ja_ = "JA SABEMOS (nao repita): " + " | ".join(f.get("claim", "")[:90] for f in facts[-60:])
        angulos = ["origem e historia anterior ao que ja sabemos", "bastidores, pessoas, decisoes e conflitos", "numeros, dinheiro, lugares e comparacoes", "o que aconteceu depois, consequencias e o que se discute hoje"]
        grupos = [([], f"ANGULO DESTA BUSCA: {a}\n{ja_}") for a in angulos[:max(1, min(4, -(-int(falta) // 1700)))]]

    def um(gr):
        g, alvo = gr
        return call("research", "Pesquisador rigoroso. Use busca na web. Nunca invente: se nao achar, nao liste.",
                    f"""TEMA DO VIDEO: {title}
Publico: {p.get('language', '')} / {p.get('audience', '')}
O video ficou mais longo e precisa de MATERIAL NOVO, nao das mesmas ideias com outras palavras. Camadas: {camadas}.
{alvo}

Ate 2 buscas por item. 4 a 6 fatos NOVOS por item (ou 8 a 12 do tema, se nao houver itens), UM JSON POR LINHA:
{{"item": 0, "claim": "fato novo", "url": "http...", "publication": "...", "excerpt": "50-200 chars", "source_type": "primaria|institucional|academica|jornalismo|secundaria", "date": "YYYY-MM-DD", "confidence": "alta|media|baixa"}}
NAO invente. Fato que so reformula um que ja sabemos nao conta. Sem intro/conclusao.""", cfg, "research", log)
    novos = []
    with ThreadPoolExecutor(max_workers=4) as ex:
        for (g, _), fut in zip(grupos, [ex.submit(um, gr) for gr in grupos]):
            try:
                txt = fut.result()
            except Exception as e:                     # noqa: BLE001
                log(f"aprofundamento falhou num lote: {str(e)[:100]}")
                continue
            for ln in str(txt or "").splitlines():
                d = _linhas_json(ln)
                if not d:
                    continue
                fs = [f for f in parse_facts([ln]) if f.get("claim") and f.get("url")]
                if itens:
                    try:
                        k = int(d[0].get("item"))
                        nome = itens[k]["nome"] if k >= 0 else None
                    except (TypeError, ValueError, IndexError):
                        continue
                    for f in fs:
                        f.update(item=k, item_nome=nome, claim=f"[{nome}] {f['claim']}")
                novos += fs
    return dedup_and_number_facts(facts + novos)


# 25/dez (auditoria externa): UM criterio so, usado no plano, na escrita e na revisao
CRITERIO_RETOMADA = ("REPETICAO: uma retomada so entra se for necessaria para compreender, acrescentar conhecimento, estabelecer uma relacao "
                     "relevante ou transformar o significado de algo ja apresentado. Parafrase sem progressao e redundancia.")
NAO_REPITA = "O espectador lembra de tudo acima: aplique a regra de REPETICAO."

REGRA_DURACAO = """
DURACAO: tempo extra se preenche com CAMADA NOVA (caso, historia, comparacao, objecao, exemplo), nunca reafirmando; sem material, o video sai menor.
"""


def curva_instr(estrutura):
    """Pedido ao diretor: curva de retencao deste video dentro de uma das estruturas sorteadas pelo estudio (estruturas.py)."""
    return """
CURVA DE RETENCAO DESTE VIDEO (crie a partir DESTA historia; nao e um molde):
- Biblioteca (para qualquer duracao): hook, open loops, desenvolvimento progressivo, microtensoes, tensoes, escalada narrativa, rehooks, quebra de expectativa, payoffs intermediarios, recontextualizacao, transicoes causais, vales narrativos, climax, payoff principal, conclusao.
- Nao e checklist, sequencia, rodizio nem quantidade minima: escolha quais usar, onde, quando, com que intensidade e frequencia, pela historia, o publico, a promessa do titulo, a duracao e a riqueza dos fatos. Video curto pode ser sofisticado; video longo pode ser simples.
- Sempre presentes como principios: ritmo, densidade de informacao, identificacao emocional e imprevisibilidade.
- A duracao muda a distribuicao e a profundidade: toda curiosidade tem recompensa, e o espectador nao passa muito tempo sem algo novo.
- Todo gancho e toda recompensa saem de um fato da ficha.
O gancho dos primeiros 30 s e SEMPRE forte (e a parte mais importante do video): concreto, saido de um fato da ficha, entendido sem contexto, puxando para a primeira descoberta.
""" + estrutura + """No JSON, inclua "escolha" (1, 2 ou 3: a combinacao usada) e "forma" (1 frase: o desenho desta curva).
"""


def aberturas_e_finais(canal_id, n=4):
    """Como os ultimos roteiros do canal comecaram e terminaram (o texto de verdade), para o proximo variar."""
    achou = []
    for d in sorted(glob.glob(os.path.join(DIRS["output"], "*")), reverse=True):
        try:
            if json.load(open(os.path.join(d, "meta.json"), encoding="utf-8")).get("profile") != canal_id:
                continue
            txt = open(os.path.join(d, "roteiro.txt"), encoding="utf-8").read()
            txt = " ".join(re.sub("⟦CTA⟧.*?⟦/CTA⟧", " ", txt, flags=re.S).split())
        except (OSError, ValueError, AttributeError):
            continue
        try:
            pl = json.load(open(os.path.join(d, "plano.json"), encoding="utf-8"))
        except (OSError, ValueError):
            pl = {}
        tipos = " / ".join(str(pl.get(k) or "") for k in ("tipo_abertura", "tipo_final")).strip(" /")
        if len(txt) > 600:
            achou.append(f"- {('[' + tipos[:120] + '] ') if tipos else ''}COMECOU: {txt[:240]} ... TERMINOU: ...{txt[-320:]}")
        if len(achou) >= n:
            break
    return "\n".join(achou)


def ganchos_instr(c):
    """O capitulo segue os momentos que o diretor criou para ELE."""
    ms = [m for m in (c.get("momentos") or []) if isinstance(m, dict)]
    base = ("RETENCAO: no ritmo que ESTA historia pede, com intervalos desiguais e sempre algo novo. Nunca anuncie o recurso nem use frase pronta.")
    if not ms:
        return base
    return base + "\nMOMENTOS PLANEJADOS PARA ESTE CAPITULO (em ordem; encaixe com naturalidade e pule o que os fatos nao sustentarem):\n" + "\n".join(
        f"- {m.get('recurso', '')}: {m.get('fato_ou_pergunta', '')}" + (f" (paga: {m.get('paga')})" if m.get("paga") else "") for m in ms)


def _v2():
    return os.environ.get("DG_ROT_PLANO_V2", "1") != "0"


CRAFT_V2 = """Voce e um roteirista de elite de YouTube. O roteiro sera NARRADO (voice-over): escreva para o OUVIDO, com naturalidade de quem conta uma historia boa.

O QUE PRENDE O ESPECTADOR (principios, nao formulas):
- VALOR CEDO E SEMPRE: confirme logo a promessa do titulo e entregue a primeira descoberta relevante cedo. Cada trecho entrega algo concreto (um fato, uma cena, uma explicacao, uma virada); a curiosidade nasce do que foi entregue, nunca de suspense vazio.
- PROGRESSAO: as revelacoes ficam mais significativas ao longo do video; o final e o que ESTA historia pede (veja a direcao), sem esconder uma revelacao o video inteiro so para segurar o espectador.
- CONTEXTO DENTRO DA CENA: explicacao entra quando o espectador precisa dela para entender o que esta acontecendo, nunca em bloco.
- ESPECIFICIDADE: nomes, numeros, lugares, objetos, datas. Nada generico ("muitas pessoas", "algo incrivel").
- NATURALIDADE: frases que alguem diria em voz alta no idioma do canal; ritmo variado conforme o momento; pergunta retorica so quando e genuina; sem "mas isso nao e tudo" nem teaser vazio.
- """ + CRITERIO_RETOMADA + """
- NUMEROS: escreva SEMPRE em ALGARISMOS (7, 1928, 2.750, "15 milhoes"). O estudio de video le os numeros do texto para montar os graficos.
- Saida: texto corrido de narracao, paragrafos separados por linha em branco. SEM titulos, SEM markdown, SEM marcacoes de direcao, SEM comentarios sobre o que voce fez."""

HIERARQUIA = """HIERARQUIA DAS INSTRUCOES (quando duas regras discordarem, vale a de cima):
1. Precisao factual (so a ficha de pesquisa). Nenhuma formulacao do titulo autoriza afirmar o que a ficha nao sustenta.
2. CONTRATO DO TITULO: cumpra o espirito dele com fatos da ficha.
3. Exigencias e configuracoes do dono do canal (CTA, venda, lista, duracao, proibidos, observacoes; e, no modo FIDELIDADE, a estrutura da referencia).
4. A DIRECAO CRIATIVA deste video (definida pelo diretor no plano).
5. Guia cultural e naturalidade da lingua.
6. Regras gerais de oficio."""

PLANO_V2 = """
COMO VOCE (DIRETOR CRIATIVO) DEVE USAR O MATERIAL DO CANAL:
- A ESTRUTURA MESTRE / BLUEPRINT acima e uma BIBLIOTECA de mecanismos que funcionaram nas referencias deste canal, NAO um molde. Escolha os mecanismos que servem a ESTE titulo, a ESTA pesquisa, a este publico e a esta duracao. Percentuais e curvas sao referencia flexivel (exceto no modo FIDELIDADE, em que a estrutura da referencia manda). Nao crie vale de tensao, capitulo de contexto ou suspense prolongado so porque aparecem na referencia; separe o que e marca do canal (voz, humor) do que foi acidente de um video.
- Preserve o que torna o canal diferente: voz, registro, humor, relacao com o espectador. O MECANISMO da abertura e do final NAO e marca do canal: muda de video para video.
- Resolva AQUI os conflitos entre estrutura mestre, guia cultural, regras gerais e pedidos do dono (ex.: tom solene x conversacional: diga como equilibrar). O escritor NAO deve resolver conflito criativo sozinho.
- Extensao: distribua as palavras pela DENSIDADE da ficha e pela importancia narrativa (capitulo com mais fatos e momento forte = mais palavras). Se a pesquisa nao sustenta essa duracao, diga em "aviso_extensao".

ALEM do JSON pedido acima, inclua (o escritor de cada capitulo so vera o capitulo dele + estes campos, nunca a estrutura mestre crua):
- "direcao": a DIRECAO CRIATIVA para o escritor, curta: voz, registro, humor e ritmo deste video. Sem fatos, sem pedido de inscricao, sem molde igual para todos os capitulos (nada que mande cada um abrir ou fechar do mesmo jeito, como uma dica, um teste ou uma tarefa em todo item) e sem frequencia de recursos ("a cada X segundos"); nao repita o que ja esta nas regras.
- "aviso_extensao": "" ou o motivo de a pesquisa nao sustentar a duracao.
E, em CADA capitulo, alem dos campos ja pedidos:
- "reservado": o que fica para capitulos posteriores (nao antecipar);
- "words": o teto de palavras deste capitulo pela densidade e importancia (nao todas iguais).
CADA COISA TEM UM DONO SO (o escritor recebe todos os campos juntos; o que aparece em dois ele escreve duas vezes):
- abertura: somente em "hook.idea"; passagem entre capitulos: somente em "rehook_end"; pedido de inscricao e teaser: somente em "inscricoes"/"subscribe".
- "beats": o que ACONTECE no meio do capitulo, uma linha curta por batida, apontando os fatos sem reconta-los. Sem abertura, ponte, pedido de inscricao, resumo (nem no fecho: nunca relistar os itens), frase-sintese, batida so de ressalva sobre um dado, nem contagem de palavras.
- cada fato da ficha pertence a UM capitulo (o que diz a mesma coisa que outro nao conta de novo)."""


def mapa_compacto(plan, chs):
    """Mapa curto de continuidade para cada escritor (o que vem antes/depois, loops), sem o plano inteiro."""
    lin = []
    for c in chs:
        lin.append(f"{c['n']}. {c.get('title', '')} — entrega: {str(c.get('entrega') or c.get('payoff') or '')[:140]} | revela: {str(c.get('revela') or '')[:140]}")
    loops = [f"«{str(l.get('pergunta'))[:120]}» abre no {l.get('abre')}, fecha no {l.get('fecha')}" for l in (plan.get("mapa_loops") or []) if isinstance(l, dict)]
    return "MAPA DO VIDEO (o que cada capitulo entrega):\n" + "\n".join(lin) + (("\nPERGUNTAS ABERTAS E ONDE FECHAM:\n- " + "\n- ".join(loops)) if loops else "")


def _uso_etapa(cfg, role, kind, prov, model, t0, ida, volta, ok=True):
    """11/dez: registra qual IA fez cada etapa, tempo e tamanho (dados/roteirista/_uso_etapas.csv; nunca o texto)."""
    try:
        arq = os.path.join(DADOS, "_uso_etapas.csv")
        novo = not os.path.exists(arq)
        with open(arq, "a", encoding="utf-8") as f:
            if novo:
                f.write("hora,roteiro,etapa,tipo,ia,modelo,segundos,chars_ida,chars_volta,ok\n")
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')},{str(cfg.get('_rot_tag', '')).replace(',', ' ')},{role},{kind},{prov},{model},"
                    f"{time.time() - t0:.0f},{ida},{volta},{int(ok)}\n")
    except Exception:                                  # noqa: BLE001
        pass


def _sem_marca_cmp(t):
    try:
        import sanitiza as _S
        return _S.sanitiza(t)[0].split()
    except Exception:                                  # noqa: BLE001
        return (t or "").split()


def _so_texto(t):
    """19/dez: a descricao vai para o YouTube sem marcas de markdown."""
    import sanitiza as _S
    return _S.texto_youtube(t)


def _grava_sanitizacao(pasta, bruto, log=print):
    """12/dez: limpeza final deterministica (sem IA) da versao NARRAVEL. Guarda o bruto (rollback) e o registro.
    capitulos.md/pesquisa.md/plano.json ficam com os marcadores (F26) para auditoria. DG_ROT_SANITIZA=0 desliga."""
    if os.environ.get("DG_ROT_SANITIZA", "1") == "0":
        return None
    try:
        import sanitiza as _S
        limpo, reg = _S.sanitiza(bruto)
    except Exception as e:                             # noqa: BLE001 - nunca derruba o roteiro
        log(f"sanitização falhou ({type(e).__name__}: {str(e)[:80]}) — roteiro fica como estava")
        return None
    open(os.path.join(pasta, "roteiro_bruto.txt"), "w", encoding="utf-8").write(bruto)
    open(os.path.join(pasta, "roteiro.txt"), "w", encoding="utf-8").write(limpo)
    json.dump(reg, open(os.path.join(pasta, "sanitizacao.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    log(f"sanitização: {len(reg['removidos'])} repetição(ões) literal(is) removida(s), {reg['marcas']} marcador(es) de pesquisa tirados da narração, {len(reg['avisos'])} aviso(s) só registrados")
    return reg


def auditoria_global(title, plan, chs, results, facts_by_id, p, cfg, log):
    """11/dez: o Claude le o roteiro INTEIRO como experiencia continua e devolve correcoes cirurgicas; o DeepSeek aplica so no trecho.
    Sem Claude: pulada (registrada), nunca cai em outra IA."""
    ia = os.environ.get("DG_ROT_AUDITORIA_IA", "claude-cli:sonnet")
    texto = "\n\n".join(f"[[CAPITULO {i + 1}]]\n{results[i]}" for i in range(len(chs)))
    pr = f"""TITULO: {title}
IDIOMA: {p.get('language', '')} / PUBLICO: {p.get('audience', '')}
DIRECAO CRIATIVA DO VIDEO: {str(plan.get('direcao') or '')[:3000]}
{mapa_compacto(plan, chs)}

Leia o roteiro abaixo como o ESPECTADOR vai ouvi-lo: uma experiencia continua, nao capitulos soltos.
Procure SO problemas que fariam alguem perder o interesse ou desconfiar: repeticao de fato/argumento/cena entre capitulos; ponte forcada ou quebrada entre capitulos;
revelacao importante guardada tarde demais; contexto em bloco que trava a historia; pergunta aberta que nunca e respondida; promessa do titulo pouco entregue;
suspense artificial (teaser vazio, pergunta retorica sem entrega); ritmo arrastado ou enchimento; frase que soa traduzida/nao nativa.
Ordene por IMPACTO narrativo. Nao invente correcao: se o roteiro esta bom, devolva lista vazia. Preserve o que funciona. NUNCA proponha fato ou numero novo.
Cada correcao aponta um TRECHO COPIADO EXATAMENTE do roteiro (1 a 2 paragrafos; para uma transicao, o fim de um capitulo OU o comeco do outro), dentro de UM capitulo.
Responda SOMENTE JSON: {{"correcoes": [{{"cap": 2, "trecho": "texto exato", "problema": "repeticao|ponte|revelacao_tardia|contexto_em_bloco|loop_sem_fecho|promessa|suspense_artificial|ritmo|naturalidade", "instrucao": "o que mudar, concreto"}}]}}

ROTEIRO:
{texto}"""
    cfg_a = dict(cfg, roles={**cfg["roles"], "qa": ia})
    try:
        d = call_json("qa", "Voce e o editor-chefe de narrativa de um canal de YouTube. Audita a experiencia do espectador, com precisao cirurgica.", pr, cfg_a, "auditoria", log, only=ia)
    except Exception as e:                             # noqa: BLE001
        log(f"auditoria criativa PULADA: {NOME_IA.get(prov_de(ia), ia)} indisponível ({str(e)[:90]})")
        return {"rodou": False, "motivo": str(e)[:200]}
    cors = [c for c in (d.get("correcoes") or []) if isinstance(c, dict) and str(c.get("trecho") or "").strip()][:15]
    log(f"auditoria criativa ({NOME_IA.get(prov_de(ia), ia)}): {len(cors)} correção(ões)")

    def acha(txt, trecho):
        if trecho in txt:
            return trecho
        m = re.search(r"\s+".join(re.escape(w) for w in trecho.split()), txt)
        return m.group(0) if m else None

    feitas = []

    def aplica(c):
        try:
            i = int(c.get("cap")) - 1
        except (TypeError, ValueError):
            i = -1
        alvo = [i] if 0 <= i < len(chs) else list(range(len(chs)))
        for j in alvo:
            orig = acha(results[j], str(c["trecho"]).strip())
            if not orig:
                continue
            fatos = "\n".join(f"[{fid}] {facts_by_id[fid].get('claim', '')}" for fid in (chs[j].get("facts") or []) if fid in facts_by_id)[:4000]
            novo = call("draft", CRAFT_V2, f"""Reescreva SO o trecho abaixo de um roteiro narrado ({p.get('language', '')}), corrigindo: {c.get('problema')} — {c.get('instrucao')}
Mantenha o idioma, a voz, o que ja funcionava e todo numero/fato exatamente como na ficha; NAO acrescente fato novo. Tamanho parecido (pode encurtar).
Devolva SO o trecho novo, sem comentario.
FICHA DO CAPITULO:
{fatos}
CONTEXTO (antes): {results[j][:results[j].find(orig)][-600:]}
TRECHO:
{orig}
CONTEXTO (depois): {results[j][results[j].find(orig) + len(orig):][:600]}""", cfg, "draft", log, only="deepseek:deepseek-chat")
            novo = str(novo or "").strip()
            try:                                       # 12/dez: o DeepSeek as vezes devolve junto o CONTEXTO vizinho -> tira o eco
                import sanitiza as _S
                pos = results[j].find(orig)
                novo, ecos = _S.corta_eco(novo, results[j][:pos], results[j][pos + len(orig):])
                if ecos:
                    log(f"auditoria: cap {j + 1}: tirei {len(ecos)} trecho(s) de contexto copiados na reescrita")
            except Exception:                          # noqa: BLE001
                pass
            if novo and 0.3 * len(orig) < len(novo) < 2.0 * len(orig):
                return j, orig, novo
            return None
        return None

    with ThreadPoolExecutor(max_workers=6) as ex:
        res = list(ex.map(lambda c: (c, aplica(c)), cors))
    for c, r_ in res:
        if r_ and r_[1] in results[r_[0]]:
            results[r_[0]] = results[r_[0]].replace(r_[1], r_[2], 1)
            feitas.append({**{k: c.get(k) for k in ("cap", "problema", "instrucao")}, "antes": r_[1], "depois": r_[2]})
            try:
                import sanitiza as _S
                velhas = set(_S._n(x) for x in _S.frases(r_[1]))
                eco = [f for f in _S.frases(r_[2]) if len(_S._n(f)) > 25 and _S._n(f) not in velhas and _S._n(results[r_[0]]).count(_S._n(f)) > 1]
                if eco:
                    feitas[-1]["eco"] = eco
                    log(f"auditoria: cap {r_[0] + 1}: a reescrita repete {len(eco)} frase(s) que já existiam (a sanitização final confere)")
            except Exception:                          # noqa: BLE001
                pass
    log(f"auditoria criativa: {len(feitas)} de {len(cors)} correções aplicadas (só nos trechos apontados)")
    return {"rodou": True, "ia": ia, "propostas": len(cors), "aplicadas": feitas}

def vendas_anteriores(canal_id, n=4):
    """Trechos de venda dos ultimos roteiros do canal, para a IA nao repetir."""
    achou = []
    for d in sorted(glob.glob(os.path.join(DIRS["output"], "*")), reverse=True):
        try:
            if json.load(open(os.path.join(d, "meta.json"), encoding="utf-8")).get("profile") != canal_id:
                continue
            txt = open(os.path.join(d, "ctas.md"), encoding="utf-8").read()
        except (OSError, ValueError):
            continue
        achou += [b.split("\n", 1)[1].strip()[:400] for b in txt.split("\n## ")[1:] if "\n" in b]
        if len(achou) >= n:
            break
    return "\n".join("- " + t.replace("\n", " ") for t in achou[:n])


def nome_produto(v):
    """"Metoda Kirei: 30 dni..." -> "Metoda Kirei"."""
    return re.split(r"[:(|\u2013\u2014]| - ", str((v or {}).get("produto") or ""))[0].strip()


def tira_venda(txt, nome):
    """30/dez: capitulo nao vende. Apaga marcadores soltos e as frases que citam o produto. -> (texto, quantas frases)"""
    txt = re.sub(r"[\u27e6\u27e7]\s*/?\s*(?:CTA)?\s*[\u27e6\u27e7]?|\[/?CTA\]", "", txt)
    if len(nome) < 6:
        return txt, 0
    pars, fora = [], 0
    for par in re.split(r"\n\s*\n", txt):
        frases = re.split(r"(?<=[.!?\u2026])\s+", par.strip())
        ficam = [f for f in frases if nome.lower() not in f.lower()]
        fora += len(frases) - len(ficam)
        if ficam and ficam[0]:
            pars.append(" ".join(ficam))
    return "\n\n".join(pars), fora


def posiciona_vendas(results, n, sub_rx, onde="meio_fim"):
    """Pedido do dono: a venda curta num ponto entre 23% e 40% das palavras e a principal entre 63% e 80% (mais para o
    fim), sorteados a cada roteiro para nao virar molde (uma venda so = a principal; onde="fim" = antes do ultimo paragrafo). Sem IA: tira os
    trechos marcados e poe no fim de paragrafo (ou de frase) mais proximo, longe do pedido de inscricao.
    Devolve as posicoes (%) ou None se nao achou lugar (ai os textos ficam onde estavam)."""
    rx = re.compile(r"⟦CTA⟧.*?⟦/CTA⟧", re.S)
    blocos = [m for i in range(n) for m in rx.findall(results[i])]
    if len(blocos) not in (1, 2):
        return None
    blocos.sort(key=lambda b: len(b.split()))           # a curta vai primeiro
    pars = [[x.strip() for x in re.split(r"\n\s*\n", rx.sub("", results[i])) if x.strip()] for i in range(n)]
    total = sum(len(x.split()) for c in pars for x in c) or 1
    ultimo = (n - 1, len(pars[n - 1]) - 1)
    cand, antes = [], 0                                 # (fracao, capitulo, paragrafo, frase, fim_de_paragrafo)
    for i, c in enumerate(pars):
        for k, par in enumerate(c):
            frases = re.split(r"(?<=[.!?…])\s+", par)
            for j, f in enumerate(frases):
                antes += len(f.split())
                fim = j == len(frases) - 1
                perto = [par] + (c[k + 1:k + 2] if fim else [])
                if (fim and (i, k) == ultimo) or any(sub_rx.search(x) for x in perto):
                    continue
                cand.append((antes / total, i, k, j, fim))
    if onde == "fim":
        for i in range(n):
            results[i] = "\n\n".join(pars[i])
        fim_ = pars[n - 1][:]
        fim_.insert(max(len(fim_) - 1, 0), blocos[-1])
        results[n - 1] = "\n\n".join(fim_)
        return [round(100 * (total - len(pars[n - 1][-1].split())) / total)]
    alvos = [random.uniform(.23, .40), random.uniform(.63, .80)][-len(blocos):]
    escolhidos, piso = [], 0.0
    for alvo in alvos:
        livres = [x for x in cand if x[0] > piso]
        if not livres:
            return None
        melhor = min([x for x in livres if x[4]] or livres, key=lambda x: abs(x[0] - alvo))
        if abs(melhor[0] - alvo) > .05:                 # paragrafos longos: corta no fim de uma frase
            melhor = min(livres, key=lambda x: abs(x[0] - alvo))
        escolhidos.append(melhor)
        piso = melhor[0] + .2
    for bloco, (_, i, k, j, fim) in reversed(list(zip(blocos, escolhidos))):   # de tras para frente
        frases = re.split(r"(?<=[.!?…])\s+", pars[i][k])
        novo = [" ".join(frases[:j + 1]), bloco] + ([] if fim else [" ".join(frases[j + 1:])])
        pars[i][k:k + 1] = novo
    for i in range(n):
        results[i] = "\n\n".join(pars[i])
    return [round(100 * x[0]) for x in escolhidos]

def _iso(lang):
    from roteirista import iso_idioma
    return iso_idioma(lang)


def no_idioma(texto, lang, cfg, log, onde="texto"):
    """30/dez: devolve `texto` no idioma do canal; se veio em outro, pede para reescrever (ate 2 vezes, sem cortar)."""
    from idioma_roteiro import fora_do_idioma
    alvo = _iso(lang)
    for _ in range(2):
        if not fora_do_idioma(texto, alvo):
            break
        log(f"⚠ {onde}: saiu fora do idioma do canal ({lang}) — reescrevendo")
        try:
            novo = call("draft", f"You are a native narrator. Write only in this language: {lang}.",
                        f"Rewrite the text below entirely in {lang}, sounding native. Keep every idea, fact, number, name, paragraph break "
                        f"and the markers ⟦CTA⟧ ⟦/CTA⟧ exactly where they are. Do not add or cut anything. Answer with the text only.\n\n{texto}",
                        cfg, "draft", log).strip()
        except Exception as e:                        # noqa: BLE001
            log(f"{onde}: não deu para reescrever no idioma certo ({str(e)[:80]})")
            break
        if len(novo.split()) > 0.6 * len(texto.split()) and fora_do_idioma(novo, alvo) < fora_do_idioma(texto, alvo):
            texto = novo
    return texto


# 1/jan: 3 descricoes sairam com "[verificar]" escrito (fonte que a IA so achava provavel)
VERIFICAR_RX = re.compile(r"(?i)\[\s*(verificar|verify|check|v[ée]rifier|pr[üu]fen|verifica|ov[ěe][řr]\w*)\b[^\]]*\]")


def sem_verificar(texto):
    """Tira da descricao a linha que ainda viesse marcada como nao conferida."""
    return "\n".join(l for l in (texto or "").split("\n") if not VERIFICAR_RX.search(l))


def generate(job, cfg):
    cfg = dict(cfg)
    cfg["_usage"] = {}
    log, stage = job["log"], job["stage"]
    p, title = job["profile"], job["title"]
    cfg["_rot_tag"] = slug(title)[:40]
    v2 = _v2()
    CRAFT = CRAFT_V2 if v2 else globals()["CRAFT"]          # 11/dez: sem metas mecanicas de microtensao/pergunta aberta
    cong = job.get("congelado") or {}                       # 11/dez: pesquisa congelada (comparacao A/B sem gastar Codex)
    if cong:
        job = dict(job, research=False, contrato_pronto=cong.get("contrato") or [], itens_prontos=None)
    total = int(job.get("words") or p.get("target_words") or 6000)
    cw = int(p.get("chapter_words") or 1400)
    n = max(2, round(total / cw))
    per = round(total / n)
    bps = job.get("blueprints") or []
    venda = job.get("venda") if venda_ok(job.get("venda")) else None          # padrao: SEM venda
    ctx = profile_block(p, bps, None) + "\n\n" + blueprint_block(bps)
    cta_conf = job.get("cta_config") or {}
    sub_on = bool(cta_conf.get("cta_agressiva") or cta_conf.get("qr_ativo"))     # 23/nov: CTA de inscricao forte, ligada ao titulo
    qr_on = bool(cta_conf.get("qr_ativo"))
    prox = " ".join(str(job.get("proximo") or "").split())      # 29/dez: titulo REAL do proximo video (dito pelo dono)
    extra = job.get("extra") or ""
    t0 = time.time()
    original, orig_chunks = "", []
    if job.get("fidelidade") and (job.get("base_texto") or job.get("original_url")):
        if job.get("base_texto"):
            original = re.sub(r"\s+", " ", str(job["base_texto"])).strip()
            log(f"referência-base: {len(original.split())} palavras")
        else:
            stage("lendo o vídeo original")
            _tit0, original = transcricao_youtube(job["original_url"], log)
        if not job.get("words"):
            total = max(total, len(original.split()))          # fiel: mesmo tamanho do original, a menos que voce escolha a duracao
            n = max(2, round(total / cw))
            per = round(total / n)
        orig_chunks = divide_original(original, n)
    fid = bool(job.get("fidelidade"))
    nivel = (job.get("nivel_fidelidade") or "media") if fid else ""
    if nivel not in ("", "leve", "media", "forte"):
        nivel = "media"
    forte = nivel == "forte"                           # so a Forte amarra cena por cena a referencia
    txt_fid = {"forte": FIDELIDADE, "media": FIDELIDADE_MEDIA, "leve": FIDELIDADE_LEVE}.get(nivel, "")
    if fid:
        ctx = txt_fid + "\n" + ctx
        log(f"fidelidade narrativa: {nivel}")
    if not forte:
        orig_chunks = []

    rep = None
    ver_stats, aud_stats = {}, {"suspeitas": 0, "corrigidas": 0}              # para o selo de confianca do roteiro
    # 30/nov: CONTRATO DO TITULO em paralelo com a lista e a pesquisa (as promessas do titulo ganham pesquisa propria)
    contrato, contrato_fatos, f_contrato, ex_contrato = [], [], None, None
    if job.get("research", True) and job.get("contrato", True) and not job.get("contrato_pronto"):
        ex_contrato = ThreadPoolExecutor(max_workers=1)
        f_contrato = ex_contrato.submit(contrato_do_titulo, title, p, extra, cfg, log)
    elif job.get("contrato_pronto"):
        contrato = job["contrato_pronto"]
    # 0a) LISTA DO TITULO (titulo com numero) ou lista obrigatoria do dono
    itens, info_lista = [], {}
    if job.get("itens_prontos"):                       # continuacao: a lista ja foi descoberta numa tentativa anterior
        itens, info_lista = job["itens_prontos"]["itens"], job["itens_prontos"]["info"]
        log(f"continuando com a lista ja pesquisada: {len(itens)} itens")
    elif job.get("research", True) or job.get("lista"):
        itens, info_lista = descobre_lista(title, p, extra, job.get("lista"), cfg, log, stage)
    if info_lista.get("perspectiva"):
        ctx = ctx + "\n\n" + PERSPECTIVA
    # 0) PESQUISA em paralelo (so quando ligada)
    facts = []
    if itens:
        stage("pesquisa por item")
        reserva = []
        if not job.get("itens_prontos"):
            # 9/dez (economia do Codex): pesquisa so os N; os de reserva so entram se algum item ficar fraco (antes: N + 4 sempre)
            Nl = int(info_lista.get("n") or len(itens))
            reserva, itens = itens[Nl:Nl + 4], itens[:Nl]
        facts, pf = pesquisa_por_item(itens, info_lista, title, p, cfg, log, job.get("fatos_prontos"))
        while reserva:
            Nl = int(info_lista.get("n") or len(itens))
            ok = [it for it in itens if it["nome"] not in set(pf["fracos"])]
            if len(ok) >= Nl:
                break
            suplentes, reserva = reserva[:Nl - len(ok) + 1], reserva[Nl - len(ok) + 1:]     # nunca chamar de "extra": sao as NOTAS do lote
            log(f"{len(pf['fracos'])} item(ns) sem base: pesquisando {len(suplentes)} de reserva ({', '.join(it['nome'] for it in suplentes)})")
            prontos = {k_: v for k_, v in pf["por_item"].items() if k_ not in set(pf["fracos"])}
            itens = ok + suplentes
            f2, pf2 = pesquisa_por_item(itens, info_lista, title, p, cfg, log, prontos, com_contexto=False)
            facts = [f for f in facts if f.get("item") == -1] + f2
            pf = {"por_item": {**pf["por_item"], **pf2["por_item"]}, "fracos": pf["fracos"] + pf2["fracos"]}
        Nn = int(info_lista.get("n") or len(itens))
        bons = [it for it in itens if it["nome"] not in set(pf["fracos"])]
        if len(bons) < Nn:                             # nem os candidatos de reserva tiveram base: para e oferece ajustar
            raise RoteiroParado(f"PESQUISA PAROU: o título promete {Nn} {info_lista.get('tipo', 'itens')}, mas só {len(bons)} têm base verificável "
                                f"(3+ fatos com fonte): {', '.join(it['nome'] for it in bons[:8]) or 'nenhum'}. Mude o número do título para {len(bons)} "
                                "ou cole a lista certa em «Lista obrigatória».",
                                {"tipo": "item_fraco", "n_titulo": Nn, "item": info_lista.get("tipo"), "criterio": info_lista.get("criterio"),
                                 "fracos": pf["fracos"], "nomes": [it["nome"] for it in bons], "candidatos": bons,
                                 "fatos_por_item": {k_: [{x: v for x, v in f.items() if x not in ("item", "item_nome")} for f in v]
                                                    for k_, v in pf["por_item"].items() if k_ not in set(pf["fracos"])}})
        itens = bons[:Nn]
        idx = {it["nome"]: k for k, it in enumerate(itens)}
        facts = [f for f in facts if f.get("item") == -1 or f.get("item_nome") in idx]
        for f in facts:
            if f.get("item") != -1:
                f["item"] = idx[f["item_nome"]]
        facts = sem_fatos_repetidos(dedup_and_number_facts(facts), log)
        log(f"pesquisa por item pronta: {len(facts)} fatos para {len(itens)} itens ({int(time.time()-t0)}s)")
    elif job.get("research", True):
        stage("pesquisa")
        # 3 ângulos essenciais - paralelos, rápidos
        angles = [
            "CONTEXTO E CRONOLOGIA: datas exatas, sequência de eventos, local, contexto politico/economico/social.",
            "PERSONAGENS E NÚMEROS: personagens centrais (nomes, papéis, decisões), cifras, quantidades, valores exatos.",
            "VIRADAS E DETALHES: o que surpreende, causas escondidas, versões conflitantes ENTRE FONTES sobre o assunto, detalhes sensoriais documentados. O TÍTULO é a pauta do canal: pesquise para CUMPRI-LO, nunca para corrigi-lo.",
        ]

        def research(a):
            return call("research", "Pesquisador rigoroso. Use busca na web. Nunca invente: se não achar, não liste. O título é a pauta do canal: você junta os fatos que o CUMPREM, não audita o título.",
                        f"""TEMA: {title}
{('NOTAS: ' + extra) if extra else ''}
Público: {p.get('language','')} / {p.get('audience','')}

ÂNGULO: {a}

Regra: máx 3 buscas, 2 melhores páginas. 8 a 10 fatos, UM JSON POR LINHA:
{{"claim": "fato com números/datas", "url": "http...", "publication": "BBC/Reuters/Arquivo...", "excerpt": "trecho da fonte (50-200 chars)", "source_type": "primaria|institucional|academica|jornalismo|testemunhal|secundaria", "date": "YYYY-MM-DD", "confidence": "alta|media|baixa"}}

Regras: NÃO invente. Confiança 'alta' SÓ com URL+excerpt>50+fonte primária/institucional/testemunhal. Divergências = 2 linhas. Priorize primárias/institucionais/testemunhais e veículos sérios (BBC, Reuters, AP, AFP, Arquivos Nacionais). Sem intro/conclusão. 1 LINHA = 1 JSON = 1 FATO.""", cfg, "research", log)

        if os.environ.get("DG_ROT_ANGULOS_JUNTOS", "1") != "0":      # 15/dez: uma chamada so (menos buscas no Codex)
            angles = ["TUDO DE UMA VEZ, com NO MAXIMO 4 buscas no total (ignore o limite de 3 buscas abaixo) e 20 a 24 fatos: " + " | ".join(angles)]
        parts = []
        with ThreadPoolExecutor(max_workers=len(angles)) as ex:
            futs = {ex.submit(research, a): a for a in angles}
            for f in as_completed(futs):
                try:
                    parts.append(f.result())
                except Exception as e:
                    log(f"pesquisa ângulo falhou: {str(e)[:120]}")
        facts = parse_facts(parts)
        # Dedup simples + numeração F1, F2...
        facts = dedup_and_number_facts(facts)

        log(f"pesquisa pronta: {len(facts)} fatos ({int(time.time()-t0)}s)")
    if f_contrato is not None:
        stage("contrato do título")
        try:
            contrato, contrato_fatos = f_contrato.result()
        except Exception as e:                        # noqa: BLE001
            log(f"contrato do título falhou ({str(e)[:100]}) — segue só com a regra de não desmentir")
        ex_contrato.shutdown(wait=False)
        if contrato_fatos:
            facts = dedup_and_number_facts(facts + contrato_fatos)
        facts = sem_fatos_repetidos(facts, log)
    ajusta_contrato(title, contrato, bool(info_lista.get("perspectiva")))
    if job.get("promessa_livre"):                      # 18/dez: o dono mandou gerar mesmo assim
        for c in contrato:
            if c.get("veredito") == "FALSO":
                c["veredito"] = "PENDENTE"
    ruins_t = [c for c in contrato if c.get("veredito") == "FALSO"]
    if ruins_t:
        sug = titulo_sugerido(title, contrato)
        raise RoteiroParado("TÍTULO NÃO SE SUSTENTA (nada foi escrito). "
                            + (f"Sugestão de título: {sug} — " if sug else "Ajuste o trecho abaixo e gere de novo — ")
                            + " · ".join(f"«{c['trecho']}»: " + ("sem fonte que sustente" if c["veredito"] == "SEM_BASE" else f"o dado real é {c.get('dado_real') or '?'}")[:200]
                                         for c in ruins_t),
                            {"tipo": "promessa", "titulo_sugerido": sug, "contrato": contrato})
    if cong:
        facts = [dict(f) for f in cong.get("facts") or []]
        itens, info_lista = cong.get("itens") or [], cong.get("info") or {}
        if info_lista.get("perspectiva"):
            ctx = ctx + "\n\n" + PERSPECTIVA
        log(f"pesquisa congelada: {len(facts)} fatos, {len(itens)} itens (nenhuma IA de pesquisa chamada)")
    if job.get("research", True) and not job.get("itens_prontos"):     # 28/nov: NUNCA escrever documentario sem pesquisa
        n_fontes = sum(1 for f in facts if f.get("url"))
        # 22/dez: uma resposta curta da IA de pesquisa nao derruba o roteiro: pesquisa de novo (2x) antes de desistir
        for tentativa in (1, 2):
            if n_fontes >= 6 or info_lista.get("perspectiva"):
                break
            log(f"pesquisa trouxe só {n_fontes} fatos com fonte: pesquisando de novo ({tentativa}/2)")
            try:
                mais = call("research", "Pesquisador rigoroso. Use busca na web. Nunca invente: se não achar, não liste.",
                            f"""TEMA DO VIDEO: {title}
{('NOTAS: ' + extra) if extra else ''}
Público: {p.get('language','')} / {p.get('audience','')}
A primeira busca trouxe poucos fatos. Pesquise o ASSUNTO por trás do título (não a frase do título), com outras palavras, em inglês e no idioma do público. Entregue 10 a 16 fatos úteis para o vídeo, UM JSON POR LINHA:
{{"claim": "fato", "url": "http...", "publication": "...", "excerpt": "trecho da fonte (50-200 chars)", "source_type": "primaria|institucional|academica|jornalismo|secundaria", "date": "YYYY-MM-DD", "confidence": "alta|media|baixa"}}
Sem intro/conclusão. NÃO invente.""", cfg, "research", log)
                facts = dedup_and_number_facts(facts + parse_facts([mais]))
            except Exception as e:                     # noqa: BLE001
                log(f"nova pesquisa falhou: {str(e)[:120]}")
            n_fontes = sum(1 for f in facts if f.get("url"))
        if n_fontes < 6 and not info_lista.get("perspectiva"):
            # dica/conselho sem numero de lista nunca passava pela classificacao: e opiniao, nao exige 6 provas
            if natureza_do_titulo(title, p, extra, cfg, log).get("natureza") == "perspectiva":
                info_lista = dict(info_lista, perspectiva=True)
                ctx = ctx + "\n\n" + PERSPECTIVA
        if n_fontes < 6 and not info_lista.get("perspectiva"):
            raise RoteiroParado(f"PESQUISA PAROU: mesmo pesquisando 3 vezes, só {n_fontes} fatos com fonte foram achados (mínimo 6). "
                                "Nada foi escrito, para não sair com dado inventado. Veja o log: se não houver aviso de IA sem cota, ajuste o título.")
        if n_fontes < 6:
            log(f"⚠ pesquisa fraca ({n_fontes} fatos com fonte): título de opinião, segue sem afirmar números")
    # 23/dez: a duracao pedida cabe no material? Se nao, pesquisa camada nova; se ainda nao, o roteiro sai menor (nunca cheio de linguica)
    if facts and not cong:
        cap = capacidade(facts, itens)
        if total > 1.15 * cap and job.get("research", True) and os.environ.get("DG_ROT_APROFUNDA", "1") != "0":
            stage("aprofundando a pesquisa")
            log(f"duração pedida ~{total} palavras, material sustenta ~{cap}: pesquisando camadas novas")
            rodadas = int(os.environ.get("DG_ROT_CAMADAS") or 2)
            for rodada in range(rodadas):               # uma camada por rodada, ate caber ou o material secar
                if total <= 1.15 * cap:
                    break
                antes_n = len(facts)
                facts = aprofunda(itens, info_lista, title, p, facts, cfg, log, total - cap, rodada)
                cap = capacidade(facts, itens)
                log(f"camada {rodada + 1}: +{len(facts) - antes_n} fatos; agora sustenta ~{cap} palavras")
                if len(facts) - antes_n < (2 * len(itens) if itens else 4):
                    log("o material novo secou: não insisto")
                    break
        if total > 1.1 * cap:
            log(f"⚠ duração: pediram ~{total} palavras, o material sustenta ~{cap}. O roteiro sai com ~{cap} para não repetir nem encher.")
            total = cap
            n = max(2, round(total / cw))
            per = round(total / n)
            if forte and original:                     # a referencia da a estrutura; o material da o tamanho
                orig_chunks = divide_original(original, n)
    # 14/dez: REGUA DA REFERENCIA - pesquisa as cenas/quedas/falas que a referencia tem (so com Fidelidade narrativa)
    regua_on = bool(forte and original and os.environ.get("DG_ROT_REGUA", "0") == "1")
    moms = []
    if regua_on and job.get("research", True) and not cong:
        stage("momentos da referência")
        try:
            import regua as RG
            moms = RG.momentos(sys.modules[__name__], title, original, cfg, log)
            novos = parse_facts(RG.pesquisa(sys.modules[__name__], title, moms, cfg, log))
            facts = dedup_and_number_facts(facts + novos)
            ctx = ctx + "\n\n" + RG.bloco(moms)
            log(f"régua da referência: {len(moms)} momentos, {len(novos)} fatos novos de cena/fala/queda")
        except Exception as e:                         # noqa: BLE001
            log(f"⚠ momentos da referência falhou ({type(e).__name__}: {str(e)[:100]}) — segue sem eles")
    if facts and not cong:
        classifica_local(facts)
    if facts and not cong and not rapido():
        stage("verificação independente")
        try:
            c_, x_, n_ = verifica_fatos(facts, title, cfg, log)
            ver_stats = {"confirmados": c_, "contraditos": x_, "sem_verificar": n_, "rodou": True}
            log(f"verificação independente: {c_} confirmados por 2ª fonte, {x_} contraditos, {n_} sem como verificar (viram «segundo a fonte»)")
        except Exception as e:                        # noqa: BLE001
            log(f"verificação independente falhou ({type(e).__name__}: {str(e)[:100]}) — segue")
    facts_by_id = {f["id"]: f for f in facts}
    # facts_all enriquecido para o plano: inclui status, URL, excerpt
    facts_all = "\n".join(
        f"[{f['id']}] {f.get('claim', f.get('text', ''))} | STATUS: {f.get('status', 'NAO_COMPROVADO')} | FONTE: {f.get('publication', '')} | URL: {f.get('url', '')} | EXCERTO: {f.get('excerpt', '')[:120]}"
        for f in facts
    )

    cbloco = contrato_bloco(contrato)
    ctx = ctx + "\n\n" + cbloco
    if contrato:
        log("contrato do título entra no plano e em cada capítulo")

    # 1) PLANO
    stage("plano")
    facts_in_plan = (f"\nFICHA DE PESQUISA NUMERADA (fatos verificados na web; confianca 'baixa' so com ressalva; onde as fontes divergem, use a divergencia como tensao):\n{facts_all}\n" if facts else "")
    SUB_PLANO = ('"subscribe": {"promise": "a PROMESSA DE SERIE: o que quem se inscreve vai receber nos proximos videos, concreta, especifica deste universo do titulo e verdadeira (ex.: \'cidades que vivem em cima de uma fronteira\'), em 1 frase no idioma do canal, sem dia, data nem frequencia"}, '
                 '"inscricoes": [{"chapter": 2, "momento": "a descoberta depois da qual o pedido cabe sem interromper"}] (voce decide onde e quantas, conforme a historia; o fecho sempre tem o seu),\n ')
    FID_PLANO = 'IMPORTANTE (FIDELIDADE NARRATIVA): o plano deve espelhar a ENGENHARIA DRAMATICA da referencia — mesmo conflito central, mesma tese/perspectiva, mesma natureza de abordagem, mesma progressao emocional, mesma logica do climax. Em cada capitulo, os "beats" devem cumprir a MESMA FUNCAO NARRATIVA dos beats correspondentes da referencia (ex.: se a referencia tem um beat de "revelacao chocante que quebra a expectativa", o novo capitulo deve ter um beat com essa mesma funcao, usando fatos do novo assunto). O "adaptation_map" deve explicar qual fato/evidencia nova cumpre a funcao do beat original. Se nao houver evidencia suficiente para um beat critico, marque no adaptation_map como "LIMITACAO: evidencias insuficientes para sustentar [funcao do beat original]" em vez de inventar.'
    ITENS_PLANO = ""
    if itens:
        linhas_it = "\n".join(f"{k + 1}. {it['nome']} (fatos: " + ", ".join(f['id'] for f in facts if f.get('item') == k) + ")" for k, it in enumerate(itens))
        ITENS_PLANO = (f"\nITENS OBRIGATORIOS ({len(itens)} {info_lista.get('tipo', 'itens')}; criterio do titulo: {info_lista.get('criterio', '')}). "
                       f"O video percorre EXATAMENTE estes itens (na ordem que {'a referencia' if forte else 'a historia'} pedir: contagem regressiva, etc.), cada um com o NOME EXATO; "
                       "NUNCA junte dois itens em um, NUNCA inclua outro lugar/coisa como se fosse da lista (contexto de apoio pode aparecer, mas sem numero de posicao). "
                       + ("Cada capitulo do JSON leva \"items\": [numeros dos itens que ele cobre]. O VIDEO E LONGO PARA POUCOS ITENS: cada item ocupa VARIOS capitulos SEGUIDOS, "
                          "cada capitulo uma camada DIFERENTE (ex.: como comecou, por que, casos concretos, o que deu errado, a virada), com pergunta e recompensa proprias. "
                          "ESCOLHA as camadas e a ORDEM pela historia de cada item: itens diferentes NAO seguem a mesma sequencia, e nenhum abre como o anterior; "
                          "abertura e fecho podem ter \"items\": [].\n" if (n > len(itens) + 1 and not fid) else
                          "Cada capitulo do JSON leva \"items\": [numeros dos itens que ele cobre]; todo item aparece em exatamente UM capitulo; abertura e fecho podem ter \"items\": [].\n")
                       + linhas_it + "\n")
    plan_prompt = f"""{ctx}
{facts_in_plan}
{ITENS_PLANO}
TITULO DO VIDEO: {title}
{('NOTAS DO PRODUTOR: ' + extra) if extra else ''}
DURACAO: cerca de {total} palavras narradas, ja ajustada ao que a ficha sustenta; os capitulos somam isso.
{('ROTEIRO DE REFERENCIA (o video que viralizou; base da FORMULA, nao para traduzir):' + chr(10) + original + chr(10) + 'Antes dos capitulos, preencha "winning_formula": 8 a 12 itens curtos dizendo O QUE faz esse roteiro funcionar, OBRIGATORIAMENTE incluindo: (1) CONFLITO CENTRAL (o motor dramatico), (2) TESE e PERSPECTIVA NARRATIVA (angulo: critica, investigacao, denuncia, decadencia, revelacao, etc.), (3) NATUREZA DA ABORDAGEM (o que NÃO mudar: se e denuncia, nao virar inovacao; se e decadencia, nao virar superacao), (4) PROGRESSAO DRAMATICA e ESCALADA EMOCIONAL (como a tensao sobe, picos, jornada do espectador), (5) PROMESSA DO TITULO/THUMBNAIL (expectativa criada e como e cumprida/traida/superada), (6) LOGICA DO CLIMAX E CONCLUSAO (cadeia causal, revelacoes encadeadas, payoff final), (7) mecanismo do hook, (8) ganchos abertos e payoffs nos mesmos pontos, (9) ritmo e tom. No plano, o capitulo k cobre o k-esimo bloco de ~' + str(per) + ' palavras da referencia, na MESMA ordem; em "beats" liste as batidas reais daquele bloco (o que acontece, qual numero, qual virada) ja ADAPTADAS ao publico do canal; "adaptation_map" diz o que trocou e por que — a FUNCAO NARRATIVA de cada beat deve ser preservada, nao o fato em si. Mesmo mecanismo de hook do original, com palavras e exemplos do publico-alvo.') if original and forte else ''}
{('ROTEIRO DE REFERENCIA (apoio, nao molde e nao para traduzir):' + chr(10) + original + chr(10) + 'Antes dos capitulos, preencha "winning_formula": 4 a 6 itens curtos com o que FICA segundo o modo de fidelidade acima (nao descreva a ordem das cenas nem o tipo de abertura e de final da referencia).') if original and not forte else ''}

Crie o PLANO COMPLETO do roteiro com EXATAMENTE {n} capitulos (ate {per} palavras cada; menos onde a ficha nao sustentar). Pense como estrategista de retencao: cada curiosidade aberta precisa de recompensa.
{FID_PLANO if forte else ''}
Se ha adaptacao de outra cultura, crie o mapa de adaptacao (original -> equivalente na cultura-alvo).

{'Em cada capitulo, liste em "facts" os IDs (ex.: "F3") dos fatos da ficha que ele vai usar (cada fato em um capitulo so). Cada capitulo so recebera os fatos que voce listar.' if facts else ''}

Responda SOMENTE com JSON:
{{"title_promise": "cada promessa do titulo e COMO ela e cumprida (com o fato); nunca o que nao sera entregue",
 "hook": {{"idea": "a abertura de 30s; e o unico lugar onde ela e descrita"}},
 {'"winning_formula": ["..."], ' if original else ''} {SUB_PLANO if sub_on and not venda else ''}"adaptation_map": [{{"original": "...", "adapted": "..."}}],
 
 "chapters": [{{"n": 1, "items": [], "title": "nome interno", "job": "funcao narrativa", "beats": ["batidas em ordem; so o que e NOVO neste capitulo"], "facts": ["F1"],
   "rehook_end": "como passa para o proximo, sem entregar a resposta (vazio se nao precisar)", "words": {per}}}]}}"""
    if v2:
        if not forte and bps:
            plan_prompt = plan_prompt.replace(blueprint_block(bps), blueprint_block(bps, sorteado=True))
        plan_prompt = HIERARQUIA + "\n\n" + plan_prompt + "\n" + PLANO_V2 + REGRA_DURACAO
        sorteio = None
        if not forte:                                  # 31/dez: o estudio sorteia a estrutura; o diretor so escolhe entre 3
            arq_estr = os.path.join(os.path.dirname(DIRS["output"]), "estruturas.json")
            ref = hashlib.md5(original.encode("utf-8")).hexdigest()[:10] if original else ""
            if nivel == "media":
                sorteio, opcoes = ESTR.sorteia_fid(arq_estr, p.get("id"), ref)
                plan_prompt += curva_instr(ESTR.pedido_fid(opcoes))
            else:
                sorteio, opcoes = ESTR.sorteia(arq_estr, p.get("id"))
                plan_prompt += curva_instr(ESTR.pedido(opcoes))
                if ref:
                    ESTR.marca_ref(arq_estr, p.get("id"), sorteio, ref)
            ult = aberturas_e_finais(p.get("id"))
            if ult:
                plan_prompt += "ABERTURAS E FINAIS JA PUBLICADOS NESTE CANAL (do mais novo ao mais antigo; NAO repita as frases nem as imagens):\n" + ult + "\n"
        ia_plano = os.environ.get("DG_ROT_PLANO_IA", "claude-cli:sonnet")
        cfg_pl = dict(cfg, roles={**cfg["roles"], "plan": ia_plano})
        sys_pl = "Voce e o DIRETOR CRIATIVO de um canal de YouTube: interpreta o material do canal e decide a direcao de cada video.\n\n" + CRAFT.split("\n- NUMEROS:")[0]
        try:
            plan = call_json("plan", sys_pl, plan_prompt, cfg_pl, "plan", log, only=ia_plano)
            log(f"plano V2 (direção criativa) feito por {NOME_IA.get(prov_de(ia_plano), ia_plano)}")
        except Exception as e:                         # noqa: BLE001 - nunca cai calado no Codex (cota da pesquisa)
            log(f"⚠ {NOME_IA.get(prov_de(ia_plano), ia_plano)} indisponível para o plano ({str(e)[:90]}) — plano V2 feito pelo DeepSeek")
            plan = call_json("plan", sys_pl, plan_prompt, cfg, "plan", log, only="deepseek:deepseek-chat")
    else:
        plan = call_json("plan", CRAFT, plan_prompt, cfg, "plan", log)
    chs = [c_ for c_ in (plan.get("chapters") or []) if isinstance(c_, dict)]
    if not chs:
        raise RuntimeError("o plano voltou sem capitulos; tente gerar de novo")
    plan["chapters"] = chs
    if v2 and sorteio:                                 # anota a escolha e leva a estrutura ao escritor
        est = ESTR.escolhe(arq_estr, p.get("id"), sorteio, plan.get("escolha"))
        if est:
            plan.update(estrutura=est, tipo_abertura=est["abertura"], tipo_final=est["final"])
            desenho = ESTR.resumo_fid(est) if "ordem" in est else ESTR.resumo(est)
            plan["direcao"] = (f"ESTRUTURA DESTE VIDEO: {desenho}. A abertura vale no 1o capitulo e o final no ultimo.\n"
                               + str(plan.get("direcao") or ""))
            log(f"estrutura deste vídeo: {est.get('ordem') or est.get('forma')} + {est['abertura']} + {est['final']}")
    if forte and original and len(orig_chunks) != len(chs):      # o diretor pode devolver outro numero de capitulos
        orig_chunks = divide_original(original, len(chs))
    for n_c, c_ in enumerate(chs, 1):                  # 27/nov: a IA as vezes devolve numeros como texto ("1", "300 palavras")
        c_["n"] = n_c
        try:
            c_["words"] = int(re.sub(r"[^0-9]", "", str(c_.get("words", per))) or per)
        except (TypeError, ValueError):
            c_["words"] = per
        if not itens:                                  # titulo que nao e lista: capitulo sem item numerado
            c_["items"] = []
        for k_ in ("beats", "facts"):
            if not isinstance(c_.get(k_), list):
                c_[k_] = [c_[k_]] if c_.get(k_) else []
    if v2 and chs:                                     # 11/dez: palavras pela densidade, soma perto da duracao pedida
        soma = sum(int(c_["words"]) for c_ in chs) or 1
        if soma > 1.1 * total or soma < 0.97 * total:    # 26/dez: total ja e o que o material sustenta; o plano segue o total
            for c_ in chs:
                c_["words"] = max(int(0.4 * per), round(int(c_["words"]) * total / soma))
        if str(plan.get("aviso_extensao") or "").strip():
            log("⚠ extensão: " + str(plan["aviso_extensao"])[:220])
        log("extensão por capítulo: " + ", ".join(str(c_["words"]) for c_ in chs))
    log(f"plano pronto: {len(chs)} capitulos ({int(time.time()-t0)}s)")
    if itens:                                          # cada item em exatamente 1 capitulo (reparo local, sem IA)
        dono = {}
        donos = {}                                     # 23/dez: video longo: o mesmo item pode seguir nos capitulos seguintes
        fundo = len(chs) > len(itens) + 1 and not fid
        for i_c, c_ in enumerate(chs):
            its = []
            for v in c_.get("items") or []:
                try:
                    v = int(v)
                except (TypeError, ValueError):
                    continue
                if 1 <= v <= len(itens) and v not in its and (v not in dono or (fundo and donos[v][-1] == i_c - 1)):
                    dono.setdefault(v, i_c)
                    donos.setdefault(v, []).append(i_c)
                    its.append(v)
            c_["items"] = its
        faltando_it = [v for v in range(1, len(itens) + 1) if v not in dono]
        if faltando_it:
            log(f"plano: itens fora dos capitulos {faltando_it} — encaixados nos capitulos de miolo")
            miolo = [i for i in range(len(chs)) if 0 < i < len(chs) - 1] or list(range(len(chs)))
            for j_, v in enumerate(faltando_it):
                alvo = miolo[min(len(miolo) - 1, j_ * len(miolo) // max(1, len(faltando_it)))]
                chs[alvo]["items"] = chs[alvo].get("items", []) + [v]
                dono[v] = alvo
                donos[v] = [alvo]
        fatia = {}                                     # (capitulo, item) -> os fatos SO daquela camada
        for v, caps in donos.items():
            ids_i = [f["id"] for f in facts if f.get("item") == v - 1]
            cabe = max(1, min(len(caps), len(ids_i) // 3))
            for i_c in caps[cabe:]:                    # pouco fato para tantas camadas: nao estica
                chs[i_c]["items"] = [x for x in chs[i_c]["items"] if x != v]
            for j_, i_c in enumerate(caps[:cabe]):
                if cabe > 1:
                    fatia[(i_c, v)] = (set(ids_i), ids_i[j_ * len(ids_i) // cabe:(j_ + 1) * len(ids_i) // cabe])
        for i_c, c_ in enumerate(chs):                 # os fatos de cada item vao para o capitulo dele
            ids_ = list(c_.get("facts") or [])
            limite = max(10, int(c_.get("words") or per) // 100)
            for v in c_.get("items") or []:
                if (i_c, v) in fatia:
                    todos, meus = fatia[(i_c, v)]
                    ids_ = [x for x in ids_ if x not in todos] + meus
                else:
                    ids_ += [f["id"] for f in facts if f.get("item") == v - 1][:limite]
            c_["facts"] = list(dict.fromkeys(ids_))
    usados = set()                                     # cada fato e contado por um capitulo so
    for c_ in chs:
        so_dele = [i for i in c_.get("facts") or [] if i not in usados]
        if len(so_dele) >= 3:
            c_["facts"] = so_dele
        usados.update(c_.get("facts") or [])
    sub_map = {}                                       # capitulo -> [intensidades das CTAs de inscricao nele]
    if venda and chs:                                  # com venda: UM pedido de inscricao, perto do meio
        pesos = [c_.get("words") or per for c_ in chs]
        soma, k_ = 0, len(chs)
        for n_, w_ in enumerate(pesos, 1):
            soma += w_
            if soma >= .5 * sum(pesos):
                k_ = n_
                break
        sub_map = {max(k_, min(2, len(chs))): ["media"]}   # nunca no capitulo do hook
        log(f"CTA de inscrição: 1 só (vídeo com venda), no capítulo {next(iter(sub_map))}")
    elif sub_on and chs:
        # 25/dez: sem cota por tamanho (gerava repeticao). O diretor escolhe os momentos; a final e garantida.
        for c_ in plan.get("inscricoes") or []:
            try:
                n_ = int(c_.get("chapter") if isinstance(c_, dict) else c_)
            except (TypeError, ValueError):
                continue
            if 1 <= n_ < len(chs):
                sub_map[n_] = ["media"]
        sub_map[len(chs)] = ["final"]
        if cta_conf.get("cta_agressiva"):          # 28/dez: comeco e meio garantidos (nem todos chegam ao fim)
            sub_map = pedidos_agressivos(sub_map, len(chs), bool(cta_conf.get("cta_maxima")))
        log("pedido de inscrição nos capítulos " + ", ".join(str(k) for k in sorted(sub_map)))
    if prox and chs and not venda and not sub_map:     # informou o proximo video: o fecho pede a inscricao
        sub_map = {len(chs): ["final"]}
    plan_compact = json.dumps({k: plan[k] for k in plan if k not in ("chapters", "ctas", "direcao", "mapa_loops", "aviso_extensao")}, ensure_ascii=False)   # so a descricao usa
    # 11/dez: capitulo ENXUTO: em vez da estrutura mestre crua (10-25 mil caracteres), a direcao ja resolvida pelo diretor + o mapa
    enxuto = v2 and str(plan.get("direcao") or "").strip() and os.environ.get("DG_ROT_CTX_ENXUTO", "1") != "0"
    if enxuto:
        ctx_cap = ((txt_fid + "\n") if fid else "") + HIERARQUIA + "\n\n" + profile_block(p, bps, None) + "\n\n" + cbloco + \
            (("\n\n" + PERSPECTIVA) if info_lista.get("perspectiva") else "") + \
            "\n\nDIRECAO CRIATIVA DESTE VIDEO (voz e tom; siga-a):\n" + str(plan["direcao"]).strip()
        log(f"capítulos com direção consolidada ({len(ctx_cap)} caracteres de contexto, antes {len(ctx)})")
    else:
        ctx_cap = ctx
    donos = donos_das_promessas(contrato, chs, facts_by_id)
    atribuidos = {i for c in chs for i in (c.get("facts") or []) if i in facts_by_id}
    orfaos = [f for f in facts if f.get("id") not in atribuidos]                     # fatos que o diretor nao deu a ninguem

    def outline_de(i):
        """O que ja foi narrado vai so com o nome (o texto esta abaixo); o que vem depois, sem os numeros da revelacao."""
        linhas = []
        for k, c in enumerate(chs):
            if k < i:
                linhas.append(f"{c['n']}. {c.get('title','')}")
            else:
                job_ = str(c.get('job', '')) if k == i else re.sub(r"\S*\d\S*", "…", str(c.get('job', '')))
                linhas.append(f"{c['n']}. {c.get('title','')} — {job_}")
        return "\n".join(linhas)

    def chapter_facts(c):
        ids = [i for i in (c.get("facts") or []) if i in facts_by_id]
        sel = [facts_by_id[i] for i in ids] or orfaos[:12]          # 25/dez: nunca os fatos de outro capitulo
        if not sel:
            return "(este capitulo nao tem fato proprio: trabalhe o sentido e a relacao do que ja foi narrado, sem dado novo)"
        lines = []
        for f in sel:
            base = f"[{f['id']}] {f.get('claim', f.get('text', ''))}"
            meta = []
            if f.get('status'): meta.append(f"STATUS: {f['status']}")
            if f.get('url'): meta.append(f"URL: {f['url']}")
            if f.get('publication'): meta.append(f"FONTE: {f['publication']}")
            if f.get('excerpt'): meta.append(f"EXCERTO: {f['excerpt'][:200]}")
            if f.get('confidence'): meta.append(f"CONFIANCA: {f['confidence']}")
            if f.get('confidence_reasoning'): meta.append(f"RAZAO: {f['confidence_reasoning'][:150]}")
            if f.get('contradictions'): meta.append(f"CONTRADICAO: {json.dumps(f['contradictions'], ensure_ascii=False)[:200]}")
            if meta:
                base += " | " + " | ".join(meta)
            lines.append(base)
        return "\n".join(lines)

    def facts_block(c):
        if not facts:
            return ""
        return ("\nFATOS PESQUISADOS PARA ESTE CAPITULO — USE ESTES DADOS COM EVIDÊNCIA:\n"
                + USO_FATOS + chapter_facts(c) + "\n")

    vendas_antes = vendas_anteriores(p.get("id")) if venda else ""

    def cta_instr(n_):                                  # 30/dez: capitulo nunca vende (um dono so: "escreve_venda")
        if not venda or n_ in sub_map:
            return ""
        return "PROIBIDO neste capitulo pedir inscricao (o unico pedido do video fica em outro capitulo), mesmo que as regras do canal mandem."

    SUB_RX = re.compile(r"subscri|inscre|inscri[tz]|abonn|abonni|abbon|suscri|iscriv|zasubskry|subskry|prenumer|abonera|tilmeld|abone|"
                        r"odebírej|odebirej|(?:se|te) k odb[ěe]ru|odb[ěe]ru? (?:tohoto |našeho |nášho )?kan|dejte odb[ěe]r|(?:dej|dát|dáte) odb[ěe]r|odb[ěe]r (?:na )?kan[aá]l|odoberaj|feliratkoz|tilaa|εγγρα|abonuo|pretplat|претплат|"
                        r"подпиш|подпис|підпиш|підпис|구독|購読|订阅|訂閱|اشترك|subscrib", re.I)

    def sub_instr(n_):
        ts_ = sub_map.get(n_) or []
        if ts_:
            return _sub_uma(ts_[0], n_ == len(chs), n_)
        return "" if (venda or n_ == len(chs)) else "Neste capitulo NAO peca inscricao, comentario nem cite QR code.\n"

    def _sub_uma(t_, ultimo, n_):
        prom = str((plan.get("subscribe") or {}).get("promise") or "")
        qr = ("Se couber, diga em uma frase que quem ve na TV pode apontar a camera para o QR code na tela. " if qr_on and t_ == "final" else "")
        gancho = (f"O PROXIMO VIDEO do canal trata disto: «{prox}». Crie curiosidade forte sobre ele (a pergunta ou a tensao que so ele responde) e faca disso "
                  "o motivo para se inscrever. Chame de \"o proximo video\". Nao invente fato, numero nem desfecho alem do que essa frase diz.") if prox else ""
        mat = ""
        if t_ == "inicio" and not ultimo:
            onde = ("NO COMECO do video: depois do gancho e da primeira informacao ou cena realmente entregue (nunca nas primeiras frases), "
                    "1 ou 2 frases. Depois volte ao conteudo com um gancho.")
            gatilho = "BENEFICIO PESSOAL: o que este canal melhora na vida ou no conhecimento de quem assiste (ganho claro, dito sem rodeio)."
            mat = f"Material (opcional): promessa da serie: {prom}"
        elif t_ == "final" or ultimo:
            onde = "No FECHO, depois do conteudo."
            gatilho = "CURIOSIDADE: " + (gancho or ("uma pergunta que interessa a este publico e que o canal continua respondendo; "
                                                    "NAO anuncie nenhum proximo video especifico."))
        else:
            onde = ("Dentro deste capitulo, em NO MAXIMO 2 frases, logo depois de uma descoberta. O video CONTINUA: nao se despeca "
                    "e siga com conteudo NOVO.")
            meios = sorted(k for k, v in sub_map.items() if v and v[0] == "media")
            gatilho = ("PROVA: voce acabou de ganhar isto (diga o que foi revelado) e no canal tem mais.",
                       "IDENTIDADE: este canal e para quem e como voce (quem repara, se importa ou quer saber isto).",
                       "PERDA: sem acompanhar o canal, voce continua errando ou sem saber o que os outros ja sabem.",
                       "ATALHO: quem se inscreve evita o erro, o gasto ou o tempo perdido de descobrir sozinho.")[
                           (meios.index(n_) if n_ in meios else 0) % 4]
            onde += (" " + gancho) if venda and gancho else " Nao fale de proximo video."
        ja = []                                        # os pedidos ja escritos, para nao repetir frase nem motivo
        try:
            for i_ in sorted(results):
                if i_ + 1 != n_ and (i_ + 1) in sub_map:
                    ja += [f.strip() for f in re.split(r"(?<=[.!?…])\s+", results[i_]) if SUB_RX.search(f)]
        except NameError:                              # escrita de uma vez: ainda nao ha texto
            pass
        evitar = ("PEDIDOS JA FEITOS neste video (use outro motivo e NENHUMA frase ou expressao deles): " + " | ".join(ja) + "\n") if ja else ""
        return f"""PEDIDO DE INSCRICAO NESTE CAPITULO (um so). {onde}
GATILHO DESTE PEDIDO: {gatilho}
{mat}
{evitar}COMO ESCREVER: a inscricao e algo que a pessoa GANHA ou deixa de perder, nunca favor ao canal. Fale o obvio, com palavras simples e frases curtas, que qualquer pessoa entende de primeira: o que fazer e o que ela ganha.
Diga com todas as letras, em ordem direta e imperativa, o equivalente a "SE INSCREVE NO CANAL" no idioma do canal com a expressao NATIVA que o proprio YouTube usa para assinar um canal nesse idioma, mais a palavra canal (tcheco: "přihlas se k odběru kanálu"; ingles: "subscribe to the channel"; frances: "abonne-toi à la chaîne"; alemao: "abonniere den Kanal"), em escrita normal, sem caixa alta.
O beneficio e CONCRETO e do dia a dia, tirado do ASSUNTO DO TITULO deste video (nunca de outra area do canal nem do produto a venda): o que a pessoa economiza, evita, resolve ou passa a saber; nada abstrato. NAO explique a logica do pedido (quem ganha com ele, que nao e favor). Nao repita "e de graca" se outro pedido ja disse. Prometa so o que os videos entregam: nunca bencao, sorte, saude ou dinheiro por se inscrever. Sem implorar e sem resumir o que acabou de ser dito. {qr}
PROIBIDO: dizer QUANDO sai video (dia, data, "esta semana", "toda semana", "em breve"); falar em "titulo", "manchete" ou "headline"; inventar numero de inscritos ou assunto de proximo video."""

    def itens_instr(c):
        its = [v for v in (c.get("items") or []) if isinstance(v, int) and 1 <= v <= len(itens)]
        if not its:
            return ("ITENS DA LISTA: este capitulo NAO apresenta nenhum item numerado novo; nao anuncie posicao de lista aqui." if itens else "")
        i_c = next((i for i, o in enumerate(chs) if o is c), 0)
        antes_ = set((chs[i_c - 1].get("items") or []) if i_c else [])
        if all(v in antes_ for v in its):
            return ("CONTINUACAO do item " + ", ".join(itens[v - 1]["nome"] for v in its) + ": ele JA foi apresentado. Nao reapresente, nao anuncie posicao "
                    "nem recapitule; entre direto na camada nova, usando SO os fatos desta ficha.")
        nomes = "\n".join(f"- {itens[v - 1]['nome']}" + (f" (tambem escrito: {', '.join(itens[v - 1]['aliases'])})" if itens[v - 1].get("aliases") else "") for v in its)
        return (f"ITENS DA LISTA NESTE CAPITULO (o titulo promete {len(itens)} {info_lista.get('tipo', 'itens')}; criterio: {info_lista.get('criterio', '')}):\n{nomes}\n"
                "Apresente CADA um com o NOME EXATO e a sua posicao na contagem do video; um item por vez, nunca juntando dois; use SO os fatos da ficha para cada item; "
                "nao trate como item da lista nenhum outro lugar/coisa.")

    def orig_block(idx):
        if not orig_chunks:
            return ""
        pal = original.split()
        ini = sum(len(x.split()) for x in orig_chunks[:idx])
        antes = " ".join(pal[max(0, ini - 40):ini])
        depois = " ".join(pal[ini + len(orig_chunks[idx].split()): ini + len(orig_chunks[idx].split()) + 40])
        return (f"TRECHO DA REFERENCIA QUE ESTE CAPITULO RECONTA PARA OUTRO PUBLICO (mesma ordem e mesmas batidas; NAO traduza nem siga as frases dele: escreva do zero, nativo, com exemplos do publico-alvo):\n{orig_chunks[idx]}\n"
                f"(so para contexto, NAO reconte: logo antes o original diz «{antes}»; logo depois diz «{depois}». O trecho pode comecar ou terminar no meio de uma frase: "
                "comece e termine no ponto mais natural, sem repetir o que o capitulo vizinho cobre e sem deixar nada de fora.)\n")

    # 1/jan: opinioes variadas, sem vicios de IA e sem as frases que o canal ja repetiu (so texto no pedido, sem chamada nova)
    evitar_frases = NAR.pedido_frases(NAR.repetidas(NAR.textos_do_canal(DIRS["output"], p.get("id"))))
    opinioes = NAR.sorteia_opinioes(os.path.join(os.path.dirname(DIRS["output"]), "opinioes.json"), p.get("id"),
                                    [int(c_.get("words") or per) for c_ in chs]) if cfg.get("opiniao", True) else {}
    if opinioes:
        plan["opinioes"] = [t for k in sorted(opinioes) for t in opinioes[k]]
        log(f"narrador: {len(plan['opinioes'])} opiniões neste vídeo")

    def narrador_instr(i):
        return "\n".join(x for x in (NAR.pedido_opinioes(opinioes.get(i)), evitar_frases) if x)

    def chapter_prompt(c, idx, extra_fix=""):
        prev_c = chs[idx - 1] if idx > 0 else None
        next_c = chs[idx + 1] if idx < len(chs) - 1 else None
        first, last = idx == 0, idx == len(chs) - 1
        v2c = ""
        ctx_i = ctx_cap.replace(cbloco, contrato_bloco(contrato, donos, c["n"])) if cbloco else ctx_cap
        if str(c.get("reservado") or "").strip():
            v2c += f"\nFica para depois (nao antecipe): {c['reservado']}"
        ja = "\n\n".join(results[k] for k in range(idx) if results.get(k))
        ja = ("JA NARRADO ATE AQUI (o espectador ACABOU de ouvir; continue daqui):\n\"\"\"\n" + ja + "\n\"\"\"\n" + NAO_REPITA) if ja else ""
        if extra_fix:                                   # reescrita: ve tambem o que vem DEPOIS, para nao repetir
            dep = "\n\n".join(results[k] for k in range(idx + 1, len(chs)) if results.get(k))
            if dep:
                ja += "\nOS CAPITULOS SEGUINTES JA DIZEM ISTO (nao antecipe nem repita):\n\"\"\"\n" + dep + "\n\"\"\"\n"
        return f"""{ctx_i}
{facts_block(c)}
TITULO: {title}
{('ABERTURA DO VIDEO (primeiros 30 s): ' + str((plan.get('hook') or {}).get('idea', ''))) if first else ''}
ROTEIRO COMPLETO (resumo dos capitulos):
{outline_de(idx)}

VOCE ESCREVE SOMENTE O CAPITULO {c['n']} de {len(chs)}: "{c.get('title','')}"
Batidas (em ordem): {json.dumps(beats_sem_secoes(c.get('beats'), first and (plan.get('hook') or {}).get('idea'), c.get('rehook_end') and not last), ensure_ascii=False)}
{('Passagem para o proximo (uma frase, uma vez): ' + str(c['rehook_end'])) if c.get('rehook_end') and not last else ''}
{v2c}
{orig_block(idx)}
{'ESTE E O CAPITULO DE ABERTURA: comece pela ABERTURA acima, dita uma unica vez e sem saudacao; depois entre direto no primeiro assunto.' if first else 'Continue direto, sem recapitular nem cumprimentar.'}
{'ESTE E O ULTIMO CAPITULO: um unico fecho, sem relistar itens nem numeros e sem causa ou consequencia que a ficha nao diga.' if last else 'Nao conclua o video.'}
{cta_instr(c['n'])}
{sub_instr(c['n'])}
{itens_instr(c)}
{'' if forte else ganchos_instr(c)}
{PRECISAO}
{narrador_instr(idx)}
{ja}
{extra_fix}
TAMANHO: cerca de {c.get('words', per)} palavras desenvolvendo cada batida e fato so com conteudo novo; se acabar o que dizer de novo, termine antes: ficar um pouco abaixo e melhor que recontar.
{NAR.pedido_vicios(' '.join(results[k] for k in sorted(results) if k != idx))}
Nunca escreva rótulos ("Rehook", "Teste:", "Nota:", "Confissão"). Escreva apenas a narracao.
IDIOMA (vale acima de tudo): a narracao e 100% em {p.get('language') or 'o idioma do canal'}. Este pedido esta escrito em portugues, mas o texto narrado so pode ser em portugues se esse for o idioma do canal."""

    def roteiro_inteiro():
        """26/dez: o roteiro INTEIRO numa chamada so (quem escreve ve tudo o que ja disse). As marcas ===CAP n=== separam os capitulos.
        Resposta cortada pelo tamanho = uma continuacao que recebe o que ja foi escrito. O que faltar volta vazio."""
        blocos = []
        for i, c in enumerate(chs):
            first, last = i == 0, i == len(chs) - 1
            linhas = [f"### CAPITULO {c['n']} de {len(chs)}: \"{c.get('title', '')}\"",
                      f"Batidas (em ordem): {json.dumps(beats_sem_secoes(c.get('beats'), first and (plan.get('hook') or {}).get('idea'), c.get('rehook_end') and not last), ensure_ascii=False)}",
                      ('Passagem para o proximo (uma frase, uma vez): ' + str(c['rehook_end'])) if c.get('rehook_end') and not last else '',
                      ("FATOS DESTE CAPITULO:\n" + chapter_facts(c)) if facts else '',
                      orig_block(i),
                      ('ESTE E O ULTIMO CAPITULO: um unico fecho, sem relistar itens nem numeros e sem causa ou consequencia que a ficha nao diga.' if last else ''),
                      cta_instr(c['n']), sub_instr(c['n']) if c['n'] in sub_map else '', itens_instr(c), narrador_instr(i), NAR.pedido_vicios(),
                      f"TAMANHO: cerca de {c.get('words', per)} palavras."]
            blocos.append("\n".join(x for x in linhas if x))
        legenda = ("\nUSO DOS FATOS:\n" + USO_FATOS) if facts else ""
        base = f"""{ctx_cap}
TITULO: {title}
ABERTURA DO VIDEO (primeiros 30 s): {(plan.get('hook') or {}).get('idea', '')}
{legenda}
{PRECISAO}
{ganchos_instr({})}

ESCREVA O ROTEIRO INTEIRO, do comeco ao fim, como UM texto continuo.
Pedido de inscricao SO nos capitulos que trouxerem a instrucao; nos outros, nada disso, mesmo que as regras do canal mandem.
Comece pela ABERTURA, dita uma unica vez e sem saudacao. Nao conclua o video antes do ultimo capitulo.
FORMATO: antes de cada capitulo, sozinha numa linha, a marca ===CAP n=== (n = numero do capitulo). Depois do ultimo, sozinha numa linha, ===FIM===.
Fora essas marcas, escreva apenas a narracao, sem titulos nem rotulos.

""" + "\n\n".join(blocos)
        feitos = {}
        for _ in range(3):
            faltam = [i for i in range(len(chs)) if i not in feitos]
            if not faltam:
                break
            extra = ""
            if feitos:
                extra = ("\n\nJA ESCRITO (o espectador ja ouviu; NAO repita):\n" + "\n\n".join(f"===CAP {chs[i]['n']}===\n{feitos[i]}" for i in sorted(feitos))
                         + f"\n\nContinue: escreva SOMENTE os capitulos {', '.join(str(chs[i]['n']) for i in faltam)}, com as mesmas marcas.")
            t = call("draft", CRAFT, base + extra, cfg, "draft", log)
            partes = re.split(r"(?mi)^[\s*#]*===\s*(CAP(?:[IÍ]TULO)?\s*\d+|FIM)\s*===[\s*]*$", t)
            terminou = any(m.upper() == "FIM" for m in partes[1::2])
            achados = [(int(re.sub(r"\D", "", m)) - 1, x.strip()) for m, x in zip(partes[1::2], partes[2::2]) if m.upper() != "FIM"]
            if achados and not terminou:
                achados.pop()                                   # sem o FIM, o ultimo pode ter sido cortado no meio
            novos = {i: x for i, x in achados if i in faltam and x}
            if not novos:
                break
            feitos.update(novos)
            log(f"roteiro escrito de uma vez: capitulos {', '.join(str(i + 1) for i in sorted(novos))} ({sum(len(x.split()) for x in novos.values())} palavras)")
        return feitos

    use_qa = job.get("qa", True)
    results = {}                                        # capitulos ja escritos (o seguinte le os anteriores)

    def cycle(i):
        """Escreve -> revisa -> corrige (so se grave) tudo no mesmo trabalhador: sem esperar os outros capitulos."""
        c = chs[i]
        t = call("draft", CRAFT, chapter_prompt(c, i), cfg, "draft", log)
        t = no_idioma(t, p.get("language"), cfg, log, f"capítulo {i + 1}")
        log(f"capitulo {i+1}/{len(chs)} escrito ({len(t.split())} palavras)")
        if not use_qa:
            return i, t
        issues = local_issues(t, p.get("banned"))
        tw = int(c.get("words", per))
        wc = len(t.split())
        if wc > 1.2 * tw:
            issues.append(f"longo demais: {wc} palavras, teto {tw}; corte redundâncias e foque na densidade informativa")
        # Verifica redundância simples (frases repetidas)
        sentences = [s.strip() for s in re.split(r"[.!?]+", t) if len(s.strip()) > 20]
        if len(sentences) > 3:
            seen = set()
            duplicates = 0
            for s in sentences:
                key = " ".join(s.split()[:8]).lower()
                if key in seen:
                    duplicates += 1
                seen.add(key)
            if duplicates > len(sentences) * 0.15:
                issues.append(f"redundância detectada: {duplicates} frases com início idêntico; varie a estrutura e evite repetir ideias")
        try:
            if rapido():
                raise _Pula()
            q = call_json("qa", "Voce e editor de retencao de YouTube, rigoroso e objetivo. TAREFA EXTRA: AUDITORIA FATUAL + ANTI-REDUNDÂNCIA.",
                          f"""Avalie este capitulo (idioma: {p.get('language','')}) contra o plano. Aponte SO problemas reais, classificando a gravidade:
"alta" = quebra a retencao ou a verdade (hook ou gancho PREVISTO no plano ausente, tensao despenca, trecho que soa traduzido/nao nativo, FATO SEM EVIDENCIA OU CONTRARIO A PESQUISA, REDUNDÂNCIA EXCESSIVA, ENCHIMENTO DE LINGUIÇA, nao cumpre payoff ou gancho, DESMENTE/AUDITA O TITULO ou diz que um numero do titulo esta errado/nao verificado)
"media"/"baixa" = ajustes de gosto (nao serao corrigidos)

=== AUDITORIA FATUAL + QUALIDADE NARRATIVA ===
Para CADA afirmação factual no texto (números, datas, nomes, cifras, responsabilidades, causalidades):
1. Identifique o fato correspondente na pesquisa (F1, F2...).
2. Verifique: o texto respeita o status do fato? Há correspondência interna (rastreabilidade) entre afirmação e evidência?
   - Status CONFIRMADO/BEM_FUNDAMENTADO: pode afirmar; a atribuição narrativa ('segundo X', 'documento Y') é OPCIONAL — use quando fortalecer a narrativa, não em toda frase.
   - Status CONTROVERSO: contextualize a divergência RELEVANTE; NÃO é obrigatório narrar todas as versões — contextualize o que importa para a narrativa, omita detalhes secundários, NÃO transforme versão controversa em fato definitivo.
   - Para os demais status vale esta regra: {USO_FATOS}
   - Status FONTE_NAO_VERIFICADA: trata-se como NAO_COMPROVADA para fins de afirmação.
3. Se o texto afirma número/data/nome NÃO presente na pesquisa → PROBLEMA ALTA.
4. Se o texto contradiz excerto/URL da pesquisa → PROBLEMA ALTA.
5. Alegações sensíveis (crime, tortura, responsabilidade, morte, deportação) exigem status CONFIRMADO/BEM_FUNDAMENTADO com URL + excerto verificado.
6. RASTREABILIDADE INTERNA vs ATRIBUIÇÃO NARRATIVA: cada afirmação factual deve ter correspondência com evidência na pesquisa (rastreabilidade interna), mas a atribuição narrativa ('segundo X', 'documento Y mostra') é OPCIONAL e a critério do ritmo narrativo — NÃO cite a publicação em toda frase.

PROBLEMA ALTA tambem para redundancia escancarada. {CRITERIO_RETOMADA}

Capitulo {c['n']}/{len(chs)} — funcao: {c.get('job','')}; gancho final previsto: {c.get('rehook_end','')}
{('GUIA CULTURAL (para julgar se soa nativo):' + chr(10) + str(p.get('culture_guide') or '')[:3000]) if (v2 and p.get('culture_guide')) else ''}
{('DIRECAO CRIATIVA DO VIDEO (o capitulo deve segui-la): ' + str(plan.get('direcao') or '')[:2500]) if enxuto else ''}
{('FIDELIDADE NARRATIVA: compare com o trecho de referencia abaixo. E problema "alta" se: (1) omitir, reordenar ou resumir uma batida/virada/numero da referencia; (2) acrescentar cena que muda a estrutura; (3) antecipar uma revelacao; (4) o texto soar como traducao/copia frase a frase em vez de narracao nativa adaptada ao publico; (5) NAO preservar a FUNCAO NARRATIVA do beat correspondente (ex.: se a referencia tem beat de "revelacao que quebra expectativa", o novo deve ter beat com mesma funcao dramatica usando fatos do novo assunto); (6) mudar o CONFLITO CENTRAL, a TESE/PERSPECTIVA, a NATUREZA DA ABORDAGEM (denuncia->inovacao, decadencia->superacao), a PROGRESSAO EMOCIONAL, a PROMESSA DO TITULO ou a LOGICA DO CLIMAX da referencia. ' + chr(10) + 'ORIGINAL:' + chr(10) + orig_chunks[i]) if orig_chunks else ''}
{facts_block(c)}
TEXTO:
{t}

Responda SOMENTE JSON: {{"ok": true/false, "issues": [{{"sev": "alta|media|baixa", "text": "problema concreto e como corrigir"}}]}}""", cfg, "qa", log)
            issues += [x.get("text", "") for x in q.get("issues", []) if isinstance(x, dict) and x.get("sev") == "alta"]
        except _Pula:
            pass
        except Exception as e:
            log(f"qa do capitulo {i+1} falhou: {str(e)[:100]}")
        if issues:
            log(f"capitulo {i+1}: corrigindo {len(issues)} problema(s) grave(s)")
            fx = "ESTE CAPITULO JA FOI ESCRITO E TEVE PROBLEMAS GRAVES. Reescreva-o INTEIRO corrigindo:\n- " + "\n- ".join(issues) + "\n\nVERSAO ATUAL:\n" + t
            try:
                t2 = call("draft", CRAFT, chapter_prompt(c, i, fx), cfg, "draft", log)
                if len(t2.split()) > 0.6 * len(t.split()):
                    t = t2
            except Exception as e:
                log(f"correcao do capitulo {i+1} falhou: {str(e)[:100]}")
        return i, t

    def desc():
        sources = []
        for f in facts:
            pub = f.get("publication") or f.get("source")
            if pub and pub not in sources:
                sources.append(pub)
        # Fontes só como títulos limpos (sem URLs) pro YouTube
        sources_clean = []
        for s in sources[:40]:
            clean = re.sub(r'\s*[-\(]\s*https?://[^\s)]+[\)]?\s*', '', s)
            clean = clean.strip()
            if clean and clean not in sources_clean:
                sources_clean.append(clean)
        pr = f"""{profile_block(p, [], venda)}
TITULO: {title}
PLANO: {plan_compact}
{p.get('description_template','')}
Escreva a descricao do video no idioma do canal: 2-3 linhas de gancho direto, sem marcacao de capitulos nem timestamps.
{'Na secao FONTES use SOMENTE estes titulos (sem URLs, sem links):' + chr(10) + chr(10).join('- ' + s for s in sources_clean) if sources_clean else 'Nao ha fontes conferidas: NAO escreva secao de fontes nem cite fonte alguma.'}
NAO inclua links, URLs, marcadores de tempo, numeros de capitulo ou timestamps na descricao.
{cbloco}"""
        return sem_verificar(call("desc", "Voce e especialista em descricoes de YouTube (sem links, sem timestamps).", pr, cfg, "draft", log))

    # 2) CAPITULOS + REVISAO em paralelo (pipeline por capitulo) e descricao junto
    stage("escrita e revisao" if use_qa else "escrita")
    with ThreadPoolExecutor(max_workers=1) as ex:
        fd = ex.submit(desc)                            # so a descricao em paralelo; capitulos um apos o outro
        if os.environ.get("DG_ROT_DE_UMA_VEZ") == "1":
            try:
                results.update(roteiro_inteiro())
            except Exception as e:                      # noqa: BLE001
                log(f"escrita de uma vez falhou ({str(e)[:100]}), indo capitulo por capitulo")
        for i in range(len(chs)):
            if i in results:
                continue
            try:
                results[i] = cycle(i)[1]
            except Exception as e:                      # noqa: BLE001
                log(f"capitulo {i+1} falhou ({str(e)[:100]}), tentando de novo")
                results[i] = call("draft", CRAFT, chapter_prompt(chs[i], i), cfg, "draft", log)
        try:
            description = fd.result()
        except Exception as e:
            description = f"(falha ao gerar descricao: {e})"

    for i, c in enumerate(chs):                        # tamanho: capitulo curto e reescrito sozinho (ate 2x)
        meta = int(c.get("words", per))
        for _ in range(1):
            n = len(results[i].split())
            if n >= 0.9 * meta:               # 2/jan: abaixo de 90% completa (antes 70%: perdia ate 600 palavras)
                break
            log(f"capítulo {i+1}: saiu com {n} de ~{meta} palavras — completando")
            fx = (f"ESTE CAPITULO SAIU CURTO: {n} palavras; precisa de cerca de {meta}. Reescreva-o INTEIRO nesse tamanho: mantenha o que ja esta "
                  "e desenvolva so as batidas e fatos que ficaram de fora ou rasos. Sem conteudo novo para isso, devolva o texto como esta.\n\nVERSAO ATUAL:\n" + results[i])
            try:
                novo = call("draft", CRAFT, chapter_prompt(c, i, fx), cfg, "draft", log)
            except Exception as e:             # noqa: BLE001
                log(f"capítulo {i+1}: não completou ({str(e)[:80]})")
                break
            if len(novo.split()) <= n:
                break
            results[i] = novo

    faltou_item = []
    if itens:                                          # conferencia final: o roteiro entrega o que o titulo promete?
        for rodada in range(2):
            fal = confere_itens(itens, chs, results)
            if not fal:
                break
            for i_c, k in fal:
                log(f"item «{itens[k]['nome']}» sumiu do capitulo {i_c + 1} — reescrevendo (rodada {rodada + 1})")
                formas = ", ".join([itens[k]["nome"]] + list(itens[k].get("aliases") or []))
                fx_ = (f"O ITEM «{itens[k]['nome']}» FICOU DE FORA ou sem o nome. Reescreva o capitulo inteiro apresentando-o pelo nome, "
                       f"escrito no idioma do roteiro ({p.get('language') or 'o idioma do canal'}; formas aceitas: {formas}), "
                       "um item por vez, sem juntar dois, mantendo o que ja funcionava e a mesma estrutura do plano.")
                try:
                    novo = call("draft", CRAFT, chapter_prompt(chs[i_c], i_c, fx_), cfg, "draft", log)
                    if novo and len(novo.split()) > 0.5 * len(results[i_c].split()):
                        results[i_c] = novo
                except Exception as e:             # noqa: BLE001
                    log(f"reescrita falhou ({str(e)[:80]})")
        # 4/dez: o roteiro NUNCA para mais por item: o que ainda faltar ganha um paragrafo proprio inserido no capitulo dele
        # (so aquele trecho; o resto do capitulo e a estrutura da Fidelidade narrativa ficam); se nem assim, segue com aviso no log.
        for i_c, k in confere_itens(itens, chs, results):
            it = itens[k]
            formas = ", ".join([it["nome"]] + list(it.get("aliases") or []))
            log(f"item «{it['nome']}» ainda ausente — escrevendo um trecho só dele no capítulo {i_c + 1}")
            try:
                par = call("draft", CRAFT,
                           f"Escreva UM trecho de 120 a 220 palavras, no idioma {p.get('language') or 'do roteiro'}, no MESMO tom e voz do texto abaixo, "
                           f"apresentando o item «{it['nome']}» (formas do nome: {formas}) com os fatos da ficha. So texto narrado, sem titulo, "
                           "sem marcadores, sem numero que nao esteja na ficha. Ele vai no FIM do capitulo, antes da ponte para o proximo.\n\n"
                           f"FICHA DO ITEM: {json.dumps({x: it.get(x) for x in ('fatos', 'fontes') if it.get(x)}, ensure_ascii=False)[:3000]}\n\n"
                           f"CAPITULO ATUAL:\n{results[i_c][-4000:]}", cfg, "draft", log)
                if par and any(_tem_talo(t, _norm_nome(par)) for t in _talos(it)):
                    results[i_c] = results[i_c].rstrip() + "\n\n" + par.strip()
            except Exception as e:                     # noqa: BLE001
                log(f"trecho do item falhou ({str(e)[:80]})")
        faltou_item = [itens[k]["nome"] for _, k in confere_itens(itens, chs, results)]
        if faltou_item:
            log("atenção: não achei no texto estes itens do título (o roteiro segue, confira): " + ", ".join(faltou_item)[:200])

    if sub_map:                                        # conferencia local: cada CTA de inscricao precisa estar no texto
        for n_, t_ in sorted(sub_map.items()):
            i_ = n_ - 1
            if 0 <= i_ < len(chs) and len(SUB_RX.findall(results.get(i_, ""))) < len(t_):
                log(f"capítulo {n_}: faltou CTA de inscrição ({len(SUB_RX.findall(results.get(i_, '')))} de {len(t_)}) — reescrevendo")
                fx_ = ("A CTA DE INSCRICAO ficou de fora. Reescreva o capitulo inteiro COM ela, exatamente como instruido, "
                       "usando a palavra de inscrever-se no idioma do canal.")
                try:
                    novo = call("draft", CRAFT, chapter_prompt(chs[i_], i_, fx_), cfg, "draft", log)
                    if len(SUB_RX.findall(novo)) > len(SUB_RX.findall(results.get(i_, ""))):
                        results[i_] = novo
                except Exception as e:             # noqa: BLE001
                    log(f"capítulo {n_}: reescrita falhou ({str(e)[:80]})")

    aud_glob = {"rodou": False, "motivo": "desligada (DG_ROT_AUDITORIA)"}
    if os.environ.get("DG_ROT_AUDITORIA", "0" if rapido() else "1") == "1" and chs:
        stage("auditoria criativa")
        aud_glob = auditoria_global(title, plan, chs, results, facts_by_id, p, cfg, log)
    plan["auditoria"] = aud_glob

    # 14/dez: REGUA - o roteiro nao sai abaixo da referencia; reescreve os capitulos fracos (ate 2 voltas)
    regua_ruim = ""
    if regua_on and chs:
        stage("régua da referência")
        import regua as RG
        ia_rg = RG.ia()
        cfg_rg = dict(cfg, roles={**cfg["roles"], "draft": ia_rg})
        for volta in range(3):
            try:
                nota = RG.julga(sys.modules[__name__], title, original, chs, results, cfg, log)
            except Exception as e:                     # noqa: BLE001
                regua_ruim = f"não deu para comparar com a referência ({str(e)[:90]})"
                break
            plan["regua"] = nota
            log("régua: referência " + str(nota["ref"]) + " · novo " + str(nota["novo"]))
            graves = {e: d for e, d in nota["abaixo"].items() if d > 0}
            regua_ruim = ", ".join(f"{e} {nota['novo'].get(e)} × {nota['ref'].get(e)}" for e, d in graves.items() if d > RG.FOLGA)
            if not graves or volta == 2:
                break
            alvos = {}
            for r_ in nota["reescrever"]:
                try:
                    k_ = int(r_.get("cap")) - 1
                except (TypeError, ValueError, AttributeError):
                    continue
                if 0 <= k_ < len(chs):
                    alvos[k_] = (alvos.get(k_, "") + " " + str(r_.get("instrucao") or "")).strip()
            if not alvos:
                break
            for k_, motivo in sorted(alvos.items()):
                log(f"régua: reescrevendo o capítulo {k_ + 1}")
                fx_ = ("ESTE CAPITULO FICOU ABAIXO DA REFERENCIA. Reescreva-o INTEIRO, em cenas, sem repetir numero ou ideia, so com fatos da ficha, "
                       "sem desmentir o titulo. O que melhorar: " + motivo[:1500] + "\n\nVERSAO ATUAL:\n" + results[k_])
                try:
                    novo = call("draft", CRAFT, chapter_prompt(chs[k_], k_, fx_), cfg_rg, "draft", log, only=ia_rg)
                    if novo and len(novo.split()) > 0.75 * len(results[k_].split()):
                        results[k_] = novo
                except Exception as e:                 # noqa: BLE001
                    log(f"régua: reescrita falhou ({str(e)[:80]})")

    promessa_ruim = {}
    if job.get("contrato", True):                      # 30/nov: o roteiro cumpre o titulo e nao o desmente?
        stage("conferência da promessa")
        for rodada in range(2):
            promessa_ruim = confere_promessa(contrato, results, title, cfg, log)
            if not promessa_ruim:
                log("conferência da promessa: o roteiro cumpre o título")
                break
            if rodada == 1:
                break
            for i_c, motivo in sorted(promessa_ruim.items()):
                log(f"capítulo {i_c + 1}: {motivo[:160]} — reescrevendo")
                fx_ = ("ESTE CAPITULO QUEBRA O CONTRATO DO TITULO. Reescreva-o INTEIRO cumprindo o titulo, sem nenhuma frase que audite, corrija ou desminta o titulo "
                       "(o que for precisao vira revelacao). Problema: " + motivo + "\n\nVERSAO ATUAL:\n" + results[i_c])
                try:
                    novo = call("draft", CRAFT, chapter_prompt(chs[i_c], i_c, fx_), cfg, "draft", log)
                    if novo and len(novo.split()) > 0.6 * len(results[i_c].split()):
                        results[i_c] = novo
                except Exception as e:             # noqa: BLE001
                    log(f"reescrita falhou ({str(e)[:80]})")
    if facts:                                          # precisao dos dados: auditoria local + 1 chamada barata so nas frases suspeitas
        stage("conferência de dados")
        try:
            facts_aud = facts + ([{"id": "OFERTA", "item": -1, "claim": " ".join(str(x) for x in venda.values())}] if venda and facts else [])
            if prox and facts:
                facts_aud = facts_aud + [{"id": "PROXIMO", "item": -1, "claim": prox}]
            aud = audita_dados(results, facts_aud, len(itens) if itens else 0)
            n_susp = sum(len(v) for v in aud.values())
            if aud:
                log(f"conferência de dados: {n_susp} frase(s) com dado fora da ficha")
                n_fix = repara_dados(aud, results, facts_aud, chs, cfg, log, p.get("language") or "o idioma do canal")
                aud_stats = {"suspeitas": n_susp, "corrigidas": n_fix}
                log(f"conferência de dados: {n_fix} frase(s) corrigidas")
            else:
                log("conferência de dados: tudo rastreável na ficha")
        except Exception as e:                        # noqa: BLE001 - nunca derruba o roteiro
            log(f"conferência de dados falhou ({type(e).__name__}: {str(e)[:100]}) — segue sem ela")
    if venda and sub_map:                              # um pedido de inscricao so: tira o que a IA pos em outro capitulo
        for i in sorted(results):
            if i + 1 in sub_map:
                continue
            frases = re.split(r"(?<=[.!?…])( +)", results[i])
            fora = {k for k in range(0, len(frases), 2) if SUB_RX.search(frases[k]) and "CTA⟧" not in frases[k]}
            if fora:
                results[i] = "".join(x for k, x in enumerate(frases) if k not in fora and k - 1 not in fora)
                log(f"capítulo {i + 1}: tirei {len(fora)} frase(s) de inscrição a mais")

    if venda and chs:                                  # 30/dez: um dono so para a venda (ver CLAUDE.md)
        stage("venda")
        nome = nome_produto(venda)
        for i in sorted(results):
            results[i], fora = tira_venda(results[i], nome)
            if fora:
                log(f"capítulo {i + 1}: tirei {fora} frase(s) sobre o produto (a venda é escrita à parte)")
        corpo = "\n\n".join(results[i] for i in range(len(chs)))
        antes_ = vendas_anteriores(p.get("id"))
        curta = ("VENDA CURTA: NO MAXIMO 40 palavras, sem ficha do produto (nada de paginas, formato, preco ou garantia).", 0, 48)
        principal = ("VENDA PRINCIPAL: 90 a 130 palavras, com a ficha do produto e como acessar.", 80, 145)
        pedidos = [principal] if venda.get("onde") == "fim" or min(2, int(venda.get("n_ctas") or 2)) < 2 else [curta, principal]
        feitas = []
        aberturas = NAR.sorteia_abertura_venda(os.path.join(os.path.dirname(DIRS["output"]), "opinioes.json"), p.get("id"), len(pedidos))
        log("venda: começo " + " e ".join(aberturas))
        for (regra, mini, maxi), abre in zip(pedidos, aberturas):
            pr = (f"{profile_block(p, [], venda)}\nTITULO: {title}\nROTEIRO QUE O PUBLICO OUVE:\n\"\"\"\n{corpo}\n\"\"\"\n"
                  + (f"COPIAS DE OUTROS VIDEOS DO CANAL (nao repita a dor, a cena nem as frases):\n{antes_}\n" if antes_ else "")
                  + (evitar_frases + "\n" if evitar_frases else "")
                  + (f"TRECHO DE VENDA JA ESCRITO NESTE VIDEO (use outra necessidade e outras frases): {feitas[0]}\n" if feitas else "")
                  + f"\nEscreva SOMENTE um trecho de venda ({regra}) Ele sera colocado entre dois paragrafos do meio do video: "
                  "sem despedida, sem resumo, sem anunciar o que vem depois. Numeros da OFERTA sao copiados exatamente como estao. "
                  "Responda so com o texto a ser narrado.\n" + NAR.pedido_vicios(corpo) + "\n" + NAR.pedido_abertura(abre, antes_ + "\n" + "\n".join(feitas)))
            texto = ""
            for tentativa in (1, 2):
                r = call("draft", CRAFT, pr, cfg, "draft", log).strip().strip('"')
                r = re.sub(r"[\u27e6\u27e7]\s*/?\s*(?:CTA)?\s*[\u27e6\u27e7]?|\[/?CTA\]", "", r)
                texto = " ".join(r.split())
                if mini <= len(texto.split()) <= maxi:
                    break
                pr += f"\nSua resposta anterior tinha {len(texto.split())} palavras. Respeite o tamanho pedido."
            if not texto:
                raise RuntimeError("a venda nao foi escrita (IA sem resposta): gere o roteiro de novo")
            if not mini <= len(texto.split()) <= maxi:
                log(f"atenção: um trecho de venda ficou com {len(texto.split())} palavras (confira)")
            feitas.append(texto)
        for k, t_ in enumerate(feitas):
            results[len(chs) - 1 if k else 0] += f"\n\n⟦CTA⟧{t_}⟦/CTA⟧"
        pos = posiciona_vendas(results, len(chs), SUB_RX, venda.get("onde"))
        log("venda posicionada em ~" + "% e ~".join(map(str, pos)) + "% do roteiro" if pos else "atenção: não reposicionei a venda (confira o ctas.md)")
    antes_rev = {i: results[i] for i in range(len(chs))}
    rep = None                  # 26/dez (pedido do dono): revisao por IA desligada (gastava mais Claude que o plano); DG_ROT_ENXUGA=1 religa
    if os.environ.get("DG_ROT_ENXUGA") == "1" and chs:
        stage("revisão de repetições")
        import revisao_repeticao as RR
        rep = RR.revisa(sys.modules[__name__], results, chs, sub_map, cfg, p.get("language") or "", log, itens, facts)
        stage("validação final")
        venda_facts = facts + ([{"id": "OFERTA", "item": -1, "claim": " ".join(str(x) for x in venda.values())}] if venda and facts else [])
        rep["validacao"] = valida_final(antes_rev, results, chs, itens, venda_facts, contrato, sub_map, venda, rep)
        for x in rep["validacao"]["avisos"]:
            log("atenção (validação final): " + x)
        if rep["validacao"]["bloqueios"]:
            rep["aprovado"] = False
            rep["motivo"] = "; ".join(x for x in [rep.get("motivo")] + rep["validacao"]["bloqueios"] if x)
        log("roteiro APROVADO na revisão e validação final" if rep["aprovado"] else "⚠ roteiro NÃO aprovado: " + rep["motivo"])

    # 3) MONTAGEM
    stage("montagem")
    from idioma_roteiro import fora_do_idioma
    for i in range(len(chs)):
        results[i] = no_idioma(results[i], p.get("language"), cfg, log, f"capítulo {i + 1}")
    description = no_idioma(description, p.get("language"), cfg, log, "descrição")
    idioma_ruim = [i + 1 for i in range(len(chs)) if fora_do_idioma(results[i], _iso(p.get("language"))) > 0.05]
    ctas, antes, total_w = [], 0, sum(len(results[i].split()) for i in range(len(chs))) or 1
    for i in range(len(chs)):
        txt = results[i]
        for m_ in re.finditer(r"⟦CTA⟧(.*?)⟦/CTA⟧", txt, re.S):
            pos = antes + len(txt[:m_.start()].split())
            ctas.append({"cap": i + 1, "tipo": "principal" if len(m_.group(1).split()) > 60 else "ponte", "pos": round(100 * pos / total_w), "texto": m_.group(1).strip()})
        results[i] = re.sub(r"[ \t]*⟦/?CTA⟧[ \t]*", " ", txt).replace("  ", " ").strip() if "⟦" in txt else txt
        antes += len(results[i].split())
    script = "\n\n".join(results[i].strip() for i in range(len(chs)))
    out = os.path.join(DIRS["output"], time.strftime("%Y%m%d-%H%M%S") + "-" + slug(title))
    os.makedirs(out, exist_ok=True)
    open(os.path.join(out, "roteiro.txt"), "w", encoding="utf-8").write(script)
    with open(os.path.join(out, "roteiro_antes_revisao.txt"), "w", encoding="utf-8") as f:
        f.write("\n\n".join(re.sub(r"\s*⟦/?CTA⟧\s*", " ", antes_rev[i]).strip() for i in range(len(chs))))
    if _grava_sanitizacao(out, script, log) is not None:
        script = open(os.path.join(out, "roteiro.txt"), encoding="utf-8").read()
    open(os.path.join(out, "descricao.md"), "w", encoding="utf-8").write(_so_texto(description))
    json.dump(plan, open(os.path.join(out, "plano.json"), "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    if facts:
        open(os.path.join(out, "pesquisa.md"), "w", encoding="utf-8").write(facts_all)
    with open(os.path.join(out, "capitulos.md"), "w", encoding="utf-8") as f:
        for i, c in enumerate(chs):
            f.write(f"## {c['n']}. {c.get('title','')}  ({len(results[i].split())} palavras)\n\n{results[i]}\n\n")
    if venda:
        with open(os.path.join(out, "ctas.md"), "w", encoding="utf-8") as f:
            f.write(f"# CTAs de venda — {venda.get('produto','')}\n\nJá estão dentro do roteiro (roteiro.txt), nos pontos abaixo.\n\n")
            if not ctas:
                f.write("(nenhuma CTA foi marcada pela IA: confira o capítulo final.)\n")
            for n_, c_ in enumerate(ctas, 1):
                f.write(f"## CTA {n_} — {c_['tipo']} · capítulo {c_['cap']} · ~{c_['pos']}% do vídeo\n\n{c_['texto']}\n\n")
    words = len(script.split())
    if itens:                                          # guarda a lista e as fontes por item
        json.dump({"titulo": title, "n": len(itens), "tipo": info_lista.get("tipo"), "criterio": info_lista.get("criterio"),
                   "itens": [{"nome": it["nome"], "aliases": it.get("aliases"), "fontes": it.get("fontes"), "dada": bool(it.get("dada"))} for it in itens],
                   "itens_ausentes": faltou_item}, open(os.path.join(out, "lista.json"), "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    if faltou_item:
        if info_lista.get("perspectiva"):            # nome traduzido/reescrito numa lista de opiniao nao para a producao
            log("atenção: não achei o nome exato destes itens no texto: " + ", ".join(faltou_item)[:200])
            faltou_item = []
    if contrato:
        json.dump({"titulo": title, "promessas": contrato, "pendencias": promessa_ruim}, open(os.path.join(out, "contrato.json"), "w", encoding="utf-8"),
                  indent=2, ensure_ascii=False)
    if promessa_ruim:                                  # 30/nov: a IA juiza erra; so trava o que o regex ve (desmentido explicito)
        duro = {i: m for i, m in promessa_ruim.items() if desmentidos(results.get(i, ""))}
        if not duro:
            log("conferência da promessa: restaram só apontamentos da IA (sem desmentido explícito) — segue, veja contrato.json")
        promessa_ruim = duro
    if rep:
        json.dump(rep, open(os.path.join(out, "repeticoes.json"), "w", encoding="utf-8"), indent=2, ensure_ascii=False)
        if not rep.get("aprovado"):
            open(os.path.join(out, "ATENCAO.txt"), "w", encoding="utf-8").write("ROTEIRO NAO ENVIADO: " + rep.get("motivo", "") + "\n")
            raise RoteiroParado(f"ROTEIRO SEGURADO: {rep.get('motivo')}. Rascunho salvo em {os.path.basename(out)} (não foi enviado). Gere de novo quando a IA voltar.")
    if regua_ruim:
        open(os.path.join(out, "ATENCAO.txt"), "w", encoding="utf-8").write("ROTEIRO NAO ENVIADO: ficou abaixo da referencia.\n" + regua_ruim + "\n")
        raise RoteiroParado(f"ROTEIRO PARADO: ficou abaixo da referência ({regua_ruim}). Rascunho salvo em {os.path.basename(out)} (não foi enviado).")
    if idioma_ruim:
        open(os.path.join(out, "ATENCAO.txt"), "w", encoding="utf-8").write(
            f"ROTEIRO NAO ENVIADO: capitulo(s) {idioma_ruim} fora do idioma do canal ({p.get('language')}).\n")
        raise RoteiroParado(f"ROTEIRO PARADO: saiu fora do idioma do canal ({p.get('language')}). Rascunho salvo em {os.path.basename(out)} (não foi enviado).")
    if promessa_ruim:
        open(os.path.join(out, "ATENCAO.txt"), "w", encoding="utf-8").write(
            "ROTEIRO NAO ENVIADO: mesmo depois de reescrever, o texto ainda desmente ou nao cumpre o titulo.\n"
            + "\n".join(f"capitulo {i + 1}: {m}" for i, m in sorted(promessa_ruim.items())) + "\n")
        raise RoteiroParado(f"ROTEIRO PARADO: o texto ainda desmente ou não cumpre o título no(s) capítulo(s) "
                            f"{', '.join(str(i + 1) for i in sorted(promessa_ruim))}. Rascunho salvo em {os.path.basename(out)} (não foi enviado).")
    if faltou_item and os.environ.get("DG_ROT_PARA_ITEM") == "1":   # 4/dez: padrao = nao para (o log avisa)
        open(os.path.join(out, "ATENCAO.txt"), "w", encoding="utf-8").write(
            "ROTEIRO NAO ENVIADO: o texto nao entrega o que o titulo promete.\nItens que ficaram de fora mesmo depois de reescrever: " + ", ".join(faltou_item) + "\n")
        raise RoteiroParado(f"ROTEIRO PARADO: depois de reescrever, estes itens do título ficaram de fora: {', '.join(faltou_item)[:160]}. "
                            f"Rascunho salvo em {os.path.basename(out)} (não foi enviado).")
    dados = None
    if facts:                                          # selo de confianca dos dados (aparece no historico; trava o envio automatico se nao verificado)
        rodou = bool(ver_stats.get("rodou"))
        verificado = rodou and (ver_stats.get("confirmados", 0) + ver_stats.get("contraditos", 0) > 0 or ver_stats.get("sem_verificar", 0) == 0)
        dados = {"fatos": len(facts), "confirmados": ver_stats.get("confirmados", 0), "contraditos": ver_stats.get("contraditos", 0),
                 "sem_verificar": ver_stats.get("sem_verificar", 0), "frases_suspeitas": aud_stats["suspeitas"], "frases_corrigidas": aud_stats["corrigidas"],
                 "itens": len(itens), "verificado": bool(verificado)}
        json.dump(dados, open(os.path.join(out, "confianca.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    log(f"PRONTO: {words} palavras em {int(time.time()-t0)}s")
    return {"dir": out, "words": words, "seconds": int(time.time() - t0), "usage": cfg["_usage"], "dados": dados,
            "venda": bool(venda), "files": ["roteiro.txt", "descricao.md", "capitulos.md", "plano.json"] + (["pesquisa.md"] if facts else []) + (["lista.json"] if itens else []) + (["ctas.md"] if venda else []) + (["contrato.json"] if contrato else [])}


# ── ADAPTACAO CULTURAL de um roteiro pronto para outro idioma/publico (barata: 1 chamada esperta curta + DeepSeek + correcoes pontuais) ──
def adapta(job, cfg):
    """1) IA esperta (role 'plan') le o roteiro uma vez e devolve a DIRECAO (trocas culturais, tom, glossario, titulo).
    2) IA barata (role 'draft') escreve cada bloco ja no idioma e publico novos, seguindo a direcao.
    3) IA esperta revisa so o texto novo e devolve CORRECOES PONTUAIS (achar/trocar), aplicadas aqui: nada e reescrito por inteiro."""
    cfg = dict(cfg)
    cfg["_usage"] = {}
    log, stage = job["log"], job["stage"]
    p = job["profile"]
    src, src_title = job["src_text"], job["src_title"]
    lang = p.get("language") or "o idioma de destino"
    pub = p.get("audience") or p.get("target_culture") or f"publico nativo de {lang}"
    guia = (p.get("culture_guide") or "")[:1800]
    t0 = time.time()
    alvo = f"IDIOMA DE DESTINO: {lang}\nPUBLICO DE DESTINO: {pub}" + (f"\nGUIA CULTURAL DO PUBLICO:\n{guia}" if guia else "") + \
        (f"\nOBSERVACOES DO DONO: {p['instructions']}" if p.get("instructions") else "") + (f"\nPROIBIDO: {p['banned']}" if p.get("banned") else "")

    stage("direção da adaptação")
    brief = call_json("plan", "Voce e um editor de roteiros de YouTube e especialista em adaptacao cultural entre publicos.",
                      f"""{alvo}

Abaixo esta um roteiro que JA funciona (idioma de origem: {job.get('src_lang') or 'detecte'}). Ele sera levado para outro publico. NAO e traducao literal: o publico de destino deve sentir que foi feito para ele.
Leia o roteiro e devolva a DIRECAO DA ADAPTACAO, curta e objetiva (e ela que guiara um tradutor barato, que so ve um bloco por vez). SOMENTE JSON:
{{"titulo": "titulo do video adaptado, no idioma de destino, forte e natural (nao traduzido ao pe da letra), mantendo a mesma promessa",
 "tom": "como esse publico fala e confia: formalidade, tratamento (tu/voce/Sie...), humor, ritmo, o que soa artificial",
 "trocas": [{{"original": "exemplo/unidade/comparacao/lugar/referencia/expressao do original", "adaptado": "equivalente que o publico de destino reconhece e que cumpre a MESMA funcao", "porque": "curto"}}],
 "manter": ["nomes proprios, numeros e fatos que ficam exatamente como estao"],
 "glossario": [{{"origem": "termo", "destino": "termo preciso"}}],
 "evitar": ["o que no original soaria estranho, ofensivo ou sem sentido para esse publico"],
 "estrutura": "em 1 frase: a estrutura narrativa (hook, viradas, payoffs) que NAO pode mudar"}}
No maximo 40 trocas, so as que realmente importam. Unidades e moeda: converta para o padrao do publico quando o numero for citado de forma aproximada; mantenha exato quando for dado tecnico.

TITULO ORIGINAL: {src_title}
ROTEIRO:
{src}""", cfg, "plan", log)
    log(f"direção pronta: {len(brief.get('trocas') or [])} trocas culturais ({int(time.time()-t0)}s)")
    brief_txt = json.dumps({k: brief.get(k) for k in ("tom", "trocas", "manter", "glossario", "evitar", "estrutura")}, ensure_ascii=False)

    paras = [x.strip() for x in re.split(r"\n\s*\n", src) if x.strip()]
    blocos, atual, n = [], [], 0
    for x in paras:
        w = len(x.split())
        if atual and n + w > 450:
            blocos.append(atual)
            atual, n = [], 0
        atual.append(x)
        n += w
    if atual:
        blocos.append(atual)
    stage("tradução adaptada")

    def traduz(i):
        ant = blocos[i - 1][-1] if i else ""
        dep = blocos[i + 1][0] if i + 1 < len(blocos) else ""
        pr = f"""{alvo}

DIRECAO DA ADAPTACAO (obrigatoria):
{brief_txt}

Voce escreve o BLOCO {i+1} de {len(blocos)} de um roteiro NARRADO para YouTube. Reescreva-o no idioma de destino, para o publico de destino, soando como um narrador nativo (nao como traducao): mesma ordem de ideias, mesmas revelacoes e mesmo ritmo, mas com as trocas culturais e o tom da direcao. Mantenha os paragrafos. Nao acrescente nem corte ideias. Nao cumprimente nem recapitule.
{('(contexto, NAO traduza) paragrafo anterior: ' + ant) if ant else 'ESTE E O COMECO DO VIDEO.'}
{('(contexto, NAO traduza) proximo paragrafo: ' + dep) if dep else 'ESTE E O FIM DO VIDEO.'}

BLOCO A ADAPTAR:
{chr(10).join(blocos[i])}

Responda SOMENTE com o texto adaptado, sem comentarios."""
        t = call("draft", "Voce e um narrador e adaptador nativo, preciso e natural. Escreva apenas a narracao pedida.", pr, cfg, "draft", log)
        log(f"bloco {i+1}/{len(blocos)} adaptado")
        return i, no_idioma(t.strip(), lang, cfg, log, f"bloco {i + 1}")

    res = {}
    with ThreadPoolExecutor(max_workers=min(len(blocos), 6)) as ex:
        for f in as_completed([ex.submit(traduz, i) for i in range(len(blocos))]):
            i, t = f.result()
            res[i] = t
    texto = "\n\n".join(res[i] for i in range(len(blocos)))

    stage("curadoria")
    patches = []
    try:
        q = call_json("plan", "Voce e um revisor nativo de adaptacao cultural, rigoroso e economico.",
                      f"""{alvo}

DIRECAO DA ADAPTACAO usada:
{brief_txt}

Abaixo esta o roteiro JA adaptado. Procure SO problemas reais: trecho que soa traduzido ou nao nativo, referencia/unidade/exemplo que o publico de destino nao reconhece, tratamento ou tom errado, sobra de palavra do idioma de origem, erro de glossario, frase estranha ou sem sentido.
NAO reescreva o texto. Devolva CORRECOES PONTUAIS. SOMENTE JSON:
{{"correcoes": [{{"achar": "trecho EXATO copiado do texto (de 3 a 40 palavras)", "trocar": "como deve ficar", "porque": "curto"}}]}}
No maximo 30 correcoes; nenhuma se o texto estiver bom.

TEXTO ADAPTADO:
{texto}""", cfg, "plan", log)
        for c_ in q.get("correcoes") or []:
            if isinstance(c_, dict) and c_.get("achar") and c_.get("trocar") and texto.count(c_["achar"]) == 1:
                texto = texto.replace(c_["achar"], c_["trocar"], 1)
                patches.append(c_)
        log(f"curadoria: {len(patches)} correção(ões) aplicada(s) de {len(q.get('correcoes') or [])} sugerida(s)")
    except Exception as e:  # noqa: BLE001
        log(f"curadoria falhou (o texto adaptado segue sem ela): {str(e)[:120]}")

    ratio = len(texto.split()) / max(1, len(src.split()))
    if not 0.6 < ratio < 1.6:
        log(f"AVISO: o texto adaptado tem {len(texto.split())} palavras contra {len(src.split())} do original")

    descricao = ""
    if job.get("src_desc"):
        try:
            descricao = call("draft", "Voce e especialista em descricoes de YouTube.",
                             f"""{alvo}
Adapte (nao traduza literalmente) esta descricao de video para o idioma e publico de destino. Titulo do video adaptado: {brief.get('titulo') or src_title}.
Mantenha a estrutura (gancho, capitulos com marcacao de tempo, fontes); mantenha as fontes e URLs como estao; adapte o texto. Responda so com a descricao.

{job['src_desc']}""", cfg, "draft", log)
        except Exception as e:  # noqa: BLE001
            log(f"descrição não adaptada: {str(e)[:100]}")

    titulo = str(brief.get("titulo") or src_title).strip()
    out = os.path.join(DIRS["output"], time.strftime("%Y%m%d-%H%M%S") + "-" + slug(titulo))
    os.makedirs(out, exist_ok=True)
    open(os.path.join(out, "roteiro.txt"), "w", encoding="utf-8").write(texto)
    _grava_sanitizacao(out, texto, log)
    files = ["roteiro.txt"]
    if descricao:
        open(os.path.join(out, "descricao.md"), "w", encoding="utf-8").write(_so_texto(descricao))
        files.append("descricao.md")
    json.dump({"origem": src_title, "idioma": lang, "publico": pub, "direcao": brief, "correcoes": patches}, open(os.path.join(out, "adaptacao.json"), "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    files.append("adaptacao.json")
    log(f"PRONTO: {len(texto.split())} palavras em {int(time.time()-t0)}s")
    return {"dir": out, "words": len(texto.split()), "seconds": int(time.time() - t0), "usage": cfg["_usage"], "venda": False, "files": files, "title": titulo, "idioma": lang}



PRESETS = {
    "agy_ultra": {"label": "AGY Google Ultra (Recomendado) — 100% no AGY, Zero Claude externo",
                  "desc": "Distribui entre os modelos do seu Google Ultra: Claude Sonnet 4.6 planeja e escreve, Gemini 4 Carbon lê referências e revisa, Gemini 3.8 Flash pesquisa na web e faz a descrição. Seu Claude CLI externo fica 100% poupado de reserva.",
                  "roles": {"plan": "agy-cli:sonnet", "draft": "agy-cli:sonnet", "qa": "agy-cli:carbon", "desc": "agy-cli:flash", "blueprint": "agy-cli:carbon", "research": "agy-cli:flash"}},
    "agy_escala": {"label": "AGY Google Ultra + DeepSeek — Escala Extrema (dezenas de roteiros/dia)",
                   "desc": "AGY Ultra faz referências (Gemini 4), pesquisa web (Flash), plano (Sonnet 4.6) e revisão (Gemini 4); DeepSeek escreve os capítulos em paralelo. Zero Claude externo.",
                   "roles": {"plan": "agy-cli:sonnet", "draft": "deepseek:deepseek-chat", "qa": "agy-cli:carbon", "desc": "agy-cli:flash", "blueprint": "agy-cli:carbon", "research": "agy-cli:flash"}},
    "claude_tudo": {"label": "Qualidade máxima — Claude CLI em tudo",
                    "desc": "Gasta mais da assinatura Claude CLI externa. Bom só para comparar.",
                    "roles": {"plan": "claude-cli:sonnet", "draft": "claude-cli:sonnet", "qa": "claude-cli:haiku", "desc": "claude-cli:haiku", "blueprint": "claude-cli:sonnet", "research": "claude-cli:sonnet"}},
    "equilibrado": {"label": "Equilibrado (antigo) — ChatGPT pesquisa, Claude planeja e revisa, DeepSeek escreve",
                    "desc": "Usa Claude CLI no plano e na revisão.",
                    "roles": {"plan": "claude-cli:sonnet", "draft": "deepseek:deepseek-chat", "qa": "claude-cli:haiku", "desc": "deepseek:deepseek-chat", "blueprint": "claude-cli:sonnet", "research": "codex-cli:default"}},
    "economia": {"label": "Economia de Claude (antigo) — Claude CLI só no plano",
                 "desc": "Por roteiro o Claude CLI faz o plano; escrita e revisão no DeepSeek, pesquisa no ChatGPT.",
                 "roles": {"plan": "claude-cli:sonnet", "draft": "deepseek:deepseek-chat", "qa": "deepseek:deepseek-chat", "desc": "deepseek:deepseek-chat", "blueprint": "claude-cli:sonnet", "research": "codex-cli:default"}},
    "turbo": {"label": "Velocidade máxima — ChatGPT + DeepSeek",
              "desc": "Plano e pesquisa no ChatGPT, escrita e revisão no DeepSeek, referências no AGY Ultra.",
              "roles": {"plan": "codex-cli:default", "draft": "deepseek:deepseek-chat", "qa": "deepseek:deepseek-chat", "desc": "deepseek:deepseek-chat", "blueprint": "agy-cli:carbon", "research": "codex-cli:default"}},
}


def cli_status():
    out = {}
    agy_exe = _AGY_BIN()
    if not (shutil.which(agy_exe) or os.path.exists(agy_exe)):
        out["agy"] = {"ok": False, "msg": "programa agy não instalado"}
    else:
        try:
            r = subprocess.run([shutil.which(agy_exe) or agy_exe, "models"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=25)
            txt = (r.stdout + r.stderr).strip()
            ok = r.returncode == 0 and "sign in" not in txt.lower()
            out["agy"] = {"ok": ok, "msg": "conectado (Claude Sonnet 4.6 · Gemini 4 Carbon · Flash)" if ok else "sem login (rode no Terminal: agy)"}
        except Exception as ex:
            out["agy"] = {"ok": False, "msg": str(ex)[:100]}
    for name, cmd in (("claude", ["claude", "auth", "status"]), ("codex", ["codex", "login", "status"])):
        if not shutil.which(cmd[0]):
            out[name] = {"ok": False, "msg": "programa não instalado"}
            continue
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
            txt = (r.stdout + r.stderr).strip()
            ok = r.returncode == 0 and ('loggedIn": true' in txt or "Logged in" in txt)
            out[name] = {"ok": ok, "msg": "conectado" if ok else "não está logado (rode no Terminal: %s login)" % cmd[0]}
        except Exception as ex:
            out[name] = {"ok": False, "msg": str(ex)[:100]}
    return out
