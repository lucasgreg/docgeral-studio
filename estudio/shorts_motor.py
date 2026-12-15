"""Shorts (Doc Geral Studio, 8/dez): fatia um vídeo longo em Shorts verticais 9:16.

Roda SEMPRE num processo separado do estúdio (o estúdio só chama `python shorts_motor.py <comando> <id>`):
  prepara <id>      -> palavras com tempo (do estúdio ou ouvidas pelo whisper-cli) + frases + formato de cada trecho
  analisa <id>      -> a IA escolhe os melhores momentos (analise.json)
  render <id> k,k   -> corta, põe em pé, legenda grande palavra por palavra, frase de gancho no topo

Dados em dados/shorts/<id>/ (fonte.json, estado.json, palavras.json, frases.json, trechos.json, analise.json, cortes/).
Saída final em output/<nome do vídeo>/shorts/NN - título.mp4 + shorts.txt (título, descrição).
Nunca mexe no motor/ nem nos projetos: só LÊ words.json / roteiro.json / pedido.json do vídeo do estúdio.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent
DADOS = RAIZ / "dados" / "shorts"
PROJETOS = RAIZ / "projetos"
OUTPUT = RAIZ / "output"
FONTES = RAIZ / "assets" / "fonts"
WHISPER_MODELO = RAIZ / "dados" / "whisper" / "ggml-base.bin"
W, H = 1080, 1920
MIN_S, MAX_S = float(os.environ.get("DG_SHORTS_MIN", "18")), float(os.environ.get("DG_SHORTS_MAX", "58"))
IAS = ("deepseek", "gemini", "codex")          # o Claude só se o aluno pedir (gasta o limite de 5 h dele)

IDIOMAS = {"pt": "Português", "en": "English", "es": "Español", "fr": "Français", "de": "Deutsch", "it": "Italiano",
           "cs": "Čeština", "pl": "Polski", "uk": "Українська", "ru": "Русский", "nl": "Nederlands", "sk": "Slovenčina",
           "hu": "Magyar", "ro": "Română", "ko": "한국어", "ja": "日本語", "tr": "Türkçe", "el": "Ελληνικά"}


# ------------------------------------------------------------------ arquivos
def pasta(sid):
    return DADOS / sid


def le(p, padrao=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return padrao


def grava(p, obj):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def estado(sid, **kw):
    f = pasta(sid) / "estado.json"
    e = le(f, {}) or {}
    e.update(kw, t=time.time())
    grava(f, e)


def log(sid, msg):
    with open(pasta(sid) / "log.txt", "a", encoding="utf-8") as fh:
        fh.write(time.strftime("%H:%M:%S ") + str(msg) + "\n")


def duracao(video):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                       capture_output=True, text=True)
    m = re.search(r"[\d.]+", r.stdout or "")
    return float(m.group(0)) if m else 0.0


def tamanho(video):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                        "-of", "csv=p=0", str(video)], capture_output=True, text=True)
    m = re.search(r"(\d+),(\d+)", r.stdout or "")          # a primeira linha com os números (ffprobe 9 repete)
    return (int(m.group(1)), int(m.group(2))) if m else (1920, 1080)


# ------------------------------------------------------------------ 1. preparar
def _palavras_estudio(slug):
    """O vídeo do estúdio já tem o tempo de cada palavra (words.json = os tokens do roteiro, na ordem)."""
    w = le(PROJETOS / slug / "motor" / "words.json", [])
    return [[str(x[0]), float(x[1]), float(x[2])] for x in w if len(x) >= 3]


def _trechos_estudio(slug, palavras):
    """Cada bloco do vídeo: cena (filmagem/foto: recorte em pé, tela cheia) ou gráfico (inteiro, fundo desfocado),
    e se usa filmagem de canal do YouTube (risco de Content ID no Short)."""
    r = le(PROJETOS / slug / "diretor" / "roteiro.json", {}) or {}
    B = r.get("B") or []
    ped = le(PROJETOS / slug / "pedido.json", {}) or {}
    op = ped.get("opcoes") if isinstance(ped.get("opcoes"), dict) else {}
    legenda_no_video = (op or {}).get("legenda") not in ("nao", False)
    n = sum(len(str(b.get("t") or "").split()) for b in B)
    if not B or n != len(palavras):
        return []
    out, k = [], 0
    for b in B:
        nb = len(str(b.get("t") or "").split())
        if not nb:
            continue
        s = palavras[k][1]
        k += nb
        yt = False
        for item in b.get("seq") or []:
            for c in item.get("clip") or []:
                cid = str(c[0]) if c else ""
                if cid and not cid.startswith(("px_", "pb_", "r_", "c_", "q_")):
                    yt = True
        # com legenda já gravada no vídeo, o recorte cortaria a legenda dos lados: fica tudo inteiro
        forma = "fit" if (b.get("k") != "cena" or legenda_no_video) else "crop"
        out.append([round(s, 3), None, forma, yt])
    for i in range(len(out)):
        out[i][1] = out[i + 1][0] if i + 1 < len(out) else palavras[-1][2] + 1.0
    return out


def _ouve(sid, video):
    """Vídeo importado: o whisper-cli do Mac ouve e marca cada palavra (grátis, ~30 s para 20 min)."""
    exe = shutil.which("whisper-cli") or "/opt/homebrew/bin/whisper-cli"
    if not Path(exe).exists() or not WHISPER_MODELO.exists():
        raise RuntimeError("falta o whisper-cli (brew install whisper-cpp) ou o modelo em dados/whisper/ggml-base.bin")
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "a.wav"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-vn", "-ar", "16000", "-ac", "1", str(wav)],
                       check=True)
        r = subprocess.run([exe, "-m", str(WHISPER_MODELO), "-f", str(wav), "-l", "auto", "-ml", "1", "-sow", "-oj",
                            "-of", str(Path(tmp) / "w"), "-np", "-t", str(max(2, os.cpu_count() or 4))],
                           capture_output=True, text=True)
        try:
            j = json.loads((Path(tmp) / "w.json").read_text(encoding="utf-8", errors="replace"))
        except (OSError, ValueError):
            raise RuntimeError("o whisper-cli não conseguiu ouvir o vídeo: " + (r.stderr or "")[-200:]) from None
    lang = ((j.get("result") or {}).get("language") or "").lower()[:2]
    pal = []
    for x in j.get("transcription") or []:
        t = (x.get("text") or "").strip()
        if not t or re.fullmatch(r"\[.*\]|\(.*\)", t):
            continue
        s, e = x["offsets"]["from"] / 1000.0, x["offsets"]["to"] / 1000.0
        if pal and not re.match(r"^\w", t, re.U) and t[0] in ".,!?;:%…'’\"":
            pal[-1][0] += t                                 # pontuação solta gruda na palavra de antes
            pal[-1][2] = e
            continue
        pal.append([t, s, e])
    return pal, lang


def _frases(pal):
    """Frases com tempo (a IA escolhe por número de frase: o corte nunca corta palavra no meio)."""
    out, ini = [], 0
    for i, (w, s, e) in enumerate(pal):
        fim = re.search(r"[.!?…]['\"”’)]*$", w) is not None
        if (fim and i - ini >= 2) or i == len(pal) - 1 or (i - ini >= 45):
            txt = " ".join(x[0] for x in pal[ini:i + 1])
            out.append({"i": len(out), "a": ini, "b": i, "s": round(pal[ini][1], 2), "e": round(e, 2), "t": txt})
            ini = i + 1
    return out


def prepara(sid):
    f = le(pasta(sid) / "fonte.json", {}) or {}
    video = Path(f["video"])
    if not video.exists():
        raise RuntimeError(f"não achei o vídeo: {video}")
    estado(sid, etapa="preparando", msg="lendo o vídeo…", pct=5, erro="")
    if f.get("tipo") == "estudio":
        pal = _palavras_estudio(f["slug"])
        if not pal:
            raise RuntimeError("o projeto não tem mais o words.json (tempo das palavras)")
        trechos = _trechos_estudio(f["slug"], pal)
        log(sid, f"vídeo do estúdio: {len(pal)} palavras com tempo, {len(trechos)} blocos (sem transcrever nada)")
        if not trechos:
            log(sid, "roteiro.json não bate com as palavras: o formato vertical vai pelo padrão do vídeo")
    else:
        estado(sid, msg="ouvindo o vídeo (whisper, no próprio Mac)…", pct=15)
        t0 = time.time()
        pal, lang = _ouve(sid, video)
        if not pal:
            raise RuntimeError("o whisper não ouviu nenhuma fala no vídeo")
        if lang and not f.get("lang"):
            f["lang"] = lang
        trechos = []
        log(sid, f"vídeo importado: {len(pal)} palavras ouvidas em {time.time() - t0:.0f} s (idioma {lang or '?'})")
    f["duracao"] = round(duracao(video), 1)
    f["tamanho"] = tamanho(video)
    grava(pasta(sid) / "fonte.json", f)
    grava(pasta(sid) / "palavras.json", pal)
    grava(pasta(sid) / "frases.json", _frases(pal))
    grava(pasta(sid) / "trechos.json", trechos)
    estado(sid, etapa="pronto", msg="vídeo lido: falta escolher os momentos", pct=100)


# ------------------------------------------------------------------ 2. a IA escolhe os momentos
PROMPT = """You are a YouTube Shorts editor for a faceless documentary channel. The long video below already went viral; the
channel needs SUBSCRIBERS. Cut it into the {n} best standalone Shorts.

LONG VIDEO TITLE: {titulo}
LANGUAGE OF THE VIDEO: {idioma} ({lang}). Everything the viewer reads (titulo, gancho, descricao, cta) MUST be in {idioma}.

TRANSCRIPT, one sentence per line: [sentence number] (start seconds) text
{frases}

RULES FOR EACH SHORT
- It is a run of consecutive sentences: "de" = first sentence number, "ate" = last sentence number (inclusive).
- Length between {mn:.0f} and {mx:.0f} seconds (use the start seconds to measure). Best: 25-45 s.
- The FIRST sentence must hook a stranger in 2 seconds with NO context: a shocking number, a bold claim, a question, a
  conflict. Never start with a sentence that leans on what came before ("He then...", "This is why...", "So...", "But...").
- It must make sense alone, and END on a payoff (the reveal) or an open loop that makes people want the full video.
- Prefer moments with numbers, money, conflict, secrets, before/after, villains, irony, "nobody knows".
- Shorts must NOT overlap. Spread them across the whole video, not only the intro.
- "nota" 0-100 = your honest chance this Short gets views AND subscribers.

ANSWER ONLY JSON:
{{"cta": "4-6 words in {idioma} telling to watch the full video on the channel",
 "cortes": [{{"de": 12, "ate": 19, "nota": 88,
   "titulo": "Shorts title in {idioma}, max 70 characters, curiosity, no hashtags",
   "gancho": "2-6 punchy words in {idioma} shown on top of the screen",
   "descricao": "1-2 sentences in {idioma} + 3 hashtags",
   "porque": "one sentence IN PORTUGUESE explaining why this moment works"}}]}}"""


def _ajusta(c, fr):
    """Conserta o que a IA devolver fora da regra: tamanho entre MIN e MAX, dentro do vídeo."""
    try:
        de, ate = int(c.get("de")), int(c.get("ate"))
    except (TypeError, ValueError):
        return None
    if not fr:
        return None
    de, ate = max(0, min(de, len(fr) - 1)), max(0, min(ate, len(fr) - 1))
    if ate < de:
        de, ate = ate, de
    while ate > de and fr[ate]["e"] - fr[de]["s"] > MAX_S:
        ate -= 1
    while fr[ate]["e"] - fr[de]["s"] < MIN_S and ate + 1 < len(fr) and fr[ate + 1]["e"] - fr[de]["s"] <= MAX_S:
        ate += 1
    dur = fr[ate]["e"] - fr[de]["s"]
    if dur < 8 or dur > MAX_S + 4:
        return None
    try:
        nota = max(0, min(100, int(c.get("nota") or 0)))
    except (TypeError, ValueError):
        nota = 0
    lim = lambda s, n: re.sub(r"\s+", " ", str(s or "")).strip()[:n]
    return {"de": de, "ate": ate, "s": fr[de]["s"], "e": fr[ate]["e"], "dur": round(dur, 1), "nota": nota,
            "titulo": lim(c.get("titulo"), 100), "gancho": lim(c.get("gancho"), 60),
            "descricao": str(c.get("descricao") or "").strip()[:600], "porque": lim(c.get("porque"), 300)}


def _risco(c, trechos):
    """% do Short em blocos com filmagem de canal do YouTube (o resto é foto, banco grátis, gráfico ou IA)."""
    if not trechos:
        return None
    tot = yt = 0.0
    for s, e, _forma, eh_yt in trechos:
        x = max(0.0, min(e, c["e"]) - max(s, c["s"]))
        tot += x
        yt += x if eh_yt else 0
    return round(100 * yt / tot) if tot else None


def analisa(sid, n=8, claude=False):
    f = le(pasta(sid) / "fonte.json", {}) or {}
    fr = le(pasta(sid) / "frases.json", []) or []
    if not fr:
        raise RuntimeError("o vídeo ainda não foi lido")
    trechos = le(pasta(sid) / "trechos.json", []) or []
    lang = (f.get("lang") or "en")[:2]
    estado(sid, etapa="analisando", msg=f"a IA está escolhendo os {n} melhores momentos…", pct=20, erro="")
    sys.path.insert(0, str(RAIZ / "motor"))
    os.environ["ESP_MOTORES_DIR"] = str(pasta(sid))
    import llm                                                    # noqa: E402  (a fila barata do estúdio)
    linhas = "\n".join(f"[{x['i']}] ({x['s']:.0f}) {x['t']}" for x in fr)
    p = PROMPT.format(n=n, titulo=f.get("titulo") or f.get("nome") or "", idioma=IDIOMAS.get(lang, lang), lang=lang,
                      frases=linhas, mn=MIN_S, mx=MAX_S)
    so = IAS + (("claude",) if claude else ())
    t0 = time.time()
    obj, nota = llm.ask_json(p, effort="medium", timeout=500, tag="shorts", tipo=dict,
                             exige=lambda o: isinstance(o.get("cortes"), list) and o["cortes"], so=so)
    if not obj:
        raise RuntimeError("nenhuma IA respondeu (" + nota + "). " +
                           ("" if claude else "Tente de novo mais tarde ou marque 'pode usar o Claude'."))
    log(sid, f"IA respondeu em {time.time() - t0:.0f} s: {len(obj['cortes'])} momentos")
    cortes = sorted((c for c in (_ajusta(c, fr) for c in obj["cortes"]) if c), key=lambda c: -c["nota"])
    final = []
    for c in cortes:                                               # sem sobrepor: fica o de nota maior
        if all(c["e"] <= o["s"] or c["s"] >= o["e"] for o in final):
            c["risco_yt"] = _risco(c, trechos)
            final.append(c)
    final.sort(key=lambda c: c["s"])
    for k, c in enumerate(final):
        c["k"] = k
    grava(pasta(sid) / "analise.json", {"cta": str(obj.get("cta") or "")[:60], "cortes": final, "t": time.time(),
                                         "ia": nota})
    estado(sid, etapa="pronto", msg=f"{len(final)} momentos escolhidos: confira e gere os Shorts", pct=100)


# ------------------------------------------------------------------ 3. render
def _fonte(tam):
    from PIL import ImageFont
    for nome in ("Inter-ExtraBold.ttf", "BarlowCondensed-Bold.ttf"):
        p = FONTES / nome
        if p.exists():
            return ImageFont.truetype(str(p), tam)
    return ImageFont.load_default()


def _limpa(w):
    return re.sub(r"^[\"'“”‘’(\[]+|[\"'“”‘’)\],.;:!?…]+$", "", w).upper()


CAP_Y, CAP_H = 1270, 330                                           # faixa da legenda (logo abaixo do vídeo no meio)


def _quadro_legenda(palavras, destaque):
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (W, CAP_H), (0, 0, 0, 0))
    if not palavras:
        return img
    d = ImageDraw.Draw(img)
    tam = 92
    while True:
        fnt = _fonte(tam)
        esp = d.textlength(" ", font=fnt)
        larg = [d.textlength(p, font=fnt) for p in palavras]
        if sum(larg) + esp * (len(palavras) - 1) <= W - 110 or tam <= 52:
            break
        tam -= 6
    total = sum(larg) + esp * (len(palavras) - 1)
    x = (W - total) / 2
    y = (CAP_H - tam) / 2 - 8
    for k, (p, lw) in enumerate(zip(palavras, larg)):
        cor = (255, 214, 0, 255) if k == destaque else (255, 255, 255, 255)
        d.text((x, y), p, font=fnt, fill=cor, stroke_width=8, stroke_fill=(0, 0, 0, 255))
        x += lw + esp
    return img


def _legendas(pal, s0, s1, tmp):
    """Legenda grande, 1 a 3 palavras por vez, a palavra falada em amarelo. Vira um 'vídeo' de PNGs com tempo
    (concat do ffmpeg): este ffmpeg não tem libass/drawtext."""
    ws = [(_limpa(w), max(s, s0) - s0, min(e, s1) - s0, bool(re.search(r"[.,;:!?…]['\"”’)]*$", w)))
          for w, s, e in pal if e > s0 and s < s1]
    ws = [x for x in ws if x[0]]
    grupos, cur = [], []
    for k, (w, s, e, pont) in enumerate(ws):
        cur.append((w, s, e))
        quebra = pont or len(cur) >= 3 or sum(len(x[0]) for x in cur) >= 14 or k == len(ws) - 1 or (
            k + 1 < len(ws) and ws[k + 1][1] - e > 0.45)
        if quebra:
            grupos.append(cur)
            cur = []
    linhas, n, t = [], 0, 0.0

    def quadro(img, dur):
        nonlocal n, t
        if dur <= 0.005:
            return
        f = tmp / f"cap{n:04d}.png"
        img.save(f)
        linhas.append(f"file '{f}'\nduration {dur:.3f}")
        n += 1
        t += dur

    vazio = _quadro_legenda([], 0)
    for gi, g in enumerate(grupos):
        if g[0][1] > t:
            quadro(vazio, g[0][1] - t)
        fim_g = g[-1][2] + 0.12
        if gi + 1 < len(grupos):
            prox = grupos[gi + 1][0][1]
            fim_g = prox if prox - g[-1][2] < 0.45 else min(fim_g, prox)
        palavras = [x[0] for x in g]
        for k, (_w, s, _e) in enumerate(g):
            fim = g[k + 1][1] if k + 1 < len(g) else fim_g
            quadro(_quadro_legenda(palavras, k), max(0.0, fim - max(s, t)))
    quadro(vazio, max(0.05, (s1 - s0) - t + 0.5))
    linhas.append(linhas[-1].split("\n")[0])                      # o concat repete o último arquivo sem duração
    lst = tmp / "legenda.txt"
    lst.write_text("ffconcat version 1.0\n" + "\n".join(linhas) + "\n", encoding="utf-8")
    return lst


def _caixa_texto(txt, tam, larg_max, cor_fundo, cor_txt, max_linhas=3):
    """Texto em caixa (gancho no topo / chamada no fim)."""
    from PIL import Image, ImageDraw
    txt = re.sub(r"\s+", " ", txt or "").strip()
    rasc = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    while True:
        fnt = _fonte(tam)
        linhas, cur = [], ""
        for p in txt.split(" "):
            t = (cur + " " + p).strip()
            if rasc.textlength(t, font=fnt) <= larg_max or not cur:
                cur = t
            else:
                linhas.append(cur)
                cur = p
        if cur:
            linhas.append(cur)
        if len(linhas) <= max_linhas or tam <= 40:
            break
        tam -= 6
    alt_l = int(tam * 1.18)
    pad = 34
    lw = max(rasc.textlength(l, font=fnt) for l in linhas) if linhas else 0
    img = Image.new("RGBA", (int(lw + pad * 2), alt_l * len(linhas) + pad * 2 - int(tam * .18)), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, img.width - 1, img.height - 1], radius=26, fill=cor_fundo)
    for k, l in enumerate(linhas):
        d.text(((img.width - rasc.textlength(l, font=fnt)) / 2, pad + k * alt_l - int(tam * .12)), l, font=fnt,
               fill=cor_txt)
    return img


def _expr(trechos, s0, s1, forma):
    """'between(t,a,b)+...' dos trechos de uma forma, no tempo do Short."""
    partes = []
    for s, e, f, _yt in trechos:
        a, b = max(s, s0) - s0, min(e, s1) - s0
        if f == forma and b > a:
            partes.append(f"between(t,{a:.3f},{b:.3f})")
    return "+".join(partes)


def _nome_arquivo(s):
    s = re.sub(r"[\\/:*?\"<>|#]+", " ", s or "").strip()
    return re.sub(r"\s+", " ", s)[:80] or "short"


def render(sid, ks):
    f = le(pasta(sid) / "fonte.json", {}) or {}
    an = le(pasta(sid) / "analise.json", {}) or {}
    pal = le(pasta(sid) / "palavras.json", []) or []
    trechos = le(pasta(sid) / "trechos.json", []) or []
    video = Path(f["video"])
    cortes = {c["k"]: c for c in an.get("cortes") or []}
    ks = [k for k in ks if k in cortes]
    if not ks:
        raise RuntimeError("nenhum momento marcado")
    forma_padrao = f.get("forma") or "crop"
    saida = OUTPUT / _nome_arquivo(f.get("nome") or video.stem) / "shorts"
    saida.mkdir(parents=True, exist_ok=True)
    (pasta(sid) / "cortes").mkdir(exist_ok=True)
    vw, vh = f.get("tamanho") or tamanho(video)
    feitos = le(pasta(sid) / "feitos.json", {}) or {}
    for i, k in enumerate(ks):
        c = cortes[k]
        estado(sid, etapa="gerando", msg=f"Short {i + 1} de {len(ks)}: {c['titulo'][:50]}", pct=int(100 * i / len(ks)),
               erro="")
        s0, s1 = max(0.0, c["s"] - 0.08), c["e"] + 0.35
        dur = s1 - s0
        tr = trechos or [[0.0, 10 ** 6, forma_padrao, False]]
        with tempfile.TemporaryDirectory() as tmpd:
            tmp = Path(tmpd)
            lst = _legendas(pal, s0, s1, tmp)
            topo = _caixa_texto(c.get("gancho") or c.get("titulo") or "", 68, W - 160, (255, 255, 255, 245),
                                (10, 10, 10, 255))
            topo.save(tmp / "topo.png")
            cta = an.get("cta") or ""
            fim = _caixa_texto(cta, 54, W - 200, (255, 214, 0, 250), (10, 10, 10, 255), 2) if cta else None
            if fim:
                fim.save(tmp / "fim.png")
            crop = _expr(tr, s0, s1, "crop")
            fit = _expr(tr, s0, s1, "fit")
            cw = int(vh * 9 / 16) // 2 * 2
            # só os ramos que este Short usa: um ramo jogado num nullsink fazia o ffmpeg perder quadros
            ramo_fit = (f"scale=270:480:force_original_aspect_ratio=increase,crop=270:480,gblur=sigma=10,"
                        f"eq=brightness=-0.18:saturation=0.85,scale={W}:{H}[bg]",
                        f"scale={W}:-2:flags=lanczos[fg]", f"[bg][fg]overlay=(W-w)/2:(H-h)/2-40")
            ramo_crop = f"crop={min(cw, vw)}:{vh},scale={W}:{H}:flags=lanczos"
            if not fit:
                fc = [f"[0:v]setsar=1,{ramo_crop}[base]"]
            elif not crop:
                fc = [f"[0:v]setsar=1,split=2[va][vb]", f"[va]{ramo_fit[0]}", f"[vb]{ramo_fit[1]}", f"{ramo_fit[2]}[base]"]
            else:
                fc = [f"[0:v]setsar=1,split=3[va][vb][vc]", f"[va]{ramo_fit[0]}", f"[vb]{ramo_fit[1]}",
                      f"{ramo_fit[2]}[fit]", f"[vc]{ramo_crop}[crop]", f"[fit][crop]overlay=0:0:enable='{crop}'[base]"]
            base_v = "[base]"
            fc.append(f"[1:v]fps=24,format=rgba[cap]")
            fc.append(f"{base_v}[cap]overlay=0:{CAP_Y}:eof_action=pass[v1]")
            fc.append(f"[v1][2:v]overlay=(W-w)/2:170[v2]")
            ult = "[v2]"
            ins = ["-ss", f"{s0:.3f}", "-i", str(video),                    # o fim vai no -t da SAÍDA: o -to/-t na entrada
                   #                                                   é ignorado por este ffmpeg (9.0) em trechos > ~25 s
                   "-f", "concat", "-safe", "0", "-i", str(lst),
                   "-loop", "1", "-t", f"{dur:.3f}", "-i", str(tmp / "topo.png")]
            if fim:
                ins += ["-loop", "1", "-t", f"{dur:.3f}", "-i", str(tmp / "fim.png")]
                fc.append(f"[v2][3:v]overlay=(W-w)/2:{CAP_Y - 190}:enable='gte(t,{max(0.0, dur - 3.2):.2f})'[v3]")
                ult = "[v3]"
            fc.append(f"{ult}format=yuv420p[vout]")
            fc.append(f"[0:a]afade=t=in:d=0.05,afade=t=out:st={max(0.0, dur - 0.3):.2f}:d=0.3[aout]")
            mp4 = pasta(sid) / "cortes" / f"{k:02d}.mp4"
            cmd = ["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(fc), "-map", "[vout]", "-map",
                   "[aout]", "-t", f"{dur:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                   "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(mp4)]
            (pasta(sid) / "ultimo_ffmpeg.txt").write_text(" | ".join(cmd), encoding="utf-8")
            t0 = time.time()
            r = subprocess.run(cmd, capture_output=True, text=True)
            if r.returncode != 0 or not mp4.exists():
                log(sid, "ffmpeg falhou: " + (r.stderr or "")[-1500:])
                raise RuntimeError("o ffmpeg não conseguiu montar o Short " + str(k + 1) + ": " + (r.stderr or "")[-300:])
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "1.2", "-i", str(mp4), "-frames:v", "1", "-vf",
                            "scale=360:-2", str(pasta(sid) / "cortes" / f"{k:02d}.jpg")], capture_output=True)
            log(sid, f"Short {k + 1}: {dur:.1f} s montado em {time.time() - t0:.0f} s")
        nome = f"{k + 1:02d} - {_nome_arquivo(c['titulo'])}.mp4"
        for velho in saida.glob(f"{k + 1:02d} - *.mp4"):
            velho.unlink()
        shutil.copy2(mp4, saida / nome)
        feitos[str(k)] = {"arquivo": str(saida / nome), "t": time.time(), "titulo": c["titulo"], "dur": round(dur, 1)}
        grava(pasta(sid) / "feitos.json", feitos)
        _texto_saida(saida, an, feitos)
    estado(sid, etapa="pronto", msg=f"{len(ks)} Short(s) prontos em output/{saida.parent.name}/shorts", pct=100,
           pasta_saida=str(saida))


def _texto_saida(saida, an, feitos):
    cortes = {c["k"]: c for c in an.get("cortes") or []}
    blocos = []
    for k in sorted(int(x) for x in feitos):
        c = cortes.get(k)
        if not c:
            continue
        blocos.append(f"{k + 1:02d} - {c['titulo']}\n{c.get('descricao') or ''}\n"
                      f"(trecho {int(c['s'] // 60)}:{int(c['s'] % 60):02d} a {int(c['e'] // 60)}:{int(c['e'] % 60):02d} "
                      f"do vídeo longo · {c['dur']} s)")
    (saida / "shorts.txt").write_text(
        "Títulos e descrições dos Shorts. No YouTube, em cada Short, ponha o vídeo longo em 'Vídeo relacionado'.\n\n"
        + "\n\n".join(blocos) + "\n", encoding="utf-8")


# ------------------------------------------------------------------ linha de comando
def main():
    cmd, sid = sys.argv[1], sys.argv[2]
    try:
        os.nice(8)
    except OSError:
        pass
    try:
        if cmd == "prepara":
            prepara(sid)
            if (le(pasta(sid) / "fonte.json", {}) or {}).get("auto_analisa"):
                analisa(sid, int((le(pasta(sid) / "fonte.json", {}) or {}).get("n") or 8))
        elif cmd == "analisa":
            analisa(sid, int(sys.argv[3]) if len(sys.argv) > 3 else 8, len(sys.argv) > 4 and sys.argv[4] == "claude")
        elif cmd == "render":
            render(sid, [int(x) for x in sys.argv[3].split(",") if x.strip().isdigit()])
    except Exception as e:                                         # noqa: BLE001
        import traceback
        log(sid, traceback.format_exc())
        estado(sid, etapa="erro", erro=str(e)[:400], msg="")
        sys.exit(1)


if __name__ == "__main__":
    main()
