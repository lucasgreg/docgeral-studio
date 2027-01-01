# -*- coding: utf-8 -*-
"""roteirista.py - ROTEIROS dentro do Doc Geral Studio: canais, referencias, geracao em paralelo e envio para a producao.

O motor (pesquisa -> plano -> capitulos+revisao em paralelo -> montagem) esta em roteirista_motor.py. Aqui ficam:
  * os canais (dados/roteirista/canais/*.json): idioma, publico, guia cultural, estrutura mestre e o ESTILO DE EDICAO do
    estudio que cada canal usa (o mesmo de dados/estilos.json);
  * as tarefas em andamento (memoria) e os roteiros prontos (dados/roteirista/saida/<pasta>/meta.json);
  * o botao "Enviar para producao": entrega titulo + texto + estilo a fila do estudio (studio.fila_adiciona).
Biblioteca padrao apenas. O estudio liga as pecas dele em liga(); a tela chama handle().
"""
import glob
import io
import json
import os
import re
import shutil
import threading
import time
import urllib.parse
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import roteirista_motor as M
from motor import base

RAIZ = Path(M.DADOS).parent.parent
ROTEIROS = RAIZ / "roteiros"                      # copia do .txt de cada roteiro pronto: roteiros/<canal>/<titulo>.txt
JOBS = {}
_POOL = ThreadPoolExecutor(max_workers=14)
_L = threading.Lock()
_ENVIA = {"fila": None, "estilos": None}          # peças do estudio (injetadas em liga)
REFT = Path(M.DADOS) / "refs_texto"               # o texto de cada referencia, guardado NA HORA (nada se perde se a IA falhar)
_CL = threading.RLock()                           # edicao dos arquivos de canal
_VIGIA = []


def liga(fila_adiciona, estilos, chaves):
    """Chamado pelo studio.py: a fila de producao, os estilos de edicao e as chaves do estudio."""
    _ENVIA["fila"], _ENVIA["estilos"] = fila_adiciona, estilos
    M.CHAVES = chaves
    if not _VIGIA:                                # o vigia refaz sozinho o que ficou pendente quando uma IA volta
        _VIGIA.append(threading.Thread(target=_vigia, daemon=True))
        _VIGIA[0].start()


# ── arquivos ─────────────────────────────────────────────────────────────────────────────────────────
def _le(p, padrao=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return padrao


def _grava(p, obj):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    tmp = str(p) + ".tmp"
    Path(tmp).write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def _lista(d):
    out = []
    for f in sorted(glob.glob(os.path.join(M.DIRS[d], "*.json"))):
        o = _le(f)
        if isinstance(o, dict):
            out.append(o)
    return out


def canal(cid):
    cid = os.path.basename(str(cid or ""))
    return _le(os.path.join(M.DIRS["profiles"], cid + ".json")) if cid else None


def _salva_canal(c):
    _grava(os.path.join(M.DIRS["profiles"], c["id"] + ".json"), c)


_TRAVA_NUM = threading.Lock()


def _numera(itens):
    """Numero por canal SEM buracos (1, 2, 3... na ordem de criacao), gravado no meta.json: e o que aparece na lista e no
    nome do arquivo baixado. Apagou um roteiro, os de depois descem um (24/dez, pedido do dono). Adaptacao leva o numero do pai."""
    with _TRAVA_NUM:
        por_dir = {m["dir"]: m for m in itens}
        antes = {m["dir"]: m.get("num") for m in itens}
        filhos = [m for m in itens if m.get("adaptado_de") in por_dir]
        proprios = [m for m in itens if m.get("adaptado_de") not in por_dir]   # adaptacao sem o pai entra na fila normal
        proprios.sort(key=lambda x: (int(x.get("num") or 10 ** 9), x.get("lote") or x.get("created", 0), x.get("ordem") or 0, x.get("created", 0)))
        ultimos = {}
        for m in proprios:
            c = str(m.get("profile") or "")
            m["num"] = ultimos[c] = ultimos.get(c, 0) + 1
        for m in filhos:
            m["num"] = por_dir[m["adaptado_de"]].get("num")
        for m in itens:
            if m.get("num") == antes[m["dir"]]:
                continue
            meta = os.path.join(M.DIRS["output"], m["dir"], "meta.json")
            atual = _le(meta)
            if isinstance(atual, dict):
                atual["num"] = m["num"]
                _grava(meta, atual)


def historico():
    out = []
    for f in glob.glob(os.path.join(M.DIRS["output"], "*", "meta.json")):
        m = _le(f)
        if isinstance(m, dict):
            m["dir"] = os.path.basename(os.path.dirname(f))
            out.append(m)
    _numera(out)
    # lotes mais novos primeiro; dentro do lote, na ORDEM em que voce colou os titulos
    return sorted(out, key=lambda x: (-(x.get("lote") or x.get("created", 0)), x.get("ordem") or 0, -x.get("created", 0)))[:400]


def _estilos():
    try:
        return [{"id": e.get("id"), "nome": e.get("nome")} for e in (_ENVIA["estilos"].le() or [])]
    except Exception:  # noqa: BLE001
        return []


_ISO = {"portugues": "pt", "ingles": "en", "espanhol": "es", "frances": "fr", "alemao": "de", "italiano": "it", "tcheco": "cs", "polones": "pl",
        "japones": "ja", "coreano": "ko", "hindi": "hi", "russo": "ru", "holandes": "nl", "turco": "tr", "arabe": "ar", "chines": "zh",
        "sueco": "sv", "grego": "el", "romeno": "ro", "ucraniano": "uk", "hungaro": "hu", "indonesio": "id", "vietnamita": "vi", "tailandes": "th"}


def iso_idioma(txt):
    """'Francês (França)' -> 'fr'; '' quando nao reconhece."""
    import unicodedata
    t = unicodedata.normalize("NFKD", str(txt or "")).encode("ascii", "ignore").decode().lower().strip()
    for nome, cod in _ISO.items():
        if t.startswith(nome) or re.search(r"\b" + nome + r"\b", t):
            return cod
    return t[:2] if re.fullmatch(r"[a-z]{2}\b.*", t) and t[:2] in _ISO.values() else ""


def _estilo_voz(eid):
    try:
        e = next((x for x in (_ENVIA["estilos"].le() or []) if x.get("id") == eid), None)
        op = (e or {}).get("opcoes") or {}
        return {"motor": op.get("motor_voz") or "fish", "voz_dp": op.get("voz_dp") or "", "voz_dp_nome": op.get("voz_dp_nome") or ""}
    except Exception:  # noqa: BLE001
        return {"motor": "fish", "voz_dp": "", "voz_dp_nome": ""}


def _slug(s):
    return re.sub(r"[^a-z0-9]+", "-", str(s).lower()).strip("-")


def _nome_arquivo(s):
    return re.sub(r'[\\/:*?"<>|\n\r]+', " ", s).strip()[:120] or "roteiro"


def _cj(cfg, job):
    """7/dez: o cfg de cada trabalho leva o proprio trabalho: o motor pausa nele e pergunta antes de usar o Claude de reserva."""
    return dict(cfg, _job=job)


def responde_claude(d):
    j = JOBS.get((d or {}).get("id"))
    if not j:
        return {"erro": "esse trabalho não existe mais"}
    if not M.responde_claude(j, (d or {}).get("escolha")):
        return {"erro": "esse trabalho não está esperando resposta"}
    return {"ok": True}


# ── tarefas ──────────────────────────────────────────────────────────────────────────────────────────
def _nova(tipo, titulo, fn, canal_id=None):
    jid = uuid.uuid4().hex[:8]
    job = {"id": jid, "tipo": tipo, "titulo": titulo, "canal": canal_id, "status": "fila", "etapa": "na fila", "etapas": [],
           "log": [], "criado": time.time(), "resultado": None, "erro": None}
    JOBS[jid] = job

    def log(m):
        job["log"].append(f"[{time.strftime('%H:%M:%S')}] {m}")

    def etapa(s):
        job["etapa"] = s
        job["etapas"].append([s, time.time()])
        log("etapa: " + s)

    def corre():
        if job.get("_cancelado"):
            return
        job["status"], job["inicio"] = "rodando", time.time()
        try:
            res = fn(job, log, etapa)
            if job.get("_cancelado"):
                raise M.RoteiroCancelado()
            job["fim"] = time.time()
            if tipo == "roteiro" and res.get("dir"):
                ts = [e[1] for e in job["etapas"]] + [job["fim"]]
                tl = {job["etapas"][i][0]: round(ts[i + 1] - ts[i]) for i in range(len(job["etapas"]))}
                tit = res.get("title") or titulo
                meta = {"title": tit, "adaptado_de": job.get("adaptado_de"), "profile": canal_id, "words": res["words"], "seconds": res["seconds"],
                        "usage": res.get("usage", {}), "timeline": tl, "venda": bool(res.get("venda")), "created": job["fim"], "files": res["files"], "idioma": res.get("idioma"),
                        "lote": job.get("lote"), "ordem": job.get("ordem"), "lote_n": job.get("lote_n"), "dados": res.get("dados")}
                _grava(os.path.join(res["dir"], "meta.json"), meta)
                _copia_txt(canal_id, tit, res["dir"])
                job["resultado"] = res
                if job.get("auto_enviar"):
                    dd = res.get("dados")
                    if dd and dd.get("verificado") is False and M.load_config().get("bloquear_envio"):   # so se voce ligar "bloquear_envio" em dados/roteirista/config.json
                        meta["enviar_apos_verificar"] = True
                        _grava(os.path.join(res["dir"], "meta.json"), meta)
                        log("NÃO enviado ainda: os dados ainda não passaram pela 2ª fonte; envio automático assim que a verificação rodar")
                    else:
                        r = enviar(os.path.basename(res["dir"]), forcar=True)
                        log("enviado para a produção" if r.get("ok") else "não enviou: " + str(r.get("erro")))
            else:
                job["resultado"] = res
            job["status"], job["etapa"] = "pronto", "pronto"
        except M.RoteiroCancelado:
            job["status"], job["erro"] = "erro", "cancelado"
            log("cancelado pelo aluno")
        except Exception as e:  # noqa: BLE001
            job["status"], job["erro"] = "erro", str(e)[:400]
            if getattr(e, "dados", None):
                job["parado"] = e.dados                   # o que ja foi pesquisado: a tela oferece "ajustar e continuar"
            log("ERRO: " + str(e)[:300])
        job["fim"] = time.time()
        _grava_log(job)

    _POOL.submit(corre)
    return job


def _grava_log(job):
    """4/dez: o log de cada tarefa ficava SO na memoria (sumia ao reiniciar e nao dava para auditar). Agora vai para
    dados/roteirista/logs/ e, quando ha pasta do roteiro (pronto ou rascunho parado), tambem para <pasta>/log.txt."""
    try:
        txt = "\n".join(job.get("log") or []) + "\n"
        d = os.path.join(os.path.dirname(M.DIRS["output"]), "logs")
        os.makedirs(d, exist_ok=True)
        nome = time.strftime("%Y%m%d-%H%M%S", time.localtime(job.get("criado") or time.time())) + "-" + str(job.get("id", "")) + ".txt"
        open(os.path.join(d, nome), "w", encoding="utf-8").write(txt)
        pasta = ((job.get("resultado") or {}).get("dir") if isinstance(job.get("resultado"), dict) else None)
        if not pasta:
            m = re.search(r"Rascunho salvo em (\S+)", str(job.get("erro") or ""))
            pasta = os.path.join(M.DIRS["output"], m.group(1)) if m else None
        if pasta and os.path.isdir(pasta):
            open(os.path.join(pasta, "log.txt"), "w", encoding="utf-8").write(txt)
    except Exception:  # noqa: BLE001 - o log nunca derruba a tarefa
        pass


def _copia_txt(canal_id, titulo, pasta):
    try:
        c = canal(canal_id) or {}
        d = ROTEIROS / _nome_arquivo(c.get("name", "canal"))
        d.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(os.path.join(pasta, "roteiro.txt"), d / (_nome_arquivo(titulo) + ".txt"))
    except Exception:  # noqa: BLE001
        pass


def _resumo(j):
    pr = j.get("parado")
    return {k: j.get(k) for k in ("id", "tipo", "titulo", "canal", "status", "etapa", "etapas", "criado", "inicio", "fim", "erro", "resultado", "lote", "ordem", "lote_n")} | \
           {"ultima": (j["log"][-1] if j["log"] else ""), "pede_claude": j.get("pede_claude"),
            "refazer": _refazer_info(j, pr),
            "parado": ({k: pr.get(k) for k in ("tipo", "n_titulo", "achados", "item", "nomes", "fracos")} | {"pode": jid_pode(j)}) if pr else None}


RELANCA = {}                                           # id do trabalho -> argumentos do M.generate (para continuar um roteiro parado)


def _refazer_info(j, pr):
    rl = RELANCA.get(j.get("id"))
    if j.get("status") != "erro" or not rl:
        return None
    return {"titulo": j.get("titulo"), "extra": rl["args"].get("extra", ""), "promessa": (pr or {}).get("tipo") == "promessa",
            "sugerido": (pr or {}).get("titulo_sugerido", "")}


def refazer(d):
    """18/dez: tenta de novo um roteiro que falhou, com titulo/notas ajustados. 'livre' = segue mesmo com o titulo reprovado."""
    jid = d.get("id")
    j, rl = JOBS.get(jid), RELANCA.get(jid)
    if not j or not rl or j.get("status") != "erro":
        return {"erro": "este trabalho não pode ser refeito daqui (o estúdio reiniciou?): gere de novo."}
    titulo = str(d.get("titulo") or "").strip()
    if not titulo:
        return {"erro": "o título está vazio."}
    args = dict(rl["args"], extra=str(d.get("extra") or "").strip(), promessa_livre=bool(d.get("livre")))
    cfg = M.load_config()

    def fn(job, log, etapa):
        return M.generate(dict(args, title=titulo, log=log, stage=etapa), _cj(cfg, job))
    jn = _nova("roteiro", titulo, fn, rl["canal"])
    jn["auto_enviar"] = rl.get("auto", False)
    jn["lote"], jn["ordem"], jn["lote_n"] = j.get("lote"), j.get("ordem"), j.get("lote_n")
    RELANCA[jn["id"]] = dict(rl, args=args, titulo=titulo)
    apaga_job(jid)
    return {"ok": True, "id": jn["id"]}


def jid_pode(j):
    return j.get("id") in RELANCA and bool((j.get("parado") or {}).get("candidatos"))


def continua_parado(d):
    """Botao 'Ajustar e continuar' de um roteiro que PAROU por falta de base: troca o numero do titulo e segue, aproveitando
    a lista e os fatos ja pesquisados (nao refaz a descoberta nem os itens que ja tinham base)."""
    jid = d.get("id")
    j = JOBS.get(jid)
    rl = RELANCA.get(jid)
    dd = (j or {}).get("parado")
    if not j or not rl or not dd:
        return {"erro": "este trabalho não pode continuar daqui (já foi limpo ou reiniciou o estúdio): gere de novo."}
    cands = list(dd.get("candidatos") or [])
    if dd.get("tipo") == "item_fraco":
        cands = [c for c in cands if c.get("nome") not in set(dd.get("fracos") or [])]
    try:
        n = int(d.get("n") or len(cands))
    except (TypeError, ValueError):
        n = len(cands)
    if n < 2 or n > len(cands):
        return {"erro": f"o número precisa estar entre 2 e {len(cands)} (o que a pesquisa conseguiu verificar)."}
    itens = cands[:n]
    antigo = int(dd.get("n_titulo") or 0)
    titulo = j.get("titulo") or rl["titulo"]
    novo_t, k = re.subn(r"(?<![\w.,/-])" + str(antigo) + r"(?![\w.,/-]?\d)", str(n), titulo, count=1) if antigo else (titulo, 0)
    if not k:
        return {"erro": f"não achei o número {antigo} no título para trocar por {n}: edite o título e gere de novo."}
    args = dict(rl["args"], itens_prontos={"itens": itens, "info": {"n": n, "tipo": dd.get("item") or "item", "criterio": dd.get("criterio") or ""}},
                fatos_prontos=dd.get("fatos_por_item") or {})
    cfg = M.load_config()
    c = canal(rl["canal"]) or {}

    def fn(job, log, etapa, novo_t=novo_t, args=args):
        return M.generate(dict(args, title=novo_t, log=log, stage=etapa), _cj(cfg, job))
    jn = _nova("roteiro", novo_t, fn, rl["canal"])
    jn["auto_enviar"] = rl.get("auto", False)
    jn["lote"], jn["ordem"], jn["lote_n"] = j.get("lote"), j.get("ordem"), j.get("lote_n")
    RELANCA[jn["id"]] = {"args": rl["args"], "titulo": novo_t, "canal": rl["canal"], "auto": rl.get("auto", False)}
    apaga_job(jid)
    return {"ok": True, "id": jn["id"], "titulo": novo_t}


def apaga_job(jid):
    """Remove um job da lista (útil para jobs travados/erro que o usuário quer limpar da tela)."""
    with _L:
        if jid in JOBS:
            JOBS[jid]["_apagado"] = True             # 7/dez: se estava pausado esperando a escolha do Claude, a espera acaba
            if JOBS[jid]["status"] in ("fila", "rodando"):      # 18/dez: Cancelar para de verdade
                JOBS[jid]["_cancelado"] = True
                for p in list(JOBS[jid].get("_procs") or ()):
                    M.encerra_cli(p)
            del JOBS[jid]
            M.acorda_perguntas()
            return {"ok": True}
        return {"erro": "job não encontrado"}


def retry_job(jid):
    """Re-tenta um job que falhou (roteiro ou canal). Recria o job com os mesmos parâmetros."""
    with _L:
        job = JOBS.get(jid)
        if not job:
            return {"erro": "job não encontrado"}
        if job["status"] not in ("erro", "pronto"):
            return {"erro": "só pode re-tentar jobs com erro ou prontos"}
        # Pega a função original e reexecuta
        tipo = job["tipo"]
        canal_id = job.get("canal")
        titulo = job["titulo"]
        # Remove o job antigo
        del JOBS[jid]
    # Re-dispara baseado no tipo
    if tipo == "roteiro":
        # Precisa refazer a chamada de gerar - mas não temos os params originais salvos
        # Por enquanto só avisa
        return {"erro": "re-tentar roteiro: use o botão Gerar novamente na tela (os parâmetros não são salvos no job)"}
    elif tipo == "canal":
        _dispara(canal_id, M.load_config(), "Re-tentando canal: " + (canal(canal_id) or {}).get("name", ""))
        return {"ok": True, "msg": "Canal re-disparado"}
    return {"erro": "tipo de job não suportado para retry"}


# ── referencias guardadas na hora ────────────────────────────────────────────────────────────────────
def _id_ref(nome):
    base = _slug(nome) or "ref"
    rid, n = base, 2
    while (REFT / (rid + ".json")).exists() or os.path.exists(os.path.join(M.DIRS["blueprints"], rid + ".json")):
        rid, n = f"{base}-{n}", n + 1
    return rid


def _ref_salva(cid, nome, texto):
    rid = _id_ref(nome)
    _grava(REFT / (rid + ".json"), {"id": rid, "canal": cid, "nome": nome, "texto": texto, "criado": time.time(), "tentativas": 0, "proxima": 0})
    return rid


def _ref_le(rid):
    return _le(REFT / (os.path.basename(str(rid)) + ".json"))


def _ref_apaga(rid):
    f = REFT / (os.path.basename(str(rid)) + ".json")
    if f.exists():
        f.unlink()


def _muda(cid, fn):
    with _CL:
        c = canal(cid)
        if c is None:
            return None
        fn(c)
        _salva_canal(c)
        return c


def _alvo(cfg):
    spec = cfg["roles"]["blueprint"]
    return spec, M.prov_de(spec), M.RANK.get(M.prov_de(spec), 1)


def _cadeia_livre(cfg):
    spec = cfg["roles"]["blueprint"]
    return any(not M.esta_fora(M.prov_de(s)) for s in [spec] + M.ORDEM_RESERVA)


def _bps_do_canal(c):
    return [b for b in _lista("blueprints") if b["id"] in c.get("blueprints", [])]


def _pendentes(c):
    return [r for r in (_ref_le(x) for x in c.get("refs_pendentes", [])) if r]


def _precisa(c, cfg):
    """Ha algo para (re)fazer agora? Pendencias usam qualquer IA livre; melhorias so a IA principal, quando ela voltar."""
    _, ap, ar = _alvo(cfg)
    livre_alvo = not M.esta_fora(ap)
    if (c.get("refs_pendentes") or c.get("guia_pendente") or c.get("mestre_sujo")) and _cadeia_livre(cfg):
        if any(r.get("proxima", 0) <= time.time() for r in _pendentes(c)) or c.get("guia_pendente") or c.get("mestre_sujo"):
            return True
    if livre_alvo and c.get("up_proxima", 0) <= time.time():
        bps = _bps_do_canal(c)
        if any(b.get("motor_rank", 3) < ar and _ref_le(b["id"]) for b in bps):
            return True
        if bps and (c.get("master_blueprint") or {}).get("motor_rank", 3) < ar and all(b.get("motor_rank", 3) >= ar for b in bps):
            return True
        if c.get("culture_guide") and not c.get("guia_editado") and c.get("guia_rank", 3) < ar:
            return True
    return False


def _processa(cid, cfg, log, etapa):
    """Faz tudo o que falta de um canal: referencias pendentes, melhoria do que foi feito por IA reserva, estrutura mestre e guia cultural."""
    alvo, ap, ar = _alvo(cfg)
    c = canal(cid)
    if not c:
        return
    erro_limite = ""
    # 1) referencias que ainda nao foram analisadas (a cadeia de IAs assume se a principal estiver sem limite)
    pend = [r for r in _pendentes(c) if r.get("proxima", 0) <= time.time()]
    if pend:
        etapa(f"analisando {len(pend)} referência(s)")

        def uma(r):
            return M.analyze_reference(r["nome"], r["texto"], "", cfg, log, ref_id=r["id"])
        with ThreadPoolExecutor(max_workers=min(4, len(pend))) as ex:
            futs = {ex.submit(uma, r): r for r in pend}
            for f in futs:
                r = futs[f]
                try:
                    bp = f.result()

                    def ok(c_, bid=bp["id"], rid=r["id"]):
                        if bid not in c_.setdefault("blueprints", []):
                            c_["blueprints"].append(bid)
                        c_["refs_pendentes"] = [x for x in c_.get("refs_pendentes", []) if x != rid]
                        c_["mestre_sujo"] = True
                    _muda(cid, ok)
                    log(f"referência '{r['nome']}' analisada ({M.NOME_IA.get(bp.get('motor'), bp.get('motor'))})")
                except Exception as ex_:  # noqa: BLE001
                    msg = str(ex_)
                    limite = bool(M.LIMITE_RX.search(msg)) or "sem limite" in msg
                    erro_limite = msg if limite else erro_limite
                    if not limite:
                        r["tentativas"] = r.get("tentativas", 0) + 1
                        r["proxima"] = time.time() + min(300 * 2 ** r["tentativas"], 21600)
                    r["erro"] = msg[:200]
                    _grava(REFT / (r["id"] + ".json"), r)
                    log(f"referência '{r['nome']}' ficou guardada para tentar de novo: {msg[:120]}")
    # 2) melhorar o que uma IA reserva fez, assim que a principal voltar
    c = canal(cid)
    if not M.esta_fora(ap) and c.get("up_proxima", 0) <= time.time():
        for b in _bps_do_canal(c):
            raw = _ref_le(b["id"])
            if b.get("motor_rank", 3) < ar and raw:
                etapa("refazendo uma referência com a IA principal")
                try:
                    M.analyze_reference(b["name"], raw["texto"], "", cfg, log, ref_id=b["id"], only=alvo)
                    _muda(cid, lambda c_: c_.__setitem__("mestre_sujo", True))
                    log(f"referência '{b['name']}' refeita pelo {M.NOME_IA.get(ap, ap)}")
                except Exception as ex_:  # noqa: BLE001
                    _muda(cid, lambda c_: c_.__setitem__("up_proxima", time.time() + 1800))
                    log("não deu para refazer agora: " + str(ex_)[:120])
                    break
    # 3) estrutura mestre
    c = canal(cid)
    bps = _bps_do_canal(c)
    try:
        if not bps:
            _muda(cid, lambda c_: (c_.pop("master_blueprint", None), c_.__setitem__("mestre_sujo", False)))
        elif c.get("mestre_sujo") or not c.get("master_blueprint"):
            etapa("consolidando a estrutura mestre")
            m = M.consolidate(bps, cfg, log)
            _muda(cid, lambda c_: (c_.__setitem__("master_blueprint", m), c_.__setitem__("source_language", m.get("language", "")), c_.__setitem__("mestre_sujo", False)))
        elif c["master_blueprint"].get("motor_rank", 3) < ar and all(b.get("motor_rank", 3) >= ar for b in bps) and not M.esta_fora(ap):
            etapa("refazendo a estrutura mestre com a IA principal")
            m = M.consolidate(bps, cfg, log, only=alvo)
            _muda(cid, lambda c_: c_.__setitem__("master_blueprint", m))
    except Exception as ex_:  # noqa: BLE001
        erro_limite = erro_limite or str(ex_)
        log("estrutura mestre fica para depois: " + str(ex_)[:120])
    # 4) guia cultural
    c = canal(cid)
    try:
        if c.get("guia_pendente") or not c.get("culture_guide"):
            etapa("montando o guia cultural do idioma e do público")
            used = []
            g = M.build_culture_guide(c["language"], c.get("audience", ""), cfg, log, used=used)
            rk = M.RANK.get(used[-1] if used else "", 1)
            _muda(cid, lambda c_: c_.update({"culture_guide": g, "guia_rank": rk, "guia_pendente": False, "guia_editado": False}))
        elif not c.get("guia_editado") and c.get("guia_rank", 3) < ar and not M.esta_fora(ap) and c.get("up_proxima", 0) <= time.time():
            etapa("refazendo o guia cultural com a IA principal")
            g = M.build_culture_guide(c["language"], c.get("audience", ""), cfg, log, only=alvo)
            _muda(cid, lambda c_: c_.update({"culture_guide": g, "guia_rank": ar}))
    except Exception as ex_:  # noqa: BLE001
        erro_limite = erro_limite or str(ex_)
        log("guia cultural fica para depois: " + str(ex_)[:120])
    # 5) o que sobrou pendente
    def fecha(c_):
        falta = c_.get("refs_pendentes") or c_.get("guia_pendente") or c_.get("mestre_sujo") or not c_.get("culture_guide")
        if falta:
            fora = M.fora_agora()
            volta = min([f["ate"] for f in fora.values()] or [0])
            c_["aguardando"] = {"msg": (erro_limite or "aguardando uma IA ficar disponível")[:200], "volta": volta}
        else:
            c_.pop("aguardando", None)
    _muda(cid, fecha)


def _rodando_canal(cid):
    return any(j["canal"] == cid and j["tipo"] == "canal" and j["status"] in ("fila", "rodando") for j in JOBS.values())


def _dispara(cid, cfg=None, titulo="Analisando as referências do canal"):
    if _rodando_canal(cid):
        return None
    cfg = cfg or M.load_config()

    def fn(job, log, etapa):
        _processa(cid, _cj(cfg, job), log, etapa)
        return {"dir": "", "files": [], "words": 0, "seconds": int(time.time() - job["inicio"])}
    return _nova("canal", titulo, fn, cid)


_REVERIF = {}                                          # dir -> proxima tentativa (evita insistir)


def reverifica_pendentes(cfg):
    """Roteiro com dados NAO verificados por 2a fonte: quando a IA verificadora volta, confere e corrige sozinho (e envia, se estava esperando)."""
    for f in glob.glob(os.path.join(M.DIRS["output"], "*", "meta.json")):
        m = _le(f)
        if not isinstance(m, dict) or not isinstance(m.get("dados"), dict) or m["dados"].get("verificado") is not False:
            continue
        pasta = os.path.dirname(f)
        nome = os.path.basename(pasta)
        if time.time() < _REVERIF.get(nome, 0) or not os.path.exists(os.path.join(pasta, "pesquisa.md")):
            continue
        prim = M.prov_de(cfg["roles"].get("research", "agy-cli:flash"))
        outro = "agy-cli" if prim != "agy-cli" else "codex-cli"
        if M.esta_fora(outro):
            continue
        _REVERIF[nome] = time.time() + 900
        try:
            r = M.ajusta_pronto(pasta, cfg, lambda x: None)
        except Exception:  # noqa: BLE001
            continue
        m["dados"].update({"confirmados": r["confirmados"], "contraditos": r["contraditos"], "sem_verificar": r["sem_verificar"],
                           "frases_suspeitas": m["dados"].get("frases_suspeitas", 0) + r["suspeitas"],
                           "frases_corrigidas": m["dados"].get("frases_corrigidas", 0) + r["corrigidas"], "verificado": bool(r["verificado"])})
        try:
            m["words"] = len(open(os.path.join(pasta, "roteiro.txt"), encoding="utf-8").read().split())
        except OSError:
            pass
        if m["dados"]["verificado"] and m.pop("enviar_apos_verificar", False):
            _grava(f, m)
            enviar(nome, forcar=True)
        else:
            _grava(f, m)


def conferir_agora(dirn):
    """Botao «Conferir dados» de um roteiro pronto: verificacao independente + auditoria + correcao, sem gerar de novo (gasta IA, so quando voce pede)."""
    pasta = _pasta(dirn)
    if not pasta or not (pasta / "meta.json").exists() or not (pasta / "pesquisa.md").exists():
        return {"erro": "esse roteiro não tem a pesquisa salva: não dá para conferir os dados dele."}
    cfg = M.load_config()

    def fn(job, log, etapa):
        etapa("conferência de dados")
        r = M.ajusta_pronto(str(pasta), _cj(cfg, job), log)
        m = _le(str(pasta / "meta.json"), {})
        d = m.get("dados") or {}
        d.update({"fatos": r.get("fatos", d.get("fatos", 0)), "confirmados": r["confirmados"], "contraditos": r["contraditos"],
                  "sem_verificar": r["sem_verificar"], "frases_suspeitas": d.get("frases_suspeitas", 0) + r["suspeitas"],
                  "frases_corrigidas": d.get("frases_corrigidas", 0) + r["corrigidas"], "verificado": bool(r["verificado"])})
        m["dados"] = d
        try:
            m["words"] = len((pasta / "roteiro.txt").read_text(encoding="utf-8").split())
        except OSError:
            pass
        _grava(str(pasta / "meta.json"), m)
        if (m.get("producao") or {}).get("ok"):          # ja foi enviado: o video usa a COPIA que foi para a producao
            novo = (pasta / "roteiro.txt").read_text(encoding="utf-8")
            n_fila = (_ENVIA.get("atualiza") or (lambda *a: 0))(dirn, novo)
            if n_fila:
                log("✓ o vídeo ainda estava na fila: o texto corrigido já foi para lá.")
            else:
                log("⚠ este roteiro JÁ foi para a produção e o vídeo já começou: ele usa a versão ANTIGA. Para valer, pare esse vídeo e envie de novo (↻).")
        else:
            log("✓ conferido antes da produção: ao enviar, vai o texto corrigido.")
        return {"ok": True, "resumo": r}
    j = _nova("ajuste", "Conferir dados: " + (_le(str(pasta / "meta.json"), {}).get("title") or dirn), fn, None)
    return {"ok": True, "id": j["id"]}


def retitular(dirn, novo):
    """Troca o titulo de um roteiro pronto e ADAPTA o texto a ele (uma chamada, correcoes pontuais), sem gerar de novo."""
    p = _pasta(dirn)
    if not p or not (p / "meta.json").exists() or not (p / "roteiro.txt").exists():
        return {"erro": "roteiro não encontrado"}
    novo = (novo or "").strip()
    if not novo:
        return {"erro": "título vazio"}
    cfg = M.load_config()

    def fn(job, log, etapa):
        etapa("ajustando o roteiro ao novo título")
        r = M.retitula(str(p), novo, _cj(cfg, job), log)
        editar_titulo(dirn, novo)                                  # meta.json (+ nome do projeto, se ja foi para a producao)
        m = _le(str(p / "meta.json"), {})
        m["words"] = len((p / "roteiro.txt").read_text(encoding="utf-8").split())
        _grava(str(p / "meta.json"), m)
        if (m.get("producao") or {}).get("ok"):
            n_fila = (_ENVIA.get("atualiza") or (lambda *a: 0))(dirn, (p / "roteiro.txt").read_text(encoding="utf-8"))
            log("✓ o vídeo ainda estava na fila: o texto novo já foi para lá." if n_fila else
                "⚠ este roteiro JÁ foi para a produção e o vídeo já começou: ele usa a versão ANTIGA. Para valer, pare esse vídeo e envie de novo (↻).")
        else:
            log("✓ título e roteiro ajustados: ao enviar, vai o texto novo.")
        return {"ok": True, "resumo": r}
    j = _nova("ajuste", "Novo título: " + novo, fn, None)
    return {"ok": True, "id": j["id"]}


def _vigia():
    """A cada 2 min: se uma IA que estava sem limite voltou, refaz o que ficou pendente ou foi feito por uma IA reserva."""
    time.sleep(20)
    while True:
        try:
            cfg = M.load_config()
            for c in _lista("profiles"):
                if not c.get("standby") and _precisa(c, cfg) and not _rodando_canal(c["id"]):   # stand-by: nao gasta IA
                    _dispara(c["id"], cfg, "Retomando o canal: " + c.get("name", ""))
            if cfg.get("reverificar_depois"):                 # padrao DESLIGADO (gasta IA): so com "reverificar_depois": true em config.json
                reverifica_pendentes(cfg)
        except Exception:  # noqa: BLE001
            pass
        time.sleep(120)


# ── canais ───────────────────────────────────────────────────────────────────────────────────────────
VENDA_CAMPOS = ("produto", "descricao", "promessa", "publico", "acesso", "preco", "bonus", "prova", "tom", "onde", "n_ctas", "ativa")
QR_CAMPOS = ("ativo", "handle", "posicao", "tamanho", "texto_personalizado", "modo", "cta_agressiva", "cta_valor", "cta_destaque", "cta_maxima")


def salva_canal(d):
    nome = (d.get("nome") or "").strip()
    if not nome or not (d.get("idioma") or "").strip():
        return {"erro": "preencha o nome e o idioma."}
    with _CL:
        c = canal(d.get("id")) if d.get("id") else None
        if not c:
            base, n = _slug(nome) or "canal", 2
            cid = base
            while os.path.exists(os.path.join(M.DIRS["profiles"], cid + ".json")):
                cid, n = f"{base}-{n}", n + 1
            c = {"id": cid, "blueprints": [], "refs_pendentes": []}
        if c.get("language") != d["idioma"].strip() or c.get("audience") != d.get("publico", "") or not c.get("culture_guide"):
            c["guia_pendente"] = True
            c["culture_guide"] = c.get("culture_guide") if (c.get("culture_guide") and c.get("language") == d["idioma"].strip()) else ""
            c["guia_editado"] = False
        c.update({"name": nome, "language": d["idioma"].strip(), "audience": d.get("publico", ""),
                  "target_words": int(d.get("palavras") or c.get("target_words") or 6000),
                  "chapter_words": int(c.get("chapter_words") or 1400)})
        for k_in, k_out in (("observacoes", "instructions"), ("proibidos", "banned"), ("cta", "cta"), ("estilo", "estilo")):
            if k_in in d:
                c[k_out] = d[k_in]
        # voz do DarkPlanner por canal (override do estilo) — filtrada pelo idioma do canal
        if "voz_dp" in d:
            c["voz_dp"] = str(d.get("voz_dp") or "")
        if "voz_dp_nome" in d:
            c["voz_dp_nome"] = str(d.get("voz_dp_nome") or "")
        # se mudou o idioma, limpa a voz antiga (não serve pro novo idioma)
        if c.get("language") != d["idioma"].strip():
            c.pop("voz_dp", None)
            c.pop("voz_dp_nome", None)
        if "auto_producao" in d:
            c["auto_producao"] = bool(d["auto_producao"])
        if "guia" in d:
            c["culture_guide"], c["guia_editado"], c["guia_pendente"] = d["guia"], True, False
        if isinstance(d.get("venda"), dict):
            c["venda"] = {k: str(d["venda"].get(k, "")).strip() for k in VENDA_CAMPOS}
        if isinstance(d.get("qr_code"), dict):
            c["qr_code"] = {k: str(d["qr_code"].get(k, "")).strip() for k in QR_CAMPOS}
            try:                                                 # 21/dez: URL do canal, @nome ou codigo UC...: guarda no formato certo
                import qr_canal
                c["qr_code"]["handle"] = qr_canal.normaliza(c["qr_code"].get("handle", ""))
            except Exception:                                    # noqa: BLE001
                pass
            # Garante valores padrão
            c["qr_code"].setdefault("ativo", "false")
            c["qr_code"].setdefault("posicao", "canto_dir_inf")
            c["qr_code"].setdefault("tamanho", "120")
            c["qr_code"].setdefault("modo", "sempre")
            c["qr_code"].setdefault("cta_agressiva", "false")
            c["qr_code"].setdefault("cta_valor", "")
            c["qr_code"].setdefault("cta_destaque", "false")
        # as referencias sao guardadas AGORA, em disco: se a IA falhar elas continuam na lista, pendentes
        for r in d.get("referencias", []):
            if (r.get("texto") or "").strip():
                c.setdefault("refs_pendentes", []).append(_ref_salva(c["id"], r.get("nome") or f"{nome} - ref", r["texto"]))
        _salva_canal(c)
    if c.get("refs_pendentes") or c.get("guia_pendente"):
        _dispara(c["id"], M.load_config(), "Preparando canal: " + nome)
    return {"ok": True, "id": c["id"]}


def apaga_canal(cid):
    c = canal(cid)
    if c:
        for b in c.get("blueprints", []) + c.get("refs_pendentes", []):
            f = os.path.join(M.DIRS["blueprints"], os.path.basename(b) + ".json")
            if os.path.exists(f):
                os.remove(f)
            _ref_apaga(b)
        os.remove(os.path.join(M.DIRS["profiles"], c["id"] + ".json"))
    return {"ok": True}


def remove_ref(cid, bid):
    if not canal(cid):
        return {"erro": "canal não encontrado"}

    def tira(c):
        c["blueprints"] = [x for x in c.get("blueprints", []) if x != bid]
        c["refs_pendentes"] = [x for x in c.get("refs_pendentes", []) if x != bid]
        c["mestre_sujo"] = True
    _muda(cid, tira)
    f = os.path.join(M.DIRS["blueprints"], os.path.basename(bid) + ".json")
    if os.path.exists(f):
        os.remove(f)
    _ref_apaga(bid)
    _dispara(cid, M.load_config(), "Atualizando a estrutura do canal")
    return {"ok": True}


def refaz_guia(cid):
    if not canal(cid):
        return {"erro": "canal não encontrado"}
    _muda(cid, lambda c: c.update({"guia_pendente": True, "guia_editado": False}))
    _dispara(cid, M.load_config(), "Refazendo o guia cultural")
    return {"ok": True}


def tentar_agora(cid):
    """Botao 'tentar agora': esquece os castigos e tenta de novo na hora."""
    if not canal(cid):
        return {"erro": "canal não encontrado"}
    M.limpa_fora()
    for r in _pendentes(canal(cid)):
        r["proxima"] = 0
        _grava(REFT / (r["id"] + ".json"), r)
    _muda(cid, lambda c: c.update({"up_proxima": 0}))
    _dispara(cid, M.load_config(), "Tentando de novo: " + canal(cid).get("name", ""))
    return {"ok": True}


# ── gerar e enviar ───────────────────────────────────────────────────────────────────────────────────
def _numera_ref(rid, e):
    f = REFT / (os.path.basename(str(rid)) + ".json")
    t = _le(f, {}) or {}
    if t and t.get("e") != e:
        t["e"] = e
        _grava(f, t)


def edita_ref(d):
    """Referencias: trocar o nome e/ou a posicao (E1, E2...) de uma referencia do canal."""
    c = canal(d.get("canal"))
    bid = os.path.basename(str(d.get("id") or ""))
    if not c or bid not in c.get("blueprints", []):
        return {"erro": "referência não encontrada"}
    nome = str(d.get("nome") or "").strip()[:200]
    with _CL:
        if nome:
            for f in (Path(M.DIRS["blueprints"]) / (bid + ".json"), REFT / (bid + ".json")):
                j = _le(f, {}) or {}
                if j:
                    j["name" if "name" in j else "nome"] = nome
                    _grava(f, j)
        if d.get("pos"):
            ids = [r["id"] for r in _referencias_com_texto(c)]
            if bid in ids:
                ids.remove(bid)
                ids.insert(max(0, int(d["pos"]) - 1), bid)
                for n, rid in enumerate(ids, 1):
                    _numera_ref(rid, n)
    return {"ok": True}


def _referencias_com_texto(c):
    """Referencias do canal com o texto salvo, numeradas em sequencia E1, E2... na ordem escolhida pelo dono."""
    ids = c.get("blueprints", [])
    nomes = {r["id"]: r.get("name") or r["id"] for r in _lista("blueprints") if r["id"] in ids}
    textos = {i: _le(REFT / (i + ".json"), {}) or {} for i in ids if i in nomes}
    maior = max([t.get("e", 0) for t in textos.values()], default=0)
    out = []
    for rid in ids:                               # ordem em que as referencias entraram no canal
        t = textos.get(rid) or {}
        if not t.get("texto"):
            continue
        if not t.get("e"):
            maior += 1
            t["e"] = maior
            (REFT / (rid + ".json")).write_text(json.dumps(t, ensure_ascii=False, indent=2), encoding="utf-8")
        out.append({"id": rid, "e": t["e"], "nome": nomes[rid], "palavras": len(t["texto"].split())})
    out.sort(key=lambda r: r["e"])
    for n, r in enumerate(out, 1):                # sem buracos: apagou uma, as de depois descem um
        if r["e"] != n:
            r["e"] = n
            _numera_ref(r["id"], n)
    return out


def gerar(d):
    c = canal(d.get("canal"))
    if not c:
        return {"erro": "canal não encontrado"}
    cfg = M.load_config()
    bps = [c["master_blueprint"]] if c.get("master_blueprint") else [b for b in _lista("blueprints") if b["id"] in c.get("blueprints", [])]
    auto = bool(d.get("enviar"))
    venda = None
    # 22/dez: padrao e NAO vender; vende se o canal esta com a venda LIGADA (Ajustes › Vendas) ou o lote foi marcado
    if d.get("vender", (c.get("venda") or {}).get("ativa") == "1"):
        if not M.venda_ok(c.get("venda")):
            return {"erro": "preencha a oferta do canal (Ajustes › Vendas): produto, o que é e o que promete, e como acessar."}
        venda = c["venda"]
    ids = []
    titulos = [t.strip() for t in d.get("titulos", []) if t.strip()]
    fid = bool(d.get("fidelidade"))
    base_texto = ""
    if fid:                                    # a referencia-base e um roteiro que ja esta anexado ao canal (texto guardado)
        rid = d.get("base") or ""
        ok_ids = [r["id"] for r in _referencias_com_texto(c)]
        if rid not in ok_ids:
            rid = ok_ids[0] if len(ok_ids) == 1 else ""
        if not rid:
            return {"erro": "escolha a referência-base da fidelidade (o canal precisa ter pelo menos uma referência com o texto salvo)."}
        base_texto = (_le(REFT / (rid + ".json"), {}) or {}).get("texto", "")
    lote = time.time()
    # NOVO: Extrair config CTA do canal
    qr = c.get("qr_code") or {}
    cta_config = {
        "cta_agressiva": qr.get("cta_agressiva", "false") == "true",
        "cta_maxima": qr.get("cta_maxima", "false") == "true",
        "cta_destaque": qr.get("cta_destaque", "false") == "true",
        "qr_ativo": str(qr.get("ativo", "false")).lower() == "true",
    }
    lista_txt = (d.get("lista") or "").strip()
    if lista_txt and len(titulos) > 1:
        return {"erro": "a «Lista obrigatória» vale para um título por vez: deixe só um título neste lote."}
    proximos = (d.get("proximos") or "").split("\n")     # uma linha por titulo, na mesma ordem; vazia = sem proximo video
    for ordem, titulo in enumerate(titulos, 1):
        args_g = {"proximo": proximos[ordem - 1].strip() if ordem <= len(proximos) else "", "lista": lista_txt, "fidelidade": fid, "nivel_fidelidade": d.get("nivel") or "media", "base_texto": base_texto, "profile": c, "blueprints": bps, "words": d.get("palavras"),
                  "qa": d.get("qa", True), "research": d.get("pesquisa", True), "extra": d.get("extra", ""), "venda": venda, "cta_config": cta_config}

        def fn(job, log, etapa, titulo=titulo, args_g=args_g):
            return M.generate(dict(args_g, title=titulo, log=log, stage=etapa), _cj(cfg, job))
        j = _nova("roteiro", titulo, fn, c["id"])
        j["auto_enviar"] = auto
        j["lote"], j["ordem"], j["lote_n"] = lote, ordem, len(titulos)
        RELANCA[j["id"]] = {"args": args_g, "titulo": titulo, "canal": c["id"], "auto": auto}
        ids.append(j["id"])
    return {"ok": True, "ids": ids}


def adaptar(d):
    """Pega um roteiro pronto e adapta (cultura + idioma) para UM OU VARIOS idiomas/publicos de uma vez (cada um vira um roteiro-filho).
    Barato: 1 chamada esperta curta por idioma, o DeepSeek escreve e a curadoria devolve so correcoes pontuais."""
    src = _pasta(d.get("dir"))
    if not src or not (src / "roteiro.txt").exists():
        return {"erro": "roteiro de origem não encontrado"}
    meta = _le(src / "meta.json", {})
    destinos = d.get("destinos")
    if not destinos:                                   # formato antigo: um destino so
        destinos = [{"canal": d.get("canal"), "idioma": d.get("idioma"), "publico": d.get("publico")}]
    origem_c = canal(meta.get("profile")) or {}
    cfg = M.load_config()
    texto = (src / "roteiro.txt").read_text(encoding="utf-8")
    desc = (src / "descricao.md").read_text(encoding="utf-8") if (src / "descricao.md").exists() else ""
    titulo0 = meta.get("title") or "roteiro"
    ids, lote = [], time.time()
    alvos = []
    for t in destinos:
        dest = canal(t.get("canal")) if t.get("canal") else None
        idioma = (t.get("idioma") or "").strip()
        if dest:
            alvos.append((dest, dest.get("id"), dest))
        elif idioma:
            alvos.append(({"name": "", "language": idioma, "audience": (t.get("publico") or "").strip() or f"público nativo de {idioma}"}, meta.get("profile"), None))
        else:
            continue
    if not alvos:
        return {"erro": "escolha pelo menos um canal de destino ou escreva um idioma."}
    for ordem, (p, cid, dest) in enumerate(alvos, 1):
        # NOVO: CTA config para adaptação (usa config do canal destino)
        dest_c = canal(cid) or {}
        qr = dest_c.get("qr_code") or {}
        cta_config = {
            "cta_agressiva": qr.get("cta_agressiva", "false") == "true",
            "cta_destaque": qr.get("cta_destaque", "false") == "true",
            "qr_ativo": str(qr.get("ativo", "false")).lower() == "true",
        }
        def fn(job, log, etapa, p=p, cta_config=cta_config):
            return M.adapta({"profile": p, "src_text": texto, "src_title": titulo0, "src_lang": origem_c.get("language", ""), "src_desc": desc,
                             "log": log, "stage": etapa, "cta_config": cta_config}, _cj(cfg, job))
        j = _nova("roteiro", f"→ {p.get('language', '')}: {titulo0}", fn, cid)
        j["adaptado_de"] = os.path.basename(str(d.get("dir")))
        j["auto_enviar"] = False
        j["lote"], j["ordem"], j["lote_n"] = lote, ordem, len(alvos)
        ids.append(j["id"])
    return {"ok": True, "ids": ids}


def _pasta(dirn):
    p = Path(M.DIRS["output"]) / os.path.basename(str(dirn or ""))
    return p if p.is_dir() else None


def enviar(dirn, forcar=False, voz=None):
    """Manda o roteiro pronto para a fila de producao do estudio: o titulo vira o nome do video e o canal traz o estilo."""
    p = _pasta(dirn)
    if not p or not (p / "meta.json").exists():
        return {"erro": "roteiro não encontrado"}
    meta = _le(p / "meta.json", {})
    if meta.get("producao", {}).get("ok") and not forcar:
        return {"erro": "este roteiro já foi enviado para a produção.", "ja": True}
    c = canal(meta.get("profile")) or {}
    estilo = c.get("estilo") or ""
    if not estilo:
        return {"erro": "este canal ainda não tem estilo de edição: escolha um em Roteiros › Ajustes do canal."}
    fila = _ENVIA["fila"]
    if not fila:
        return {"erro": "o estúdio ainda não ligou a fila de produção."}
    texto = (p / "roteiro.txt").read_text(encoding="utf-8")
    item = {"nome": meta.get("title") or "roteiro", "roteiro": texto, "estilo": estilo, "roteiro_dir": p.name}
    if meta.get("adaptado_de"):
        item["herda_roteiro"] = meta["adaptado_de"]               # filho: herda do pai o que da (imagens de IA, assuntos, filmagens em cache)
    # prioridade: voz do popup > voz do canal > voz do estilo
    voz_usar = voz or ({"voz_dp": c.get("voz_dp"), "voz_dp_nome": c.get("voz_dp_nome")} if c.get("voz_dp") else None)
    if voz_usar and voz_usar.get("voz_dp"):
        item["opcoes"] = {"motor_voz": "darkplanner", "voz_dp": str(voz_usar["voz_dp"]), "voz_dp_nome": str(voz_usar.get("voz_dp_nome") or "")}
    # QR Code do canal (se ativo)
    if c.get("qr_code") and c["qr_code"].get("ativo") == "true":
        item["qr_code"] = c["qr_code"]
    r = fila(item)
    ok = bool(r.get("ok"))
    meta["producao"] = {"ok": ok, "quando": time.time(), "estilo": estilo, "erro": "" if ok else str(r.get("erro") or ""), "voz": (voz_usar or {}).get("voz_dp_nome", ""), "roteiro_dir": p.name}
    _grava(p / "meta.json", meta)
    return {"ok": True} if ok else {"erro": r.get("erro") or "a produção recusou o roteiro."}


def videos_dos_roteiros(dirs):
    """Videos ligados a estes roteiros, para a tela perguntar se apaga junto."""
    ver = _ENVIA.get("videos")
    out = []
    for dirn in dirs or []:
        p = _pasta(dirn)
        if ver and p and (p / "meta.json").exists():
            out += ver(p.name)
    return {"ok": True, "videos": out}


def apaga_roteiro(dirn, com_video=False):
    p = _pasta(dirn)
    if p and (p / "meta.json").exists():
        if com_video:
            ids = [v["id"] for v in videos_dos_roteiros([dirn])["videos"]]
            if ids:
                r = _ENVIA["excluir"](ids, com_output=True)
                if not r.get("ok"):                              # o roteiro fica: sem ele o video perderia a ligacao
                    return {"erro": "não consegui apagar o vídeo: " + str(r.get("erro") or "")}
        shutil.rmtree(p)
    return {"ok": True}


def standby_canal(cid, sim):
    """Canal encostado: sai da lista principal, nada e apagado."""
    with _CL:
        c = canal(cid)
        if not c:
            return {"erro": "canal não encontrado"}
        c["standby"] = bool(sim)
        _salva_canal(c)
    return {"ok": True}


def editar_titulo(dirn, novo):
    p = _pasta(dirn)
    if not p or not (p / "meta.json").exists():
        return {"erro": "roteiro não encontrado"}
    if not (novo or "").strip():
        return {"erro": "título vazio"}
    meta = _le(p / "meta.json", {})
    meta["title"] = novo.strip()
    _grava(p / "meta.json", meta)
    # se já foi enviado para produção, atualiza também o projeto em projetos/<slug>/pedido.json
    prod = meta.get("producao") or {}
    if prod.get("ok"):
        slug = meta.get("roteiro_dir")
        # se não tem roteiro_dir (roteiros antigos), tenta achar pelo slug gerado do título antigo
        if not slug:
            # o slug do projeto é gerado do título no momento do envio
            # busca em projetos/ o que tem pedido.json com nome igual ao título antigo
            for pe_path in base.PROJETOS.glob("*/pedido.json"):
                pe = _le(pe_path, {})
                if pe.get("nome") == meta.get("title") or pe.get("roteiro_dir") == dirn:
                    slug = pe_path.parent.name
                    break
        if slug:
            pe_path = base.PROJETOS / slug / "pedido.json"
            if pe_path.exists():
                pe = _le(pe_path, {})
                pe["nome"] = novo.strip()
                _grava(pe_path, pe)
    return {"ok": True, "title": meta["title"]}


# ── estado e conexoes ────────────────────────────────────────────────────────────────────────────────
def _hist_com_idioma(canais):
    por = {c["id"]: c for c in canais}
    h = historico()
    for m in h:
        lang = m.get("idioma") or ""
        if not lang and m.get("adaptado_de"):                    # adaptacao antiga sem o campo: o idioma esta no adaptacao.json
            lang = (_le(Path(M.DIRS["output"]) / m["dir"] / "adaptacao.json", {}) or {}).get("idioma") or ""
        lang = lang or (por.get(m.get("profile")) or {}).get("language") or ""
        m["idioma"], m["lang_iso"] = lang, iso_idioma(lang)
    return h


def estado():
    cfg = M.load_config()
    vivos = [_resumo(j) for j in sorted(JOBS.values(), key=lambda x: (-(x.get("lote") or x["criado"]), x.get("ordem") or 0)) if j["status"] != "pronto" or j["tipo"] != "roteiro"][:80]
    canais = _lista("profiles")
    for c in canais:
        c["refs_base"] = _referencias_com_texto(c)
        c["lang_iso"], c["estilo_voz"] = iso_idioma(c.get("language")), _estilo_voz(c.get("estilo"))
        # voz do canal (override do estilo)
        c["voz_dp"] = c.get("voz_dp") or ""
        c["voz_dp_nome"] = c.get("voz_dp_nome") or ""
        # garante qr_code com campos novos (para canais antigos)
        qr = c.get("qr_code") or {}
        qr.setdefault("ativo", "false")
        qr.setdefault("posicao", "canto_dir_inf")
        qr.setdefault("tamanho", "120")
        qr.setdefault("modo", "sempre")
        qr.setdefault("cta_agressiva", "false")
        qr.setdefault("cta_destaque", "false")
        qr.setdefault("cta_valor", "")
        qr.setdefault("texto_personalizado", "")
        qr.setdefault("handle", "")
        c["qr_code"] = qr
        c["pendentes"] = [{"id": r["id"], "nome": r["nome"], "palavras": len(r.get("texto", "").split()), "tentativas": r.get("tentativas", 0), "erro": r.get("erro", "")}
                          for r in _pendentes(c)]
        c["venda_ok"] = M.venda_ok(c.get("venda"))
    fora = {p: {"nome": M.NOME_IA.get(p, p), "ate": f["ate"], "motivo": f["motivo"]} for p, f in M.fora_agora().items()}
    return {"canais": canais, "referencias": _lista("blueprints"), "jobs": vivos, "historico": _hist_com_idioma(canais), "fora": fora, "opiniao": cfg.get("opiniao", True),
            "alvo": M.NOME_IA.get(M.prov_de(cfg["roles"]["blueprint"]), ""), "alvo_rank": M.RANK.get(M.prov_de(cfg["roles"]["blueprint"]), 1), "rank": M.RANK, "nomes_ia": M.NOME_IA,
            "roles": cfg["roles"], "deepseek": bool(cfg["keys"].get("deepseek")), "estilos": _estilos(), "agora": time.time(),
            "presets": {k: {"label": v["label"], "desc": v["desc"], "on": all(cfg["roles"].get(r) == s for r, s in v["roles"].items())}
                        for k, v in M.PRESETS.items()}}


def testar(spec):
    cfg = json.loads(json.dumps(M.load_config()))
    cfg["roles"]["draft"], cfg["effort"]["draft"] = spec or "claude-cli:sonnet", None
    t0 = time.time()
    try:
        out = M.call("draft", "Responda curto.", "Diga apenas: ok", cfg, "draft")
        return {"ok": True, "segundos": round(time.time() - t0, 1), "saida": out[:80]}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "erro": str(e)[:300]}


# ── ponte com o servidor do estudio ──────────────────────────────────────────────────────────────────
def handle(metodo, caminho, q, corpo):
    """/api/rot/<acao> -> objeto JSON."""
    a = caminho[len("/api/rot/"):].strip("/")
    if metodo == "GET":
        if a == "estado":
            return estado()
        if a == "conexoes":
            return M.cli_status()
        return {"erro": "não achei"}
    d = corpo or {}
    if a == "canal":
        return salva_canal(d)
    if a == "canal/apagar":
        return apaga_canal(d.get("id"))
    if a == "ref/remover":
        return remove_ref(d.get("canal"), d.get("id"))
    if a == "ref/editar":
        return edita_ref(d)
    if a == "guia":
        return refaz_guia(d.get("canal"))
    if a == "tentar":
        return tentar_agora(d.get("canal"))
    if a == "gerar":
        return gerar(d)
    if a == "adaptar":
        return adaptar(d)
    if a == "conferir":
        return conferir_agora(d.get("dir"))
    if a == "claude":
        return responde_claude(d)
    if a == "continuar-parado":
        return continua_parado(d)
    if a == "refazer":
        return refazer(d)
    if a == "enviar":
        return enviar(d.get("dir"), bool(d.get("forcar")), d.get("voz"))
    if a == "roteiro/apagar":
        return apaga_roteiro(d.get("dir"), bool(d.get("video")))
    if a == "roteiro/videos":
        return videos_dos_roteiros(d.get("dirs"))
    if a == "canal/standby":
        return standby_canal(d.get("id"), d.get("sim"))
    if a == "job/apagar":
        return apaga_job(d.get("id"))
    if a == "job/retry":
        return retry_job(d.get("id"))
    if a == "preset":
        if d.get("id") in M.PRESETS:
            M.save_config({"roles": M.PRESETS[d["id"]]["roles"]})
            return {"ok": True}
        return {"erro": "modo desconhecido"}
    if a == "opiniao":
        M.save_config({"opiniao": bool(d.get("ligada"))})
        return {"ok": True}
    if a == "roles":
        M.save_config({"roles": {k: str(v) for k, v in (d.get("roles") or {}).items() if k in M.DEFAULT_CONFIG["roles"]}})
        return {"ok": True}
    if a == "testar":
        return testar(d.get("spec"))
    if a == "editar-titulo":
        return editar_titulo(d.get("dir"), d.get("titulo"))
    if a == "retitular":
        return retitular(d.get("dir"), d.get("titulo"))
    return {"erro": "não achei"}


def _zip_lote(lote):
    """Todos os roteiros de um envio, em ordem, como '01 - Titulo.txt'."""
    itens = [h for h in historico() if str(h.get("lote") or "").split(".")[0] == str(lote).split(".")[0] and h.get("ordem")]
    if not itens:
        return None
    itens.sort(key=lambda h: h.get("num") or h["ordem"])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for h in itens:
            f = Path(M.DIRS["output"]) / h["dir"] / "roteiro.txt"
            if f.exists():
                z.write(f, f"{int(h.get('num') or h['ordem']):02d} - {_nome_arquivo(h.get('title', 'roteiro'))}.txt")
    return buf.getvalue(), "application/zip", {"Content-Disposition": "attachment; filename*=UTF-8''roteiros%20em%20ordem.zip"}


def arquivo(partes, baixar, num=None):
    """/rot/arq/<pasta>/<arquivo> e /rot/zip/<pasta> -> (corpo, tipo, cabecalhos) ou None."""
    if partes[0] == "zip" and len(partes) > 1 and partes[1].startswith("lote_"):
        return _zip_lote(partes[1][5:])
    p = _pasta(partes[1] if len(partes) > 1 else "")
    if not p:
        return None
    meta = _le(p / "meta.json", {})
    base = _nome_arquivo(meta.get("title", "roteiro"))
    if meta.get("adaptado_de") and meta.get("idioma"):      # adaptacao: o codigo do idioma na frente do nome do arquivo
        base = f"{(iso_idioma(meta['idioma']) or 'xx').upper()} - {base}"
    if num or meta.get("num"):                # so no NOME DO ARQUIVO baixado (o mesmo numero que a lista mostra)
        base = f"{int(num or meta['num']):02d} - {base}"
    if partes[0] == "zip":
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for fn in meta.get("files", []):
                if (p / fn).exists():
                    z.write(p / fn, f"{base}/{fn}")
        return buf.getvalue(), "application/zip", {"Content-Disposition": f"attachment; filename*=UTF-8''{urllib.parse.quote(base)}.zip"}
    nome = os.path.basename(partes[2]) if len(partes) > 2 else "roteiro.txt"
    f = p / nome
    if nome not in meta.get("files", []) or not f.exists():
        return None
    extra = {}
    if baixar:
        stem, ext = os.path.splitext(nome)
        extra["Content-Disposition"] = f"attachment; filename*=UTF-8''{urllib.parse.quote(base + ('' if stem == 'roteiro' else ' - ' + stem) + ext)}"
    return f.read_bytes(), "text/plain; charset=utf-8", extra
