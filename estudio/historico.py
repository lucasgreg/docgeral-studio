# -*- coding: utf-8 -*-
"""historico.py - quantos vídeos e roteiros saíram em cada dia. Guarda em dados/historico_producao.json, então apagar um
projeto ou um roteiro depois não apaga o dia dele."""
import json
import time

import base

ARQ = base.RAIZ / "dados" / "historico_producao.json"


def _le(p):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:                                  # noqa: BLE001
        return {}


def _dia(t):
    return time.strftime("%Y-%m-%d", time.localtime(float(t)))


def historico():
    h = _le(ARQ)
    videos, roteiros = h.get("videos") or {}, h.get("roteiros") or {}
    antes = json.dumps([videos, roteiros], sort_keys=True)
    for f in base.PROJETOS.glob("*/pedido.json"):
        d = _le(f)
        if d.get("entregue") and d.get("entregue_em"):
            videos[f"{f.parent.name}|{_dia(d['entregue_em'])}"] = {"dia": _dia(d["entregue_em"]), "nome": d.get("nome") or f.parent.name}
    for f in (base.RAIZ / "dados" / "roteirista" / "saida").glob("*/meta.json"):
        d = _le(f)
        if d.get("created"):
            roteiros[f.parent.name] = {"dia": _dia(d["created"]), "nome": d.get("title") or f.parent.name}
    if json.dumps([videos, roteiros], sort_keys=True) != antes:
        ARQ.parent.mkdir(parents=True, exist_ok=True)
        ARQ.write_text(json.dumps({"videos": videos, "roteiros": roteiros}, ensure_ascii=False), encoding="utf-8")
    dias = {}
    for tipo, itens in (("videos", videos), ("roteiros", roteiros)):
        for v in itens.values():
            dias.setdefault(v["dia"], {"dia": v["dia"], "videos": [], "roteiros": []})[tipo].append(v["nome"])
    return {"hoje": _dia(time.time()), "dias": [dias[k] for k in sorted(dias, reverse=True)]}
