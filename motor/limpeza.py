# -*- coding: utf-8 -*-
"""limpeza.py - the space a finished video no longer needs. A 30-minute project takes ~13 GB while it is being made (clip
frames, rendered blocks, the silent joined video, sound files) and the MP4 alone is ~3 GB.

    limpar_trabalho(pasta)  -> bytes freed   keeps the MP4, the credits, the script, the settings and the small logs
    apagar_projeto(pasta)   -> bytes freed   the whole project folder
    limpar_biblioteca()     -> bytes freed   the downloaded footage kept for reuse
    tamanho(pasta)          -> bytes
Nothing outside projetos/ or biblioteca/clips is ever touched (every path is checked before it is removed).
"""
import shutil
from pathlib import Path

import base

# "voz" NÃO entra aqui: a pasta voz/ guarda dpNNN.job.json (jobs já pagos do DarkPlanner).
# Apagamos só os arquivos grandes DE DENTRO da pasta voz/ (voz.wav, sfx.wav, words.json fica).
APAGAR_MOTOR = ("clipframes", "seg", "img", "sat", "_visual.mp4", "_visual_i.mp4", "sfx.wav", "voz.wav", "_lista.txt",
                "_lista_i.txt", "_intro.mp4")
APAGAR_DIRETOR = ("tomadas", "fotos", "revisao")


def _dentro(p, raiz):
    try:
        Path(p).resolve().relative_to(Path(raiz).resolve())
        return True
    except ValueError:
        return False


def tamanho(pasta):
    total = 0
    for f in Path(pasta).rglob("*"):
        try:
            if f.is_file():
                total += f.stat().st_size
        except OSError:
            pass
    return total


def _remove(p, raiz):
    p = Path(p)
    if not p.exists() or not _dentro(p, raiz) or p.resolve() == Path(raiz).resolve():
        return 0
    n = tamanho(p) if p.is_dir() else p.stat().st_size
    if p.is_dir():
        shutil.rmtree(p, ignore_errors=True)
    else:
        p.unlink(missing_ok=True)
    return n


def limpar_trabalho(pasta):
    """The finished video's work files; the MP4, creditos.txt, roteiro.txt, pedido.json and the logs stay."""
    pasta = Path(pasta)
    if not _dentro(pasta, base.PROJETOS):
        return 0
    livre = 0
    for nome in APAGAR_MOTOR:
        livre += _remove(pasta / "motor" / nome, base.PROJETOS)
    # Limpa arquivos grandes DENTRO de motor/voz/ (mas NÃO apaga a pasta voz/ nem dpNNN.job.json)
    voz_pasta = pasta / "motor" / "voz"
    if voz_pasta.exists():
        for nome in ("voz.wav", "sfx.wav"):                      # arquivos grandes de áudio
            livre += _remove(voz_pasta / nome, base.PROJETOS)
    for nome in APAGAR_DIRETOR:
        livre += _remove(pasta / "diretor" / nome, base.PROJETOS)
    for f in (pasta / "motor").glob("_w_*"):                      # leftovers of image calls
        livre += _remove(f, base.PROJETOS)
    return livre


def apagar_projeto(pasta):
    pasta = Path(pasta)
    if not _dentro(pasta, base.PROJETOS) or pasta.resolve() == base.PROJETOS.resolve():
        return 0
    return _remove(pasta, base.PROJETOS)


def limpar_biblioteca():
    livre = 0
    for f in base.CLIPS.glob("*") if base.CLIPS.exists() else []:
        if f.name != "LEIA.txt":
            livre += _remove(f, base.CLIPS)
    return livre
