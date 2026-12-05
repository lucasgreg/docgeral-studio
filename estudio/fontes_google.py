# -*- coding: utf-8 -*-
"""fontes_google.py - as fontes do estudio, direto da fonte oficial (Google Fonts), com a licenca de cada uma.

    python fontes_google.py            # baixa so' as que faltam em assets/fonts
    python fontes_google.py --confere  # so' diz o que falta (sai 1 se faltar alguma)

Todas sao livres (OFL ou Apache 2.0): podem ir dentro do pacote e ser usadas em video comercial. O pacote ja' vem com
elas; o instalador so' chama isto se alguma sumiu. Nada vai para o Windows: o motor le' os arquivos desta pasta.
"""
import re
import sys
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PASTA = RAIZ / "assets" / "fonts"
GH = "https://raw.githubusercontent.com/google/fonts/main/"
CSS = "https://fonts.googleapis.com/css2?family="
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 6.1)"}   # com este navegador o Google entrega TTF (um arquivo por peso)

# arquivo -> de onde vem ("gh:" = repositorio google/fonts; "css:" = um peso fixo pela API de CSS)
FONTES = {
    "Inter-ExtraBold.ttf": "css:Inter:wght@800",                  # Doc Geral: frases, numeros, legendas
    "Inter-SemiBold.ttf": "css:Inter:wght@600",                   # Webdoc
    "BarlowCondensed-Bold.ttf": "gh:ofl/barlowcondensed/BarlowCondensed-Bold.ttf",
    "Caveat.ttf": "gh:ofl/caveat/Caveat%5Bwght%5D.ttf",           # a letra de mao (peso variavel 400-700)
    "CourierPrime.ttf": "gh:ofl/courierprime/CourierPrime-Regular.ttf",
    "CourierPrime-Bold.ttf": "gh:ofl/courierprime/CourierPrime-Bold.ttf",
    "EB-Garamond.ttf": "gh:ofl/ebgaramond/EBGaramond%5Bwght%5D.ttf",
    "EB-Garamond-Italic.ttf": "gh:ofl/ebgaramond/EBGaramond-Italic%5Bwght%5D.ttf",
    "Roboto-Condensed.ttf": "gh:ofl/robotocondensed/RobotoCondensed%5Bwght%5D.ttf",   # Webdoc
    "SpecialElite.ttf": "gh:apache/specialelite/SpecialElite-Regular.ttf",           # Webdoc (maquina de escrever)
}
LICENCAS = {
    "Inter": "ofl/inter/OFL.txt", "BarlowCondensed": "ofl/barlowcondensed/OFL.txt", "Caveat": "ofl/caveat/OFL.txt",
    "CourierPrime": "ofl/courierprime/OFL.txt", "EBGaramond": "ofl/ebgaramond/OFL.txt",
    "RobotoCondensed": "ofl/robotocondensed/OFL.txt", "SpecialElite": "apache/specialelite/LICENSE.txt",
}


def _baixa(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return r.read()


def _url(origem):
    if origem.startswith("gh:"):
        return GH + origem[3:]
    css = _baixa(CSS + origem[4:]).decode("utf-8", "replace")
    m = re.search(r"url\((https://fonts\.gstatic\.com/[^)]+\.ttf)\)", css)
    if not m:
        raise RuntimeError("o Google nao devolveu o TTF de " + origem[4:])
    return m.group(1)


def _e_fonte(b):
    return len(b) > 10000 and b[:4] in (b"\x00\x01\x00\x00", b"true", b"OTTO")


def faltando():
    return [n for n in FONTES if not (PASTA / n).exists() or (PASTA / n).stat().st_size < 10000]


def baixa_tudo(log=print):
    PASTA.mkdir(parents=True, exist_ok=True)
    (PASTA / "LICENCAS").mkdir(exist_ok=True)
    erros = []
    for nome in faltando():
        try:
            b = _baixa(_url(FONTES[nome]))
            if not _e_fonte(b):
                raise RuntimeError("o arquivo baixado nao e' uma fonte")
            (PASTA / nome).write_bytes(b)
            log("  fonte %-26s %4d KB" % (nome, len(b) // 1024))
        except Exception as e:                      # noqa: BLE001 - uma que falhe nao para as outras
            erros.append(nome)
            log("  fonte %-26s FALHOU (%s)" % (nome, str(e)[:80]))
    for fam, caminho in LICENCAS.items():
        dst = PASTA / "LICENCAS" / (fam + ".txt")
        if not dst.exists():
            try:
                dst.write_bytes(_baixa(GH + caminho))
            except Exception:                        # noqa: BLE001
                erros.append(fam + " (licenca)")
    return erros


if __name__ == "__main__":
    if "--confere" in sys.argv:
        f = faltando()
        print("fontes: todas aqui" if not f else "faltam: " + ", ".join(f))
        sys.exit(1 if f else 0)
    e = baixa_tudo()
    print("fontes: ok" if not e else "com erro: " + ", ".join(e))
    sys.exit(1 if e else 0)
