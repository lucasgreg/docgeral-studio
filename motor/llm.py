# -*- coding: utf-8 -*-
"""llm.py - ONE interface to the AI for the director, the reviewer and the pictures, with a reserve QUEUE per kind of task.

The student turns engines on and off in the studio; the studio passes the queues to the run:
    DG_FILA_TEXTO   the plan of the video        default codex,claude,gemini,agy,deepseek
    DG_FILA_VISAO   looking at shots and photos   default codex,claude,gemini,agy
    DG_FILA_NANO    Nano Banana (plan B images)   default agy,gemini
The first engine of the queue that is ready answers. If it fails (down, out of quota, logged out) the SAME call goes to
the next one at once, and an engine out for quota or login is written to _motores_fora.json in the run folder so the next
stages do not even try it. Every call is written to _motores.jsonl (which engine answered, which were tried): the studio
reads it to show who is working.

    ask_text(prompt, effort, timeout, tag)                 -> str
    ask_json(prompt, effort, timeout, tag, tipo, exige)    -> (obj, note)
    ask_vision(frames, prompt, effort, timeout, tag)       -> str
    gen_image(key, prompt, out_dir, timeout)               -> (path, seconds, msg)   Nano Banana only (Codex: codex_img.py)
    acha_json(txt, tipo)                                   -> the biggest JSON of that type inside a text
Keys: none passes through here. Codex, Claude and agy use their own logins; Gemini and DeepSeek read their key from the
environment. Nothing is printed, nothing is written.
"""
import importlib
import inspect
import json
import os
import threading
import time

HERE = os.path.abspath(os.path.dirname(__file__))
MODULOS = {"codex": "codex_esp", "claude": "claude_esp", "gemini": "gemini_esp", "agy": "agy_esp", "deepseek": "deepseek_esp"}
# DeepSeek/Gemini Flash baratos. Codex/Claude/AGY por último (gastam cota)
PADRAO = {"texto": "deepseek,gemini,codex,claude,agy", "visao": "codex,gemini,claude,agy", "imagem": "agy,gemini"}
ENV = {"texto": "DG_FILA_TEXTO", "visao": "DG_FILA_VISAO", "imagem": "DG_FILA_NANO"}
_LOCK = threading.Lock()
_MOD, _DISP, _ERRO = {}, {}, {}


class VisionTimeout(TimeoutError):
    """Every engine tried hung past the timeout."""


def fila(papel):
    raw = os.environ.get(ENV[papel]) or PADRAO[papel]
    out = []
    for x in raw.replace(";", ",").replace(">", ",").split(","):
        x = x.strip().lower().replace("gemini_api", "gemini").replace("nano", "agy")
        if x == "agy" and os.environ.get("DG_USA_AGY") != "1":     # 10/dez: o aluno nao usa mais o AGY
            continue
        if x in MODULOS and x not in out:
            out.append(x)
    return out


def _pasta_log():
    return os.environ.get("ESP_MOTORES_DIR") or HERE


def _motor(nome):
    with _LOCK:
        if nome not in _MOD:
            try:
                _MOD[nome] = importlib.import_module(MODULOS[nome])
            except Exception as e:                    # noqa: BLE001
                _MOD[nome] = None
                _ERRO[nome] = "%s: %s" % (type(e).__name__, str(e)[:120])
        return _MOD[nome]


def _disponivel(nome):
    if nome not in _DISP:
        M = _motor(nome)
        try:
            _DISP[nome] = bool(M and M.disponivel())
        except Exception:                              # noqa: BLE001
            _DISP[nome] = False
    return _DISP[nome]


def _le_fora():
    try:
        with open(os.path.join(_pasta_log(), "_motores_fora.json"), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:                                  # noqa: BLE001
        return {}


def _marca_fora(nome, papel, motivo, seg=None):
    """Out until the time the engine's own message gives ("try again at 4:26 PM"); 6 h only when it gives none."""
    if seg is None:
        import base
        seg = base.prazo_do_aviso(motivo) or 6 * 3600
    with _LOCK:
        d = _le_fora()
        d.setdefault(nome, {})[papel] = {"motivo": str(motivo)[:200], "ate": time.time() + seg}
        try:
            # 27/set: the director and the engine are two processes writing this same file; one shared ".tmp" name and a
            # replace that fails while the other one reads (WinError 5) lost the mark, and the engine tried agy again
            import base
            p = os.path.join(_pasta_log(), "_motores_fora.json")
            tmp = "%s.%d.tmp" % (p, os.getpid())
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False, indent=1)
            base.troca(tmp, p)
        except OSError:
            pass


def porque_fora(nome, papel):
    """'' = `nome` may be tried for `papel`; otherwise why not."""
    m = (_le_fora().get(nome) or {}).get(papel) or {}
    if m.get("ate", 0) > time.time():
        return m.get("motivo") or "fora"
    if not _disponivel(nome):
        return "não está pronto nesta máquina" + (" (%s)" % _ERRO[nome] if nome in _ERRO else "")
    f = getattr(_motor(nome), "fora", None)
    if f:
        try:
            return f(papel) or ""
        except Exception as e:                         # noqa: BLE001
            return "%s: %s" % (type(e).__name__, str(e)[:100])
    return ""


def _depois_da_falha(nome, papel):
    """The engine failed: if it says it is OUT (quota / login), the next stages skip it."""
    f = getattr(_motor(nome), "fora", None)
    if f:
        try:
            m = f(papel)
        except Exception:                              # noqa: BLE001
            m = ""
        if m and "falta a chave" not in m and "não gera" not in m and "só o executor" not in m:
            ate = getattr(_motor(nome), "fora_ate", None)          # the exact time the engine knows (agy: "resets in 148h")
            try:
                seg = (ate(papel) - time.time()) if ate else None
            except Exception:                          # noqa: BLE001
                seg = None
            _marca_fora(nome, papel, m, seg if seg and seg > 0 else None)


def _registra(papel, motor, tentou, tag, falhas):
    try:
        linha = {"ts": time.strftime("%H:%M:%S"), "papel": papel, "motor": motor or "", "tentou": tentou,
                 "tag": str(tag or "")[:60], "falhas": [[n, str(m)[:120]] for n, m in falhas]}
        with _LOCK:
            with open(os.path.join(_pasta_log(), "_motores.jsonl"), "a", encoding="utf-8") as f:
                f.write(json.dumps(linha, ensure_ascii=False) + "\n")
    except OSError:
        pass


_GIRO = [0]
RESERVA = ("claude",)                                  # Mac (13/nov): divide o limite do Claude Pro do aluno - só de reserva


def _ordem(papel, so):
    """A fila desta chamada. Na visão, as IAs da frente que estão prontas AGORA se revezam (uma chamada começa no Gemini,
    a seguinte no Codex, a outra no agy...): várias trabalham ao mesmo tempo e nenhuma estoura a cota sozinha. O Claude
    fica sempre no fim. DG_REPARTIR=0 volta à fila fixa."""
    lista = fila(papel) if so is None else [n for n in so if n in fila(papel)]
    if so is not None or papel != "visao" or os.environ.get("DG_REPARTIR") == "0":
        return lista
    frente = [n for n in lista if n not in RESERVA and not porque_fora(n, papel)]
    if len(frente) < 2:
        return lista
    with _LOCK:
        k = _GIRO[0] % len(frente)
        _GIRO[0] += 1
    frente = frente[k:] + frente[:k]
    return frente + [n for n in lista if n not in frente]


def _pergunta(papel, chama, tag, valida=None, so=None):
    """`so` = only these engines, in this order, and only those the student left on for `papel` (the photo safety check)."""
    tentou, falhas, penduradas = [], [], 0
    for nome in _ordem(papel, so):
        motivo = porque_fora(nome, papel)
        if motivo:
            falhas.append((nome, motivo))
            continue
        tentou.append(nome)
        try:
            try:
                r = chama(_motor(nome))
            except Exception as e1:                   # noqa: BLE001
                if nome != "gemini" or not any(x in str(e1).lower() for x in ("503", "high demand", "overloaded")):
                    raise
                time.sleep(20)
                r = chama(_motor(nome))
        except (Exception, SystemExit) as e:            # noqa: BLE001 - Gemini's missing key is a SystemExit
            r = ""
            if isinstance(e, TimeoutError):
                penduradas += 1
            falhas.append((nome, "%s: %s" % (type(e).__name__, str(e)[:120])))
            if isinstance(e, TimeoutError) or any(x in str(e).lower() for x in ("503", "high demand", "overloaded", "pendurou")):
                # travou ou está sobrecarregada: as outras chamadas não esperam por ela de novo (10 min fora)
                seg = 90 if nome == "gemini" else 600
                _marca_fora(nome, papel, "travou ou sobrecarregada: volta em %d s" % seg, seg)
        else:
            if r and (valida is None or valida(r)):
                _registra(papel, nome, tentou, tag, falhas)
                return r
            falhas.append((nome, "resposta vazia ou inválida"))
        _depois_da_falha(nome, papel)
    _registra(papel, "", tentou, tag, falhas)
    print("   [motores] %s [%s]: nenhum motor respondeu (%s)"
          % (papel, tag, "; ".join("%s=%s" % (n, str(m)[:60]) for n, m in falhas)), flush=True)
    if tentou and penduradas == len(tentou):
        raise VisionTimeout("todos os motores passaram do tempo [%s]" % tag)
    return ""


def _aceita(fn, param):
    try:
        return param in inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False


# ------------------------------------------------------------------ text
def ask_text(prompt, effort="high", timeout=600, tag="text", valida=None, so=None):
    def chama(M):
        if valida is not None and _aceita(M.ask_text, "valida"):
            return M.ask_text(prompt, effort=effort, timeout=timeout, tag=tag, valida=valida)
        return M.ask_text(prompt, effort=effort, timeout=timeout, tag=tag)
    return _pergunta("texto", chama, tag, valida, so)


def acha_json(txt, tipo=list):
    """The biggest JSON block of the asked type inside the text (models like to talk around it)."""
    if not txt:
        return None
    # Strip markdown code fences first
    import re
    txt = re.sub(r"```(?:json)?\s*\n?", "", txt)
    txt = re.sub(r"\n?\s*```", "", txt)
    ab, fe = ("[", "]") if tipo is list else ("{", "}")
    melhor, i = None, txt.find(ab)
    while i >= 0:
        prof = 0
        for j in range(i, len(txt)):
            if txt[j] == ab:
                prof += 1
            elif txt[j] == fe:
                prof -= 1
                if prof == 0:
                    try:
                        o = json.loads(txt[i:j + 1])
                        if isinstance(o, tipo) and (melhor is None or len(txt[i:j + 1]) > melhor[0]):
                            melhor = (len(txt[i:j + 1]), o)
                    except ValueError:
                        pass
                    break
        i = txt.find(ab, i + 1)
    return melhor[1] if melhor else None


def ask_json(prompt, effort="high", timeout=600, tag="json", tipo=list, exige=None, tentativas=2, so=None):
    """ask_text that only accepts an answer with JSON of the asked type. -> (obj, note)."""
    def _v(t):
        o = acha_json(t, tipo)
        return o is not None and (bool(exige(o)) if exige else bool(o))
    ultimo = ""
    for n in range(max(1, tentativas)):
        try:
            txt = ask_text(prompt, effort=effort, timeout=timeout, tag=tag if not n else "RETRY%d:%s" % (n, tag), valida=_v,
                           so=so)
        except VisionTimeout as e:
            return None, "timeout (%s)" % e
        obj = acha_json(txt, tipo)
        if obj is not None and (not exige or exige(obj)):
            return obj, "ok"
        ultimo = "sem JSON válido (%d caracteres)" % len(txt or "") if obj is None else "JSON sem o conteúdo pedido"
    return None, ultimo


# ------------------------------------------------------------------ vision
def ask_vision(frames, prompt, effort="medium", timeout=300, tag="visao", so=None):
    if not [f for f in (frames or []) if f and os.path.exists(str(f))]:
        return ""

    def chama(M):
        f = getattr(M, "ask_vision", None) or getattr(M, "ask_images", None)
        return f(frames, prompt, effort=effort, timeout=timeout, tag=tag) if f else ""
    return _pergunta("visao", chama, tag, so=so)


ask_images = ask_vision


# ------------------------------------------------------------------ images (Nano Banana: plan B of codex_img)
def _agy_imagem(M, key, prompt, wd, timeout):
    msg = ""
    degraus = [d for d in M.CORRENTE_ON if d in dict(M.CORRENTE)] or [M.CORRENTE[0][0]]
    sem_cota = 0
    for deg in degraus:
        M.NB2 = dict(M.CORRENTE).get(deg) or M.CORRENTE[0][1]
        try:
            M._PORTA["ate"] = 0.0
        except Exception:                              # noqa: BLE001
            pass
        p, seg, msg = M.gen_image(key, prompt, wd, timeout=timeout, tentativas=2, effort="high")
        if p and os.path.exists(p):
            return p, seg, msg
        b = (msg or "").lower()
        if not any(x in b for x in ("cota fechada", "429", "exhausted", "quota")):
            break
        sem_cota += 1
    if sem_cota == len(degraus) and hasattr(M, "marca_sem_cota_imagem"):
        M.marca_sem_cota_imagem(msg)                   # the whole chain said quota: the next pictures skip agy
    return None, 0.0, msg or "Nano Banana sem cota"


def gen_image(key, prompt, out_dir=None, timeout=900, tentativas=2, effort="high", ref=None):
    wd = os.path.abspath(out_dir or os.path.join(HERE, "img"))
    os.makedirs(wd, exist_ok=True)
    alvo = os.path.join(wd, "%s.png" % key)
    if os.path.exists(alvo):
        return alvo, 0.0, "cache"
    t0, tentou, falhas = time.time(), [], []
    for nome in fila("imagem"):
        motivo = porque_fora(nome, "imagem")
        if motivo:
            falhas.append((nome, motivo))
            continue
        M = _motor(nome)
        tentou.append(nome)
        try:
            if nome == "agy":
                p, _, msg = _agy_imagem(M, key, prompt, wd, timeout)
            else:
                p, _, msg = M.gen_image(key, prompt, wd, timeout=timeout, tentativas=tentativas, effort=effort)
        except (Exception, SystemExit) as e:           # noqa: BLE001
            p, msg = None, "%s: %s" % (type(e).__name__, str(e)[:160])
        if p and os.path.exists(p):
            _registra("imagem", nome, tentou, "gen:%s" % key, falhas)
            return p, time.time() - t0, "%s [motor %s]" % (msg, nome)
        falhas.append((nome, msg or "sem arquivo"))
        _depois_da_falha(nome, "imagem")
    _registra("imagem", "", tentou, "gen:%s" % key, falhas)
    return None, time.time() - t0, "SEM ARQUIVO: " + ("; ".join("%s=%s" % (n, str(m)[:70]) for n, m in falhas) or "nenhum motor")


# ------------------------------------------------------------------ health (the checker and the studio)
def motores():
    """{papel: [(nome, pronto, motivo)]} in queue order."""
    return {p: [(n, not porque_fora(n, p), porque_fora(n, p)) for n in fila(p)] for p in ("texto", "visao", "imagem")}


if __name__ == "__main__":
    for papel, lista in motores().items():
        print(papel + ":", "  ".join("%s=%s" % (n, "ok" if ok else "fora") for n, ok, _ in lista))
