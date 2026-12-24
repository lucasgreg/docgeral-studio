# -*- coding: utf-8 -*-
"""estilos.py - the editing styles (one per channel): voice, music, music level and the options of the video.
Saved in dados/estilos.json on every change (atomic write). The screen creates, edits, duplicates and deletes them,
the examples too.

Rule: the AI pictures of a style are made by "flow" (Google Flow accounts: the DEFAULT) or "codex" (the student's
ChatGPT through the Codex CLI: only when the student picks it). 27/set: "Codex só quando o usuário selecionar;
senão, por padrão, o Flow". A style that names no engine gets the Flow.

    le()                 -> [style, ...]
    salva(lista)         -> {"ok": True, "quando": ...} | {"erro": "...", "estilo": id}
    pedido(style_id)     -> the settings a run needs (voz, musica, musica_db, opcoes, filas) or None
"""
import json
from pathlib import Path
import os
import re
import time

import base

ARQ = base.DADOS / "estilos.json"
OPCOES = ("youtube", "fotos", "estoque", "ia", "vhs", "canal", "revisao", "limpar")
PADRAO_OP = {"youtube": True, "fotos": True, "estoque": True, "ia": False, "motor_ia": "flow", "hook": "classico", "vhs": True,
             "canal": False, "revisao": False, "efeitos": "narrativa", "filmagem": "muita", "limpar": True,
             "video_pct": 100, "tema": "auto", "ritmo": "equilibrado", "diretor": "deepseek", "legenda": "sim",
             "transicao": "corte", "movimentos": "auto", "cenas3d": "nao",
             "arte": "nao", "resolucao": "1080"}
TRANSICOES = ("corte", "flash", "zoom", "misto")
RITMOS = ("simples", "equilibrado", "intenso")   # Mac (13/nov): how much text and graphics land on screen
def _temas():
    """15/dez: os visuais vêm do próprio motor (doc_pecas.THEMES): visual novo já salva, sem lista para manter."""
    s = (Path(__file__).resolve().parents[1] / "motor" / "doc_pecas.py").read_text(encoding="utf-8")
    bloco = s[s.index("\nTHEMES = {"):]
    bloco = bloco[:bloco.index("\n}") + 2]
    return ("auto",) + tuple(re.findall(r'(?m)^    "([a-z0-9_]+)": \{', bloco))


TEMAS = _temas()
HOOKS = ("classico", "manchetes", "impacto", "cinema")   # Mac (14/nov): + 'impacto' (1st sentence on black, flash cuts)        # the opening of the video: 'classico' (as always) | 'manchetes' (v11's headlines)
EFEITOS = ("narrativa", "contagem", "desligado")   # v21's film effects: where the story calls for them | by count | off
FILMAGENS = ("muita", "normal", "pouca")           # v21: how much footage is downloaded


def _exemplos():
    voz = ""
    try:
        voz = json.loads((base.DADOS / "config.json").read_text(encoding="utf-8")).get("voz") or ""
    except (OSError, ValueError):
        pass
    return [
        {"id": "padrao", "nome": "Padrão", "voz": voz or "b59c8403f2354d46ba0003589b947316", "musica": "Sem música",
         "volume_db": -28, "opcoes": dict(PADRAO_OP)},
        {"id": "misterios", "nome": "Mistérios Antigos", "voz": "b59c8403f2354d46ba0003589b947316", "musica": "Sem música",
         "volume_db": -28, "opcoes": dict(PADRAO_OP, ia=True, motor_ia="codex")},
        {"id": "history", "nome": "History Uncovered", "voz": "bf322df2096a46f18c579d0baa36f41d", "musica": "Sem música",
         "volume_db": -28, "opcoes": dict(PADRAO_OP)},
        {"id": "biblia", "nome": "Relatos Bíblicos", "voz": "3f45a7fd7a614655a61eb7027b955783", "musica": "Sem música",
         "volume_db": -28, "opcoes": dict(PADRAO_OP, ia=True, motor_ia="flow", vhs=False, revisao=True)}]


def _limpa(e):
    op = dict(PADRAO_OP)
    op.update({k: bool((e.get("opcoes") or {}).get(k, op[k])) for k in OPCOES})
    mi = str((e.get("opcoes") or {}).get("motor_ia") or "").lower()
    op["motor_ia"] = mi if mi in ("codex", "flow") else "flow"      # 27/set: o Flow é o padrão; o Codex só se escolhido
    hk = str((e.get("opcoes") or {}).get("hook") or "").lower()
    op["hook"] = hk if hk in HOOKS else "classico"                   # every style made before: the classic opening, unchanged
    fx = (e.get("opcoes") or {}).get("efeitos")
    fx = {True: "narrativa", False: "desligado"}.get(fx, str(fx or "").lower()) if isinstance(fx, bool) else str(fx or "").lower()
    op["efeitos"] = fx if fx in EFEITOS else "narrativa"
    fm = str((e.get("opcoes") or {}).get("filmagem") or "").lower()
    op["filmagem"] = fm if fm in FILMAGENS else "muita"
    try:                                                              # % dos blocos com filmagem (o resto: imagens)
        op["video_pct"] = max(0, min(100, int(round(float((e.get("opcoes") or {}).get("video_pct", 100)) / 10) * 10)))
    except (TypeError, ValueError):
        op["video_pct"] = 100
    tm = str((e.get("opcoes") or {}).get("tema") or "").lower()
    op["tema"] = tm if tm in TEMAS else "auto"
    rt = str((e.get("opcoes") or {}).get("ritmo") or "").lower()
    op["ritmo"] = rt if rt in RITMOS else "equilibrado"
    dr = str((e.get("opcoes") or {}).get("diretor") or "").lower()
    op["diretor"] = dr if dr in ("deepseek", "claude") else "deepseek"
    lg = str((e.get("opcoes") or {}).get("legenda") or "").lower()
    op["legenda"] = "nao" if lg == "nao" else "sim"
    tr = str((e.get("opcoes") or {}).get("transicao") or "").lower()
    op["transicao"] = tr if tr in TRANSICOES else "corte"
    op["cenas3d"] = "sim" if str((e.get("opcoes") or {}).get("cenas3d") or "").lower() == "sim" else "nao"
    _a = str((e.get("opcoes") or {}).get("arte") or "").lower()
    op["arte"] = _a if _a in ("sim", "leve") else "nao"                 # Mac (14/nov): K90 (full / economic / off)
    if op.get("tema") in ("dia", "noite"):     # 24/dez: Grafite, Dia e Noite viraram um só ("Padrão")
        op["tema"] = "grafite"
    op["resolucao"] = "720" if str((e.get("opcoes") or {}).get("resolucao") or "") == "720" else "1080"
    op["cortes_paralelo"] = str((e.get("opcoes") or {}).get("cortes_paralelo") or "6")
    op["movimentos"] = "desligado" if str((e.get("opcoes") or {}).get("movimentos") or "").lower() == "desligado" else "auto"
    op["motor_voz"] = "darkplanner" if (e.get("opcoes") or {}).get("motor_voz") == "darkplanner" else "fish"
    op["voz_dp"] = re.sub(r"[^A-Za-z0-9_-]", "", str((e.get("opcoes") or {}).get("voz_dp") or ""))[:80]   # its ids may have hyphens
    op["voz_dp_nome"] = str((e.get("opcoes") or {}).get("voz_dp_nome") or "")[:80]
    try:
        db = max(-45.0, min(-10.0, float(e.get("volume_db", -28))))
    except (TypeError, ValueError):
        db = -28.0
    return {"id": re.sub(r"[^A-Za-z0-9_-]", "", str(e.get("id") or ""))[:40] or "e" + os.urandom(3).hex(),
            "nome": re.sub(r"\s+", " ", str(e.get("nome") or "")).strip()[:60],
            "voz": re.sub(r"[^A-Za-z0-9]", "", str(e.get("voz") or ""))[:64],
            "musica": str(e.get("musica") or "Sem música")[:120], "volume_db": db, "opcoes": op}


def le():
    try:
        d = json.loads(ARQ.read_text(encoding="utf-8"))
        lista = [_limpa(e) for e in (d.get("estilos") or [])]
        if lista:
            return lista
    except (OSError, ValueError):
        pass
    lista = _exemplos()
    _grava(lista)
    return lista


def _grava(lista):
    ARQ.parent.mkdir(parents=True, exist_ok=True)
    tmp = ARQ.with_suffix(".json.tmp")
    tmp.write_text(json.dumps({"versao": 1, "salvo": time.strftime("%Y-%m-%d %H:%M:%S"), "estilos": lista},
                              ensure_ascii=False, indent=2), encoding="utf-8")
    base.troca(tmp, ARQ)


def valida(lista):
    """'' when every style can be saved, else (reason, style id)."""
    if not lista:
        return "mantenha pelo menos um estilo", ""
    nomes = set()
    for e in lista:
        if not e["nome"]:
            return "um estilo está sem nome", e["id"]
        if e["nome"].lower() in nomes:
            return f'já existe um estilo chamado "{e["nome"]}"', e["id"]
        nomes.add(e["nome"].lower())
        if e["opcoes"]["ia"] and e["opcoes"]["motor_ia"] not in ("codex", "flow"):
            return f'"{e["nome"]}" usa imagens de IA sem escolher Codex ou Flow', e["id"]
    return "", ""


def salva(lista):
    lista = [_limpa(e) for e in (lista or [])]
    ids = set()
    for e in lista:                                    # two styles never share an id
        while e["id"] in ids:
            e["id"] = "e" + os.urandom(3).hex()
        ids.add(e["id"])
    erro, eid = valida(lista)
    if erro:
        return {"erro": erro, "estilo": eid}
    _grava(lista)
    return {"ok": True, "quando": time.strftime("%H:%M:%S"), "estilos": lista}


def pedido(estilo_id):
    """The run settings of one style (the studio's pedido format), or None when it does not exist."""
    e = next((x for x in le() if x["id"] == estilo_id), None)
    if not e:
        return None
    op = e["opcoes"]
    mus = "" if e["musica"] in ("", "Sem música") else e["musica"]
    return {"estilo": e["id"], "estilo_nome": e["nome"], "voz": e["voz"], "musica": mus, "musica_db": e["volume_db"],
            "opcoes": {"youtube": op["youtube"], "fotos": op["fotos"], "estoque": op["estoque"], "vhs": op["vhs"],
                       "imagens_ia": op["ia"], "canal": op["canal"], "revisao": op["revisao"], "hook": op["hook"],
                       "efeitos": op["efeitos"], "filmagem": op["filmagem"], "limpar": op["limpar"], "video_pct": op["video_pct"], "tema": op["tema"], "ritmo": op["ritmo"], "diretor": op["diretor"], "legenda": op["legenda"],
                       "transicao": op["transicao"], "movimentos": op["movimentos"], "cenas3d": op["cenas3d"], "arte": op["arte"], "resolucao": op["resolucao"],
                       "motor_voz": op["motor_voz"], "voz_dp": op["voz_dp"]},
            "motor_ia": op["motor_ia"] if op["ia"] else "",
            "sem_motor": bool(op["ia"] and op["motor_ia"] not in ("codex", "flow"))}
