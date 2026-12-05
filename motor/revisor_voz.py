# -*- coding: utf-8 -*-
"""revisor_voz.py - hears every narrated chunk and checks it against the roteiro (fish.pedaco calls it).

The Fish model slips now and then even on a clean text (measured 26/set: the same "R$ 1,5 milhão" came out right once
and garbled once). This listens to the chunk with faster-whisper (local, on the NVIDIA GPU when there is one) and compares
both in spoken form (fala.forma_falada). A real slip - a phrase skipped or added, an abbreviation read letter by letter,
a garbled number - makes fish.py generate the chunk again (the best of up to 3 takes stays).
Whisper slips too (measured: "muay" for "moai", "hano haraku" for "Rano Raraku", "mil" for "1.000"), so the comparison
forgives: one word spelled another way, numbers said/written another way, a word split or joined, a short word dropped,
and words Whisper invents at the very start or end of the audio.

    ativo()                          -> True when it can run here (faster-whisper + a model already on this computer)
    motivo()                         -> why it is off
    ouvir(wav, lang)                 -> what was said
    confere(esperado, ouvido, lang)  -> [{"esperado": "...", "ouvido": "..."}]   empty = the voice said the text
    falta_na_placa()                 -> the NVIDIA libraries (cuBLAS/cuDNN) this computer is missing; empty = ready
    modelo_baixado()                 -> True when the Whisper model is already on this computer

On the GPU, faster-whisper needs cuBLAS 12 and cuDNN 9. This PC only had them because PyTorch was installed (measured
26/set); a student's PC gets them from pip (nvidia-cublas-cu12, nvidia-cudnn-cu12: instalar.py puts them in when it finds
an NVIDIA card), and _prepara_placa() lets Windows find them.

DG_REVISOR_VOZ     auto (default: on with an NVIDIA GPU) | 1 (also on the processor: slow) | 0 (off)
DG_REVISOR_MODELO  medium (default) | small | large-v3 ... only a model already downloaded is used (nothing is fetched)
"""
import difflib
import glob
import json
import os
import site
import sys
import threading
import time

import fala

_LOCK = threading.Lock()
_M = {"modelo": None, "tentou": False, "motivo": ""}
_CONECTORES = {"e", "y", "and", "et", "und", "i", "en", "og", "och", "ve"}   # "mil e duzentos" / "mil duzentos": same number
MODELO = (os.environ.get("DG_REVISOR_MODELO") or "medium").strip()
_DLLS_PLACA = ("cublas64_12.dll", "cublasLt64_12.dll", "cudnn_ops64_9.dll", "cudnn_cnn64_9.dll")


def _pastas_nvidia():
    """Where pip puts the NVIDIA libraries (site-packages/nvidia/<lib>/bin) and where PyTorch keeps its copy."""
    raizes = list(site.getsitepackages()) + [site.getusersitepackages()]
    achou = []
    for r in raizes:
        achou += glob.glob(os.path.join(r, "nvidia", "*", "bin")) + [os.path.join(r, "torch", "lib")]
    return [p for p in achou if os.path.isdir(p)]


def _prepara_placa():
    """Lets Windows find cuBLAS/cuDNN installed by pip: cuDNN loads its parts by name, so the folder goes on the PATH."""
    if sys.platform != "win32":
        return
    for p in _pastas_nvidia():
        if p not in os.environ.get("PATH", ""):
            os.environ["PATH"] = p + os.pathsep + os.environ.get("PATH", "")
        try:
            os.add_dll_directory(p)
        except OSError:
            pass


def falta_na_placa():
    """The NVIDIA libraries the reviewer needs on the GPU that this computer does not have (Windows); [] = ready."""
    if sys.platform != "win32":
        return []
    pastas = _pastas_nvidia() + os.environ.get("PATH", "").split(os.pathsep)
    return [d for d in _DLLS_PLACA if not any(os.path.isfile(os.path.join(p, d)) for p in pastas if p)]


def modelo_baixado(nome=None):
    """True when the Whisper model is on this computer - by its file in the Hugging Face cache, WITHOUT importing
    faster_whisper: that import pulls PyTorch into the studio (38 libraries, 23 s on a busy PC, measured 27/set) and the
    whole screen froze behind it."""
    nome = nome or MODELO
    if os.path.isdir(nome):
        return os.path.isfile(os.path.join(nome, "model.bin"))
    raiz = os.environ.get("HUGGINGFACE_HUB_CACHE") or os.path.join(
        os.environ.get("HF_HOME") or os.path.join(os.path.expanduser("~"), ".cache", "huggingface"), "hub")
    repo = nome if "/" in nome else f"Systran/faster-whisper-{nome}"
    fotos = os.path.join(raiz, "models--" + repo.replace("/", "--"), "snapshots")
    try:
        return any(os.path.isfile(os.path.join(fotos, s, "model.bin")) for s in os.listdir(fotos))
    except OSError:
        return False


def _carrega():
    if _M["tentou"]:
        return _M["modelo"]
    _M["tentou"] = True
    modo = (os.environ.get("DG_REVISOR_VOZ") or "auto").strip().lower()
    if modo in ("0", "off", "nao", "não", "false"):
        _M["motivo"] = "desligado (DG_REVISOR_VOZ=0)"
        return None
    _prepara_placa()
    try:
        from faster_whisper import WhisperModel
        import ctranslate2
    except Exception:                                   # noqa: BLE001
        _M["motivo"] = "faster-whisper não está instalado"
        return None
    try:
        gpu = ctranslate2.get_cuda_device_count() > 0
    except Exception:                                   # noqa: BLE001
        gpu = False
    if not gpu and modo != "1":
        _M["motivo"] = "sem placa NVIDIA (DG_REVISOR_VOZ=1 liga no processador, lento)"
        return None
    nome = MODELO
    if gpu and falta_na_placa():
        _M["motivo"] = "faltam as bibliotecas da placa (" + ", ".join(falta_na_placa()) + "): rode o INSTALAR.bat"
        return None
    try:
        _M["modelo"] = WhisperModel(nome, device="cuda" if gpu else "cpu", compute_type="float16" if gpu else "int8",
                                    local_files_only=True)
    except Exception as e:                              # noqa: BLE001 - model not on this computer, or no CUDA runtime
        _M["motivo"] = f"modelo Whisper '{nome}' indisponível ({type(e).__name__})"
        _M["modelo"] = None
    return _M["modelo"]


def _ouvir_local(m, wav, lang):
    lg = fala.base(lang)
    try:
        segs, _ = m.transcribe(str(wav), language=lg, beam_size=5, temperature=0.0, vad_filter=True,
                               condition_on_previous_text=False)
    except ValueError:                                  # a language Whisper does not know: let it detect
        segs, _ = m.transcribe(str(wav), beam_size=5, temperature=0.0, vad_filter=True,
                               condition_on_previous_text=False)
    return " ".join(s.text.strip() for s in segs)


# ── the reviewer runs in ITS OWN process, with deadlines ─────────────────────────────────────────────
# Measured 27/set (PC at 100 % with other projects): loading the model on the GPU hung inside the CUDA start
# (nvcubins.bin open, 0 network) for 20+ minutes, and the narration - which asks the reviewer before the first Fish
# call - stood still with it. A hung CUDA call cannot be interrupted inside a process, so the model lives in a child
# process: no answer in time -> that process is ended and the narration goes on WITHOUT the reviewer (the reason is
# kept in motivo()). The voice never waits forever for the video card.
ESPERA_CARGA = float(os.environ.get("DG_REVISOR_ESPERA_CARGA") or 180)     # loading the model the first time
ESPERA_OUVIR = float(os.environ.get("DG_REVISOR_ESPERA_OUVIR") or 120)     # hearing one chunk
_W = {"proc": None, "fila": None, "desistiu": False}
_PREFIXO = "@@R "                                     # protocol lines (anything else a library prints is ignored)


def _leitor(p, fila):
    try:
        for linha in p.stdout:
            fila.put(linha.rstrip("\r\n"))
    except (OSError, ValueError):
        pass
    fila.put(None)


def _espera(timeout):
    """The next protocol line, None when the child ended, '' on the deadline."""
    import queue
    fim = time.time() + timeout
    while True:
        falta = fim - time.time()
        if falta <= 0:
            return ""
        try:
            linha = _W["fila"].get(timeout=falta)
        except queue.Empty:
            return ""
        if linha is None:
            return None
        if linha.startswith(_PREFIXO):
            return linha[len(_PREFIXO):]


def _desiste(motivo_):
    p = _W["proc"]
    _W.update(proc=None, desistiu=True)
    _M["motivo"] = motivo_
    if p is not None:
        try:
            import processos
            processos.encerra(p.pid, espera=5)
        except Exception:                               # noqa: BLE001
            try:
                p.kill()
            except OSError:
                pass


def _worker():
    if _W["desistiu"]:
        return None
    p = _W["proc"]
    if p is not None and p.poll() is None:
        return p
    modo = (os.environ.get("DG_REVISOR_VOZ") or "auto").strip().lower()
    if modo in ("0", "off", "nao", "não", "false"):
        _M["motivo"] = "desligado (DG_REVISOR_VOZ=0)"
        _W["desistiu"] = True
        return None
    import queue
    import subprocess
    aqui = os.path.dirname(os.path.abspath(__file__))
    p = subprocess.Popen([sys.executable, "-u", os.path.join(aqui, "revisor_voz.py"), "--servir"], cwd=aqui,
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                         encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    _W.update(proc=p, fila=queue.Queue())
    threading.Thread(target=_leitor, args=(p, _W["fila"]), daemon=True).start()   # always drained: never blocks it
    linha = _espera(ESPERA_CARGA)
    if linha == "":
        _desiste(f"a placa de vídeo não respondeu em {ESPERA_CARGA:.0f} s ao carregar o revisor: a narração seguiu sem ele")
        return None
    if not linha or not linha.startswith("PRONTO ok"):
        _desiste((linha or "")[len("PRONTO nao "):].strip() or "o revisor não abriu")
        return None
    return p


def ativo():
    with _LOCK:
        return _worker() is not None


def motivo():
    return _M["motivo"]


def ouvir(wav, lang):
    """What the voice said (one chunk at a time: the GPU is shared). Raises when the reviewer stops answering: the
    caller (fish.pedaco) then goes on without it."""
    with _LOCK:
        p = _worker()
        if p is None:
            return ""
        try:
            p.stdin.write(json.dumps({"wav": str(wav), "lang": lang}) + "\n")
            p.stdin.flush()
        except (OSError, ValueError):
            _desiste("o revisor fechou sozinho")
            raise RuntimeError("o revisor fechou sozinho")
        linha = _espera(ESPERA_OUVIR)
        if not linha:
            _desiste(f"o revisor não respondeu em {ESPERA_OUVIR:.0f} s: a narração seguiu sem ele")
            raise RuntimeError("o revisor não respondeu a tempo")
        d = json.loads(linha)
        if d.get("erro"):
            raise RuntimeError(d["erro"])
        return d.get("texto") or ""


def _servir():
    """The child: loads the model once, then hears one chunk per line of stdin until the parent closes it."""
    m = _carrega()
    print(_PREFIXO + ("PRONTO ok" if m is not None else "PRONTO nao " + _M["motivo"]), flush=True)
    if m is None:
        return
    for linha in sys.stdin:
        try:
            d = json.loads(linha)
            txt = _ouvir_local(m, d["wav"], d.get("lang") or "pt")
            print(_PREFIXO + json.dumps({"texto": txt}, ensure_ascii=False), flush=True)
        except Exception as e:                          # noqa: BLE001
            print(_PREFIXO + json.dumps({"erro": f"{type(e).__name__}: {str(e)[:200]}"}), flush=True)


def _parecido(a, b, limite, lang=None):
    """Two real number words never 'look alike': "duzentos" and "cento" are 1250 and 1150 (measured 26/set: a take
    said 1150 and the loose check let it pass). Only a word that is not a number ("dezentos") gets the benefit."""
    if lang and a != b and fala.e_numero(a, lang) and fala.e_numero(b, lang):
        return False
    return difflib.SequenceMatcher(None, a, b).ratio() >= limite


def confere(esperado, ouvido, lang):
    """The real slips between what had to be said and what was heard (both in spoken form)."""
    a, b = fala.forma_falada(esperado, lang), fala.forma_falada(ouvido, lang)
    if not a:
        return []
    if not b:
        return [{"esperado": " ".join(a[:12]), "ouvido": "(nada)"}]
    probs = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        A, B = a[i1:i2], b[j1:j2]
        if op == "insert" and (i1 == 0 or i1 == len(a)):
            continue                                   # Whisper invents at the edges ("Legendas pela comunidade...")
        numeros = [t for t in A + B if fala.e_numero(t, lang)]
        if A and B and not numeros and _parecido("".join(A), "".join(B), 0.8):
            continue                                   # a word split, joined or spelled differently
        if op == "replace" and len(A) == len(B) and all(_parecido(x, y, 0.5, lang) for x, y in zip(A, B)):
            continue                                   # foreign names, plurals: "moai"/"muay", "pedra"/"pedras"
        if op == "replace" and len(A) == len(B) == 1 and min(len(A[0]), len(B[0])) <= 3 and not numeros:
            continue                                   # "as"/"a", "de"/"do": Whisper's small words (never a number)
        if op in ("delete", "insert") and len(A + B) == 1 and len((A + B)[0]) <= 3 and \
                (not numeros or (A + B)[0] in _CONECTORES):
            continue                                   # one small word dropped/added by Whisper ("mil" is not small)
        probs.append({"esperado": " ".join(a[max(0, i1 - 2):i2 + 1]) or "(nada)",
                      "ouvido": " ".join(b[max(0, j1 - 2):j2 + 1]) or "(nada)"})
    return probs


if __name__ == "__main__" and "--servir" in sys.argv:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:                                   # noqa: BLE001
        pass
    _servir()
