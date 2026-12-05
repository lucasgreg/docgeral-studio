# -*- coding: utf-8 -*-
"""base.py - the folders of the package, in one place. Every module of the engine and the director takes its paths from
here, so the whole studio works from any folder the student unzips it into (no path of any machine is written anywhere).

    DOCGERAL_STUDIO/
      motor/        this code (engine, director, AI engines)
      assets/       fonts (Google Fonts, with their licences), map borders, the fallback photo, VHS overlay
      projetos/     one folder per video: the script, the director's work, the engine's work and the final MP4
      biblioteca/   footage already downloaded (reused by every new video: it costs nothing the second time)
      musicas/      the student's background tracks
      dados/        local settings and caches (the keys file never leaves this computer)
"""
import os
import sys
from pathlib import Path

MOTOR = Path(__file__).resolve().parent
RAIZ = MOTOR.parent
ASSETS = RAIZ / "assets"
FONTS = ASSETS / "fonts"
PROJETOS = Path(os.environ.get("DG_PROJETOS") or RAIZ / "projetos")
HERDEIROS = RAIZ / "biblioteca" / "herdeiros"          # 17/nov: as imagens de IA de cada video entregue, para os filhos (adaptacoes) herdarem
CLIPS = Path(os.environ.get("DOCGERAL_CLIPS") or RAIZ / "biblioteca" / "clips")
MUSICAS = RAIZ / "musicas"
DADOS = RAIZ / "dados"
if str(MOTOR) not in sys.path:
    sys.path.insert(0, str(MOTOR))


def numeros_ffprobe(txt, n=1):
    """The first line of an ffprobe csv answer that holds at least `n` numbers -> [float, ...], else None.
    28/set: ffprobe 9.0.2 answered some queries TWICE (the line "1280,720" two times); int() of the joined answer stopped a
    student's video at the shot choice, always on the same footage (so "Continuar" stopped there again)."""
    import re
    for linha in (txt or "").splitlines():
        nums = re.findall(r"-?\d+(?:\.\d+)?", linha)
        if len(nums) >= n:
            return [float(x) for x in nums[:n]]
    return None


def duracao_ffprobe(txt):
    """Seconds from an ffprobe format=duration answer (0.0 when there is none: "N/A", empty, garbled)."""
    v = numeros_ffprobe(txt, 1)
    return v[0] if v else 0.0


def projeto(slug):
    """(project folder, director work folder, engine job folder) of one video."""
    p = PROJETOS / slug
    return p, p / "diretor", p / "motor"


def troca(tmp, destino, tentativas=25):
    """os.replace that waits a moment when Windows refuses. Another program reading the file blocks the swap (measured
    27/set: the screen reading pedido.json every 3 s made a Parar fail with 'Acesso negado'); ~2 s of retries."""
    import time
    for i in range(tentativas):
        try:
            os.replace(tmp, destino)
            return
        except PermissionError:
            if i == tentativas - 1:
                raise
            time.sleep(0.08)


def prazo_do_aviso(texto, desde=None):
    """Seconds until the moment an engine's limit message names, or None. "try again at 4:26 PM" (Codex, 27/set: the
    studio kept it out 6 h, until 18:58, while the account came back at 16:26), "try again in 2h 13m", "tente novamente
    às 16:26". One minute of margin."""
    import datetime as dt
    import re
    t = str(texto or "")
    m = re.search(r"(?i)(?:try again at|resets(?: at)?|tente (?:de )?novo (?:às|as)|tente novamente (?:às|as))\s*(\d{1,2}):(\d{2})\s*([ap])?\.?\s*m?\b", t)
    if m:
        h, mi, ap = int(m.group(1)), int(m.group(2)), (m.group(3) or "").lower()
        if ap == "p" and h < 12:
            h += 12
        if ap == "a" and h == 12:
            h = 0
        if h > 23 or mi > 59:
            return None
        agora = dt.datetime.fromtimestamp(desde) if desde else dt.datetime.now()   # the moment the message was written
        alvo = agora.replace(hour=h, minute=mi, second=0, microsecond=0)
        if alvo <= agora:
            alvo += dt.timedelta(days=1)
        return (alvo - agora).total_seconds() + 60
    m = re.search(r"(?i)try again in\s*(?:(\d+)\s*(?:h|hr|hours?)\b)?[\s,]*(?:(\d+)\s*(?:m|min|minutes?)\b)?", t)
    if m and (m.group(1) or m.group(2)):
        return int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + 60
    return None
