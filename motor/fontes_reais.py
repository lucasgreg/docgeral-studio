# FONTES REAIS — real archive material for mystery/history videos, free only (no paid search, no key, no scraping):
#   Wikimedia Commons (photos) and the Internet Archive / archive.org (photos and footage), through their public APIs.
# Only licences a monetised channel may use are kept: public domain, CC0, CC BY, CC BY-SA ("NC" non-commercial, "ND" no
# derivatives and anything without a licence are dropped). Shop listings, toys, posters and tiny files are left out.
# A search never downloads a file: it lists candidates (title, source, licence, size) for the user to approve; `baixar`
# then fetches the approved ones and writes the credits a CC BY / BY-SA photo needs (for the video's description).
#   python fontes_reais.py buscar "Pueblo Bonito 1896"            # photos from Commons + archive.org
#   python fontes_reais.py buscar "Chaco Canyon" --tipo video     # footage from archive.org
import json
import threading
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

import filtro_adulto

def _contato():
    """E-mail ou pagina que o dono escolheu mostrar ao Wikimedia (dados/wikimedia_contato.txt). Sem isso o limite
    deles e de 10 consultas por minuto; com contato, 200."""
    try:
        return (Path(__file__).resolve().parent.parent / "dados" / "wikimedia_contato.txt").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


UA = {"User-Agent": "DocGeralStudio/1.0 (documentary research; real archive photos"
                    + (f"; {_contato()}" if _contato() else "") + ")"}
COMMONS = "https://commons.wikimedia.org/w/api.php"
IA_SEARCH, IA_META, IA_DL = "https://archive.org/advancedsearch.php", "https://archive.org/metadata", "https://archive.org/download"
LIXO = re.compile(r"\b(die-?cast|scale model|model kit|replica|toy|lego|funko|poster|t-?shirt|mug|sticker|decal|for sale|"
                  r"logo|icon|coat of arms|flag of|signature|stamp|coin|banknote|screenshot)\b", re.I)


def _get(url, params=None, timeout=40, tentativas=3):
    """One API call, politely: one at a time PER SITE, a short gap between calls. A 429 that asks for a long wait (Wikimedia
    sends 600 s) is given up at once: that search is skipped and the video goes on (the user: "se der B.O é next")."""
    import time
    import urllib.error
    if params:
        url += "?" + urllib.parse.urlencode(params, doseq=True)
    host = urllib.parse.urlparse(url).netloc
    trava = _TRAVAS.setdefault(host, threading.Lock())
    for k in range(tentativas):
        with trava:                                             # serial per site, sites side by side
            espera = _PAUSA.get(host, 0.0) - time.time()
            if espera > 0:
                time.sleep(espera)
            _PAUSA[host] = time.time() + (0.2 if "archive.org" in host else 0.5)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:                     # 30/dez: "muitas consultas" = esperar o que o site pede
            if e.code not in (429, 503) or k == tentativas - 1:
                raise
            try:
                pede = float(e.headers.get("Retry-After") or 5)
            except ValueError:
                pede = 5.0
            if pede > 90 or not _pode_esperar(pede):
                raise
            _PAUSA[host] = time.time() + pede + 1               # todas as buscas desse site esperam juntas


_PAUSA, _TRAVAS = {}, {}        # per site: the moment its next call may go, and the lock that keeps its calls one at a time


def licenca_ok(texto):
    """Public domain, CC0, CC BY, CC BY-SA — never NC / ND / unknown."""
    t = (texto or "").lower().replace("_", " ").replace("-", " ")
    if not t or " nc" in f" {t}" or "noncommercial" in t or " nd" in f" {t}" or "noderiv" in t:
        return False
    return any(k in t for k in ("public domain", "publicdomain", "pd ", "pdm", "cc0", "zero", "cc by", "licenses/by",
                                "cc by sa", "licenses/by sa")) or t.startswith("pd")


def _limpa_html(s):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", s or "")).strip()


# 28/dez: o Commons responde "busca ocupada" como um JSON comum com "error": era lido como "nao ha fotos" e o video
# inteiro virava imagem de IA, sem aviso.
FALHADAS = set()                # buscas que ficaram sem resposta neste processo (o diretor repete no fim e avisa)
_ESPERADO = [0.0]               # segundos ja gastos esperando o site
ESPERA_MAX = 600                # teto por video: nunca arrasta mais que isso


def _pode_esperar(s):
    if _ESPERADO[0] + s > ESPERA_MAX:
        return False
    _ESPERADO[0] += s
    return True


class Ocupado(Exception):
    pass


def _commons_api(params):
    import time
    esperas = [3, 8, 15]
    q = params.get("gsrsearch", "")
    while True:
        try:
            d = _get(COMMONS, params)
        except Exception:
            FALHADAS.add(q)
            raise
        codigo = str((d.get("error") or {}).get("code") or "")
        if not re.search(r"busy|ratelimit|maxlag|timeout", codigo):
            FALHADAS.discard(q)
            return d
        if not esperas or not _pode_esperar(esperas[0]):
            FALHADAS.add(q)
            raise Ocupado(codigo)
        time.sleep(esperas.pop(0))


ENFEITE = {"historic", "historical", "photograph", "photo", "archival", "footage", "aerial", "vintage", "old",
           "interior", "exterior", "close", "up", "view", "picture", "image", "the", "a", "of", "in", "on"}


def _mais_curtas(q):
    """Frases de reserva para uma busca que voltou vazia (o Commons exige TODAS as palavras)."""
    sem = [w for w in q.split() if w.lower() not in ENFEITE]
    out = [" ".join(sem), " ".join(sem[:3])]
    return [v for i, v in enumerate(out) if len(v.split()) >= 2 and v != q and v not in out[:i]]


def commons(q, n=12, min_w=1000, largura=1920):
    """Photos from Wikimedia Commons: [{fonte, titulo, url, largura, altura, bytes, licenca, autor, pagina}].
    Nothing for adults: the file's title, description and CATEGORIES go through filtro_adulto (Commons files of nudity,
    erotic art or executions carry it in at least one of them); a hit is dropped and the next file is used."""
    if not filtro_adulto.seguro(q):
        return []
    d = _commons_api({"action": "query", "format": "json", "generator": "search", "gsrsearch": f"{q} filetype:bitmap",
                       "gsrnamespace": 6, "gsrlimit": n * 2, "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata",
                       "iiurlwidth": largura,
                       "iiextmetadatafilter": "LicenseShortName|Artist|DateTimeOriginal|ImageDescription|Categories|ObjectName"})
    out = []
    for p in sorted(((d.get("query") or {}).get("pages") or {}).values(), key=lambda p: p.get("index", 0)):
        ii = (p.get("imageinfo") or [{}])[0]
        meta = ii.get("extmetadata") or {}
        lic = _limpa_html((meta.get("LicenseShortName") or {}).get("value"))
        titulo = re.sub(r"^File:|\.\w+$", "", p.get("title", ""))
        if not str(ii.get("mime", "")).startswith("image/") or ii.get("mime") == "image/svg+xml" or ii.get("width", 0) < min_w:
            continue
        if not licenca_ok(lic) or LIXO.search(titulo):
            continue
        sobre = [_limpa_html((meta.get(k) or {}).get("value")) for k in ("ImageDescription", "Categories", "ObjectName")]
        if not filtro_adulto.seguro(titulo, *sobre):
            continue
        thumb = ii.get("thumburl") or ii.get("url")
        grande = thumb.replace(f"/{largura}px-", "/1920px-") if ii.get("width", 0) > 1920 and "/thumb/" in thumb else ii.get("url")
        out.append({"fonte": "commons", "titulo": titulo, "url": thumb, "thumb": thumb, "url_grande": grande,
                    "url_original": ii.get("url"),
                    "largura": ii.get("width"), "altura": ii.get("height"), "bytes": ii.get("size"), "licenca": lic,
                    "autor": _limpa_html((meta.get("Artist") or {}).get("value"))[:80],
                    "data": _limpa_html((meta.get("DateTimeOriginal") or {}).get("value"))[:20],
                    "pagina": ii.get("descriptionurl"), "sobre": " | ".join(s for s in sobre if s)[:400]})
        if len(out) >= n:
            break
    return out


def archive(q, tipo="image", n=8, min_w=1000):
    """archive.org items with a free licence; for each, its best file (the largest JPEG/PNG, or an MP4 for footage)."""
    if not filtro_adulto.seguro(q):
        return []
    d = _get(IA_SEARCH, {"q": f"({q}) AND mediatype:({'image' if tipo == 'image' else 'movies'}) AND licenseurl:*",
                         "fl[]": ["identifier", "title", "licenseurl", "year", "creator", "description", "subject"],
                         "rows": n * 4, "output": "json"})
    out = []
    for it in (d.get("response") or {}).get("docs") or []:
        lic = it.get("licenseurl") or ""
        titulo = it.get("title") if isinstance(it.get("title"), str) else " ".join(it.get("title") or [])
        if not licenca_ok(lic) or LIXO.search(titulo or ""):
            continue
        texto = [it.get(k) if isinstance(it.get(k), str) else " ".join(map(str, it.get(k) or [])) for k in ("description", "subject")]
        if not filtro_adulto.seguro(titulo, *(_limpa_html(t) for t in texto)):   # nothing for adults: the next item
            continue
        try:
            files = _get(f"{IA_META}/{it['identifier']}").get("files") or []
        except Exception:                                          # noqa: BLE001 - one item that won't answer is skipped
            continue
        if tipo == "image":
            fs = [f for f in files if f.get("format") in ("JPEG", "PNG") and int(f.get("width") or min_w) >= min_w]
        else:
            fs = [f for f in files if f.get("format") in ("h.264", "MPEG4", "h.264 IA")]
        if not fs:
            continue
        f = max(fs, key=lambda f: int(f.get("size") or 0))
        out.append({"fonte": "archive.org", "titulo": titulo, "url": f"{IA_DL}/{it['identifier']}/{urllib.parse.quote(f['name'])}",
                    "thumb": f"https://archive.org/services/img/{it['identifier']}",
                    "largura": int(f.get("width") or 0) or None, "altura": int(f.get("height") or 0) or None,
                    "bytes": int(f.get("size") or 0), "licenca": lic, "autor": str(it.get("creator") or "")[:80],
                    "data": str(it.get("year") or ""), "pagina": f"https://archive.org/details/{it['identifier']}",
                    "sobre": " | ".join(_limpa_html(t) for t in texto if t)[:400]})
        if len(out) >= n:
            break
    return out


def buscar(q, tipo="foto", n=8, largura=1920):
    """Candidates for one subject, best first (bigger pictures first); nothing is downloaded."""
    if tipo == "video":
        return archive(q, "movies", n)
    got = []
    for fonte in (lambda: commons(q, n, largura=largura), lambda: archive(q, "image", max(3, n // 2))):
        try:                                                    # each site on its own: one refusing does not
            got += fonte()                                      # cost the other one's photos
        except Exception:                                       # noqa: BLE001
            pass
    recusou = f"{q} filetype:bitmap" in FALHADAS
    for curta in ([] if got or recusou else _mais_curtas(q)):              # nada: a mesma busca com menos palavras
        try:
            got = commons(curta, n, largura=largura)
        except Exception:                                       # noqa: BLE001
            break
        if got:
            break
    seen, out = set(), []
    for c in got:
        k = re.sub(r"\W+", "", c["titulo"].lower())[:40]
        if k not in seen:
            seen.add(k)
            out.append(c)
    return sorted(out, key=lambda c: -(c["largura"] or 0))[:n]


def baixar(cands, pasta, nomes=None, ext="jpg"):
    """Fetch approved candidates into `pasta` (longest side <= 2400; ext "png" for the video engine's image folder) and add their credits to creditos.json;
    creditos.txt is the block for the video description (CC BY / BY-SA need the author and the licence)."""
    from io import BytesIO
    from PIL import Image
    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    cf = pasta / "creditos.json"
    creds = json.loads(cf.read_text(encoding="utf-8")) if cf.exists() else {}
    for k, c in enumerate(cands):
        nome = (nomes or {}).get(k) or f"r_{re.sub(r'[^a-z0-9]+', '_', c['titulo'].lower())[:40]}"
        if (pasta / f"{nome}.{ext}").exists():
            continue
        with urllib.request.urlopen(urllib.request.Request(c["url"], headers=UA), timeout=120) as r:
            im = Image.open(BytesIO(r.read())).convert("RGB")
        im.thumbnail((2400, 2400))
        im.save(pasta / f"{nome}.{ext}", **({"quality": 92} if ext == "jpg" else {}))
        creds[nome] = {x: c[x] for x in ("titulo", "fonte", "licenca", "autor", "pagina")}
    cf.write_text(json.dumps(creds, ensure_ascii=False, indent=1), encoding="utf-8")
    linhas = [f"- {v['titulo']} — {v['autor'] or 'autor desconhecido'} — {v['licenca']} — {v['pagina']}"
              for v in creds.values() if "by" in v["licenca"].lower().replace("-", " ").split() or "cc by" in v["licenca"].lower()]
    (pasta / "creditos.txt").write_text("Imagens de arquivo (Wikimedia Commons / Internet Archive):\n" + "\n".join(linhas) + "\n",
                                        encoding="utf-8")
    return creds


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] != "buscar":
        sys.exit(__doc__ if __doc__ else "uso: fontes_reais.py buscar \"assunto\" [--tipo video]")
    tipo = "video" if "--tipo" in sys.argv and sys.argv[sys.argv.index("--tipo") + 1] == "video" else "foto"
    for c in buscar(sys.argv[2], tipo):
        mb = f"{(c['bytes'] or 0) / 1e6:.1f} MB"
        print(f"{c['fonte']:11s} {str(c['largura'] or '?'):>5}px {mb:>8}  {c['licenca'][:22]:22s}  {c['titulo'][:70]}")
