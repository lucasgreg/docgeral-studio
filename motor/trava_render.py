# -*- coding: utf-8 -*-
"""trava_render.py - one render at a time on this computer (motor.py takes it right before drawing the blocks).

The studio prepares the next video (voice, plan, downloads, choices, pictures) while this one renders; the renders
themselves never overlap: each one uses every processor core (Chromium + ffmpeg per block).
The lock is the operating system's lock on dados/render.lock, held by the render process itself: if the process ends in
any way (done, crash, Parar/taskkill) the system releases it. No stale lock file ever blocks the next video.

    with trava_render.vez(log=log, quem="ilha-de-pascoa"):
        ...render...
"""
import contextlib
import json
import os
import time

if os.name == "nt":
    import msvcrt
else:
    import fcntl

import base

ARQ = base.DADOS / "render.lock"
DONO = base.DADOS / "render.dono.json"                  # who holds it (only for the screen; the lock is the real thing)


def _tenta(f):
    try:
        if os.name == "nt":
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def livre():
    """True when no render holds the lock right now (a test that releases at once)."""
    ARQ.parent.mkdir(parents=True, exist_ok=True)
    with open(ARQ, "a+b") as f:
        if not _tenta(f):
            return False
        _solta(f)
        return True


PRIO = base.DADOS / "prioridade.json"                   # 24/dez: o video que o aluno marcou para renderizar primeiro
PRIO_ESPERA_S = 30 * 60                                 # quanto os outros aguardam por ele enquanto ainda prepara


def prioridade():
    try:
        return json.loads(PRIO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _vivo(slug):
    try:
        pid = int((base.PROJETOS / slug / "pid.txt").read_text().strip())
        if os.name != "nt":
            os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except (OSError, ValueError):
        return False


def _cede_para(quem):
    """O slug prioritario a quem este video deve ceder a vez ('' = segue a vida). Ele precisa estar vivo e ja na espera
    do render, ou ter sido marcado ha pouco (ainda preparando). Parado ou morto, ninguem espera por ele."""
    p = prioridade()
    s = str(p.get("slug") or "")
    if not s or s == quem or not _vivo(s):
        return ""
    try:
        esperando = bool(json.loads((base.PROJETOS / s / "espera_render.json").read_text(encoding="utf-8")).get("inicio"))
    except (OSError, ValueError):
        esperando = False
    return s if esperando or time.time() - float(p.get("quando") or 0) < PRIO_ESPERA_S else ""


def _solta(f):
    try:
        if os.name == "nt":
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            fcntl.flock(f.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass


@contextlib.contextmanager
def vez(log=print, quem="", espera_s=None):
    """Waits for the turn (forever by default: the video before is rendering) and holds it until the block ends."""
    ARQ.parent.mkdir(parents=True, exist_ok=True)
    f = open(ARQ, "a+b")
    if f.seek(0, 2) == 0:                               # one byte to lock (Windows locks a byte range)
        f.write(b"\0")
        f.flush()
    t0, avisou = time.time(), False
    reg = base.PROJETOS / quem / "espera_render.json" if quem else None       # 21/dez: a espera da vez nao conta no tempo do video
    antes = 0.0
    if reg is not None:
        try:
            antes = float(json.loads(reg.read_text(encoding="utf-8")).get("total") or 0)
        except (OSError, ValueError):
            antes = 0.0
    while _cede_para(quem) or not _tenta(f):
        if not avisou:
            if reg is not None:
                try:
                    reg.write_text(json.dumps({"total": antes, "inicio": t0}), encoding="utf-8")
                except OSError:
                    pass
            try:
                d = json.loads(DONO.read_text(encoding="utf-8"))
                outro = f" ({d.get('quem')})" if d.get("quem") else ""
            except (OSError, ValueError):
                outro = ""
            p_ = _cede_para(quem)
            log(f"esperando a vez do render: a prioridade é de {p_}" if p_ else
                f"esperando a vez do render: outro vídeo está renderizando{outro}")
            avisou = True
        if espera_s is not None and time.time() - t0 > espera_s:
            f.close()
            raise TimeoutError("a vez do render não chegou")
        time.sleep(2)
    if avisou:
        if reg is not None:
            try:
                reg.write_text(json.dumps({"total": antes + time.time() - t0, "inicio": None}), encoding="utf-8")
            except OSError:
                pass
        log(f"a vez do render chegou ({time.time() - t0:.0f} s esperando)")
    if quem and prioridade().get("slug") == quem:          # conseguiu a vez: a prioridade foi cumprida
        try:
            PRIO.unlink(missing_ok=True)
        except OSError:
            pass
    try:
        DONO.write_text(json.dumps({"quem": quem, "pid": os.getpid(), "desde": time.time()}), encoding="utf-8")
    except OSError:
        pass
    try:
        yield
    finally:
        try:
            DONO.unlink(missing_ok=True)
        except OSError:
            pass
        _solta(f)
        f.close()
