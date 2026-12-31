# -*- coding: utf-8 -*-
"""motor.py - the video engine of the Doc Geral: the director's roteiro.json in, the finished 1080p 24 fps MP4 out.
Every stage at once:
  voice     Fish, <=1600 spoken characters per chunk, as many at once as the keys allow, the time of every word (fish.py)
  pictures  the Codex pictures the roteiro asks for, 10 at once from second zero (codex_img.py; Nano Banana if Codex fails)
  render    every block the moment its words and its pictures exist: Chromium draws render(t) at 24 fps into ffmpeg
  mix       the blocks joined, the narration at -14 LUFS, the sound design, the music bed under the voice (musica.py)

Settings come from the environment (the director sets them):
  MOTOR_JOB      the engine's work folder (voice, pictures, blocks)      MOTOR_ROTEIRO  roteiro.json (B, DESENHOS, HOOK)
  MOTOR_OUT      the final MP4                                          CADERNO_VOZ    the Fish voice id
  CADERNO_LANG   en | pt | es                                           CADERNO_MUSICA a track or a folder of tracks
  CADERNO_MUSICA_DB  the music's level under the voice (default -28)    CADERNO_VHS=1  tape look on YouTube footage
  CADERNO_SO_BLOCOS="4,7,21"  re-render only those blocks of a finished job (the rest is reused)
  CADERNO_SO_VOZ=1            the narration only (the director starts it at second zero, beside the plan)
"""
import difflib
import json
import os
import re
import subprocess
import sys
import threading
import time
import unicodedata
import urllib.parse
import zlib
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import base

JOB = Path(os.environ.get("MOTOR_JOB") or base.PROJETOS / "_teste" / "motor")
SEG, VOZ = JOB / "seg", JOB / "voz"
IMG = JOB / "img"
FINAL = Path(os.environ.get("MOTOR_OUT") or JOB.parent / "video.mp4")
VOICE_ID = os.environ.get("CADERNO_VOZ", "")
ONLY = {int(x) for x in os.environ.get("CADERNO_SO_BLOCOS", "").replace(" ", "").split(",") if x}
MUSICA = os.environ.get("CADERNO_MUSICA")
MUSICA_DB = float(os.environ.get("CADERNO_MUSICA_DB", "-28"))
LANG = os.environ.get("CADERNO_LANG", "en")
FPS, LEAD, TAIL, CHUNK_CHARS, GAP_S = 24, 0.2, 1.6, 1600, 0.45   # CHUNK_CHARS: spoken characters per Fish take
RENDER_WORKERS = int(os.environ.get("MOTOR_RENDER", "") or 0)      # 0 = decided by the machine (cores and free RAM)
CODEX_WORKERS = 10
R = SE = None                       # the roteiro and the style (doc_engine) — loaded in main() only (workers stay light)
CUT_SFX = {"p": "swish"} if os.environ.get("DG_SOM_CORTE") == "1" else {}   # the sound on a change of block (off since 14/nov)
T_ALL = time.time()
MARKS, IMG_TOOK, BLOCK_TOOK, DONE = {}, {}, {}, {"codex": False}
FALTA_PARADA = set()            # 28/nov: imagens de IA que faltaram demais (o video para antes delas)
_ML = threading.Lock()

# the small subscribe button: only on a block whose voice asks for it, on that word, in the video's language
CTA_LANG = [(r"inscrev", "Inscreva-se"), (r"subscri", "Subscribe"), (r"suscr[ií]b", "Suscríbete"), (r"abonn[ei]", "Abonnez-vous"),
            (r"abonnier", "Abonnieren"), (r"iscriv", "Iscriviti")]
CTA_SKIN = ("#FFFFFF", "0", "#15130F", "#FF6B57", "#FFFFFF", "Inter-ExtraBold.ttf", 32, "box-shadow:0 16px 34px -12px rgba(0,0,0,.55)")


def log(m):
    print(f"{time.time() - T_ALL:6.0f}s  {m}", flush=True)


def mark(stage, t0):
    with _ML:
        MARKS[stage] = [round(t0 - T_ALL, 1), round(time.time() - T_ALL, 1)]
    log(f"[{stage}] {time.time() - t0:.0f}s")


def carrega_roteiro(caminho):
    """roteiro.json -> R.B / R.DESENHOS / R.HOOK (clips, cuts, the title and the sounds come back from JSON as lists)."""
    j = json.loads(Path(caminho).read_text(encoding="utf-8"))
    for b in j["B"]:
        if b.get("clip"):
            b["clip"] = [tuple(s) for s in b["clip"]]
        for it in b.get("seq") or []:
            if it.get("clip"):
                it["clip"] = [tuple(s) for s in it["clip"]]
        if b.get("titulo"):
            b["titulo"] = tuple(b["titulo"])
        if b.get("sons"):
            b["sons"] = [tuple(s) for s in b["sons"]]
    return SimpleNamespace(B=j["B"], DESENHOS=j.get("DESENHOS") or {}, HOOK=j.get("HOOK"))


def cta_widget(h, text, ws, s0):
    """Adds the button (pops in on the spoken word, the bell swings) and asks for its sounds (a pop and a bell)."""
    lab = next((l for rx, l in CTA_LANG if re.search(rx, text, re.I)), None)
    if not lab:
        return h
    rx = next(rx for rx, l in CTA_LANG if l == lab)
    hit = next(((a - s0) for w, a, _ in ws if re.search(rx, w, re.I)), None)
    if hit is None:
        return h
    bg, border, fg, disc, bell, font, fs, extra = CTA_SKIN
    T = max(.1, hit - .15)
    svg = (f"<svg width='52' height='52' viewBox='0 0 80 80'><path d='M40 18 C29 18 24 27 24 36 L24 48 L19 54 L61 54 L56 48 L56 36 C56 27 51 18 40 18 Z' "
           f"fill='{bell}'/><circle cx='40' cy='60' r='6' fill='{bell}'/></svg>")
    w = (f"<style>@font-face{{font-family:CtaF;src:url('{(base.FONTS / font).as_uri()}')}}</style>"
         f"<div id='ctaw' style='position:absolute;right:56px;top:46px;height:78px;padding:0 30px 0 84px;border-radius:40px;background:{bg};border:{border};"
         f"font-family:CtaF;font-size:{fs}px;color:{fg};line-height:76px;white-space:nowrap;z-index:9999;opacity:0;transform-origin:80% 50%;{extra}'>"
         f"<div id='ctab' style='position:absolute;left:12px;top:10px;width:56px;height:56px;border-radius:50%;background:{disc};display:flex;"
         f"align-items:center;justify-content:center;transform-origin:50% 14%'>{svg}</div>{lab}</div>"
         f"<script>(function(){{const T={T:.2f},el=document.getElementById('ctaw'),b=document.getElementById('ctab'),C=x=>Math.max(0,Math.min(1,x));"
         f"const eB=p=>{{if(p<=0)return 0;if(p>=1)return 1;const c1=1.7,c3=c1+1;return 1+c3*Math.pow(p-1,3)+c1*Math.pow(p-1,2)}};"
         f"const r0=window.render;window.render=function(t){{if(r0)r0(t);const p=C((t-T)/.45);el.style.opacity=p>0?1:0;"
         f"el.style.transform=`scale(${{eB(p).toFixed(4)}})`;const u=Math.max(0,t-T-.3);"
         f"b.style.transform=`rotate(${{(Math.exp(-2.2*u)*Math.sin(u*20)*18).toFixed(2)}}deg)`}};"
         f"const s0=window.SFX;window.SFX=function(){{const o=s0?s0():[];o.push(['pop',T+.05,{{}}],['bell',T+.35,{{}}]);return o}}}})();</script>")
    return h.replace("</body></html>", w + "</body></html>", 1)


QR_TXT = {"pt": "Inscreva-se no canal", "en": "Subscribe to the channel", "es": "Suscríbete al canal", "fr": "Abonnez-vous à la chaîne",
          "de": "Kanal abonnieren", "it": "Iscriviti al canale", "pl": "Subskrybuj kanał", "nl": "Abonneer je op het kanaal",
          "ru": "Подпишись на канал", "tr": "Kanala abone ol", "sv": "Prenumerera på kanalen", "cs": "Odebírej kanál", "ro": "Abonează-te la canal",
          "hu": "Iratkozz fel a csatornára", "uk": "Підпишись на канал", "bg": "Абонирай се за канала", "sr": "Претплати се на канал", "el": "Κάνε εγγραφή στο κανάλι", "id": "Berlangganan channel", "ko": "채널 구독하기", "ja": "チャンネル登録", "zh": "订阅频道"}
_QR_PNG = {}


def qr_conf():
    """DG_QR_CODE (o QR de inscrição do canal) -> dict, ou None quando desligado/sem handle (21/nov: antes NADA lia isso)."""
    try:
        c = json.loads(os.environ.get("DG_QR_CODE") or "{}")
    except ValueError:
        return None
    if not isinstance(c, dict) or str(c.get("ativo")).lower() != "true" or not str(c.get("handle") or "").strip():
        return None
    return c


def _qr_png(url):
    if url not in _QR_PNG:
        import base64
        from io import BytesIO

        import qrcode
        q = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=10, border=2)
        q.add_data(url)
        q.make(fit=True)
        b = BytesIO()
        q.make_image(fill_color="black", back_color="white").save(b, "PNG")
        _QR_PNG[url] = "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()
    return _QR_PNG[url]


def qr_overlay(h, text, ws, s0, dur, i, n_blocos):
    """O QR code de inscrição por cima do bloco, na posição/tamanho/modo escolhidos no canal. Pulsa quando a narração diz 'inscrever'."""
    c = qr_conf()
    if not c:
        return h
    import qr_canal                                              # 21/dez: aceita @nome, nome, URL do canal, /channel/UC... (antes so o @)
    url = qr_canal.url(c["handle"])
    if not url:
        return h
    modo = str(c.get("modo") or "sempre")
    rx = r"inscrev|subscri|suscr[ií]b|abonn|iscriv|subskry|prenumer|abone|подпиш|구독|登録|订阅"
    hit = next(((a - s0) for w, a, _ in ws if re.search(rx, w, re.I)), None)
    if modo == "final" and i < int(n_blocos * 0.8):
        return h
    if modo == "narracao":
        if hit is None:
            return h
        ini, fim = max(0.0, hit - 0.3), min(dur, hit + 7.0)
    else:
        ini, fim = 0.0, dur
    tam = max(60, min(320, int(float(c.get("tamanho") or 120))))
    pos = str(c.get("posicao") or "canto_dir_inf")
    lado = "left" if "esq" in pos else "right"
    vert = "top" if "sup" in pos else "bottom"
    desl = 150 if (vert == "top" and lado == "right") else 48        # o botão do sino fica no canto direito de cima
    txt = (c.get("texto_personalizado") or "").strip() or QR_TXT.get(str(LANG)[:2], QR_TXT["en"])
    fs = max(16, int(tam * 0.17))
    box = (f"<div id='qrw' style='position:absolute;{lado}:48px;{vert}:{desl}px;z-index:9998;background:#fff;border-radius:16px;"
           f"padding:10px 10px 8px;text-align:center;opacity:0;box-shadow:0 12px 32px -10px rgba(0,0,0,.6);transform-origin:{lado} {vert}'>"
           f"<img src='{_qr_png(url)}' style='display:block;width:{tam}px;height:{tam}px'>"
           f"<div style='font:800 {fs}px Arial,Helvetica,sans-serif;color:#15130F;margin-top:6px;max-width:{tam + 20}px;line-height:1.1'>{txt}</div></div>")
    janela = f"const A={ini:.2f},B={fim:.2f},H={hit if hit is not None else -1:.2f},S0={s0:.2f},IV={1 if modo == 'intervalos' else 0};"
    js = (f"<script>(function(){{{janela}const el=document.getElementById('qrw');const r0=window.render;"
          "window.render=function(t){if(r0)r0(t);let on=t>=A&&t<=B;if(IV){on=((S0+t)%120)<15}"
          "let o=on?Math.min(1,(IV?((S0+t)%120):t-A)/0.35):0;if(on&&IV&&((S0+t)%120)>14.6)o=Math.max(0,(15-((S0+t)%120))/0.4);"
          "el.style.opacity=o;let sc=1;if(H>=0&&t>=H&&t<=H+2.2){sc=1+0.22*Math.sin((t-H)/2.2*Math.PI)}"
          "el.style.transform='scale('+sc.toFixed(3)+')'}})();</script>")
    return h.replace("</body></html>", box + js + "</body></html>", 1)


def content_drawings(c):
    """Every Codex picture a piece's content names (any key, nested lists/tuples too)."""
    out = []

    def walk(v):
        if isinstance(v, str):
            if v in R.DESENHOS and v not in out:
                out.append(v)
        elif isinstance(v, (list, tuple)):
            for x in v:
                walk(x)
        elif isinstance(v, dict):
            for x in v.values():
                walk(x)
    walk(c or {})
    return out


def norm(w):
    w = unicodedata.normalize("NFKD", str(w).lower())
    return re.sub(r"[^a-z0-9]", "", "".join(c for c in w if not unicodedata.combining(c)))


# ── 1. voice ─────────────────────────────────────────────────────────────────────────────────────────
def unmoji(s):
    """Fish's timestamps may come back as UTF-8 read as Latin-1 ('VocÃª'): put the accents back so every word matches."""
    try:
        return str(s).encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return str(s)


NUM = {"zero": 0, "um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6, "sete": 7, "oito": 8,
       "nove": 9, "dez": 10, "onze": 11, "doze": 12, "treze": 13, "catorze": 14, "quatorze": 14, "quinze": 15, "dezesseis": 16,
       "dezessete": 17, "dezoito": 18, "dezenove": 19, "vinte": 20, "trinta": 30, "quarenta": 40, "cinquenta": 50, "sessenta": 60,
       "setenta": 70, "oitenta": 80, "noventa": 90, "cem": 100, "cento": 100, "duzentos": 200, "trezentos": 300,
       "quatrocentos": 400, "quinhentos": 500, "seiscentos": 600, "setecentos": 700, "oitocentos": 800, "novecentos": 900,
       "duzentas": 200, "trezentas": 300, "quatrocentas": 400, "quinhentas": 500, "seiscentas": 600, "setecentas": 700,
       "oitocentas": 800, "novecentas": 900}


def spoken_numbers(ws):
    """'mil novecentos e treze' -> ('1913', its start): lets a written '1913' / '23' / '3' find its spoken words."""
    out, i = [], 0
    while i < len(ws):
        if norm(ws[i][0]) not in NUM and norm(ws[i][0]) != "mil":
            i += 1
            continue
        total, cur, j, t0 = 0, 0, i, ws[i][1]
        while j < len(ws):
            m = norm(ws[j][0])
            if m in NUM:
                cur += NUM[m]
            elif m == "mil":
                total, cur = total + (cur or 1) * 1000, 0
            elif not (m == "e" and j + 1 < len(ws) and (norm(ws[j + 1][0]) in NUM or norm(ws[j + 1][0]) == "mil")):
                break
            j += 1
            if ws[j - 1][0][-1:] in ".,;:?!":
                break
        out.append((str(total + cur), t0))
        i = max(j, i + 1)
    return out


def align(toks, native):
    """The roteiro's words matched to Fish's words: every roteiro word gets a start and an end."""
    a, b = [norm(t) for t in toks], [norm(unmoji(w["word"])) for w in native]
    times = [None] * len(toks)
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                j = j1 + k
                times[i1 + k] = (native[j]["start"], native[j]["end"])
        elif tag == "replace":
            lo, hi = native[j1]["start"], native[j2 - 1]["end"]
            for k, i in enumerate(range(i1, i2)):
                times[i] = (lo + (hi - lo) * k / (i2 - i1), lo + (hi - lo) * (k + 1) / (i2 - i1))
    for i in range(len(toks)):
        if times[i] is None:
            prev = times[i - 1][1] if i else 0.0
            times[i] = (prev, prev + 0.2)
    return times


def voice():
    import fish
    words_f, wav_f = JOB / "words.json", JOB / "voz.wav"
    if words_f.exists() and wav_f.exists():
        log("[voz] cache")
        return json.loads(words_f.read_text(encoding="utf-8")), wav_f
    t0 = time.time()
    voz_dp = os.environ.get("DG_VOZ_DP") or ""          # the style chose the DarkPlanner voice (darkplanner.py)
    if not VOICE_ID and not voz_dp:
        sys.exit("falta o ID da voz do Fish")
    log(f"  voz DarkPlanner {voz_dp[:8]}.." if voz_dp else f"  voz Fish {VOICE_ID[:8]}..")
    import fala                                  # the chunk is measured as the voice gets it (fala.preparar, with v21's number
    falado = [len(fala.preparar(b["t"], LANG)) for b in R.B]   # rules): numbers in words are ~50% longer, and a Fish take
    #                                                  past ~2000 characters drifts (invented words)
    teto = CHUNK_CHARS
    passo_pausa = 2
    if voz_dp:                                   # every audio counts on the plan's daily limit: as few as the plan allows
        import darkplanner
        import math
        passo_pausa = 24                         # cada bloco em textos ganha ' <break time="0.8s"/> ' (~22 chars) no envio
        teto_api = int(darkplanner.limite_chars() * .97)   # margem segura para não passar de 150.000 chars com as pausas
        if (VOZ / "dp002.job.json").exists():    # projeto antigo já pago em partes de 12k: mantém a divisão para não cobrar de novo
            teto = min(teto_api, 12000)
        elif os.environ.get("DG_DP_PARTE", "0") not in ("", "0"):
            teto = min(teto_api, int(os.environ["DG_DP_PARTE"]))
        else:
            total_dp = sum(f + passo_pausa for f in falado)
            if total_dp <= teto_api:
                teto = total_dp + 1000           # cabe inteiro abaixo de 150k -> manda TUDO DE UMA VEZ (1 áudio só!)
            else:
                n_div = math.ceil(total_dp / teto_api)   # acima de 150k -> divide equilibrado em 2x (ou mais se >300k)
                teto = min(teto_api, int(total_dp / n_div) + 2500)
    groups, cur = [], []
    for i, b in enumerate(R.B):
        if cur and sum(falado[j] + passo_pausa for j in cur + [i]) > teto:
            groups.append(cur)
            cur = []
        cur.append(i)
    groups.append(cur)
    n = len(groups)
    textos = ["\n\n".join(R.B[j]["t"] for j in g) for g in groups]
    # as many at once as the keys allow (fish's gate grows and shrinks inside this ceiling)
    if voz_dp:
        try:
            with ThreadPoolExecutor(max_workers=max(1, min(n, 4))) as ex_dp:       # all the parts at once
                partes = list(ex_dp.map(lambda kt: darkplanner.pedaco(kt[1], kt[0] + 1, voz_dp, VOZ, log=log, lang=LANG),
                                        enumerate(textos)))
        except darkplanner.ErroDP as e:
            sys.exit(f"voz DarkPlanner: {e}")
    else:
        with ThreadPoolExecutor(max_workers=max(1, min(n, fish.fluxos_max()))) as ex:
            partes = list(ex.map(lambda kt: fish.pedaco(kt[1], kt[0] + 1, VOICE_ID, VOZ, log=log, lang=LANG), enumerate(textos)))
    words, off, matched = [], 0.0, 0
    for g, (wav, native) in zip(groups, partes):
        toks = " ".join(R.B[j]["t"] for j in g).split()
        matched += sum(m.size for m in difflib.SequenceMatcher(None, [norm(t) for t in toks], [norm(unmoji(w["word"])) for w in native],
                                                                autojunk=False).get_matching_blocks())
        words += [(t, round(s + off, 3), round(e + off, 3)) for t, (s, e) in zip(toks, align(toks, native))]
        off += fish.duracao(wav) + GAP_S
    ins = sum((["-i", str(w)] for w, _ in partes), [])
    fc = "".join(f"[{k}:a]aformat=sample_rates=44100:channel_layouts=mono{',apad=pad_dur=%s' % GAP_S if k < n - 1 else ''}[a{k}];"
                 for k in range(n)) + "".join(f"[a{k}]" for k in range(n)) + f"concat=n={n}:v=0:a=1[out]"
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", fc, "-map", "[out]", str(wav_f)], check=True)
    words_f.write_text(json.dumps(words, ensure_ascii=False), encoding="utf-8")
    log(f"  {n} partes, {matched}/{len(words)} palavras com o tempo do {'DarkPlanner' if voz_dp else 'Fish'}")
    mark("voz", t0)
    return words, wav_f


# ── 2. pictures (Codex, 10 at once, from t=0; Nano Banana for what Codex cannot make) ─────────────────
def _gerador():
    """The image engine of the style (gerador_imagens: Flow or Codex, by DG_FILA_IMAGEM); the Codex if it cannot load."""
    try:
        import gerador_imagens
        return gerador_imagens
    except Exception as e:                                   # noqa: BLE001
        log(f"  AVISO: gerador de imagens indisponível ({type(e).__name__}); segue com o Codex")
        import codex_img
        return codex_img


def drawings():
    t0 = time.time()
    codex_img = _gerador()
    order = []
    for b in R.B:
        for k in [b.get("img")] + content_drawings(b.get("c")) + [it.get("img") for it in b.get("seq") or []]:
            if isinstance(k, str) and k in R.DESENHOS and k not in order:
                order.append(k)                              # first used, first drawn
    cedo_f = IMG / "_cedo.json"                                      # pictures the director is already drawing
    cedo = set(json.loads(cedo_f.read_text(encoding="utf-8"))) if cedo_f.exists() else set()
    jobs = [(k, SE.STYLE + R.DESENHOS[k], IMG / f"{k}.png") for k in order]
    try:
        IMG_TOOK.update(codex_img.gen_many([j for j in jobs if j[0] not in cedo], workers=CODEX_WORKERS, log=log))
        t_cedo = time.time()                                         # the blocks that have their pictures render meanwhile
        while cedo and not (IMG / "_cedo_fim").exists() and time.time() - t_cedo < 900:
            time.sleep(2)
        falta = [j for j in jobs if j[0] in cedo and not j[2].exists()]
        if falta:                                                    # what the early run could not make: one more go
            IMG_TOOK.update(codex_img.gen_many(falta, workers=CODEX_WORKERS, log=log))
    finally:
        # 28/nov: imagem de IA que nao chegou NAO vira outra imagem repetida (Kitigoma: 51 faltaram e um documento cinza
        # cobriu minutos do video). Faltou UMA (DG_FALTA_MAX 0) = o video PARA antes dos blocos que precisam dela.
        try:
            sem = [k for k in order if not (IMG / f"{k}.png").exists()]
            lim = int(os.environ.get("DG_FALTA_MAX", "0") or 0)
            if len(sem) > lim and os.environ.get("DG_FALTA_SEGUE") != "1":
                FALTA_PARADA.update(sem)
                log(f"  ⛔ faltam {len(sem)} de {len(order)} imagens de IA — o vídeo NÃO vai usar outras no lugar. "
                    f"Os blocos que não dependem delas seguem; o resto espera a próxima tentativa (Continuar).")
        except Exception as e_f:                                     # noqa: BLE001
            log(f"  AVISO: conferência das imagens falhou — {type(e_f).__name__}")
        DONE["codex"] = True
        mark("imagens", t0)


def pic(key):
    p = IMG / f"{key}.png"
    if p.exists():
        return p
    if key not in R.DESENHOS:                                # a real photo or an example the style already has
        return p
    if not DONE["codex"]:
        return None
    if key in FALTA_PARADA:                                  # 28/nov: faltou demais - o bloco espera a proxima tentativa
        return None
    # poucas faltando: a variacao do MESMO assunto (c_x_2 -> c_x); senao uma imagem do video em rodizio (antes: sempre
    # a primeira, a mesma em todo bloco que falhava)
    raiz = re.sub(r"_\d+$", "", key)
    irmas = sorted(q for q in IMG.glob(f"{raiz}*.png") if re.fullmatch(re.escape(raiz) + r"(_\d+)?", q.stem))
    have = irmas or sorted({IMG / f"{b['img']}.png" for b in R.B if b.get("img") and (IMG / f"{b['img']}.png").exists()})
    log(f"  AVISO: imagem '{key}' falhou — usando outra no lugar")
    return have[zlib.crc32(key.encode()) % len(have)] if have else SE.FALLBACK


# ── 3. the page of a block ───────────────────────────────────────────────────────────────────────────
def clamp(html, dur):
    """Every motion finishes before the block cuts."""
    lim = dur - 0.3

    def f(m):
        q, t0, d = m.group(1), float(m.group(2)), float(m.group(3))
        if t0 + d > lim:
            t0 = max(0.05, lim - d)
        return f"data-t0={q}{t0:.2f}{q} data-dur={q}{m.group(3)}{q}"
    return re.sub(r"data-t0=(['\"])(-?[\d.]+)\1 data-dur=\1([\d.]+)\1", f, html)


def build(i, P, nfr):
    viz = [R.B[j].get("img") for j in (i - 1, i + 1, i - 2, i + 2, i - 3, i + 3) if 0 <= j < len(R.B)]
    b = dict(R.B[i], _viz=[v for v in viz if isinstance(v, str)])     # Mac 14/nov: the neighbours, if a picture failed
    _, ws, s0, s1 = P[i]
    said = sorted([(w, a) for w, a, _ in ws] + spoken_numbers(ws), key=lambda x: x[1])
    return SE.build(i, b, ws, s0, s1 - s0, [[w, round(a - s0, 3)] for w, a in said])


R10 = """<script>
window.render10=async t=>{
  render(t);
  q('.cap').forEach(e=>{const t2=+(e.dataset.t2||1e9); e.style.opacity=t>=t2?0:C((t-(+e.dataset.t0))/0.15)});
  q('.cut').forEach(e=>{const a=+e.dataset.t0, b=+(e.dataset.t2||1e9); e.style.opacity=(t>=a&&t<b)?1:0});   // hard cuts inside a block
  const ps=[];
  q('img.vid').forEach(e=>{const d=e.dataset, n=+d.n, r=Math.max(0,t-(+(d.v0||0)));
    if(d.win){const on=t>=(+d.v0)-1e-6&&r<n/24; e.style.visibility=on?'visible':'hidden'; if(!on) return}   // a flash: only in its window
    const f=Math.floor(r*24+1e-6), i=d.loop?1+f%n:Math.min(n,1+f), s=d.dir+String(i).padStart(4,'0')+(d.ext||'.jpg');   // dust loops
    if(d.cur!==s){d.cur=s; e.src=s; ps.push(e.decode().catch(()=>{}))}});
  await Promise.all(ps);
};
</script>"""


# ── 4. render one block (runs in a worker process) ───────────────────────────────────────────────────
CHROMIUM_GPU = ["--enable-gpu-rasterization", "--ignore-gpu-blocklist", "--use-angle=d3d11", "--enable-zero-copy"]
MAC = sys.platform == "darwin"
if MAC:     # Mac (13/nov): d3d11 is Windows-only - on a Mac it fell back to software drawing (SwiftShader). Metal = the M chip
    CHROMIUM_GPU = [x.replace("d3d11", "metal") for x in CHROMIUM_GPU]
_SESSOES = None                   # the GPU encoder's concurrent sessions (a consumer card allows only a few): shared counter


def _inicia_worker(sessoes):
    global _SESSOES
    _SESSOES = sessoes


def testa_desenho_gpu():
    """Chromium drawing on the GPU is ~40% faster (measured). Test once per run: a page with a photo, a blur, a gradient
    and text drawn on the CPU and on the GPU must match; a black or different GPU frame keeps the CPU."""
    from io import BytesIO

    from PIL import Image, ImageChops, ImageStat
    from playwright.sync_api import sync_playwright
    foto = (base.ASSETS / "img" / "doc_mesa_road.png").as_uri()
    html = ("<html><body style='margin:0;width:1920px;height:1080px;background:linear-gradient(120deg,#123,#c84)'>"
            f"<img src='{foto}' style='position:absolute;left:200px;top:120px;width:1100px;filter:blur(3px) saturate(1.3)'>"
            "<div style='position:absolute;left:260px;top:820px;font:bold 72px Arial;color:#fff;"
            "text-shadow:0 4px 18px #000'>Doc Geral · teste 123</div></body></html>")
    quadros = {}
    try:
        with sync_playwright() as pw:
            for modo, extra in (("cpu", []), ("gpu", CHROMIUM_GPU)):
                b = pw.chromium.launch(args=["--force-color-profile=srgb"] + extra)
                pg = b.new_page(viewport={"width": 1920, "height": 1080})
                pg.set_content(html)
                pg.wait_for_timeout(400)
                quadros[modo] = Image.open(BytesIO(pg.screenshot(type="png"))).convert("L")
                b.close()
        dif = ImageStat.Stat(ImageChops.difference(quadros["cpu"], quadros["gpu"])).mean[0]
        luz = ImageStat.Stat(quadros["gpu"]).mean[0]
        return dif < 4 and luz > 20, f"diferença {dif:.2f}"
    except Exception as e:                                        # noqa: BLE001 - any doubt: the CPU draws
        return False, type(e).__name__

R720 = os.environ.get("DG_RESOLUCAO") == "720"     # Mac 14/nov: the style's "Resolução do vídeo"


def _ffmpeg(enc, mp4):
    """The block's encoder: the GPU one chosen at the start of the run (render_hw), or libx264."""
    import render_hw
    a = render_hw.args_encoder(enc, threads=3 if enc == "libx264" else 0)
    if enc == "libx264":
        a = ["-preset", "fast"] + a
    esc = ["-vf", "scale=1280:720:flags=lanczos"] if R720 else []   # 720p on every path (a no-op when already 1280x720)
    return subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "image2pipe", "-framerate", str(FPS), "-c:v", "mjpeg",
                             "-i", "-", *esc, *a, "-r", str(FPS), str(mp4)], stdin=subprocess.PIPE, stderr=subprocess.PIPE)


def render_block(item):
    idx, kind, html_path, n, off = item
    from playwright.sync_api import sync_playwright
    t0 = time.time()
    mp4 = SEG / f"{idx:02d}_{kind}.mp4"
    enc = os.environ.get("DG_ENCODER") or "libx264"
    gpu_desenho = os.environ.get("DG_CHROMIUM_GPU") == "1"
    with sync_playwright() as pw:
        b = pw.chromium.launch(args=["--force-color-profile=srgb"] + (CHROMIUM_GPU if gpu_desenho else []))
        pg = b.new_page(viewport={"width": 1920, "height": 1080})
        pg.goto(Path(html_path).as_uri())
        pg.evaluate("document.fonts.ready")
        pg.wait_for_timeout(250)
        pg.evaluate("prep()")
        try:                                        # the style says when each motion lands (its sounds)
            ev = pg.evaluate("window.SFX ? window.SFX() : []")
            f = SEG / f"{idx:02d}_sfx.json"
            if ev:
                f.write_text(json.dumps(ev), encoding="utf-8")
            elif f.exists():                        # a stale list from an older run of this block
                f.unlink()
        except Exception:
            pass
        pegou = False
        if enc != "libx264" and _SESSOES is not None:            # a free GPU session, or this block goes to the CPU
            pegou = _SESSOES.acquire(False)
            if not pegou:
                enc = "libx264"

        cdp = pg.context.new_cdp_session(pg) if MAC else None   # Mac: the fast capture (measured 13/nov: 24.5 vs 18.6 frames/s)

        def quadro():
            if cdp is not None:
                import base64
                a = {"format": "jpeg", "quality": 92, "optimizeForSpeed": True}
                if R720:                                       # Mac 14/nov: 720p - the same 1920x1080 page captured at 2/3
                    a["clip"] = {"x": 0, "y": 0, "width": 1920, "height": 1080, "scale": 2 / 3}   # (measured: 1280x720,
                return base64.b64decode(cdp.send("Page.captureScreenshot", a)["data"])         # +10% speed, -40% size)
            return pg.screenshot(type="jpeg", quality=92)

        def grava(e):
            ff = _ffmpeg(e, mp4)
            try:
                for j in range(n):
                    pg.evaluate(f"render10({j / FPS + off:.4f})")
                    ff.stdin.write(quadro())
                ff.stdin.close()
            except (BrokenPipeError, OSError):                       # the encoder died (a GPU that refused a session)
                pass
            ff.wait()
            return ff.returncode, (ff.stderr.read() or b"").decode("utf-8", "replace")
        try:
            rc, erro = grava(enc)
            if rc and enc != "libx264":                              # the GPU refused this block: redone on the CPU
                rc, erro = grava("libx264")
                enc = "libx264"
        finally:
            if pegou:
                _SESSOES.release()
        b.close()
    if rc:
        raise RuntimeError(f"ffmpeg falhou no bloco {idx}: {erro.strip()[-160:]}")
    return idx, kind, round(time.time() - t0, 1), n


def _workers(gpu):
    """How many blocks at once: logical cores minus room for the rest, capped by free RAM (a Chromium page with its frames
    needs about 0.7 GB); with the GPU encoding, the CPU only draws, so more fit."""
    import render_hw
    try:
        _, livre = render_hw.memoria_gb()
    except Exception:                                            # noqa: BLE001
        livre = 8.0
    nucleos = os.cpu_count() or 4
    por_cpu = nucleos - 2 if gpu else max(2, (nucleos - 2) * 2 // 3)
    if MAC and gpu:              # Mac (13/nov, M3 8 cores): Metal draws and VideoToolbox encodes - 8 at once gave 84 frames/s
        por_cpu = nucleos
    return max(2, min(24, por_cpu, int((livre or 8) / 0.7)))


# ── main ───────────────────────────────────────────────────────────────────────────────────────────
def main():
    global R, SE
    if MAC and os.environ.get("DG_PRIORIDADE_BAIXA", "1") != "0":   # Mac 14/nov: the video yields to the student's apps (the
        try:                                                      # Mac froze while 8 renders + cuts + the Flow + the next
            os.nice(8)                                            # video ran); idle, it gets the same CPU as before
        except OSError:
            pass
    R = carrega_roteiro(os.environ["MOTOR_ROTEIRO"])
    import doc_pecas, visual_do_estilo                            # 24/dez: o estilo do projeto manda no visual
    quer = visual_do_estilo.pedido(JOB.parent)
    if quer and quer not in doc_pecas.THEMES:
        log(f"  ⛔ PAROU: o estilo pede o visual '{quer}', que o motor não conhece. Nada foi desenhado.")
        sys.exit(5)
    if quer:
        os.environ["DOCGERAL_TEMA"] = quer                        # workers e efeitos sonoros leem daqui
    import doc_engine
    SE = doc_engine
    visual_do_estilo.anota(JOB, doc_pecas.THEME.get("name") or "")
    if quer and doc_pecas.THEME.get("name") != quer:
        log(f"  ⛔ PAROU: o estilo pede o visual '{quer}' e o motor carregou '{doc_pecas.THEME.get('name')}'.")
        sys.exit(5)
    log(f"  visual do vídeo: {doc_pecas.THEME.get('name')}")
    SE.use_images(IMG)
    for d in (JOB, IMG, SEG, VOZ):
        d.mkdir(parents=True, exist_ok=True)
    log(f"roteiro: {len(R.B)} blocos, {sum(len(b['t'].split()) for b in R.B)} palavras")

    import efeitos                                                # the film effects' frames, cut once (efeitos.py)
    fx_th = threading.Thread(target=efeitos.prepara, args=(SE.TEMA,), daemon=True)
    if not os.environ.get("CADERNO_SO_VOZ"):
        threading.Thread(target=drawings, daemon=True).start()   # pictures from t=0, beside the voice
        fx_th.start()
    words, wav = voice()
    total = base.duracao_ffprobe(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                                 str(wav)], capture_output=True, text=True).stdout)
    log(f"voz: {total:.1f}s ({total / 60:.1f} min)")
    if os.environ.get("CADERNO_SO_VOZ"):
        return

    P, k = [], 0                                                  # block timings (absolute frame boundaries: no drift)
    for i, b in enumerate(R.B):
        n = len(b["t"].split())
        P.append([i, words[k:k + n]])
        k += n
    starts = [0.0] + [max(0.0, ws[0][1] - LEAD) for _, ws in P[1:]]
    ends = starts[1:] + [total + TAIL]
    P = [(i, ws, s0, s1) for (i, ws), s0, s1 in zip(P, starts, ends)]
    f0 = [round(s * FPS) for s in starts] + [round((total + TAIL) * FPS)]
    NF = [f0[i + 1] - f0[i] for i in range(len(P))]
    OFF = [f0[i] / FPS - starts[i] for i in range(len(P))]
    fx_th.join()
    SE.FXP = efeitos.plano(R.B, [s1 - s0 for _, _, s0, s1 in P], R.HOOK, SE.TEMA)
    if efeitos.LIGADO:
        fxs = list(SE.FXP.values())
        log(f"  efeitos: {sum('in' in f for f in fxs)} flashes de luz, {sum('vint' in f for f in fxs)} vintage, poeira em tudo")

    def ready(i):
        b = R.B[i]
        need = [b["img"]] if b["k"] == "cena" and b.get("img") else []
        need += [it["img"] for it in b.get("seq") or [] if it.get("img")]
        if b["k"] == "p":
            need = content_drawings(b.get("c"))
        return all(pic(x) is not None for x in need)

    import trava_render                                           # one render at a time on this computer: the next
    vez = trava_render.vez(log=log, quem=JOB.parent.name)        # video prepares meanwhile (the pictures keep coming)
    vez.__enter__()
    import render_hw                                              # the GPU encoder, tested once (1-second encode)
    enc, info = render_hw.escolhe_encoder(os.environ.get("DG_RENDER_GPU", "auto"))
    os.environ["DG_ENCODER"] = enc                                # the workers read it
    log("  " + render_hw.descreve(enc, info))
    if os.environ.get("DG_CHROMIUM_GPU", "auto") == "auto":      # drawing on the GPU, only if it draws right
        ok, nota = testa_desenho_gpu()
        os.environ["DG_CHROMIUM_GPU"] = "1" if ok else "0"
        log(f"  desenho das cenas: {'GPU' if ok else 'CPU'} ({nota})")
    workers = RENDER_WORKERS or _workers(enc != "libx264" or os.environ["DG_CHROMIUM_GPU"] == "1")
    log(f"  render: {workers} cenas ao mesmo tempo ({os.cpu_count()} núcleos lógicos)")
    import multiprocessing
    # 2 GPU encoder sessions at most (v21 used 8): a GeForce took only 3 at once when measured (22/jul), and other programs
    # on the same PC may need theirs; a block that finds no free session is encoded on the CPU (never a broken block)
    sessoes = multiprocessing.get_context("spawn").Semaphore(int(os.environ.get("DG_GPU_SESSOES", "2") or "2"))
    t_r, pending, futs = time.time(), list(range(len(P))), {}
    if SE.CLIPES and hasattr(SE, "pedidos_de_clip"):              # Mac (14/nov): every block's footage cut side by side,
        from concurrent.futures import ThreadPoolExecutor as _TP   # in block order, while the workers start
        pedidos = []
        for i in range(len(P)):
            try:
                pedidos += SE.pedidos_de_clip(R.B[i], P[i][1], P[i][2], P[i][3] - P[i][2])
            except Exception:                                    # noqa: BLE001 - the page cuts it itself, as before
                pass
        ex_clip = _TP(int(os.environ.get("DG_CORTES_PARALELO", "3") or "3"))   # 3: beside the 8 renders (6 froze the Mac)
        for s, d in pedidos:
            ex_clip.submit(SE.clip_frames, s, d)
        ex_clip.shutdown(wait=False)
        log(f"  filmagens: {len(pedidos)} tomadas cortadas {ex_clip._max_workers} por vez antes do render")
    with ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context("spawn"),
                             initializer=_inicia_worker, initargs=(sessoes,)) as ex:
        cedo = os.environ.get("DG_RENDER_CEDO") == "1"
        if not cedo and not DONE["codex"]:                   # 29/nov (o aluno): o render SO comeca com TODAS as midias prontas
            log("  render: esperando TODAS as imagens chegarem antes de começar")
        avisou_t = time.time()
        while pending or futs:
            if not cedo and not DONE["codex"]:
                if time.time() - avisou_t > 300:
                    avisou_t = time.time()
                    log("  render: ainda esperando as imagens (nenhuma cena é renderizada antes de todas chegarem)")
                time.sleep(2)
                continue
            if FALTA_PARADA and not cedo and not futs:
                break                                        # 29/nov: faltou imagem = nada e renderizado; o video para
            if FALTA_PARADA and not futs and pending and DONE["codex"] and not any(ready(i) for i in pending):
                break                                        # 28/nov: so sobrou o que depende das imagens que faltaram
            for i in list(pending):
                if ONLY and i not in ONLY and (SEG / f"{i:02d}_{R.B[i]['k']}.mp4").exists():
                    pending.remove(i)                        # a block that stays as it was: its segment is reused
                    continue
                if not ready(i):
                    continue
                kind = R.B[i]["k"]
                try:
                    pagina = build(i, P, NF[i])
                except Exception as e:                       # one broken block never stops the run: it becomes a scene
                    log(f"  AVISO: bloco {i} ({R.B[i].get('p') or kind}) falhou — {type(e).__name__}: {str(e)[:90]}; vira cena")
                    c = R.B[i].get("c") or {}
                    vizinhas = [R.B[j].get("img") for j in (i - 1, i + 1, i - 2, i + 2) if 0 <= j < len(R.B)]
                    img = SE.imagem_de_reserva(c.get("img"), R.B[i].get("img"), *vizinhas, *R.DESENHOS) \
                        if hasattr(SE, "imagem_de_reserva") else (c.get("img") if isinstance(c.get("img"), str)
                                                                  else (R.B[i].get("img") or next(iter(R.DESENHOS), "")))
                    R.B[i] = {"k": "cena", "t": R.B[i]["t"], "img": img, **({"clip": R.B[i]["clip"]} if R.B[i].get("clip") else {})}
                    kind = "cena"
                    pagina = build(i, P, NF[i])
                hp = SEG / f"{i:02d}_{kind}.html"
                h = clamp(re.sub(r"<div class='tag'>[^<]*</div>", "", pagina), P[i][3] - P[i][2])
                h = cta_widget(h, R.B[i]["t"], P[i][1], P[i][2])
                try:
                    h = qr_overlay(h, R.B[i]["t"], P[i][1], P[i][2], P[i][3] - P[i][2], i, len(R.B))   # 21/nov: o QR do canal
                except Exception as e_qr:                    # noqa: BLE001 - nunca derruba o bloco
                    log(f"  AVISO: QR do bloco {i} falhou — {type(e_qr).__name__}: {str(e_qr)[:80]}")
                h = h.replace("</body></html>", R10 + "</body></html>")
                mp4_i = SEG / f"{i:02d}_{kind}.mp4"
                if hp.exists() and mp4_i.exists() and mp4_i.stat().st_size > 1000 and hp.read_text(encoding="utf-8") == h \
                        and (SEG / f"{i:02d}_{kind}.ok").exists():
                    pending.remove(i)                        # 28/nov: Continuar reaproveita o bloco ja feito, igualzinho
                    BLOCK_TOOK[i] = [kind, NF[i], 0.0, round(time.time() - T_ALL, 1)]
                    continue
                hp.write_text(h, encoding="utf-8")
                (SEG / f"{i:02d}_{kind}.ok").unlink(missing_ok=True)
                futs[ex.submit(render_block, (i, kind, str(hp), NF[i], OFF[i]))] = i
                pending.remove(i)
            done = [f for f in futs if f.done()]
            for f in done:
                idx, kind, secs, n = f.result()
                (SEG / f"{idx:02d}_{kind}.ok").write_text("ok", encoding="utf-8")
                BLOCK_TOOK[idx] = [kind, n, secs, round(time.time() - T_ALL, 1)]
                log(f"  bloco {idx:02d} {kind:8s} {n:4d} quadros em {secs:5.1f}s   ({len(BLOCK_TOOK)}/{len(ONLY) if ONLY else len(P)})")
                del futs[f]
            if not done:
                time.sleep(1.0)
    mark("render", t_r)
    if FALTA_PARADA:                                              # 28/nov: nunca entrega video com imagem trocada em massa
        sem = sorted(k for k in FALTA_PARADA if not (IMG / f"{k}.png").exists())
        (JOB / "FALTAM_IMAGENS.json").write_text(json.dumps({"faltam": sem, "blocos_prontos": len(BLOCK_TOOK)},
                                                            ensure_ascii=False, indent=1), encoding="utf-8")
        log(f"  ⛔ PARADO: faltam {len(sem)} imagens de IA ({', '.join(sem[:6])}{'…' if len(sem) > 6 else ''}). "
            f"{len(BLOCK_TOOK)} blocos já estão prontos e serão reaproveitados. Termine as imagens (DarkPlanner / logar o Flow) "
            f"e clique Continuar.")
        sys.exit(4)
    (JOB / "FALTAM_IMAGENS.json").unlink(missing_ok=True)

    t_m = time.time()
    lst = JOB / "_lista.txt"
    segs = [(SEG / ("%02d_%s.mp4" % (i, R.B[i]["k"]))).as_posix() for i in range(len(P))]
    lst.write_text("".join(f"file '{s}'\n" for s in segs), encoding="utf-8")
    visual = JOB / "_visual.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(visual)], check=True)
    vd = "%.6f" % base.duracao_ffprobe(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                                       "csv=p=0", str(visual)], capture_output=True, text=True).stdout)
    import sfx_lib                                  # sound design: every motion's sound + a sound on a change of block
    ev = []
    for i in range(len(P)):
        cut = CUT_SFX.get(R.B[i]["k"])
        if i and cut:
            ev.append([starts[i] - .06, cut, {}])
        f = SEG / f"{i:02d}_sfx.json"
        if f.exists():
            ev += [[starts[i] + t, n, x] for n, t, x in json.loads(f.read_text(encoding="utf-8"))]
    if os.environ.get("DG_SOM_ABERTURA") != "1":    # 22/dez: nenhum efeito na abertura (todo video comecava igual)
        ev = [e for e in ev if e[0] >= 3.0]
    if (os.environ.get("DOCGERAL_TEMA") or "").lower() == "antigo":    # 24/dez: a referência não usa efeitos sonoros
        ev = []
    if os.environ.get("DG_SONS") != "1":            # 31/dez (pedido do aluno): sem sons de efeito em nenhum estilo
        ev = []
    log(f"  sfx: {sfx_lib.mix(ev, float(vd), JOB / 'sfx.wav')} sons")
    ins, bed, mx = [], "", "[v][s]amix=inputs=2"
    if MUSICA:                                       # the music bed: crossfaded loop, under the voice, breathing
        import musica
        hook_s = starts[R.HOOK] if R.HOOK else None  # the hook's music is higher
        b, g, under, pausa = musica.cama_pronta(musica.faixas_de(MUSICA), wav, float(vd), JOB, MUSICA_DB, hook_s=hook_s)
        ins, bed, mx = ["-i", str(b)], f"[3:a]volume={g:.2f}dB[m];", "[v][s][m]amix=inputs=3"
        log(f"  música: {under} LUFS sob a voz, {pausa} LUFS nas pausas ({Path(MUSICA).name})")
    fc = (f"[1:a]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[v];[2:a]volume=1.6[s];{bed}"
          f"{mx}:normalize=0:duration=longest,alimiter=limit=0.95,apad=whole_dur={vd}[a]")
    FINAL.parent.mkdir(parents=True, exist_ok=True)
    parcial = FINAL.with_name(FINAL.stem + ".parcial.mp4")           # a run cut in the middle never leaves a half MP4
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(visual), "-i", str(wav), "-i", str(JOB / "sfx.wav"), *ins,
                    "-filter_complex", fc, "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-t", vd,
                    "-movflags", "+faststart", str(parcial)], check=True, timeout=900)
    os.replace(parcial, FINAL)                                       # with the final name only once it is whole
    if MUSICA:
        Path(ins[1]).unlink(missing_ok=True)
    mark("mixagem", t_m)
    vez.__exit__(None, None, None)                                # the next video's render may start (process exit
                                                                  # releases it too, on any failure above)
    MARKS["TOTAL"] = [0.0, round(time.time() - T_ALL, 1)]
    (JOB / "tempos.json").write_text(json.dumps({"etapas": MARKS, "video_s": float(vd), "imagens_s": IMG_TOOK,
                                                 "blocos": BLOCK_TOOK}, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"pronto -> {FINAL}  ({FINAL.stat().st_size / 1e6:.0f} MB, {os.environ.get('DG_RESOLUCAO') or '1080'}p {FPS} fps)  vídeo {float(vd) / 60:.2f} min, "
        f"processo {(time.time() - T_ALL) / 60:.1f} min")


if __name__ == "__main__":
    main()
