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
import contextlib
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
CONF_PADRAO = {"ativo": False, "pasta": str(Path.home() / "Downloads" / "DarkPlanner" / "creator"), "espera_min": 40,
               "auto": False, "modelo": "auto"}
MODELOS = ("nano_banana_2", "nano_banana_2_lite", "nano_banana_pro")   # "auto": nesta ordem, muda quando um para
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


def _reescreve(prompt):
    """Prompt barrado pelo filtro do Google: uma reescrita barata; sem IA, desiste (a imagem vai para o Flow)."""
    try:
        import llm
        r = llm.ask_text("An image generator refused this prompt for content policy. Rewrite it: same scene and style, no "
                         "real people, no violence, no minors, no brands. Answer only the new prompt.\n\n" + prompt,
                         effort="low", timeout=60, tag="text")
        return " ".join((r or "").split())
    except Exception:                                  # noqa: BLE001
        return ""


def _automatico(jobs, c, log):
    """Envia os prompts pela API local do app, acompanha e baixa. None = a API não deu: usar o modo de colar."""
    import dp_api
    a, motivo = dp_api.conecta()
    if not a:
        log(f"  DarkPlanner automático indisponível: {motivo}. Seguindo no modo de colar.")
        return None
    slug = _slug_do_png(jobs[0][2])
    pasta = base.PROJETOS / slug / "dp"
    pasta.mkdir(parents=True, exist_ok=True)
    est_f = pasta / "api.json"                                   # o que já foi pedido: uma retomada não pede de novo
    try:
        est = json.loads(est_f.read_text(encoding="utf-8"))
    except Exception:                                  # noqa: BLE001
        est = {}
    porchave = {j[0]: j for j in jobs}

    def salva():
        est_f.write_text(json.dumps(est, ensure_ascii=False, indent=1), encoding="utf-8")
    ordem = list(MODELOS) if c["modelo"] not in MODELOS else [c["modelo"]]
    vez = [0]

    def troca(motivo):
        if vez[0] + 1 >= len(ordem):
            return False
        vez[0] += 1
        log(f"  DarkPlanner: {ordem[vez[0] - 1]} {motivo}; passando para {ordem[vez[0]]}")
        return True

    def envia(prompt):
        while True:
            try:
                return dp_api.envia(a, est["projeto"], prompt, ordem[vez[0]])
            except Exception as e:                     # noqa: BLE001
                if getattr(e, "code", 0) != 400 or not troca("foi recusado pelo app"):
                    raise

    try:
        try:
            vivos = dp_api.jobs(a, est["projeto"]) if est.get("projeto") is not None else None
        except Exception:                              # noqa: BLE001 - projeto apagado no app
            vivos = None
        if not vivos:
            est = {"projeto": dp_api.cria_projeto(a, f"DG {slug}"), "pedidos": {}}
            vivos = {}
        ja = {k for i, k in est["pedidos"].items() if i in vivos and vivos[i].get("status") != "failed"}
        novos = [j for j in jobs if j[0] not in ja]
        for chave, prompt, _ in novos:                           # em série: o app numera na ordem do envio
            est["pedidos"][envia(" ".join(prompt.split()))] = chave
            salva()
        log(f"  DarkPlanner automático: {len(novos)} imagens pedidas ({len(jobs) - len(novos)} já estavam na fila)")
    except Exception as e:                             # noqa: BLE001
        log(f"  DarkPlanner automático: o app recusou o pedido ({type(e).__name__}: {str(e)[:100]})")
        if not est.get("pedidos"):
            return None                                          # nada pedido: dá para colar à mão sem duplicar
    feitas, refeitas, t0 = {}, {}, time.time()
    folga = float(os.environ.get("DG_DP_FOLGA_MIN", "10") or 10) * 60
    teto = t0 + float(os.environ.get("DG_DP_TETO_MIN", "180") or 180) * 60
    ultima, aviso, erros = t0, t0, 0
    trocou = t0
    mudou, trocas = t0, 0                               # troca de projeto quando a fila trava
    parado_s = float(os.environ.get("DG_DP_PARADO_MIN", "2") or 2) * 60
    max_trocas = int(os.environ.get("DG_DP_TROCAS_MAX", "4") or 4)
    while len(feitas) < len(jobs):
        agora = time.time()
        if agora > teto or (agora > t0 + float(c["espera_min"]) * 60 and agora > ultima + folga):
            break
        time.sleep(5)
        try:
            vivos = dp_api.jobs(a, est["projeto"])
            erros = 0
        except Exception:                              # noqa: BLE001
            erros += 1
            if erros >= 24:
                log("  DarkPlanner automático: o app parou de responder")
                break
            continue
        abertos = set()
        for jid, chave in list(est["pedidos"].items()):
            j = vivos.get(jid)
            if not j or chave not in porchave or chave in feitas:
                continue
            st = j.get("status")
            if st == "done":
                try:
                    tmp = pasta / f"_{jid}.bin"
                    tmp.write_bytes(a.pede(f"/api/jobs/{jid}/file", cru=True, timeout=90))
                    if tmp.stat().st_size > 5000 and _converte(tmp, porchave[chave][2]):
                        feitas[chave] = round(time.time() - t0, 1)
                        ultima = time.time()
                    tmp.unlink(missing_ok=True)
                except Exception:                      # noqa: BLE001 - arquivo ainda não pronto: próxima volta
                    abertos.add(chave)
            elif st != "failed":
                abertos.add(chave)
        for jid, chave in list(est["pedidos"].items()):
            j = vivos.get(jid)
            if not j or j.get("status") != "failed" or chave in feitas or chave in abertos or chave not in porchave:
                continue
            n = refeitas.get(chave, 0)
            if n >= 2:
                continue
            refeitas[chave] = n + 1
            erro = str(j.get("error") or "")
            try:
                if any(x in erro.upper() for x in ("UNSAFE", "SEXUAL", "DANGER", "PROMINENT", "MINOR", "POLICY")):
                    novo = _reescreve(porchave[chave][1])
                    if not novo:
                        continue
                    del est["pedidos"][jid]
                    est["pedidos"][envia(novo)] = chave
                    salva()
                else:
                    if any(x in erro.upper() for x in ("QUOTA", "MODEL", "CREDIT")) and (troca("ficou sem cota") or vez[0]):
                        del est["pedidos"][jid]
                        est["pedidos"][envia(" ".join(porchave[chave][1].split()))] = chave
                        salva()
                    else:
                        a.pede(f"/api/jobs/{jid}/retry", {})
                abertos.add(chave)
            except Exception:                          # noqa: BLE001
                pass
        parados = [(i, k) for i, k in est["pedidos"].items() if k in porchave and k not in feitas
                   and (vivos.get(i) or {}).get("status") == "pending"]
        sem_modelo = any((vivos.get(i) or {}).get("waiting_reason") in ("model_unavailable", "quota_reached") for i, _ in parados)
        quieto = time.time() - max(ultima, trocou) > float(os.environ.get("DG_DP_TROCA_MIN", "6") or 6) * 60
        if parados and (sem_modelo and time.time() - trocou > 60 or quieto) and troca("parou de gerar"):
            trocou = time.time()
            for jid, chave in parados:                           # só os que ainda nem começaram: nada é gerado duas vezes
                try:
                    a.pede(f"/api/jobs/{jid}", metodo="DELETE")
                    del est["pedidos"][jid]
                    est["pedidos"][envia(" ".join(porchave[chave][1].split()))] = chave
                    salva()
                    abertos.add(chave)
                except Exception:                      # noqa: BLE001
                    pass
        # 22/dez: a fila de UM projeto do app trava (sem erro, retomar nao resolve) e um projeto novo gera na hora.
        # Sem imagem nova por DG_DP_PARADO_MIN min: pausa o projeto preso e reenvia o que falta num novo.
        falta = [k for k in porchave if k not in feitas]
        quieto_ha = time.time() - max(ultima, mudou)
        if falta and trocas < max_trocas and quieto_ha > parado_s:
            velho = est["projeto"]
            trocas += 1
            mudou = time.time()
            try:
                novo = dp_api.cria_projeto(a, f"DG {slug} r{len(est.get('antigos') or []) + 2}")
                try:
                    a.pede(f"/api/projects/{velho}/paused", {"paused": True}, metodo="PATCH", timeout=15)
                except Exception:                      # noqa: BLE001 - nao pausou: segue, o novo e o que vale
                    pass
                est.update(projeto=novo, pedidos={}, antigos=(est.get("antigos") or []) + [velho])
                salva()
                if trocas >= 2:                        # projeto novo nao bastou: tenta outro modelo
                    troca("parou de gerar")
                for chave in falta:
                    est["pedidos"][envia(" ".join(porchave[chave][1].split()))] = chave
                    salva()
                ultima = trocou = mudou = time.time()
                abertos = set(falta)
                log(f"  ⚠ DarkPlanner parado há {int(quieto_ha / 60)} min: criei um projeto novo no app e reenviei "
                    f"as {len(falta)} imagens que faltam ({trocas}ª troca)")
            except Exception as e:                     # noqa: BLE001 - app fora do ar: tenta de novo depois
                log(f"  ⚠ DarkPlanner parado e não consegui criar o projeto novo ({type(e).__name__}: {str(e)[:80]})")
            if trocas == max_trocas:
                _avisa("DarkPlanner travando", f"Já troquei de projeto {trocas} vezes ({slug[:30]}). Confira o app.")
        if not abertos and len(feitas) < len(jobs):              # tudo que falta falhou de vez
            break
        if time.time() - aviso > 60:
            aviso = time.time()
            motivos = sorted({str(j.get("waiting_reason")) for j in vivos.values() if j.get("waiting_reason")})
            log(f"  DarkPlanner: {len(feitas)} de {len(jobs)} imagens recebidas ({int((aviso - t0) / 60)} min)"
                + (f"; o app está esperando: {', '.join(motivos)}" if motivos else ""))
    faltam = len(jobs) - len(feitas)
    log(f"  DarkPlanner: {len(feitas)} de {len(jobs)} imagens recebidas"
        + (f"; as {faltam} que faltam vão para o próximo motor (Flow)" if faltam else ""))
    return {j[0]: feitas.get(j[0]) for j in jobs}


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
    if c["auto"]:
        # 21/dez: UM vídeo por vez no app (vários projetos juntos travavam a fila dele). O próximo só começa a mandar
        # quando este terminar ou desistir. DG_DP_UM_POR_VEZ=0 volta ao envio livre; DG_DP_FILA_MAX_MIN = quanto espera a vez.
        import vagas
        um = os.environ.get("DG_DP_UM_POR_VEZ", "1") != "0"
        if um:
            log("  DarkPlanner: esperando a vez (o app recebe um vídeo por vez)…")
        with (vagas.uma("dp", 1, espera_max=float(os.environ.get("DG_DP_FILA_MAX_MIN", "360") or 360) * 60) if um
              else contextlib.nullcontext()):
            if um:
                log("  DarkPlanner: minha vez, enviando.")
            r = _automatico(jobs, c, log)
        if r is not None:
            return r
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
