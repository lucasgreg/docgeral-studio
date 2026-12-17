# -*- coding: utf-8 -*-
"""idioma.py - the language of a video comes from its script, never from a menu.

An AI reads 500 characters from the MIDDLE of the script (the start may hold a title or a proper name) and answers the
ISO 639-1 code. It runs in a child process with the same engines and keys as the run (llm.ask_text, the text queue).
When no engine answers, a local detector decides (scripts: Japanese, Korean, Chinese, Cyrillic, Arabic, Hindi, Thai,
Hebrew, Greek; common words: pt, en, es, fr, de, it); when that is not sure either, the answer is "pt".

    trecho500(texto) -> the 500 characters the AI reads
    local(texto)     -> code or None
    detecta(texto, env=None, timeout=120) -> (code, "ia" | "local" | "padrao")
"""
import json
import re
import subprocess
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
MOTOR = AQUI.parent / "motor"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
CODIGOS = ("pt en es af sq de am hy as az eu ba bn be my br bs bg kn ca kk zh si ko ht hr ku da sk sl eo et fo tl fi fr gl "
           "cy ka el gu he hi nl hu id yo ga is it yi ja jv km lo la lv lt lb mk ml ms mg mt mi mr mn ne no oc or ps pa fa "
           "pl rw ky ro ru sd so sw sv sa sr th cs bo tr ta te uk ug ur uz vi xh sn zu ar").split()
PALAVRAS = {
    "pt": "de que o a não uma para com os da do em é se por mais como foi ele ela são também já muito quando você nas nos pela pelo seu sua isso",
    "en": "the and of to in is that it was for on with as his they at by this from were which not have their been had",
    "es": "el la de que y en los las del se por un una con no es para su al lo como más pero fue muy sus también porque",
    "fr": "le la les de des et en un une du est que qui dans pour pas sur au avec il elle ce sont mais",
    "de": "der die das und ist nicht ein eine zu den von mit sich des auf für im dem auch es wurde",
    "it": "il la di che e un una per non sono del della gli le con nel anche come più era"}
ESCRITAS = [(r"[぀-ヿ]", "ja"), (r"[가-힯]", "ko"), (r"[一-鿿]", "zh"), (r"[؀-ۿ]", "ar"),
            (r"[ऀ-ॿ]", "hi"), (r"[฀-๿]", "th"), (r"[֐-׿]", "he"), (r"[Ͱ-Ͽ]", "el")]


def trecho500(texto):
    t = (texto or "").strip()
    if len(t) <= 500:
        return t
    m = len(t) // 2
    return t[m - 250:m + 250]


def local(texto):
    s = trecho500(texto)
    if len(s) < 40:
        return None
    for rx, cod in ESCRITAS:
        if re.search(rx, s):
            return cod
    if len(re.findall(r"[ěřůĚŘŮ]", s)) >= 3:            # letters only Czech has: its "a", "se" and "o" counted as Portuguese
        return "cs"
    if re.search(r"[Ѐ-ӿ]", s):
        return "uk" if re.search(r"[ієїґІЄЇҐ]", s) else "ru"
    w = re.findall(r"[^\W\d_']+", s.lower())
    melhor, pts = None, 0
    for cod, ps in PALAVRAS.items():
        conj = set(ps.split())
        n = sum(1 for x in w if x in conj)
        if n > pts:
            melhor, pts = cod, n
    if melhor in ("pt", "es"):
        if re.search(r"[ãõ]|ção|ções", s):
            melhor = "pt"
        elif re.search(r"[ñ¿¡]|ción", s):
            melhor = "es"
    return melhor if pts >= 3 else None


PERGUNTA = ("Which language is the text below written in? Answer with ONLY its ISO 639-1 code (two lowercase letters, "
            "for example pt, en, es, de, ja). No other word.\n\nTEXT:\n")


def _ia(texto, env, timeout):
    prog = ("import json, sys, llm\n"
            "t = sys.stdin.read()\n"
            f"r = llm.ask_text({PERGUNTA!r} + t, effort='low', timeout={int(timeout)}, tag='idioma')\n"
            "print('@@IDIOMA ' + json.dumps(str(r)[:200]))\n")
    try:
        r = subprocess.run([sys.executable, "-u", "-c", prog], cwd=str(MOTOR), env=env, input=trecho500(texto),
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout + 30,
                           creationflags=NOWIN)
    except (subprocess.TimeoutExpired, OSError):
        return None
    m = re.search(r"@@IDIOMA (.+)", r.stdout or "")
    if not m:
        return None
    try:
        resp = json.loads(m.group(1)).strip().lower()
    except ValueError:
        return None
    cod = re.search(r"\b([a-z]{2})\b", resp)
    return cod.group(1) if cod and cod.group(1) in CODIGOS else None


def detecta(texto, env=None, timeout=120):
    """(code, source). The AI first; the local detector when no engine answered; "pt" when neither is sure."""
    cod = local(texto)                                  # 16/dez: the local detector first (instant, sure); the AI only when it is not
    if cod:
        return cod, "local"
    if env is not None:
        cod = _ia(texto, env, timeout)
        if cod:
            return cod, "ia"
    return "pt", "padrao"
