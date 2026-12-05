# -*- coding: utf-8 -*-
"""auditoria.py - conferência SEM IA, no fim de cada vídeo (21/nov): de onde veio cada filmagem usada e se alguma não é fonte livre.
Grava projetos/<slug>/auditoria.json e devolve a lista de problemas (vazia = tudo certo)."""
import json


def _clips(b):
    ids = [s[0] for s in b.get("clip") or []]
    for it in b.get("seq") or []:
        ids += [s[0] for s in it.get("clip") or []]
    return ids


def auditar(slug, work, clips_dir, fonte_livre, log=print):
    try:
        R = json.loads((work / "roteiro.json").read_text(encoding="utf-8"))["B"]
    except Exception:                                  # noqa: BLE001
        return []
    usados = {}
    for i, b in enumerate(R):
        for cid in _clips(b):
            usados.setdefault(cid, []).append(i)
    ruins = []
    for cid, blocos in usados.items():
        canal, titulo = "", ""
        try:
            j = json.loads((clips_dir / f"{cid}.source.json").read_text(encoding="utf-8"))
            canal, titulo = str(j.get("channel") or ""), str(j.get("title") or "")
        except Exception:                              # noqa: BLE001
            if str(cid).startswith(("px_", "pb_")):    # Pexels/Pixabay
                continue
        if not fonte_livre(canal, titulo):
            ruins.append({"clip": cid, "canal": canal, "titulo": titulo[:80], "blocos": blocos[:10]})
    faltas = []                                        # imagens que o render não achou (o log do motor, sem IA)
    try:
        for ln in (work.parent / "motor" / "run.log").read_text(encoding="utf-8", errors="ignore").splitlines():
            if "não existe" in ln and "AVISO" in ln:
                faltas.append(ln.strip()[:140])
    except OSError:
        pass
    if faltas:
        log(f"auditoria: ⚠ {len(faltas)} imagem(ns) faltaram no render e foram trocadas — veja motor/run.log (AVISO: imagem ...)")
    (work / "auditoria.json").write_text(json.dumps({"filmagens": len(usados), "fora_da_lista": ruins, "imagens_trocadas": faltas[:40]}, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"auditoria: {len(usados)} filmagens usadas, {len(ruins)} fora da lista de fontes livres" + ("" if not ruins else " ⚠ " + "; ".join(f"{r['canal'] or '?'}: {r['titulo'][:40]}" for r in ruins[:4])))
    return ruins
