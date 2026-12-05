# -*- coding: utf-8 -*-
"""estoque.py - free stock footage and photos from Pexels and Pixabay (the student's own free API keys).

Videos: every subject on screen gets stock clips (2 where YouTube found nothing, 1 beside a YouTube video), so no block
sits on one picture; photos: after the real archives. Always before an AI-made picture. The AI still looks at every candidate and
keeps only what truly shows the subject.
Licences: Pexels License and Pixabay Content License - free for commercial use, no credit required, no Content ID.

    ligado()                 -> True when the option is on and at least one key exists
    videos(q, n)             -> [{"id": "px_123" | "pb_456", "title", "channel", "dur", "views", "arquivo", "fonte"}]
    fotos(q, n)              -> candidates in the same format as fontes_reais.buscar (thumb, url_grande, licenca, ...)
    baixar_video(item, dst)  -> dst or None
"""
import json
import os
import urllib.parse
import urllib.request

UA = {"User-Agent": "DocGeralStudio/1.0"}


def _pexels():
    return (os.environ.get("PEXELS_API_KEY") or "").strip()


def _pixabay():
    return (os.environ.get("PIXABAY_API_KEY") or "").strip()


def ligado():
    return os.environ.get("DG_ESTOQUE", "1") != "0" and bool(_pexels() or _pixabay())


def _get(url, headers=None, timeout=30):
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _q(q, teto=100):
    return " ".join(str(q).split())[:teto]


def videos(q, n=4):
    out = []
    if _pexels():
        try:
            d = _get("https://api.pexels.com/videos/search?" + urllib.parse.urlencode(
                {"query": _q(q), "per_page": n, "orientation": "landscape", "size": "medium"}), {"Authorization": _pexels()})
            for v in d.get("videos") or []:
                fs = [f for f in v.get("video_files") or [] if f.get("file_type") == "video/mp4" and (f.get("height") or 0) >= 540]
                if not fs:
                    continue
                f = min(fs, key=lambda f: abs((f.get("height") or 0) - 720))      # the file closest to 720p (like the
                                                                                  # YouTube footage; half the download)
                out.append({"id": f"px_{v['id']}", "title": f"(STOCK) {_titulo(v.get('url'))}", "channel": "Pexels",
                            "dur": float(v.get("duration") or 0), "views": 0, "arquivo": f["link"], "fonte": "Pexels",
                            "pagina": v.get("url"), "autor": (v.get("user") or {}).get("name", "")})
        except Exception:                                      # noqa: BLE001 - one source down is not fatal
            pass
    if _pixabay():
        try:
            d = _get("https://pixabay.com/api/videos/?" + urllib.parse.urlencode(
                {"key": _pixabay(), "q": _q(q), "per_page": max(3, n), "safesearch": "true"}))
            for v in (d.get("hits") or [])[:n]:
                vs = v.get("videos") or {}
                f = next((vs[k] for k in ("medium", "large") if (vs.get(k) or {}).get("url")), None)   # 1280 first
                if not f:
                    continue
                out.append({"id": f"pb_{v['id']}", "title": f"(STOCK) {v.get('tags', '')}", "channel": "Pixabay",
                            "dur": float(v.get("duration") or 0), "views": 0, "arquivo": f["url"], "fonte": "Pixabay",
                            "pagina": v.get("pageURL"), "autor": v.get("user", "")})
        except Exception:                                      # noqa: BLE001
            pass
    return out


def _titulo(url):
    """Pexels pages carry the description in the address: .../video/aerial-view-of-a-canyon-123/"""
    s = str(url or "").rstrip("/").rsplit("/", 1)[-1]
    return " ".join(w for w in s.split("-") if not w.isdigit())


def fotos(q, n=3):
    out = []
    if _pexels():
        try:
            d = _get("https://api.pexels.com/v1/search?" + urllib.parse.urlencode(
                {"query": _q(q), "per_page": n, "orientation": "landscape"}), {"Authorization": _pexels()})
            for p in d.get("photos") or []:
                s = p.get("src") or {}
                out.append({"fonte": "Pexels", "titulo": p.get("alt") or _titulo(p.get("url")), "url": s.get("medium"),
                            "thumb": s.get("medium"), "url_grande": s.get("large2x") or s.get("original"),
                            "largura": p.get("width"), "altura": p.get("height"), "bytes": None,
                            "licenca": "Pexels License", "autor": p.get("photographer", ""), "pagina": p.get("url")})
        except Exception:                                      # noqa: BLE001
            pass
    if _pixabay() and len(out) < n:
        try:
            d = _get("https://pixabay.com/api/?" + urllib.parse.urlencode(
                {"key": _pixabay(), "q": _q(q), "image_type": "photo", "orientation": "horizontal",
                 "per_page": max(3, n), "safesearch": "true"}))
            for p in (d.get("hits") or [])[:n - len(out)]:
                out.append({"fonte": "Pixabay", "titulo": p.get("tags", ""), "url": p.get("webformatURL"),
                            "thumb": p.get("webformatURL"), "url_grande": p.get("largeImageURL"),
                            "largura": p.get("imageWidth"), "altura": p.get("imageHeight"), "bytes": None,
                            "licenca": "Pixabay Content License", "autor": p.get("user", ""), "pagina": p.get("pageURL")})
        except Exception:                                      # noqa: BLE001
            pass
    return out[:n]


def baixar_video(item, dst, teto_mb=400):
    """The stock file straight to dst (it is already an MP4)."""
    tmp = dst.with_suffix(".part")
    try:
        req = urllib.request.Request(item["arquivo"], headers=UA)
        with urllib.request.urlopen(req, timeout=120) as r, open(tmp, "wb") as f:
            lido = 0
            while True:
                b = r.read(1 << 20)
                if not b:
                    break
                lido += len(b)
                if lido > teto_mb * 1048576:
                    raise RuntimeError("arquivo grande demais")
                f.write(b)
        os.replace(tmp, dst)
        dst.with_name(dst.stem + ".source.json").write_text(json.dumps(
            {"id": item["id"], "title": item.get("title"), "channel": item.get("fonte"), "handle": "", "url": item.get("pagina"),
             "dur": item.get("dur"), "estoque": True}, ensure_ascii=False, indent=1), encoding="utf-8")
        return dst
    except Exception:                                          # noqa: BLE001
        tmp.unlink(missing_ok=True)
        return None
