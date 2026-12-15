"""Shorts (8/dez): a parte do estúdio da aba Shorts. Só lista, guarda escolhas e dispara o `shorts_motor.py` num processo
separado (o trabalho pesado nunca roda dentro do estúdio). Dados em dados/shorts/<id>/."""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import shorts_motor as M

AQUI = Path(__file__).resolve().parent
PY = sys.executable
EXT_VIDEO = (".mp4", ".mov", ".m4v", ".mkv", ".webm")
_ENV = {"fn": None}                                     # o estúdio passa a função que põe as chaves no ambiente


def liga(env_chaves):
    _ENV["fn"] = env_chaves


def _slugifica(s):
    s = re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")
    return s[:50] or "video"


def _vivo(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, ValueError, TypeError):
        return False


def _ocupado(sid):
    e = M.le(M.pasta(sid) / "estado.json", {}) or {}
    return e.get("pid") and _vivo(e["pid"]) and e.get("etapa") in ("preparando", "analisando", "gerando")


def _dispara(sid, *args):
    if _ocupado(sid):
        return {"erro": "esse vídeo já está trabalhando: espere terminar"}
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    env["PATH"] = "/opt/homebrew/bin:/usr/local/bin:" + os.path.expanduser("~/.local/bin") + ":" + env.get("PATH", "")
    if _ENV["fn"]:
        env = _ENV["fn"](env)
    p = subprocess.Popen([PY, str(AQUI / "shorts_motor.py"), *[str(a) for a in args]], cwd=str(AQUI), env=env,
                         stdout=subprocess.DEVNULL, stderr=open(M.pasta(sid) / "erro.txt", "a"),
                         start_new_session=True)
    etapa = {"prepara": "preparando", "analisa": "analisando", "render": "gerando"}[args[0]]
    M.estado(sid, pid=p.pid, etapa=etapa, erro="", msg="começando…", pct=1)
    return {"ok": True, "id": sid}


# ------------------------------------------------------------------ listas
def videos_estudio():
    """Vídeos entregues pelo estúdio que ainda têm o tempo das palavras (words.json)."""
    out = []
    for ped_f in M.PROJETOS.glob("*/pedido.json"):
        ped = M.le(ped_f, {}) or {}
        mp4 = ped.get("entregue")
        if not mp4:
            continue
        mp4 = (M.RAIZ / mp4) if not os.path.isabs(mp4) else Path(mp4)
        slug = ped_f.parent.name
        if not mp4.exists() or not (ped_f.parent / "motor" / "words.json").exists():
            continue
        try:
            em = float(ped.get("entregue_em") or 0)
        except ValueError:
            em = 0
        out.append({"slug": slug, "nome": ped.get("nome") or slug, "lang": ped.get("lang") or "",
                    "dur": ped.get("duracao") or "", "em": em, "tem": (M.pasta("e-" + slug) / "fonte.json").exists()})
    return sorted(out, key=lambda x: -x["em"])


def _resumo(sid):
    p = M.pasta(sid)
    f = M.le(p / "fonte.json", {}) or {}
    e = M.le(p / "estado.json", {}) or {}
    if e.get("etapa") in ("preparando", "analisando", "gerando") and e.get("pid") and not _vivo(e["pid"]):
        e.update(etapa="erro", erro=e.get("erro") or "o trabalho parou no meio (fechou o estúdio ou o Mac dormiu?)")
    an = M.le(p / "analise.json", {}) or {}
    feitos = M.le(p / "feitos.json", {}) or {}
    return {"id": sid, "nome": f.get("nome"), "tipo": f.get("tipo"), "lang": f.get("lang"), "duracao": f.get("duracao"),
            "forma": f.get("forma") or "crop", "estado": e, "n_cortes": len(an.get("cortes") or []), "n_feitos": len(feitos),
            "criado": f.get("criado") or 0}


def estado_geral():
    itens = []
    if M.DADOS.exists():
        for d in M.DADOS.iterdir():
            if (d / "fonte.json").exists():
                itens.append(_resumo(d.name))
    itens.sort(key=lambda x: -(x["criado"] or 0))
    return {"trabalhos": itens, "videos": videos_estudio(), "agora": time.time()}


def item(sid):
    p = M.pasta(sid)
    if not (p / "fonte.json").exists():
        return {"erro": "não achei"}
    r = _resumo(sid)
    an = M.le(p / "analise.json", {}) or {}
    feitos = M.le(p / "feitos.json", {}) or {}
    for c in an.get("cortes") or []:
        fe = feitos.get(str(c["k"]))
        c["feito"] = bool(fe and Path(fe["arquivo"]).exists())
        c["feito_t"] = fe["t"] if fe else 0
    r.update(analise=an, pasta_saida=(r["estado"] or {}).get("pasta_saida") or "")
    return r


# ------------------------------------------------------------------ ações
def novo_do_estudio(slug):
    ped = M.le(M.PROJETOS / slug / "pedido.json", {}) or {}
    mp4 = ped.get("entregue")
    if not mp4:
        return {"erro": "esse vídeo ainda não foi entregue"}
    sid = "e-" + slug
    if (M.pasta(sid) / "frases.json").exists():
        return {"ok": True, "id": sid}                    # já lido antes: só abre
    M.grava(M.pasta(sid) / "fonte.json", {"id": sid, "tipo": "estudio", "slug": slug,
                                          "video": str((M.RAIZ / mp4) if not os.path.isabs(mp4) else mp4),
                                          "nome": ped.get("nome") or slug, "titulo": ped.get("nome") or slug,
                                          "lang": ped.get("lang") or "", "criado": time.time()})
    return _dispara(sid, "prepara", sid)


def novo_importado(caminho, forma="crop"):
    v = Path(os.path.expanduser(str(caminho or "").strip().strip("'\"")))
    if not v.is_file() or v.suffix.lower() not in EXT_VIDEO:
        return {"erro": "escolha um vídeo .mp4, .mov, .m4v, .mkv ou .webm"}
    sid = "i-" + time.strftime("%Y%m%d-%H%M%S") + "-" + _slugifica(v.stem)
    M.grava(M.pasta(sid) / "fonte.json", {"id": sid, "tipo": "importado", "video": str(v), "nome": v.stem,
                                          "titulo": v.stem, "lang": "", "forma": forma if forma in ("crop", "fit") else "crop",
                                          "criado": time.time()})
    return _dispara(sid, "prepara", sid)


def escolher_arquivo():
    """Abre a janela do Finder para escolher o vídeo (o arquivo fica onde está: nada é copiado)."""
    scr = 'POSIX path of (choose file with prompt "Escolha o vídeo para fatiar em Shorts" of type {"public.movie"})'
    try:
        r = subprocess.run(["osascript", "-e", scr], capture_output=True, text=True, timeout=600)
    except subprocess.TimeoutExpired:
        return {"erro": "a janela ficou aberta tempo demais"}
    caminho = (r.stdout or "").strip()
    return {"ok": True, "caminho": caminho} if caminho else {"cancelado": True}


def editar(sid, k, campos):
    f = M.pasta(sid) / "analise.json"
    an = M.le(f, {}) or {}
    fr = M.le(M.pasta(sid) / "frases.json", []) or []
    for c in an.get("cortes") or []:
        if c["k"] != int(k):
            continue
        for x in ("titulo", "gancho", "descricao"):
            if x in campos:
                c[x] = str(campos[x])[:600 if x == "descricao" else 100]
        # ajuste fino: começa/termina uma frase antes ou depois
        de = c["de"] + int(campos.get("de_mais") or 0)
        ate = c["ate"] + int(campos.get("ate_mais") or 0)
        de, ate = max(0, min(de, len(fr) - 1)), max(0, min(ate, len(fr) - 1))
        if ate >= de and (de, ate) != (c["de"], c["ate"]):
            if fr[ate]["e"] - fr[de]["s"] > 90:
                return {"erro": "passaria de 90 segundos"}
            c.update(de=de, ate=ate, s=fr[de]["s"], e=fr[ate]["e"], dur=round(fr[ate]["e"] - fr[de]["s"], 1))
            c["risco_yt"] = M._risco(c, M.le(M.pasta(sid) / "trechos.json", []) or [])
        M.grava(f, an)
        return {"ok": True, "corte": c}
    return {"erro": "não achei esse momento"}


def texto_corte(sid, k):
    an = M.le(M.pasta(sid) / "analise.json", {}) or {}
    fr = M.le(M.pasta(sid) / "frases.json", []) or []
    for c in an.get("cortes") or []:
        if c["k"] == int(k):
            return {"ok": True, "texto": " ".join(x["t"] for x in fr[c["de"]:c["ate"] + 1])}
    return {"erro": "não achei"}


def apagar(sid):
    import shutil
    p = M.pasta(sid)
    if not re.match(r"^[ei]-[\w.-]+$", sid) or not p.is_dir():
        return {"erro": "não achei"}
    if _ocupado(sid):
        return {"erro": "espere o trabalho terminar"}
    shutil.rmtree(p)
    return {"ok": True}


def abrir_pasta(sid):
    e = M.le(M.pasta(sid) / "estado.json", {}) or {}
    d = e.get("pasta_saida")
    if not d or not Path(d).is_dir():
        return {"erro": "ainda não há Shorts prontos"}
    subprocess.Popen(["open", d])
    return {"ok": True}


def arquivo(sid, nome):
    """Arquivos que a tela mostra: o vídeo original (para a prévia) e os Shorts prontos (mp4/jpg)."""
    if not re.match(r"^[ei]-[\w.-]+$", sid or ""):
        return None
    p = M.pasta(sid)
    if nome == "fonte":
        v = Path((M.le(p / "fonte.json", {}) or {}).get("video") or "")
        return v if v.is_file() else None
    if re.match(r"^\d{2}\.(mp4|jpg)$", nome or ""):
        f = p / "cortes" / nome
        return f if f.is_file() else None
    return None


def _ok_sid(sid):
    return bool(re.match(r"^[ei]-[\w.-]+$", sid or "")) and (M.pasta(sid) / "fonte.json").exists()


def handle(metodo, caminho, q, d):
    a = caminho[len("/api/shorts/"):]
    d = d or {}
    if metodo == "GET":
        if a == "estado":
            return estado_geral()
        if a == "item":
            return item(q.get("id") or "")
        if a == "texto":
            return texto_corte(q.get("id") or "", q.get("k") or 0)
        return {"erro": "rota desconhecida"}
    sid = d.get("id") or ""
    if a == "novo":
        return novo_do_estudio(d["slug"]) if d.get("slug") else novo_importado(d.get("caminho"), d.get("forma") or "crop")
    if a == "escolher":
        return escolher_arquivo()
    if not _ok_sid(sid):
        return {"erro": "não achei esse vídeo"}
    if a == "analisar":
        n = max(3, min(15, int(d.get("n") or 8)))
        return _dispara(sid, "analisa", sid, n, "claude" if d.get("claude") else "")
    if a == "gerar":
        ks = [int(k) for k in d.get("ks") or [] if str(k).isdigit()]
        if not ks:
            return {"erro": "marque pelo menos um momento"}
        return _dispara(sid, "render", sid, ",".join(map(str, ks)))
    if a == "reler":
        return _dispara(sid, "prepara", sid)
    if a == "forma":
        f = M.le(M.pasta(sid) / "fonte.json", {}) or {}
        f["forma"] = "fit" if d.get("forma") == "fit" else "crop"
        M.grava(M.pasta(sid) / "fonte.json", f)
        return {"ok": True}
    if a == "editar":
        return editar(sid, d.get("k", -1), d)
    if a == "apagar":
        return apagar(sid)
    if a == "abrir":
        return abrir_pasta(sid)
    return {"erro": "rota desconhecida"}
