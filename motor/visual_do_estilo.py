# -*- coding: utf-8 -*-
"""O visual que o estilo pede (pedido.json) manda no render e na entrega (24/dez).

Antes o visual chegava ao motor só por uma variável passada de etapa em etapa; uma lista esquecida no meio trocava o
estilo por "dia" e o vídeo saía errado sem ninguém avisar. Agora: o motor lê o pedido.json do projeto, anota o visual
que de fato desenhou, e a entrega compara os dois. Vale para qualquer visual novo, sem lista para atualizar."""
import json
from pathlib import Path


def _le(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def pedido(pasta):
    """O visual escolhido no estilo; "" quando é o Automático (a IA escolhe) ou não há pedido."""
    t = str((_le(Path(pasta) / "pedido.json").get("opcoes") or {}).get("tema") or "")
    return "" if t == "auto" else t


def anota(job, usado):
    (Path(job) / "visual_render.json").write_text(json.dumps({"tema": usado}), encoding="utf-8")


def confere(pasta):
    """"" quando está certo; senão o motivo, em uma frase para a tela."""
    quer = pedido(pasta)
    usado = str(_le(Path(pasta) / "motor" / "visual_render.json").get("tema") or "")
    if quer and usado and usado != quer:
        return f"o estilo pede o visual '{quer}' e o vídeo foi desenhado em '{usado}'"
    return ""
