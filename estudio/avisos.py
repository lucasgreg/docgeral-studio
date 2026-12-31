"""Avisos (15/dez, pedido do aluno): todo problema de um video e toda atualizacao pendente aparecem na tela e na
notificacao do Mac. Nada aqui gasta IA: le os logs e consulta o PyPI (so os nomes dos pacotes) uma vez por dia."""
import json
import re
import shutil
import subprocess
import sys
import threading
import time
from importlib import metadata
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
VISTOS = RAIZ / "dados" / "avisos_vistos.json"       # dispensados pelo aluno
AVISADOS = RAIZ / "dados" / "avisos_notificados.json"
VERSOES = RAIZ / "dados" / "atualizacoes.json"
PACOTES = ("yt-dlp", "yt-dlp-ejs")
DIAS = 3
REGRAS = (                                             # (nivel, titulo, padrao no log)
    ("erro", "O vídeo parou", r"⛔"),
    ("erro", "Erro no programa", r"^Traceback"),
    ("aviso", "Imagens trocadas no render: confira o vídeo", r"imagem\(ns\) faltaram"),
    ("aviso", "O envio automático ao Dark Planner não funcionou", r"DarkPlanner automático(?: indisponível|: o app)"),
    ("aviso", "Download do YouTube falhou", r"download falhou|vídeo \S+: \w+ — pulado"),
    ("aviso", "O Wikimedia estava ocupado: menos fotos reais, mais imagens de IA", r"Wikimedia ocupado: (?:[5-9]|\d{2,}) busca"),
    ("info", "Um vídeo baixado não pôde ser analisado (o resto segue)", r"tomadas \S+: .*vídeo pulado"),
    ("aviso", "Pouca imagem real da pessoa do título: os espectadores vão notar", r"pouca imagem real da pessoa"),
    ("aviso", "Pouca filmagem real do que o título promete (os vídeos baixaram, mas poucos mostram o lugar)", r"pouca filmagem real"),
    ("aviso", "Uma conferência não rodou", r"confira o idioma|promessa: conferência \w+Error|conferência pelo diretor: \w+Error"),
)


def _le(p, padrao):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return padrao


def _grava(p, d):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    Path(p).write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def _dos_videos():
    out = []
    for pj in (RAIZ / "projetos").glob("*/pedido.json"):
        log = pj.parent / "diretor.log"
        if not log.exists() or time.time() - log.stat().st_mtime > DIAS * 86400:
            continue
        pe = _le(pj, {})
        nome, slug = pe.get("nome") or pj.parent.name, pj.parent.name
        linhas = log.read_text(encoding="utf-8", errors="replace").splitlines()
        ini = max((i for i, x in enumerate(linhas) if x.startswith("1 blocos:")), default=0)   # só a última rodada
        linhas, rodada = linhas[ini:], f"{slug}:{int(pe.get('inicio') or 0)}:{pe.get('retomadas') or 0}:{int(pe.get('fim') or 0)}"
        for nivel, titulo, rx in REGRAS:
            achou = [x.strip() for x in linhas if re.search(rx, x)]
            if achou:
                out.append({"id": f"{rodada}:{titulo}", "nivel": nivel, "titulo": titulo, "video": nome,
                            "texto": achou[-1][:220] + (f" (+{len(achou) - 1})" if len(achou) > 1 else "")})
        erro = pe.get("erro_entrega") or (pe.get("codigo") not in (0, None) and not pe.get("parado") and f"código {pe.get('codigo')}")
        if erro and not any(a["video"] == nome and a["nivel"] == "erro" for a in out):
            out.append({"id": f"{rodada}:fim", "nivel": "erro", "titulo": "O vídeo não foi entregue", "video": nome,
                        "texto": str(erro)[:220]})
    return out


def _num(v):
    return tuple(int(x) for x in re.findall(r"\d+", v)[:4])


def confere_versoes(forca=False):
    d = _le(VERSOES, {})
    if not forca and time.time() - d.get("quando", 0) < 86400:
        return d
    novos, erro = {}, ""
    for p in PACOTES:
        r = subprocess.run([sys.executable, "-m", "pip", "index", "versions", p], capture_output=True, text=True, timeout=90)
        m = re.match(r"\S+ \(([^)]+)\)", r.stdout or "")
        if m:
            novos[p] = m[1]
        else:
            erro = "não consegui conferir as atualizações (sem internet?)"
    d = {"quando": time.time(), "novos": novos, "erro": erro}
    _grava(VERSOES, d)
    return d


def _das_ferramentas():
    out, d = [], _le(VERSOES, {})
    velho = []
    for p, novo in (d.get("novos") or {}).items():
        try:
            atual = metadata.version(p)
        except metadata.PackageNotFoundError:
            atual = "0"
        if _num(novo) > _num(atual):
            velho.append(f"{p} {atual} → {novo}")
    if any(x.startswith("yt-dlp ") or x.startswith("yt-dlp-ejs 0 ") for x in velho):   # o ejs novo só vale com o yt-dlp novo
        out.append({"id": "atualizar:" + ",".join(velho), "nivel": "aviso", "titulo": "Atualização do baixador do YouTube",
                    "video": "", "texto": "; ".join(velho), "acao": "atualizar"})
    if d.get("erro"):
        out.append({"id": "versoes:" + time.strftime("%F"), "nivel": "aviso", "titulo": "Atualizações", "video": "", "texto": d["erro"]})
    try:                                                   # opção da tela que o estúdio não saberia salvar
        import estilos
        tela = (RAIZ / "estudio" / "ui.html").read_text(encoding="utf-8")
        for campo, aceitos in (("tema", estilos.TEMAS + ("claro",)), ("hook", estilos.HOOKS)):
            fora = sorted(set(re.findall(rf'data-{campo}="([a-z0-9_]+)"', tela)) - set(aceitos))
            if fora:
                out.append({"id": f"opcao:{campo}:{fora}", "nivel": "erro", "titulo": "Uma opção da tela não vai salvar",
                            "video": "", "texto": f"{campo}: {', '.join(fora)}. Não use até corrigir."})
    except Exception:                                      # noqa: BLE001 - só uma conferência
        pass
    for f in ("ffmpeg", "ffprobe", "deno"):
        if not (shutil.which(f) or Path("/opt/homebrew/bin", f).exists()):
            out.append({"id": "falta:" + f, "nivel": "erro", "titulo": f"Falta o programa {f}", "video": "",
                        "texto": "Rode o INSTALAR.command (ou peça ajuda) antes de gerar vídeos."})
    return out


def lista():
    vistos = set(_le(VISTOS, []))
    return [a for a in _das_ferramentas() + _dos_videos() if a["id"] not in vistos]


def dispensar(ids):
    _grava(VISTOS, (_le(VISTOS, []) + list(ids))[-500:])
    return {"ok": True}


def atualizar(ocupado=False):
    if ocupado:
        return {"erro": "há um vídeo rodando: atualize quando ele terminar"}
    r = subprocess.run([sys.executable, "-m", "pip", "install", "-U", "yt-dlp[default]"], capture_output=True, text=True, timeout=600)
    if r.returncode:
        return {"erro": "a atualização falhou: " + (r.stderr or "").strip().splitlines()[-1][:160]}
    return {"ok": True}


def _notifica(a):
    txt = lambda s: s.replace("\\", "").replace('"', "'")[:180]
    subprocess.run(["osascript", "-e", f'display notification "{txt(a["video"] or a["texto"])}" with title "Doc Geral" '
                    f'subtitle "{txt(a["titulo"])}"'], capture_output=True, timeout=20)


def _vigia():
    while True:
        try:
            confere_versoes()
            ja = set(_le(AVISADOS, []))
            novos = [a for a in lista() if a["id"] not in ja]
            for a in novos[:4]:
                if sys.platform == "darwin":
                    _notifica(a)
            if novos:
                _grava(AVISADOS, (list(ja) + [a["id"] for a in novos])[-500:])
        except Exception as e:                                  # noqa: BLE001 - o vigia nunca derruba o estudio
            print("avisos:", type(e).__name__, str(e)[:120])
        time.sleep(30)


def liga():
    threading.Thread(target=_vigia, daemon=True).start()
