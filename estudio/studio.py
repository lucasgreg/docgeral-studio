# -*- coding: utf-8 -*-
"""studio.py - the screen of the DOC GERAL STUDIO, on the student's own computer.

    python estudio/studio.py              # opens http://127.0.0.1:<free port> in the browser
    python estudio/studio.py --porta 7788 --sem-abrir

One page (ui.html): Estúdio (new video, mass production, progress of every video, projects) · Áudio · Estilo de edição
· Configurações · Como usar. Standard library only (http.server): nothing else to install for the screen.

The queue ("smart parallelism"): while a video renders, the next one prepares (voice, plan, downloads, choices,
pictures); renders never overlap (motor/trava_render.py). So at most 2 runs are alive: one rendering (or waiting for its
turn to render) and one preparing. The third starts when the second gets its turn to render. Every run is its own
process, with its own settings in its own environment. A run that ends well is delivered to output/<name>/<name>.mp4
and its provisional material is deleted (entrega.py, only after the MP4 is proven whole).

Safety:
  * listens on 127.0.0.1 only; the Host header must be this address (no other site can reach it through DNS tricks);
  * every /api/* call needs the header X-DG: 1 (a page on another site cannot send it without a preflight);
  * no route reads a path the browser writes: files come out of projetos/<slug>/ with the slug checked;
  * keys are saved in dados/chaves.json and NEVER sent back: the screen only learns "saved" and a mask;
  * stopping or deleting a video kills only its own process tree;
  * the screen shows only short progress sentences written here; the technical logs stay in the project folder.
"""
import json
import math
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent
MOTOR = RAIZ / "motor"
sys.path.insert(0, str(MOTOR))
sys.path.insert(0, str(AQUI))
import avisos  # noqa: E402
import base  # noqa: E402
import checar  # noqa: E402
import entrega  # noqa: E402
import estilos  # noqa: E402
import idioma  # noqa: E402
import processos  # noqa: E402
import roteirista  # noqa: E402   (Roteiros: gerador de roteiros ligado a fila de producao)
import shorts  # noqa: E402   (Shorts, 8/dez: fatia o vídeo longo em Shorts verticais; trabalho pesado em shorts_motor.py)

UI = AQUI / "ui.html"
PLANO = RAIZ / "PLANO_DOCUMENTARIOS.html"
FILA_F = base.DADOS / "fila.json"                  # the queue of scripts waiting (settings saved with each one)
_FL = threading.Lock()                              # the queue file (short holds only)
_DISP = threading.Lock()                            # one video starting at a time (the language check can take seconds)
_PE = threading.Lock()                              # read-modify-write of a pedido.json
FALHAS = []                                         # scripts the queue could not start (shown once on screen)
CHAVES_F = base.DADOS / "chaves.json"
CONFIG_F = base.DADOS / "config.json"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
RX_SLUG = re.compile(r"^[a-z0-9][a-z0-9_-]{0,60}$")
RX_ID = re.compile(r"^[a-f0-9]{8}$")
EXT_MUSICA = (".wav", ".mp3", ".m4a", ".ogg", ".flac")
NOME_MOTOR = {"codex": "Codex", "claude": "Claude", "gemini": "Gemini", "agy": "agy", "deepseek": "DeepSeek"}
ETAPAS = ["voz", "plano", "busca", "downloads", "escolha", "imagens", "render", "mix", "revisao"]
# share of the time of each stage (measured 27/set, a 5-min video: preparing ~12 min, render ~23 min) - the bar follows time
PESO = {"voz": 1, "plano": 3, "busca": 2, "downloads": 3, "escolha": 3, "imagens": 2, "render": 22, "mix": 1, "revisao": 6}
MAX_ATIVOS = max(1, int(os.environ.get("DG_MAX_ATIVOS") or 5))   # 21/dez: todos preparam juntos; só 1 renderiza por vez (trava_render)
_LOCK = threading.Lock()
TRAB = {"procs": {}, "slug": ""}                    # slug -> Popen of the runs started by this studio
_CHECK = {"itens": None, "quando": 0.0}


# ── small helpers ─────────────────────────────────────────────────────────────────────────────────────
def le_json(p, padrao):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:                                  # noqa: BLE001
        return padrao


def grava_json(p, obj):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(str(p) + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    base.troca(tmp, p)


def sem_imagem(slug):
    """24/dez: '' = as imagens andam; 'vez' = esperando a vez no DarkPlanner; 'cota' = o app parado sem cota e nenhuma
    imagem nova ha 2 min. Nesses dois casos o relogio do video nao conta."""
    pasta = base.PROJETOS / slug
    dp = [x for x in _linhas(pasta / "motor" / "run.log") if "DarkPlanner" in x]
    if not dp:
        return ""
    if "esperando a vez (o app" in dp[-1]:
        return "vez"
    if "quota_reached" not in dp[-1]:
        return ""
    novas = [f.stat().st_mtime for f in (pasta / "motor" / "img").glob("c_*.png")]
    return "" if novas and time.time() - max(novas) < 120 else "cota"


def _conta_sem_imagem(dt):
    for s_ in ativos():
        pasta = base.PROJETOS / s_
        if le_json(pasta / "espera_render.json", {}).get("inicio") or not sem_imagem(s_):
            continue                                    # a espera do render ja desconta o mesmo intervalo
        f = pasta / "espera_imagem.json"
        grava_json(f, {"total": float(le_json(f, {}).get("total") or 0) + dt})


def tempo_gasto(slug, pe, correndo=False):
    """Segundos em que o video de fato rodou (parado, na fila ou com o computador desligado nao conta).
    pedido.json: "gasto" = rodadas ja fechadas; "desde" = inicio da rodada aberta. Se o processo ja acabou e ninguem
    fechou a conta (estudio fechado), vale ate a ultima escrita nos logs."""
    pasta = base.PROJETOS / slug
    gasto, desde = pe.get("gasto"), pe.get("desde")
    if desde is None and correndo:                     # video comecado antes desta conta existir
        try:
            desde = (pasta / "pid.txt").stat().st_mtime
        except OSError:
            desde = None
    if gasto is None and desde is None:                # video antigo: so da para confiar se nunca foi retomado
        ini, fim = pe.get("inicio"), pe.get("fim")
        return max(0.0, fim - ini) if ini and fim and not pe.get("retomadas") else 0.0
    total = float(gasto or 0)
    if desde:
        ate = time.time()
        if not correndo:
            vistos = [(pasta / n).stat().st_mtime for n in ("diretor.log", "motor/run.log", "diretor/voz.log") if (pasta / n).exists()]
            ate = max(vistos) if vistos else desde
        total += max(0.0, ate - desde)
    try:                                               # 21/dez: esperar a vez do render e stand-by: nao conta como tempo do video
        er = json.loads((pasta / "espera_render.json").read_text(encoding="utf-8"))
        parado = float(er.get("total") or 0) + (max(0.0, time.time() - float(er["inicio"])) if er.get("inicio") and correndo else 0.0)
        total = max(0.0, total - parado)
    except (OSError, ValueError, TypeError):
        pass
    total = max(0.0, total - float(le_json(pasta / "espera_imagem.json", {}).get("total") or 0))
    return total


def muda_pedido(slug, **campos):
    """Changes some fields of projetos/<slug>/pedido.json without losing a change made at the same time elsewhere."""
    with _PE:
        f = base.PROJETOS / slug / "pedido.json"
        pe = le_json(f, {})
        for k, v in campos.items():
            if v is None:
                pe.pop(k, None)
            else:
                pe[k] = v
        grava_json(f, pe)
        return pe


def slug_de(nome):
    import unicodedata
    s = unicodedata.normalize("NFKD", nome or "").encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:48] or "video"
    base_s, n = s, 2
    while (base.PROJETOS / s).exists():
        s, n = f"{base_s}-{n}", n + 1
    return s


def pasta_ok(slug):
    return bool(RX_SLUG.match(slug or "")) and (base.PROJETOS / slug).is_dir()


def vivo(pid):
    """Is this PID a live Python process? Asked straight to Windows (instant). `tasklist` took 1-3 s per call and, with
    runs adopted after a studio restart, the screen's polling piled them up until the studio stopped answering."""
    if not pid:
        return False
    if os.name != "nt":                                      # Mac: the same rule, through ps (a reused PID is not our run)
        try:
            r = subprocess.run(["ps", "-o", "stat=,command=", "-p", str(int(pid))], capture_output=True, text=True, timeout=5)
        except (OSError, ValueError, subprocess.SubprocessError):
            return False
        return "python" in r.stdout.lower() and not r.stdout.lstrip().startswith("Z")
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(0x1000, False, int(pid))              # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    try:
        cod = wintypes.DWORD()
        if not k32.GetExitCodeProcess(h, ctypes.byref(cod)) or cod.value != 259:     # 259 = STILL_ACTIVE
            return False
        buf, n = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):              # a reused PID is not our run
            return Path(buf.value).name.lower().startswith("python")
        return True
    finally:
        k32.CloseHandle(h)


_ATIVOS = {"quando": 0.0, "lista": []}


def ativos():
    """The slugs of the runs alive now (started here, or before a studio restart: their pid.txt). One answer per second
    at most: a single screen refresh asks many times."""
    if time.time() - _ATIVOS["quando"] < 1.0:
        return list(_ATIVOS["lista"])
    vivos = [s for s, p in list(TRAB["procs"].items()) if p.poll() is None]
    for d in base.PROJETOS.glob("*/pid.txt") if base.PROJETOS.exists() else []:
        s = d.parent.name
        if s in vivos or s in TRAB["procs"]:
            continue
        try:
            if vivo(int(d.read_text().strip())):
                vivos.append(s)
        except (ValueError, OSError):
            pass
    _ATIVOS.update(quando=time.time(), lista=list(vivos))
    return vivos


def _esquece_ativos():
    """A run started or ended: the next question is answered fresh (the queue rule depends on it)."""
    _ATIVOS["quando"] = 0.0


def rodando():
    """One slug alive (the one rendering first): the old single-video screens and routes use this."""
    a = ativos()
    return next((s for s in a if fase(s) == "render"), a[0] if a else "")


def _eventos(slug):
    ev = {}
    for ln in _linhas(base.PROJETOS / slug / "diretor.log"):
        if ln.startswith("@@ ") and '"falhou"' not in ln:
            try:
                d = json.loads(ln[3:])
                ev[d.pop("etapa")] = d
            except (ValueError, KeyError):
                pass
    return ev


def fase(slug):
    """'render' once the run reached its render (rendering or waiting for the turn), else 'preparo'."""
    ev = _eventos(slug)
    return "render" if any(k in ev for k in ("render", "revisao", "pronto")) else "preparo"


def pode_comecar():
    a = ativos()
    # permite 2 ativos simultâneos (em qualquer fase: preparo ou render)
    # o trava_render.py já garante que só 1 renderiza por vez
    return len(a) < MAX_ATIVOS


_CHK_RODA = threading.Lock()                       # one checking of the computer at a time


def _calcula(forca=False):
    with _CHK_RODA:
        if not forca and _CHECK["itens"] is not None and time.time() - _CHECK["quando"] <= 600:
            return _CHECK["itens"]
        itens = checar.tudo(rapido=not forca and _CHECK["itens"] is None)
        with _LOCK:
            _CHECK.update(itens=itens, quando=time.time())
        return itens


def checagem(forca=False, esperar=True):
    """What this computer has (checar.tudo). The screen never waits for it (esperar=False): it gets the last answer and a
    new one is made in the background - measured 27/set with the PC at 100 %: a fresh check took over 120 s."""
    if esperar:
        return _calcula(forca)
    velho = _CHECK["itens"] is None or time.time() - _CHECK["quando"] > 600
    if velho and not _CHK_RODA.locked():
        threading.Thread(target=_calcula, daemon=True).start()
    return _CHECK["itens"]


def duracao(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True, creationflags=NOWIN)
    try:
        return base.duracao_ffprobe(r.stdout)            # (ffprobe 9.0.2 may answer twice: the first line counts)
    except ValueError:
        return 0.0


def video_de(slug):
    """The finished MP4 of a project: in output/ once delivered, else in the project folder ('' = none)."""
    pe = le_json(base.PROJETOS / slug / "pedido.json", {})
    if pe.get("entregue"):
        p = base.RAIZ / pe["entregue"]
        if p.exists() and entrega._dentro(p, entrega.OUTPUT):
            return p
    p = base.PROJETOS / slug / f"{slug}.mp4"
    return p if p.exists() else ""


# ── a run ────────────────────────────────────────────────────────────────────────────────────────────
def _valida(ped):
    texto = (ped.get("roteiro") or "").strip()
    if len(texto.split()) < 30:
        return "o roteiro está curto demais (mínimo 30 palavras)."
    erro = _falta_voz(ped)
    if erro:
        return erro
    if not _voz_dp(ped) and not re.sub(r"[^A-Za-z0-9]", "", ped.get("voz") or ""):
        return "falta a voz do Fish Audio (escolha em Áudio › Biblioteca ou no estilo)."
    return ""                                          # AI pictures with no engine named = the Flow (the default)


def dp_imagens_ativo():
    try:
        import dp_imagens
        return dp_imagens.ativo()
    except Exception:                                  # noqa: BLE001
        return False


def dp_imagens_conf(novo=None):
    """Configurações › Imagens pelo DarkPlanner: lê (e com `novo`, grava) dados/imagens_dp.json."""
    import dp_imagens
    f = dp_imagens.CONF_F
    if novo is not None:
        c = dp_imagens.conf()
        if "ativo" in novo and "acao" not in novo:
            c["ativo"] = bool(novo["ativo"])
        if str(novo.get("pasta") or "").strip() and "acao" not in novo:
            c["pasta"] = str(novo["pasta"]).strip()
        if novo.get("espera_min") and "acao" not in novo:
            c["espera_min"] = max(5, min(120, int(novo["espera_min"])))
        if "auto" in novo and "acao" not in novo:
            c["auto"] = bool(novo["auto"])
        if novo.get("modelo") in ("auto", "nano_banana_2", "nano_banana_2_lite", "nano_banana_pro") and "acao" not in novo:
            c["modelo"] = novo["modelo"]
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(c, ensure_ascii=False, indent=1), encoding="utf-8")
    import dp_api
    if str((novo or {}).get("chave") or "").strip():
        dp_api.grava_chave(novo["chave"])
    if (novo or {}).get("acao") == "testar":
        return dp_api.testa()
    if (novo or {}).get("acao") == "abrir":
        subprocess.Popen(["open", "-a", "Dark Planner"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    c = dp_imagens.conf()
    esperas = []
    pasta_esp = base.RAIZ / "dados" / "dp_espera"
    for ef in sorted(pasta_esp.glob("*.json"), key=lambda q: q.stat().st_mtime) if pasta_esp.is_dir() else []:
        e = le_json(ef, {})
        pidf = base.PROJETOS / str(e.get("slug") or "") / "pid.txt"
        try:
            vivo_ = vivo(int(pidf.read_text().strip()))
        except (OSError, ValueError):
            vivo_ = False
        if not e or not vivo_ or time.time() - float(e.get("desde") or 0) > (c["espera_min"] + 10) * 60:   # video parado/morto: o aviso sai da tela
            ef.unlink(missing_ok=True)
            continue
        if e.get("arquivo"):
            try:
                ap = Path(e["arquivo"])
                e["texto"] = ap.read_text(encoding="utf-8") if base.PROJETOS in ap.parents and ap.stat().st_size < 400000 else ""
            except OSError:
                e["texto"] = ""
        esperas.append(e)
    return {**c, "app": Path("/Applications/Dark Planner.app").exists(), "mac": sys.platform == "darwin",
            "esperando": (esperas[0] if esperas else None), "esperas": esperas, "tem_chave": bool(dp_api.chave())}


def dp_voz_espera():
    """2/dez: narracoes do DarkPlanner travadas na API, esperando o aluno gerar no site (darkplanner._abre_site)."""
    out = []
    pasta = base.RAIZ / "dados" / "dp_voz_espera"
    for ef in sorted(pasta.glob("*.json"), key=lambda q: q.stat().st_mtime) if pasta.is_dir() else []:
        e = le_json(ef, {})
        pidf = base.PROJETOS / str(e.get("slug") or "") / "pid.txt"
        try:
            vivo_ = vivo(int(pidf.read_text().strip()))
        except (OSError, ValueError):
            vivo_ = False
        if not e or not vivo_ or time.time() - float(e.get("desde") or 0) > 3 * 3600:
            ef.unlink(missing_ok=True)
            continue
        try:
            ap = Path(e.get("arquivo") or "")
            e["texto"] = ap.read_text(encoding="utf-8") if base.PROJETOS in ap.parents and ap.stat().st_size < 400000 else ""
        except OSError:
            e["texto"] = ""
        e["min"] = int((time.time() - float(e.get("desde") or time.time())) / 60)
        out.append(e)
    return {"esperas": out}


def flow_ritmo(novo=None):
    """Configurações › Contas do Flow › Ritmo de envio: read (and with `novo`, save) dados/flow_contas/_ritmo_conf.json."""
    f = RAIZ / "dados" / "flow_contas" / "_ritmo_conf.json"
    if novo is not None:
        try:
            iv = [float(x) for x in (novo.get("intervalo") or [3, 5])][:2]
            c = {"intervalo": [max(.5, min(iv)), max(.5, max(iv))], "no_ar": max(1, min(20, int(novo.get("no_ar") or 12))),
                 "paralelo": bool(novo.get("paralelo")), "visivel": bool(novo.get("visivel"))}
        except (TypeError, ValueError):
            return {"erro": "valores inválidos"}
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(c, ensure_ascii=False, indent=1), encoding="utf-8")
    try:
        sys.path.insert(0, str(RAIZ / "motor"))
        from flow_rc import gerador_flow as GF, contas as CTF
        c = GF.conf_ritmo()
        c["contas"] = [{"apelido": r.name, "no_ar": GF.no_ar_da_conta(r)} for r in CTF.listar("flow_img")]
        return c
    except Exception as e:                                             # noqa: BLE001
        return {"erro": f"{type(e).__name__}: {str(e)[:120]}"}


def _voz_dp(ped):
    """The DarkPlanner voice this video speaks with; '' = Fish."""
    op = ped.get("opcoes") or {}
    return re.sub(r"[^A-Za-z0-9_-]", "", str(op.get("voz_dp") or "")) if op.get("motor_voz") == "darkplanner" else ""


def _falta_voz(ped):
    """What is missing for this video's voice engine, in words for the screen; '' = nothing."""
    if (ped.get("opcoes") or {}).get("motor_voz") == "darkplanner":
        if not _voz_dp(ped):
            return "falta escolher a voz do DarkPlanner (Estilo de edição › Voz)."
        return "" if "darkplanner" in checar.chaves() else "falta a chave do DarkPlanner (Configurações › Chaves)."
    return "" if "fish" in checar.chaves() else "falta a chave do Fish Audio (Configurações › Chaves)."


def gerar(ped):
    """A new video from the queue: its folder, its script, and the run."""
    erro = _valida(ped)
    if erro:
        return {"erro": erro}
    texto = (ped.get("roteiro") or "").strip()
    slug = ped.get("slug") or ""                       # reserved by the queue; its folder may exist from a start that
    pasta = base.PROJETOS / slug if RX_SLUG.match(slug) else None      # a closed studio left half-done
    if pasta is None or (pasta / "pedido.json").exists():
        slug = slug_de(ped.get("nome") or " ".join(texto.split()[:6]))
        pasta = base.PROJETOS / slug
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / "roteiro.txt").write_text(texto, encoding="utf-8")
    ped = dict(ped, voz=re.sub(r"[^A-Za-z0-9]", "", ped.get("voz") or ""))
    if ped.get("herda_roteiro") and not ped.get("herda_de"):               # 17/nov: this video is the CHILD of another one
        for f in sorted(base.PROJETOS.glob("*/pedido.json")):                # (the script it was adapted from)
            pe = le_json(f, {})
            if pe.get("roteiro_dir") == ped["herda_roteiro"] and f.parent.name != slug:
                ped = dict(ped, herda_de=f.parent.name)
                break
    return _dispara(slug, ped, novo=True)


def _continua(slug):
    if slug in ativos():
        return {"erro": "esse vídeo já está sendo feito."}
    if not pasta_ok(slug) or not (base.PROJETOS / slug / "roteiro.txt").exists():
        return {"erro": "não achei esse projeto."}
    ped = le_json(base.PROJETOS / slug / "pedido.json", {})
    erro = _falta_voz(ped)
    if erro:
        return {"erro": erro}
    return _dispara(slug, ped, novo=False)


def _env_chaves(env):
    ch = checar.chaves()
    for k, var in checar.ENV_CHAVE.items():
        env.pop(var, None)
        if k in ch:
            env[var] = ch[k]
    return env


def _dispara(slug, ped, novo):
    pasta = base.PROJETOS / slug
    voz = ped.get("voz") or ""
    filas = ped.get("filas") or {}
    ok = lambda xs, validos: ",".join(x for x in (xs or []) if x in validos)
    op = ped.get("opcoes") or {}
    motor_ia = ped.get("motor_ia") or ""
    # 27/set: the Codex draws ONLY when the style picked it; otherwise (the default) the Flow. Codex style: the
    # Flow accounts next. Nano Banana always last (measured: in front of the Flow it spent 11 min failing - the free
    # Gemini keys have no image quota and agy said "resets in 148h")
    motor = "codex" if motor_ia == "codex" else "flow"                  # the engine that draws (Flow unless Codex was picked)
    fila_img = ["codex", "flow", "nano"] if motor == "codex" else ["flow", "nano"]
    if os.environ.get("DG_NANO") != "1":               # Mac (13/nov): sem Nano Banana (pela chave Gemini paga, cobraria imagem)
        fila_img = [x for x in fila_img if x != "nano"]
    env = _env_chaves(dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1",
                           DG_FILA_TEXTO="gemini,claude",   # 15/dez: DeepSeek so escreve roteiro; Codex so pesquisa roteiro
                           DG_FILA_VISAO="gemini,claude",
                           DG_FILA_IMAGEM=ok(fila_img, ("codex", "nano", "flow")) or "flow,nano",
                           DG_ESTOQUE="1" if op.get("estoque", True) else "0", DOCGERAL_CREDITOS="1" if op.get("canal") else "0",
                           DG_CODEX_QUALIDADE=ped.get("qualidade") if ped.get("qualidade") in ("rapida", "equilibrada", "maxima")
                           else "equilibrada",
                           # the style's opening (v11's 'Manchetes'); anything else = the classic hook, as always
                           DG_HOOK=(op.get("hook") or ped.get("hook")) if (op.get("hook") or ped.get("hook")) in ("classico", "manchetes", "impacto", "cinema")
                           else "classico",
                           # v21, chosen in the style: the film effects (by the narrative, by count, or off) and how much
                           # footage to download
                           DG_EFEITOS={"narrativa": "narrativa", "contagem": "contagem", "desligado": "0"}.get(
                               str(op.get("efeitos") or "narrativa"), "narrativa"),
                           DG_FILMAGEM=op.get("filmagem") if op.get("filmagem") in ("muita", "normal", "pouca") else "muita",
                           DOCGERAL_TEMA=op.get("tema") if op.get("tema") in estilos.TEMAS else "auto",
                           DOCGERAL_LEGENDAS="0" if op.get("legenda") == "nao" else "1",
                           DG_TRANSICAO=op.get("transicao") if op.get("transicao") in ("corte", "flash", "zoom", "misto") else "corte",
                           DG_CENAS3D="1" if op.get("cenas3d") == "sim" else "0",
                           DG_ARTE={"sim": "1", "leve": "leve"}.get(op.get("arte"), "0"),
                           DG_RESOLUCAO="720" if str(op.get("resolucao")) == "720" else "1080",
                           DG_CORTES_PARALELO=str(int(op.get("cortes_paralelo", 6))),
                           DG_MOVIMENTOS="0" if op.get("movimentos") == "desligado" else "1",
                           DG_RITMO=op.get("ritmo") if op.get("ritmo") in ("simples", "equilibrado", "intenso") else "equilibrado",
                           DG_VIDEO_PCT=str(max(0, min(100, int(op.get("video_pct") if isinstance(op.get("video_pct"), (int, float)) else 100)))),
                           # Mac: o Claude (o mesmo limite do Claude Code do aluno) só de reserva, no modelo mais leve
                           DG_DIRETOR="claude",
                           # Claude as the director plans with Sonnet; as a mere backup it stays on Haiku
                           DG_CLAUDE_MODELO=os.environ.get("DG_CLAUDE_MODELO") or "sonnet",   # so o plano; o resto vai de haiku (claude_esp)
                           DG_CLAUDE_PARALELO=os.environ.get("DG_CLAUDE_PARALELO") or "3",
                           # QR Code de inscrição
                           DG_QR_CODE=json.dumps(ped.get("qr_code") or le_json(base.PROJETOS / slug / "pedido.json", {}).get("qr_code") or {})))
    env.pop("DG_VOZ_DP", None)
    if _voz_dp(ped):
        env["DG_VOZ_DP"] = _voz_dp(ped)
    k_clone = "" if _voz_dp(ped) else _chave_do_clone(voz)
    if k_clone:                                        # a clone: only its account's key for this run
        env["FISH_API_KEY"] = k_clone
        env.pop("FISH_API_KEYS", None)
    antes = le_json(pasta / "pedido.json", {})
    if novo or ped.get("lang") not in idioma.CODIGOS:  # the language comes from the script, never from a menu
        texto = (pasta / "roteiro.txt").read_text(encoding="utf-8")
        lang, fonte = idioma.detecta(texto, env=env)
    else:
        lang, fonte = ped["lang"], ped.get("lang_fonte") or "antes"
    argv = [sys.executable, "-u", str(MOTOR / "diretor.py"), str(pasta / "roteiro.txt"), "--slug", slug, "--voz", voz,
            "--lang", lang, "--rodar"]
    mus = ped.get("musica") or ""
    if mus and (base.MUSICAS / Path(mus).name).exists():
        argv += ["--musica", str(base.MUSICAS / Path(mus).name), "--musica-db", str(float(ped.get("musica_db") or -28))]
    herda = re.sub(r"[^a-z0-9-]", "", str(ped.get("herda_de") or antes.get("herda_de") or ""))
    if herda and (base.PROJETOS / herda).is_dir():
        argv += ["--herda", herda]
    if not op.get("youtube", True):
        argv.append("--sem-youtube")
    if not op.get("fotos", True):
        argv.append("--sem-fotos")
    if not op.get("vhs", True):
        argv.append("--sem-vhs")
    if op.get("revisao"):                                           # 21/nov: o aluno liga no estilo (03 Acabamento) e vale de novo
        argv.append("--revisar")
    mot = checar.motores(checagem())                                   # nobody to make pictures -> no AI pictures
    gera = [m for m in fila_img if mot.get(m, (False,))[0]]
    sem_ia = (not op.get("imagens_ia", True)) or not gera
    aviso = ""
    if op.get("imagens_ia") and not gera:
        aviso = ("o Flow não tem conta pronta" if motor == "flow" else "o Codex não está pronto") + ": o vídeo saiu sem imagens de IA"
    elif gera:
        env["DG_FILA_IMAGEM"] = ",".join(gera)                          # only what can draw now (Codex over quota: skipped)
        if op.get("imagens_ia") and gera[0] != motor:
            nomes = {"codex": "Codex", "flow": "Flow", "nano": "Nano Banana", "dp": "DarkPlanner"}
            aviso = (f"{nomes[motor]}: {mot.get(motor, (False, ''))[1] or 'indisponível'} · as imagens de IA foram pelo "
                     + " → ".join(nomes[m] for m in gera))
    if gera and op.get("imagens_ia", True) and dp_imagens_ativo():       # 17/nov: DarkPlanner na frente (so se ligado em Configuracoes)
        gera = ["dp"] + gera
        env["DG_FILA_IMAGEM"] = ",".join(gera)
    if sem_ia:
        argv.append("--sem-imagem-ia")
    with _PE:
        grava_json(pasta / "pedido.json", {
            "nome": ped.get("nome") or antes.get("nome") or slug, "slug": slug, "lang": lang, "lang_fonte": fonte, "voz": voz,
            "musica": Path(mus).name if mus else "", "musica_db": ped.get("musica_db"), "opcoes": op, "filas": filas,
            "motor_ia": motor_ia, "estilo": ped.get("estilo") or "", "estilo_nome": ped.get("estilo_nome") or "",
            "qualidade": env["DG_CODEX_QUALIDADE"], "sem_imagem_ia": sem_ia, "aviso": aviso,
            "roteiro_dir": ped.get("roteiro_dir") or antes.get("roteiro_dir") or "", "herda_de": herda,
            "qr_code": ped.get("qr_code") or antes.get("qr_code") or {},
            "inicio": time.time() if novo else antes.get("inicio") or time.time(),
            "gasto": 0 if novo else tempo_gasto(slug, antes), "desde": time.time(),
            "retomadas": 0 if novo else int(antes.get("retomadas") or 0) + 1})
    log = open(pasta / "diretor.log", "w" if novo else "a", encoding="utf-8")
    # Mac: cada vídeo na sua própria sessão - fechar a janela do Terminal do estúdio não derruba o vídeo (13/nov)
    p = subprocess.Popen(argv, cwd=str(MOTOR), env=env, stdout=log, stderr=subprocess.STDOUT, creationflags=NOWIN,
                         start_new_session=(os.name != "nt"))
    (pasta / "pid.txt").write_text(str(p.pid))
    if sys.platform == "darwin":                       # Mac (13/nov): the Mac does not fall asleep while this video runs
        try:                                           # (caffeinate ends by itself when the video's process ends)
            subprocess.Popen(["caffeinate", "-i", "-m", "-w", str(p.pid)], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError:
            pass
    TRAB["procs"][slug] = p
    TRAB["slug"] = slug
    _esquece_ativos()

    def espera():
        rc = p.wait()
        log.close()
        (pasta / "pid.txt").unlink(missing_ok=True)
        _esquece_ativos()
        pe = le_json(pasta / "pedido.json", {})
        agora = time.time()
        ini = pe.get("desde")
        pe = muda_pedido(slug, fim=agora, codigo=rc, desde=None,
                         gasto=float(pe.get("gasto") or 0) + (max(0.0, agora - ini) if ini else 0))
        if rc == 0 and not pe.get("parado"):                           # delivered to output/, then the cleaning
            with open(pasta / "diretor.log", "a", encoding="utf-8") as lg:
                entrega.entregar(slug, log=lambda m: (lg.write(f"  {m}\n"), lg.flush()))
        TRAB["procs"].pop(slug, None)
        _proximo()
    threading.Thread(target=espera, daemon=True).start()
    return {"ok": True, "slug": slug}


# ── the queue: the next starts by itself (one preparing while one renders) ─────────────────────────────
def fila_le():
    f = le_json(FILA_F, [])
    return f if isinstance(f, list) else []


def fila_atualiza_roteiro(roteiro_dir, texto):
    """Roteiros: o texto foi corrigido DEPOIS de enviado. Se o video ainda esta na fila (nao comecou), troca o texto la. -> quantos itens."""
    n = 0
    with _FL:
        f = fila_le()
        for x in f:
            if x.get("roteiro_dir") == roteiro_dir:
                x["roteiro"], n = texto, n + 1
        if n:
            grava_json(FILA_F, f)
    return n


def fila_resumo():
    return [{"id": x["id"], "nome": x.get("nome") or "sem nome", "palavras": len((x.get("roteiro") or "").split()),
             "min": round(len((x.get("roteiro") or "").split()) / 2.75 / 60), "pausado": bool(x.get("pausado")),
             "continuar": x.get("continuar") or ""} for x in fila_le()]


def _proximo():
    """Starts the first waiting script when the rule allows (nothing preparing, fewer than 2 alive). A script that cannot
    start is set aside with its reason. Adding to the queue never waits for this (the language check runs outside _FL)."""
    if not _DISP.acquire(blocking=False):             # a video is already being started: that one calls again at its end
        return ""
    try:
        while pode_comecar():
            with _FL:                                  # the item STAYS in the queue, marked, until its run exists: a studio
                f = fila_le()                          # closed in the middle of a start loses nothing (27/set: it lost one)
                i = next((k for k, x in enumerate(f) if not x.get("pausado") and not x.get("comecando")), None)
                if i is None:
                    return ""
                item = f[i]
                item["comecando"] = time.time()
                if not item.get("continuar") and not item.get("slug"):
                    item["slug"] = slug_de(item.get("nome") or " ".join((item.get("roteiro") or "").split()[:6]))
                grava_json(FILA_F, f)
            try:
                r = _continua(item["continuar"]) if item.get("continuar") else gerar(item)
            except Exception as e:                     # noqa: BLE001 - a broken item never stops the queue
                r = {"erro": f"{type(e).__name__}: {str(e)[:150]}"}
            with _FL:                                  # started (or set aside with its reason): out of the queue now
                grava_json(FILA_F, [x for x in fila_le() if x.get("id") != item["id"]])
            if r.get("ok"):
                if item.get("prioridade"):             # 24/dez: a marca passa para o projeto que nasceu
                    _marca_prio(r["slug"])
                return r["slug"]
            FALHAS.append({"nome": item.get("nome") or "sem nome", "erro": r.get("erro") or "?"})
        return ""
    finally:
        _DISP.release()


def _recupera_fila():
    """At start: an item left 'starting' by a studio that closed. Its run exists -> it leaves the queue (the run is
    adopted); no run -> it waits again (its folder, if made, is reused)."""
    with _FL:
        f = fila_le()
        fica = []
        for it in f:
            if it.get("comecando"):
                s = it.get("continuar") or it.get("slug") or ""
                pe = le_json(base.PROJETOS / s / "pedido.json", {}) if s and RX_SLUG.match(s) else {}
                ja = (base.PROJETOS / s / "pid.txt").exists() if it.get("continuar") else bool(pe.get("inicio"))
                if ja:
                    continue
                it.pop("comecando", None)
            fica.append(it)
        grava_json(FILA_F, fica)


def _proximo_ja():
    threading.Thread(target=_proximo, daemon=True).start()


def fila_adiciona(ped):
    if ped.get("estilo") and not ped.get("voz"):                      # a mass-production row: the style's settings
        cfg = estilos.pedido(ped["estilo"])
        if cfg:
            ped = {**cfg, **{k: v for k, v in ped.items() if v not in (None, "")}}
    if ped.get("estilo"):                                              # an option the screen did not send (an older page
        cfg = estilos.pedido(ped["estilo"])                           # still open): the style's own value
        if cfg:
            ped = dict(ped, opcoes={**cfg["opcoes"], **(ped.get("opcoes") or {})})
    erro = _valida(ped)
    if erro:
        return {"erro": erro}
    item = dict(ped, id=os.urandom(4).hex(), criado=time.time())
    item.pop("lang", None)                                             # detected when it starts
    with _FL:
        f = fila_le()
        f.append(item)
        grava_json(FILA_F, f)
    grava_json(CONFIG_F, {k: ped.get(k) for k in ("voz", "musica", "musica_db", "opcoes", "filas", "qualidade", "estilo")})
    _proximo_ja()
    return {"ok": True, "id": item["id"], "fila": fila_resumo()}


def fila_remove(item_id=None):
    with _FL:
        grava_json(FILA_F, [] if item_id is None else [x for x in fila_le() if x.get("id") != item_id])
    return {"ok": True, "fila": fila_resumo()}


def _adota_orfaos():
    """Runs started by a studio that was closed keep going (their own processes): when one ends, this studio does what
    the closed one would have done (pid.txt out, end time, delivery to output/ + cleaning if it finished well)."""
    for d in base.PROJETOS.glob("*/pid.txt") if base.PROJETOS.exists() else []:
        s = d.parent.name
        if s in TRAB["procs"] or not RX_SLUG.match(s):
            continue
        try:
            pid = int(d.read_text().strip())
        except (OSError, ValueError):
            pid = 0
        if pid and vivo(pid):
            continue
        d.unlink(missing_ok=True)
        _esquece_ativos()
        pe = le_json(base.PROJETOS / s / "pedido.json", {})
        pe = muda_pedido(s, fim=pe.get("fim") or time.time(), gasto=tempo_gasto(s, pe), desde=None)
        if "pronto" in _eventos(s) and not pe.get("parado") and not pe.get("entregue"):
            with open(base.PROJETOS / s / "diretor.log", "a", encoding="utf-8") as lg:
                lg.write("  (o estúdio que começou este vídeo foi fechado; este estúdio fez a entrega)\n")
                entrega.entregar(s, log=lambda m: (lg.write(f"  {m}\n"), lg.flush()))


def _vigia():
    """Every few seconds: a video reached its render, finished or failed, and there is a script waiting -> it starts.
    Runs left by a closed studio are adopted (delivered when they finish)."""
    n = 0
    antes = time.time()
    while True:
        time.sleep(4)
        n += 1
        agora = time.time()
        dt, antes = min(10.0, agora - antes), agora       # computador dormindo nao conta
        try:
            _conta_sem_imagem(dt)
            if n % 3 == 1:
                _adota_orfaos()
            if fila_le():
                _proximo()
        except Exception:                                  # noqa: BLE001 - the watcher never dies
            pass


# ── each video: stop, continue, delete ───────────────────────────────────────────────────────────────
def _mata(slug):
    """Stops one run (its whole process tree). The 'stopped' mark goes first, so the end of the run never delivers it;
    if the mark cannot be written at that moment, the run is stopped anyway and the mark is written right after."""
    try:
        muda_pedido(slug, parado=True)
        marcado = True
    except OSError:
        marcado = False
    p = TRAB["procs"].get(slug)
    pid = p.pid if p is not None and p.poll() is None else None
    if pid is None:
        try:
            pid = int((base.PROJETOS / slug / "pid.txt").read_text().strip())
        except (OSError, ValueError):
            pid = None
    if pid and vivo(pid):                                    # a pid.txt left by a crash may name someone else's process now
        # the whole tree straight through Windows (taskkill /T hung for minutes on a busy PC, 27/set); only processes
        # born after the run are touched, and it waits up to 15 s for the files to be released
        processos.encerra(pid, espera=15)
    _esquece_ativos()
    if not marcado:
        muda_pedido(slug, parado=True)


def parar(ids=None):
    """Stops the chosen videos (all alive ones when none is given). A waiting script is paused in the queue. Everything
    already done stays: Continuar resumes from there. The queue goes on with the next one."""
    at = ativos()
    ids = list(ids or at)
    n = 0
    for x in ids:
        if x in at:
            _mata(x)
            n += 1
    with _FL:
        f = fila_le()
        for it in f:
            if it.get("id") in ids and not it.get("pausado"):
                it["pausado"] = True
                n += 1
        grava_json(FILA_F, f)
    _proximo_ja()
    return {"ok": True, "parados": n}


def continuar(ids):
    """Back to the queue (at the front): a stopped project resumes where it stopped; a paused script waits its turn."""
    ids = [ids] if isinstance(ids, str) else list(ids or [])
    at = ativos()
    n = 0
    with _FL:
        f = fila_le()
        for it in f:
            if it.get("id") in ids and it.get("pausado"):
                it["pausado"] = False
                n += 1
        ja = {it.get("continuar") for it in f}
        novos = []
        for s in ids:
            if pasta_ok(s) and s not in at and s not in ja and (base.PROJETOS / s / "roteiro.txt").exists():
                pe = le_json(base.PROJETOS / s / "pedido.json", {})
                if pe.get("entregue"):
                    continue
                novos.append({"id": os.urandom(4).hex(), "continuar": s, "nome": pe.get("nome") or s, "criado": time.time()})
        grava_json(FILA_F, novos + f)
        n += len(novos)
    _proximo_ja()
    return {"ok": True, "n": n}


PRIO_F = base.DADOS / "prioridade.json"             # 24/dez: o proximo render e deste video (motor/trava_render.py)


def _marca_prio(slug):
    grava_json(PRIO_F, {"slug": slug, "quando": time.time()})


def priorizar(vid, sim=True):
    """Um video na frente dos outros: na fila comeca primeiro e, em producao, pega o proximo render. Um so por vez."""
    with _FL:
        f = fila_le()
        for it in f:
            it.pop("prioridade", None)
        grava_json(FILA_F, f)
    PRIO_F.unlink(missing_ok=True)
    if not sim:
        return {"ok": True}
    projeto = bool(vid) and pasta_ok(vid) and (base.PROJETOS / vid / "roteiro.txt").exists()
    if projeto:
        if (le_json(base.PROJETOS / vid / "pedido.json", {})).get("entregue"):
            return {"erro": "esse vídeo já está pronto"}
        if vid not in ativos():
            continuar([vid])
        _marca_prio(vid)
    with _FL:
        f = fila_le()
        i = next((k for k, x in enumerate(f) if x.get("id") == vid or (projeto and x.get("continuar") == vid)), None)
        if i is not None:
            it = f.pop(i)
            it["prioridade"], it["pausado"] = True, False
            f.insert(0, it)
            grava_json(FILA_F, f)
        elif not projeto:
            return {"erro": "não achei esse vídeo na fila"}
    _proximo_ja()
    return {"ok": True}


def videos_do_roteiro(roteiro_dir):
    """Roteiros: os videos (na fila ou em projetos/) que sairam deste roteiro. Vazio nunca casa com nada."""
    if not roteiro_dir:
        return []
    at = ativos()
    out = [{"id": it["id"], "nome": it.get("nome") or "sem nome", "estado": "na fila"}
           for it in fila_le() if it.get("roteiro_dir") == roteiro_dir and not it.get("continuar")]
    for f in (base.PROJETOS.glob("*/pedido.json") if base.PROJETOS.exists() else []):
        slug, pe = f.parent.name, le_json(f, {})
        if RX_SLUG.match(slug) and pe.get("roteiro_dir") == roteiro_dir:
            out.append({"id": slug, "nome": pe.get("nome") or slug,
                        "estado": "rodando agora" if slug in at else ("pronto" if pe.get("entregue") else "não terminado")})
    return out


def excluir(ids, com_output=False):
    """Deletes for good: a waiting script leaves the queue; a project is stopped (if alive) and its folder deleted; its
    delivered MP4 only when com_output is True (the screen asks)."""
    ids = list(ids or [])
    at = ativos()
    feitos, erros = 0, []
    with _FL:
        f = fila_le()
        fica = [it for it in f if it.get("id") not in ids and it.get("continuar") not in ids]
        feitos += sum(1 for it in f if it.get("id") in ids)
        grava_json(FILA_F, fica)
    for s in ids:
        if not pasta_ok(s):
            continue
        if s in at:
            _mata(s)
        for tentativa in range(6):                                     # Windows frees files a moment after the kill
            try:
                entrega.excluir(s, com_output=bool(com_output))
                feitos += 1
                break
            except OSError as e:
                if tentativa == 5:
                    erros.append(f"{s}: {e}")
                time.sleep(1)
        TRAB["procs"].pop(s, None)
    _proximo_ja()
    return {"ok": not erros, "n": feitos, **({"erro": "; ".join(erros)[:300]} if erros else {})}


# ── what the screen shows ────────────────────────────────────────────────────────────────────────────
def _linhas(p, ultimas=None):
    try:
        t = Path(p).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    return t[-ultimas:] if ultimas else t


ESPERADO_S = {"voz": 40, "plano": 120, "busca": 150, "downloads": 200, "escolha": 240, "imagens": 300, "render": 600}


def progresso(slug=""):
    """The state of one run, rebuilt from its files each time (works after a studio restart too). Only short sentences
    written here reach the screen."""
    slug = slug or rodando() or TRAB["slug"]
    if not slug or not pasta_ok(slug):
        return {"slug": "", "rodando": False}
    pasta, work, job = base.projeto(slug)
    pe = le_json(pasta / "pedido.json", {})
    ev = _eventos(slug)
    corre = slug in ativos()
    voz_log = "\n".join(_linhas(work / "voz.log"))
    run_log = _linhas(job / "run.log")
    run_txt = "\n".join(run_log)
    est = {e: "" for e in ETAPAS}
    msgs = []
    if "blocos" in ev:
        b = ev["blocos"]
        msgs.append(f"roteiro lido · {b.get('palavras')} palavras, vídeo de ~{round(b.get('min') or 0)} min")
    if pe.get("lang"):
        msgs.append(f"idioma: {pe['lang']}" + (" (conferido pela IA)" if pe.get("lang_fonte") == "ia" else ""))
    mv = re.search(r"voz: ([\d.]+)s", voz_log) or re.search(r"voz: ([\d.]+)s", run_txt)
    if mv:
        est["voz"] = "feito"
        s = float(mv.group(1))
        msgs.append(f"narração pronta · {int(s // 60)} min {int(s % 60)} s")
    elif (job / "words.json").exists():
        est["voz"] = "feito"
    elif "blocos" in ev:
        est["voz"] = "rodando"
    ordem = [("plano", "busca"), ("busca", "downloads"), ("downloads", "escolha"), ("escolha", "roteiro")]
    for e, prox in ordem:
        if prox in ev:
            est[e] = "feito"
        elif e in ev:
            est[e] = "rodando"
    if "busca" in ev:
        msgs.append(f"plano pronto · {ev['busca'].get('cenas')} cenas")
    if "downloads" in ev:
        d = ev["downloads"]
        msgs.append(f"{d.get('videos')} filmagens e {d.get('fotos')} fotos encontradas")
    if "escolha" in ev:
        msgs.append("downloads concluídos")
    frac = {}                                          # Mac (13/nov): quanto de cada etapa longa já andou
    dlog = _linhas(pasta / "diretor.log", 400)
    if est.get("escolha") == "rodando":
        n_v = int((ev.get("escolha") or {}).get("videos") or 0)
        vistos = {m.group(1) for ln in dlog for m in [re.match(r"\s*tomadas (\S+) \(", ln)] if m}
        if n_v:
            frac["escolha"] = min(.95, len(vistos) / n_v)
            msgs.append(f"escolha: {min(len(vistos), n_v)} de {n_v} filmagens olhadas pela IA")
    if corre:                                          # prova de vida: a última coisa que o vídeo fez e quando
        arqs = [pasta / "diretor.log", work / "_motores.jsonl", work / "voz.log", job / "run.log"]
        quando = max((f.stat().st_mtime for f in arqs if f.exists()), default=0)
        ult = next((ln.strip() for ln in reversed(dlog) if ln.strip() and not ln.startswith("@@")), "")
        ult = re.sub(r"\s+", " ", re.sub(r"https?://\S+", "", ult))[:110]
        if quando:
            ha = int(time.time() - quando)
            tempo = f"{ha} s" if ha < 90 else f"{ha // 60} min"
            msgs.append((f"⚠ sem novidade há {tempo} (pode ser uma IA demorando a responder)" if ha > 600
                         else f"última atividade há {tempo}") + (f" · {ult}" if ult else ""))
    n_img = (ev.get("roteiro") or {}).get("imagens")
    if "roteiro" in ev:
        msgs.append(f"cenas escolhidas · {n_img} imagens para gerar")
        est["imagens"] = "rodando"
    if "[imagens]" in run_txt or ("render" in ev and n_img == 0):
        est["imagens"] = "feito"
        msgs.append("imagens geradas")
    render_n = None
    esperando = "esperando a vez do render" in run_txt and "a vez do render chegou" not in run_txt
    if "render" in ev:
        est["render"] = "esperando" if esperando else "rodando"
        ks = re.findall(r"\((\d+)/(\d+)\)", run_txt)
        if ks:
            render_n = [int(ks[-1][0]), int(ks[-1][1])]
        if esperando:
            msgs.append("pronto para renderizar · esperando o vídeo anterior terminar o render")
    if "[render]" in run_txt:
        est["render"] = "feito"
        est["mix"] = "rodando"
        msgs.append(f"{ev['render'].get('cenas')} cenas renderizadas")
    if "[mixagem]" in run_txt:
        est["mix"] = "feito"
        msgs.append("áudio mixado")
    rev = (pe.get("opcoes") or {}).get("revisao")
    if rev and "revisao" in ev:
        est["revisao"] = "rodando"
    if "revisao_achou" in ev:
        r = ev["revisao_achou"]
        msgs.append(f"revisão: {r.get('refazer')} cenas refeitas")
    video = video_de(slug)
    fim = "pronto" in ev and bool(video)
    if fim:
        for e in ETAPAS:
            if est[e] in ("rodando", "esperando"):
                est[e] = "feito"
        msgs.append(f"vídeo pronto · entregue em {pe['entregue']}" if pe.get("entregue") else "vídeo pronto")
    if pe.get("aviso"):
        msgs.append("aviso: " + pe["aviso"])
    erro = ""
    if not corre and not fim:
        todo = "\n".join(_linhas(pasta / "diretor.log", 200)) + voz_log + run_txt
        if pe.get("parado"):
            erro = "parado por você. Continuar retoma de onde parou."
        elif re.search(r"Fish recusou|falta a chave do Fish", todo):
            erro = "o Fish recusou a chave ou está sem crédito."
        elif "falta o ID da voz" in todo:
            erro = "falta a voz do Fish."
        elif "nenhum motor respondeu" in todo and "plano" in ev and "busca" not in ev:
            erro = "nenhuma IA respondeu para fazer o plano. Confira as contas em Configurações › Instalação."
        elif pe.get("erro_entrega"):
            erro = "o vídeo terminou, mas não foi entregue: " + pe["erro_entrega"]
        elif "falhou" in ev or pe.get("fim"):
            erro = "o vídeo não terminou. O registro técnico está na pasta do projeto (diretor.log)."
    motores = {}
    for ln in _linhas(work / "_motores.jsonl", 60):
        try:
            d = json.loads(ln)
            if d.get("motor"):
                motores[d["papel"]] = NOME_MOTOR.get(d["motor"], d["motor"])
        except ValueError:
            pass
    usou = [n for n, sinal in (("Codex", pe.get("motor_ia") == "codex" and "Codex parou" not in run_txt),
                               ("Flow", "[flow] imagem" in run_txt), ("Nano Banana", "OK (Nano Banana)" in run_txt)) if sinal]
    motores["gerar"] = " + ".join(usou) or ("Codex" if pe.get("motor_ia") == "codex" else "Flow")   # who really drew
    motores["fish"] = "DarkPlanner" if (pe.get("opcoes") or {}).get("motor_voz") == "darkplanner" else "Fish Audio"
    # the render counts by its blocks (k of N), not by half: it is most of the time and the bar stood still at 80 %
    pesos = [PESO[e] * (1 if est[e] == "feito" else frac.get(e, .5) if est[e] == "rodando" and e != "render" else 0)
             for e in ETAPAS if e != "revisao" or rev]
    total = sum(PESO[e] for e in ETAPAS if e != "revisao" or rev)
    if est["render"] == "rodando":
        pesos.append(PESO["render"] * (render_n[0] / max(1, render_n[1]) if render_n else 0.02))
        if render_n:
            msgs.append(f"render: {render_n[0]} de {render_n[1]} blocos prontos")
    etapa = next((e for e in ETAPAS if est[e] in ("rodando", "esperando")), "")
    # Mac (14/nov): beside the running stage, how far it is (a %) or, when it cannot be measured, how long it has run -
    # the student sees at a glance that it moves (it used to be a number on the render only)
    andando = {}
    if etapa and corre:
        inicio_ev = {"voz": "blocos", "plano": "plano", "busca": "busca", "downloads": "downloads", "escolha": "escolha",
                     "imagens": "roteiro", "render": "render"}.get(etapa)
        t0 = (ev.get(inicio_ev) or {}).get("t") if inicio_ev else None
        dt = int(time.time() - t0) if t0 else None
        rel = (f"{dt} s" if dt < 90 else f"{dt // 60} min {dt % 60:02d} s") if dt is not None else ""
        pct_e = None
        if etapa == "escolha" and "escolha" in frac:
            pct_e = frac["escolha"]
        elif etapa == "render" and render_n:
            pct_e = render_n[0] / max(1, render_n[1])
        elif etapa == "imagens" and n_img:
            feitas = len([f for f in (job / "img").glob("c_*.png")]) if (job / "img").exists() else 0
            pct_e = min(.99, feitas / max(1, n_img))
        elif etapa == "plano":
            mc = next((m for ln in reversed(dlog) for m in [re.search(r"o Claude está planejando (\d+) blocos", ln)] if m), None)
            if mc and dt is not None:                                  # medium effort: ~30 s + ~0.6 s per block
                pct_e = min(.95, 1 - math.exp(-dt / (30 + .6 * int(mc.group(1)))))
        if pct_e is None and dt is not None and etapa in ESPERADO_S:    # no count to measure: a curve toward the usual time
            pct_e = min(.95, 1 - math.exp(-dt / ESPERADO_S[etapa]))
        andando[etapa] = (("~" if pct_e is not None and etapa not in ("escolha", "render") and not (etapa == "imagens" and n_img) else "") + f"{round(100 * pct_e)}%" + (f" · {rel}" if rel else "")) if pct_e is not None else rel
    parada = sem_imagem(slug) if corre and etapa == "imagens" else ""
    if parada:                                            # 24/dez: sem relogio correndo quando nada esta sendo gerado
        andando[etapa] = "esperando a vez no DarkPlanner" if parada == "vez" else "parado: DarkPlanner sem cota"
    elif corre and esperando and etapa == "imagens" and not n_img:
        andando[etapa] = "esperando o render"
    return {"slug": slug, "nome": pe.get("nome") or slug, "rodando": corre, "etapas": est, "etapa": etapa,
            "esperando": bool(esperando and corre), "revisao": bool(rev), "render": render_n, "motores": motores,
            "andando": andando,
            "log": msgs[-9:], "erro": erro, "pronto": fim, "lang": pe.get("lang") or "", "entregue": pe.get("entregue") or "",
            "pct": 100 if fim else round(100 * sum(pesos) / total) if total else 0,
            "segundos": round(tempo_gasto(slug, pe, corre)),
            "video": f"/arquivo/{slug}/video" if fim else "", "duracao": round(duracao(video) / 60, 1) if fim else 0}


def marca_postado(slug, sim):
    """18/dez: o aluno marca os videos que ja subiu no YouTube. Mantem a data do arquivo: a lista e ordenada por ela."""
    f = base.PROJETOS / (slug or "") / "pedido.json"
    if not RX_SLUG.match(slug or "") or not f.exists():
        return {"erro": "projeto não encontrado"}
    antes = f.stat()
    muda_pedido(slug, postado=time.strftime("%d/%m %H:%M") if sim else None)
    os.utime(f, (antes.st_atime, antes.st_mtime))
    return {"ok": True}


def videos():
    """Every video for the Andamento and Projetos pages: the ones running, waiting, stopped and done."""
    at = ativos()
    fila = fila_le()
    out = []
    pos = 0
    na_fila = {}
    for it in fila:
        if not it.get("pausado"):
            pos += 1
        if it.get("continuar"):
            na_fila[it["continuar"]] = (pos, bool(it.get("pausado")))
            continue
        out.append({"id": it["id"], "tipo": "fila", "nome": it.get("nome") or "sem nome",
                    "lang": idioma.local(it.get("roteiro") or "") or "", "estilo": it.get("estilo_nome") or "",
                    "estado": "parado" if it.get("pausado") else "fila", "pos": 0 if it.get("pausado") else pos, "etapa": "",
                    "pct": 0, "quando": time.strftime("%d/%m %H:%M", time.localtime(it.get("criado") or 0)),
                    "canal": canal_do_roteiro(it.get("roteiro_dir")), "palavras": len((it.get("roteiro") or "").split()),
                    **({"motivo": "começando · a IA confere o idioma"} if it.get("comecando") else {})})
    projs = sorted(base.PROJETOS.glob("*/pedido.json"), key=lambda p: -p.stat().st_mtime) if base.PROJETOS.exists() else []
    for f in projs:
        slug = f.parent.name
        if not RX_SLUG.match(slug):
            continue
        pe = le_json(f, {})
        d = {"id": slug, "tipo": "projeto", "nome": pe.get("nome") or slug, "lang": pe.get("lang") or "",
             "estilo": pe.get("estilo_nome") or "", "quando": time.strftime("%d/%m %H:%M", time.localtime(pe.get("inicio") or 0)),
             "etapa": "", "pct": 0, "entregue": pe.get("entregue") or "",
             "roteiro_dir": pe.get("roteiro_dir") or "", "postado": pe.get("postado") or "",
             "canal": canal_do_roteiro(pe.get("roteiro_dir"))}
        if slug in at:
            pr = progresso(slug)
            d.update(estado="esperando" if pr["esperando"] else "rodando", etapa=pr["etapa"], pct=pr["pct"],
                     segundos=pr["segundos"], fase=fase(slug))
        elif slug in na_fila:
            p_, pausa = na_fila[slug]
            d.update(estado="parado" if pausa else "fila", pos=0 if pausa else p_)
        elif pe.get("entregue") or (base.PROJETOS / slug / f"{slug}.mp4").exists() and "pronto" in _eventos(slug):
            # the run's own measured time (the director's total), not end minus start: a video adopted after a closed
            # studio showed "feito em 614 min" (the night it stood still counted)
            total = (_eventos(slug).get("pronto") or {}).get("total_s")
            d.update(estado="pronto", pct=100, duracao=pe.get("duracao") or round(duracao(video_de(slug)) / 60, 1),
                     gb=round(tamanho_projeto(slug) / 1e9, 1),                  # v21's "Limpar" shows what it frees
                     feito_em=round((pe.get("gasto") or total or tempo_gasto(slug, pe)) / 60))
        else:
            ev = _eventos(slug)
            ultima = next((e for e in ("render", "roteiro", "escolha", "downloads", "busca", "plano", "blocos") if e in ev), "")
            sem_ia = "nenhum motor respondeu" in "\n".join(_linhas(base.PROJETOS / slug / "diretor.log", 12))
            d.update(estado="parado", etapa={"roteiro": "imagens", "blocos": "voz"}.get(ultima, ultima), sem_ia=sem_ia,
                     motivo="parado por você" if pe.get("parado") else ("não entregue: " + pe["erro_entrega"]) if pe.get("erro_entrega")
                     else "nenhuma IA respondeu" if sem_ia else "não terminou")
        out.append(d)
    prio = str(le_json(PRIO_F, {}).get("slug") or "")
    da_fila = {it.get("id") for it in fila if it.get("prioridade")}
    for d in out:
        d["prioridade"] = d["id"] == prio or d["id"] in da_fila
    ordem = {"rodando": 0, "esperando": 1, "fila": 2, "parado": 3, "pronto": 4}
    out.sort(key=lambda d: (ordem.get(d["estado"], 5), d.get("pos") or 0))
    return {"videos": out, "ativos": at, "render": next((s for s in at if fase(s) == "render"), "")}


_TAMANHO = {}                                        # slug -> (when measured, bytes): measured at most once a minute


def tamanho_projeto(slug):
    import limpeza
    quando, n = _TAMANHO.get(slug, (0, 0))
    if time.time() - quando > 60:
        n = limpeza.tamanho(base.PROJETOS / slug)
        _TAMANHO[slug] = (time.time(), n)
    return n


def biblioteca():
    """The downloaded footage kept for reuse (v21's library box): videos and GB."""
    import limpeza
    quando, d = _TAMANHO.get("__biblioteca__", (0, None))
    if d is None or time.time() - quando > 60:
        d = {"gb": round(limpeza.tamanho(base.CLIPS) / 1e9, 1) if base.CLIPS.exists() else 0.0,
             "videos": len(list(base.CLIPS.glob("*.mp4"))) if base.CLIPS.exists() else 0}
        _TAMANHO["__biblioteca__"] = (time.time(), d)
    return d


def limpar_projeto(slug):
    """v21's "Limpar": the work files of a DELIVERED video (entrega.limpar: only after the MP4 is proven in output)."""
    if not RX_SLUG.match(slug or "") or not (base.PROJETOS / slug).is_dir():
        return {"erro": "projeto não encontrado"}
    if slug in ativos():
        return {"erro": "esse vídeo está sendo feito agora"}
    n, b = entrega.limpar(slug)
    _TAMANHO.pop(slug, None)
    if not n:
        return {"erro": "nada para limpar (a limpeza só acontece depois que o vídeo foi entregue)"}
    return {"ok": True, "gb": round(b / 1e9, 1)}


def limpar_biblioteca():
    if ativos():
        return {"erro": "espere os vídeos em andamento terminarem para apagar as filmagens"}
    import limpeza
    b = limpeza.limpar_biblioteca()
    _TAMANHO.pop("__biblioteca__", None)
    return {"ok": True, "gb": round(b / 1e9, 1)}


def canal_do_roteiro(rd):
    """21/dez: nome do canal (Roteiros) de onde o vídeo veio, pela pasta do roteiro; '' se não veio de um canal."""
    rd = Path(str(rd or "")).name
    if not rd:
        return ""
    try:
        raiz = base.RAIZ / "dados" / "roteirista"
        perfil = le_json(raiz / "saida" / rd / "meta.json", {}).get("profile") or ""
        return str(le_json(raiz / "canais" / f"{perfil}.json", {}).get("name") or "") if perfil else ""
    except (OSError, ValueError, AttributeError):
        return ""


def projetos():
    out = []
    for p in sorted(base.PROJETOS.glob("*/pedido.json"), key=lambda p: -p.stat().st_mtime) if base.PROJETOS.exists() else []:
        pe = le_json(p, {})
        slug = p.parent.name
        v = video_de(slug)
        if v and not pe.get("duracao"):
            pe = muda_pedido(slug, duracao=round(duracao(v) / 60, 1))
        out.append({"slug": slug, "nome": pe.get("nome") or slug, "data": time.strftime("%d/%m %H:%M", time.localtime(pe.get("inicio") or 0)),
                    "pronto": bool(v), "duracao": pe.get("duracao") or 0,
                    "feito_em": round(tempo_gasto(slug, pe, slug in ativos()) / 60, 1) if pe.get("fim") else 0,
                    "rodando": slug in ativos(), "gb": round(tamanho_projeto(slug) / 1e9, 1)})
    return out


def estado():
    ch = checar.chaves()
    itens = checagem(esperar=False)                    # the last answer; a new one is made in the background
    mot = checar.motores(itens) if itens else {}
    mus = sorted(p.name for p in base.MUSICAS.glob("*") if p.suffix.lower() in EXT_MUSICA) if base.MUSICAS.exists() else []
    return {"chaves": {k: {"ok": k in ch, "tam": len(ch.get(k, "")), "n": len([x for x in re.split(r"[\s,;]+", ch.get(k, "")) if x])}
                       for k in checar.ENV_CHAVE},
            "motores": {k: {"ok": v[0], "motivo": v[1]} for k, v in mot.items()}, "checagem": itens, "musicas": mus,
            "config": le_json(CONFIG_F, {}), "rodando": rodando(), "ativos": ativos(), "checando": itens is None}


def testa_salva(nome):
    """Testa a chave já salva de um serviço (só leitura, não gasta nada). A chave nunca volta para a tela."""
    import testa_chave
    ks = [k for k in re.split(r"[\s,;]+", str(checar.chaves().get(nome) or "")) if k]
    if nome not in testa_chave.NOMES or not ks:
        return {"erro": "não há chave salva para testar"}
    res = [testa_chave.testa(nome, k) for k in ks]
    ruins = [f"{testa_chave._mascara(k)}: {m}" for k, (st, m) in zip(ks, res) if st != "ok"]
    ok_msg = res[0][1] if len(ks) == 1 else f"as {len(ks)} chaves foram aceitas"
    return {"ok": not ruins, "msg": " · ".join(ruins) if ruins else ok_msg}


def salva_chave(nome, valor, apagar=False):
    """Saves (or removes) one service's key. 27/set: the key is taken as pasted ("NAME=…", "Bearer …", quotes and
    labels out), shown to its own service first (testa_chave: a read-only call) and refused only when the SERVICE refuses
    it; the whole chaves.json is read and written under the same lock as the Fish keys (a file the old reader could
    not read - a BOM - was rewritten with the new key alone, and every other key was lost)."""
    if nome not in checar.ENV_CHAVE:
        return {"erro": "chave desconhecida"}
    vz = _modulo("vozes")
    if nome == "fish" and not apagar:
        return vz.adicionar_chaves(valor or "") if vz else {"erro": "ainda não instalado"}
    import testa_chave
    servico = testa_chave.NOMES.get(nome, nome)
    trava = vz._LOCK_CHAVES if vz else _LOCK

    def le():
        return vz._le_para_gravar() if vz else (json.loads(CHAVES_F.read_text(encoding="utf-8-sig")) if CHAVES_F.exists() else {})

    def grava(d):
        vz._grava_chaves(d) if vz else grava_json(CHAVES_F, d)
    aviso = ""
    if apagar:
        with trava:
            try:
                ch = le()
            except (OSError, ValueError):
                return {"erro": "o arquivo de chaves (dados/chaves.json) está danificado; nada foi mudado"}
            ch.pop(nome, None)
            grava(ch)
    else:
        ks = testa_chave.extrai(valor)
        if not ks:
            return {"erro": f"isso não parece uma chave do {servico}: copie a chave inteira"}
        if nome != "gemini" and len(ks) > 1:
            return {"erro": f"cole uma chave só do {servico} (achei {len(ks)} no que foi colado)"}
        try:
            velhas = [k for k in re.split(r"[\s,;]+", str(le().get(nome) or "")) if k] if nome == "gemini" else []
        except (OSError, ValueError):
            return {"erro": "o arquivo de chaves (dados/chaves.json) está danificado; nada foi mudado"}
        novas = [k for k in ks if k not in velhas]
        with ThreadPoolExecutor(max_workers=min(8, max(1, len(novas)))) as ex:
            res = dict(zip(novas, ex.map(lambda k: testa_chave.testa(nome, k), novas)))
        recusadas = [testa_chave._mascara(k) for k in novas if res[k][0] == "invalida"]
        incertas = [k for k in novas if res[k][0] == "erro"]
        boas = [k for k in novas if res[k][0] != "invalida"]
        if not boas and recusadas and len(ks) == len(novas):
            return {"erro": f"o {servico} recusou " + ("esta chave" if len(recusadas) == 1 else f"estas {len(recusadas)} chaves")
                    + f" ({', '.join(recusadas)}): confira se copiou a chave inteira e se ela ainda existe no site",
                    "recusadas": recusadas}
        with trava:
            try:
                ch = le()
            except (OSError, ValueError):
                return {"erro": "o arquivo de chaves (dados/chaves.json) está danificado; nada foi mudado"}
            if nome == "gemini":
                atuais = [k for k in re.split(r"[\s,;]+", str(ch.get(nome) or "")) if k]
                ch[nome] = ",".join(atuais + [k for k in boas if k not in atuais])
            elif boas:
                ch[nome] = boas[0]
            grava(ch)
        partes = []
        if recusadas:
            partes.append(f"o {servico} recusou {len(recusadas)} ({', '.join(recusadas)})")
        if incertas:
            partes.append("não deu para conferir agora: " + res[incertas[0]][1])
        aviso = " · ".join(partes)
    with _LOCK:
        _CHECK["itens"] = None
    try:
        tam = len(str(le().get(nome) or ""))
    except (OSError, ValueError):
        tam = 0
    return {"ok": True, "tam": tam, "aviso": aviso, "conferida": not aviso}


def vozes_darkplanner():
    """The voices of the DarkPlanner account, with their free samples. Listing generates nothing."""
    chave = checar.chaves().get("darkplanner")
    if not chave:
        return {"erro": "cole a chave do DarkPlanner em Configurações › Chaves", "vozes": []}
    import darkplanner
    try:
        return {"vozes": darkplanner.vozes(chave), "favoritas": darkplanner.favoritas(chave)}
    except darkplanner.ErroDP as e:
        return {"erro": str(e), "vozes": []}


def voz_teste(voz, texto):
    import fish
    ch = checar.chaves()
    if "fish" not in ch:
        raise RuntimeError("falta a chave do Fish Audio (Configurações › Chaves)")
    frase = " ".join((texto or "").split()[:40]) or "This is how the narration of your documentary will sound."
    # the keys go straight to the call (the server has many threads: nothing is put in the process environment)
    voz = re.sub(r"[^A-Za-z0-9]", "", voz)
    lang = idioma.local(frase) or "en"                  # v21: the test reads numbers the way that language says them
    return fish.teste(voz, frase, chave=_chave_do_clone(voz) or ch["fish"], lang=lang)


def _chave_do_clone(voz):
    """A cloned voice speaks only through the key of the account that made it (each Fish key is another account; the
    others answer 403). '' = a public voice: every key serves."""
    vz = _modulo("vozes")
    if not vz or not voz:
        return ""
    try:
        import fish
        v = next((x for x in (vz.minhas().get("vozes") or []) if x.get("id") == voz), None)
        if not v or not v.get("conta"):
            return ""
        return next((k for k in vz._chaves() if fish._mascara(k) == v["conta"]), "")
    except Exception:                                  # noqa: BLE001 - never stops a run: the rotation decides
        return ""


def _modulo(nome):
    """A module a helper is still writing (vozes, flow_esp): its absence is a short message, never a crash."""
    import importlib
    try:
        return importlib.import_module(nome)
    except ImportError:
        return None


FLOW_ACAO = {}                                      # apelido -> {"acao", "estado": andando|ok|erro, "msg", "quando"}


def flow_acao(fl, acao, apelido):
    """entrar/abrir/testar open Chrome and may take seconds: they run in a thread and the screen follows the list."""
    if (FLOW_ACAO.get(apelido) or {}).get("estado") == "andando":
        return {"ok": True, "em_andamento": True}
    FLOW_ACAO[apelido] = {"acao": acao, "estado": "andando", "msg": "", "quando": time.time()}

    def vai():
        try:
            r = getattr(fl, acao)(apelido)
            r = r if isinstance(r, dict) else {"ok": True, "estado": r}
            FLOW_ACAO[apelido] = {"acao": acao, "estado": "erro" if r.get("erro") else "ok",
                                  "msg": r.get("erro") or r.get("detalhe") or "", "quando": time.time()}
        except Exception as e:                         # noqa: BLE001
            FLOW_ACAO[apelido] = {"acao": acao, "estado": "erro", "msg": f"{type(e).__name__}: {str(e)[:150]}", "quando": time.time()}
        with _LOCK:
            _CHECK["itens"] = None
    threading.Thread(target=vai, daemon=True).start()
    return {"ok": True, "em_andamento": True}


def flow_contas(fl):
    out = []
    for c in fl.contas():
        a = FLOW_ACAO.get(c.get("apelido")) or {}
        if a and time.time() - a["quando"] < 600:
            c = dict(c, acao=a["acao"], acao_estado=a["estado"], acao_msg=a["msg"])
        out.append(c)
    return out


def abre_pasta(d):
    slug = d.get("slug") or ""
    if d.get("output") and pasta_ok(slug):
        v = video_de(slug)
        alvo = Path(v).parent if v else base.PROJETOS / slug
    elif d.get("output"):
        alvo = entrega.OUTPUT
    else:
        alvo = base.PROJETOS / slug if pasta_ok(slug) else base.PROJETOS
    alvo.mkdir(parents=True, exist_ok=True)
    subprocess.Popen(["explorer" if os.name == "nt" else "open", str(alvo)], creationflags=NOWIN)
    return {"ok": True}


# ── HTTP ─────────────────────────────────────────────────────────────────────────────────────────────
class H(BaseHTTPRequestHandler):
    server_version = "DocGeralStudio"

    def log_message(self, *a):
        pass

    def _host_ok(self):
        h = (self.headers.get("Host") or "").split(":")[0]
        return h in ("127.0.0.1", "localhost")

    def _manda(self, codigo, corpo, tipo="application/json; charset=utf-8", extra=None):
        if isinstance(corpo, (dict, list)):
            corpo = json.dumps(corpo, ensure_ascii=False).encode("utf-8")
        elif isinstance(corpo, str):
            corpo = corpo.encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(corpo)

    def _corpo(self, teto=2_000_000):
        n = int(self.headers.get("Content-Length") or 0)
        if n > teto:
            raise ValueError("grande demais")
        return self.rfile.read(n) if n else b""

    def _api_ok(self):
        return self.headers.get("X-DG") == "1"

    def _arquivo(self, p, tipo):
        """Serves a file with Range support (the <video> element seeks)."""
        tam = p.stat().st_size
        rng = self.headers.get("Range")
        a, b = 0, tam - 1
        m = re.match(r"bytes=(\d*)-(\d*)", rng or "")
        if m:
            if m.group(1):
                a = int(m.group(1))
                b = int(m.group(2)) if m.group(2) else tam - 1
            elif m.group(2):
                a = max(0, tam - int(m.group(2)))
            b = min(b, tam - 1)
        self.send_response(206 if m else 200)
        self.send_header("Content-Type", tipo)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(b - a + 1))
        if m:
            self.send_header("Content-Range", f"bytes {a}-{b}/{tam}")
        q = urllib.parse.urlparse(self.path).query
        if "baixar=1" in q:
            nome = urllib.parse.quote(p.name)
            self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{nome}")
        self.end_headers()
        with open(p, "rb") as f:
            f.seek(a)
            falta = b - a + 1
            try:
                while falta > 0:
                    bloco = f.read(min(1 << 20, falta))
                    if not bloco:
                        break
                    self.wfile.write(bloco)
                    falta -= len(bloco)
            except (ConnectionError, OSError):
                pass

    def do_GET(self):
        if not self._host_ok():
            return self._manda(403, {"erro": "host"})
        u = urllib.parse.urlparse(self.path)
        if u.path in ("/", "/index.html"):
            return self._manda(200, UI.read_bytes(), "text/html; charset=utf-8")
        m = re.match(r"^/musica/([^/]+)$", u.path)
        if m:                                          # listening to a track of the library (musicas/)
            nome = Path(urllib.parse.unquote(m.group(1))).name
            p = base.MUSICAS / nome
            if Path(nome).suffix.lower() not in EXT_MUSICA or not p.is_file():
                return self._manda(404, {"erro": "não achei"})
            tipo = {".mp3": "audio/mpeg", ".wav": "audio/wav", ".m4a": "audio/mp4", ".ogg": "audio/ogg", ".flac": "audio/flac"}
            return self._arquivo(p, tipo[p.suffix.lower()])
        if u.path == "/plano":
            return self._arquivo(PLANO, "text/html; charset=utf-8") if PLANO.exists() else self._manda(404, "sem o plano")
        m = re.match(r"^/arquivo/([a-z0-9_-]+)/(video|creditos)$", u.path)
        if m:
            slug, qual = m.groups()
            if not pasta_ok(slug):
                return self._manda(404, {"erro": "não achei"})
            if qual == "video":
                v = video_de(slug)
                return self._arquivo(Path(v), "video/mp4") if v else self._manda(404, {"erro": "sem vídeo"})
            c = base.PROJETOS / slug / "creditos.txt"
            txt = c.read_text(encoding="utf-8") if c.exists() else ""
            return self._manda(200, txt or "Este vídeo não usou foto que peça crédito.", "text/plain; charset=utf-8")
        m = re.match(r"^/previa/peca/(K\d+)$", u.path)
        if m:                                          # Mac (13/nov): a graphic of the engine, live, for the Galeria
            import previa
            try:
                qq = dict(urllib.parse.parse_qsl(u.query))
                return self._manda(200, previa.pagina(m.group(1), qq.get("tema", "dia"), qq.get("cor", "")),
                                   "text/html; charset=utf-8")
            except KeyError:
                return self._manda(404, {"erro": "não achei"})
        m = re.match(r"^/previa/hook/(classico|manchetes|impacto|cinema)$", u.path)
        if m:                                          # Mac (13/nov): the openings, live (?leg=0: without captions)
            import previa
            leg = dict(urllib.parse.parse_qsl(u.query)).get("leg") != "0"
            return self._manda(200, previa.hook(m.group(1), leg), "text/html; charset=utf-8")
        m = re.match(r"^/previa/reconstrucao/([a-z]+)$", u.path)
        if m:                                          # Mac (14/nov): the 2D reconstructions, live
            import previa
            return self._manda(200, previa.reconstrucao(m.group(1)), "text/html; charset=utf-8")
        m = re.match(r"^/previa/cena3d/([a-z]+)$", u.path)
        if m:                                          # Mac (14/nov): the 3D scene engine, live
            import previa
            return self._manda(200, previa.cena3d(m.group(1), dict(urllib.parse.parse_qsl(u.query)).get("tema", "dia")),
                               "text/html; charset=utf-8")
        m = re.match(r"^/previa/fx/(dolly|punch|shake|whip|glitch|foco)$", u.path)
        if m:                                          # Mac (14/nov): the camera moves of the scenes, live
            import previa
            return self._manda(200, previa.movimento(m.group(1)), "text/html; charset=utf-8")
        m = re.match(r"^/previa/transicao/(corte|flash|zoom|misto)$", u.path)
        if m:                                          # Mac (14/nov): the transitions between scenes, live
            import previa
            return self._manda(200, previa.transicao(m.group(1)), "text/html; charset=utf-8")
        if u.path.startswith("/previa/antigo/"):            # 24/dez: as cenas do visual Arquivo Antigo
            import previa
            return self._manda(200, previa.antigo(u.path.rsplit("/", 1)[-1]), "text/html; charset=utf-8")
        if u.path.startswith("/previa/arq/"):
            import mimetypes
            import previa
            p = previa.arquivo(urllib.parse.unquote(u.path[len("/previa/arq/"):]))
            if not p:
                return self._manda(404, {"erro": "não achei"})
            return self._arquivo(p, mimetypes.guess_type(p.name)[0] or "application/octet-stream")
        if u.path in ("/shorts/ui.js", "/shorts/ui.css"):              # Shorts: tela (JS e CSS ao lado do ui.html)
            f = AQUI / ("shorts_ui.js" if u.path.endswith(".js") else "shorts_ui.css")
            return self._manda(200, f.read_bytes(), "application/javascript; charset=utf-8" if u.path.endswith(".js") else "text/css; charset=utf-8")
        m = re.match(r"^/shorts/arq/([A-Za-z0-9._-]+)/([A-Za-z0-9.]+)$", u.path)
        if m:                                          # Shorts: o vídeo original (prévia do trecho) e os Shorts prontos
            f = shorts.arquivo(m.group(1), m.group(2))
            if not f:
                return self._manda(404, {"erro": "não achei"})
            return self._arquivo(f, "image/jpeg" if f.suffix.lower() == ".jpg" else "video/mp4")
        if u.path == "/dossie/ui.js":                                  # Dossiê: a linha do tempo de cada vídeo
            return self._manda(200, (AQUI / "dossie_ui.js").read_bytes(), "application/javascript; charset=utf-8")
        m = re.match(r"^/dossie/arq/([a-z0-9-]+)/(video|onda\.png|[0-9]+\.jpg)$", u.path)
        if m:
            f = _modulo("dossie").arquivo(m.group(1), m.group(2))
            if not f:
                return self._manda(404, {"erro": "não achei"})
            return self._arquivo(f, "video/mp4" if m.group(2) == "video" else "image/png" if m.group(2) == "onda.png" else "image/jpeg")
        if u.path == "/hist/ui.js":                                    # histórico de produção (botão ao lado do tema)
            return self._manda(200, (AQUI / "historico_ui.js").read_bytes(), "application/javascript; charset=utf-8")
        if u.path == "/ficha/ui.js":                                   # ficha de variação (roteiro e vídeo), sem IA
            return self._manda(200, (AQUI / "ficha_ui.js").read_bytes(), "application/javascript; charset=utf-8")
        if u.path == "/dp/ui.js":                                      # Imagens pelo DarkPlanner: cartão em Configurações e aviso na tela
            return self._manda(200, (AQUI / "dp_ui.js").read_bytes(), "application/javascript; charset=utf-8")
        if u.path in ("/rot/ui.js", "/rot/ui.css"):                    # Roteiros: tela (JS e CSS ao lado do ui.html)
            f = AQUI / ("roteirista_ui.js" if u.path.endswith(".js") else "roteirista_ui.css")
            return self._manda(200, f.read_bytes(), "application/javascript; charset=utf-8" if u.path.endswith(".js") else "text/css; charset=utf-8")
        m = re.match(r"^/rot/(arq|zip)/([A-Za-z0-9._-]+)(?:/([A-Za-z0-9._-]+))?$", u.path)
        if m:                                          # Roteiros: ver / baixar o .txt, a descricao, a pesquisa ou tudo em .zip
            r = roteirista.arquivo([m.group(1), m.group(2), m.group(3) or "roteiro.txt"], "baixar=1" in u.query,
                                   (re.search(r"(?:^|&)n=(\d+)", u.query) or [None, None])[1])
            if not r:
                return self._manda(404, {"erro": "não achei"})
            return self._manda(200, r[0], r[1], r[2])
        if not u.path.startswith("/api/") or not self._api_ok():
            return self._manda(404, {"erro": "não achei"})
        q = dict(urllib.parse.parse_qsl(u.query))
        if u.path.startswith("/api/shorts/"):
            try:
                return self._manda(200, shorts.handle("GET", u.path, q, None))
            except Exception as e:                     # noqa: BLE001
                return self._manda(400, {"erro": str(e)[:200]})
        if u.path.startswith("/api/rot/"):
            try:
                return self._manda(200, roteirista.handle("GET", u.path, q, None))
            except Exception as e:                     # noqa: BLE001
                return self._manda(400, {"erro": str(e)[:200]})
        if u.path == "/api/previa/lista":
            import previa
            return self._manda(200, {"pecas": previa.lista()})
        try:
            if u.path == "/api/sistema":
                return self._manda(200, {"desde": SISTEMA["desde"]})
            if u.path == "/api/estado":
                return self._manda(200, estado())
            if u.path == "/api/progresso":
                return self._manda(200, progresso(q.get("slug", "")))
            if u.path == "/api/videos":
                return self._manda(200, videos())
            if u.path == "/api/projetos":
                return self._manda(200, projetos())
            if u.path == "/api/biblioteca":
                return self._manda(200, biblioteca())
            if u.path == "/api/fila":
                falhas = FALHAS[:]
                FALHAS.clear()
                return self._manda(200, {"fila": fila_resumo(), "rodando": rodando(), "ativos": ativos(), "falhas": falhas})
            if u.path == "/api/estilos":
                return self._manda(200, {"estilos": estilos.le(), "arquivo": "dados/estilos.json"})
            if u.path == "/api/vozes":
                vz = _modulo("vozes")
                if not vz:
                    return self._manda(200, {"vozes": [], "total": 0, "erro": "catálogo ainda não instalado"})
                # the whole language at once (up to 1000): the screen filters, sorts and shows "Mostrar mais" locally
                return self._manda(200, vz.catalogo(lang=q.get("lang", "pt"), busca=q.get("busca", ""), genero=q.get("genero", ""),
                                                    pagina=int(q.get("pagina") or 1), por_pagina=int(q.get("por_pagina") or 1000)))
            if u.path == "/api/dossie/lista":
                return self._manda(200, _modulo("dossie").lista())
            if u.path == "/api/dossie/item":
                return self._manda(200, _modulo("dossie").item(dict(urllib.parse.parse_qsl(u.query)).get("slug", "")))
            if u.path == "/api/ficha":
                q = dict(urllib.parse.parse_qsl(u.query))
                return self._manda(200, _modulo("ficha").ficha(q.get("tipo", ""), q.get("id", "")))
            if u.path == "/api/historico":
                return self._manda(200, _modulo("historico").historico())
            if u.path == "/api/dp-imagens":
                return self._manda(200, dp_imagens_conf())
            if u.path == "/api/youtube":                  # 14/dez: "confirme que voce nao e um robo"
                yt = _modulo("youtube_conta")
                return self._manda(200, yt.estado() if yt else {})
            if u.path == "/api/avisos":
                return self._manda(200, {"avisos": avisos.lista()})
            if u.path == "/api/dp-voz":
                return self._manda(200, dp_voz_espera())
            if u.path == "/api/darkplanner/vozes":
                return self._manda(200, vozes_darkplanner())
            if u.path == "/api/vozes/minhas":
                vz = _modulo("vozes")
                return self._manda(200, vz.minhas() if vz else {"vozes": []})
            if u.path == "/api/chaves/fish":
                vz = _modulo("vozes")
                # opening the page only reads the credit; the "Testar todas" button also makes a one-word sample
                return self._manda(200, {"chaves": vz.chaves_status(testar_voz=q.get("testar") == "1") if vz else []})
            if u.path == "/api/flow/ritmo":                 # 14/nov: the Flow's pace (like the DarkPlanner app's)
                return self._manda(200, flow_ritmo())
            if u.path == "/api/flow/contas":
                fl = _modulo("flow_esp")
                return self._manda(200, {"contas": flow_contas(fl) if fl else [], **({} if fl else {"erro": "motor do Flow ainda não instalado"})})
        except Exception as e:                         # noqa: BLE001
            return self._manda(400, {"erro": str(e)[:200]})
        return self._manda(404, {"erro": "não achei"})

    def do_POST(self):
        if not self._host_ok() or not self._api_ok():
            return self._manda(403, {"erro": "negado"})
        u = urllib.parse.urlparse(self.path)
        try:
            if u.path in ("/api/sistema/reiniciar", "/api/sistema/encerrar"):
                d = json.loads(self._corpo(teto=10_000) or b"{}")
                return self._manda(200, sistema(u.path.rsplit("/", 1)[1], bool(d.get("forcar"))))
            if u.path in ("/api/musica", "/api/vozes/clone"):
                nome = Path(urllib.parse.unquote(self.headers.get("X-Nome") or "")).name
                if Path(nome).suffix.lower() not in EXT_MUSICA or not re.match(r"^[\w .()\-]{1,120}$", nome):
                    return self._manda(400, {"erro": "use um arquivo .wav, .mp3, .m4a, .ogg ou .flac"})
                corpo = self._corpo(teto=300_000_000)
                if u.path == "/api/vozes/clone":
                    vz = _modulo("vozes")
                    titulo = urllib.parse.unquote(self.headers.get("X-Titulo") or "").strip()[:60]
                    if not vz:
                        return self._manda(200, {"erro": "clonagem ainda não instalada"})
                    return self._manda(200, vz.criar_clone(titulo or Path(nome).stem, corpo, nome))
                base.MUSICAS.mkdir(parents=True, exist_ok=True)
                (base.MUSICAS / nome).write_bytes(corpo)
                return self._manda(200, {"ok": True, "nome": nome})
            d = json.loads(self._corpo() or b"{}")
            if u.path.startswith("/api/shorts/"):
                return self._manda(200, shorts.handle("POST", u.path, {}, d))
            if u.path.startswith("/api/rot/"):
                return self._manda(200, roteirista.handle("POST", u.path, {}, d))
            if u.path == "/api/youtube":
                yt = _modulo("youtube_conta")
                return self._manda(200, (yt.abrir() if d.get("acao") == "abrir" else yt.testar()) if yt else {"erro": "indisponível"})
            if u.path == "/api/avisos":
                if d.get("acao") == "atualizar":
                    return self._manda(200, avisos.atualizar(bool(ativos())))
                return self._manda(200, avisos.dispensar(d.get("ids") or []))
            if u.path == "/api/dp-imagens":
                return self._manda(200, dp_imagens_conf(d))
            if u.path in ("/api/gerar", "/api/fila/adicionar"):
                return self._manda(200, fila_adiciona(d))
            if u.path == "/api/musica/remover":        # takes a track out of the library (the file in musicas/)
                nome = Path(str(d.get("nome") or "")).name
                p = base.MUSICAS / nome
                if Path(nome).suffix.lower() not in EXT_MUSICA or not p.is_file() or not entrega._dentro(p, base.MUSICAS):
                    return self._manda(200, {"erro": "não achei essa faixa"})
                p.unlink()
                return self._manda(200, {"ok": True})
            if u.path == "/api/fila/remover":
                return self._manda(200, fila_remove(d.get("id") or ""))
            if u.path == "/api/fila/limpar":
                return self._manda(200, fila_remove(None))
            if u.path == "/api/continuar":
                return self._manda(200, continuar(d.get("ids") or d.get("slug") or []))
            if u.path == "/api/prioridade":
                return self._manda(200, priorizar(str(d.get("id") or ""), bool(d.get("sim", True))))
            if u.path == "/api/parar":
                return self._manda(200, parar(d.get("ids") or ([d["slug"]] if d.get("slug") else None)))
            if u.path == "/api/excluir":
                return self._manda(200, excluir(d.get("ids") or [], bool(d.get("output"))))
            if u.path == "/api/projeto/postado":
                return self._manda(200, marca_postado(d.get("slug") or "", bool(d.get("sim"))))
            if u.path == "/api/projeto/limpar":
                return self._manda(200, limpar_projeto(d.get("slug") or ""))
            if u.path == "/api/biblioteca/limpar":
                return self._manda(200, limpar_biblioteca())
            if u.path == "/api/estilos":
                return self._manda(200, estilos.salva(d.get("estilos") or []))
            if u.path == "/api/chaves/testar":
                return self._manda(200, testa_salva(d.get("nome")))
            if u.path == "/api/chaves":
                return self._manda(200, salva_chave(d.get("nome"), d.get("valor"), bool(d.get("apagar"))))
            if u.path in ("/api/chaves/fish", "/api/chaves/fish/remover"):
                vz = _modulo("vozes")
                if not vz:
                    return self._manda(200, {"erro": "ainda não instalado"})
                r = vz.adicionar_chaves(d.get("texto") or "") if u.path.endswith("fish") else vz.remover_chave(d.get("mascara") or "")
                with _LOCK:
                    _CHECK["itens"] = None
                return self._manda(200, r)
            if u.path == "/api/checar":
                return self._manda(200, {"checagem": checagem(forca=True), "motores": {k: {"ok": v[0], "motivo": v[1]}
                                         for k, v in checar.motores(_CHECK["itens"]).items()}})
            if u.path == "/api/voz-teste":
                return self._manda(200, voz_teste(d.get("voz") or "", d.get("texto") or ""), "audio/mpeg")
            if u.path == "/api/abrir-pasta":
                return self._manda(200, abre_pasta(d))
            if u.path == "/api/flow/ritmo":
                return self._manda(200, flow_ritmo(d))
            m = re.match(r"^/api/flow/(adicionar|remover|entrar|abrir|testar)$", u.path)
            if m:
                fl = _modulo("flow_esp")
                if not fl:
                    return self._manda(200, {"erro": "motor do Flow ainda não instalado"})
                if m.group(1) == "adicionar":
                    r = fl.adicionar(d.get("apelido") or "", d.get("email") or "")
                elif m.group(1) == "remover":
                    r = fl.remover(d.get("apelido") or "")
                else:                                  # entrar / abrir / testar: answer now, Chrome opens in the background
                    r = flow_acao(fl, m.group(1), d.get("apelido") or "")
                with _LOCK:
                    _CHECK["itens"] = None
                return self._manda(200, r if isinstance(r, dict) else {"ok": True, "estado": r})
        except Exception as e:                         # noqa: BLE001 - the screen gets a short reason, never a key
            return self._manda(400, {"erro": str(e)[:200]})
        return self._manda(404, {"erro": "não achei"})


def porta_livre(pref=7788):
    for p in [pref] + list(range(7790, 7890)):
        with socket.socket() as s:
            if os.name != "nt":                        # Mac: a studio just closed keeps its port from the next one for a minute
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("127.0.0.1", p))
                return p
            except OSError:
                continue
    return 0


def _aquece():
    try:
        _calcula()                                     # the Instalação list is ready before the screen asks
    except Exception:                                  # noqa: BLE001
        pass
    fl = _modulo("flow_esp")
    try:
        fl and fl.retomar_vigias()                     # a login the previous studio was watching is watched again
    except Exception:                                  # noqa: BLE001
        pass
    vz = _modulo("vozes")
    for lang in ("multi", "pt"):
        try:
            vz and vz.catalogo(lang=lang)
        except Exception:                              # noqa: BLE001
            pass


def _instancia_unica():
    """One studio per computer: two would read the same queue and start the same video twice. The lock is the system's
    (released when the studio closes in any way). None = another studio is open."""
    f = open(base.DADOS / "estudio.lock", "a+b")
    if f.seek(0, 2) == 0:
        f.write(b"\0")
        f.flush()
    try:
        f.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return f
    except OSError:
        f.close()
        return None


# 22/dez: Reiniciar / Encerrar pela tela. Os vídeos rodam em processo próprio e continuam; o estúdio os adota ao voltar.
SISTEMA = {"srv": None, "acao": "", "desde": time.time()}


def sistema(acao, forcar=False):
    n = sum(1 for j in list(roteirista.JOBS.values()) if j.get("status") == "rodando")
    if n and not forcar:
        return {"roteiros": n}                    # roteiro roda dentro do estúdio: parar agora perde o trabalho
    if acao == "reiniciar":                       # código com erro de digitação não pode derrubar o estúdio
        for f in sorted(Path(__file__).resolve().parent.glob("*.py")):
            try:
                compile(f.read_bytes(), str(f), "exec")
            except SyntaxError as e:
                return {"erro": f"não reiniciei: há um erro em {f.name}, linha {e.lineno}. O estúdio segue aberto."}
    SISTEMA["acao"] = acao
    threading.Timer(.4, SISTEMA["srv"].shutdown).start()     # depois de responder à tela
    return {"ok": True}


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--porta", type=int, default=7788)
    ap.add_argument("--sem-abrir", action="store_true")
    ap.add_argument("--sem-fila", action="store_true", help="tests only: no queue watcher, no single-studio lock")
    a = ap.parse_args()
    for d in (base.PROJETOS, base.MUSICAS, base.DADOS, base.CLIPS, entrega.OUTPUT):
        d.mkdir(parents=True, exist_ok=True)
    avisos.liga()                                                # 15/dez: problemas e atualizações viram aviso
    shorts.liga(_env_chaves)                                      # Shorts: as chaves das IAs vão para o shorts_motor
    roteirista.liga(fila_adiciona, estilos, checar.chaves)        # Roteiros: manda o roteiro pronto para esta fila
    roteirista._ENVIA["atualiza"] = fila_atualiza_roteiro
    roteirista._ENVIA["videos"], roteirista._ENVIA["excluir"] = videos_do_roteiro, excluir
    if not a.sem_fila:
        trava = _instancia_unica()
        if trava is None:
            porta_ant = le_json(base.DADOS / "estudio.json", {}).get("porta")
            url = f"http://127.0.0.1:{porta_ant}/" if porta_ant else ""
            print(f"  o estúdio já está aberto{' em ' + url if url else ''}: abrindo a mesma tela no navegador.", flush=True)
            if url and not a.sem_abrir:
                webbrowser.open(url)
            sys.exit(3)
        main.trava = trava                                        # held while the studio lives
        _recupera_fila()                                          # an item a closed studio left "starting" waits again
        threading.Thread(target=_vigia, daemon=True).start()     # the queue runs by itself
        threading.Thread(target=_aquece, daemon=True).start()    # the voice library opens at once
    porta = porta_livre(a.porta)
    srv = ThreadingHTTPServer(("127.0.0.1", porta), H)
    SISTEMA["srv"] = srv
    url = f"http://127.0.0.1:{porta}/"
    if not a.sem_fila:
        grava_json(base.DADOS / "estudio.json", {"porta": porta, "pid": os.getpid(), "desde": time.time()})
    print(f"  estúdio em {url}", flush=True)
    if not a.sem_abrir:
        threading.Timer(.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    if SISTEMA["acao"] == "reiniciar":                           # mesmo Terminal, mesmo PID, mesma porta
        srv.server_close()
        print("  reiniciando o estúdio...", flush=True)
        args = [sys.executable, str(Path(__file__).resolve()), "--porta", str(porta), "--sem-abrir"]
        os.execv(sys.executable, args + (["--sem-fila"] if a.sem_fila else []))
    if SISTEMA["acao"] == "encerrar":
        print("  estúdio encerrado. Pode fechar esta janela.", flush=True)
        os._exit(0)


if __name__ == "__main__":
    main()
