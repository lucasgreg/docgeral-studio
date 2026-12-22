# -*- coding: utf-8 -*-
"""qr_canal.py - entende o que o aluno digitou no campo do QR code do canal (21/dez).

Aceita o @identificador (com ou sem @), a URL do canal em qualquer forma (youtube.com/@nome, /channel/UC..., /c/nome,
/user/nome, com http, www, m., parâmetros) ou o código UC... do canal, e devolve sempre o link certo de inscrição.
    url("https://www.youtube.com/channel/UCxxxx")  -> https://www.youtube.com/channel/UCxxxx?sub_confirmation=1
    url("@LukasPodolski") / url("LukasPodolski")  -> https://www.youtube.com/@LukasPodolski?sub_confirmation=1
    normaliza(...) -> o que guardar no canal: "@nome", "UC..." ou o caminho /c/ /user/.
"""
import re
import urllib.parse

_UC = re.compile(r"^UC[\w-]{20,24}$")


def _parte(texto):
    """(tipo, valor): tipo = handle | channel | caminho | ''."""
    t = urllib.parse.unquote(str(texto or "")).strip().strip("\"'<>").strip()
    if not t:
        return "", ""
    m = re.search(r"youtube\.com/@([^/?#\s]+)", t, re.I)
    if m:
        return "handle", m.group(1)
    m = re.search(r"youtube\.com/channel/(UC[\w-]+)", t, re.I)
    if m:
        return "channel", m.group(1)
    m = re.search(r"youtube\.com/(c|user)/([^/?#\s]+)", t, re.I)
    if m:
        return "caminho", f"{m.group(1).lower()}/{m.group(2)}"
    if _UC.match(t):
        return "channel", t
    if re.search(r"youtu\.?be|https?://|www\.", t, re.I):            # outro tipo de link do YouTube: o 1º pedaço do caminho
        p = urllib.parse.urlparse(t if "//" in t else "https://" + t).path.strip("/").split("/")[0]
        return ("handle", p.lstrip("@")) if p else ("", "")
    return "handle", t.lstrip("@").split("?")[0].strip("/ ").split()[0] if t.lstrip("@").strip("/ ") else ""


def normaliza(texto):
    tipo, v = _parte(texto)
    if tipo == "handle" and v:
        return "@" + v
    if tipo == "channel":
        return v
    if tipo == "caminho":
        return "https://www.youtube.com/" + v
    return str(texto or "").strip()


def url(texto):
    tipo, v = _parte(texto)
    q = "?sub_confirmation=1"
    if tipo == "handle" and v:
        return "https://www.youtube.com/@" + urllib.parse.quote(v) + q
    if tipo == "channel":
        return "https://www.youtube.com/channel/" + v + q
    if tipo == "caminho":
        return "https://www.youtube.com/" + v + q
    return ""
