# -*- coding: utf-8 -*-
"""vagas.py - limite de execução compartilhado entre TODOS os vídeos em andamento (processos diferentes).

Cada vídeo roda no próprio processo, então um semáforo de threads só limita um vídeo. Aqui as vagas são arquivos em
dados/vagas/<nome>_<n>.lock com trava do sistema (fcntl): quem morre solta a vaga sozinho, nunca fica vaga presa.

    with vagas.uma("yt", total=4):
        ...download...
"""
import contextlib
import os
import random
import time

if os.name == "nt":
    import msvcrt
else:
    import fcntl

import base

PASTA = base.DADOS / "vagas"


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
def uma(nome, total, espera_max=1800):
    """Espera uma das `total` vagas de `nome` (em todo o computador) e a segura durante o bloco.
    Passou de `espera_max` segundos esperando: segue sem vaga (nunca trava o vídeo)."""
    total = max(1, int(total))
    PASTA.mkdir(parents=True, exist_ok=True)
    ini, f = time.time(), None
    while f is None:
        for n in random.sample(range(total), total):
            g = open(PASTA / f"{nome}_{n}.lock", "a+b")
            if _tenta(g):
                f = g
                break
            g.close()
        if f is None:
            if time.time() - ini > espera_max:
                break
            time.sleep(random.uniform(0.4, 1.2))
    try:
        yield
    finally:
        if f is not None:
            _solta(f)
            f.close()
