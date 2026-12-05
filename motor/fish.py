# -*- coding: utf-8 -*-
"""fish.py - the narration through the Fish Audio API, with the time of every spoken word (they drive the cuts, the
captions and the pieces). Our own client: standard library only; the keys are read from the environment, never printed.

    pedaco(texto, n, voz, pasta, lang=None)  -> (wav, [{"word", "start", "end"}])   one chunk of the narration
    teste(voz, texto, chave=None, lang=None) -> mp3 bytes                          the "test voice" button
    duracao(wav)                             -> seconds
    fluxos_max()                             -> how many chunks may run at once (motor.voice sizes its pool with it)
    sonda(chave)                             -> {"status": ok|invalida|sem_credito|limite|erro, "credito", "msg"}

The best of two worlds (A/B measured 26/set, same voice/key/model, heard back by Whisper):
  * the ROUTE is the studio's: /v1/tts/stream/with-timestamp, WAV 44.1 kHz, a real time for every word (4267/4281 words
    on a 27-min video); the lab's /v1/tts MP3 has no word times, and the video needs them.
  * the TEXT is the lab's, per language (fala.preparar): without it "800 d.C." was read letter by letter 2/2; the lab's old
    money rule said "R$ 1,5 milhão" wrong 2/2 - fixed there.
  * the ROBUSTNESS is the lab's: several keys in rotation (FISH_API_KEYS or FISH_API_KEY, comma separated); a key that
    answers 429/5xx rests 20 s; 401/402/403 leaves the rotation for this run; when none is left -> "Fish recusou (...)".
    An AIMD gate (lab 22/set: 3 flows per key, +0.4 per success, x0.55 per 429) decides how many chunks run at once.
And what neither covered:
  * every chunk is checked before it counts: the WAV reads, its length is 40 %..250 % of what the text needs, the word
    times cover >= 85 % of the words, and no hole of silence > 4 s sits inside; a bad take is made again;
  * revisor_voz (faster-whisper, when this computer has it) hears the chunk: a real slip -> made again, best of 3 takes;
  * the cache knows what made it (parteNNN.meta.json: text, voice, model, speed, emotion, text rules): change the voice
    or the text of a resumed project and that chunk is made again (it used to reuse the old voice). Caches from before
    (no meta) are kept as they are.
Settings: FISH_MODELO (s2.1-pro-free) · FISH_VELOCIDADE (0.9: the studio's pace, 28/set) · FISH_EMOCAO (a Fish mark for the whole video, one of
fala.MARCAS, e.g. "relaxed") · FISH_FLUXOS_MAX (max flows) · FISH_TEMPERATURA / FISH_TOP_P (only when set) ·
CADERNO_LANG (the language).
A blank line between blocks becomes Fish's pause mark: a clean, steady pause (a bare blank line made the voice invent a
syllable now and then).
"""
import base64
import hashlib
import json
import os
import re
import struct
import threading
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path

import fala

URL_TS = "https://api.fish.audio/v1/tts/stream/with-timestamp"   # audio + word timings, streamed (server-sent events)
URL_TTS = "https://api.fish.audio/v1/tts"
URL_CREDITO = "https://api.fish.audio/wallet/self/api-credit"
MODELO = os.environ.get("FISH_MODELO", "s2.1-pro-free")          # goes in the "model" header
TAXA = 44100
PAUSA = "[long-break]"
RX_MARCA = re.compile(r"^\s*\[[^\]]*\]\s*$")
CPS = 15.0                  # characters per second of narration at 1.0x (measured 26/set: 1 300 chars -> 82-86 s)
POR_CHAVE = 3               # flows per key (lab 22/set, 60k chars, 4 keys: 8 -> 225 s, 12 -> 179 s, 16 -> 175 s)
ESFRIA_S = 20               # a key that answered 429/5xx rests this long
BURACO_S = 4.0              # a silence longer than this between two words = a broken take
COBERTURA_MIN = 0.85        # word times must cover this share of the words (measured: 99 %)
TOMADAS_REVISOR = 3         # takes when the reviewer hears a slip (the best one stays)


class SemChave(RuntimeError):
    pass


class _ErroLimite(Exception):       # 429 / 5xx: rest the key, try another
    pass


class _ErroChaveMorta(Exception):   # 401 / 402 / 403: out of the rotation
    pass


class _ErroAudio(Exception):        # the take came back wrong (short, long, no times, holes)
    pass


# ── keys ────────────────────────────────────────────────────────────────────────────────────────────
def _lista(chaves):
    if isinstance(chaves, (list, tuple)):
        itens = chaves
    else:
        itens = re.split(r"[\s,;]+", chaves or "")
    out = []
    for k in itens:
        k = (k or "").strip()
        if k and k not in out:
            out.append(k)
    return out


class _Pool:
    """Round robin over the live keys; a resting key is skipped; a dead key never comes back in this run."""

    def __init__(self, chaves):
        self.k = _lista(chaves)
        self.mortas, self.frio, self.i = {}, {}, 0
        self.lock = threading.Lock()

    def vivas(self):
        return [k for k in self.k if k not in self.mortas]

    def proxima(self):
        with self.lock:
            vivas = self.vivas()
            if not vivas:
                return None
            agora = time.time()
            for _ in range(len(vivas)):
                k = vivas[self.i % len(vivas)]
                self.i += 1
                if self.frio.get(k, 0) <= agora:
                    return k
            return min(vivas, key=lambda k: self.frio.get(k, 0))   # all resting: the one that wakes first

    def esfriar(self, k, s=ESFRIA_S):
        with self.lock:
            self.frio[k] = time.time() + s

    def matar(self, k, motivo):
        with self.lock:
            self.mortas[k] = motivo

    def resumo_mortas(self):
        return "; ".join(f"{_mascara(k)}: {m}" for k, m in self.mortas.items())


def _mascara(k):
    return (k[:4] + "…" + k[-4:]) if len(k) > 10 else "****"


_POOL = {"pool": None, "fonte": None}
_PLOCK = threading.Lock()


def _pool():
    fonte = os.environ.get("FISH_API_KEYS") or os.environ.get("FISH_API_KEY") or ""
    with _PLOCK:
        if _POOL["pool"] is None or _POOL["fonte"] != fonte:
            _POOL["pool"], _POOL["fonte"] = _Pool(fonte), fonte
        return _POOL["pool"]


def chave():
    """The first live key (kept for old callers). Raises SemChave when there is none."""
    k = _pool().proxima()
    if not k:
        raise SemChave("falta a chave do Fish Audio (aba Chaves do estudio)")
    return k


def _sem_segredo(txt, pool=None):
    """No key ever leaves in a message."""
    txt = str(txt or "")
    for k in (pool or _pool()).k:
        if k:
            txt = txt.replace(k, _mascara(k))
    return txt


# ── concurrency (AIMD) ──────────────────────────────────────────────────────────────────────────────
def _limites(nk):
    teto = int(os.environ.get("FISH_FLUXOS_MAX") or 0) or 99
    cmax = max(1, min(teto, max(3, nk * POR_CHAVE)))
    cmin = min(2, cmax)
    return min(cmax, max(cmin, nk * 2)), cmin, cmax


class _Gate:
    def __init__(self, nk):
        ini, self.lo, self.hi = _limites(nk)
        self.n, self.em_uso = float(ini), 0
        self.cv = threading.Condition()

    def entra(self):
        with self.cv:
            while self.em_uso >= max(1, int(self.n)):
                self.cv.wait(0.3)
            self.em_uso += 1

    def sai(self, resultado):
        with self.cv:
            self.em_uso -= 1
            if resultado == "ok":
                self.n = min(self.hi, self.n + 0.4)
            elif resultado == "limite":
                self.n = max(self.lo, self.n * 0.55)
            self.cv.notify_all()


_GATE = {"gate": None, "nk": None}


def _gate():
    nk = max(1, len(_pool().vivas()) or len(_pool().k))
    with _PLOCK:
        if _GATE["gate"] is None or _GATE["nk"] != nk:
            _GATE["gate"], _GATE["nk"] = _Gate(nk), nk
        return _GATE["gate"]


def fluxos_max():
    return _limites(max(1, len(_pool().k)))[2]


# ── requests ────────────────────────────────────────────────────────────────────────────────────────
def com_pausas(texto):
    """Paragraphs -> the pause mark; a line break inside a sentence -> a space. No newline goes to Fish."""
    t = (texto or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    t = re.sub(r"[ \t]*\n[ \t]*(?:\n[ \t]*)+", f" {PAUSA} ", t)
    t = re.sub(r"(?<=[.!?…:;\"”»)\]])[ \t]*\n[ \t]*", f" {PAUSA} ", t)
    t = re.sub(r"[ \t]*\n[ \t]*", " ", t)
    t = re.sub(r"(?:\s*" + re.escape(PAUSA) + r"\s*){2,}", f" {PAUSA} ", t)
    return re.sub(r"[ \t]{2,}", " ", t).strip()


def velocidade():
    """The narration pace for EVERY voice: 0.9 (the owner, 28/set: "a velocidade da narração em 0.9 ao invés de 1, para
    qualquer voz"). FISH_VELOCIDADE overrides. The same number goes to Fish, to the take-length check and to the cache
    key (a resumed video never mixes 1.0 and 0.9 takes)."""
    try:
        return max(0.5, min(2.0, float(os.environ.get("FISH_VELOCIDADE") or 0.9)))
    except ValueError:
        return 0.9


def _normaliza(lang=None):
    """Fish's own text normalizer is for English and Chinese only ("improving stability for numbers"); on Portuguese it
    can read "2.750" the English way (a decimal) - v21, measured. fala.preparar does that job, so it is on only for
    English. FISH_NORMALIZE=1/0 overrides (tests)."""
    forca = os.environ.get("FISH_NORMALIZE")
    if forca in ("0", "1"):
        return forca == "1"
    return fala.base(lang or os.environ.get("CADERNO_LANG") or "en") == "en"


def _corpo(texto, voz, formato="wav", lang=None):
    c = {"text": texto, "format": formato, "reference_id": voz, "chunk_length": 300, "normalize": _normaliza(lang),
         "prosody": {"speed": velocidade(), "volume": 0}}
    if formato == "wav":
        c["sample_rate"] = TAXA
    else:
        c["mp3_bitrate"] = 128
    for env, campo in (("FISH_TEMPERATURA", "temperature"), ("FISH_TOP_P", "top_p")):
        if os.environ.get(env):
            c[campo] = float(os.environ[env])
    if not voz:
        c.pop("reference_id")
    return c


def _pedido(url, corpo, timeout, k):
    req = urllib.request.Request(url, data=json.dumps(corpo).encode("utf-8"), method="POST", headers={
        "Authorization": "Bearer " + k, "Content-Type": "application/json", "model": MODELO})
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        corpo_err = ""
        try:
            corpo_err = e.read().decode("utf-8", "replace")[:160]
        except Exception:                               # noqa: BLE001
            pass
        msg = _sem_segredo(f"HTTP {e.code} {corpo_err}".strip())
        if e.code in (401, 402, 403):
            raise _ErroChaveMorta(msg) from None
        if e.code == 429 or e.code >= 500:
            raise _ErroLimite(msg) from None
        raise RuntimeError(msg) from None


def _erro(e):
    """A short reason, without any key."""
    return _sem_segredo(f"{type(e).__name__}: {str(e)[:200]}")


def _pcm_do_wav(b):
    """A streamed WAV has wrong sizes in its header: read the format, take everything after 'data' as samples."""
    if b[:4] != b"RIFF" or b[8:12] != b"WAVE":
        return None
    pos, fmt = 12, None
    while pos + 8 <= len(b):
        cid, tam = b[pos:pos + 4], struct.unpack("<I", b[pos + 4:pos + 8])[0]
        if cid == b"fmt ":
            fmt = struct.unpack("<HHIIHH", b[pos + 8:pos + 24])
        elif cid == b"data":
            return fmt, b[pos + 8:]
        if tam == 0 or tam > len(b):
            break
        pos += 8 + tam + (tam & 1)
    return None


def _dur_bytes(audio):
    got = _pcm_do_wav(audio)
    if not got or not got[0]:
        return None
    (_, canais, taxa, _, _, bits), pcm = got
    q = canais * bits // 8
    return (len(pcm) // q) / float(taxa) if q and taxa else None


def _grava_wav(audio, destino):
    got = _pcm_do_wav(audio)
    if not got or not got[0]:
        Path(destino).write_bytes(audio)                  # not a WAV we can read: keep it as it came (ffmpeg reads it)
        return
    (_, canais, taxa, _, _, bits), pcm = got
    pcm = pcm[:len(pcm) - len(pcm) % (canais * bits // 8)]
    with wave.open(str(destino), "wb") as w:
        w.setnchannels(canais)
        w.setsampwidth(bits // 8)
        w.setframerate(taxa)
        w.writeframes(pcm)


def _com_tempos(texto, voz, k, timeout=300):
    partes, alin, ordem = [], {}, []
    with _pedido(URL_TS, _corpo(com_pausas(texto), voz), timeout, k) as r:
        for linha in r:
            linha = linha.decode("utf-8", "replace").strip()
            if not linha:
                continue
            carga = linha[5:].strip() if linha.startswith("data:") else linha
            if carga in ("", "[DONE]"):
                continue
            try:
                d = json.loads(carga)
            except ValueError:
                continue
            if not isinstance(d, dict):
                continue
            if d.get("audio_base64"):
                partes.append(base64.b64decode(d["audio_base64"]))
            al = d.get("alignment")
            if isinstance(al, dict) and al.get("segments"):
                seq = d.get("chunk_seq", 0)
                if seq not in alin:
                    ordem.append(seq)
                alin[seq] = (al["segments"], float(d.get("chunk_audio_offset_sec") or 0))   # the last event is the fullest
    palavras = []
    for seq in ordem:
        segs, off = alin[seq]
        for s in segs:
            tok = str((s or {}).get("text", "")).strip()
            if tok and not RX_MARCA.match(tok) and not fala.e_marca(tok):
                try:
                    palavras.append({"word": tok, "start": float(s["start"]) + off, "end": float(s["end"]) + off})
                except (KeyError, TypeError, ValueError):
                    pass
    palavras.sort(key=lambda w: (w["start"], w["end"]))
    return b"".join(partes), palavras


def _sem_tempos(texto, voz, k, timeout=300):
    with _pedido(URL_TTS, _corpo(com_pausas(texto), voz), timeout, k) as r:
        return r.read()


def duracao(wav):
    try:
        with wave.open(str(wav), "rb") as w:
            return w.getnframes() / float(w.getframerate())
    except Exception:                                       # noqa: BLE001
        import subprocess
        import base
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(wav)],
                             capture_output=True, text=True).stdout
        return base.duracao_ffprobe(out)


def _estimadas(texto, dur):
    """No timings from Fish: each word gets a slice of the chunk proportional to its length."""
    toks = [t for t in texto.split() if not RX_MARCA.match(t) and not fala.e_marca(t)]
    peso = [len(t) + 2 for t in toks]
    total, t, out = float(sum(peso)) or 1.0, 0.0, []
    for tok, p in zip(toks, peso):
        d = dur * p / total
        out.append({"word": tok, "start": round(t, 3), "end": round(t + d * .9, 3)})
        t += d
    return out


def _limpa(palavras, dur):
    ult, out = 0.0, []
    for w in palavras:
        s, e = max(ult, round(w["start"], 3)), round(w["end"], 3)
        e = min(max(e, s), dur) if dur else max(e, s)
        out.append({"word": w["word"], "start": s, "end": e})
        ult = e
    return out


# ── one take, checked ───────────────────────────────────────────────────────────────────────────────
def _confere_tomada(enviado, audio, palavras):
    """Why this take is wrong ("" = it is fine): it must read, fit the text's length, carry the word times, no holes."""
    dur = _dur_bytes(audio)
    if not dur:
        return "o áudio veio ilegível"
    chars = len(re.sub(r"\[[^\]]*\]|\([^)]*\)", "", enviado))
    esperado = chars / (CPS * velocidade())
    if chars >= 120 and dur < 0.4 * esperado:
        return f"áudio curto demais ({dur:.0f}s para ~{esperado:.0f}s de texto): cortado no meio"
    if dur > 2.5 * esperado + 3:
        return f"áudio longo demais ({dur:.0f}s para ~{esperado:.0f}s de texto): a voz se repetiu ou inventou"
    toks = [t for t in com_pausas(enviado).split() if not fala.e_marca(t)]
    if palavras and toks and len(palavras) < COBERTURA_MIN * len(toks):
        return f"tempos das palavras incompletos ({len(palavras)}/{len(toks)})"
    for a, b in zip(palavras, palavras[1:]):
        if b["start"] - a["end"] > BURACO_S:
            return f"silêncio de {b['start'] - a['end']:.1f}s no meio da fala"
    return ""


def _gera(enviado, voz, n, log):
    """One good take: key rotation, the gate, retries. The plain route (no word times) is the last resort."""
    pool, gate = _pool(), _gate()
    if not pool.k:
        raise SemChave("falta a chave do Fish Audio (aba Chaves do estudio)")
    tentativas = max(6, 3 * len(pool.k))
    ultimo = ""
    for t in range(tentativas):
        k = pool.proxima()
        if k is None:
            raise RuntimeError(f"Fish recusou (nenhuma chave viva: {pool.resumo_mortas()})")
        gate.entra()
        res = "neutro"
        try:
            audio, palavras = _com_tempos(enviado, voz, k)
            motivo = _confere_tomada(enviado, audio, palavras)
            if motivo:
                raise _ErroAudio(motivo)
            res = "ok"
            return audio, palavras
        except _ErroLimite as e:
            res, ultimo = "limite", str(e)
            pool.esfriar(k)
            log(f"  voz parte {n}: {_mascara(k)} no limite ({str(e)[:40]}), esfria {ESFRIA_S}s")
            time.sleep(min(1.5 * (t + 1), 10))
        except _ErroChaveMorta as e:
            ultimo = str(e)
            pool.matar(k, str(e)[:60])
            log(f"  voz parte {n}: chave {_mascara(k)} saiu do rodízio ({str(e)[:60]})")
        except _ErroAudio as e:
            ultimo = str(e)
            log(f"  voz parte {n}: tomada ruim, refazendo — {e}")
            time.sleep(1)
        except SemChave:
            raise
        except Exception as e:                              # noqa: BLE001 - network: wait and try again
            ultimo = _erro(e)
            time.sleep(min(2 * (t + 1), 10))
        finally:
            gate.sai(res)
    for t in range(3):                                      # last resort: the audio without word times
        k = pool.proxima()
        if k is None:
            break
        try:
            audio = _sem_tempos(enviado, voz, k)
            if _dur_bytes(audio):
                log(f"  voz parte {n}: sem os tempos do Fish, tempos estimados")
                return audio, []
        except _ErroChaveMorta as e:
            pool.matar(k, str(e)[:60])
        except Exception as e:                              # noqa: BLE001
            ultimo = _erro(e)
        time.sleep(2 * (t + 1))
    if not pool.vivas():
        raise RuntimeError(f"Fish recusou (nenhuma chave viva: {pool.resumo_mortas()})")
    raise RuntimeError(f"Fish não respondeu na parte {n} ({ultimo})")


def _hash(enviado, voz):
    base = "|".join([enviado, voz or "", MODELO, str(velocidade()),
                     os.environ.get("FISH_TEMPERATURA", ""), os.environ.get("FISH_TOP_P", ""), fala.VERSAO])
    return hashlib.sha1(base.encode("utf-8")).hexdigest()[:16]


def _revisor():
    try:
        import revisor_voz
        return revisor_voz if revisor_voz.ativo() else None
    except Exception:                                       # noqa: BLE001
        return None


def pedaco(texto, n, voz, pasta, tentativas=None, log=print, lang=None):
    """One chunk -> (wav, words). Word times from Fish; every take checked; the reviewer hears it when it can."""
    lang = lang or os.environ.get("CADERNO_LANG") or "en"
    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    wav, js, meta_f = pasta / f"parte{n:03d}.wav", pasta / f"parte{n:03d}.json", pasta / f"parte{n:03d}.meta.json"
    falar = fala.preparar(texto, lang)
    emo = (os.environ.get("FISH_EMOCAO") or "").strip().strip("()")
    enviado = f"({emo}) {falar}" if emo else falar
    h = _hash(enviado, voz)
    if wav.exists() and js.exists():
        meta = None
        try:
            meta = json.loads(meta_f.read_text(encoding="utf-8")) if meta_f.exists() else None
        except ValueError:
            meta = None
        if meta is None or meta.get("hash") == h:           # an old cache (no meta) is trusted as before
            return wav, json.loads(js.read_text(encoding="utf-8"))
        log(f"  voz parte {n}: o texto ou a voz mudou desde a última vez, refazendo")
    rev = _revisor()
    tomadas = TOMADAS_REVISOR if rev else 1
    melhor = None
    for tomada in range(1, tomadas + 1):
        audio, palavras = _gera(enviado, voz, n, log)
        problemas = []
        if rev:
            tmp = pasta / f"parte{n:03d}.ouvir.wav"
            _grava_wav(audio, tmp)
            try:
                problemas = rev.confere(falar, rev.ouvir(tmp, lang), lang)
            except Exception as e:                          # noqa: BLE001 - the reviewer never stops the narration
                log(f"  voz parte {n}: revisor indisponível ({type(e).__name__}); segue sem ele")
                rev, problemas = None, []
            finally:
                try:
                    tmp.unlink()
                except OSError:
                    pass
        if melhor is None or len(problemas) < len(melhor[2]):
            melhor = (audio, palavras, problemas)
        if not problemas:
            break
        p = problemas[0]
        log(f"  voz parte {n}: ouvi \"{p['ouvido']}\" onde era \"{p['esperado']}\""
            + (f" (+{len(problemas) - 1})" if len(problemas) > 1 else "")
            + (f" → refazendo ({tomada}/{tomadas - 1})" if tomada < tomadas else " → fica a melhor tomada"))
    audio, palavras, problemas = melhor
    _grava_wav(audio, wav)
    dur = duracao(wav)
    if not palavras:
        palavras = _estimadas(falar, dur)
    palavras = _limpa(palavras, dur)
    js.write_text(json.dumps(palavras, ensure_ascii=False), encoding="utf-8")
    meta_f.write_text(json.dumps({"hash": h, "voz": voz, "modelo": MODELO, "lang": lang, "revisado": bool(rev),
                                  "problemas": problemas, "fala": fala.VERSAO}, ensure_ascii=False, indent=1),
                      encoding="utf-8")
    return wav, palavras


def teste(voz, texto="This is how the narration of your documentary will sound.", timeout=60, chave=None, lang=None):
    """A short sample in MP3 for the studio's test button (any live key of the list)."""
    pool = _Pool(chave) if chave else _pool()
    corpo = _corpo(fala.preparar(texto[:300], lang or "auto"), voz, "mp3", lang=lang)
    ultimo = "sem chave do Fish"
    for _ in range(max(1, len(pool.k))):
        k = pool.proxima()
        if not k:
            break
        try:
            with _pedido(URL_TTS, corpo, timeout, k) as r:
                return r.read()
        except _ErroChaveMorta as e:
            pool.matar(k, str(e))
            ultimo = f"Fish recusou ({_sem_segredo(e, pool)})"
        except Exception as e:                              # noqa: BLE001
            ultimo = _sem_segredo(e, pool)
    raise RuntimeError(ultimo)


def sonda(chave_unica, timeout=40):
    """The real probe of ONE key (lab testar_chave): its credit and a one-word take on the model."""
    res = {"chave": _mascara(chave_unica), "status": "erro", "credito": None, "msg": ""}
    try:
        req = urllib.request.Request(URL_CREDITO, headers={"Authorization": "Bearer " + chave_unica})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            res["credito"] = float(json.loads(r.read().decode("utf-8")).get("credit") or 0)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            return dict(res, status="invalida", msg=f"HTTP {e.code}: chave inválida")
    except Exception as e:                                  # noqa: BLE001
        return dict(res, msg=f"rede: {type(e).__name__}")
    t0 = time.time()
    try:
        with _pedido(URL_TTS, _corpo("Teste.", "", "mp3"), timeout, chave_unica) as r:
            ok = len(r.read()) > 800
        return dict(res, status="ok" if ok else "erro", msg=f"{MODELO} OK · {time.time() - t0:.1f}s" if ok else "sem áudio")
    except _ErroChaveMorta as e:
        return dict(res, status="sem_credito" if "402" in str(e) else "invalida", msg=str(e)[:80])
    except _ErroLimite as e:
        return dict(res, status="limite", msg=str(e)[:80])
    except Exception as e:                                  # noqa: BLE001
        return dict(res, msg=_sem_segredo(e)[:80])
