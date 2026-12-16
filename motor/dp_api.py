# -*- coding: utf-8 -*-
"""dp_api.py - modo AUTOMÁTICO das imagens pelo DarkPlanner (16/dez): a API local do app cria o projeto, recebe os prompts,
diz quando cada imagem ficou pronta e entrega o arquivo. A chave (X-API-Key, tela Configurações do app) fica só em
dados/dp_app.json e só é enviada para 127.0.0.1. API fora do ar ou sem chave = volta o modo de colar (dp_imagens)."""
import json
import os
import subprocess
import time
import urllib.error
import urllib.request

import base

CHAVE_F = base.RAIZ / "dados" / "dp_app.json"
_SEM_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def chave():
    try:
        return str(json.loads(CHAVE_F.read_text(encoding="utf-8")).get("chave") or "")
    except Exception:                                  # noqa: BLE001
        return ""


def grava_chave(v):
    v = str(v or "").strip().strip("\"'")
    if ":" in v:                                       # colou a linha do cabeçalho inteira
        v = v.split(":", 1)[1].strip()
    CHAVE_F.parent.mkdir(parents=True, exist_ok=True)
    CHAVE_F.write_text(json.dumps({"chave": v}), encoding="utf-8")
    os.chmod(CHAVE_F, 0o600)


class API:
    def __init__(self, porta):
        self.base = f"http://127.0.0.1:{porta}"

    def pede(self, rota, corpo=None, cru=False, timeout=60, metodo=None):
        dados = json.dumps(corpo).encode() if corpo is not None else None
        rq = urllib.request.Request(self.base + rota, data=dados, method=metodo,
                                    headers={"X-API-Key": chave(), "Content-Type": "application/json"})
        with _SEM_PROXY.open(rq, timeout=timeout) as r:
            b = r.read()
        return b if cru else json.loads(b or b"null")


def _procura():
    """A porta varia (7812 é o padrão). Devolve (API, "") ou (None, motivo)."""
    motivo = "o app Dark Planner não está aberto"
    for porta in range(7812, 7822):
        a = API(porta)
        try:
            r = a.pede("/api/projects", timeout=4)
            if isinstance(r, list):
                return a, ""
        except urllib.error.HTTPError as e:
            if e.code == 401:
                motivo = "o Dark Planner recusou a chave (copie de novo em Configurações › API do app)"
        except Exception:                              # noqa: BLE001 - porta sem nada
            pass
    return None, motivo


def conecta(abrir=True, espera=60):
    if not chave():
        return None, "falta a chave da API do Dark Planner (Configurações › Imagens pelo DarkPlanner)"
    a, motivo = _procura()
    if a or not abrir or "chave" in motivo:
        return a, motivo
    subprocess.run(["open", "-a", "Dark Planner"], capture_output=True, timeout=20)
    fim = time.time() + espera
    while not a and time.time() < fim:
        time.sleep(4)
        a, motivo = _procura()
        if "chave" in motivo:
            break
    return a, motivo


def testa():
    """Botão Testar da tela: só lê (não gasta nada)."""
    a, motivo = conecta(abrir=True, espera=25)
    if not a:
        return {"ok": False, "erro": motivo}
    try:
        contas = a.pede("/api/accounts/summary")
        lista = contas if isinstance(contas, list) else (contas or {}).get("accounts") or []
        prontas = sum(1 for c in lista if isinstance(c, dict) and c.get("can_generate"))
    except Exception:                                  # noqa: BLE001
        return {"ok": True, "texto": "Conectado ao Dark Planner."}
    return {"ok": True, "texto": f"Conectado ao Dark Planner: {prontas} de {len(lista)} conta(s) prontas para gerar."}


def _id(r, *nomes):
    for n in nomes:
        if isinstance(r, dict) and r.get(n) is not None:
            return r[n]
    return None


def cria_projeto(a, nome):
    r = a.pede("/api/projects", {"name": nome})
    pid = _id(r, "id", "project_id") or _id((r or {}).get("project"), "id")
    if pid is None:
        raise RuntimeError("o app não devolveu o número do projeto")
    return pid


def envia(a, pid, prompt, modelo):
    r = a.pede(f"/api/projects/{pid}/jobs",
               {"type": "image", "params": {"prompt": prompt, "model": modelo, "aspect_ratio": "16:9"}})
    if isinstance(r, dict) and r.get("jobs"):
        r = r["jobs"][0]
    jid = _id(r, "job_id", "id")
    if jid is None:
        raise RuntimeError("o app não devolveu o número do pedido")
    return str(jid)


def jobs(a, pid):
    r = a.pede(f"/api/projects/{pid}/jobs")
    lista = r if isinstance(r, list) else (r or {}).get("jobs") or []
    return {str(j.get("id")): j for j in lista if isinstance(j, dict)}
