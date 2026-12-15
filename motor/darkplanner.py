# -*- coding: utf-8 -*-
"""darkplanner.py - the narration through the DarkPlanner audio API, chosen in the style (Fish stays the default).

    pedaco(texto, n, voz, pasta, log, lang) -> (wav, [{"word", "start", "end"}])     the same contract as fish.pedaco
    vozes(chave)    -> [{"id", "nome", "genero", "amostra"}]
    limite_chars()  -> characters one audio may have on this plan (/usage)

The word times come from srtsyncpalavra.srt asked with one word per line. Every generated audio counts against the plan's
daily limit, so the whole narration goes as one audio whenever the plan allows it, and the job id is saved BEFORE waiting:
a resumed video picks up the same job instead of paying for another. The key is only sent to the API's own host and never
goes into a message.
"""
import hashlib
import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import fala
import fish

API = (os.environ.get("DARKPLANNER_API_BASE") or "https://app.darkplanner.com.br/api/v1/audio").rstrip("/")
UA = "DocGeralStudio/1"
POLL_S, ESPERA_MAX_S = 5.0, 3600
LIMITE_SEM_RESPOSTA = 150_000                         # Mac (17/nov): plano do aluno aceita até 150 mil caracteres por áudio


class ErroDP(RuntimeError):
    """A failure with a message the student can act on (never holds the key)."""


def _chave():
    k = re.split(r"[\s,;]+", (os.environ.get("DARKPLANNER_API_KEY") or "").strip())[0]
    if not k:
        raise ErroDP("falta a chave do DarkPlanner (Configurações › Chaves)")
    return k


def _motivo(st, corpo):
    try:
        d = json.loads(corpo)
        msg = str(d.get("error") or d.get("message") or d.get("detail") or "")[:160]
    except (ValueError, AttributeError):
        msg = ""
    fixo = {401: "o DarkPlanner recusou a chave (inválida ou revogada)",
            403: "o DarkPlanner recusou o acesso (plano sem API, assinatura inativa ou limite de IPs)",
            404: "o DarkPlanner não achou esse áudio", 429: "o DarkPlanner está no limite (por minuto ou do dia)"}.get(st, f"o DarkPlanner respondeu {st}")
    return f"{fixo}: {msg}" if msg else fixo


def _pede(caminho, chave, corpo=None, timeout=60, tentativas=6, log=print):
    """JSON from the API. 429 and 5xx wait (Retry-After when it comes) and try again; a refusal raises ErroDP at once."""
    url = f"{API}{caminho}"
    dados = json.dumps(corpo).encode("utf-8") if corpo is not None else None
    cab = {"X-API-Key": chave, "User-Agent": UA, "Accept": "application/json"}
    if dados:
        cab["Content-Type"] = "application/json"
    ultimo = ""
    for i in range(tentativas):
        espera = 5.0 * (i + 1)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=dados, headers=cab), timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            texto = e.read(4000).decode("utf-8", "replace").replace(chave, "***")
            ultimo = _motivo(e.code, texto)
            if e.code not in (429, 500, 502, 503, 504):
                raise ErroDP(ultimo) from None
            try:
                espera = max(espera, min(300.0, float(e.headers.get("Retry-After") or 0)))
            except ValueError:
                pass
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
            ultimo = f"sem resposta do DarkPlanner ({type(e).__name__})"
        if i < tentativas - 1:
            log(f"  [darkplanner] {ultimo}; tento de novo em {espera:.0f} s")
            time.sleep(espera)
    raise ErroDP(ultimo)


def _baixa(url, destino, chave):
    url = urllib.parse.urljoin(API + "/", url)
    cab = {"User-Agent": UA}
    if urllib.parse.urlparse(url).hostname == urllib.parse.urlparse(API).hostname:
        cab["X-API-Key"] = chave
    parcial = Path(str(destino) + ".parcial")
    for i in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=cab), timeout=300) as r, open(parcial, "wb") as f:
                while True:
                    bloco = r.read(1 << 20)
                    if not bloco:
                        break
                    f.write(bloco)
            os.replace(parcial, destino)
            return
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            if isinstance(e, urllib.error.HTTPError) and e.code in (403, 404, 410):   # 7/dez: o arquivo nao existe no CDN
                raise ErroDP(f"o DarkPlanner não tem esse arquivo (HTTP {e.code})") from None
            if i == 3:
                raise ErroDP(f"não consegui baixar o áudio do DarkPlanner ({type(e).__name__})") from None
            time.sleep(5.0 * (i + 1))


def vozes(chave=None):
    d = _pede("/voices", chave or _chave(), timeout=25, tentativas=2)
    lista = d.get("voices") if isinstance(d, dict) else d
    def info(v, k):
        vi = v.get("voice_info") if isinstance(v.get("voice_info"), dict) else {}
        val = vi.get(k) or v.get(k) or ""
        return str(val).strip().lower()
    def eh_multilingue(v):
        """Detecta se a voz é multilíngue pela API do DarkPlanner/ElevenLabs."""
        lang = info(v, "language")
        # multilíngue pode vir como "multilingual", "multi", lista, ou vazio
        if not lang:
            return True  # sem idioma = assume que fala tudo
        lang = str(lang).lower()
        if lang in ("multilingual", "multi", "todos", "all"):
            return True
        # se vier como lista/array serializado
        if lang.startswith("[") or "," in lang:
            return True
        return False
    return [{"id": str(v.get("id")), "nome": str(v.get("name") or v.get("id")), "genero": str(v.get("gender") or ""),
             "amostra": str(v.get("preview_url") or ""), "provedor": str(v.get("provider") or ""),
             "idioma": info(v, "language")[:2], "sotaque": info(v, "accent"),
             "multilingue": eh_multilingue(v)}
            for v in (lista or []) if isinstance(v, dict) and v.get("id")]


NOMES_IDIOMA = {"pt": "português", "en": "inglês", "es": "espanhol", "fr": "francês", "de": "alemão", "it": "italiano",
                "cs": "tcheco", "pl": "polonês", "ja": "japonês", "ko": "coreano", "hi": "hindi", "ru": "russo"}


def confere_idioma(voz, lang, chave):
    """Mac (13/nov): the voice must be of the script's language. ElevenLabs voices read any language, but a voice made
    for another one slides into it (the "3 cidades" test: a Québec French voice read Portuguese and came out French).
    Raises ErroDP BEFORE the audio is asked for (nothing charged). DG_VOZ_QUALQUER_IDIOMA=1 lets it through."""
    if os.environ.get("DG_VOZ_QUALQUER_IDIOMA") == "1" or not lang:
        return
    try:
        v = next((x for x in vozes(chave) if x["id"] == voz), None)
    except ErroDP:
        return                                         # no list now: the audio goes on as before
    if not v or not v.get("idioma") or v["idioma"] == lang[:2] or v.get("multilingue"):
        return
    nome = lambda c: NOMES_IDIOMA.get(c, c)            # noqa: E731
    raise ErroDP(f"a voz «{v['nome']}» é uma voz em {nome(v['idioma'])}"
                 + (f" (sotaque {v['sotaque']})" if v.get("sotaque") else "")
                 + f" e o roteiro está em {nome(lang[:2])}: ela sairia com o idioma errado. Escolha uma voz em "
                 f"{nome(lang[:2])} em Áudio › Biblioteca de vozes › DarkPlanner (nada foi cobrado).")


def favoritas(chave=None):
    """The ids of the voices marked as favorites on the DarkPlanner site. They only sort the list: no answer = no favorites."""
    try:
        d = _pede("/favorites", chave or _chave(), timeout=25, tentativas=1)
        return [str(f.get("voice_id")) for f in (d.get("favorites") or []) if isinstance(f, dict) and f.get("voice_id")]
    except ErroDP:
        return []


def limite_chars():
    try:
        return int(_pede("/usage", _chave(), timeout=25, tentativas=2).get("max_characters_per_audio") or LIMITE_SEM_RESPOSTA)
    except (ErroDP, TypeError, ValueError):
        return LIMITE_SEM_RESPOSTA


def com_pausas(texto, marca=""):
    """14/dez: sem <break> - a voz pausa sozinha na pontuacao (a tag entre cada bloco somava 17% de silencio).
    `marca` so para reconhecer audio ja pago com a regra antiga."""
    t = fish.com_pausas(texto).replace(fish.PAUSA, marca or " ")
    return re.sub(r"[ \t]{2,}", " ", t).strip()


def _segundos(t):
    h, m, s = t.strip().replace(",", ".").split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


VOZ_F0_CACHE = Path(__file__).resolve().parent.parent / "dados" / "cache_vozes" / "dp_f0.json"


def _f0(arquivo, ini=0.0, dur=90.0):
    """Tom mediano da voz (Hz) por autocorrelacao, so nos trechos com som. 0 = nao deu para medir."""
    import numpy as np
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(ini), "-t", str(dur), "-i", str(arquivo), "-ac", "1",
                        "-ar", "16000", "-f", "s16le", "-"], capture_output=True)
    x = np.frombuffer(r.stdout, np.int16).astype(float)
    sr, n, fs = 16000, 640, []
    lo, hi = sr // 300, sr // 60
    for i in range(0, len(x) - n, n):
        q = x[i:i + n]
        if np.sqrt((q ** 2).mean()) < 800:
            continue
        q = q - q.mean()
        c = np.correlate(q, q, "full")[n - 1:]
        k = lo + int(np.argmax(c[lo:hi]))
        if c[k] > 0.4 * c[0]:
            fs.append(sr / k)
    return float(np.median(fs)) if len(fs) >= 40 else 0.0


def confere_voz(mp3, voz, log=print):
    """7/dez: compara o tom do audio entregue com a AMOSTRA oficial da voz (preview do DarkPlanner).
    Fora de 0,72x..1,38x = outra voz (musica de fundo sobe ~20%). Sem amostra ou sem medida = passa (nunca trava por falta de dado)."""
    if os.environ.get("DG_DP_CONFERE_VOZ", "1") == "0" or not voz:
        return True, 0.0, 0.0
    try:
        cache = json.loads(VOZ_F0_CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    ref = float(cache.get(voz) or 0)
    if not ref:
        try:
            import tempfile
            with tempfile.TemporaryDirectory() as tmp:
                a = Path(tmp) / "prev.mp3"
                with urllib.request.urlopen(urllib.request.Request(
                        f"https://audio.darkplanner.com.br/api/voices/{urllib.parse.quote(voz)}/preview",
                        headers={"User-Agent": UA}), timeout=30) as r:
                    a.write_bytes(r.read())
                ref = _f0(a, 0, 60)
            if ref:
                cache[voz] = round(ref, 1)
                VOZ_F0_CACHE.parent.mkdir(parents=True, exist_ok=True)
                VOZ_F0_CACHE.write_text(json.dumps(cache), encoding="utf-8")
        except Exception:                               # noqa: BLE001 - sem amostra: nao confere
            ref = 0.0
    if not ref:
        return True, 0.0, 0.0
    try:
        f0 = _f0(mp3, 30, 120)
    except Exception:                                   # noqa: BLE001
        f0 = 0.0
    if not f0:
        return True, 0.0, ref
    ok = 0.72 <= f0 / ref <= 1.38
    log(f"  [darkplanner] voz conferida: tom {f0:.0f} Hz, amostra {ref:.0f} Hz -> {'mesma voz' if ok else 'OUTRA VOZ'}")
    return ok, f0, ref


WHISPER_MODELO = Path(__file__).resolve().parent.parent / "dados" / "whisper" / "ggml-base.bin"


def _norm(w):
    return re.sub(r"[^\w]", "", w.lower())


def tempos_pelo_audio(mp3, texto, lang, log=print):
    """7/dez: o DarkPlanner as vezes entrega o audio SEM a legenda (404 no CDN) e cada Continuar travava no mesmo ponto.
    Aqui o whisper-cli (Homebrew, modelo em dados/whisper) ouve o audio; as palavras do TEXTO ENVIADO ganham o tempo da
    palavra ouvida que casa com ela (difflib) e as que nao casam sao repartidas entre as vizinhas pelo tamanho."""
    import difflib
    import shutil
    import tempfile
    ws = [w for w in re.sub(r"<[^>]+>", " ", texto or "").split() if w.strip()]
    if not ws:
        raise ErroDP("texto vazio para marcar os tempos")
    exe = shutil.which("whisper-cli") or "/opt/homebrew/bin/whisper-cli"
    if not Path(exe).exists() or not WHISPER_MODELO.exists():
        raise ErroDP("o DarkPlanner não mandou a legenda e falta o whisper-cli/modelo para marcar os tempos "
                     "(brew install whisper-cpp; modelo em dados/whisper/ggml-base.bin)")
    t0 = time.time()
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "a.wav"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(mp3), "-ar", "16000", "-ac", "1", str(wav)], check=True)
        idioma = (lang or "")[:2].lower() or "auto"
        r = subprocess.run([exe, "-m", str(WHISPER_MODELO), "-f", str(wav), "-l", idioma, "-ml", "1", "-sow", "-oj",
                            "-of", str(Path(tmp) / "w"), "-np", "-t", str(max(2, (os.cpu_count() or 4)))],
                           capture_output=True, text=True)
        try:
            seg = json.loads((Path(tmp) / "w.json").read_text(encoding="utf-8", errors="replace"))["transcription"]
        except (OSError, ValueError, KeyError):
            raise ErroDP(f"o whisper-cli não conseguiu ouvir o áudio ({(r.stderr or '')[-200:]})") from None
        dur = fish.duracao(wav) if hasattr(fish, "duracao") else 0
    ouv = []
    for x in seg:
        t = (x.get("text") or "").strip()
        if _norm(t):
            ouv.append((_norm(t), x["offsets"]["from"] / 1000.0, x["offsets"]["to"] / 1000.0))
    if not ouv:
        raise ErroDP("o whisper-cli não ouviu nenhuma palavra no áudio do DarkPlanner")
    a = [_norm(w) for w in ws]
    tempo = [None] * len(ws)
    sm = difflib.SequenceMatcher(None, a, [o[0] for o in ouv], autojunk=False)
    for bl in sm.get_matching_blocks():
        for k in range(bl.size):
            o = ouv[bl.b + k]
            tempo[bl.a + k] = (o[1], o[2])
    casou = sum(1 for t in tempo if t)
    fim_total = max(dur or 0, ouv[-1][2])
    i = 0
    while i < len(ws):                                  # buracos: reparte o tempo entre as ancoras pelo tamanho
        if tempo[i]:
            i += 1
            continue
        j = i
        while j < len(ws) and not tempo[j]:
            j += 1
        ini = tempo[i - 1][1] if i > 0 else 0.0
        fim = tempo[j][0] if j < len(ws) else fim_total
        fim = max(fim, ini)
        tot = sum(len(w) for w in ws[i:j]) or 1
        pos = 0
        for k in range(i, j):
            s0 = ini + (fim - ini) * pos / tot
            pos += len(ws[k])
            tempo[k] = (s0, ini + (fim - ini) * pos / tot)
        i = j
    out = [{"word": w, "start": round(t[0], 3), "end": round(max(t[1], t[0]), 3)} for w, t in zip(ws, tempo)]
    log(f"  [darkplanner] tempos marcados pelo áudio em {time.time() - t0:.0f} s: {casou}/{len(ws)} palavras ouvidas "
        f"({100 * casou // len(ws)}%), o resto repartido")
    if casou < len(ws) * 0.5:
        raise ErroDP(f"o áudio do DarkPlanner não bate com o roteiro (só {casou} de {len(ws)} palavras ouvidas)")
    return out


def le_srt(texto):
    """[{"word", "start", "end"}]. A line that brings several words shares its time among them by their length."""
    out = []
    for bloco in re.split(r"\n\s*\n", (texto or "").replace("\r\n", "\n").lstrip("﻿").strip()):
        m = re.search(r"(\d+:\d+:\d+[.,]\d+)\s*-->\s*(\d+:\d+:\d+[.,]\d+)\s*\n?(.*)", bloco, re.S)
        if not m:
            continue
        ini, fim = _segundos(m.group(1)), _segundos(m.group(2))
        ws = re.sub(r"<[^>]+>", " ", m.group(3)).split()
        total = sum(len(w) for w in ws) or 1
        pos = 0
        for w in ws:
            a = ini + (fim - ini) * pos / total
            pos += len(w)
            out.append({"word": w, "start": round(a, 3), "end": round(ini + (fim - ini) * pos / total, 3)})
    return out


PENDENTE_S = float(os.environ.get("DG_DP_PENDENTE_S") or 0)       # 0 = automatico (pelo tamanho do texto); >0 fixa em segundos
# 2/dez: pedidos extras NAO aceleram: quando a fila da API trava, os 3 ficam presos juntos e terminam juntos (historico
# de 1/dez: 6 audios cobrados para 2 videos). Padrao agora 0; o atalho e o SITE (abaixo).
MAX_EXTRAS = int(os.environ.get("DG_DP_EXTRAS") or 0)
# 2/dez: travou por SITE_S (60 s) -> aviso na tela + notificacao: o aluno gera o mesmo texto no site do DarkPlanner e o
# estudio acha o audio pronto no historico da conta (/history, pelo TEXTO) e segue com ele. O pedido da API continua valendo.
SITE_S = float(os.environ.get("DG_DP_SITE_S") or 0)      # 0 = automatico pelo tamanho (9/dez); >0 fixa em segundos
ESPERA_DIR = Path(__file__).resolve().parent.parent / "dados" / "dp_voz_espera"
SITE_URL = "https://app.darkplanner.com.br"


def _norm(t):
    t = re.sub(r"<[^>]+>", " ", t or "")
    return re.sub(r"[^\w]+", "", t.lower())


def _mesmo_texto(a, b):
    """O texto gerado no site e o do estudio (sem pausas, espacos e pontuacao): igual, ou o mesmo comeco e fim com
    tamanho parecido (o site pode limpar um espaco ou outro)."""
    x, y = _norm(a), _norm(b)
    if not x or not y:
        return False
    if x == y:
        return True
    return x[:400] == y[:400] and x[-300:] == y[-300:] and abs(len(x) - len(y)) <= 0.03 * len(x)


def _avisa_mac(titulo, texto):
    try:
        t = texto.replace('"', "'")
        subprocess.run(["osascript", "-e", f'display notification "{t}" with title "{titulo}" sound name "Glass"'],
                       timeout=10, capture_output=True)
    except Exception:                                  # noqa: BLE001 - aviso nunca derruba a voz
        pass


def _abre_site(job_f, texto, voz, log):
    """Grava o aviso da tela (dados/dp_voz_espera/<slug>.json + o texto) e avisa no Mac."""
    proj = job_f.parent.parent.parent
    slug = proj.name
    nome_voz = ""
    try:
        nome_voz = ((json.loads((proj / "pedido.json").read_text(encoding="utf-8")).get("opcoes") or {}).get("voz_dp_nome") or "")
    except (OSError, ValueError):
        pass
    txt_f = job_f.with_name(job_f.stem.replace(".job", "") + ".site.txt")
    try:
        txt_f.write_text(texto, encoding="utf-8")
        ESPERA_DIR.mkdir(parents=True, exist_ok=True)
        (ESPERA_DIR / f"{slug}.json").write_text(json.dumps({
            "slug": slug, "nome": slug[:80], "voz": voz, "voz_nome": nome_voz, "chars": len(texto),
            "desde": time.time(), "arquivo": str(txt_f), "site": SITE_URL}, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    _avisa_mac("Doc Geral Studio · voz DarkPlanner travada",
               f"Gere no site: nome «{slug[:40]}», voz {nome_voz or voz[:8]}. Copie o texto no aviso do estúdio.")
    log(f"  [darkplanner] a API passou do tempo normal: gere no SITE do DarkPlanner (voz {nome_voz or voz[:8]}, nome «{slug[:80]}», "
        f"texto no aviso da tela). O estúdio acha o áudio pronto no histórico da conta e segue sozinho; o pedido da API continua valendo.")


def _fecha_site(job_f):
    try:
        (ESPERA_DIR / f"{job_f.parent.parent.parent.name}.json").unlink(missing_ok=True)
    except OSError:
        pass


def _acha_no_site(texto, voz, chave, ja, desde):
    """Um audio PRONTO no historico da conta com o mesmo texto (gerado no site), feito depois do pedido. job_id ou ''."""
    try:
        h = _pede("/history", chave, timeout=30, tentativas=1, log=lambda *a: None)
    except ErroDP:
        return ""
    for x in (h.get("history") or [])[:30]:
        j = str(x.get("job_id") or "")
        if not j or j in ja or str(x.get("status") or "").lower() != "completed":
            continue
        if x.get("voice_id") and voz and x["voice_id"] != voz:
            continue
        if _mesmo_texto(x.get("full_text") or "", texto):
            return j
    return ""


def _gera(texto, voz, chave, job_f, h, log, lang=""):
    """The finished job's download answer. Goes on with a job saved by an earlier run of the same text and voice.
    24/nov: um pedido que fica 'pending' por PENDENTE_S (a fila do DarkPlanner travou: 30 min parado) nao e esperado por 1 h: o estudio pede
    OUTRO audio e fica com o primeiro que terminar (os dois sao acompanhados; os numeros ficam guardados, entao Continuar nao cobra de novo)."""
    job, extras, t_job = "", [], time.time()
    try:
        d = json.loads(job_f.read_text(encoding="utf-8"))
        if d.get("hash") == h:
            job, extras = d.get("job") or "", [e for e in (d.get("extras") or []) if e]
            t_job = job_f.stat().st_mtime
    except (OSError, ValueError, KeyError):
        pass
    payload = {"text": texto, "voice_id": voz, "speed": fish.velocidade(), "subtitle_veo_words": 1,
               "subtitle_case": "normal", "title": job_f.parent.parent.parent.name[:80] or "narracao"}
    if lang:
        payload["language"] = lang[:2]                 # codigo ISO curto: pt, en, pl, etc.
    payload["model"] = "eleven_multilingual_v2"

    # tempo normal medido: 24-31 mil caracteres levaram 90-110 s -> ~4 s por mil; so se considera PARADO bem acima disso
    # 9/dez: o aviso do site vinha aos 60 s e a voz Max (54-235 s normais; 15-20 mil caracteres: 54-169 s) gastava 2 audios por video.
    # Agora so depois do pior tempo normal medido: 120 s + 6 s por mil caracteres (15 mil = 3,5 min; 36 mil = 5,6 min; teto 6 min).
    site_s = SITE_S or min(360.0, 120.0 + 6.0 * len(texto) / 1000)
    pendente_s = PENDENTE_S or max(75.0, min(240.0, 25 + 7.0 * len(texto) / 1000))

    def pede():
        r = _pede("/generate", chave, payload, timeout=120, log=log)
        j = str(r.get("job_id") or "")
        if not j:
            raise ErroDP("o DarkPlanner não devolveu o número do áudio")
        return j

    def guarda():
        job_f.write_text(json.dumps({"hash": h, "job": job, "extras": extras}), encoding="utf-8")
    for _ in range(2):
        if not job:
            job, extras, t_job = pede(), [], time.time()
            guarda()
            log(f"  [darkplanner] áudio pedido ({len(texto)} caracteres)")
        else:
            log("  [darkplanner] retomando o áudio já pedido (não cobra de novo)")
        jobs = [job] + extras
        ult, desde = {j: "" for j in jobs}, {j: t_job for j in jobs}
        ruim, vencedor, fim = None, None, time.time() + ESPERA_MAX_S
        site, ult_hist = False, 0.0
        while time.time() < fim and jobs and not vencedor:
            if site and time.time() - ult_hist > 6:            # o aluno gerou no site? (pelo texto, no historico da conta)
                ult_hist = time.time()
                achado = _acha_no_site(texto, voz, chave, set(jobs), t_job)
                if achado:
                    vencedor = achado
                    log("  [darkplanner] achei o áudio gerado no SITE (mesmo texto e voz): sigo com ele")
                    break
            for j in list(jobs):
                try:
                    d = _pede(f"/status/{urllib.parse.quote(j)}", chave, timeout=30, log=log)
                except ErroDP as e:
                    if "não achou" not in str(e):
                        raise
                    jobs.remove(j)
                    ruim = ("expired", {})
                    continue
                st = str(d.get("status") or "").lower()
                if st != ult[j]:
                    ult[j], desde[j] = st, (desde[j] if st == "pending" and not ult[j] else time.time())
                if st == "completed":
                    vencedor = j
                    break
                if st in ("failed", "blocked", "expired"):
                    jobs.remove(j)
                    ruim = (st, d)
            if vencedor or not jobs:
                break
            if not site and site_s > 0 and all(ult[j] in ("pending", "queued", "") and time.time() - desde[j] > site_s for j in jobs):
                site = True
                _abre_site(job_f, texto, voz, log)
            parados = all(ult[j] in ("pending", "queued", "") and time.time() - desde[j] > pendente_s for j in jobs)
            if parados and len(extras) < MAX_EXTRAS:
                novo = pede()
                extras.append(novo)
                jobs.append(novo)
                ult[novo], desde[novo] = "", time.time()
                guarda()
                log(f"  [darkplanner] o áudio ficou {int(pendente_s)} s parado na fila do DarkPlanner: pedi OUTRO "
                    f"({len(extras)} extra) e fico com o primeiro que terminar")
            time.sleep(POLL_S)
        if site:
            _fecha_site(job_f)
        if vencedor:
            if vencedor != job and vencedor in extras:
                log("  [darkplanner] o áudio extra terminou primeiro: uso esse")
            log(f"  [darkplanner] áudio pronto em {int(time.time() - t_job)} s ({len(texto)} caracteres)")
            return _pede(f"/download/{urllib.parse.quote(vencedor)}", chave, timeout=30, log=log)
        st, d = ruim or ("", {})
        if st == "blocked":
            raise ErroDP("a moderação da voz bloqueou o texto no DarkPlanner: revise o roteiro. " + str(d.get("error_message") or "")[:160])
        if st == "failed":
            raise ErroDP("o DarkPlanner não conseguiu gerar o áudio. " + str(d.get("error_message") or "")[:160])
        if st != "expired":
            raise ErroDP("o DarkPlanner passou de 1 hora sem terminar o áudio")
        job, extras = "", []                           # expired: one new request
        job_f.unlink(missing_ok=True)
    raise ErroDP("o áudio do DarkPlanner expirou duas vezes")


def pedaco(texto, n, voz, pasta, log=print, lang=None):
    """One part -> (wav, words). A part already made for this same text and voice is reused."""
    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    wav, js, job_f = pasta / f"dp{n:03d}.wav", pasta / f"dp{n:03d}.json", pasta / f"dp{n:03d}.job.json"
    enviado = com_pausas(fala.preparar(texto, lang or os.environ.get("CADERNO_LANG") or "en"))
    h = hashlib.sha256(f"{voz}|{fish.velocidade()}|{enviado}".encode("utf-8")).hexdigest()
    antigo = com_pausas(fala.preparar(texto, lang or os.environ.get("CADERNO_LANG") or "en"), '<break time="0.8s"/>')
    h_antigo = hashlib.sha256(f"{voz}|{fish.velocidade()}|{antigo}".encode("utf-8")).hexdigest()
    for arq_ in (js, job_f):                           # parte ja pedida/paga com as tags: continua com o mesmo texto
        try:
            if json.loads(arq_.read_text(encoding="utf-8")).get("hash") == h_antigo:
                enviado, h = antigo, h_antigo
        except (OSError, ValueError):
            pass
    try:
        d = json.loads(js.read_text(encoding="utf-8"))
        if d.get("hash") == h and wav.exists():
            log(f"  [darkplanner] parte {n}: pronta")
            return wav, d["words"]
    except (OSError, ValueError, KeyError):
        pass
    chave = _chave()
    try:
        ja_pedido = json.loads(job_f.read_text(encoding="utf-8")).get("hash") == h
    except (OSError, ValueError):
        ja_pedido = False
    if not ja_pedido:                                  # a job already paid for is never stopped here
        confere_idioma(voz, lang or os.environ.get("CADERNO_LANG") or "", chave)
    mp3, srt = pasta / f"dp{n:03d}.mp3", pasta / f"dp{n:03d}.srt"
    for tentativa in range(2):                         # 7/dez: o DarkPlanner ja entregou OUTRA voz (Whirlpool): confere
        urls = _gera(enviado, voz, chave, job_f, h, log, lang or os.environ.get("CADERNO_LANG") or "")
        if not urls.get("audio_url"):
            raise ErroDP("o DarkPlanner terminou o áudio, mas não mandou os arquivos")
        _baixa(urls["audio_url"], mp3, chave)
        ok, f0, ref = confere_voz(mp3, voz, log)
        if ok:
            break
        msg = (f"o DarkPlanner entregou OUTRA voz (tom {f0:.0f} Hz; a amostra da voz escolhida tem {ref:.0f} Hz)")
        job_f.unlink(missing_ok=True)                  # o audio errado nunca e reaproveitado
        mp3.unlink(missing_ok=True)
        if tentativa == 0 and os.environ.get("DG_DP_REPEDE_VOZ", "1") != "0":
            log(f"  [darkplanner] {msg}: descartei e pedi o áudio de novo (gasta 1 áudio do limite diário)")
            continue
        raise ErroDP(msg + ": descartei; clique Continuar para pedir de novo")
    words, motivo = [], ""
    for k in ("srt_palavra_url", "srt_url", "srt_tempo_url"):     # 7/dez: legenda que falta no CDN nao trava mais o video
        if not urls.get(k):
            continue
        try:
            _baixa(urls[k], srt, chave)
            words = le_srt(srt.read_text(encoding="utf-8-sig", errors="replace"))
        except ErroDP as e:
            motivo = str(e)
            continue
        if words:
            if k != "srt_palavra_url":
                log(f"  [darkplanner] sem a legenda palavra por palavra; usei a {k.replace('_url', '')}")
            break
    if not words:
        log(f"  [darkplanner] o DarkPlanner não entregou a legenda ({motivo or 'vazia'}): "
            "o estúdio ouve o áudio e marca o tempo de cada palavra sozinho")
        words = tempos_pelo_audio(mp3, enviado, lang or os.environ.get("CADERNO_LANG") or "", log)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(mp3), "-ar", "44100", "-ac", "1", str(wav)], check=True)
    js.write_text(json.dumps({"hash": h, "words": words}, ensure_ascii=False), encoding="utf-8")
    log(f"  [darkplanner] parte {n}: {fish.duracao(wav):.0f} s, {len(words)} palavras")
    return wav, words
