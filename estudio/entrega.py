# -*- coding: utf-8 -*-
"""entrega.py - the finished video goes to output/<video name>/<video name>.mp4, then the provisional material of that
project is deleted. studio.py calls entregar(slug) when a run ends well.

Order, and every guard on the way (nothing is deleted unless the delivered MP4 is proven whole):
  1 confere(mp4)   ffprobe: an H.264 1920x1080 picture, an audio track, a duration close to the narration's; ffmpeg
                   decodes the first and the last 8 seconds without error
  2 move           projetos/<slug>/<slug>.mp4 -> output/<name>/<name>.mp4.parcial -> <name>.mp4 (same size checked);
                   creditos.txt beside it when the video used photos that ask for credit
  3 limpar(slug)   inside projetos/<slug>/ only: media and anything over 5 MB go; the small text files stay (pedido,
                   roteiro, logs, plan) so the screen still lists the video; _limpeza.json says what went
The shared footage library (biblioteca/clips) is never touched: it is the cache that makes the next video cheaper.
Nothing in output/ is ever deleted here except by excluir(..., com_output=True), which the screen asks first.
"""
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import base

OUTPUT = base.RAIZ / "output"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
FICA = {"pedido.json", "roteiro.txt", "diretor.log", "creditos.txt", "_limpeza.json"}
TEXTO = {".json", ".jsonl", ".log", ".txt", ".csv", ".md"}
TETO_TEXTO = 5 * 1024 * 1024
RESERVADOS = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def _le(p, padrao):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:                                  # noqa: BLE001
        return padrao


def _grava(p, obj):
    tmp = Path(str(p) + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    base.troca(tmp, p)


def nome_seguro(nome):
    """The video name as a Windows folder/file name: accents kept, forbidden characters out, never empty."""
    n = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", nome or "").strip().rstrip(". ")
    n = re.sub(r"\s+", " ", n)[:120].rstrip(". ")
    if not n or n.upper() in RESERVADOS:
        n = (n + " video").strip() if n else "video"
    return n


def _dentro(p, raiz):
    try:
        Path(p).resolve().relative_to(Path(raiz).resolve())
        return True
    except ValueError:
        return False


def _probe(mp4):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,codec_name,width,height:format=duration",
                        "-of", "json", str(mp4)], capture_output=True, text=True, creationflags=NOWIN, timeout=60)
    try:
        return json.loads(r.stdout or "{}")
    except ValueError:
        return {}


def _decodifica(mp4, ss=None, t=8):
    argv = ["ffmpeg", "-v", "error", "-xerror"] + (["-ss", f"{ss:.2f}"] if ss else []) + ["-i", str(mp4), "-t", str(t),
                                                                                          "-f", "null", "-"]
    r = subprocess.run(argv, capture_output=True, text=True, creationflags=NOWIN, timeout=300)
    return r.returncode == 0 and not (r.stderr or "").strip()


def confere(mp4, voz_s=0.0):
    """'' when the MP4 is whole, else the reason (short, for the screen)."""
    mp4 = Path(mp4)
    if not mp4.exists() or mp4.stat().st_size < 100_000:
        return "o MP4 não existe ou está vazio"
    d = _probe(mp4)
    st = d.get("streams") or []
    v = [s for s in st if s.get("codec_type") == "video"]
    a = [s for s in st if s.get("codec_type") == "audio"]
    try:
        dur = float((d.get("format") or {}).get("duration") or 0)
    except ValueError:
        dur = 0.0
    if not v or v[0].get("codec_name") != "h264" or (v[0].get("width"), v[0].get("height")) not in ((1920, 1080), (1280, 720)):
        return "o MP4 não tem a imagem 1080p/720p esperada"
    if not a:
        return "o MP4 está sem áudio"
    if dur < 5:
        return "o MP4 está curto demais"
    if voz_s and not (voz_s * 0.97 <= dur <= voz_s + 30):
        return f"o MP4 tem {dur:.0f} s e a narração {voz_s:.0f} s"
    if not _decodifica(mp4) or not _decodifica(mp4, ss=max(0.0, dur - 8)):
        return "o MP4 dá erro ao ler o começo ou o fim"
    return ""


def _duracao(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True, creationflags=NOWIN)
    try:
        return base.duracao_ffprobe(r.stdout)            # (ffprobe 9.0.2 may answer twice: the first line counts)
    except ValueError:
        return 0.0


def destino(nome, slug):
    """output/<name>/ free for this video (a different video with the same name gets ' (2)')."""
    base_n = nome_seguro(nome)
    for i in range(1, 100):
        n = base_n if i == 1 else f"{base_n} ({i})"
        pasta = OUTPUT / n
        marca = pasta / ".projeto"
        if not pasta.exists() or (marca.exists() and marca.read_text(encoding="utf-8").strip() == slug):
            return pasta, n
    raise RuntimeError("nomes demais iguais em output/")


def entregar(slug, log=print):
    """(ok, message). Moves the finished MP4 to output/ and cleans the project. Never raises."""
    try:
        pasta, _, job = base.projeto(slug)
        pe = _le(pasta / "pedido.json", {})
        if pe.get("entregue") and (base.RAIZ / pe["entregue"]).exists():
            return True, pe["entregue"]
        mp4 = pasta / f"{slug}.mp4"
        voz = job / "voz.wav"
        import visual_do_estilo
        motivo = visual_do_estilo.confere(pasta) or confere(mp4, _duracao(voz) if voz.exists() else 0.0)
        if motivo:
            pe["erro_entrega"] = motivo
            _grava(pasta / "pedido.json", pe)
            log(f"entrega: não entreguei ({motivo}); o MP4 ficou em projetos/{slug}/")
            return False, motivo
        dest_pasta, nome = destino(pe.get("nome") or slug, slug)
        dest_pasta.mkdir(parents=True, exist_ok=True)
        marca = dest_pasta / ".projeto"                # which project owns this folder (hidden: the folder shows the MP4)
        marca.write_text(slug, encoding="utf-8")
        if os.name == "nt":
            import ctypes
            ctypes.windll.kernel32.SetFileAttributesW(str(marca), 2)
        final = dest_pasta / f"{nome}.mp4"
        parcial = dest_pasta / f"{nome}.mp4.parcial"
        tam = mp4.stat().st_size
        shutil.move(str(mp4), str(parcial))
        if parcial.stat().st_size != tam:
            raise RuntimeError("o MP4 mudou de tamanho ao mover")
        base.troca(parcial, final)
        cred = pasta / "creditos.txt"
        if cred.exists() and cred.read_text(encoding="utf-8").strip():
            shutil.copy2(cred, dest_pasta / "creditos.txt")
        pe.update(entregue=final.relative_to(base.RAIZ).as_posix(), entregue_em=time.time(), duracao=round(_duracao(final) / 60, 1))
        pe.pop("erro_entrega", None)
        _grava(pasta / "pedido.json", pe)
        log(f"entrega: {pe['entregue']}")
        if (pe.get("opcoes") or {}).get("limpar", True):      # the style's "apagar arquivos de trabalho no fim" (v21)
            n, b = limpar(slug)
            log(f"limpeza: {n} arquivos provisórios apagados ({b / 1e9:.2f} GB)")
        else:
            log("limpeza: desligada neste estilo (os arquivos de trabalho ficam; o botão Limpar do projeto apaga depois)")
        return True, pe["entregue"]
    except Exception as e:                             # noqa: BLE001 - a delivery problem never loses the video
        log(f"entrega: {type(e).__name__}: {e}")
        return False, f"{type(e).__name__}: {str(e)[:120]}"


def guarda_bagagem(pasta, slug):
    """17/nov: antes de apagar, guarda as imagens de IA (c_*.png) e a lista de assuntos do video em biblioteca/herdeiros/<slug>/:
    uma ADAPTACAO deste video (outro idioma) herda essas imagens em vez de gerar tudo de novo."""
    try:
        img = pasta / "motor" / "img"
        fotos = [f for f in img.glob("c_*.png") if f.stat().st_size > 20_000] if img.is_dir() else []
        if not fotos:
            return
        dest = base.HERDEIROS / slug / "ia"
        dest.mkdir(parents=True, exist_ok=True)
        for f in fotos:
            if not (dest / f.name).exists():
                shutil.copyfile(f, dest / f.name)
        plano = _le(pasta / "diretor" / "plano_ia.json", {})
        ass = {k: {"desc": (v or {}).get("desc", "")} for k, v in (plano.get("assuntos") or {}).items()} if isinstance(plano, dict) else {}
        _grava(base.HERDEIROS / slug / "assuntos.json", ass)
    except Exception:                                  # noqa: BLE001 - guardar nunca impede a entrega
        pass


def limpar(slug):
    """(files, bytes) deleted. Only after a proven delivery, and only inside projetos/<slug>/."""
    pasta = base.projeto(slug)[0]
    pe = _le(pasta / "pedido.json", {})
    alvo = base.RAIZ / (pe.get("entregue") or "_nada_")
    if not pe.get("entregue") or not alvo.exists() or alvo.stat().st_size < 100_000 or not _dentro(alvo, OUTPUT):
        return 0, 0
    n = b = 0
    guarda_bagagem(pasta, slug)
    for raiz, dirs, arqs in os.walk(pasta, topdown=False):
        r = Path(raiz)
        for a in arqs:
            p = r / a
            if p.is_symlink() or not _dentro(p, pasta):
                continue
            if r == pasta and a in FICA:
                continue
            try:
                tam = p.stat().st_size
                if p.suffix.lower() in TEXTO and tam <= TETO_TEXTO:
                    continue                           # the small text files stay: logs, plan, words
                p.unlink()
                n, b = n + 1, b + tam
            except OSError:
                pass
        for d in dirs:
            q = r / d
            try:
                if q.is_dir() and not q.is_symlink() and not any(q.iterdir()):
                    q.rmdir()
            except OSError:
                pass
    _grava(pasta / "_limpeza.json", {"quando": time.time(), "arquivos": n, "bytes": b})
    return n, b


def excluir(slug, com_output=False):
    """Deletes the whole project folder (and output/<name>/ when asked). The caller stops the run first."""
    pasta = base.projeto(slug)[0]
    if not _dentro(pasta, base.PROJETOS) or pasta.resolve() == base.PROJETOS.resolve():
        raise RuntimeError("pasta fora de projetos/")
    pe = _le(pasta / "pedido.json", {})
    saiu_output = ""
    if com_output and pe.get("entregue"):
        mp4 = base.RAIZ / pe["entregue"]
        dono = mp4.parent
        marca = dono / ".projeto"
        if _dentro(dono, OUTPUT) and dono.resolve() != OUTPUT.resolve() and marca.exists() and \
                marca.read_text(encoding="utf-8").strip() == slug:
            shutil.rmtree(dono)
            saiu_output = dono.name
    if pasta.exists():
        shutil.rmtree(pasta)
    return saiu_output
