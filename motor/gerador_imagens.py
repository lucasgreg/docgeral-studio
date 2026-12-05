# -*- coding: utf-8 -*-
"""gerador_imagens.py - quem desenha as imagens do vídeo, pela fila de imagem da tela (env DG_FILA_IMAGEM, ex.: "flow,codex,nano").

    gen_many(jobs, workers=10, log=print, ref=None, prefixo=None) -> {key: segundos | None}   (contrato do codex_img.gen_many)

- a fila é seguida NA ORDEM; cada motor recebe só o que os anteriores não fizeram ("deu erro, vai para o próximo"):
  "flow" -> flow_esp.gen_many (contas do Google Flow, uma de cada vez, a lógica do CineForge);
  "codex"/"nano" lado a lado -> uma chamada do codex_img com a fila só deles (Codex e/ou Nano Banana).
- estilo Flow = flow,codex,nano · estilo GPT = codex,flow,nano (o Nano Banana grátis quase nunca tem cota: vem por último).
"""
import os
import threading
from pathlib import Path

VAR = "DG_FILA_IMAGEM"
RESERVAS = ("codex", "nano")
_TROCA = threading.Lock()                  # a variável de ambiente vale para o processo inteiro: uma reserva por vez a muda
_SALVA = {"ativa": False, "valor": None}   # enquanto a reserva roda, fila() continua respondendo a fila de verdade


def fila():
    """A fila de imagem da tela, em minúsculas (padrão do estúdio: codex,nano)."""
    v = _SALVA["valor"] if _SALVA["ativa"] else os.environ.get(VAR)
    return [x.strip().lower() for x in (v or "codex,nano").split(",") if x.strip()]


def _pronto(p):
    p = Path(p)
    try:
        return p.is_file() and p.stat().st_size > 5000
    except OSError:
        return False


def _reserva(falta, resto, workers, ref, log, prefixo):
    """O codex_img com a fila SEM o flow (ele só tenta o Codex quando o Codex é o 1º da fila)."""
    import codex_img
    with _TROCA:
        antes = os.environ.get(VAR)
        _SALVA["valor"] = antes
        _SALVA["ativa"] = True
        os.environ[VAR] = ",".join(resto)
        try:
            return codex_img.gen_many(falta, workers=workers, ref=ref, log=log, prefixo=prefixo or "w")
        finally:
            if antes is None:
                os.environ.pop(VAR, None)
            else:
                os.environ[VAR] = antes
            _SALVA["ativa"] = False
            _SALVA["valor"] = None


NOMES = {"flow": "Flow", "codex": "Codex", "nano": "Nano Banana", "dp": "DarkPlanner"}


def gen_many(jobs, workers=10, log=print, ref=None, prefixo=None):
    """jobs = [(key, prompt, png_saida)] -> {key: segundos | None}. The queue is followed IN ORDER and each engine gets
    only what the ones before it did not make. 27/set (measured): with Codex out of credit, 'codex,nano,flow' spent 11 min
    on Nano Banana (free Gemini keys have no image quota, agy said 'resets in 148h') before the Flow made them in 1 min;
    the studio's Codex style is now 'codex,flow,nano'. Codex and Nano side by side run as one codex_img call."""
    jobs = list(jobs)
    f = fila() or ["codex", "nano"]
    took, pend, i = {}, jobs, 0
    while i < len(f) and pend:
        if f[i] == "dp":                                 # 17/nov: app DarkPlanner (modo assistido; desligado = nao faz nada)
            grupo = ["dp"]
            import dp_imagens
            feito = dp_imagens.gen_many(pend, workers=workers, log=log)
        elif f[i] == "flow":
            grupo = ["flow"]
            import flow_esp
            feito = flow_esp.gen_many(pend, workers=workers, log=log)
        else:
            grupo = []
            while i + len(grupo) < len(f) and f[i + len(grupo)] in RESERVAS:
                grupo.append(f[i + len(grupo)])
            if not grupo:                                # a name the studio does not know: skipped
                i += 1
                continue
            feito = _reserva(pend, grupo, workers, ref, log, prefixo)
        took.update({k: v for k, v in (feito or {}).items() if v is not None})
        i += len(grupo)
        pend = [j for j in pend if not took.get(j[0]) and not _pronto(j[2])]
        if pend and i < len(f):
            quem = " -> ".join(NOMES.get(x, x) for x in f[i:])
            log(f"  {' / '.join(NOMES.get(x, x) for x in grupo)} não fez {len(pend)} imagem(ns): vão para {quem}")
    for key, _, png in jobs:
        took.setdefault(key, 0.0 if _pronto(png) else None)
    return took
