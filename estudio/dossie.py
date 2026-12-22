# -*- coding: utf-8 -*-
"""dossie.py - aba Dossiê (16/dez): a linha do tempo REAL de cada vídeo, no jeito de um editor. Só LÊ o que a produção
deixou (roteiro.json, words.json, buscas) e o MP4 entregue; as miniaturas saem do MP4 e ficam em dados/dossie/<slug>/."""
import json
import re
import subprocess

import base

CACHE = base.RAIZ / "dados" / "dossie"
NOMES = {"K11": "Número", "K12": "Dado", "K13": "Gráfico", "K19": "Mapa", "K40": "Posição do ranking", "K41": "Dado na tela",
         "K42": "Frase em destaque", "K43": "Número grande", "K44": "Antes e depois", "K45": "Título", "K46": "Tela de impacto",
         "K47": "Globo 3D", "K48": "Barras 3D", "K49": "Foto em 3D", "K50": "Rota no globo", "K51": "Contador 3D",
         "K53": "Linha do tempo 3D", "K70": "Número pontilhado", "K71": "Ficha de procurado", "K72": "Quadro de evidências",
         "K73": "Documento grifado", "K74": "Pasta confidencial", "K75": "Mapa de satélite", "K76": "Capítulo",
         "K77": "Reconstrução", "K90": "Cena sob medida"}


DIRECAO = ("hook", "ritmo", "tema", "transicao", "movimentos", "video_pct", "efeitos", "legenda", "vhs", "resolucao", "filmagem", "diretor")


def _le(p, padrao):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:                                  # noqa: BLE001
        return padrao


def _slug_ok(slug):
    p = base.PROJETOS / str(slug)
    return bool(re.fullmatch(r"[a-z0-9-]+", str(slug))) and (p / "diretor" / "roteiro.json").exists()


def _video(ped):
    e = ped.get("entregue")
    if not e:
        return None
    f = (base.RAIZ / e).resolve()
    return f if f.is_file() and (base.RAIZ / "output").resolve() in f.parents else None


def _canais():
    """pasta do roteiro -> nome do canal; @handle do QR -> nome do canal"""
    nomes = {f.stem: (_le(f, {}).get("name") or f.stem) for f in (base.RAIZ / "dados" / "roteirista" / "canais").glob("*.json")}
    return nomes


def lista():
    nomes, saida = _canais(), base.RAIZ / "dados" / "roteirista" / "saida"
    out, por_handle = [], {}
    for f in base.PROJETOS.glob("*/pedido.json"):
        slug = f.parent.name
        if not _slug_ok(slug) or not (f.parent / "motor" / "words.json").exists():
            continue
        d = _le(f, {})
        rd = str(d.get("roteiro_dir") or "")
        perfil = _le(saida / rd / "meta.json", {}).get("profile") if rd else ""
        qr = d.get("qr_code") if isinstance(d.get("qr_code"), dict) else {}
        handle = str(qr.get("handle") or "")
        try:
            import qr_canal
            handle = qr_canal.normaliza(handle)
        except Exception:                              # noqa: BLE001
            pass
        handle = handle.lstrip("@").lower()
        canal = nomes.get(perfil, "")
        if canal and handle:
            por_handle[handle] = canal
        dur = float(d.get("duracao") or 0) * 60
        out.append({"slug": slug, "nome": d.get("nome") or slug, "quando": float(d.get("entregue_em") or d.get("inicio") or 0),
                    "video": bool(_video(d)), "estilo": d.get("estilo_nome") or "", "canal": canal, "_h": handle, "dur": round(dur)})
    for v in out:                                      # vídeo sem roteiro guardado: o @ do QR diz o canal
        h = v.pop("_h")
        v["canal"] = v["canal"] or por_handle.get(h) or (f"@{h}" if h else f"Sem canal · {v['estilo'] or 'outros'}")
    return {"videos": sorted(out, key=lambda x: -x["quando"])}


def _takes(pasta):
    """id do vídeo do YouTube -> (título, canal)"""
    t = {}

    def anda(x):
        if isinstance(x, dict):
            if x.get("id") and x.get("titulo"):
                t.setdefault(str(x["id"]), (str(x["titulo"]).replace("(ALREADY DOWNLOADED) ", ""), str(x.get("canal") or "")))
            for v in x.values():
                anda(v)
        elif isinstance(x, list):
            for v in x:
                anda(v)
    for n in ("busca_yt.json", "busca_yt_promessa.json", "busca_yt_bruta.json", "baixados.json"):
        anda(_le(pasta / "diretor" / n, {}))
    return t


def _midia(nome, takes):
    n = str(nome or "")
    if n.startswith("c_"):
        return {"tipo": "ia", "nome": "Imagem de IA", "det": n[2:].replace("_", " ")}
    if n.startswith("r_"):
        return {"tipo": "foto", "nome": "Foto de arquivo", "det": n[2:].replace("_", " ")}
    if n.startswith("q_"):
        return {"tipo": "quadro", "nome": "Quadro da filmagem", "det": n}
    if n.startswith(("px_", "pb_")):
        return {"tipo": "banco", "nome": "Banco de vídeo", "det": n}
    tit, canal = takes.get(n, ("", ""))
    return {"tipo": "youtube", "nome": "Filmagem do YouTube", "det": " · ".join(x for x in (tit, canal) if x) or n, "id": n}


def _textos(c):
    """os textos que o gráfico mostra: (campo, texto)"""
    out = []
    for k, v in (c or {}).items():
        if k == "img" or k == "imgs":
            continue
        if isinstance(v, str) and v.strip():
            out.append([k, v])
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            out.append([k, str(v)])
        elif isinstance(v, list):
            for n, x in enumerate(v):
                t = " · ".join(str(y) for y in x if isinstance(y, str)) if isinstance(x, list) else x if isinstance(x, str) else ""
                if t:
                    out.append([f"{k} {n + 1}", t])
    return out


def item(slug):
    if not _slug_ok(slug):
        return {"erro": "não achei esse vídeo"}
    p = base.PROJETOS / slug
    B = _le(p / "diretor" / "roteiro.json", {}).get("B") or []
    W = _le(p / "motor" / "words.json", [])
    ped = _le(p / "pedido.json", {})
    if not B or not W:
        return {"erro": "este vídeo não guardou a linha do tempo"}
    takes, total, cenas, k = _takes(p), float(W[-1][2]) + 1.0, [], 0
    ns = [len(str(b.get("t") or "").split()) for b in B]
    escala = len(W) / max(1, sum(ns))                  # quase sempre 1; absorve pequena diferença de palavras
    for n_b, (b, nb) in enumerate(zip(B, ns)):
        s = float(W[min(len(W) - 1, int(k * escala))][1])
        k += nb
        cortes = []
        fontes = b.get("seq") or ([{"clip": b.get("clip")}] if b.get("clip") else [])
        for it in fontes:
            for c in (it.get("clip") or []):
                cortes.append({**_midia(c[0], takes), "dur": float(c[2]) if len(c) > 2 else 2.0, "de": float(c[1]) if len(c) > 1 else 0})
            if not it.get("clip") and it.get("img"):
                cortes.append({**_midia(it["img"], takes), "dur": 2.5})
        if not cortes:
            img = (b.get("c") or {}).get("img") or b.get("img")
            if img:
                cortes.append({**_midia(img, takes), "dur": 1.0})
        g = b.get("p")
        cenas.append({"s": round(s, 2), "fala": b.get("t") or "", "grafico": NOMES.get(g, "Gráfico animado") if g else "",
                      "cortes": cortes, "fx": b.get("fx") or "", "textos": _textos(b.get("c")) if g else [],
                      "sfx": [[str(x[0]), float(x[1])] for x in _le(p / "motor" / "seg" / f"{n_b:02d}_sfx.json", []) if len(x) >= 2],
                      "destaques": [{"tipo": str(m.get("tipo") or ""), "diz": str(m.get("diz") or ""),
                                     "texto": str(m.get("texto") or m.get("palavra") or m.get("frase") or m.get("valor") or "")}
                                    for m in (b.get("manchetes") or []) if isinstance(m, dict)],
                      "titulo": list(b.get("titulo") or []) if isinstance(b.get("titulo"), list) else []})
    for i, c in enumerate(cenas):
        c["e"] = cenas[i + 1]["s"] if i + 1 < len(cenas) else round(total, 2)
    todos = [x for c in cenas for x in c["cortes"]]
    conta = lambda t: len({x["det"] for x in todos if x["tipo"] == t})   # noqa: E731
    return {"slug": slug, "nome": ped.get("nome") or slug, "estilo": ped.get("estilo_nome") or "", "quando": ped.get("entregue_em"),
            "dur": round(total, 2), "video": bool(_video(ped)), "cenas": cenas,
            "palavras": [[str(x[0]), round(float(x[1]), 2), round(float(x[2]), 2)] for x in W],
            "direcao": {k: v for k, v in (ped.get("opcoes") or {}).items() if k in DIRECAO},
            "voz": (ped.get("opcoes") or {}).get("voz_dp_nome") or "", "musica": ped.get("musica") or "",
            "resumo": {"cenas": len(cenas), "cortes": len(todos), "graficos": sum(1 for c in cenas if c["grafico"]),
                       "youtube": len({x.get("id") for x in todos if x["tipo"] == "youtube"}), "fotos": conta("foto"),
                       "ia": conta("ia"), "banco": conta("banco")}}


def arquivo(slug, nome):
    """'video' = o MP4 entregue; '<seg>.jpg' = o quadro daquele segundo (guardado em disco)."""
    if not _slug_ok(slug):
        return None
    v = _video(_le(base.PROJETOS / slug / "pedido.json", {}))
    if not v:
        return None
    if nome == "video":
        return v
    if nome == "onda.png":                             # a forma de onda do áudio, para a faixa A1
        f = CACHE / slug / nome
        if not f.exists():
            f.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(v), "-filter_complex",
                            "aformat=channel_layouts=mono,showwavespic=s=8000x80:colors=0x4FD1C5:scale=sqrt", "-frames:v", "1", str(f)],
                           capture_output=True, timeout=120)
        return f if f.exists() else None
    m = re.fullmatch(r"(\d{1,6})\.jpg", nome)          # décimos de segundo
    if not m:
        return None
    f = CACHE / slug / nome
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(int(m.group(1)) / 10), "-i", str(v), "-frames:v", "1",
                        "-vf", "scale=240:-2", "-q:v", "5", str(f)], capture_output=True, timeout=30)
    return f if f.exists() else None
