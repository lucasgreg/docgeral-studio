# -*- coding: utf-8 -*-
"""codex_img.py - pictures through the Codex CLI (the student's own login, exactly as installed), many at once, with
Nano Banana as the automatic plan B.

Nothing in the student's Codex folder is read, copied, linked or deleted. Each call runs `codex exec --json`; its first
event carries the session id (thread_id), and Codex keeps that session's pictures in generated_images/<session id>/.
So every call knows which picture is its own, even with many calls at the same time. The picture is taken from the
call's own work folder first (Codex usually saves it there), else from its own session folder.

    gen_many([(key, prompt, out_png), ...], workers=10, log=print) -> {key: seconds or None}
"""
import json
import os
import re
import shutil
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

MODELOS = [m for m in (os.environ.get("DG_CODEX_MODELO_IMG") or "gpt-6-astra").split(",") if m]   # always Astra (the user)
ESFORCO = os.environ.get("DG_CODEX_ESFORCO_IMG", "low")      # the model only calls the image tool: no long reasoning
RX_MODELO = re.compile(r"model.{0,60}(?:not supported|does not exist|not found|unknown)", re.I)
RX_STOP = re.compile(r"usage limit|rate[_ ]?limit|\b429\b|quota|too many requests|not logged in|"
                     r"unauthori[sz]ed|\b401\b|expired", re.I)
_SEM_MODELO = set()          # an image model this plan does not have: the next one, at once
_STOP = {"why": ""}
_LAUNCH = threading.Lock()
_LAST = [0.0]
_LOGIN = {}
STAGGER_S = 1.5


NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _pasta_codex():
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")


def _mata(pid):
    import processos                        # the tree through Windows: taskkill /T hung for minutes on a busy PC (27/set)
    processos.encerra(pid, espera=5)


def _escura(p, limite=14):
    from PIL import Image, ImageStat
    return max(ImageStat.Stat(Image.open(p).convert("L").resize((64, 36))).mean) < limite


def _sessao(out):
    """The session id from the first JSON event of `codex exec --json`."""
    for linha in (out or "").splitlines():
        try:
            d = json.loads(linha)
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("thread_id"):
            return str(d["thread_id"])
    return ""


def gen(prompt, out_png: Path, timeout=300, log=print, modelo=None, esforco=None):
    """One picture -> out_png, or None. One try per model: a failure goes to Nano Banana (no waiting)."""
    if _STOP["why"]:
        return None
    work = out_png.parent / f"_w_{out_png.stem}"
    work.mkdir(parents=True, exist_ok=True)
    full = (prompt.strip() + "\n\nGenerate this image now in 16:9 landscape and SAVE the file in the current "
            "working directory as exactly " + out_png.name + ". Do not ask questions, do not explain — just "
            "generate and save the image.")
    fila = [modelo] if modelo else [m for m in MODELOS if m not in _SEM_MODELO] or MODELOS[-1:]
    for m in fila:
        if _STOP["why"]:
            return None
        with _LAUNCH:                                    # staggered starts
            espera = STAGGER_S - (time.time() - _LAST[0])
            if espera > 0:
                time.sleep(espera)
            _LAST[0] = time.time()
        exe = shutil.which("codex") or "codex"
        argv = [exe, "exec", "-m", m, "-c", 'model_reasoning_effort="%s"' % (esforco or ESFORCO), "--enable", "image_generation",
                "--skip-git-repo-check", "-s", "workspace-write", "-C", str(work), "--json", "-"]
        t_call = time.time()
        proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                encoding="utf-8", errors="replace", shell=exe.lower().endswith((".cmd", ".bat")),
                                creationflags=NOWIN)
        try:
            out = proc.communicate(input=full, timeout=timeout)[0] or ""
        except subprocess.TimeoutExpired:
            _mata(proc.pid)                              # the whole tree (cmd -> node -> codex), not just the shell
            log(f"    {out_png.stem}: tempo esgotado")
            return None
        sessao = _sessao(out)
        got = [p for p in work.glob("*.png") if p.stat().st_mtime >= t_call - 2]
        if not got and sessao:                            # the picture of THIS session only
            got = sorted((_pasta_codex() / "generated_images" / sessao).glob("*.png"))
        if got:
            from PIL import Image
            src = max(got, key=lambda p: p.stat().st_mtime)
            part = out_png.with_suffix(".part.png")
            Image.open(src).convert("RGB").save(part, "PNG")
            os.replace(part, out_png)                    # appears whole or not at all (the engine watches the folder)
            shutil.rmtree(work, ignore_errors=True)      # our own work folder of this call
            return out_png
        if RX_MODELO.search(out) and not modelo:          # this plan lacks the model: the next model, now
            _SEM_MODELO.add(m)
            continue
        if RX_STOP.search(out):
            _STOP["why"] = " | ".join(out.strip().splitlines()[-2:])[:200]
            log("    Codex parou (login ou cota): as imagens que faltam vão pelo plano B")
            return None
        log(f"    {out_png.stem}: sem arquivo")
        return None
    return None


def codex_pronto():
    """Codex installed and logged in (asked to Codex itself; its files are not read)."""
    if "ok" not in _LOGIN:
        exe = shutil.which("codex")
        ok = False
        if exe:
            try:
                r = subprocess.run([exe, "login", "status"], capture_output=True, text=True, timeout=40,
                                   shell=exe.lower().endswith((".cmd", ".bat")), creationflags=NOWIN)
                txt = ((r.stdout or "") + (r.stderr or "")).lower()
                ok = "logged in" in txt and "not logged" not in txt
            except Exception:                            # noqa: BLE001
                ok = False
        _LOGIN["ok"] = ok
    return _LOGIN["ok"]


def gen_many(jobs, workers=10, ref=None, log=print, prefixo=None):
    """jobs = [(key, prompt, out_png)] -> {key: seconds or None}. Codex first (if it is in the image queue and logged in),
    then Nano Banana for whatever is missing or came out black. `prefixo` is accepted and unused (gerador_imagens still
    passes it: each call already knows its own picture by its session id)."""
    took = {}
    fila = [x.strip() for x in (os.environ.get("DG_FILA_IMAGEM") or "codex,nano").split(",") if x.strip()]
    pendentes = [j for j in jobs if not (j[2].exists() and j[2].stat().st_size > 5000)]
    for key, _, _ in jobs:
        if all(key != j[0] for j in pendentes):
            took[key] = 0.0
    if pendentes and fila and fila[0] == "codex" and codex_pronto():
        def um(job):
            key, prompt, out_png = job
            t0 = time.time()
            ok = gen(prompt, out_png, log=log)
            took[key] = round(time.time() - t0, 1) if ok else None
            log(f"  {key}: {'OK' if ok else 'FALHOU'} em {time.time() - t0:.1f}s")
        with ThreadPoolExecutor(max_workers=max(1, min(workers, len(pendentes)))) as ex:
            list(ex.map(um, pendentes))
    for key, prompt, out_png in jobs:                                    # a near-black picture is a failed one
        if out_png.exists() and _escura(out_png):
            log(f"  {key}: saiu escura — refazendo")
            out_png.unlink()
            took[key] = None
    falhas = [j for j in jobs if not j[2].exists()]
    # Nano Banana only when it comes BEFORE the Flow in the queue (27/set: with 'codex,flow,nano' the director's early
    # pictures went to Nano Banana, which spent 11 min failing, while the engine waited for them; now what Codex cannot
    # make comes back at once and the Flow draws it)
    nano_agora = "nano" in fila and ("flow" not in fila or fila.index("nano") < fila.index("flow"))
    if falhas and nano_agora:
        took.update(nano_banana(falhas, log=log))
    return took


def nano_banana(jobs, workers=4, log=print):
    """Plan B, automatic: the pictures Codex could not make come from Nano Banana (Gemini key or agy), same prompt."""
    import llm
    from PIL import Image
    log(f"  plano B: {len(jobs)} imagem(ns) pelo Nano Banana")
    took = {}

    def um(job):
        key, prompt, out_png = job
        t0 = time.time()
        tmp = out_png.parent / f"_nb_{out_png.stem}"
        tmp.mkdir(parents=True, exist_ok=True)
        try:
            path, _, msg = llm.gen_image(key, prompt, out_dir=str(tmp), timeout=600)
            if path and Path(path).exists() and not _escura(Path(path)):
                Image.open(path).convert("RGB").save(out_png, "PNG")
                took[key] = round(time.time() - t0, 1)
            else:
                took[key] = None
        except Exception as e:                                           # noqa: BLE001 - the engine uses another picture
            took[key] = None
            log(f"  {key}: plano B falhou — {type(e).__name__}")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        log(f"  {key}: {'OK (Nano Banana)' if took[key] else 'FALHOU'} em {time.time() - t0:.1f}s")
    with ThreadPoolExecutor(max_workers=workers) as ex:
        list(ex.map(um, jobs))
    return took
