"""Recorte de pessoa/objeto sem IA paga: o Vision do macOS, compilado uma vez em dados/bin. Sem ele (ou sem assunto na
foto) devolve None e a peça usa a foto inteira."""
import hashlib
import subprocess
import threading
from pathlib import Path

import base

_TRAVA = threading.Lock()


def _binario():
    fonte = Path(__file__).with_name("recorte.swift")
    alvo = base.DADOS / "bin" / "recorte"
    if not alvo.exists() or alvo.stat().st_mtime < fonte.stat().st_mtime:
        alvo.parent.mkdir(parents=True, exist_ok=True)
        tmp = alvo.with_suffix(".tmp")
        subprocess.run(["swiftc", "-O", str(fonte), "-o", str(tmp)], check=True, capture_output=True, timeout=600)
        tmp.replace(alvo)
    return alvo


def recorta(foto):
    """Path of a transparent PNG with only the main subject, or None."""
    try:
        foto = Path(foto)
        st = foto.stat()
        chave = hashlib.md5(f"{foto.resolve()}{st.st_size}{int(st.st_mtime)}".encode()).hexdigest()[:16]
        dst = base.DADOS / "recortes" / f"{chave}.png"
        if dst.exists():
            return dst
        nada = dst.with_suffix(".nada")
        if nada.exists():
            return None
        with _TRAVA:
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp = dst.with_suffix(".tmp.png")
            r = subprocess.run([str(_binario()), str(foto), str(tmp)], capture_output=True, timeout=120)
            if r.returncode == 0 and tmp.exists():
                from PIL import Image                              # a "subject" that is the whole frame, or a speck: no
                with Image.open(tmp) as im:
                    a = im.getchannel("A").resize((160, 90))
                area = sum(a.histogram()[128:]) / (160 * 90)
                if not .04 <= area <= .72:
                    tmp.unlink()
                    nada.touch()
                    return None
                tmp.replace(dst)
                return dst
            if r.returncode == 3:
                nada.touch()
        return None
    except Exception:                                                   # noqa: BLE001 - not a Mac, no swiftc: whole photo
        return None
