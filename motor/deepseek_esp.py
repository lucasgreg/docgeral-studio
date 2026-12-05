# -*- coding: utf-8 -*-
"""deepseek_esp.py - DeepSeek V4.1 Flash (API model "deepseek-flash") as the cheap TEXT executor: it builds the plan of the
video. By the studio's choice it never looks at images and never makes them (those stay with Codex / Gemini / agy).

    POST https://api.deepseek.com/chat/completions   Authorization: Bearer <DEEPSEEK_API_KEY>   (OpenAI-compatible)
Price per 1M tokens: input $0.15 off-peak / $0.30 peak, output $0.60 / $1.20 (peak: 01-04 and 06-10 UTC, Mon-Fri).
Thinking is on for effort high (better plans), off for low/medium (faster). The key is read from the environment only.
"""
import json
import os
import threading
import time
import urllib.error
import urllib.request

URL = os.environ.get("DEEPSEEK_BASE", "https://api.deepseek.com") + "/chat/completions"
MODELO = os.environ.get("DEEPSEEK_MODELO", "deepseek-flash")
PARALELO = int(os.environ.get("DEEPSEEK_PARALELO", "8") or "8")
_SEM = threading.BoundedSemaphore(max(1, PARALELO))
_FORA = {"motivo": "", "ate": 0.0}


class VisionTimeout(TimeoutError):
    pass


def chave():
    return (os.environ.get("DEEPSEEK_API_KEY") or "").strip()


def disponivel():
    return bool(chave())


def fora(papel="texto"):
    if papel != "texto":
        return "o DeepSeek é só o executor de texto do estúdio"
    if not chave():
        return "falta a chave do DeepSeek"
    if _FORA["ate"] > time.time():
        return _FORA["motivo"]
    return ""


def _limpo(msg):
    k = chave()
    return msg.replace(k, "***") if k else msg


def ask_text(prompt, effort="high", timeout=600, tag="text", valida=None):
    pensa = effort in ("high", "xhigh")
    corpo = {"model": MODELO, "messages": [{"role": "user", "content": prompt}], "stream": False,
             "thinking": {"type": "enabled" if pensa else "disabled"}, "max_tokens": 65536 if pensa else 16384}
    req = urllib.request.Request(URL, data=json.dumps(corpo).encode("utf-8"), method="POST",
                                 headers={"Authorization": "Bearer " + chave(), "Content-Type": "application/json"})
    for k in range(3):
        try:
            with _SEM:
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    d = json.loads(r.read().decode("utf-8"))
            txt = ((d.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
            if txt.strip():                                       # an empty answer happens now and then: ask again
                return txt.strip()
        except urllib.error.HTTPError as e:
            corpo_erro = ""
            try:
                corpo_erro = e.read().decode("utf-8", "replace")[:160]
            except Exception:                                     # noqa: BLE001
                pass
            if e.code in (401, 402, 403):                         # wrong key / no balance: out for this run
                _FORA.update(motivo=_limpo("DeepSeek recusou (%s %s)" % (e.code, corpo_erro)), ate=time.time() + 6 * 3600)
                raise RuntimeError(_FORA["motivo"]) from None
            raise RuntimeError(_limpo("deepseek %s %s" % (e.code, corpo_erro))) from None   # next engine, no waiting
        except TimeoutError:
            raise VisionTimeout("deepseek passou de %ds" % timeout) from None
    return ""                                                    # 3 empty answers in a row: the queue moves on
