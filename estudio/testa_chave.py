# -*- coding: utf-8 -*-
"""testa_chave.py - asks the service itself whether a key works, when it is saved (Configurações › Chaves).

27/set: the studio saved any text as a key and a wrong one only failed later, in the middle of a video. Now each key is
shown to its own service with a read-only call that costs nothing:
    gemini   GET generativelanguage.googleapis.com/v1beta/models?key=…&pageSize=1
    deepseek GET api.deepseek.com/models                      (Authorization: Bearer …)
    pexels   GET api.pexels.com/v1/search?query=forest&per_page=1  (Authorization: …)
    pixabay  GET pixabay.com/api/?key=…&q=forest&per_page=3

    testa(nome, chave, timeout=15) -> ("ok" | "invalida" | "erro", message without the key)
    extrai(valor) -> the tokens that could be keys, AS THEY ARE ("NAME=…", "Bearer …", quotes, links and labels out)
"""
import json
import re
import urllib.error
import urllib.parse
import urllib.request

UA = "DocGeralStudio/1"
NOMES = {"gemini": "Google AI Studio (Gemini)", "deepseek": "DeepSeek", "pexels": "Pexels", "pixabay": "Pixabay",
         "darkplanner": "DarkPlanner"}
RX = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\-.]{9,399}$")
RUIDO = {"bearer", "authorization", "api_key", "api-key", "apikey", "key", "chave", "token", "gemini_api_key",
         "google_api_key", "deepseek_api_key", "pexels_api_key", "pixabay_api_key", "darkplanner_api_key", "x-api-key"}


def extrai(valor):
    out = []
    for tok in re.split(r"[\s,;]+", str(valor or "")[:20_000]):
        tok = tok.strip().strip("\"'`()[]{}<>")
        if "/" in tok:                                   # a link pasted along
            continue
        if "=" in tok or ":" in tok:
            tok = re.split(r"[=:]", tok)[-1].strip("\"'`()[]{}<>")
        if tok and tok.lower() not in RUIDO and RX.match(tok) and tok not in out:
            out.append(tok)
    return out


def _mascara(k):
    return (k[:4] + "…" + k[-4:]) if len(k) > 10 else "****"


def _pede(url, cab=None, timeout=15):
    req = urllib.request.Request(url, headers=dict({"User-Agent": UA, "Accept": "application/json"}, **(cab or {})))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read(4000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        try:
            corpo = e.read(4000).decode("utf-8", "replace")
        except Exception:                                # noqa: BLE001
            corpo = ""
        return e.code, corpo


def testa(nome, chave, timeout=15):
    """("ok" | "invalida" | "erro", message). Never raises; the key never goes into the message."""
    k = str(chave or "").strip()
    q = urllib.parse.quote(k, safe="")
    try:
        if nome == "gemini":
            st, corpo = _pede(f"https://generativelanguage.googleapis.com/v1beta/models?key={q}&pageSize=1", timeout=timeout)
        elif nome == "deepseek":
            st, corpo = _pede("https://api.deepseek.com/models", {"Authorization": "Bearer " + k}, timeout)
        elif nome == "pexels":
            st, corpo = _pede("https://api.pexels.com/v1/search?query=forest&per_page=1", {"Authorization": k}, timeout)
        elif nome == "pixabay":
            st, corpo = _pede(f"https://pixabay.com/api/?key={q}&q=forest&per_page=3", timeout=timeout)
        elif nome == "darkplanner":                      # /usage only reads: nothing is generated or charged
            st, corpo = _pede("https://app.darkplanner.com.br/api/v1/audio/usage", {"X-API-Key": k}, timeout)
        else:
            return "erro", "serviço desconhecido"
    except Exception as e:                               # noqa: BLE001 - no internet, DNS, timeout
        return "erro", f"não deu para conferir agora ({type(e).__name__})"
    corpo = (corpo or "").replace(k, _mascara(k))
    servico = NOMES.get(nome, nome)
    if st == 200:
        if nome == "gemini":
            try:
                json.loads(corpo)
            except ValueError:
                pass
        return "ok", f"{servico} aceitou a chave"
    if st == 429:
        return "ok", f"{servico} aceitou a chave (no limite de uso agora)"
    if st == 402:
        return "ok", f"{servico} aceitou a chave (conta sem saldo)"
    if st in (400, 401, 403):
        if nome == "gemini" and st == 400 and "api key" not in corpo.lower() and "api_key" not in corpo.lower():
            return "erro", f"{servico} respondeu {st} (não deu para conferir a chave agora)"
        if nome == "pixabay" and st == 400 and "key" not in corpo.lower():
            return "erro", f"{servico} respondeu {st} (não deu para conferir a chave agora)"
        return "invalida", f"{servico} recusou esta chave ({st})"
    return "erro", f"{servico} respondeu {st} (não deu para conferir agora)"
