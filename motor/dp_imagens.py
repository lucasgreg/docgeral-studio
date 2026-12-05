# -*- coding: utf-8 -*-
"""dp_imagens.py - imagens de IA pelo app DarkPlanner (modo ASSISTIDO, 17/nov).

O app do DarkPlanner gera imagens muito mais rápido que o Flow do estúdio (manda o lote inteiro de uma vez). A API local dele
só aceita o token que o próprio app entrega aos agentes que ELE abre; o estúdio não tem esse token. Então o estúdio faz tudo
em volta e você só cola:

  1. junta os prompts do vídeo, numerados "1. ...", um por linha (o formato que o DarkPlanner já entende);
  2. copia o lote para a área de transferência, abre o app e avisa (notificação do Mac + andamento do vídeo) com o NOME do
     projeto a criar ("DG <vídeo>") - você: Novo projeto -> nome -> colar os prompts;
  3. vigia a pasta de saída do DarkPlanner (Downloads/DarkPlanner/creator/<projeto>/images) e, conforme as imagens nascem
     ("<n>_<n>._texto.jpg"), converte para o PNG que o vídeo espera (c_<assunto>.png);
  4. o que não chegar no prazo segue para o próximo motor da fila (Flow), como sempre.

Ligado/desligado em Configurações (dados/imagens_dp.json). Desligado: este módulo não faz nada.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import base

CONF_F = base.RAIZ / "dados" / "imagens_dp.json"
CONF_PADRAO = {"ativo": False, "pasta": str(Path.home() / "Downloads" / "DarkPlanner" / "creator"), "espera_min": 40}
APP = "Dark Planner"


def conf():
    try:
        c = json.loads(CONF_F.read_text(encoding="utf-8"))
    except Exception:                                  # noqa: BLE001
        c = {}
    return {**CONF_PADRAO, **{k: v for k, v in c.items() if k in CONF_PADRAO}}


def ativo():
    return bool(conf()["ativo"]) and sys.platform == "darwin" and Path("/Applications/Dark Planner.app").exists()


def _slug_do_png(png):
    p = Path(png).resolve()
    return p.parent.parent.parent.name if p.parent.name == "img" else p.parent.name


def _pronto(p):
    try:
        return Path(p).is_file() and Path(p).stat().st_size > 5000
    except OSError:
        return False


def _converte(origem, destino):
    """jpg/webp/png do DarkPlanner -> PNG do vídeo. PIL se tiver; senão ffmpeg."""
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_suffix(".tmp.png")
    try:
        try:
            from PIL import Image
            with Image.open(origem) as im:
                im.convert("RGB").save(tmp, "PNG")
        except Exception:                              # noqa: BLE001
            ff = shutil.which("ffmpeg") or "ffmpeg"
            subprocess.run([ff, "-y", "-v", "error", "-i", str(origem), str(tmp)], check=True, timeout=60)
        os.replace(tmp, destino)
        return True
    except Exception:                                  # noqa: BLE001
        tmp.unlink(missing_ok=True)
        return False


def _avisa(titulo, texto):
    try:
        t = texto.replace('"', "'")
        subprocess.run(["osascript", "-e", f'display notification "{t}" with title "{titulo}" sound name "Glass"'],
                       timeout=10, capture_output=True)
    except Exception:                                  # noqa: BLE001
        pass


def _pasta_do_projeto(raiz, nome):
    """A pasta que o app criou para o projeto (ele tira acentos e caracteres especiais do nome)."""
    raiz = Path(raiz)
    alvo = re.sub(r"[^a-z0-9]+", "", nome.lower())
    if not raiz.is_dir():
        return None
    melhor = None
    for d in raiz.iterdir():
        if d.is_dir() and re.sub(r"[^a-z0-9]+", "", d.name.lower()) == alvo:
            melhor = d
            break
    if melhor is None:
        for d in raiz.iterdir():
            if d.is_dir() and alvo and alvo in re.sub(r"[^a-z0-9]+", "", d.name.lower()):
                melhor = d
                break
    if melhor is None:
        return None
    return melhor / "images" if (melhor / "images").is_dir() else melhor


def recupera_atrasadas(jobs, log=print):
    """28/nov: imagens que chegaram DEPOIS que o estudio parou de esperar ficam na pasta do projeto do DarkPlanner.
    Antes de pedir de novo, cada lote antigo deste video (lotes.json: numero do prompt -> chave) e lido e o que ja
    esta la vira o PNG do video. Devolve quantas recuperou."""
    if not jobs or not ativo():
        return 0
    try:
        slug = _slug_do_png(jobs[0][2])
        lotes = json.loads((base.PROJETOS / slug / "dp" / "lotes.json").read_text(encoding="utf-8"))
    except Exception:                                  # noqa: BLE001
        return 0
    porchave, n = {j[0]: j for j in jobs if not _pronto(j[2])}, 0
    for lt in lotes:
        pasta = _pasta_do_projeto(conf()["pasta"], lt.get("projeto") or "")
        if not pasta or not pasta.is_dir():
            continue
        for f in sorted(pasta.iterdir()):
            m = re.match(r"^(\d+)_(\d+)\.", f.name) or re.match(r"^(\d+)_", f.name)
            if not m or f.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp"):
                continue
            chave = (lt.get("mapa") or {}).get(m.group(2) if m.lastindex and m.lastindex >= 2 else m.group(1))
            if chave in porchave and not _pronto(porchave[chave][2]) and f.stat().st_size > 5000 and _converte(f, porchave[chave][2]):
                n += 1
    if n:
        log(f"  DarkPlanner: {n} imagem(ns) que chegaram depois foram recuperadas da pasta do projeto")
    return n


def gen_many(jobs, workers=10, log=print, ref=None, prefixo=None):
    """jobs = [(chave, prompt, png_saida)] -> {chave: segundos | None}. Ver o texto do módulo."""
    try:
        recupera_atrasadas(jobs, log=log)
    except Exception as e:                             # noqa: BLE001 - so uma ajuda: nunca derruba a geracao
        log(f"  DarkPlanner: recuperar atrasadas falhou ({type(e).__name__})")
    jobs = [j for j in jobs if not _pronto(j[2])]
    if not jobs or not ativo():
        return {}
    c = conf()
    slug = _slug_do_png(jobs[0][2])
    pasta_proj = base.PROJETOS / slug / "dp"
    pasta_proj.mkdir(parents=True, exist_ok=True)
    est_f = pasta_proj / "lotes.json"
    try:
        lotes = json.loads(est_f.read_text(encoding="utf-8"))
    except Exception:                                  # noqa: BLE001
        lotes = []
    mapa = {str(i): j[0] for i, j in enumerate(jobs, 1)}          # numero do prompt -> chave da imagem
    texto = "\n".join(f"{i}. {re.sub(chr(10) + '+', ' ', j[1]).strip()}" for i, j in enumerate(jobs, 1))
    if lotes and lotes[-1].get("mapa") == mapa:                   # retomada do mesmo lote inteiro: mantém o mesmo nome
        nlote = int(lotes[-1].get("lote") or len(lotes))
        nome = lotes[-1].get("projeto") or f"DG {slug}"
    else:
        nlote = len(lotes) + 1
        nome = f"DG {slug}" + (f" {nlote}" if nlote > 1 else "")
        lotes.append({"lote": nlote, "projeto": nome, "n": len(jobs), "mapa": mapa, "inicio": time.time()})
    (pasta_proj / f"lote{nlote}.txt").write_text(texto, encoding="utf-8")
    est_f.write_text(json.dumps(lotes, ensure_ascii=False, indent=1), encoding="utf-8")
    try:
        subprocess.run(["pbcopy"], input=texto.encode("utf-8"), timeout=10)
    except Exception:                                  # noqa: BLE001
        pass
    try:
        subprocess.Popen(["open", "-a", APP], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:                                  # noqa: BLE001
        pass
    _avisa("Doc Geral Studio · DarkPlanner", f"Novo projeto «{nome}» e cole (Cmd+V): {len(jobs)} prompts já estão copiados.")
    log(f"  DarkPlanner: {len(jobs)} prompts copiados. No app: Novo projeto, nome «{nome}», colar (Cmd+V) no campo de prompts. "
        f"O estúdio vigia a pasta e segue sozinho.")
    (base.RAIZ / "dados").mkdir(exist_ok=True)
    espera = {"slug": slug, "projeto": nome, "n": len(jobs), "feitas": 0, "desde": time.time(), "arquivo": str(pasta_proj / f"lote{nlote}.txt")}
    esp_dir = base.RAIZ / "dados" / "dp_espera"                  # 25/nov: UM arquivo por video (antes um so: o 2o video apagava o aviso do 1o)
    esp_dir.mkdir(parents=True, exist_ok=True)
    esp_f = esp_dir / f"{slug}.json"

    def grava_espera(**kw):
        espera.update(kw)
        try:
            esp_f.write_text(json.dumps(espera, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
    grava_espera()
    t0, prazo, feitas, tentadas = time.time(), time.time() + float(c["espera_min"]) * 60, {}, {}
    porchave = {j[0]: j for j in jobs}
    ultimo_aviso = t0
    # 28/nov: o prazo antigo cortava no meio da entrega (Kitigoma: 29 de 80 aos 40 min; as outras 51 chegaram nos 5 min
    # seguintes). Enquanto chegar imagem nova, a espera continua: +DG_DP_FOLGA_MIN (10) depois da ULTIMA que chegou,
    # ate o teto DG_DP_TETO_MIN (180) contado do comeco.
    folga = float(os.environ.get("DG_DP_FOLGA_MIN", "10") or 10) * 60
    teto = t0 + float(os.environ.get("DG_DP_TETO_MIN", "180") or 180) * 60
    n_antes, ultima_chegada = 0, t0
    while (time.time() < prazo or (feitas and time.time() < min(teto, ultima_chegada + folga))) and len(feitas) < len(jobs):
        pasta = _pasta_do_projeto(c["pasta"], nome)
        if pasta and pasta.is_dir():
            for f in sorted(pasta.iterdir()):
                m = re.match(r"^(\d+)_(\d+)\.", f.name) or re.match(r"^(\d+)_", f.name)
                if not m or f.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp"):
                    continue
                n = m.group(2) if m.lastindex and m.lastindex >= 2 else m.group(1)
                chave = mapa.get(n)
                if not chave or chave in feitas:
                    continue
                try:                                   # arquivo ainda sendo escrito: espera o tamanho parar
                    t1 = f.stat().st_size
                    time.sleep(0.4)
                    if f.stat().st_size != t1 or t1 < 5000:
                        continue
                except OSError:
                    continue
                if _converte(f, porchave[chave][2]):
                    feitas[chave] = round(time.time() - t0, 1)
                    grava_espera(feitas=len(feitas))
        if len(feitas) > n_antes:
            ultima_chegada, n_antes = time.time(), len(feitas)
        if time.time() - ultimo_aviso > 120:
            ultimo_aviso = time.time()
            if not feitas:
                log(f"  DarkPlanner: ainda esperando o projeto «{nome}» aparecer com imagens ({int((time.time() - t0) / 60)} min)")
            else:
                log(f"  DarkPlanner: {len(feitas)} de {len(jobs)} imagens recebidas ({int((time.time() - t0) / 60)} min); esperando o resto")
        time.sleep(3)
    faltam = len(jobs) - len(feitas)
    log(f"  DarkPlanner: {len(feitas)} de {len(jobs)} imagens recebidas" + (f"; as {faltam} que faltam vão para o próximo motor (Flow)" if faltam else ""))
    grava_espera(feitas=len(feitas), fim=time.time())
    try:
        esp_f.unlink()
    except OSError:
        pass
    return {j[0]: feitas.get(j[0]) for j in jobs}
