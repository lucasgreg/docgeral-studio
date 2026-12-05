# -*- coding: utf-8 -*-
# DIRETOR DO DOC GERAL — a narration TXT in, the finished video out (motor.py renders the roteiro it writes).
# It does, by itself, what was done by hand for the approved Chaco video:
#   1 blocos   the narration cut into blocks on sentences (the text is kept word for word — it is also the voice)
#   2 plano    the AI reads the text in chunks: per block a scene (footage / photo) or one of the pieces, its content taken
#              from the text only; per subject a YouTube search, a real-photo search and a Codex prompt (the fallback);
#              where the hook ends, and the episode's title
#   3 busca    YouTube search (yt-dlp, free) and real-photo candidates (Wikimedia Commons / archive.org, free); with a
#              Pexels / Pixabay key, free stock for the subjects YouTube and the archives left short (never before them)
#   4 baixar   the first minutes of the chosen videos in 720p (--parar stops before, the list in baixar_proposto.json)
#   5 escolha  scene cuts -> numbered contact sheets; the AI looks at them and keeps the clean shots, per subject;
#              the AI also keeps only the real photos that truly show the subject
#   6 montar   footage first, then real photos, Codex last; the hook's blocks become fast cuts with the strongest pictures,
#              a hit on the first frame, a riser into the title card, the music a little higher until the title
#   7 roteiro  projetos/<slug>/diretor/roteiro.json for motor.py; --rodar renders it (the voice started at second zero)
# Every stage writes its result in the work folder (projetos/<slug>/diretor/) and is skipped on a rerun.
# AI: llm.py — the reserve queues the student set in the studio (Codex, Claude, Gemini, agy, DeepSeek for text).
#   python diretor.py projetos/x/roteiro.txt --slug x --voz <fish voice id> --rodar
import argparse
import ast
import inspect
import json
import math
import os
import re
import subprocess
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
import base  # noqa: E402  (the package's folders)
CLIPS = base.CLIPS                                                       # footage already downloaded: every video reuses it

os.environ.setdefault("ESP_CODEX_PARALELO", "6")   # the plan chunks and the shot sheets: 6 Codex calls at once (was 3)
import llm  # noqa: E402  (the AI queues)
import fontes_reais as FR  # noqa: E402
import estoque as EST  # noqa: E402
import filtro_adulto  # noqa: E402  (nothing for adults in the Wikipedia / archive.org photos)

FONT = str(base.FONTS / "Inter-SemiBold.ttf")
PALAVRAS_POR_S = 2.75            # narration pace used to estimate a block's length before the voice exists
FILMAGEM = {                     # how much footage (the studio's "Filmagem" option, DG_FILMAGEM)
    "muita": {"secao": 600, "inteiro_ate": 1200, "yt_top": 10, "max_videos": 30, "estoque": 36},   # recommended
    "normal": {"secao": 360, "inteiro_ate": 1200, "yt_top": 0, "max_videos": 18, "estoque": 30},
    "pouca": {"secao": 240, "inteiro_ate": 240, "yt_top": 0, "max_videos": 12, "estoque": 20},     # slow internet
}.get(os.environ.get("DG_FILMAGEM", "muita"), None) or {"secao": 600, "inteiro_ate": 1200, "yt_top": 10, "max_videos": 30,
                                                           "estoque": 36}
SECAO_S = FILMAGEM["secao"]      # a video longer than INTEIRO_ATE: only its first minutes come (a section)
INTEIRO_ATE = FILMAGEM["inteiro_ate"]   # up to this long it comes WHOLE (yt-dlp, 8 fragments at once) and is kept whole:
                                 # it used to be cut to 4 min after the whole download (the bandwidth was spent anyway)
MB_POR_S = .22                   # ~720p H.264 size, for the approval list
MAX_VIDEOS = FILMAGEM["max_videos"]
ESTOQUE_ASSUNTOS = FILMAGEM["estoque"]   # subjects that get free stock clips (every subject on screen, the most seen first)
YT_DOIS = FILMAGEM["yt_top"]     # the most-seen subjects that get a SECOND YouTube video (more to cut between)
IMG_DIR = None                   # the video's picture folder (photos), set by main: montar compares pictures by look
LOG = print
SEM_IA = False                   # --sem-imagem-ia: no AI pictures at all (footage, archive photos and free stock only)


def etapa(nome, **info):
    """One machine-readable line per stage: the studio turns it into the progress on screen."""
    print("@@ " + json.dumps(dict(info, etapa=nome), ensure_ascii=False), flush=True)


# ── 1. blocks ─────────────────────────────────────────────────────────────────────────────────────────
def frases(texto):
    t = re.sub(r"\s+", " ", texto).strip()
    parts = re.split(r"(?<=[.!?…])\s+(?=[\"“'(\[A-Z0-9¿¡ÀÁÂÃÉÊÍÓÔÕÚÇ])", t)
    out = []
    for p in parts:
        if out and re.search(r"\b(?:Mr|Mrs|Ms|Dr|St|Mt|Jr|Sr|vs|c|ca|No|Nr|Sra|Sr)\.$", out[-1]):
            out[-1] += " " + p
        else:
            out.append(p)
    return out


def _parte_longa(f, teto=42):
    """A sentence longer than `teto` words, cut at the comma/semicolon nearest its middle (then again if needed)."""
    w = f.split()
    if len(w) <= teto:
        return [f]
    marcas = [k + 1 for k, x in enumerate(w[:-4]) if x[-1] in ",;:—" and k >= 6]
    if not marcas:
        return [f]
    k = min(marcas, key=lambda k: abs(k - len(w) / 2))
    return _parte_longa(" ".join(w[:k]), teto) + _parte_longa(" ".join(w[k:]), teto)


def blocos(texto, minimo=14, maximo=38):
    """Blocks of about 14–38 words on sentence ends; the concatenation is the narration, word for word."""
    out, cur = [], ""
    for f in frases(texto):
        for p in _parte_longa(f):
            if cur and len((cur + " " + p).split()) > maximo:
                out.append(cur)
                cur = p
            else:
                cur = (cur + " " + p).strip()
            if len(cur.split()) >= minimo:
                out.append(cur)
                cur = ""
    if cur:
        if out and len(cur.split()) < 8:
            out[-1] += " " + cur
        else:
            out.append(cur)
    assert " ".join(out).split() == texto.split(), "os blocos perderam palavras"
    return out


# ── 2. the plan (AI) ──────────────────────────────────────────────────────────────────────────────────
AUTO = ["K1", "K2", "K3", "K4", "K5", "K6", "K7", "K8", "K9", "K11", "K12", "K13", "K14", "K15", "K17", "K19", "K21", "K22",
        "K23", "K24", "K25", "K26", "K27", "K28", "K29", "K30", "K31", "K33", "K34", "K35", "K36"]
# (K10, K18, K20 place things at exact spots of a picture and K16 quotes a document word for word: hand-made only)
DICAS = {
    "K1": "a key sentence of the narration as a statement; parts = [[text, highlighted?], ...], 2 highlighted phrases",
    "K2": "a question the narration asks the viewer", "K3": "a new part/chapter starts (n = 'PART II', title)",
    "K4": "3-5 short facts or ideas the narration lists", "K5": "a person introduced by name (role, years)",
    "K6": "an event with an exact date", "K7": "one specific place or object named, as a framed photo with a label",
    "K8": "2-3 places/objects named together", "K9": "two things contrasted side by side",
    "K11": "one striking number with its unit", "K12": "a count of things (a whole number)",
    "K13": "a numeric series over years (4+ points) as a line chart", "K14": "2-4 dated steps of one story, over a picture",
    "K15": "a span between two dates (then -> now)", "K17": "two competing theories or explanations",
    "K19": "places on a map: pins [lon, lat, NAME, 'R'|'L'], box [lon0, lat0, lon1, lat1] around them",
    "K21": "2-4 quantities compared as bars", "K22": "3-5 dated events on a timeline, each with a picture",
    "K23": "an expert and what they found", "K24": "a direct quote the narration attributes to someone",
    "K25": "one bold claim as a short statement", "K26": "a number as a pulsing counter (people, years, visitors)",
    "K27": "4-6 things/places named, as a mosaic", "K28": "a process in 3-5 steps",
    "K29": "a moment in the past (the colour fades to black and white)", "K30": "layers of ground, a cross-section",
    "K31": "a percentage of a whole", "K33": "a ranking of 3-5 items with values", "K34": "two quantities crossing over time",
    "K35": "a '1 in N' proportion", "K36": "a share or progress percentage (with its source)",
}
FOTO_KEYS = ("img", "bg", "imgs", "items", "left", "right")        # content fields that hold pictures
TETO_PALAVRAS = {"K1": ("parts", 14), "K2": ("q", 14), "K25": ("text", 16), "K24": ("quote", 18)}   # words that fit
QUASE = {"roughly", "about", "around", "approximately", "approx", "nearly", "almost", "close to", "closer to", "some", "circa"}
MAIS = {"more than", "over", "at least", "upwards of", "well over"}
MENOS = {"less than", "under", "fewer than", "below"}
OPC_TXT = {"sub", "note", "source", "kicker", "years", "sub_a", "sub_b", "role", "pre", "suf", "label"}   # may be blank
OPC_ESTILO = {"grade", "glow", "size", "grid", "dec", "lines", "areas", "at", "hot"}                   # the piece's own look


def _exemplos():
    """Each auto piece's example content, read from its own defaults (cfg(c, ...)) with pictures as "@subject"."""
    import doc_pecas as DP
    out = {}
    for code in AUTO:
        src = inspect.getsource(DP.PIECES[code][1])
        m = re.search(r"cfg\(c,(.*?)\)\n", src, re.S)
        ex = {}
        if m:
            try:
                call = ast.parse("f(" + m.group(1) + ")", mode="eval").body
                for kw in call.keywords:
                    try:
                        ex[kw.arg] = ast.literal_eval(kw.value)
                    except ValueError:
                        pass
            except SyntaxError:
                pass
        out[code] = json.loads(re.sub(r'"doc_[a-z_]+"', '"@subject"', json.dumps(ex, ensure_ascii=False)))
    return out


def catalogo():
    ex = _exemplos()
    import doc_pecas as DP
    return "\n".join(f"- {c} ({DP.PIECES[c][0]}): {DICAS[c]}. Example c = {json.dumps(ex[c], ensure_ascii=False)}" for c in AUTO), ex


REGRAS = """You are the director of a documentary YouTube channel (mysteries, history, science). You plan the pictures for
a narration that is already written. The finished video shows real YouTube footage and real archive photos first,
generated photos only as a fallback, and on-screen graphics ("pieces") where the narration gives facts to show.

For EVERY block below return:
  {"i": <block index>, "k": "cena" | "p", "assunto": "<subject id>", "key": "<one word of the block to highlight, or ''>",
   "p": "<piece code, only when k = p>", "c": {<the piece's content, only when k = p>}, "cap": <true to also show captions on a piece>}
- k = "cena": the block is shown as footage or a photo of its subject, with captions.
- k = "p": one of the pieces below. Its on-screen text must come from THIS block's words (numbers, names, dates exactly as
  spoken; nothing invented; UPPERCASE short labels like the examples; the narration's language). Fields holding a picture
  take "@<subject id>". Keep the example's field names. Pieces are about 40% of the blocks; never two identical pieces in a
  row, never more than 2 pieces in a row; K1, K2 and K25 at most once every ~10 blocks.
- "assunto": the concrete thing the viewer should see during the block (a place, an object, an animal, an activity, a
  landscape, an era). Reuse an existing id whenever it is the same thing. New ids: short english snake_case.
Also return, for every NEW subject id, in "assuntos":
  {"<id>": {"desc": "<what it shows, 6-12 words>", "yt": "<an english YouTube search for real footage of it, e.g. drone,
  museum or documentary b-roll; '' when real footage is unlikely>", "foto": "<a Wikimedia Commons search for a real photo
  of it (place, artifact, historic photo, museum object); '' when there is none>", "codex": "<a prompt for a realistic
  documentary photograph of it: no text, no recognisable real people, no children>"}}
Pieces (code, name, when to use, example content):
"""

HOOK_REGRA = """
THE HOOK. This is the video's opening. Also return "hook_fim": the index of the FIRST block AFTER the hook — the hook is
the teaser that grabs the viewer and ends where the narration turns from the teaser to the actual story (often where a new
paragraph starts). In a long video it is usually 45-90 seconds (120-260 words); it is NEVER more than about a quarter of
the narration: this narration has {TOTAL} words, so the hook has at most {TETO} words (a short video gets a short teaser). That block must have k = "cena" (the episode's title card lands on it). Also return "titulo":
the episode's title for the card (2-4 words, UPPERCASE, the narration's language) and "sub": a short subtitle (3-6 words,
UPPERCASE).
"""


HOOK_MAX_PALAVRAS, HOOK_PARTE = 300, .25          # 300 words ~ 110 s: the approved Chaco hook (261) fits


def teto_hook(bl):
    """The most words the hook may take: a quarter of the narration, 300 at most (the 3-min test video got a 111 s hook)."""
    return max(20, min(HOOK_MAX_PALAVRAS, round(sum(len(b.split()) for b in bl) * HOOK_PARTE)))


def hook_regra(bl):
    return HOOK_REGRA.replace("{TOTAL}", str(sum(len(b.split()) for b in bl))).replace("{TETO}", str(teto_hook(bl)))


def inicios_de_paragrafo(texto, bl):
    """Blocks that start a paragraph of the script (the blocks are cut on sentences; the blank lines are the author's)."""
    inicios, k = set(), 0
    for par in re.split(r"\n\s*\n", texto.strip()):
        if par.split():
            inicios.add(k)
        k += len(par.split())
    out, k = set(), 0
    for i, b in enumerate(bl):
        if k in inicios:
            out.add(i)
        k += len(b.split())
    return out


def _escolhe_hook(h, bl, paragrafos):
    """The AI's hook end if it fits the cap; otherwise the last paragraph start inside the cap; otherwise the block nearest
    to 80% of the cap."""
    n = len(bl)
    minimo = 3 if n >= 15 else 1
    acum = [0]
    for b in bl:
        acum.append(acum[-1] + len(b.split()))
    teto = teto_hook(bl)
    if isinstance(h, int) and minimo <= h < n and acum[h] <= teto:
        return h, ""
    validos = [i for i in range(minimo, n) if acum[i] <= teto]
    if not validos:
        return max(1, min(minimo, n - 1)), ""
    bons = [i for i in validos if i in paragrafos and acum[i] >= .35 * teto]
    novo = max(bons) if bons else min(validos, key=lambda i: abs(acum[i] - .8 * teto))
    motivo = (f"hook da IA no bloco {h} ({acum[h] if isinstance(h, int) and 0 <= h <= n else '?'} palavras) passa do teto de "
              f"{teto}; vai para o bloco {novo} ({acum[novo]} palavras)")
    return novo, motivo


def _pedido(chunk, assuntos, cat, primeiro):
    ja = "\n".join(f"- {k}: {v['desc']}" for k, v in assuntos.items()) or "(none yet)"
    txt = "\n".join(f"[{i}] {t}" for i, t in chunk)
    extra = HOOK_REGRA.replace("{TOTAL}", "?").replace("{TETO}", str(HOOK_MAX_PALAVRAS)) if primeiro else ""
    return (REGRAS + cat + extra + f"\nSubjects already created (reuse their ids):\n{ja}\n\nBlocks:\n{txt}\n\n"
            'Answer with ONE JSON object only: {"blocos": [...], "assuntos": {...}'
            + (', "hook_fim": <int>, "titulo": "...", "sub": "..."' if primeiro else "") + "}")


ASSUNTOS_REGRA = """You are the director of a documentary YouTube channel. Read the WHOLE narration below (numbered blocks) and list
the concrete things the viewer should SEE while it plays: places, objects, animals, activities, landscapes, eras (30-70
subjects; one subject per distinct thing; short english snake_case ids). For each:
  {"<id>": {"desc": "<what it shows, 6-12 words>", "yt": "<an english YouTube search for real footage of it (drone,
  site walk-through, museum, nature or documentary b-roll); '' when real footage is unlikely>", "foto": "<a Wikimedia
  Commons search for a real photo of it (place, artifact, historic photo, museum object); '' when there is none>",
  "codex": "<a prompt for a realistic documentary photograph of it: no text, no recognisable real people, no children>"}}
"""


def planejar(bl, work, chunk_n=22, paralelo=8):
    """1 call reads the whole narration (the subjects, the hook, the title); then the blocks are planned in chunks, several
    at a time, all using that one subject list (so the same thing keeps the same pictures across the film)."""
    f = work / "plano_ia.json"
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    cat, _ = catalogo()
    t0 = time.time()
    tudo = "\n".join(f"[{i}] {t}" for i, t in enumerate(bl))
    obj, nota = llm.ask_json(ASSUNTOS_REGRA + hook_regra(bl).replace('That block must have k = "cena" (the episode\'s title card '
                                                                 'lands on it). ', "") + "\nNarration:\n" + tudo +
                             '\n\nAnswer with ONE JSON object only: {"assuntos": {...}, "hook_fim": <int>, "titulo": "...", '
                             '"sub": "..."}', effort="high", timeout=900, tag="diretor_assuntos", tipo=dict,
                             exige=lambda o: isinstance(o.get("assuntos"), dict) and len(o["assuntos"]) >= 5)
    if not obj:
        raise SystemExit(f"o plano não saiu: {nota}")
    plano = {"blocos": {}, "assuntos": {k: {x: str(v.get(x) or "") for x in ("desc", "yt", "foto", "codex")}
                                        for k, v in obj["assuntos"].items() if isinstance(v, dict)},
             "hook_fim": obj.get("hook_fim"), "titulo": obj.get("titulo") or "", "sub": obj.get("sub") or ""}
    LOG(f"  assuntos: {len(plano['assuntos'])}, hook até o bloco {plano['hook_fim']} ({time.time() - t0:.0f}s)")

    def um(s):
        chunk = list(enumerate(bl))[s:s + chunk_n]
        t1 = time.time()
        o, n = llm.ask_json(_pedido(chunk, plano["assuntos"], cat, False), effort="high", timeout=900,
                            tag=f"diretor_plano_{s}", tipo=dict, exige=lambda o: isinstance(o.get("blocos"), list))
        LOG(f"  plano {s}-{s + len(chunk) - 1}: {len(o['blocos']) if o else 0} blocos ({time.time() - t1:.0f}s){'' if o else ' — ' + n}")
        return s, chunk, o
    with ThreadPoolExecutor(paralelo) as ex:
        res = list(ex.map(um, range(0, len(bl), chunk_n)))
    for s, chunk, o in res:
        if not o:
            continue
        for b in o["blocos"]:
            if isinstance(b, dict) and isinstance(b.get("i"), int) and s <= b["i"] < s + len(chunk):
                plano["blocos"][str(b["i"])] = b
        for k, v in (o.get("assuntos") or {}).items():             # a subject the first reading missed
            if isinstance(v, dict) and k not in plano["assuntos"]:
                plano["assuntos"][k] = {x: str(v.get(x) or "") for x in ("desc", "yt", "foto", "codex")}
    f.write_text(json.dumps(plano, ensure_ascii=False, indent=1), encoding="utf-8")
    return plano


# ── the plan, checked: real pieces, real fields, facts that were spoken ──────────────────────────────
PALAVRA_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
               "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "fifty": 50, "hundred": 100, "thousand": 1000,
               "half": 50, "dozen": 12, "dozens": 12}


def _numeros(texto):
    """Every number the narration says, as floats (11,000 -> 11000; 2.3 million -> 2.3 and 2300000; spelled small ones)."""
    out = set()
    for m in re.finditer(r"(\d[\d,]*(?:\.\d+)?)\s*(million|billion|thousand)?", texto.lower()):
        v = float(m.group(1).replace(",", ""))
        out.add(v)
        if m.group(2):
            out.add(v * {"thousand": 1e3, "million": 1e6, "billion": 1e9}[m.group(2)])
    for w, v in PALAVRA_NUM.items():
        if re.search(rf"\b{w}\b", texto.lower()):
            out.add(float(v))
    return out


def _nums_do_conteudo(c):
    vals = []
    for k in ("to", "pct", "total", "hit"):
        if isinstance(c.get(k), (int, float)):
            vals.append(float(c[k]))
    for k in ("rows", "pts"):
        for r in c.get(k) or []:
            vals += [float(x) for x in (r if isinstance(r, (list, tuple)) else [r]) if isinstance(x, (int, float)) and x > 31]
    return vals


def _tipos(c, ex):
    """The AI's content in the piece's own types: text where the example has text (a list of words joined), a list of
    texts where it has one (["Beans grown", "in the tropics"] -> "Beans grown<br>in the tropics"), numbers as numbers."""
    for k, v in list(c.items()):
        e = ex.get(k)
        if isinstance(e, str) and not isinstance(v, str):
            c[k] = " ".join(map(str, v)) if isinstance(v, (list, tuple)) else str(v)
        elif isinstance(e, list) and e and isinstance(e[0], str) and isinstance(v, list):
            c[k] = ["<br>".join(map(str, x)) if isinstance(x, (list, tuple)) else str(x) for x in v]
        elif isinstance(e, (int, float)) and not isinstance(e, bool) and isinstance(v, str):
            try:
                c[k] = float(v.replace(",", "").strip())
            except ValueError:
                pass
    return c


def conferir(plano, bl, ex, paragrafos=()):
    """Pieces the auto director may use, fields the piece knows, numbers the narration actually says; anything else -> cena."""
    out, avisos = [], []
    for i, t in enumerate(bl):
        b = plano["blocos"].get(str(i)) or {"k": "cena"}
        b = {"k": b.get("k", "cena"), "assunto": b.get("assunto") or "", "key": b.get("key") or "", "p": b.get("p"),
             "c": b.get("c") if isinstance(b.get("c"), dict) else {}, "cap": bool(b.get("cap"))}
        if b["k"] == "p":
            code = b["p"]
            viz = " ".join(bl[max(0, i - 1):i + 2])
            if code not in AUTO:
                avisos.append(f"{i}: peça {code} fora da lista")
                b["k"] = "cena"
            else:
                c = _tipos({k: v for k, v in b["c"].items() if k in ex[code] or k in ("dec", "pre", "suf", "sub", "note", "source")},
                           ex[code])
                for k, v in ex[code].items():                  # a field left out must not show the example's own text
                    if k not in c and k in OPC_TXT:
                        c[k] = ""
                    elif k not in c and k == "hot":
                        c[k] = [] if isinstance(v, list) else 0
                falta = [k for k in ex[code] if k not in c and k not in ("img", "bg") and k not in OPC_ESTILO]
                longo = TETO_PALAVRAS.get(code)                  # a statement too long for its piece spills off the frame
                if longo and len(re.sub(r"<[^>]+>", " ", json.dumps(c.get(longo[0]), ensure_ascii=False)).split()) > longo[1]:
                    falta.append(f"{longo[0]} longo demais")
                ditos = _numeros(viz)
                inventado = [v for v in _nums_do_conteudo(c) if not any(abs(v - d) <= max(.5, abs(d) * .02) for d in ditos)]
                if falta or inventado:
                    avisos.append(f"{i}: {code} -> cena ({'falta ' + ','.join(falta) if falta else 'número não dito ' + str(inventado)})")
                    b["k"] = "cena"
                else:
                    pre = str(c.get("pre") or "").strip()            # a counter's words before the number become
                    if len(pre) > 3:                                 # its symbol: "roughly 300" -> ~300,
                        q = pre.lower().rstrip(".")                  # "more than 200,000" -> 200,000+
                        if q in QUASE:
                            c["pre"] = "~"
                        elif q in MAIS:
                            c["pre"], c["suf"] = "", "+" + str(c.get("suf") or "")
                        elif q in MENOS:
                            c["pre"] = "<"
                        else:
                            c["pre"] = ""
                    b["c"] = c
        if not b["assunto"] or b["assunto"] not in plano["assuntos"]:
            b["assunto"] = out[-1]["assunto"] if out else next(iter(plano["assuntos"]), "")
        out.append(b)
    h, n = plano.get("hook_fim"), len(out)
    h, motivo = _escolhe_hook(h, bl, set(paragrafos))              # capped by the video's length, back to a paragraph
    if motivo:
        avisos.append(motivo)
    h = max(1, min(h, n - 1))                                         # a short video: the hook never takes it all
    out[h]["k"] = "cena"
    out[0]["k"] = "cena"                                              # the film opens on footage, never on a graphic
    return out, h, avisos


def _hook_padrao(bl, alvo_s=70):
    """The first block after ~70 s of narration (a quarter of a short video at most)."""
    alvo_s = min(alvo_s, sum(len(b.split()) for b in bl) / PALAVRAS_POR_S * .25)
    t = 0.0
    for i, b in enumerate(bl):
        t += len(b.split()) / PALAVRAS_POR_S
        if t >= alvo_s:
            return max(1, min(i + 1, len(bl) - 1))
    return max(1, min(12, len(bl) - 1))


# ── 3–4. search and download ──────────────────────────────────────────────────────────────────────────
def _uso(blocos_ok, h):
    """How much each subject is on screen (hook blocks count double: they need the strongest footage)."""
    u = {}
    for i, b in enumerate(blocos_ok):
        u[b["assunto"]] = u.get(b["assunto"], 0) + (2 if i < h else 1) * (1 if b["k"] == "cena" else .5)
    return u


def buscar_videos(plano, blocos_ok, h, work, n_assuntos=28, youtube=True):
    """YouTube search (yt-dlp, free) for the most-seen subjects; the AI reads each result list (title, channel, length)
    and keeps only a video likely to hold real footage of the subject — or none. Free stock after it (estoque.py)."""
    f = work / "busca_yt.json"
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    import yt_busca as YH
    uso = _uso(blocos_ok, h)
    alvos = [a for a in sorted(uso, key=lambda a: -uso[a]) if plano["assuntos"].get(a, {}).get("yt")][:n_assuntos]
    fb = work / "busca_yt_bruta.json"
    if not youtube:
        res = {}
    elif fb.exists():
        res = json.loads(fb.read_text(encoding="utf-8"))
    else:
        with ThreadPoolExecutor(4) as ex:
            res = dict(ex.map(lambda a: (a, YH.search(plano["assuntos"][a]["yt"], n=8)), alvos))
        fb.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    local = []                                                     # the clip library already on this computer comes first
    for sj in (CLIPS.glob("*.source.json") if youtube else []):
        try:
            j = json.loads(sj.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if (CLIPS / f"{j.get('id')}.mp4").exists():
            local.append({"id": j["id"], "title": "(ALREADY DOWNLOADED) " + str(j.get("title") or ""), "channel": str(j.get("channel") or ""),
                          "dur": float(j.get("dur") or 0), "views": 0, "local": True})
    listas = {}
    for a in alvos:
        chave = set(re.findall(r"[a-z]{4,}", (plano["assuntos"][a]["yt"] + " " + plano["assuntos"][a]["desc"]).lower())) - {"footage", "drone", "video", "ancient", "with", "from", "that"}
        meus = [c for c in local if chave & set(re.findall(r"[a-z]{4,}", c["title"].lower()))]
        cs = meus + [c for c in res.get(a, []) if c["id"] and 20 <= c["dur"] <= 1200 and not any(v in c["title"].lower() for v in YH.VETO_TITLE)
                     and not re.search(r"shutterstock|pond5|getty|storyblocks|envato", (c["title"] + c["channel"]).lower())]
        if cs:
            listas[a] = cs
    NL = "\n"
    quer = {a: 2 if k < YT_DOIS else 1 for k, a in enumerate(listas)}      # listas follows alvos: the most seen first
    txt = (NL * 2).join(f"SUBJECT {a} (up to {quer[a]}): {plano['assuntos'][a]['desc']}" + NL + NL.join(
        f"  [{k}] {c['title']} | {c['channel']} | {int(c['dur'])}s | {c['views'] or 0} views" for k, c in enumerate(cs))
        for a, cs in listas.items())
    pedido = ("You pick YouTube videos to take b-roll from for a documentary. For each SUBJECT choose up to the number of "
              "results given (the best first; two DIFFERENT videos when two fit) most likely "
              "to contain real, clean footage OF that subject (drone and landscape footage, site walk-throughs, museum or "
              "lab footage, nature footage, archival film). Reject lectures and slides, news desks and anchors, talking-head "
              "interviews, vlogs about other things, homes/real estate, compilations and 'top 10' lists, anything about a "
              "different place. Results marked (ALREADY DOWNLOADED) cost nothing: prefer them when they fit. A partial match "
              "(the right place or thing, even if not the exact detail) is better than nothing; answer -1 only when every "
              "result is clearly unusable (answer []). The same video may serve two subjects." + NL * 2 + txt + NL * 2 +
              'Answer with ONE JSON object only: {"<subject id>": [<index>, ...], ...}')
    obj, nota = (llm.ask_json(pedido, effort="medium", timeout=600, tag="diretor_videos", tipo=dict, exige=lambda o: bool(o))
                 if listas else ({}, "sem resultados"))
    escolhidos, vistos = {}, set()
    for a, cs in listas.items():
        ks = (obj or {}).get(a, [])
        ks = [ks] if isinstance(ks, int) else ks if isinstance(ks, list) else []
        n_ok = 0
        for k in ks:
            if n_ok >= quer[a] or len(escolhidos) >= MAX_VIDEOS or not (isinstance(k, int) and 0 <= k < len(cs)):
                continue
            c = cs[k]
            if c["id"] in vistos:
                continue
            vistos.add(c["id"])
            n_ok += 1
            guarda = c["dur"] if c["dur"] <= INTEIRO_ATE else SECAO_S
            escolhidos[a if a not in escolhidos else f"{a}~{c['id']}"] = {
                "id": c["id"], "titulo": c["title"], "canal": c["channel"], "dur": c["dur"], "views": c["views"], "assunto": a,
                "mb": round(guarda * MB_POR_S), "ja_temos": (CLIPS / f"{c['id']}.mp4").exists()}
    if EST.ligado():                                               # free stock for EVERY subject on screen (the user: "we
        com_yt = set(escolhidos)                                   # have Pexels, Pixabay... no block should sit on one
        todos = [a for a in sorted(uso, key=lambda a: -uso[a]) if a in plano["assuntos"]][:ESTOQUE_ASSUNTOS]   # picture")

        def consulta(a):
            s = plano["assuntos"][a]
            return s.get("yt") or " ".join(str(s.get("desc") or a).split()[:8])
        with ThreadPoolExecutor(4) as ex:
            achados = dict(ex.map(lambda a: (a, [c for c in EST.videos(consulta(a), n=5) if c["dur"] >= 4]), todos))
        achados = {a: [c for c in cs if c["id"] not in vistos] for a, cs in achados.items()}
        achados = {a: cs for a, cs in achados.items() if cs}
        quantos = {a: 1 if a in com_yt else 2 for a in achados}    # 2 where YouTube found nothing, 1 more beside it
        escolha = {}
        if achados:                                                # the AI picks from the stock titles too (a "shark
            txt_e = (NL * 2).join(f"SUBJECT {a} (up to {quantos[a]}): {plano['assuntos'][a]['desc']}" + NL + NL.join(   # liver"
                f"  [{k}] {c['title']} | {int(c['dur'])}s" for k, c in enumerate(cs)) for a, cs in achados.items())   # search once
            ped_e = ("You pick free stock clips (Pexels / Pixabay) for a documentary. For each SUBJECT choose up to the "   # returned
                     "number of clips given whose title shows that subject or its natural setting, the best first, each a "  # a lab
                     "different scene; answer [] when none truly fits (an unrelated clip is worse than none)." +          # specimen)
                     NL * 2 + txt_e + NL * 2 + 'Answer with ONE JSON object only: {"<subject id>": [<index>, ...], ...}')
            escolha, _ = llm.ask_json(ped_e, effort="low", timeout=300, tag="diretor_estoque", tipo=dict, exige=lambda o: bool(o))
        for a, cs in achados.items():
            ks = (escolha or {}).get(a, [])
            ks = [ks] if isinstance(ks, int) else ks if isinstance(ks, list) else []
            n_ok = 0
            for k in ks:
                if n_ok >= quantos[a] or not (isinstance(k, int) and 0 <= k < len(cs)) or cs[k]["id"] in vistos:
                    continue
                c = cs[k]
                vistos.add(c["id"])
                n_ok += 1
                escolhidos[a if a not in escolhidos else f"{a}~{c['id']}"] = {
                    "id": c["id"], "titulo": c["title"], "canal": c["channel"], "dur": c["dur"], "views": 0, "assunto": a,
                    "mb": round(min(c["dur"], 60) * .6), "ja_temos": (CLIPS / f"{c['id']}.mp4").exists(),
                    "arquivo": c["arquivo"], "pagina": c.get("pagina"), "fonte": c["fonte"]}
    f.write_text(json.dumps(escolhidos, ensure_ascii=False, indent=1), encoding="utf-8")
    return escolhidos


def buscar_fotos(plano, blocos_ok, h, work, reais=True):
    f = work / "busca_fotos.json"
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    uso = _uso(blocos_ok, h)
    def consulta(a):
        s = plano["assuntos"].get(a, {})
        return s.get("foto") or s.get("yt") or " ".join(str(s.get("desc") or a).split()[:8])
    alvos = [a for a in sorted(uso, key=lambda a: -uso[a]) if consulta(a)]

    def s_foto(a):                                                     # the plan asked for a real photo of it
        return bool(plano["assuntos"].get(a, {}).get("foto"))

    def um(a):
        q = consulta(a)
        try:
            cands = FR.buscar(q, n=4, largura=330) if reais and s_foto(a) else []
        except Exception as e:                                           # noqa: BLE001 - one search down is not fatal
            LOG(f"  fotos {a}: {type(e).__name__}")
            cands = []
        if EST.ligado():                                                # free stock for every subject, after the real
            cands = cands[:3] + EST.fotos(q, n=6 - len(cands[:3]))      # photos and before any AI picture
        return a, cands
    with ThreadPoolExecutor(4) as ex:                                   # subjects side by side (each site stays serial)
        out = {a: c for a, c in ex.map(um, alvos) if c}
    f.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def baixar_video(vid, secao=SECAO_S, dur=0, item=None):
    """A YouTube video in 720p into the clip library (+ <id>.source.json). Up to INTEIRO_ATE (20 min; "Pouca": 4 min) the
    whole video comes through yt-dlp's own downloader, 8 fragments at once, and is KEPT whole (it used to be cut to its
    first 4 min, throwing away what was already downloaded); a longer one comes as a section of its first `secao`
    seconds (ffmpeg reads it close to real time, so only when it pays)."""
    import yt_busca as YH
    final = CLIPS / f"{vid}.mp4"
    if final.exists():
        return final
    CLIPS.mkdir(parents=True, exist_ok=True)
    if vid.startswith(("px_", "pb_")):                                  # free stock: the MP4 comes straight from Pexels/Pixabay
        return EST.baixar_video({"id": vid, "arquivo": (item or {}).get("arquivo"), "title": (item or {}).get("titulo"),
                                 "fonte": (item or {}).get("fonte"), "pagina": (item or {}).get("pagina"), "dur": dur}, final)
    inteiro = 0 < dur <= INTEIRO_ATE
    tmp = CLIPS / f"_{vid}_inteiro.%(ext)s"
    args = ["yt-dlp", "-f", YH.FMT720, "--merge-output-format", "mp4", "--no-playlist", "--no-warnings", "--print-json"]
    args += (["-N", "8", "-o", str(tmp)] if inteiro else ["--download-sections", f"*0-{secao}", "-o", str(CLIPS / "%(id)s.%(ext)s")])
    try:
        r = YH.sh(args + [f"https://www.youtube.com/watch?v={vid}"], timeout=420)
    except Exception as e:                                               # noqa: BLE001 - a stuck download: next video
        LOG(f"  vídeo {vid}: {type(e).__name__} — pulado")
        for p in CLIPS.glob(f"*{vid}*"):
            if p.suffix != ".json" and p != final:
                p.unlink(missing_ok=True)
        return None
    if inteiro:
        whole = CLIPS / f"_{vid}_inteiro.mp4"
        if whole.exists():
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(whole), "-t", str(max(secao, INTEIRO_ATE)), "-c", "copy",
                            "-movflags", "+faststart", str(final)], check=False)
            whole.unlink(missing_ok=True)
    info = next((json.loads(x) for x in (r.stdout or "").splitlines() if x.startswith("{")), {})
    if info:
        (CLIPS / f"{vid}.source.json").write_text(json.dumps(
            {"id": vid, "title": info.get("title"), "channel": info.get("channel"), "handle": info.get("uploader_id"),
             "url": info.get("webpage_url"), "dur": info.get("duration")}, ensure_ascii=False, indent=1), encoding="utf-8")
    return final if final.exists() else None


def _baixa_url(url, dest):
    with urllib.request.urlopen(urllib.request.Request(url, headers=FR.UA), timeout=90) as r:
        dest.write_bytes(r.read())
    return dest


# ── 5. shots and photos, chosen by the AI's eyes ───────────────────────────────────────────────────────
def _dur(p):
    return base.duracao_ffprobe(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                                str(p)], capture_output=True, text=True).stdout)


def recorte(p):
    """Black bars (letterbox / pillarbox) found by ffmpeg's cropdetect on a few moments: a crop filter, or ''."""
    d = _dur(p)
    votos = {}
    for t in (d * .2, d * .5, d * .8):
        r = subprocess.run(["ffmpeg", "-ss", f"{t:.1f}", "-t", "3", "-i", str(p), "-vf", "cropdetect=24:2:0", "-f", "null", "-"],
                           capture_output=True, text=True, errors="replace")
        for c in re.findall(r"crop=(\d+:\d+:\d+:\d+)", r.stderr)[-10:]:
            votos[c] = votos.get(c, 0) + 1
    if not votos:
        return ""
    w, h, x, y = map(int, max(votos, key=votos.get).split(":"))
    wh = base.numeros_ffprobe(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                              "stream=width,height", "-of", "csv=p=0", str(p)], capture_output=True, text=True).stdout, 2)
    if not wh:                                                         # an answer we cannot read: no crop, the video goes on
        return ""
    iw, ih = int(wh[0]), int(wh[1])
    if w >= iw * .97 and h >= ih * .97:
        return ""
    return f"crop={w - 8}:{h - 6}:{x + 4}:{y + 3}"


def tomadas(p, pasta, max_n=30):
    """Scene cuts -> shots of 2 s or more (at most max_n, spread), a numbered contact sheet: [(n, start, len)], sheet."""
    from PIL import Image, ImageDraw, ImageFont
    r = subprocess.run(["ffmpeg", "-i", str(p), "-vf", "scale=320:-1,select='gt(scene,0.28)',showinfo", "-an", "-f", "null", "-"],
                       capture_output=True, text=True, errors="replace")
    d = _dur(p)
    b = [0.0] + [float(x) for x in re.findall(r"pts_time:([0-9.]+)", r.stderr)] + [d]
    sh = []
    for a0, c0 in zip(b, b[1:]):
        if c0 - a0 < 2.3:
            continue
        if c0 - a0 > 12:                              # one long take (a drone flight, a lab bench): offered in ~6 s pieces
            sh += [(round(a0 + .15 + j * 6, 2), 5.7) for j in range(int((c0 - a0) // 6))]
        else:
            sh.append((round(a0 + .15, 2), round(c0 - a0 - .3, 2)))
    if len(sh) > max_n:
        sh = [sh[round(k * (len(sh) - 1) / (max_n - 1))] for k in range(max_n)]
    pasta.mkdir(parents=True, exist_ok=True)
    cols, w, hh = 6, 320, 180
    S = Image.new("RGB", (cols * w, ((len(sh) + cols - 1) // cols) * (hh + 26)), "#111")
    dr, F = ImageDraw.Draw(S), ImageFont.truetype(FONT, 20)
    out = []
    for k, (a, ln) in enumerate(sh):
        th = pasta / f"_{p.stem}_{k:02d}.jpg"             # one clip's own names: clips are read side by side
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{a + ln / 2:.2f}", "-i", str(p), "-frames:v", "1", "-vf",
                        f"scale={w}:{hh}", str(th)], check=True)
        x, y = (k % cols) * w, (k // cols) * (hh + 26)
        S.paste(Image.open(th).convert("RGB"), (x, y + 26))
        dr.text((x + 6, y + 3), f"#{k}  {ln:.0f}s", fill="#ffd400", font=F)
        th.unlink()
        out.append((k, a, ln))
    folha = pasta / f"{p.stem}_tomadas.jpg"
    S.save(folha, quality=82)
    return out, folha


LOGO_CROP = {                                                        # a corner logo cropped away: keep the other 86%
    "top-left": "crop=iw*0.86:ih*0.86:iw*0.14:ih*0.14", "top-right": "crop=iw*0.86:ih*0.86:0:ih*0.14",
    "bottom-left": "crop=iw*0.86:ih*0.86:iw*0.14:0", "bottom-right": "crop=iw*0.86:ih*0.86:0:0",
    "bottom": "crop=iw*0.84:ih*0.84:iw*0.08:0"}


def _visao_json(imagens, pedido, tag, tipo=list, tentativas=2):
    """The AI LOOKS at the pictures (the studio's ask_vision) and answers JSON; None when it could not."""
    for n in range(tentativas):
        txt = llm.ask_vision([str(x) for x in imagens], pedido, effort="low", timeout=300, tag=tag if not n else "RETRY:" + tag)
        obj = llm.acha_json(txt, tipo)
        if obj is not None:
            return obj
    return None


def escolher_tomadas(vid, a, plano, work):
    f = work / "tomadas" / f"{vid}.json"
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    p = CLIPS / f"{vid}.mp4"
    sh, folha = tomadas(p, work / "tomadas")
    ids = "\n".join(f"- {k}: {v['desc']}" for k, v in plano["assuntos"].items())
    pedido = (f"These are numbered shots (#n, length in seconds) from a YouTube video found for: {plano['assuntos'][a]['desc']}.\n"
              "Our documentary needs clean b-roll. KEEP only shots that are real footage and have: no big on-screen text, "
              "titles or subtitles; nobody talking to the camera; no black or blank frames; no heavy blur; no children; "
              "and that truly SHOW the subject or its setting (reject unrelated content, lab specimens or body parts shown for "
              "another topic, maps and diagrams with labels). "
              "A SMALL channel logo or watermark that stays in the same corner is fine (we crop it away): report where it is.\n"
              "Return ONE JSON object: {\"logo\": \"top-left\" | \"top-right\" | \"bottom-left\" | \"bottom-right\" | "
              "\"bottom\" (a strip of small text along the bottom) | \"\", \"tomadas\": [{\"n\": <int>, \"nota\": <1-5, how "
              "striking and cinematic>, \"assunto\": \"<the best matching subject id from the list>\", \"desc\": \"<what it "
              f"shows, max 8 words>\"}}]}}\nSubjects:\n{ids}")
    resp = (_visao_json([folha], pedido, f"diretor_tomadas_{vid}", tipo=dict) if sh else {}) or {}
    obj = resp.get("tomadas") if isinstance(resp.get("tomadas"), list) else []
    vf = ",".join(x for x in (recorte(p), LOGO_CROP.get(str(resp.get("logo") or "").strip().lower(), "")) if x)
    kept = []
    for o in obj:
        try:
            n = int(o["n"])
        except (KeyError, TypeError, ValueError):
            continue
        if 0 <= n < len(sh):
            kept.append({"src": vid, "ss": sh[n][1], "len": sh[n][2], "vf": vf, "nota": int(o.get("nota") or 3),
                         "assunto": o.get("assunto") if o.get("assunto") in plano["assuntos"] else a, "desc": str(o.get("desc") or "")})
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(kept, ensure_ascii=False, indent=1), encoding="utf-8")
    LOG(f"  tomadas {vid} ({a}): {len(kept)} de {len(sh)} aproveitadas{' · ' + vf if vf else ''}")
    return kept


def _pega(url, dest):
    """One file from Commons / archive.org, ONE try: a refusal or a network error goes straight to the caller, who tries
    the next address of the photo or skips it (the user: "se já deu erro, só vai de next sem esperar"; obeying Wikimedia's
    Retry-After: 600 once held a whole run for 20 minutes)."""
    return _baixa_url(url, dest)


# 27/set: the photos from Wikimedia Commons and archive.org (ONLY those: YouTube, stock and AI pictures are not
# checked here) are LOOKED AT for adult content before any use. Codex first, Claude when the Codex is out or fails; with
# neither, DeepSeek (when it is on) judges the file's title, description and categories - it cannot see pictures. A photo
# that fails, or that no engine could judge, leaves the candidates: the subject's next photo, a stock photo or an AI picture
# takes the block, never a hole.
REAIS = ("commons", "archive.org")
OLHO_SEGURANCA = ("codex", "claude")
REGRA_TEXTO = ("SAFETY RULE - bar ONLY content for adults (18+). You cannot see these photos: judge each one by its title, "
               "description and categories AND by what you know of the artwork, statue or photograph they name (Botticelli's "
               "Birth of Venus, Michelangelo's David, Ingres' odalisques are nudes). Mark as unsafe a photo that probably SHOWS "
               "nudity (breasts, buttocks or genitals; nude paintings and statues, erotic art), sex, or graphic extreme "
               "violence (a person being executed, shot, beheaded, hanged or tortured, a severed head, gore, dead human bodies "
               "shown clearly). A dark or sad SUBJECT is fine when the picture itself is not graphic: skeletons, skulls and "
               "mummies, graves, weapons, soldiers, battles, ruins, disasters, a clothed portrait. If you are not sure whether "
               "it shows nudity or gore, mark it unsafe.")


def _veredito(txt, total):
    """{"safe": [...], "unsafe": [...]} -> the photo numbers that are safe; None when the answer has no verdict."""
    obj = llm.acha_json(txt, dict)
    if not isinstance(obj, dict) or not isinstance(obj.get("safe"), list):
        return None
    num = lambda xs: {int(m) for x in (xs if isinstance(xs, list) else []) for m in re.findall(r"\d+", str(x))}  # noqa: E731
    return {i for i in num(obj["safe"]) - num(obj.get("unsafe")) if i < total}


def _sem_adulto(thumbs, cands, pasta, por_folha=6):
    """thumbs {(subject, k): thumbnail} -> the same without the Commons / archive.org photos that failed the safety look.
    Every verdict goes to fotos/seguranca.json (which photo, why, who judged). 6 big pictures per sheet (measured: at 12
    per sheet the same Goya firing squad passed on one sheet and failed on another - the details were too small)."""
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    alvo = [ak for ak in thumbs if cands[ak[0]][ak[1]].get("fonte") in REAIS]
    if not alvo:
        return thumbs
    F, TW, TH, COL = ImageFont.truetype(FONT, 30), 480, 360, 3

    def olha(n, grupo):
        total = len(grupo)
        S = Image.new("RGB", (10 + COL * (TW + 10), 10 + (total + COL - 1) // COL * (TH + 10)), "#111")
        dr = ImageDraw.Draw(S)
        for i, ak in enumerate(grupo):
            im = ImageOps.contain(Image.open(thumbs[ak]).convert("RGB"), (TW, TH))    # the 330 px thumbnails grown to fit
            x, y = 10 + i % COL * (TW + 10), 10 + i // COL * (TH + 10)
            S.paste(im, (x, y))
            dr.rectangle((x, y, x + 56, y + 38), fill="#000")
            dr.text((x + 6, y + 2), f"#{i}", fill="#ffd400", font=F)
        folha = pasta / f"_seguranca_{n}.jpg"
        S.save(folha, quality=85)
        # the file titles go along (measured 27/set: on the pixels alone Botticelli's Venus passed on one look in four - her
        # hair and hand cover part of her; with the name the AI also knows the work)
        titulos = "\n".join(f"#{i}: {str(cands[a][k].get('titulo') or '')[:120]}" for i, (a, k) in enumerate(grupo))
        pedido = (f"{filtro_adulto.REGRA_VISAO}\n\nThis sheet has {total} numbered photos (#0 to #{total - 1}) from public "
                  "archives, about to be used in a documentary for ALL AGES. Their file titles (a hint only - the picture "
                  f"decides; a title never makes a picture safe):\n{titulos}\n\nCheck EACH photo against the rule above. "
                  "Answer ONE JSON object: {\"safe\": [numbers of the photos that are clearly fine], \"unsafe\": [numbers that "
                  "break the rule, or that you are not sure about]}. Every number goes in one of the two lists.")
        ok, quem = None, ""
        for motor in OLHO_SEGURANCA:                                    # the cascade: one engine at a time, in order
            try:
                ok = _veredito(llm.ask_vision([folha], pedido, effort="medium", timeout=300, tag=f"seguranca_fotos_{n}",
                                              so=(motor,)), total)
            except Exception:                                           # noqa: BLE001 - that engine hung: the next one
                ok = None
            if ok is not None:
                quem = motor
                break
        folha.unlink(missing_ok=True)
        if ok is None:                                                  # nobody could look: DeepSeek reads the words
            lista = "\n".join(f"#{i}: {cands[a][k].get('titulo', '')} | {cands[a][k].get('sobre', '')}"[:600]
                              for i, (a, k) in enumerate(grupo))
            txt = llm.ask_text(f"{REGRA_TEXTO}\n\n{lista}\n\nAnswer ONE JSON object: {{\"safe\": [numbers of the photos that "
                               "are clearly fine], \"unsafe\": [numbers that are not, or that you are not sure about]}}.",
                               effort="low", timeout=180, tag=f"seguranca_fotos_texto_{n}", so=("deepseek",))
            ok = _veredito(txt, total)
            quem = "deepseek (só o texto)" if ok is not None else ""
        return [(ak, i in (ok or set()), quem) for i, ak in enumerate(grupo)]
    grupos = [alvo[i:i + por_folha] for i in range(0, len(alvo), por_folha)]
    with ThreadPoolExecutor(4) as ex:                                   # the sheets are looked at side by side
        vistos = [v for r in ex.map(lambda ng: olha(*ng), enumerate(grupos)) for v in r]
    fora = [(ak, quem) for ak, bom, quem in vistos if not bom]
    for ak, _ in fora:
        thumbs.pop(ak).unlink(missing_ok=True)
    juizes = sorted({q for _, _, q in vistos if q})
    (pasta / "seguranca.json").write_text(json.dumps(
        {"olhadas": len(vistos), "juizes": juizes,
         "recusadas": [{"assunto": a, "fonte": cands[a][k].get("fonte"), "titulo": cands[a][k].get("titulo"),
                        "pagina": cands[a][k].get("pagina"), "motivo": "recusada pela IA" if q else "nenhuma IA pôde olhar"}
                       for (a, k), q in fora]}, ensure_ascii=False, indent=1), encoding="utf-8")
    sem_juiz = sum(1 for _, q in fora if not q)
    LOG(f"  segurança 18+: {len(vistos)} fotos da Wikipédia/archive.org olhadas por {', '.join(juizes) or 'nenhuma IA'}"
        f" · {len(fora) - sem_juiz} recusadas" + (f" · {sem_juiz} descartadas sem juiz" if sem_juiz else ""))
    return thumbs


def escolher_fotos(cands, plano, work, img_dir, por_folha=6):
    """All photo candidates judged in SHEETS: thumbnails fetched in parallel, one row per subject (its description on the
    left, candidates numbered beside it), one AI look per sheet (the sheets side by side); the kept ones downloaded."""
    from PIL import Image, ImageDraw, ImageFont
    f = work / "fotos.json"
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    pasta = work / "fotos"
    pasta.mkdir(parents=True, exist_ok=True)
    img_dir.mkdir(parents=True, exist_ok=True)
    trabalho = [(a, k, c) for a, cs in cands.items() for k, c in enumerate(cs[:6])]

    def mini(item):
        a, k, c = item
        t = pasta / f"_{a}_{k}.jpg"
        try:
            _pega(c.get("thumb") or c["url"], t)
            Image.open(t).convert("RGB").save(t, quality=85)
            return item, t
        except Exception:                                                # noqa: BLE001 - one missing thumbnail is fine
            return item, None
    with ThreadPoolExecutor(6) as ex:
        thumbs = {(a, k): t for (a, k, _), t in ex.map(mini, trabalho) if t}
    thumbs = _sem_adulto(thumbs, cands, pasta)                          # Wikipedia / archive.org photos: nothing for adults
    assuntos = [a for a in cands if any((a, k) in thumbs for k in range(6))]
    F, Fs = ImageFont.truetype(FONT, 22), ImageFont.truetype(FONT, 18)
    W0, TW, TH = 380, 300, 200

    def folha(n, grupo):
        S = Image.new("RGB", (W0 + 6 * (TW + 8), len(grupo) * (TH + 40) + 10), "#111")
        dr = ImageDraw.Draw(S)
        for r, a in enumerate(grupo):
            y = 10 + r * (TH + 40)
            dr.text((10, y + 4), f"ROW {r}", fill="#ffd400", font=F)
            desc, linha, linhas = plano["assuntos"][a]["desc"].split(), "", []
            for w in desc:                                              # the subject, wrapped on the left
                if len(linha) + len(w) > 30:
                    linhas.append(linha)
                    linha = ""
                linha += w + " "
            linhas.append(linha)
            for j, l in enumerate(linhas[:6]):
                dr.text((10, y + 36 + j * 24), l.strip(), fill="#eee", font=Fs)
            for k in range(6):
                t = thumbs.get((a, k))
                if not t:
                    continue
                im = Image.open(t).convert("RGB")
                im.thumbnail((TW, TH))
                x = W0 + k * (TW + 8)
                S.paste(im, (x, y + 30))
                arq = str(cands[a][k].get("fonte") or "") in ("commons", "archive.org")   # open archives: marked A
                dr.text((x + 4, y + 4), f"#{k}" + (" A" if arq else ""), fill="#ffd400", font=F)
        out = pasta / f"folha_fotos_{n}.jpg"
        S.save(out, quality=84)
        pedido = ("Each ROW is one subject of a documentary (described on the left) with numbered candidate photos beside it. "
                  "For EVERY row, which photos truly SHOW that subject as a good full-screen photograph? Reject signs and "
                  "plaques, maps, diagrams, text pages, toys and souvenirs, very thin panoramas, blurry or tiny pictures, "
                  "people posing for the camera. Photos marked A come from open archives (Wikimedia Commons, archive.org): "
                  "among THOSE, never keep anything +18 or unsuitable for a family audience. Answer ONE JSON object: {\"<row number>\": [good photo numbers, best first, "
                  "at most 3], ...} with [] for a row with no good photo.")
        obj = _visao_json([out], pedido, f"diretor_fotos_{n}", tipo=dict) or {}
        return {a: [int(x) for x in (obj.get(str(r)) or []) if str(x).isdigit() and (a, int(x)) in thumbs][:3]
                for r, a in enumerate(grupo)}
    grupos = [assuntos[i:i + por_folha] for i in range(0, len(assuntos), por_folha)]
    with ThreadPoolExecutor(4) as ex:                                   # the sheets are looked at side by side
        escolha = {}
        for r in ex.map(lambda ng: folha(*ng), enumerate(grupos)):
            escolha.update(r)
    for t in thumbs.values():
        t.unlink(missing_ok=True)

    def grande(item):
        a, j, n = item
        c = cands[a][n]
        nome = f"r_{a}_{j}"
        try:
            dest = img_dir / f"{nome}.png"
            if not dest.exists():
                tmp = pasta / f"_{nome}.bin"
                orig = c.get("url_original") if (c.get("bytes") or 9e9) <= 25e6 else None
                urls = [u for u in (c.get("url_grande"), orig, c["url"]) if u]      # the 1920-px copy first (light), then
                for n_url, u in enumerate(dict.fromkeys(urls)):                   # the original file
                    try:
                        _pega(u, tmp)
                        break
                    except Exception:                                             # noqa: BLE001
                        if n_url == len(dict.fromkeys(urls)) - 1:
                            raise
                from io import BytesIO
                im = Image.open(BytesIO(tmp.read_bytes())).convert("RGB")
                im.thumbnail((2400, 2400))
                im.save(dest)
                tmp.unlink(missing_ok=True)
            return a, nome, c
        except Exception as e:                                           # noqa: BLE001
            LOG(f"  foto {a} #{n}: {type(e).__name__} {getattr(e, 'code', '')}")
            return a, None, c
    with ThreadPoolExecutor(2) as ex:                                   # two big originals at a time: Commons likes it
        feitas = list(ex.map(grande, [(a, j, n) for a, ns in escolha.items() for j, n in enumerate(ns)]))
    fotos, creditos = {}, {}
    for a, nome, c in feitas:
        if nome:
            fotos.setdefault(a, []).append(nome)
            creditos[nome] = {x: c.get(x) for x in ("titulo", "fonte", "licenca", "autor", "pagina")}
    cf = img_dir / "creditos.json"
    velhos = json.loads(cf.read_text(encoding="utf-8")) if cf.exists() else {}
    velhos.update(creditos)
    cf.write_text(json.dumps(velhos, ensure_ascii=False, indent=1), encoding="utf-8")
    (img_dir / "creditos.txt").write_text("Archive images (Wikimedia Commons / Internet Archive):\n" + "\n".join(
        f"- {v['titulo']} — {v['autor'] or 'unknown author'} — {v['licenca']} — {v['pagina']}"
        for v in velhos.values() if "by" in str(v.get("licenca") or "").lower()) + "\n", encoding="utf-8")
    f.write_text(json.dumps(fotos, ensure_ascii=False, indent=1), encoding="utf-8")
    LOG(f"  fotos: {sum(len(v) for v in fotos.values())} aprovadas em {len(grupos)} folhas ({len(thumbs)} miniaturas)")
    return fotos


# ── 6. the roteiro ─────────────────────────────────────────────────────────────────────────────────────
VARIA = {"_2": " Seen from a different angle, a wider view with more of its surroundings.",       # Codex variations of a
         "_3": " A close-up of one telling detail, shallow depth of field."}                     # subject seen often
CLIPBG_OK = {"K1", "K2", "K3", "K4", "K6", "K11", "K12", "K14", "K24", "K25", "K26", "K29", "K31", "K33", "K34", "K35", "K36"}


CORTE_HOOK_S = 2.2        # the hook: a new picture about this often (on a spoken word)


def duracoes_da_voz(job, bl, pv):
    """Each block's real length in the recorded voice (Fish started at second zero and is long done by now; the engine
    waits for it anyway). None when the words do not match the blocks: the hook then estimates from the words."""
    if pv:
        pv.wait()
    try:
        w = json.loads((Path(job) / "words.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if len(w) != sum(len(b.split()) for b in bl):
        return None
    ini, k = [], 0
    for b in bl:
        ini.append(float(w[k][1]))
        k += len(b.split())
    fim = float(w[-1][2])
    return [max(.5, (ini[i + 1] if i + 1 < len(bl) else fim) - ini[i]) for i in range(len(bl))]


PARADA_MAX_S = 6.0        # after the hook: no picture held longer than this (a 15 s still read as "stuck")
TOMADA_S = 5.0            # after the hook: about one shot per this many seconds (one 15 s take read as stuck too)
PECA_MAX_S = 9.0          # a graphic that cannot sit over footage and lasts longer than this becomes cuts
PECA_HOOK_MAX_S = 7.0     # a graphic in the hook longer than this becomes fast cuts
VISTO_S = 30.0            # a shot that looks like one shown within this many seconds waits for later
_ASSIN = {}
_QUADROS = {}             # the stills montar asks for (name -> shot): cut after montar, so they are compared by their shot


def assinatura(item):
    """How a picture LOOKS, in 64 bits (difference hash of a 9x8 grey thumbnail). Measured on the v11 test: two Pixabay
    uploads of the same hands counting notes 0 bits apart, two cuts of the same banknote 0, one source 6 s apart 8,
    different scenes 21 or more (median 33). None when it cannot be read (a Codex picture not drawn yet)."""
    if item.get("clip"):
        src, ss, ln, vf = item["clip"][0]
        chave, arq, t = ("c", src, round(float(ss), 1)), CLIPS / f"{src}.mp4", float(ss) + min(float(ln), 4.0) / 2
    elif str(item.get("img") or "") in _QUADROS:                      # a still of a shot: that shot's middle frame
        q = _QUADROS[item["img"]]
        chave, arq, t, vf = ("c", q["src"], round(float(q["ss"]) + float(q["len"]) / 2, 1)), CLIPS / f"{q['src']}.mp4",             float(q["ss"]) + float(q["len"]) / 2, q.get("vf") or ""
    else:
        nome = str(item.get("img") or "")
        chave, arq, t, vf = ("i", nome), (IMG_DIR / f"{nome}.png") if IMG_DIR else None, None, ""
    if chave in _ASSIN:
        return _ASSIN[chave]
    h = None
    if arq is not None and arq.exists():
        filtro = ",".join(x for x in (vf, "scale=9:8", "format=gray") if x)
        cmd = ["ffmpeg", "-v", "error"] + (["-ss", f"{t:.2f}"] if t is not None else []) + [
            "-i", str(arq), "-frames:v", "1", "-vf", filtro, "-f", "rawvideo", "-"]
        try:
            px = subprocess.run(cmd, capture_output=True, timeout=20, creationflags=NOWIN).stdout
        except (OSError, subprocess.TimeoutExpired):
            px = b""
        if len(px) >= 72:
            h = 0
            for r in range(8):
                for c in range(8):
                    h = (h << 1) | (px[r * 9 + c] > px[r * 9 + c + 1])
    _ASSIN[chave] = h
    return h


def parecidas(x, y, limite=12):
    return x is not None and y is not None and bin(x ^ y).count("1") <= limite


# ── the hook option 'Manchetes' (the studio's "Hook", DG_HOOK=manchetes) ─────────────────────────────────────────────
HOOK_MODO = os.environ.get("DG_HOOK", "classico")
MANCHETES_REGRA = """This is the OPENING (the hook) of a documentary, block by block. Pick 3 to 5 moments to put on screen, the way
modern documentary editors do it, and VARY the form:
- "grande": a date ("MAY 9, 1980"), a striking number with its unit ("150 FEET") or a hard 2-4 word phrase from the text, in
  big capitals over the footage ("texto", at most 4 words);
- "lugar": the place's name (and region) in a small tag, where the place is first named ("texto", at most 5 words; at most one);
- "palavra": ONE giant word on a paper card, the subject's name as the narration writes it ("palavra", one word, at most 12
  letters, e.g. "SKYWAY"), its photo dropping over it and a handwritten "legenda" (place and/or year written in the hook, at
  most 4 words, may be empty) - at most one, best early in the hook;
- "frase": a short line of the narration on a paper card ("texto": 4 to 9 words copied in order from that block) with one of
  its words ("destaque") in red with a hand-drawn underline - at most one;
- "cartoes": one or two number cards on a paper card ("itens": [{"valor": "150 ft", "rotulo": "the drop"}]; "valor" = a number
  written in the hook with its unit, "rotulo" 1 to 3 words) - at most one.
- "matchcut": ONLY when the block names a KIND of place or thing that has many look-alike real photos (pyramids, stone circles,
  castles, volcanoes, lighthouses, temples...): real photos of that kind flash one after another, aligned on one point
  ("busca": 2 to 4 English words to search photos of that kind, e.g. "stone circle"; "diz": the words that name it) - at most
  one; never for people, events or ideas.
- "satelite": a dive from space onto the FIRST exact place the hook names (a town, a site, a lake, an island, a mountain...), landing
  as it is named ("lugar": the place as a map search, e.g. "Avebury, Wiltshire, England"; "diz": the words that name it) - at
  most one; never for a whole country or continent. When the hook names an exact place, this dive is usually the strongest
  way to show it (the "lugar" tag is the lighter option).
Use only the forms the story calls for: none of them is required.
Rules: at most one per block, except that a "lugar" tag may share a block; never two paper cards ("palavra", "frase",
"cartoes") in consecutive blocks; only facts WRITTEN in the hook (never compute, convert, round or add a number or a fact);
the narration's own language; "diz" = 1 to 3 words copied EXACTLY from that block, where it lands.
Answer with ONE JSON object only: {"manchetes": [{"bloco": <int>, "tipo": "...", "diz": "...", "texto": "...", "palavra": "...",
"legenda": "...", "destaque": "...", "itens": [], "busca": "...", "lugar": "..."}]} (only the fields of each form)

BLOCKS:
"""


def _npal(w):
    import unicodedata
    w = unicodedata.normalize("NFKD", str(w).lower())
    return re.sub(r"[^a-z0-9]", "", "".join(c for c in w if not unicodedata.combining(c)))


_EN_UM = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_EN_DEZ = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


def _en_extenso(n):
    c, r = divmod(n, 100)
    parte = _EN_UM[r] if r < 20 else _EN_DEZ[r // 10] + ("" if r % 10 == 0 else " " + _EN_UM[r % 10])
    return ((_EN_UM[c] + " hundred" + (" and " if r else "")) if c else "") + (parte if r or not c else "")


def _numeros_extenso(texto):
    """Numbers from 1 to 999 the block writes in words ("Thirty-five", "trinta e cinco", "treinta y cinco")."""
    import extenso
    t = " " + " ".join(_npal(w) for w in re.sub(r"[-‐–]", " ", texto).split()) + " "
    achados = set()
    for n in range(1, 1000):
        formas = {_en_extenso(n), _en_extenso(n).replace(" and ", " ")}
        for lang in ("pt", "es"):
            for fem in (False, True):
                try:
                    formas.add(extenso.extenso(n, lang, fem=fem))
                except Exception:
                    pass
        if any(f" {' '.join(_npal(w) for w in f.split())} " in t for f in formas if f):
            achados.add(float(n))
    return achados


# ── match cut (a 'Manchetes' form): real photos of one KIND of place, flashed and aligned on one point ──────────────
MC_PEDIDO = """These numbered photos (1 to {N}) were found for "{Q}". They will flash one after another in a documentary (a match cut),
each aligned on the same screen point. Keep ONLY photos whose main subject is clearly one {Q} (real photograph, the thing whole
or mostly visible; the real thing, not a modern art piece, replica or garden decoration; no text or watermark on it, no people
in front of it, not a map, drawing, diagram, model or museum case).
Never keep anything +18 or unsuitable for a family audience.
For each kept photo give the CENTRE of that main subject ("x", "y") and its HEIGHT ("h"), as fractions of that photo's own
width and height (0 to 1). Order them from the most striking.
Answer with a JSON list only: [{"n": 3, "x": 0.52, "y": 0.61, "h": 0.28}, ...]"""


def matchcut_fotos(q, work, n_min=6, n_max=12):
    """The match cut's photos: free-licence (Commons) and free stock pictures of the kind `q`, the vision AI keeps the good
    ones and marks their summit. [] when fewer than n_min survive (the hook then goes without it)."""
    from PIL import Image, ImageDraw
    pasta = IMG_DIR or (work / "mc")
    cands = []
    try:
        cands += FR.commons(q, 30, min_w=900, largura=1280)
    except Exception as e:                                               # noqa: BLE001 - one site down is not fatal
        LOG(f"  match cut: Commons {type(e).__name__}")
    if EST.ligado():
        cands += [dict(c, url=c.get("url_grande") or c["url"]) for c in EST.fotos(q, n=12)]
    if len(cands) < n_min:
        return []
    nomes = {k: f"mc_{k:02d}" for k in range(len(cands))}
    ok = []
    for k, c in enumerate(cands):                                        # one by one: a refused file is skipped
        try:
            FR.baixar([c], pasta, nomes={0: nomes[k]}, ext="jpg")
            ok.append(k)
        except Exception:                                                # noqa: BLE001
            continue
    fotos, marcas = [], []
    for k in ok:                                                         # the same picture twice (two uploads) counts once
        f = pasta / f"{nomes[k]}.jpg"
        if not f.exists():
            continue
        g = Image.open(f).convert("L").resize((9, 8))
        px = list(g.tobytes())                                           # (getdata is going away in Pillow)
        h_ = sum(1 << j for j in range(64) if px[(j // 8) * 9 + j % 8] > px[(j // 8) * 9 + j % 8 + 1])
        if any(bin(h_ ^ o).count("1") <= 10 for o in marcas):
            continue
        marcas.append(h_)
        fotos.append((k, f))
    # 27/set: the Commons photos pass the same 18+ look as the documentary's photos (_sem_adulto: Codex -> Claude, else
    # DeepSeek by the words); a refused one is deleted and leaves the credits. Stock photos are not checked (as elsewhere)
    (work / "mc_seguranca").mkdir(parents=True, exist_ok=True)
    seguras = _sem_adulto({("mc", k): f for k, f in fotos}, {"mc": cands}, work / "mc_seguranca")
    fora = [k for k, _ in fotos if ("mc", k) not in seguras]
    if fora:
        cf = pasta / "creditos.json"
        try:
            creds = json.loads(cf.read_text(encoding="utf-8"))
            for k in fora:
                creds.pop(nomes[k], None)
            cf.write_text(json.dumps(creds, ensure_ascii=False, indent=1), encoding="utf-8")
            FR.baixar([], pasta)                                          # creditos.txt rewritten from the json
        except (OSError, ValueError):
            pass
        fotos = [(k, f) for k, f in fotos if ("mc", k) in seguras]
    if len(fotos) < n_min:
        return []
    cw, chh, cols = 320, 214, 5                                          # the numbered sheet the AI looks at
    folha = Image.new("RGB", (cw * cols, chh * ((len(fotos) + cols - 1) // cols)), "black")
    d = ImageDraw.Draw(folha)
    for j, (_, f) in enumerate(fotos):
        im = Image.open(f).convert("RGB")
        im.thumbnail((cw - 6, chh - 6))
        x, y = (j % cols) * cw + 3, (j // cols) * chh + 3
        folha.paste(im, (x, y))
        d.rectangle([x, y, x + 34, y + 26], fill="black")
        d.text((x + 6, y + 5), str(j + 1), fill="white")
    fp = work / "matchcut_folha.jpg"
    folha.save(fp, quality=88)
    got = _visao_json([fp], MC_PEDIDO.replace("{N}", str(len(fotos))).replace("{Q}", q), "diretor_matchcut", tipo=list) or []
    out = []
    for g in got:
        try:
            j, x, y, th = int(g["n"]) - 1, float(g["x"]), float(g["y"]), float(g.get("h") or .35)
        except (KeyError, TypeError, ValueError):
            continue
        if 0 <= j < len(fotos) and 0 <= x <= 1 and 0 <= y <= 1:
            f = fotos[j][1]
            w, h = Image.open(f).size
            out.append({"src": str(f), "w": w, "h": h, "ax": round(x, 3), "ay": round(y, 3), "th": round(min(1.0, max(.05, th)), 3)})
        if len(out) >= n_max:
            break
    LOG(f"  match cut '{q}': {len(cands)} achadas, {len(fotos)} baixadas, {len(out)} aprovadas")
    return out if len(out) >= n_min else []


def mergulho_do_lugar(q, work):
    """The satellite dive onto a place: its coordinates (OpenStreetMap), then the frames (NASA imagery, satelite.py) in the
    video's work folder. None when the place is not found or the imagery cannot be fetched."""
    import hashlib
    import satelite
    try:
        g = satelite.geocode(q)
        if not g:
            LOG(f"  satélite: '{q}' não achado no mapa")
            return None
        pasta = (IMG_DIR.parent if IMG_DIR else work) / "sat" / hashlib.md5(q.encode("utf-8")).hexdigest()[:10]
        t0 = time.time()
        n = satelite.mergulho(g[0], g[1], pasta)
    except Exception as e:                                               # noqa: BLE001 - no imagery, no dive
        LOG(f"  satélite: {type(e).__name__} {str(e)[:120]}")
        return None
    if IMG_DIR:                                                          # the imagery's credit goes with the others
        cf = IMG_DIR / "creditos.json"
        creds = json.loads(cf.read_text(encoding="utf-8")) if cf.exists() else {}
        creds["satelite_nasa"] = dict(satelite.CREDITO)
        cf.parent.mkdir(parents=True, exist_ok=True)
        cf.write_text(json.dumps(creds, ensure_ascii=False, indent=1), encoding="utf-8")
    LOG(f"  satélite '{q}': {g[0]:.3f}, {g[1]:.3f} ({g[2]}), {n} quadros em {time.time() - t0:.0f}s")
    return {"nome": q.split(",")[0].strip(), "lat": g[0], "lon": g[1], "frames": str(pasta), "n": n}


def manchetes_do_hook(bl, h, work, tipos=None):
    """2-4 headlines for the hook blocks (only in the 'Manchetes' option). Kept only when the block says the landing words and
    every number of the headline; one per block, one place tag. Cached in manchetes.json (a resumed run does not ask again)."""
    if HOOK_MODO != "manchetes" or not h:
        return []
    f = work / "manchetes.json"
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    grafico = {i for i in range(h) if tipos and i < len(tipos) and tipos[i] != "cena"}   # these blocks already show a graphic
    linhas = "\n".join(f"[{i}]{' (GRAPHIC BLOCK - never put anything here)' if i in grafico else ''} {bl[i]}" for i in range(h))
    obj, nota = llm.ask_json(MANCHETES_REGRA + linhas, effort="medium", timeout=300,
                             tag="diretor_manchetes", tipo=dict, exige=lambda o: isinstance(o.get("manchetes"), list))
    out, blocos_usados, lugar = [], set(), False             # one per block; the place tag may share it
    papel_em, usados_tipo, lugar_em, mc_em = [], set(), -9, -9
    hook_txt = " ".join(bl[:h])
    hook_nums = _numeros(hook_txt) | _numeros_extenso(hook_txt)
    hook_pal = {_npal(w) for w in hook_txt.split()}
    prio = {"matchcut": 0, "satelite": 1, "palavra": 2, "cartoes": 3, "frase": 4, "grande": 5, "lugar": 6}
    pedidas = [m for m in (obj or {}).get("manchetes") or [] if isinstance(m, dict)]
    for m in sorted(pedidas, key=lambda m: prio.get(str(m.get("tipo")), 9)):   # the most visual forms first
        try:
            i, tipo, diz = int(m.get("bloco")), str(m.get("tipo") or "grande"), str(m.get("diz") or "")
        except (TypeError, ValueError):
            continue
        txt = str(m.get("texto") or "").strip()
        if not (0 <= i < h) or i in grafico or tipo not in ("grande", "lugar", "palavra", "frase", "cartoes", "matchcut", "satelite"):
            continue
        if tipo != "lugar" and i in blocos_usados:
            continue
        if tipo in ("lugar", "palavra", "frase", "cartoes", "matchcut", "satelite") and tipo in usados_tipo:
            continue
        alvo, pal = [_npal(w) for w in diz.split() if _npal(w)], [_npal(w) for w in bl[i].split()]
        if not alvo or not any(pal[k:k + len(alvo)] == alvo for k in range(len(pal))):
            continue                                              # it would never land: the block does not say it
        nums_bloco = _numeros(bl[i]) | _numeros_extenso(bl[i])
        item = {"bloco": i, "tipo": tipo, "diz": diz}
        if tipo in ("grande", "lugar"):
            if not txt or len(txt.split()) > (5 if tipo == "lugar" else 4) or len(txt) > 34 or not _numeros(txt) <= nums_bloco:
                continue                                          # a number the block does not say is never shown
            item["texto"] = txt
        elif tipo == "palavra":
            p = str(m.get("palavra") or "").strip()
            leg = str(m.get("legenda") or "").strip()
            if len(p.split()) != 1 or not 2 <= len(_npal(p)) <= 12 or _npal(p) not in hook_pal:
                continue
            if leg and (len(leg.split()) > 4 or not _numeros(leg) <= hook_nums):
                leg = ""
            item.update(palavra=p, legenda=leg)
        elif tipo == "matchcut":
            q = " ".join(str(m.get("busca") or "").split()[:5])
            if not q:
                continue
            item["busca"] = q                                     # its photos come once its place is sure (below)
        elif tipo == "satelite":
            q = " ".join(str(m.get("lugar") or "").split()[:12])
            if not q:
                continue
            item["lugar"] = q                                     # the dive is drawn once its place is sure (below)
        elif tipo == "frase":
            ts = [_npal(w) for w in txt.split() if _npal(w)]
            if not 3 <= len(ts) <= 10 or sum(t in pal for t in ts) < .75 * len(ts) or not _numeros(txt) <= nums_bloco:
                continue
            dest = str(m.get("destaque") or "")
            item.update(texto=txt, destaque=dest if _npal(dest) in ts else "")
        else:
            itens = []
            for it in (m.get("itens") or [])[:2]:
                if not isinstance(it, dict):
                    continue
                v, r = str(it.get("valor") or "").strip(), str(it.get("rotulo") or "").strip()
                if v and len(v) <= 12 and _numeros(v) and _numeros(v) <= hook_nums and 1 <= len(r.split()) <= 3:
                    itens.append({"valor": v, "rotulo": r})
            if not itens:
                continue
            item["itens"] = itens
        if (tipo == "lugar" and (i in papel_em or i == mc_em)) or (tipo in ("palavra", "frase", "cartoes", "matchcut", "satelite") and i == lugar_em):
            continue                                              # the tag never sits on a paper card
        if tipo in ("palavra", "frase", "cartoes"):
            if any(abs(i - j) <= 1 for j in papel_em):
                continue                                          # two paper cards in a row read as a slideshow
        if tipo == "matchcut":
            fotos = matchcut_fotos(item["busca"], work)
            if not fotos:
                continue                                          # fewer than 6 good photos: no match cut
            item["fotos"] = fotos
            mc_em = i
        if tipo == "satelite":
            d = mergulho_do_lugar(item["lugar"], work)
            if not d:
                continue                                          # the place was not found on the map: no dive
            item.update(d)
            mc_em = i
        if tipo in ("palavra", "frase", "cartoes"):
            papel_em.append(i)
        out.append(item)
        if tipo != "lugar":
            blocos_usados.add(i)
        if tipo != "grande":
            usados_tipo.add(tipo)
        if tipo == "lugar":
            lugar_em = i
        if len(out) >= 5:
            break
    f.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    LOG(f"  manchetes do hook: {len(out)}" + (f" ({'; '.join(m['tipo'] + ': ' + str(m.get('texto') or m.get('palavra') or m.get('itens')) for m in out)})"
                                              if out else f" ({nota or 'nenhuma passou'})"))
    return out


# ── film effects by the narrative (the style's "Efeitos de filme: pela narrativa", DG_EFEITOS=narrativa) ─────────────
EFEITOS_REGRA = """These are the blocks of a documentary narration, numbered. Mark two things, ONLY where the narration truly
calls for them (most blocks get neither):
- "passado": blocks told as a MEMORY, a FLASHBACK or a step back to an OLDER time than the story around them ("back then",
  a childhood, an old photograph, a much older era). Not the whole film just because it is history: only the steps back.
- "viradas": blocks where the story TURNS: a new place, a new time, a new chapter of the story, a revelation.
Answer ONE JSON object only: {"passado": [block numbers], "viradas": [block numbers]}

"""


def efeitos_da_narrativa(bl, h, work, paragrafos=()):
    """{"passado": set, "viradas": set} of block numbers (saved in efeitos_narrativa.json: a retry does not ask again).
    Without an answer: the turns are the script's paragraph starts after the hook, and nothing is aged."""
    f = work / "efeitos_narrativa.json"
    if f.exists():
        d = json.loads(f.read_text(encoding="utf-8"))
        return {"passado": set(d.get("passado") or []), "viradas": set(d.get("viradas") or [])}
    linhas = "\n".join(f"[{i}] {' '.join(b.split())[:220]}" for i, b in enumerate(bl))
    obj, nota = llm.ask_json(EFEITOS_REGRA + linhas, effort="low", timeout=300, tag="diretor_efeitos", tipo=dict,
                             exige=lambda o: isinstance(o.get("passado"), list) and isinstance(o.get("viradas"), list))
    num = lambda xs: {int(x) for x in xs or [] if str(x).isdigit() and 0 <= int(x) < len(bl)}     # noqa: E731
    viradas = {i for i in paragrafos if i > h}
    passado = set()
    if obj:
        passado, viradas = num(obj.get("passado")), viradas | num(obj.get("viradas"))
    f.write_text(json.dumps({"passado": sorted(passado), "viradas": sorted(viradas), "ia": bool(obj)}, indent=1),
                 encoding="utf-8")
    LOG(f"  efeitos pela narrativa: {len(viradas)} viradas, {len(passado)} blocos de passado"
        + ("" if obj else f" (sem resposta da IA: {nota}; viradas = começos de parágrafo)"))
    return {"passado": passado, "viradas": viradas}


def montar(bl, blocos_ok, h, plano, shots, fotos, duracoes=None):
    """Footage first, then real photos and free stock, then stills of the subject's own footage, Codex last (none in
    no-AI mode); the hook as fast cuts with the strongest pictures."""
    livres = {}
    for s in shots:
        livres.setdefault(s["assunto"], []).append(s)
    for a in livres:
        livres[a].sort(key=lambda s: -s["nota"])
    abre = [bb["assunto"] for bb in blocos_ok[:3] if bb["k"] == "cena"] + [blocos_ok[h]["assunto"]]
    cenario = [x for x in dict.fromkeys(abre) if len(livres.get(x, [])) >= 4][:2]   # the film's place: its opening and
                                                                                    # title shots, never a side topic
    desenhos, B, quadros = {}, [], _QUADROS
    quadros.clear()
    usados_foto, usados_src, src_ant = {}, {}, [""]               # src_ant: the footage source of the block before

    def pega_shots(a, seg, n_max=None):
        """Shots of `a` for `seg` seconds: about one per TOMADA_S, each cut to its share of the block (a short shot gives
        the rest to the others: the engine only slows a little, then holds the last frame). A shot that looks like one
        shown in the last 30 s waits for later."""
        n_max = n_max or max(1, min(5, math.ceil(seg / TOMADA_S)))
        cara = lambda s: assinatura({"clip": [(s["src"], s["ss"], s["len"], s["vf"])]})
        esc = []

        def cabe(s):                                                   # new to the viewer and unlike this block's others
            return not ja_visto({"clip": [(s["src"], s["ss"], s["len"], s["vf"])]}) and \
                not any(parecidas(cara(s), cara(x)) for x in esc) and \
                sum(x["src"] == s["src"] for x in esc) < 2              # and 2 shots of one source at most
        for s in list(livres.get(a) or []):
            if len(esc) >= n_max:
                break
            if cabe(s):
                esc.append(s)
        while esc and sum(s["len"] for s in esc) < seg and len(esc) < 5:   # too short together: one more
            mais = next((s for s in livres[a] if s not in esc and cabe(s)), None)
            if not mais:
                break
            esc.append(mais)
        for s in esc:
            livres[a].remove(s)
        parte, falta, abertos = [0.0] * len(esc), seg + .5, list(range(len(esc)))
        while falta > .05 and abertos:
            cota = falta / len(abertos)
            for j in list(abertos):
                d = min(esc[j]["len"] - parte[j], cota)
                parte[j] += d
                falta -= d
                if esc[j]["len"] - parte[j] < .05:
                    abertos.remove(j)
        return [(s["src"], s["ss"], round(max(1.5, parte[j]), 2), s["vf"]) for j, s in enumerate(esc)]

    mostrados = []                                                     # (when, how it looks) of every picture placed
    agora = [0.0]

    def ja_visto(item, janela=VISTO_S):
        a_ = assinatura(item)
        return a_ is not None and any(parecidas(a_, x) and agora[0] - t < janela for t, x in mostrados)

    def mostra(item):
        mostrados.append((agora[0], assinatura(item)))

    def imagem(a, anterior=""):
        """A real photo of the subject (not the one just shown), else its Codex picture (no-AI mode: a still frame of the
        subject's own footage, else of the video's footage, else the least used photo of the video)."""
        for nome in fotos.get(a, []):
            if nome != anterior and usados_foto.get(nome, 0) < 3:
                usados_foto[nome] = usados_foto.get(nome, 0) + 1
                return nome
        nome = still(a)                                                # a still of a shot nobody has shown yet
        if nome:
            return nome
        if SEM_IA:                                                     # no AI: an unused shot of another subject, the
            for x in sorted((x for x in livres if livres[x] and x != a),          # least used source first
                            key=lambda x: (usados_src.get(livres[x][0]["src"], 0), -len(livres[x]))):
                nome = still(x)
                if nome:
                    return nome
            pool = sorted((n for ns in fotos.values() for n in ns if n != anterior), key=lambda n: usados_foto.get(n, 0))
            if pool:
                usados_foto[pool[0]] = usados_foto.get(pool[0], 0) + 1
                return pool[0]
            return fotos.get(a, [anterior])[0] if fotos.get(a) else anterior
        base = plano["assuntos"].get(a, {}).get("codex") or plano["assuntos"].get(a, {}).get("desc") or a
        nome = f"c_{a}_2" if anterior == f"c_{a}" else f"c_{a}"      # a second picture only where the same one would
        desenhos[nome] = base + (VARIA["_2"] if nome.endswith("_2") else "")   # follow itself
        return nome

    def codex_outro(a, ja):
        """Another Codex view of the subject (wider, then a close detail) that is not in `ja`; None in no-AI mode."""
        if SEM_IA:
            return None
        base = plano["assuntos"].get(a, {}).get("codex") or plano["assuntos"].get(a, {}).get("desc") or a
        for suf in ("", "_2", "_3"):
            nome = f"c_{a}{suf}"
            if nome not in ja:
                desenhos[nome] = base + VARIA.get(suf, "")
                return nome
        return None

    def still(a):
        """A still frame from an UNUSED shot of `a` (it leaves the pool, so neither the footage nor another still shows it
        again), never from the source that played in the block before (the user: the cuts showed the same thing)."""
        for s in list(livres.get(a) or []):
            if s["src"] != src_ant[0]:
                livres[a].remove(s)
                usados_src[s["src"]] = usados_src.get(s["src"], 0) + 1
                nome = f"q_{len(quadros):03d}"
                quadros[nome] = s
                return nome
        return None

    def fundo_de(clip_shot):
        """The fallback picture under a playing clip: a still of that same shot (only shown if the clip is missing)."""
        src, ss, ln, vf = clip_shot
        nome = f"q_{len(quadros):03d}"
        quadros[nome] = {"src": src, "ss": ss, "len": ln, "vf": vf}
        return nome

    def resolve(v, a):
        if isinstance(v, str) and v.startswith("@"):
            return imagem(v[1:] if v[1:] in plano["assuntos"] else a)
        if isinstance(v, list):
            return [resolve(x, a) for x in v]
        return v

    ultimo = ""
    hook_fonte, hook_fotos = {}, set()                           # what the hook already showed
    blocos_src = {}                                                   # how many blocks each source video appeared in
    for i, (t, b) in enumerate(zip(bl, blocos_ok)):
        a, seg = b["assunto"], len(t.split()) / PALAVRAS_POR_S
        if duracoes:
            agora[0], seg = sum(duracoes[:i]), duracoes[i]            # the block's real start and length in the voice
        else:
            agora[0] += 0 if i == 0 else len(bl[i - 1].split()) / PALAVRAS_POR_S
        if i < h and b["k"] == "p" and seg > PECA_HOOK_MAX_S:
            b = dict(b, k="cena")                                     # a graphic held 10 s stalled the hook: fast cuts
        elif i > h and b["k"] == "p" and B and B[-1]["k"] == "p":
            b = dict(b, k="cena")                                     # two graphics in a row held 19 s: the second is footage
        elif i > h and b["k"] == "p" and seg > PECA_MAX_S and (b["p"] not in CLIPBG_OK or not any(livres.values())):
            b = dict(b, k="cena")                                     # a framed photo held 15 s read as stuck: cuts
        blk = {"k": b["k"], "t": t}
        if b.get("key"):
            blk["key"] = b["key"]
        if b["k"] == "cena":
            if i < h:                                                   # the hook: a new picture every ~2.2 s
                seg_real = duracoes[i] if duracoes else len(t.split()) / PALAVRAS_POR_S
                n = max(2, min(12, math.ceil(seg_real / CORTE_HOOK_S)))  # the block's real length, not its word count
                clip = lambda s: {"clip": [(s["src"], s["ss"], min(s["len"], 4.0), s["vf"])]}
                no_bloco = {}

                def toma(x, nota_min=0, sobra=0):                       # cuts need DIFFERENT pictures: one source video
                    for s in list(livres.get(x) or []):                 # 2x per block and 3x per hook at most (11 cuts
                        if len(livres[x]) <= sobra:                     # inside one stock clip looked like no cut at all;
                            return None                                 # 2x per hook starved the longest block)
                        if no_bloco.get(s["src"], 0) < 2 and hook_fonte.get(s["src"], 0) < 3 and s["nota"] >= nota_min \
                                and not ja_visto({"clip": [(s["src"], s["ss"], s["len"], s["vf"])]}, 999):
                            livres[x].remove(s)
                            no_bloco[s["src"]] = no_bloco.get(s["src"], 0) + 1
                            hook_fonte[s["src"]] = hook_fonte.get(s["src"], 0) + 1
                            usados_src[s["src"]] = usados_src.get(s["src"], 0) + 1
                            mostra(clip(s))
                            return clip(s)
                    return None
                proprios = []
                while len(proprios) < n:
                    c = toma(a)
                    if not c:
                        break
                    proprios.append(c)
                fotos_a = [{"img": nome} for nome in fotos.get(a, [])
                           if nome not in hook_fotos and not ja_visto({"img": nome}, 999)][:3]
                seq = []
                while (proprios or fotos_a) and len(seq) < n:           # the block's own footage, its real photos between
                    if proprios:
                        seq.append(proprios.pop(0))
                    if fotos_a and len(seq) < n:
                        seq.append(fotos_a.pop(0))
                if not seq:                                             # nothing of its own: its picture opens the block,
                    nome = imagem(a, ultimo)                            # so the first thing seen is what is being said
                    if nome in hook_fotos:                              # (not a photo the hook already showed)
                        nome = imagem(a, nome)
                    seq.append({"img": nome})
                extra = []
                do_hook = [x for x in dict.fromkeys(bb["assunto"] for bb in blocos_ok[:h + 1]) if x != a]
                for x in list(cenario) + do_hook:                       # the film's place, the other hook subjects' good
                    while len(seq) + len(extra) < n:                    # shots (they keep 3 for their own blocks)
                        c = toma(x, 3, 0 if x in cenario else 2)
                        if not c:
                            break
                        extra.append(c)
                for x in do_hook:                                       # their real photos
                    for nome in [f for f in fotos.get(x, []) if f not in hook_fotos and not ja_visto({"img": f}, 999)][:2]:
                        if len(seq) + len(extra) < n and {"img": nome} not in seq + extra:
                            extra.append({"img": nome})
                while len(seq) + len(extra) < n:                        # a teaser: glimpses of the film's best footage
                    cands = [x for x in livres if x != a and len(livres[x]) > 2 and livres[x][0]["nota"] >= 3
                             and blocos_src.get(livres[x][0]["src"], 0) < 3]
                    c = None
                    for x in sorted(cands, key=lambda x: (usados_src.get(livres[x][0]["src"], 0), -livres[x][0]["nota"])):
                        c = toma(x, 3, 2)
                        if c:
                            break
                    if not c:
                        break
                    extra.append(c)
                if len(seq) + len(extra) < 2:                           # at worst a second picture of the subject (another
                    seq.append({"img": imagem(a, seq[0].get("img", ""))})   # photo, a still, or Codex's second one)
                for j, it in enumerate(extra):                          # its own pictures lead, the others between them
                    seq.insert(min(len(seq), 1 + 2 * j), it)
                fonte = lambda it: it["clip"][0][0] if it.get("clip") else it.get("img")
                ordem = seq[:1]                                         # never the same source twice in a row
                resto = seq[1:]
                while resto:
                    k = next((j for j, it in enumerate(resto) if fonte(it) != fonte(ordem[-1])), 0)
                    ordem.append(resto.pop(k))
                seq = ordem
                hook_fotos.update(it["img"] for it in seq if it.get("img"))   # a photo is seen once in the hook
                for it in seq:
                    if it.get("img"):
                        mostra(it)
                vistos = {json.dumps(it, sort_keys=True) for it in seq}
                if len(vistos) >= 2:                                    # cuts need two different pictures at least;
                    blk["seq"] = seq[:n]                                # otherwise the block stays on its one picture
                abre = (blk.get("seq") or seq)[0]
                blk["img"] = fundo_de(abre["clip"][0]) if abre.get("clip") else abre.get("img") or imagem(a, ultimo)
            else:
                cl = pega_shots(a, seg)
                if not cl and SEM_IA and not fotos.get(a):                 # no AI: the film's other footage, rotating
                    outros = [x for x in livres if livres[x] and livres[x][0]["src"] != src_ant[0]]
                    outro = min(outros, key=lambda x: (usados_src.get(livres[x][0]["src"], 0), -len(livres[x])), default=None)
                    cl = pega_shots(outro, seg) if outro else []
                if cl:
                    blk["clip"] = cl
                    for c in cl:
                        usados_src[c[0]] = usados_src.get(c[0], 0) + 1
                        mostra({"clip": [c]})
                blk["img"] = fundo_de(cl[0]) if cl else imagem(a, ultimo)
                if cl and (sum(float(c[2]) for c in cl) < seg - 2.5 or len(cl) < math.ceil(seg / 7.5)):   # too few
                    # seconds, or one long take: the rest in the
                    quer = max(len(cl) + 1, min(5, math.ceil(seg / TOMADA_S)))   # subject's pictures, cut in between
                    itens = [{"clip": [c], "som": None} for c in cl]
                    ja = set()
                    for _ in range(6):
                        if len(itens) >= quer:
                            break
                        nome = imagem(a, next(iter(ja), ultimo))
                        if nome in ja:
                            nome = codex_outro(a, ja)
                        if not nome or nome in ja or ja_visto({"img": nome}) or                                 any(parecidas(assinatura({"img": nome}), assinatura(x)) for x in itens):
                            break
                        ja.add(nome)
                        itens.insert(min(len(itens), 1 + 2 * (len(ja) - 1)), {"img": nome, "som": None})
                    if len(itens) > len(cl):
                        blk["seq"] = itens
                        blk.pop("clip", None)
                if not cl and seg > PARADA_MAX_S:                       # one still for 15 s read as "stuck": 2-4 pictures
                    quer = min(4, math.ceil(seg / PARADA_MAX_S))        # of the same subject (its other photos, a still
                    itens = [{"img": blk["img"], "som": None}]          # of its footage, Codex's other views)
                    for _ in range(6):
                        if len(itens) >= quer:
                            break
                        nome = imagem(a, itens[-1]["img"])
                        if nome in {it["img"] for it in itens}:
                            nome = codex_outro(a, {it["img"] for it in itens})
                        if not nome or nome in {it["img"] for it in itens}:
                            break
                        if ja_visto({"img": nome}) or any(parecidas(assinatura({"img": nome}), assinatura(x)) for x in itens):
                            continue
                        itens.append({"img": nome, "som": None})
                    if len(itens) >= 2:
                        blk["seq"] = itens
                for it in blk.get("seq") or ([{"img": blk["img"]}] if not cl else []):
                    mostra(it)
            ultimo = blk["img"]
        else:
            blk["p"] = b["p"]
            blk["c"] = {k: resolve(v, a) for k, v in b["c"].items()}
            for k in ("img", "bg"):                            # the piece's background: the block's subject
                if k in DICAS_EX.get(b["p"], {}) and k not in blk["c"]:
                    blk["c"][k] = imagem(a)
            if b.get("cap"):
                blk["cap"] = True
            alvo = max(1, math.ceil(seg / 5.5))                       # cuts behind a graphic: one per ~5.5 s
            if b["p"] in CLIPBG_OK and any(livres.values()):        # over footage: the
                cl = pega_shots(a, seg) if livres.get(a) else []       # subject's, else the film's main place (a
                for x in cenario:                                       # graphic on a still photo read as stuck)
                    if not cl and livres.get(x) and blocos_src.get(livres[x][0]["src"], 0) < 3:
                        cl = pega_shots(x, seg)
                for x in sorted((x for x in livres if livres[x] and x != a and blocos_src.get(livres[x][0]["src"], 0) < 3),
                                key=lambda x: (usados_src.get(livres[x][0]["src"], 0), -livres[x][0]["nota"])):   # (the best
                    # one alone came back 10 times: the same banknote all film long)
                    falta = seg - sum(float(c[2]) for c in cl)           # else / and the film's best unused footage
                    if falta <= 2.5 and len(cl) >= alvo:                # (dimmed behind the graphic), until the
                        break                                           # block is covered AND cut every ~5 s (one
                    cl += pega_shots(x, max(falta, seg / alvo), 1)      # 11 s take behind a graphic read as stuck)
                if len(cl) > 1:                                         # each take its share: the engine plays them
                    cota = seg / len(cl) + .3                           # in turn and drops what runs past the block
                    cl = [(c[0], c[1], round(min(float(c[2]), cota), 2), c[3]) for c in cl]
                if cl:
                    blk["clip"] = cl
                    for c in cl:
                        usados_src[c[0]] = usados_src.get(c[0], 0) + 1
                        mostra({"clip": [c]})
        B.append(blk)
        for src in {c[0] for c in blk.get("clip") or []} | {it["clip"][0][0] for it in blk.get("seq") or [] if it.get("clip")}:
            blocos_src[src] = blocos_src.get(src, 0) + 1                # one source in 3 blocks: no more as a reinforcement
        prox = (blk.get("clip") or [None])[0] or next((it["clip"][0] for it in blk.get("seq") or [] if it.get("clip")), None)
        src_ant[0] = prox[0] if prox else ""                           # what the next block must not repeat
    B[0]["sons"] = [(0.02, "hit")]
    B[h - 1]["sons"] = [(-1.8, "riser")]
    B[h]["titulo"] = (plano.get("titulo") or "").upper(), (plano.get("sub") or "").upper()
    if SEM_IA:
        return B, {}, quadros
    return B, desenhos, quadros


def fazer_quadros(quadros, img_dir):
    """No-AI mode: the still frames montar asked for, cut from the approved shots (logo crop included), 1920x1080 PNG."""
    def um(item):
        nome, s = item
        dest = img_dir / f"{nome}.png"
        if dest.exists():
            return
        vf = ",".join(x for x in (s.get("vf") or "", "scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080") if x)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{s['ss'] + s['len'] / 2:.2f}", "-i", str(CLIPS / f"{s['src']}.mp4"),
                        "-frames:v", "1", "-vf", vf, str(dest)], check=False, creationflags=NOWIN)
    img_dir.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(um, quadros.items()))


DICAS_EX = {}


def escrever_roteiro(slug, B, desenhos, h, work):
    (work / "roteiro.json").write_text(json.dumps({"B": B, "DESENHOS": desenhos, "HOOK": h}, ensure_ascii=False, indent=1),
                                       encoding="utf-8")
    return work / "roteiro.json"


# ── one command: the voice from second zero, the certain Codex pictures early, the engine at the end ─────
MOTOR = HERE / "motor.py"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _env_motor(slug, a, roteiro):
    _, work, job = base.projeto(slug)
    e = dict(os.environ, MOTOR_JOB=str(job), MOTOR_ROTEIRO=str(roteiro), MOTOR_OUT=str(Path(a.out) if a.out else
             base.projeto(slug)[0] / f"{slug}.mp4"), CADERNO_VOZ=a.voz, CADERNO_LANG=a.lang, DOCGERAL_TEMA="dia",
             DOCGERAL_CLIPES="1", CADERNO_VHS="1" if a.vhs else "0",
             DOCGERAL_FRAMES=str(job / "clipframes"), ESP_MOTORES_DIR=str(work), PYTHONIOENCODING="utf-8")
    if a.musica:
        e.update(CADERNO_MUSICA=a.musica, CADERNO_MUSICA_DB=str(a.musica_db))
    return e


def voz_ja(slug, bl, a, work):
    """The narration does not depend on the plan: Fish starts at second zero (the engine later finds it cached)."""
    job = base.projeto(slug)[2]
    if (job / "words.json").exists() and (job / "voz.wav").exists():
        return None
    rv = work / "roteiro_voz.json"                                  # the real blocks (the same chunks as the engine's)
    rv.write_text(json.dumps({"B": [{"k": "cena", "t": t} for t in bl], "DESENHOS": {}, "HOOK": None}, ensure_ascii=False),
                  encoding="utf-8")
    e = _env_motor(slug, a, rv)
    e["CADERNO_SO_VOZ"] = "1"
    job.mkdir(parents=True, exist_ok=True)
    return subprocess.Popen([sys.executable, "-u", str(MOTOR)], cwd=str(HERE), env=e, creationflags=NOWIN,
                            stdout=open(work / "voz.log", "w", encoding="utf-8"), stderr=subprocess.STDOUT)


def codex_cedo(plano, blocos_ok, img_dir, videos=None, cands=None):
    """Subjects with no footage search and no photo search will surely be Codex pictures: drawn now, beside the
    downloads and the looking (same names and style as the engine's, which then finds them done)."""
    import threading
    certos = []
    com_video = {v.get("assunto") or k for k, v in (videos or {}).items()}
    for b in blocos_ok:
        refs = [b["assunto"]] + [v[1:] for v in re.findall(r'"(@[a-z0-9_]+)"', json.dumps(b.get("c") or {}))]
        for x in refs:
            s = plano["assuntos"].get(x)
            sem_video = (videos is not None and x not in com_video) or (videos is None and not s.get("yt")) if s else False
            sem_foto = not s.get("foto") or (cands is not None and x not in cands) if s else False
            if s and sem_video and sem_foto and x not in certos:       # no footage found, no photo candidate: Codex
                certos.append(x)
    img_dir.mkdir(parents=True, exist_ok=True)
    for f in (img_dir / "_cedo.json", img_dir / "_cedo_fim"):          # a list from an older attempt never counts
        f.unlink(missing_ok=True)
    if not certos:
        return None
    (img_dir / "_cedo.json").write_text(json.dumps([f"c_{x}" for x in certos]), encoding="utf-8")   # the engine skips
                                                                                                     # these and waits

    def vai():
        try:
            import codex_img
            import doc_engine
            jobs = [(f"c_{x}", doc_engine.STYLE + (plano["assuntos"][x].get("codex") or plano["assuntos"][x]["desc"]),
                     img_dir / f"c_{x}.png") for x in certos]
            codex_img.gen_many(jobs, workers=8, ref=None, log=lambda m: None)
        except Exception as e:                                       # noqa: BLE001 - the engine draws what is missing
            LOG(f"  codex cedo: {type(e).__name__}: {str(e)[:120]}")
        finally:
            (img_dir / "_cedo_fim").write_text("1", encoding="utf-8")
    th = threading.Thread(target=vai, daemon=True)
    th.start()
    LOG(f"  codex cedo: {len(certos)} imagens começaram junto com os downloads")
    return th


# ── main ──────────────────────────────────────────────────────────────────────────────────────────────
def main():
    global DICAS_EX
    ap = argparse.ArgumentParser()
    ap.add_argument("txt")
    ap.add_argument("--slug", required=True)
    ap.add_argument("--baixar", action="store_true", help="(old flag: downloading is now the default)")
    ap.add_argument("--parar", action="store_true", help="stop before downloading (the list goes to baixar_proposto.json)")
    ap.add_argument("--rodar", action="store_true", help="render the video with the engine at the end (the voice starts now)")
    ap.add_argument("--voz", default="", help="the Fish voice id")
    ap.add_argument("--lang", default="en")
    ap.add_argument("--musica", default="", help="a track or a folder of tracks (empty = no music)")
    ap.add_argument("--musica-db", type=float, default=-28.0)
    ap.add_argument("--out", default="")
    ap.add_argument("--sem-youtube", dest="youtube", action="store_false", help="no YouTube footage")
    ap.add_argument("--sem-fotos", dest="fotos", action="store_false", help="no real archive photos")
    ap.add_argument("--sem-vhs", dest="vhs", action="store_false", help="no tape look on the footage")
    ap.add_argument("--revisar", action="store_true", help="after the video, the automatic review (+5 to 10 min)")
    ap.add_argument("--sem-imagem-ia", dest="sem_ia", action="store_true",
                    help="no AI pictures: footage, archive photos and free stock only")
    a = ap.parse_args()
    global SEM_IA
    SEM_IA = a.sem_ia
    t_all = time.time()
    tempos = {}
    pasta, work, job = base.projeto(a.slug)
    work.mkdir(parents=True, exist_ok=True)
    os.environ["ESP_MOTORES_DIR"] = str(work)                        # the engines' log of who answered goes with the video
    img_dir = job / "img"
    global IMG_DIR
    IMG_DIR = img_dir
    texto = Path(a.txt).read_text(encoding="utf-8")
    bl = blocos(texto)
    etapa("blocos", n=len(bl), palavras=len(texto.split()), min=round(len(texto.split()) / PALAVRAS_POR_S / 60, 1))
    LOG(f"1 blocos: {len(bl)} ({len(texto.split())} palavras, ~{len(texto.split()) / PALAVRAS_POR_S / 60:.1f} min)")
    pv = voz_ja(a.slug, bl, a, work) if a.rodar else None
    if pv:
        LOG("  voz: o Fish começou junto com o plano")
    etapa("plano")
    t0 = time.time()
    plano = planejar(bl, work)
    tempos["2_plano"] = round(time.time() - t0)
    _, DICAS_EX = catalogo()
    paragrafos = inicios_de_paragrafo(texto, bl)
    blocos_ok, h, avisos = conferir(plano, bl, DICAS_EX, paragrafos)
    for x in avisos:
        LOG("  conferência: " + x)
    n_p = sum(b["k"] == "p" for b in blocos_ok)
    LOG(f"2 plano: {n_p} peças, {len(bl) - n_p} cenas, {len(plano['assuntos'])} assuntos; hook até o bloco {h} "
        f"(~{sum(len(t.split()) for t in bl[:h]) / PALAVRAS_POR_S:.0f} s); título: {plano.get('titulo')} / {plano.get('sub')}")
    etapa("busca", cenas=len(blocos_ok))
    ex_m = ThreadPoolExecutor(2)                                      # the hook's headlines (option) beside the search
    fut_m = ex_m.submit(manchetes_do_hook, bl, h, work, [b.get("k") for b in blocos_ok])
    fut_e = ex_m.submit(efeitos_da_narrativa, bl, h, work, paragrafos) \
        if (os.environ.get("DG_EFEITOS") or "").strip().lower() == "narrativa" else None   # the film effects' cues
    t0 = time.time()
    videos = buscar_videos(plano, blocos_ok, h, work, youtube=a.youtube) if a.youtube or EST.ligado() else {}
    cands = buscar_fotos(plano, blocos_ok, h, work, reais=a.fotos) if a.fotos or EST.ligado() else {}
    tempos["3_busca"] = round(time.time() - t0)
    novos = {k: v for k, v in videos.items() if not v["ja_temos"]}
    prop = {"videos": videos, "mb_videos_novos": sum(v["mb"] for v in novos.values()),
            "fotos": {k: len(v) for k, v in cands.items()}, "miniaturas": sum(len(v) for v in cands.values())}
    (work / "baixar_proposto.json").write_text(json.dumps(prop, ensure_ascii=False, indent=1), encoding="utf-8")
    LOG(f"3 busca: {len(videos)} vídeos ({len(novos)} novos, ~{prop['mb_videos_novos']} MB), fotos para {len(cands)} assuntos "
        f"({prop['miniaturas']} miniaturas)")
    if a.parar:
        LOG("   parei antes de baixar: a lista está em baixar_proposto.json (rode de novo sem --parar)")
        return
    so_flow = (os.environ.get("DG_FILA_IMAGEM") or "").split(",")[0].strip().lower() == "flow"
    cx = codex_cedo(plano, blocos_ok, img_dir, videos, cands) if a.rodar and not SEM_IA and not so_flow else None
    if SEM_IA or so_flow:                                             # an early-Codex list of an older attempt never counts
        for f in (img_dir / "_cedo.json", img_dir / "_cedo_fim"):
            f.unlink(missing_ok=True)
    img_dir.mkdir(parents=True, exist_ok=True)
    t_fotos = time.time()
    ex_fotos = ThreadPoolExecutor(1)                                    # the photos are chosen while the videos download
    fut_fotos = ex_fotos.submit(escolher_fotos, cands, plano, work, img_dir)
    etapa("downloads", videos=len(videos), fotos=sum(len(v) for v in cands.values()))
    t0 = time.time()
    with ThreadPoolExecutor(6) as ex:
        got = list(ex.map(lambda kv: (kv[1].get("assunto") or kv[0], kv[1]["id"],
                                      baixar_video(kv[1]["id"], dur=kv[1].get("dur") or 0, item=kv[1])),
                          videos.items()))
    tempos["4_baixar_videos"] = round(time.time() - t0)
    LOG(f"4 vídeos: {sum(1 for g in got if g[2])} de {len(got)} ({tempos['4_baixar_videos']} s)")
    etapa("escolha", videos=sum(1 for g in got if g[2]))
    t0 = time.time()
    shots = []

    def tomadas_de(g):
        """One footage file that fails is skipped, never the whole video (28/set: a student's video stopped here, always on the
        same file, so "Continuar" stopped there again). Every engine hung = the run stops, to be continued later."""
        if not g[2]:
            return []
        try:
            return escolher_tomadas(g[1], g[0], plano, work)
        except llm.VisionTimeout:
            raise
        except Exception as e:                                          # noqa: BLE001
            LOG(f"  tomadas {g[1]}: {type(e).__name__} {str(e)[:120]} — vídeo pulado, o resto segue")
            return []
    with ThreadPoolExecutor(6) as ex:                                   # stock clips for every subject: more to look at
        for kept in ex.map(tomadas_de, got):
            shots += kept
    tempos["5_tomadas"] = round(time.time() - t0)
    fotos = fut_fotos.result()
    ex_fotos.shutdown()
    tempos["5_fotos_total"] = round(time.time() - t_fotos)
    duracoes = duracoes_da_voz(job, bl, pv) if pv or (Path(job) / "words.json").exists() else None
    B, desenhos, quadros = montar(bl, blocos_ok, h, plano, shots, fotos, duracoes)
    try:
        for m in fut_m.result():                                      # 'Manchetes' hook: headlines on its cut blocks
            if m["bloco"] < len(B) and B[m["bloco"]].get("k") == "cena":
                B[m["bloco"]].setdefault("manchetes", []).append({k: v for k, v in m.items() if k != "bloco"})
    except Exception as e:
        LOG(f"  manchetes do hook: {type(e).__name__} — hook sem manchetes")
    if fut_e:                                                         # film effects by the narrative: the blocks' cues
        try:
            marcas = fut_e.result()
            for i, b in enumerate(B):
                if i in marcas["viradas"]:
                    b["virada"] = True
                if i in marcas["passado"]:
                    b["passado"] = True
        except Exception as e:                                        # noqa: BLE001 - effects are extras: never fatal
            LOG(f"  efeitos pela narrativa: {type(e).__name__} — sem marcas")
    ex_m.shutdown()
    if HOOK_MODO == "manchetes" and h < len(B):
        B[h]["titulo_estilo"] = "manchete"
    if quadros:
        fazer_quadros(quadros, img_dir)
        LOG(f"  {len(quadros)} quadros tirados das filmagens" + (" (sem imagem de IA)" if SEM_IA else ""))
    mod = escrever_roteiro(a.slug, B, desenhos, h, work)
    etapa("roteiro", cenas=len(B), imagens=len(desenhos), tomadas=len(shots), fotos=sum(len(v) for v in fotos.values()))
    tempos["total_diretor"] = round(time.time() - t_all)
    (work / "tempos.json").write_text(json.dumps(tempos, indent=1), encoding="utf-8")
    n_clip = sum(1 for b in B if b.get("clip") or any(it.get("clip") for it in b.get("seq") or []))
    n_real = sum(len(v) for v in fotos.values())
    LOG(f"6 roteiro: {mod.name} — {len(B)} blocos, {n_clip} com filmagem, {n_real} fotos reais, {len(desenhos)} imagens Codex; "
        f"diretor {tempos['total_diretor']} s")
    (work / "baixados.json").write_text(json.dumps({"videos": {k: {x: v[x] for x in ("id", "titulo", "canal", "mb", "ja_temos")}
                                                               for k, v in videos.items()},
                                                    "fotos": {k: v for k, v in fotos.items() if v}}, ensure_ascii=False, indent=1),
                                        encoding="utf-8")
    if not a.rodar:
        return
    t0 = time.time()
    if pv:
        if pv.wait() != 0:                                            # the voice (long done by now)
            LOG("  voz: a narração antecipada falhou (diretor/voz.log); o motor tenta de novo, reaproveitando as partes prontas")
    tempos["7_espera_voz_codex"] = round(time.time() - t0)
    LOG(f"7 motor: começa ({tempos['7_espera_voz_codex']} s esperando a voz/Codex)")
    etapa("render", cenas=len(B))
    t0 = time.time()
    job.mkdir(parents=True, exist_ok=True)
    with open(job / "run.log", "w", encoding="utf-8") as lg:
        r = subprocess.run([sys.executable, "-u", str(MOTOR)], cwd=str(HERE), env=_env_motor(a.slug, a, mod),
                           stdout=lg, stderr=subprocess.STDOUT, creationflags=NOWIN)
    tempos["8_motor"] = round(time.time() - t0)
    if r.returncode == 0 and a.revisar:                               # the automatic review, only when the student asked
        etapa("revisao")
        t0 = time.time()
        import revisor
        revisor.revisar_e_refazer(a.slug, _env_motor(a.slug, a, mod), log=LOG)
        tempos["9_revisao"] = round(time.time() - t0)
    tempos["TOTAL"] = round(time.time() - t_all)
    (work / "tempos.json").write_text(json.dumps(tempos, indent=1), encoding="utf-8")
    (pasta / "creditos.txt").write_text((img_dir / "creditos.txt").read_text(encoding="utf-8")
                                        if (img_dir / "creditos.txt").exists() else "", encoding="utf-8")
    LOG(f"8 vídeo: {'pronto' if r.returncode == 0 else 'FALHOU'} — motor {tempos['8_motor']} s; TOTAL {tempos['TOTAL'] / 60:.1f} min")
    # (v21 cleaned the work files here, before the studio checked the MP4; here the studio's delivery cleans them AFTER the
    # MP4 is checked and delivered - estudio/entrega.py - and only when the style's "limpar" option is on)
    etapa("pronto" if r.returncode == 0 else "falhou", total_s=tempos["TOTAL"])
    sys.exit(r.returncode)


if __name__ == "__main__":
    main()
