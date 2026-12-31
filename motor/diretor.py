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
from itertools import zip_longest
import math
import os
import random
import re
import threading
import shutil
import subprocess
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
import base  # noqa: E402  (the package's folders)
CLIPS = base.CLIPS                                                       # footage already downloaded: every video reuses it

os.environ.setdefault("ESP_CODEX_PARALELO", "8" if os.environ.get("DG_TURBO", "1") != "0" else "6")
# Mac (14/nov): "modo agressivo" - as many things at once as an M3 with 16 GB takes (DG_TURBO=0 = the old numbers)
_TURBO = os.environ.get("DG_TURBO", "1") != "0"
T_BUSCA = 8 if _TURBO else 4          # YouTube and free stock searches
T_FOTOS_SITES = 6 if _TURBO else 4    # subjects searched on Commons / archive.org side by side (each site stays serial)
T_FOLHAS = 6 if _TURBO else 4         # contact sheets looked at by the AIs side by side
T_MINI = 12 if _TURBO else 6          # photo thumbnails downloaded side by side
T_BAIXA = 10 if _TURBO else 6         # videos downloaded AND looked at side by side   # the plan chunks and the shot sheets: 6 Codex calls at once (was 3)
import llm  # noqa: E402  (the AI queues)
import fontes_reais as FR  # noqa: E402
import estoque as EST  # noqa: E402
import filtro_adulto  # noqa: E402  (nothing for adults in the Wikipedia / archive.org photos)
import vinheta  # noqa: E402  (19/dez: subscribe screens / end screens inside YouTube videos)
import promessa as PROM  # noqa: E402  (26/nov: title + description -> what the b-roll must deliver)
FICHA = {}                       # the video's promise (promessa.ficha); {} = everything as before

FONT = str(base.FONTS / "Inter-SemiBold.ttf")
PALAVRAS_POR_S = 2.75            # narration pace used to estimate a block's length before the voice exists
FILMAGEM = {                     # how much footage (the studio's "Filmagem" option, DG_FILMAGEM)
    "muita": {"secao": 600, "inteiro_ate": 1200, "yt_top": 10, "max_videos": 30, "estoque": 36},   # recommended
    "normal": {"secao": 360, "inteiro_ate": 1200, "yt_top": 0, "max_videos": 18, "estoque": 30},
    "pouca": {"secao": 240, "inteiro_ate": 240, "yt_top": 0, "max_videos": 12, "estoque": 20},     # slow internet
}.get(os.environ.get("DG_FILMAGEM", "muita"), None) or {"secao": 600, "inteiro_ate": 1200, "yt_top": 10, "max_videos": 30,
                                                           "estoque": 36}
try:                             # Mac (adaptação local, 13/nov): % dos blocos com filmagem depois do hook (o resto: imagens)
    VIDEO_PCT = max(0, min(100, int(os.environ.get("DG_VIDEO_PCT", "100"))))
except ValueError:
    VIDEO_PCT = 100
if VIDEO_PCT < 100:              # menos filmagem = menos vídeos baixados e menos IA olhando tomadas
    FILMAGEM = dict(FILMAGEM, max_videos=max(4, round(FILMAGEM["max_videos"] * VIDEO_PCT / 100)),
                    yt_top=round(FILMAGEM["yt_top"] * VIDEO_PCT / 100), estoque=max(6, round(FILMAGEM["estoque"] * VIDEO_PCT / 100)))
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
    print("@@ " + json.dumps(dict(info, etapa=nome, t=round(time.time())), ensure_ascii=False), flush=True)   # t: when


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
    import variacao
    out, cur, teto = [], "", maximo
    lo, hi = minimo, maximo
    for f in frases(texto):
        for p in _parte_longa(f):
            r = variacao.acaso("bloco", len(out))                     # 31/dez: every block its own length
            if r:
                minimo = max(5, round(lo * r.uniform(.6, 1.6)))
                maximo = max(minimo + 6, round(hi * r.uniform(.75, 1.15)))
            if cur and len((cur + " " + p).split()) > min(maximo, teto):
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
        "K23", "K24", "K25", "K26", "K27", "K28", "K29", "K30", "K31", "K33", "K34", "K35", "K36",
        "K40", "K41", "K42", "K43", "K44", "K45", "K46", "K47", "K48", "K49", "K50", "K51", "K53",
        "K70", "K71", "K72", "K73", "K74", "K75", "K76", "K77",
        "K78", "K79", "K80", "K81", "K82", "K83", "K84", "K85", "K86", "K87", "K88", "K89",
        "K91", "K92", "K93", "K94"]
ANTIGO = ["K91", "K92", "K93", "K94"]           # Mac (24/dez): the "Arquivo Antigo" look has these four only
# Mac (14/dez): the "Caso Real" look has its own catalogue (short, so the plan costs less); other looks never see it
CASO_REAL = ["K75", "K78", "K79", "K80", "K81", "K82", "K83", "K84", "K85", "K86", "K87", "K88", "K89"]
# (K60/K61, the 3D scene engine of 14/nov, were taken out on the user's word: "ficou muito ruim")
# (K10, K18, K20 place things at exact spots of a picture and K16 quotes a document word for word: hand-made only)
DICAS = {
    "K78": "a film strip of 3-5 photos sliding, one circled in red (destaque = its number): imgs of different subjects the "
           "narration lists; legenda = 1-3 words of the block",
    "K79": "a REAL tilted satellite view with glowing tags on 1 or 2 places NAMED in the block: lugares = [[longitude, "
           "latitude, \"PLACE\", \"city\"]] (exact real coordinates); use for every new street, neighbourhood, town or prison",
    "K80": "a FACT SHEET: photo + short title + 2-4 rows linhas = [[\"key\", \"value\", mode]] (mode = \"\", ouro, sim, nao); "
           "every value is something the narration says - job, buyer, seller, verdict, price, what was not found",
    "K81": "3D stacks of money for a sum of money the narration says: valor, rotulo (whose estimate / what it is), extra "
           "(\"a year\" or blank), pilha = grande (millions) | pequena (thousands), etiqueta (small comparison figure or blank)",
    "K82": "a QUOTE someone really says in the narration, word for word: frase (first half) + destaque (second half, in gold), "
           "autor, cargo, img behind; pessoa = @their photo only if it is a portrait of the speaker, else blank",
    "K83": "a person linked to a company/place: img, nome, icone (predio, casa, banco, dinheiro, documento, carro, mala, cela, "
           "arvore, chave), alvo = the company/place name, ligacao = 2-5 words, palavra = the one striking word",
    "K84": "a run of YEARS, each getting the same stamp (anos = 3-6 years the narration covers, carimbo = 1-3 words, topo = "
           "2 words); img = the person",
    "K85": "bars comparing 2-3 amounts the narration says: titulo, barras = [[\"label\", \"$11,400\"], ...]",
    "K86": "a gold timeline: titulo, pontos = [[\"year\", \"3-6 words\"]] (2-5, years the narration says), atual = which one now, img behind",
    "K87": "the subject (a house, a car, a person) lit with a gold outline over its darkened photo, with a huge figure: img, "
           "rotulo (what the figure is), valor (as said), nota (1-2 words or blank)",
    "K88": "a person cut out of their photo beside 1-2 giant words (palavras, e.g. a family or organisation name) and a short "
           "marked caption (legendas = 1 phrase of the block); img = @the person, bg = @a scene",
    "K89": "two portraits side by side: titulo, retratos = [[img, name, 2-4 words], [img, name, 2-4 words]]",
    "K91": "a TYPEWRITTEN TRANSCRIPTION with an amber marker: trecho = 20-60 words copied EXACTLY from this block (and the next), "
           "grifo = 6-20 consecutive words of trecho to highlight. Use it whenever the narration reports what a person said, "
           "remembered, wrote or what a record states - about 1 in every 4 blocks",
    "K92": "a CHAPTER card, only where a new part or person of the story begins: kicker = CHAPTER ONE/TWO... in the narration's "
           "language, titulo = 1-4 words",
    "K93": "a DATE / FACT card: data = the year or date (or short place + date) as said, linha = 3-8 words, ambar = 3-8 words "
           "with the consequence; all said in the narration",
    "K94": "an old flat map: lugares = [[longitude, latitude, \"PLACE\"]] (1-3 places NAMED in the narration, exact real "
           "coordinates), rota = \"sim\" only when someone travels between them, else blank",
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
    "K40": "a new position of a countdown/ranking starts ('number 7', '7th place'): n = that number, name, sub = one short "
           "detail; use it at the START of EVERY item of a ranking", "K41": "a figure about what is on screen (price, total, "
           "percentage, date) as a small box in the corner over the footage; kicker = what it is, value exactly as spoken",
    "K42": "a short punchy sentence of this block (max 12 words) in a box over the footage",
    "K43": "one big striking figure on a plain ground (kicker = what it measures)", "K44": "2-4 values compared as bars "
           "(barras = [[label, value as spoken], ...]; the first is highlighted)", "K45": "a new section or chapter title over "
           "the footage (kicker, title 1-3 words, sub)", "K46": "THE most striking sentence of a turning point, alone on "
           "a plain screen, big words landing one by one (text max 9 words exactly as spoken; destaque = 1-2 of its words; "
           "fundo = 'escuro' or 'claro'); only at the strongest moments, at most once every ~12 blocks",
    "K47": "3D: the Earth turns in space and the camera dives to ONE exact place named in the block (lon, lat of it; name; "
           "sub = region/country; hot = its country's 2-letter code); prefer it to K19 when a city/site is introduced",
    "K48": "3D: 2-5 values compared as 3D bars with the camera turning around them (barras = [[label, value as spoken], ...])",
    "K50": "ANIMATED 3D: a trip on the globe - a plane, ship or car travels in an arc from one place to another "
           "(de = [lon, lat, NAME], para = [lon, lat, NAME], veiculo = aviao | navio | carro); when the narration moves "
           "something or someone between two places (a flight, a voyage, an export, a migration, an invasion)",
    "K51": "ANIMATED 3D: one huge number in 3D relief counting up (value exactly as spoken, kicker = what it counts, sub); "
           "for THE big figure of a part of the video",
    "K53": "ANIMATED 3D: the camera travels through time - 2-5 dated steps come towards it (itens = [[year, 3-6 words], ...]; "
           "years as spoken); when the narration tells how something evolved",
    "K60": "ANIMATED 3D SCENE built from a recipe - for an ACTION the narration describes that footage rarely shows well "
           "(a plane taking off, a missile launch, an explosion, a shot, a crash, a ship at sea, a coin spinning): "
           "objeto = aviao|helicoptero|carro|tanque|navio|foguete|missil|moeda, acao = decolar|passar|orbitar|cair|explodir|"
           "atirar|subir, ambiente = ceu|pista|deserto|cidade|mar|espaco, camera = orbita|segue|baixa|fixa, texto = '' or 2-5 "
           "words of the block; at most once every ~8 blocks, at the most dramatic actions",
    "K61": "FREE 3D SCENE you BUILD from basic pieces when K60's list has no such thing (a train, a dinosaur, a castle, a "
           "bomb, a bridge, a robot, a ship of another kind...). Units ~ metres, +X forward, Y up, ground at y=0. pecas: up to "
           "60 of {id, forma: caixa|cilindro|esfera|cone|toro|plano, tam: caixa [w,h,d] / cilindro [radius,height,radius2] / "
           "esfera [r] / cone [r,h] / toro [r,tube], cor '#hex', mat: fosco|metal|vidro|madeira|brilho|pedra, pos [x,y,z], "
           "rot [deg,deg,deg], pai: id of the parent (children move with it; put the whole object under one invisible "
           "parent of tam [0.1,0.1,0.1])}. movimentos: {alvo, tipo: mover (de,para) | girar (eixo, graus) | girar_sempre "
           "(eixo, vel rad/s) | subir (altura) | cair | orbitar (centro, raio, voltas) | pulsar (amp, vel) | balancar | sumir "
           "| aparecer, ini, fim (0-1 of the block)}. efeitos: {tipo: explosao|fumaca|fogo|faiscas, em: id or [x,y,z], "
           "quando 0-1, escala}. sons: {som: explosao|tiro|turbina|foguete|motor|helice|whoosh|hit|thud|riser, quando 0-1}. "
           "camera {modo: orbita|segue|baixa|fixa, alvo: id}. Make it recognisable with 8-40 pieces and give it MOTION",
    "K70": "INVESTIGATIVE: one huge figure in glowing dots on black (value exactly as spoken; sub = a short typewriter "
           "caption: what it is · year); for THE money/number that opens a story",
    "K71": "INVESTIGATIVE: the WANTED file of a PERSON named (img = @their photo; palavra = WANTED or the narration's word "
           "for it; kicker = ALIAS/NOME/CARGO; nome = how they are known; linha = full name · source; carimbo = 2-3 words "
           "the narration says about them, e.g. NEVER CAUGHT; numero + rotulo_numero only if a figure about them is spoken)",
    "K72": "INVESTIGATIVE: an evidence board - 2-4 people or things the narration CONNECTS (fotos = [[@subject, CAPTION], ...]), "
           "red string between them, and a label (kicker, nome, linha) on the key one",
    "K73": "INVESTIGATIVE: an official document/statement/letter/report the narration quotes or cites (orgao, titulo, texto = "
           "3-5 plausible sentences around the quote WITHOUT inventing facts, grifo = the exact quoted words, fonte = who issued it)",
    "K74": "INVESTIGATIVE: a confidential folder with 1-4 question cards (cartoes = icons of what is unknown: aviao, pessoa, "
           "carro, dinheiro, documento, barco, casa, predio...; carimbo = CONFIDENTIAL or the narration's word); when the "
           "narration raises open questions",
    "K75": "INVESTIGATIVE: a REAL satellite map between TWO places named (de = [lon, lat, NAME], para = [lon, lat, NAME]); "
           "the straight-line distance is measured by the studio; for a journey, a border crossing, an escape",
    "K76": "INVESTIGATIVE: a chapter title (grande = 1 huge word, antes / depois = 1-3 words each side of a halftone portrait "
           "img = @person or subject, capitulo = 'Capítulo 2' in the narration's language) where a new part of the story starts",
    "K77": "INVESTIGATIVE RECONSTRUCTION: a flat 2D illustration of WHAT HAPPENED when no footage exists (a landing, an arrest, "
           "a raid, an escape, a robbery, a battle, a sinking, a chase - ANY event). cenario = pista|rua|deserto|mar|cidade|"
           "fronteira|floresta|montanha|interior|prisao|rio|batalha|vila|ceu|espaco, hora = noite|dia, elementos = up to 12 "
           "{icone: aviao|jato|helicoptero|foguete|carro|van|caminhao|moto|trem|tanque|navio|barco|submarino|cavalo|pessoa|"
           "soldado|predio|banco|casa|hangar|torre|muro|cela|arvore|montanha|holofote|mesa|cadeira|pistola|fuzil|bomba|fogo|"
           "explosao|dinheiro|mala|chave|documento|celular|computador|seta, x0, x1 (0-1 across: where it enters and stops), "
           "y and y1 (0.55-0.78 on the ground, lower = nearer; y1 moves it up/down: sinking, falling, climbing), rot0/rot1 "
           "(degrees: tilting, capsizing), tam (0.04 person - 0.25 big ship), ini, fim (0-1 of the block), aparece and some "
           "(0-1: appears / disappears), cor (branco|vermelho|ciano|amarelo|preto|cinza; red = the key person/thing), rotulo "
           "(2-3 words), sub, virado}, setas = up to 6 {de [x,y], para [x,y], quando, rotulo} (a dashed route/escape path), "
           "corte = {icone, quando 0-1, pessoas = [{x 0-1 along it, rotulo, destaque}]} to cut the vehicle open in cyan lines and "
           "show who was inside, carimbo = {texto, quando}, rotulo = RECONSTRUÇÃO in the narration's language. "
           "IT MUST MAKE SENSE: use it ONLY when THIS block describes a physical event you can draw (something moves, sinks, "
           "falls, attacks, escapes, arrives, collides) - never for an abstract line ('the radars track every object'); "
           "every element is a thing the block NAMES (or its obvious setting); the motion IS the block's verb: sinking = y1 "
           "lower (bigger) than y, the bow goes down; an attack = the attacker's x1 reaches the target, then an explosao "
           "appears there; an escape = the person/vehicle leaves the screen (x1 < 0 or > 1) along a seta. Drawings face RIGHT "
           "(nose/bow on the right); we turn a vehicle that goes left and point missiles along their path for you. Give "
           "each moving element, seta and carimbo a \"diz\": ONE word of the block exactly as spoken - it moves/appears ON "
           "that word (real voice timing)",
    "K49": "3D: a key photo floating in depth with the camera moving in (img + img2 + img3 of the subject; kicker; title = "
           "2-5 words of the block); for a dramatic beat, at most once every ~10 blocks",
}
FOTO_KEYS = ("img", "bg", "imgs", "items", "left", "right")        # content fields that hold pictures
TETO_PALAVRAS = {"K1": ("parts", 14), "K2": ("q", 14), "K25": ("text", 16), "K24": ("quote", 18)}   # words that fit
QUASE = {"roughly", "about", "around", "approximately", "approx", "nearly", "almost", "close to", "closer to", "some", "circa"}
MAIS = {"more than", "over", "at least", "upwards of", "well over"}
MENOS = {"less than", "under", "fewer than", "below"}
OPC_TXT = {"grifo", "antes", "depois", "ambar", "rota", "sub", "note", "source", "kicker", "years", "sub_a", "sub_b", "role", "pre", "suf", "label"}   # may be blank
OPC_ESTILO = {"destaque", "legenda", "pessoa", "extra", "etiqueta", "nota", "topo", "atual", "ligacao", "legendas", "bg", "pilha", "grade", "glow", "size", "grid", "dec", "lines", "areas", "at", "hot", "camera", "ambiente", "texto", "movimentos",
              "efeitos", "sons", "palavra", "carimbo", "numero", "rotulo_numero", "linha", "orgao", "fonte", "corte", "hora", "rotulo",
              "antes", "depois", "capitulo", "kicker"}                   # the piece's own look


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
    if (os.environ.get("DOCGERAL_TEMA") or "").lower() == "casofile":
        cods = CASO_REAL
    elif (os.environ.get("DOCGERAL_TEMA") or "").lower() == "antigo":
        cods = ANTIGO
    else:
        cods = [c for c in AUTO if c == "K75" or (c not in CASO_REAL and c not in ANTIGO)]
    return "\n".join(f"- {c} ({DP.PIECES[c][0]}): {DICAS[c]}. Example c = {json.dumps(ex[c], ensure_ascii=False)}" for c in cods) + (("\nTHIS FILM'S LOOK is an old-archive documentary: use ONLY the pieces listed above (ignore any other "
                    "piece code named elsewhere). Pictures are old photographs and archive film; most blocks are cena. Every footage and photo search query must ask for ARCHIVAL material of the period (words like 'archival film', 'newsreel', '1920s photo'), never modern drone, tourism or present-day footage.") if cods is ANTIGO else ""), ex


REGRAS = """You are the senior video editor and director of a high-retention YouTube channel. The niche can be ANYTHING
(history, cars, money, real estate, health, faith, relationships, true crime, travel, science...): read the narration and
edit it the way the best channels of THAT niche do. You plan the pictures for a narration that is already written. The
finished video shows real footage and real photos first, generated photos only as a fallback, and on-screen graphics
("pieces") where the narration gives something to show.

HOW A PROFESSIONAL EDIT FEELS (follow it):
- Something changes on screen every 3-5 seconds: a new shot, a graphic landing, a camera move. Nothing sits still.
- Every concrete thing the narration says becomes visual: a PLACE -> a map or the 3D globe (K47) the first time it is named;
  a TRIP between two places -> the animated route on the globe (K50); THE big number of a part -> the 3D counter (K51);
  how something EVOLVED over years -> the 3D timeline (K53);
  a NUMBER/PRICE/% -> a figure on screen (K41 over footage, K43, K11, K12); a COMPARISON or 2-5 values -> bars (K48 3D,
  K44, K21, K33); a CHANGE OVER TIME -> a line chart (K13) or timeline (K14/K22); a LIST -> K4; a PERSON named -> K5; a DATE
  -> K6; a RANKING -> K40 on every position; a QUOTE -> K24; a QUESTION to the viewer -> K2; a TURNING POINT -> K46 (rare).
- Alternate: graphic, footage, graphic, footage. Graphics that sit OVER footage (K41, K42, K45) keep the motion going.
- Footage blocks get a camera move in "fx" (see below), chosen for the meaning: a reveal or a hit word -> "punch"; danger,
  crash, shock -> "shake"; a new place or topic -> "whip"; tech, error, secret, hack -> "glitch"; emotion or a slow
  important line -> "foco"; calm description -> "dolly". Vary them: never the same fx three blocks in a row.

For EVERY block below return:
  {"i": <block index>, "k": "cena" | "p", "assunto": "<subject id>", "key": "<one word of the block to highlight, or ''>",
   "p": "<piece code, only when k = p>", "c": {<the piece's content, only when k = p>}, "cap": <true to also show captions on a piece>,
   "fx": "<only when k = cena: dolly | punch | shake | whip | glitch | foco>",
   "ver": [<only when k = cena and the block NAMES 2-4 different things: {"diz": "<ONE word exactly as spoken>", "assunto": "<id>"}>]}
- "ver" = the beats of a block: the picture CHANGES exactly on that spoken word (we cut on the word's real time in the voice).
  A good documentary shows each thing the moment it is said: "Ismay met the designer to discuss the grand staircase and the
  bulkheads" -> [{"diz": "Ismay", "assunto": "bruce_ismay"}, {"diz": "escadaria", "assunto": "grand_staircase"},
  {"diz": "anteparas", "assunto": "bulkheads_cutaway"}]. The first beat is the block's first named thing. Use it on most
  cena blocks that name a person, a place, an object or an action; one beat every 2-4 seconds; never invent a word.
- THE HOOK DECIDES IF THE VIEWER STAYS: EVERY cena block before hook_fim MUST have "ver", one beat for EVERY concrete thing
  the sentence names, in order (a date -> the era's picture, "plane" -> the plane, "45 people" -> the passengers, "Andes"
  -> the mountains). A hook picture that does not show what is being said loses the viewer: precision over variety.
  Give those subjects precise "yt"/"foto" searches (the exact event, place, vehicle, person, year).
- k = "cena": the block is shown as footage or a photo of its subject, with captions.
- k = "p": one of the pieces below. Its on-screen text must come from THIS block's words (numbers, names, dates exactly as
  spoken; nothing invented; UPPERCASE short labels like the examples; the narration's language). Fields holding a picture
  take "@<subject id>". Keep the example's field names. Pieces are about {RITMO}% of the blocks: the viewer should see text or
  a figure land on screen every few seconds (K41 and K42 sit OVER the footage, so they keep the video moving); never two
  identical pieces in a row, never more than 2 pieces in a row; K1, K2 and K25 at most once every ~10 blocks. In a
  ranking/countdown, EVERY new position starts with K40.
- EVERY word you put on screen (labels, stamps, kickers, the WANTED word, RECONSTRUCTION, chapter titles) is in the
  NARRATION'S language - a German narration gets GESUCHT, REKONSTRUKTION, VERTRAULICH; never English by habit.
- A block may carry a "DIRECTOR NOTE from the channel owner": it is an ORDER for that block - show the graphic, map or
  text it asks for (a map = K47, the 3D globe diving to the place, or K19 for several places; a chart with its numbers = K48 (3D) or K13/K21/K33/K44; a figure = K41/K43; '3D' asks for K47/K48/K49).
  Numbers written in the note may be shown even if the narration does not say them. A note is never narrated.
- "assunto": the concrete thing the viewer should see during the block (a place, an object, an animal, an activity, a
  landscape, an era). Reuse an existing id whenever it is the same thing. New ids: short english snake_case.
- THINK OF THE WHOLE FILM FIRST, NOT SENTENCE BY SENTENCE: decide what this video's world is (its subject, place, era,
  people) and keep EVERY picture inside it. When the narration makes an ANALOGY or a comparison ("like a child on a
  swing", "the wind, an invisible force, like grass bending", "like an airplane wing"), do NOT film the analogy with
  unrelated footage (a playground, grass, a plane in a bridge documentary looks absurd): show it with a graphic or one of
  your own K90 components, or keep showing the story's own subject (the bridge swaying). Mark such a subject
  "analogia": true - it gets no footage search and never fills a scene block on its own.
Also return, for every NEW subject id, in "assuntos":
  {"<id>": {"desc": "<what it shows, 6-12 words>", "analogia": <true only for a comparison outside the story>,
  "epoca": "<the year or era it must LOOK like: '1912', 'medieval',
  'ww2', 'ancient Rome'; '' when it is today>", "atemporal": <true when it looks the same in any era (sea, iceberg, glacier,
  sky, forest, mountain, animal, the night); false when it must look like its time (ships, people, streets, clothes, cars,
  weapons, buildings, machines)>, "yt": "<an english YouTube search for real footage SHOWING
  THE ACTION the narration describes, cinematic b-roll words included (e.g. 'airplane takeoff runway cinematic 4k', 'car
  drifting slow motion', 'counting money close up', 'city skyline drone sunset'). For a PAST era that is not atemporal ask for
  ARCHIVE film or period reconstructions/animations ('Titanic 1912 archive footage', 'Titanic sinking CGI animation',
  'medieval village reenactment'), NEVER the modern version of the thing (a modern cruise ship is not the Titanic);
  '' when real footage is unlikely>", "foto": "<a Wikimedia Commons search for a real photo
  of it (place, artifact, historic photo, museum object); '' when there is none>", "codex": "<a prompt for a realistic
  documentary photograph of it: no text, no recognisable real people, no children, no swastikas or other hate symbols or insignia; for a PAST era say the era's look
  (e.g. '1912 black and white photograph', 'medieval oil painting', 'grainy 1940s photo') so it matches the archive>"}}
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


RITMO_PCT = {"simples": 25, "equilibrado": 45, "intenso": 60}   # Mac (13/nov): the style's "Ritmo da edição"


NOTAS = {}                       # block -> the channel owner's director notes ([...] in the script, never narrated)
NOTA_RX = re.compile(r"\[([^\[\]]{2,500})\]")


def tira_notas(texto):
    """Mac (14/nov): '[MAPA: Campo Grande no Centro-Oeste]' in the script is a note to the director, not narration.
    -> (narration without the notes, [(word index where the note sits, note), ...])."""
    notas, limpo, pos = [], [], 0
    for m in NOTA_RX.finditer(texto):
        antes = texto[pos:m.start()]
        limpo.append(antes)
        notas.append((len("".join(limpo).split()), m.group(1).strip()))
        pos = m.end()
    limpo.append(texto[pos:])
    t = "".join(limpo)
    t = "\n".join(re.sub(r"[ \t]{2,}", " ", ln).strip() for ln in t.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", t).strip(), notas


def notas_nos_blocos(notas, bl):
    """Each note goes to the block of the sentence right BEFORE it ("... Campo Grande. [MAPA: ...]"); a note at the very
    start of the script goes to the first block."""
    out, acum = {}, []
    k = 0
    for b in bl:
        acum.append(k)
        k += len(b.split())
    for w, n in notas:
        alvo = max(0, w - 1)
        i = max([j for j, a in enumerate(acum) if a <= alvo] or [0])
        out.setdefault(i, []).append(n)
    return out


DURACOES = []          # Mac (14/nov): each block's real length in the finished narration (DarkPlanner's word timings)


def _linha_bloco(i, t):
    nota = " | ".join(NOTAS.get(i) or [])
    d_val = DURACOES[i] if (i < len(DURACOES) and DURACOES[i]) else (len(t.split()) / PALAVRAS_POR_S)
    dur = f" ({d_val:.1f} s)" if d_val else ""
    return f"[{i}]{dur} {t}" + (f"\n     (DIRECTOR NOTE from the channel owner: {nota})" if nota else "")


REGRA_TEMA = """
THE VIDEO'S MAIN SUBJECT (it is what the viewer CLICKED for; the title may be missing, so find it): {TEMA}
- Mark with "tema": true every subject that shows this main subject itself (its landscape, coast, region, the places of the
  list), whatever the sentence says. At least 2 subjects are "tema" and they have precise "yt" searches for real wide footage.
- THE HOOK SELLS THE PROMISE: the FIRST picture of the video and most of the hook's pictures show the main subject. A detail of
  the opening anecdote (an object, a clock, a barometer, a pub, a document) may appear only as ONE short beat after a main-subject
  picture, never first, never as the block's only picture. Never open on a close-up of a small object: the viewer must
  recognise the video's subject in the first second.
"""


def tema_do_video():
    """The video's main subject: the file/project name (clean) - the title is often missing in a mass upload."""
    try:
        p = Path(os.environ.get("ESP_MOTORES_DIR") or ".").parent / "pedido.json"
        j = json.loads(p.read_text(encoding="utf-8"))
        n = str(j.get("titulo") or j.get("nome") or "")           # the real title wins over the file name
    except (OSError, ValueError):
        n = ""
    n = re.sub(r"^[\d\s._-]+", "", n)
    n = re.sub(r"[_\-]+", " ", n).strip()
    return n


# 18/nov: O IDIOMA DO VIDEO manda em TUDO o que aparece na tela. Os exemplos do catalogo (em portugues ou ingles) eram copiados
# pela IA ("Pouca agua doce" num video em ingles): agora todo pedido de plano diz o idioma e a conferencia barra texto de outro.
LANG = "en"
NOMES_LANG = {"en": "English", "pt": "Portuguese", "es": "Spanish", "fr": "French", "de": "German", "it": "Italian", "nl": "Dutch",
              "pl": "Polish", "cs": "Czech", "ru": "Russian", "uk": "Ukrainian", "tr": "Turkish", "ar": "Arabic", "hi": "Hindi",
              "ja": "Japanese", "ko": "Korean", "zh": "Chinese", "id": "Indonesian", "vi": "Vietnamese", "th": "Thai", "sv": "Swedish",
              "el": "Greek", "ro": "Romanian", "hu": "Hungarian", "fi": "Finnish", "da": "Danish", "no": "Norwegian"}
TAGS_SEM_IDIOMA = ("videos", "estoque", "visual", "efeitos")      # buscas e escolhas internas ficam em ingles


def lang_regra():
    nome = NOMES_LANG.get(LANG[:2], LANG)
    return (f"NARRATION LANGUAGE: {nome} ({LANG[:2]}). EVERY word that will appear ON SCREEN - titles, labels, captions, list items, "
            f"chapter cards, units, names of things, the \"titulo\"/\"sub\" of the episode and the text params of every piece and of your K90 "
            f"components (including their example params) - MUST be written in {nome}, the way that country's audience would read it. "
            f"The catalogue examples below may be in other languages (Portuguese, English, Spanish...): they only show the FORMAT, never copy "
            f"their language. Proper names stay as they are. Search queries and picture descriptions (yt, foto, codex, desc) stay in English."
            + ("" if LANG[:2] == "pt" else f" NEVER write Portuguese on screen: this narration is {nome}.") + "\n\n")


_ask_json_orig = llm.ask_json


def _ask_json_lang(prompt, *a, **kw):
    tag = str(kw.get("tag") or "")
    if tag.startswith("diretor_") and not any(x in tag for x in TAGS_SEM_IDIOMA):
        prompt = lang_regra() + prompt
    return _ask_json_orig(prompt, *a, **kw)


llm.ask_json = _ask_json_lang

PT_DISTINTAS = {"não", "uma", "são", "pelo", "pela", "dos", "das", "para", "com", "seu", "sua", "aos", "mais", "muito", "ainda", "essa", "esse",
                "isso", "você", "ninguém", "porque", "quando", "também", "até", "nos", "nas", "nesses", "nessa", "num", "numa", "pouca",
                "pouco", "sobre", "entre", "depois", "antes", "onde", "qual", "quais", "foi", "têm", "água", "doce", "vida", "chuva",
                "comparação", "século", "milhões", "habitantes", "comprou", "empurram", "ventos", "açude"}


def _textos_da_peca(v, out=None):
    out = [] if out is None else out
    if isinstance(v, str):
        out.append(v)
    elif isinstance(v, dict):
        for x in v.values():
            _textos_da_peca(x, out)
    elif isinstance(v, (list, tuple)):
        for x in v:
            _textos_da_peca(x, out)
    return out


def texto_de_outro_idioma(c, viz):
    """Portugues na tela de um video que NAO e em portugues (palavras que a narracao nao diz). -> as palavras, ou []."""
    if LANG[:2] in ("pt", "gl"):
        return []
    dito = {_norm(w) for w in re.findall(r"\w+", viz)}
    achadas = []
    for t in _textos_da_peca({k: v for k, v in c.items() if k not in ("img", "imgs", "bg", "foto", "comp", "veiculo")}):
        t = re.sub(r"<[^>]+>", " ", t)
        if t.startswith("@") or t.startswith("doc_"):
            continue
        for w in re.findall(r"\w+", t.lower()):
            if _norm(w) in dito or len(w) < 2:
                continue
            if w in PT_DISTINTAS or re.search(r"[ãõ]|ções$|ção$", w):
                achadas.append(w)
    return achadas if len(achadas) >= 2 or any(re.search(r"[ãõ]|ção$|ções$", w) for w in achadas) else []


PAI = {}                                                   # 17/nov: assuntos do video PAI (esta narracao e uma adaptacao dele)


def _pedido(chunk, assuntos, cat, primeiro):
    ja = "\n".join(f"- {k}: {v['desc']}" for k, v in assuntos.items()) or "(none yet)"
    if PAI:
        ja += ("\n\nPARENT VIDEO: this narration is an ADAPTATION (another language/audience) of an already-produced video with the same story. "
               "Its subjects below already have pictures made: whenever a subject is the same thing, reuse the EXACT id (and keep its desc); create new ids only for what is genuinely new.\n"
               + "\n".join(f"- {k}: {str(v)[:150]}" for k, v in list(PAI.items())[:80]))
    txt = "\n".join(_linha_bloco(i, t) for i, t in chunk)
    extra = HOOK_REGRA.replace("{TOTAL}", "?").replace("{TETO}", str(HOOK_MAX_PALAVRAS)) if primeiro else ""
    regras = REGRAS.replace("{RITMO}", str(RITMO_PCT.get(os.environ.get("DG_RITMO", ""), 45)))
    regras += REGRA_LUGAR
    regras += REGRA_TEMA.replace("{TEMA}", (f'"{tema_do_video()}" (from the video\'s file name; ' if tema_do_video() else '(') + 'if the narration states its own subject or promise - "today we are going through..." - follow the narration)')
    regras += PROM.para_o_plano(FICHA)
    return (regras + cat + extra + f"\nSubjects already created (reuse their ids):\n{ja}\n\nBlocks:\n{txt}\n\n"
            'Answer with ONE JSON object only: {"blocos": [...], "assuntos": {...}'
            + (', "hook_fim": <int>, "titulo": "...", "sub": "..."' if primeiro else "") + "}")


ASSUNTOS_REGRA = """You are the director of a documentary YouTube channel. Read the WHOLE narration below (numbered blocks) and list
the concrete things the viewer should SEE while it plays: places, objects, animals, activities, landscapes, eras (30-70
subjects; one subject per distinct thing; short english snake_case ids). For each:
  {"<id>": {"desc": "<what it shows, 6-12 words>", "analogia": <true only for a comparison outside the story>,
  "epoca": "<the year or era it must LOOK like: '1912', 'medieval',
  'ww2', 'ancient Rome'; '' when it is today>", "atemporal": <true when it looks the same in any era (sea, iceberg, glacier,
  sky, forest, mountain, animal, the night); false when it must look like its time (ships, people, streets, clothes, cars,
  weapons, buildings, machines)>, "yt": "<an english YouTube search for real footage SHOWING THE
  ACTION the narration describes, with cinematic b-roll words (e.g. 'airplane takeoff runway cinematic 4k', 'car drifting
  slow motion', 'counting money close up', 'city skyline drone sunset'); '' when real footage is unlikely>", "foto": "<a Wikimedia
  Commons search for a real photo of it (place, artifact, historic photo, museum object); '' when there is none>",
  "codex": "<a prompt for a realistic documentary photograph of it: no text, no recognisable real people, no children, no swastikas or other hate symbols or insignia; for a
  PAST era say the era's look ('1912 black and white photograph', 'medieval oil painting')>"}}
"""


TAMANHO_BLOCO = {"intenso": (7, 18), "equilibrado": (10, 26), "simples": (14, 38)}   # Mac (13/nov): words per block
# (a block is ONE picture or ONE graphic: 14-38 words = up to 14 s, too long for a graphic, so the engine turned the
#  ranking cards of the "3 cidades" test into footage; Intenso = 3-6 s blocks, a graphic and then the footage)


def tamanho_bloco(work):
    """(minimo, maximo) of this video, kept in blocos_tam.json: a resumed video keeps the blocks its plan was made on."""
    f = work / "blocos_tam.json"
    try:
        return tuple(json.loads(f.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        pass
    t = TAMANHO_BLOCO["simples"] if (work / "plano_ia.json").exists() else \
        TAMANHO_BLOCO.get(os.environ.get("DG_RITMO", ""), TAMANHO_BLOCO["equilibrado"])
    try:
        f.write_text(json.dumps(list(t)), encoding="utf-8")
    except OSError:
        pass
    return t


KIT_REGRA = """You are the ART DIRECTOR and senior motion designer of a premium faceless YouTube documentary channel.
Before the edit starts you design THIS video's visual identity and build its OWN animated scene components, the way the
best motion-design documentaries do (think of a Pepsi story told in Pepsi blue/red/white, the bottle silhouette as a
recurring motif, two glasses where one fills with blue for "you only had to choose", bottle caps raining with "349" for
"the cursed number", a document stamped "SEM PROPOSTA", an eye that blinks for "the other one blinked", a chapter card
with the brand's wave, a huge serif number with a small label, a word slammed huge in red, a country lighting up on a dark
world map). Nothing generic: every component exists because THIS story needs it.

Read the narration and return ONE JSON object:
{"identidade": {"bg": "#hex", "acc": "#hex", "acc2": "#hex", "txt": "#hex", "papel": "#hex",
                "motivo": "<the recurring visual motif, 1 sentence>"},
 "componentes": {"<snake_case_name>": {"desc": "<WHEN to use it: which kind of sentence or moment, 1 line>",
                  "params": {"<param>": "texto" | "numero" | "img" | "lista"},
                  "exemplo": {<example params, in the narration's language>},
                  "html": "<markup>", "css": "<rules>", "js": "<frame function body>"}}}

Build 8 to 12 components that cover this narration: 3-5 METAPHOR components invented for its key ideas (objects, symbols,
actions of THIS story, drawn with CSS shapes/SVG - no photos needed), a chapter/turning-point card in the identity, a big
number/date card (number counts up), a slammed key-word card, a quote/statement card with one highlighted word, a
document/archive card (a photo param with a small source caption, a stamp landing), a place card (a map-like or
place-name treatment). Palette from the subject (a brand's colours, an era's tones, a country's flag), contrast high.

TECH CONTRACT (follow exactly - the engine renders 1920x1080 frame by frame):
- html goes inside <div id='x' style='position:absolute;inset:0'>; position things absolutely in a 1920x1080 frame.
  Use {{param}} placeholders (text is escaped; an img param becomes a picture URL for src or url()).
- css: prefix EVERY class and id with "x-". Colours ONLY via var(--bg), var(--acc), var(--acc2), var(--txt), var(--papel).
  Fonts: Sans (heavy geometric sans), Cond (condensed bold), Ser (elegant serif), Hand (handwriting), Mono (typewriter).
- js = the BODY of function(t, D, R, P, U), called for EVERY frame: t = seconds since the scene began, D = its length,
  R = the root element (query inside it), P = the params (numero = number, lista = array of strings). Compute every style
  from t (deterministic): NO timers, NO requestAnimationFrame, NO Date, NO Math.random (use U.rand(seed)), NO network.
  Helpers: U.ease(x) smooth 0-1, U.prog(t0, dur) eased progress from second t0, U.clamp(x,a,b), U.lerp(a,b,x),
  U.rand(seed), U.num(n, dec) = number written the narration's way, U.diz("word") = the second this word is SPOKEN in
  the scene (or null) - land the key motion on it (e.g. the stamp hits on U.diz(P.palavra)||1.2).
- Motion: enter in the first 0.5-0.8 s (slide, scale-pop, wipe, typewriter, draw-on), then keep a slow living motion
  (drift, gentle scale, glow pulse) so it never freezes; all main motion done by D-0.3.
- Text must FIT: scale font-size from the text length (long text smaller), max 2 lines for big words.
- A YEAR or a date lands as it is (a slam, a type-on) - it never counts up from 0; quantities may count up.
- Max 4500 characters per component (html+css+js together). No <script>, no external URLs, no eval/Function/fetch.
- Text on screen is in the NARRATION's language and comes from params (the same component serves many sentences).

Narration:
"""


def arte_ligada():
    return os.environ.get("DG_ARTE") in ("1", "leve")


def _kit_leve(txt):
    """Mac 14/nov - 'Leve' (economic) art director: 5 simpler components, shorter code - about half the tokens."""
    if os.environ.get("DG_ARTE") != "leve":
        return txt
    return (txt.replace("Build 8 to 12 components", "Build EXACTLY 5 components (economic mode)")
               .replace("8-12 animated components", "5 animated components")
               .replace("8-12 animated", "5 animated")
               .replace("Max 4500 characters per component", "Max 2000 characters per component (keep it SIMPLE: few "
                        "elements, CSS shapes, one clear motion)")
               .replace("3-5 METAPHOR components", "2 METAPHOR components"))


def kit_visual(bl, work):
    """Mac (14/nov): ONE call - Claude designs this video's identity and its own animated components (doc_pecas8, K90).
    They join the presets in the director's catalogue. Cached in diretor/kit.json; None when it did not come."""
    import doc_pecas8 as P8
    f = work / "kit.json"
    if not f.exists() and (work / "kit_bruto.json").exists():       # a kept answer is checked again, never asked again
        k, _ = P8.limpa_kit(json.loads((work / "kit_bruto.json").read_text(encoding="utf-8")))
        f.write_text(json.dumps(k, ensure_ascii=False, indent=1), encoding="utf-8")
    if f.exists():
        k = json.loads(f.read_text(encoding="utf-8"))
    else:
        t0 = time.time()
        obj, nota = llm.ask_json(_kit_leve(KIT_REGRA) + "\n".join(bl), effort="high", timeout=1200, tag="diretor_arte", tipo=dict,
                                 exige=lambda o: isinstance(o.get("componentes"), dict) and len(o["componentes"]) >= 3,
                                 so=fila_diretor())
        if not obj:
            LOG(f"  diretor de arte: o kit não veio ({nota}) — segue só com os presets")
            return None
        (work / "kit_bruto.json").write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")   # never asked twice
        k, probs = P8.limpa_kit(obj)
        for n, m in probs.items():
            LOG(f"  diretor de arte: componente {n} recusado ({m})")
        LOG(f"  diretor de arte: {len(k['componentes'])} componentes sob medida em {time.time() - t0:.0f} s · motivo: "
            f"{k['identidade'].get('motivo', '')[:90]}")
        f.write_text(json.dumps(k, ensure_ascii=False, indent=1), encoding="utf-8")
    if not k.get("componentes"):
        return None
    os.environ["DG_KIT"] = str(f)
    if "K90" not in AUTO:
        AUTO.append("K90")
    DICAS["K90"] = P8.dica(k)
    ANIMADAS.add("K90")
    PRIORIDADE["K90"] = 5
    return k


def fila_diretor():
    """DG_DIRETOR=claude: AGY Ultra goes FIRST; without AGY (no quota) the Codex (ChatGPT Go) takes over; the Claude CLI
    only when both fail (4/dez: spares the student's Claude 5 h window). DG_FILA_DIRETOR changes the order."""
    if (os.environ.get("DG_DIRETOR") or "").lower() in ("claude", "agy"):
        f = tuple(x.strip() for x in (os.environ.get("DG_FILA_DIRETOR") or "").split(",") if x.strip())
        f = f or ("claude", "gemini")   # 15/dez (pedido do aluno): plano no Claude; DeepSeek e Codex fora dos videos
        return tuple(x for x in f if x != "agy" or os.environ.get("DG_USA_AGY") == "1")   # 10/dez: sem AGY
    return None


PLANO_UNICO_MAX = 420          # blocks per call (~30 min of Intenso); a longer video goes in 2-3 calls of this size

COMPACTO = """
OUTPUT SIZE: keep the JSON compact. For a k = "cena" block send only {"i", "k", "assunto"} plus "key" when there is one;
send "p", "c" and "cap" only for k = "p"; "ver" when a cena block names 2+ things and ALWAYS on hook cena blocks.
No comments, no indentation."""


KIT_JUNTO = """

YOUR OWN MOTION DESIGN (K90) - in this SAME answer you are also the ART DIRECTOR. Before planning, design this video's
identity and 8-12 animated components of its own, then use them in the plan as K90 {"comp": "<your component>", <params>}
for the metaphors, the strongest moments, chapter turns, key numbers, people and places - generously (~half of the
pieces), beside the presets. """ + KIT_REGRA.split("Read the narration and return ONE JSON object:", 1)[0].split(
    "documentaries do", 1)[-1] + """
The rules for the components:
""" + KIT_REGRA.split("Read the narration and return ONE JSON object:", 1)[1].rsplit("Narration:", 1)[0].replace(
    "{\"identidade\"", "add to your answer {\"identidade\"", 1) + """
Block lengths in seconds are given as "(4.2 s)": they are the REAL narration timing - size each piece and each
component's motion to its block (a 3 s block gets one fast idea; a 9 s block can build).
"""


def _registra_kit(k, work):
    """The kit is in: saved, its components join the catalogue (K90) and the engine finds it (DG_KIT)."""
    import doc_pecas8 as P8
    f = work / "kit.json"
    f.write_text(json.dumps(k, ensure_ascii=False, indent=1), encoding="utf-8")
    os.environ["DG_KIT"] = str(f)
    if "K90" not in AUTO:
        AUTO.append("K90")
    DICAS["K90"] = P8.dica(k)
    ANIMADAS.add("K90")
    PRIORIDADE["K90"] = 5


def _plano_chamada(parte, plano, cat, primeiro, junto, k, so):
    return llm.ask_json(_pedido(parte, plano["assuntos"], cat, primeiro) + (_kit_leve(KIT_JUNTO) if junto else "") + COMPACTO
                        + ('\nThe JSON object also has "identidade" and "componentes" (your K90 kit).' if junto else ""),
                        effort=os.environ.get("DG_PLANO_ESFORCO") or "medium", timeout=1800, tag=f"diretor_plano_unico_{k}", tipo=dict, so=so,
                        exige=lambda o: isinstance(o.get("blocos"), list) and isinstance(o.get("assuntos"), dict))


def plano_unico(bl, cat, so):
    """Mac (13/nov): Claude as the director - subjects, hook, title and EVERY block in one call (two or three only for a
    very long video). The catalogue and the rules go once instead of once per 22 blocks. None = it did not come."""
    t0 = time.time()
    plano = {"blocos": {}, "assuntos": {}, "hook_fim": None, "titulo": "", "sub": ""}
    tudo = list(enumerate(bl))
    for k in range(0, len(tudo), PLANO_UNICO_MAX):
        parte = tudo[k:k + PLANO_UNICO_MAX]
        primeiro = k == 0
        junto = primeiro and arte_ligada() and not os.environ.get("DG_KIT")
        import threading
        fim_ = threading.Event()
        quem_dir = "o Codex" if not llm.porque_fora("codex", "texto") else "o Claude"
        LOG(f"  {quem_dir} está planejando {len(parte)} blocos" + (" + criando as cenas sob medida" if junto else "")
            + " numa chamada só (costuma levar 2 a 6 min)")

        def pulso_(t_ini=time.time()):                    # Mac (14/nov): proof of life on the screen while AGY/Claude writes
            while not fim_.wait(30):
                atual = "o Codex" if not llm.porque_fora("codex", "texto") else "o Claude"
                LOG(f"  … {atual} segue planejando ({time.time() - t_ini:.0f} s)")
        threading.Thread(target=pulso_, daemon=True).start()
        try:
            o, nota = _plano_chamada(parte, plano, cat, primeiro, junto, k, so)
        finally:
            fim_.set()
        try:
            import claude_esp
            u = claude_esp.ULTIMO_USO
            if u and o:
                LOG(f"  Claude gastou: {u['entrada'] + u['cache_lido'] + u['cache_criado']:,} tokens lidos "
                    f"({u['cache_lido']:,} do cache) e {u['saida']:,} escritos".replace(",", "."))
        except Exception:                                  # noqa: BLE001
            pass
        if o and junto:                                    # Mac (14/nov): the kit came in the same answer
            import doc_pecas8 as P8
            work = Path(os.environ.get("ESP_MOTORES_DIR") or ".")
            (work / "kit_bruto.json").write_text(json.dumps({x: o.get(x) for x in ("identidade", "componentes")},
                                                            ensure_ascii=False), encoding="utf-8")
            kit, probs = P8.limpa_kit(o)
            for n, m in probs.items():
                LOG(f"  diretor de arte: componente {n} recusado ({m})")
            if kit.get("componentes"):
                _registra_kit(kit, work)
                LOG(f"  diretor de arte (na mesma chamada): {len(kit['componentes'])} componentes · motivo: "
                    f"{kit['identidade'].get('motivo', '')[:90]}")
        if not o:
            LOG(f"  plano único {k}: sem resposta ({nota})")
            return None
        for b in o["blocos"]:
            if isinstance(b, dict) and isinstance(b.get("i"), int):
                plano["blocos"][str(b["i"])] = b
        for a, v in o["assuntos"].items():
            if isinstance(v, dict) and a not in plano["assuntos"]:
                plano["assuntos"][a] = {**{x: str(v.get(x) or "") for x in ("desc", "yt", "foto", "codex", "epoca")},
                                        "atemporal": bool(v.get("atemporal")), "analogia": bool(v.get("analogia")),
                                        "lugar": bool(v.get("lugar")), "tema": bool(v.get("tema"))}
        if primeiro:
            plano.update(hook_fim=o.get("hook_fim"), titulo=o.get("titulo") or "", sub=o.get("sub") or "")
    if len(plano["assuntos"]) < 5 or len(plano["blocos"]) < len(bl) * .8:
        LOG(f"  plano único incompleto ({len(plano['blocos'])}/{len(bl)} blocos, {len(plano['assuntos'])} assuntos)")
        return None
    LOG(f"  plano único: {len(plano['blocos'])} blocos, {len(plano['assuntos'])} assuntos, hook até o bloco "
        f"{plano['hook_fim']} em {-(-len(bl) // PLANO_UNICO_MAX)} chamada(s) ({time.time() - t0:.0f}s)")
    return plano


CORRIGE_REGRA = """You are the director of a YouTube channel. A checker REJECTED some on-screen graphics you planned, for the
reason given on each. Fix every one: return the same block with a corrected "c" (or another piece that fits better), or
{"i": n, "k": "cena", "assunto": "<same>"} when no graphic fits. Rules: text and numbers EXACTLY as the narration says them
in THAT block (a number it does not say makes the graphic fail again); keep the piece's field names from its example.
Answer ONE JSON object only: {"blocos": [...]}.
"""


def corrige_pecas(plano, bl, avisos, work, so):
    """Call 2 (only when needed): the graphics the local checker turned into footage go back to the director, all in one
    small call, with the reason. Saved in the plan ("corrigido"): a resumed video does not ask again."""
    if plano.get("corrigido") or not so:
        return False
    alvo = {}
    for a in avisos:
        m = re.match(r"^(\d+): (?:(K\d+) -> cena \((.*)\)|peça (\S+) fora da lista)$", a)
        if m:
            alvo[int(m.group(1))] = m.group(3) or "piece not in the list"
    plano["corrigido"] = True
    if not alvo:
        return False
    import doc_pecas as DP
    cods = {str((plano["blocos"].get(str(i)) or {}).get("p")) for i in alvo}
    ex = _exemplos()
    cat = "\n".join(f"- {c} ({DP.PIECES[c][0]}): {DICAS[c]}. Example c = {json.dumps(ex[c], ensure_ascii=False)}"
                    for c in sorted(cods) if c in AUTO)
    itens = "\n\n".join(f"[{i}] narration of this block: {bl[i]}\n(around it: {' '.join(bl[max(0, i - 1):i])} ... "
                         f"{' '.join(bl[i + 1:i + 2])})\nplanned: {json.dumps(plano['blocos'].get(str(i)), ensure_ascii=False)}"
                         f"\nREJECTED because: {r}" for i, r in sorted(alvo.items()))
    o, nota = llm.ask_json(CORRIGE_REGRA + "\nPieces involved:\n" + cat + "\n\nBlocks:\n" + itens, effort="medium",
                           timeout=600, tag="diretor_corrige", tipo=dict, so=so,
                           exige=lambda o: isinstance(o.get("blocos"), list))
    n = 0
    for b in (o or {}).get("blocos") or []:
        if isinstance(b, dict) and b.get("i") in alvo:
            plano["blocos"][str(b["i"])] = b
            n += 1
    (work / "plano_ia.json").write_text(json.dumps(plano, ensure_ascii=False, indent=1), encoding="utf-8")
    LOG(f"  conferência pelo diretor: {len(alvo)} gráfico(s) reprovado(s), {n} refeito(s)" + ("" if o else f" ({nota})"))
    return n > 0


def _limpa_assunto(v):
    return {**{x: str(v.get(x) or "") for x in ("desc", "yt", "foto", "codex", "epoca")},
            "atemporal": bool(v.get("atemporal")), "analogia": bool(v.get("analogia")),
            "lugar": bool(v.get("lugar")), "tema": bool(v.get("tema"))}


def planejar_subagentes(bl, work, so, chunk_n=65, paralelo=6):
    """Mac (17/nov): Equipe de Subagentes em Paralelo + Pré-busca antecipada do YouTube.
    Fase 1 (~45s, 2 subagentes juntos): Diretor Geral extrai a espinha (assuntos completos + hook + título) ENQUANTO o
    Diretor de Arte K90 cria os componentes animados sob medida.
    Fase 2 (~65s, 6 subagentes juntos + pré-busca YouTube): cada subagente planeja ~65 blocos em paralelo (salvos em
    parte_<s>.json) enquanto os vídeos do YouTube já são pesquisados em segundo plano."""
    import threading
    t0 = time.time()
    esp_f = work / "espinha_ia.json"

    def subagente_espinha():
        if esp_f.exists():
            try:
                d = json.loads(esp_f.read_text(encoding="utf-8"))
                if isinstance(d.get("assuntos"), dict) and len(d["assuntos"]) >= 5:
                    return d
            except Exception:                                  # noqa: BLE001
                pass
        pai_txt = ""
        if PAI:
            pai_txt = ("\n\nPARENT VIDEO: this narration is an ADAPTATION of an already-produced video with the same story. "
                       "Reuse the EXACT subject id whenever it is the same thing:\n"
                       + "\n".join(f"- {k}: {str(v)[:150]}" for k, v in list(PAI.items())[:80]))
        regras_esp = (ASSUNTOS_REGRA
                      + '\nAlso include on each subject: "lugar": <true when a specific named real place>, "tema": <true when showing the main subject>.\n'
                      + REGRA_LUGAR
                      + REGRA_TEMA.replace("{TEMA}", (f'"{tema_do_video()}" (from the video\'s file name; ' if tema_do_video() else "(")
                                           + 'if the narration states its own subject or promise, follow the narration)')
                      + PROM.para_o_plano(FICHA)
                      + hook_regra(bl).replace('That block must have k = "cena" (the episode\'s title card lands on it). ', "")
                      + pai_txt)
        tudo = "\n".join(f"[{i}] {t}" for i, t in enumerate(bl))
        obj, nota = llm.ask_json(regras_esp + "\nNarration:\n" + tudo +
                                 '\n\nAnswer with ONE JSON object only: {"assuntos": {...}, "hook_fim": <int>, "titulo": "...", "sub": "..."}',
                                 effort="medium", timeout=600, tag="diretor_espinha", tipo=dict,
                                 exige=lambda o: isinstance(o.get("assuntos"), dict) and len(o["assuntos"]) >= 5, so=so)
        if not obj:
            raise RuntimeError(nota or "espinha sem resposta")
        esp = {"assuntos": {k: _limpa_assunto(v) for k, v in obj["assuntos"].items() if isinstance(v, dict)},
               "hook_fim": obj.get("hook_fim"), "titulo": obj.get("titulo") or "", "sub": obj.get("sub") or ""}
        esp_f.write_text(json.dumps(esp, ensure_ascii=False, indent=1), encoding="utf-8")
        return esp

    def subagente_arte():
        if not arte_ligada():
            return None
        try:
            return kit_visual(bl, work)
        except Exception as e:                                 # noqa: BLE001
            LOG(f"  subagente de arte K90: {type(e).__name__} — segue com os gráficos prontos")
            return None

    LOG(f"  subagentes Fase 1: Diretor Geral ({len(bl)} blocos)" + (" + Diretor de Arte K90" if arte_ligada() else "") + " rodando em paralelo…")
    fim_f1 = threading.Event()

    def pulso_f1(t_ini=time.time()):
        while not fim_f1.wait(25):
            LOG(f"  … subagentes Fase 1 trabalhando ({time.time() - t_ini:.0f} s)")
    threading.Thread(target=pulso_f1, daemon=True).start()
    try:
        with ThreadPoolExecutor(2) as ex1:
            f_esp = ex1.submit(subagente_espinha)
            f_art = ex1.submit(subagente_arte)
            f_art.result()
            esp = f_esp.result()
    except Exception as e:                                     # noqa: BLE001
        LOG(f"  subagentes Fase 1 falharam ({e}): tentando caminho de reserva")
        return None
    finally:
        fim_f1.set()
    LOG(f"  subagentes Fase 1 prontos em {time.time() - t0:.0f} s · {len(esp['assuntos'])} assuntos, hook até o bloco {esp['hook_fim']}")

    # Pré-busca do YouTube já começa AGORA em segundo plano enquanto os subagentes editam os blocos!
    fb_yt = work / "busca_yt_bruta.json"

    def pre_busca_yt():
        if fb_yt.exists():
            return
        try:
            import yt_busca as YH
            alvos = [a for a, s in esp["assuntos"].items() if s.get("yt") and not s.get("analogia")][:42]
            if not alvos:
                return
            with ThreadPoolExecutor(T_BUSCA) as ex_yt:
                res_yt = dict(ex_yt.map(lambda a: (a, YH.search(esp["assuntos"][a]["yt"], n=8)), alvos))
            if not fb_yt.exists():
                fb_yt.write_text(json.dumps(res_yt, ensure_ascii=False, indent=1), encoding="utf-8")
                LOG(f"  pré-busca YouTube concluída durante o plano ({len(res_yt)} assuntos adiantados)")
        except Exception:                                      # noqa: BLE001
            pass
    th_yt = threading.Thread(target=pre_busca_yt, daemon=True)
    th_yt.start()

    cat, _ = catalogo()                                        # já inclui K90 se o subagente de arte criou o kit
    plano = {"blocos": {}, "assuntos": dict(esp["assuntos"]), "hook_fim": esp["hook_fim"],
             "titulo": esp["titulo"], "sub": esp["sub"]}
    fatias = list(range(0, len(bl), chunk_n))
    h_est = esp["hook_fim"] if isinstance(esp["hook_fim"], int) and esp["hook_fim"] > 0 else min(18, len(bl) // 5)
    LOG(f"  subagentes Fase 2: {len(fatias)} editores planejando ~{chunk_n} blocos cada ao mesmo tempo (+ pré-busca YouTube)…")
    t_f2 = time.time()
    fim_f2 = threading.Event()
    prontos = [0]

    def pulso_f2():
        while not fim_f2.wait(25):
            LOG(f"  … subagentes editores trabalhando ({prontos[0]}/{len(fatias)} partes prontas · {time.time() - t_f2:.0f} s)")
    threading.Thread(target=pulso_f2, daemon=True).start()

    def editor_fatia(s):
        pf = work / f"parte_{s}.json"
        chunk = list(enumerate(bl))[s:s + chunk_n]
        if pf.exists():
            try:
                salvo = json.loads(pf.read_text(encoding="utf-8"))
                if isinstance(salvo.get("blocos"), list) and len(salvo["blocos"]) >= max(1, int(len(chunk) * .7)):
                    prontos[0] += 1
                    return s, chunk, salvo
            except Exception:                                  # noqa: BLE001
                pass
        t1 = time.time()
        ped = _pedido(chunk, plano["assuntos"], cat, False) + COMPACTO
        if s < h_est:
            ped += (f"\nIMPORTANT FOR THIS OPENING PART: blocks 0 to {h_est - 1} are the video's HOOK (opening teaser). "
                    f"EVERY cena block with i < {h_est} MUST include \"ver\" beats for the concrete things spoken, "
                    f"and block {h_est} (if in this range) should have k = \"cena\" for the title card.")
        o, n = llm.ask_json(ped, effort=os.environ.get("DG_PLANO_ESFORCO") or "medium", timeout=600,
                            tag=f"diretor_plano_{s}", tipo=dict,
                            exige=lambda o: isinstance(o.get("blocos"), list) and len(o["blocos"]) >= max(1, int(len(chunk) * .7)),
                            so=so)
        if o:
            try:
                pf.write_text(json.dumps(o, ensure_ascii=False), encoding="utf-8")
            except OSError:
                pass
        prontos[0] += 1
        LOG(f"  subagente blocos {s}-{s + len(chunk) - 1}: {len(o['blocos']) if o else 0}/{len(chunk)} blocos ({time.time() - t1:.0f}s){'' if o else ' — ' + n}")
        return s, chunk, o

    try:
        with ThreadPoolExecutor(min(paralelo, len(fatias))) as ex2:
            res = list(ex2.map(editor_fatia, fatias))
    finally:
        fim_f2.set()

    for s, chunk, o in res:
        if not o:
            continue
        for b in o["blocos"]:
            if isinstance(b, dict) and isinstance(b.get("i"), int) and s <= b["i"] < s + len(chunk):
                plano["blocos"][str(b["i"])] = b
        for k, v in (o.get("assuntos") or {}).items():
            if isinstance(v, dict) and k not in plano["assuntos"]:
                plano["assuntos"][k] = _limpa_assunto(v)

    th_yt.join(timeout=8)                                      # se a pré-busca do YouTube estiver quase acabando, aproveita
    if len(plano["blocos"]) < len(bl) * .8:
        LOG(f"  subagentes entregaram {len(plano['blocos'])}/{len(bl)} blocos (incompleto)")
        return None
    LOG(f"  plano por subagentes pronto: {len(plano['blocos'])}/{len(bl)} blocos e {len(plano['assuntos'])} assuntos em {time.time() - t0:.0f} s")
    return plano


def planejar(bl, work, chunk_n=22, paralelo=8):
    """1 call reads the whole narration (the subjects, the hook, the title); then the blocks are planned in chunks, several
    at a time, all using that one subject list (so the same thing keeps the same pictures across the film)."""
    f = work / "plano_ia.json"
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    so = fila_diretor()
    if so and len(bl) > 75 and os.environ.get("DG_SUBAGENTES", "1") != "0":
        plano = planejar_subagentes(bl, work, so)
        if plano:
            f.write_text(json.dumps(plano, ensure_ascii=False, indent=1), encoding="utf-8")
            return plano
    cat, _ = catalogo()
    if so:                                          # Vídeo curto (<=75 blocos) ou fallback: plano único em 1 chamada
        plano = plano_unico(bl, cat, so)
        if plano:
            f.write_text(json.dumps(plano, ensure_ascii=False, indent=1), encoding="utf-8")
            return plano
        LOG("  plano em 1 chamada não saiu: segue pelo caminho normal (assuntos + partes)")
    t0 = time.time()
    tudo = "\n".join(f"[{i}] {t}" for i, t in enumerate(bl))
    obj, nota = llm.ask_json(ASSUNTOS_REGRA + hook_regra(bl).replace('That block must have k = "cena" (the episode\'s title card '
                                                                 'lands on it). ', "") + "\nNarration:\n" + tudo +
                             '\n\nAnswer with ONE JSON object only: {"assuntos": {...}, "hook_fim": <int>, "titulo": "...", '
                             '"sub": "..."}', effort="high", timeout=900, tag="diretor_assuntos", tipo=dict,
                             exige=lambda o: isinstance(o.get("assuntos"), dict) and len(o["assuntos"]) >= 5, so=so)
    if not obj:
        raise SystemExit(f"o plano não saiu: {nota}")
    plano = {"blocos": {}, "assuntos": {k: _limpa_assunto(v)
                                        for k, v in obj["assuntos"].items() if isinstance(v, dict)},
             "hook_fim": obj.get("hook_fim"), "titulo": obj.get("titulo") or "", "sub": obj.get("sub") or ""}
    LOG(f"  assuntos: {len(plano['assuntos'])}, hook até o bloco {plano['hook_fim']} ({time.time() - t0:.0f}s)")

    def um(s):
        chunk = list(enumerate(bl))[s:s + chunk_n]
        t1 = time.time()
        o, n = llm.ask_json(_pedido(chunk, plano["assuntos"], cat, False), effort="high", timeout=900,
                            tag=f"diretor_plano_{s}", tipo=dict, exige=lambda o: isinstance(o.get("blocos"), list), so=so)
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
                plano["assuntos"][k] = _limpa_assunto(v)
    f.write_text(json.dumps(plano, ensure_ascii=False, indent=1), encoding="utf-8")
    return plano


# ── the plan, checked: real pieces, real fields, facts that were spoken ──────────────────────────────
PALAVRA_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
               "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "fifty": 50, "hundred": 100, "thousand": 1000,
               "half": 50, "dozen": 12, "dozens": 12}


MULT = {"mil": 1e3, "thousand": 1e3, "milhão": 1e6, "milhões": 1e6, "million": 1e6, "mi": 1e6, "bilhão": 1e9,
        "bilhões": 1e9, "billion": 1e9, "bi": 1e9}


def _nums_texto(texto):
    """Mac (13/nov): numbers written the Portuguese way too - 142.291 and 2.410.505 (thousands), 2,4 (decimal), 69 mil,
    1,5 milhão - as floats; with a multiplier both the bare and the multiplied value."""
    out = set()
    for m in re.finditer(r"(\d{1,3}(?:[.,\u202f ]\d{3})+|\d+(?:[.,]\d+)?)\s*(mil|milhões|milhão|million|thousand|mi|bilhões|"
                         r"bilhão|billion|bi)?\b", str(texto).lower()):
        n = m.group(1)
        if re.fullmatch(r"\d{1,3}(?:[.,\u202f ]\d{3})+", n):
            v = float(re.sub(r"\D", "", n))
        else:
            v = float(n.replace(",", "."))
        out.add(v)
        if m.group(2):
            out.add(v * MULT[m.group(2)])
    return out


def _numeros(texto):
    """Every number the narration says, as floats (11,000 -> 11000; 2.3 million -> 2.3 and 2300000; spelled small ones)."""
    out = set(_nums_texto(texto))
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
    # Mac (13/nov): the figures written as text in the new graphics (K41/K43 "value", K44 "barras") are checked too:
    # the largest reading of each must be something the narration says
    textos = [c.get("value"), c.get("data"), c.get("linha"), c.get("ambar")] + [r[1] for r in (c.get("barras") or []) if isinstance(r, (list, tuple)) and len(r) > 1]
    if c.get("comp"):                                  # Mac (14/nov): K90 - every number in the art director's params
        for k, v in c.items():
            if k == "comp":
                continue
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                if v > 31:
                    vals.append(float(v))
            else:
                textos += v if isinstance(v, list) else [v]
    for t in textos:
        ns = _nums_texto(t or "")
        if ns and max(ns) > 31:
            vals.append(max(ns))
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


def _norm(w):
    import unicodedata
    w = unicodedata.normalize("NFKD", str(w or "").lower())
    return re.sub(r"[^a-z0-9]", "", "".join(ch for ch in w if not unicodedata.combining(ch)))


def _no_texto(diz, t):
    alvo = _norm(diz)
    return bool(alvo) and any(_norm(w) == alvo for w in str(t).split())


def _tema_no_hook(plano, out, bl, h, avisos):
    """Mac (16/nov): the hook must show what the viewer clicked for. The first picture is the main subject (a "tema" subject,
    or, when the director marked none, the subject whose id has words of the video's name); a loose object (not the theme,
    not a named place) is at most one beat per block and never the first."""
    A = plano["assuntos"]
    tema = [a for a, v in A.items() if v.get("tema") and not v.get("analogia")]
    if not tema:
        pal = {w for w in re.findall(r"[a-z]{4,}", tema_do_video().lower())}
        tema = [a for a, v in A.items() if pal and not v.get("analogia") and pal & set(re.findall(r"[a-z]{4,}", a.lower()))]
    if not tema:
        return
    tema.sort(key=lambda a: (not A[a].get("yt"), A[a].get("lugar", False)))   # one with a footage search, then the widest
    solto = lambda a: a not in tema and not A.get(a, {}).get("lugar")        # noqa: E731
    for i in range(min(h, len(out))):
        b = out[i]
        if b["k"] != "cena":
            continue
        ver = list(b.get("ver") or [])
        if ver:
            if i == 0 and ver[0]["assunto"] not in tema:
                pal0 = re.findall(r"[\w']+", bl[0])
                if pal0:
                    ver = [{"diz": pal0[0], "assunto": tema[0]}] + [v for v in ver if _norm(v["diz"]) != _norm(pal0[0])]
                    avisos.append(f"0: o hook abre no tema do vídeo ('{tema[0]}'), não em '{b['ver'][0]['assunto']}'")
            livres, soltos = [], 0
            for k, v in enumerate(ver):
                if solto(v["assunto"]):
                    soltos += 1
                    if soltos > 1 or k == 0:
                        continue
                livres.append(v)
            if len(livres) >= 2:
                b["ver"] = livres[:5]
            else:
                b.pop("ver", None)
                b["assunto"] = livres[0]["assunto"] if livres else tema[0]
        elif i == 0 and b["assunto"] not in tema:
            avisos.append(f"0: o hook abre no tema do vídeo ('{tema[0]}'), não em '{b['assunto']}'")
            b["assunto"] = tema[0]
        elif solto(b["assunto"]) and i < 2:
            b["assunto"] = tema[0]


# 15/dez (regra do aluno): titulo com uma personalidade = ela presente do comeco ao fim, sem IA na conferencia.
PERSONA_TEMAS = ((r"famil|wife|children|\bson\b|daughter|father", r"famil"), (r"hall of fame|legacy|career|induct", r"hall|fame"),
                 (r"contract|sign|salary|paid|\bpay|check|money|deferred|\breds\b", r"sign|contract|press"),
                 (r"house|home|mansion|estate|lake|room|garage|pool", r"home|house"))
JOGO_RX = re.compile(r"(^|_)(game|player|players|match|batting|pitch|pitcher)(_|$)")


def presenca_da_pessoa(plano, bl):
    """Abre com a pessoa, ela volta a cada ~5 blocos (~25 s; ~1/3 das cenas) e nenhum jogo generico (outro atleta no lugar dela)."""
    if not FICHA or not PROM.protagonista(FICHA):
        return
    ass = plano.get("assuntos") or {}
    dela = [a for a, v in ass.items() if PROM.mostra_pessoa(a, v, FICHA)]
    blocos = plano.get("blocos") or {}
    if not dela or not blocos:
        return
    uso = {a: 0 for a in dela}

    def escolhe(i):
        texto = str(bl[i]) if i is not None and 0 <= i < len(bl) else ""
        cands = dela
        for no_texto, no_id in PERSONA_TEMAS:
            if re.search(no_texto, texto, re.I):
                cands = [a for a in dela if re.search(no_id, a)] or dela
                break
        a = min(cands, key=lambda x: uso[x])
        uso[a] += 1
        return a

    def tem(b):
        return any(x in dela for x in [b.get("assunto")] + [v.get("assunto") for v in b.get("ver") or []])
    jogo = {a for a in ass if a not in dela and JOGO_RX.search(a)}       # jogo generico = outro atleta
    for b in blocos.values():
        for d in [b] + list(b.get("ver") or []):
            if d.get("assunto") in jogo:
                d["assunto"] = escolhe(None)
        c = b.get("c") or {}
        for k, v in list(c.items()):
            if isinstance(v, str) and v.startswith("@") and v[1:] in jogo:
                c[k] = "@" + escolhe(None)
    ordem = sorted(blocos, key=int)
    hook = int(plano.get("hook_fim") or 0)
    primeiro = blocos[ordem[0]]
    if not tem(primeiro):                                               # os primeiros segundos sao dela
        blocos[ordem[0]] = {"i": primeiro.get("i", 0), "k": "cena", "fx": "punch",
                             "assunto": next((a for a in dela if "play" in a), None) or escolhe(None)}
    desde, mudou = 0, 0
    for k in ordem:
        b = blocos[k]
        if b.get("k") != "cena":
            desde += 1                                                # graficos contam no tempo
            continue
        if tem(b):
            desde = 0
            continue
        desde += 1
        if desde >= (3 if int(k) <= hook else 5):
            a = escolhe(int(k))
            if b.get("ver"):
                b["ver"][0]["assunto"] = a
            b["assunto"] = a
            desde, mudou = 0, mudou + 1
    cenas = [b for b in blocos.values() if b.get("k") == "cena"]
    LOG(f"  personalidade do título: {sum(tem(b) for b in cenas)} de {len(cenas)} cenas mostram a pessoa "
        f"({mudou} ajustadas, {len(jogo)} jogo(s) genérico(s) fora)")


def conferir(plano, bl, ex, paragrafos=()):
    """Pieces the auto director may use, fields the piece knows, numbers the narration actually says; anything else -> cena."""
    out, avisos = [], []
    for i, t in enumerate(bl):
        b = plano["blocos"].get(str(i)) or {"k": "cena"}
        fx0 = str(b.get("fx") or "").lower()
        b = {"k": b.get("k", "cena"), "assunto": b.get("assunto") or "", "key": b.get("key") or "", "p": b.get("p"),
             "fx": fx0 if fx0 in MOVIMENTOS else "",
             "c": b.get("c") if isinstance(b.get("c"), dict) else {}, "cap": bool(b.get("cap"))}
        ver = []                                           # Mac (14/nov): the beats - a word really spoken, a known subject
        for v in (plano["blocos"].get(str(i)) or {}).get("ver") or []:
            if isinstance(v, dict) and v.get("assunto") in plano["assuntos"] and _no_texto(v.get("diz"), t) \
                    and not any(_norm(v["diz"]) == _norm(x["diz"]) for x in ver):
                ver.append({"diz": str(v["diz"]).strip(), "assunto": v["assunto"]})
        if len(ver) >= 2:
            b["ver"] = ver[:5]
        if b["k"] == "p":
            code = b["p"]
            viz = " ".join(bl[max(0, i - 1):i + 2]) + " " + " ".join(NOTAS.get(i) or [])
            if code not in AUTO:
                avisos.append(f"{i}: peça {code} fora da lista")
                b["k"] = "cena"
            elif (os.environ.get("DOCGERAL_TEMA") or "").lower() == "casofile" and code not in CASO_REAL and code != "K90":
                avisos.append(f"{i}: peça {code} não é do visual Caso Real")          # 15/dez: o visual escolhido manda
                b["k"] = "cena"
            elif (os.environ.get("DOCGERAL_TEMA") or "").lower() == "antigo" and code not in ANTIGO:
                avisos.append(f"{i}: peça {code} não é do visual Arquivo Antigo")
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
                if code == "K91":                                 # 24/dez: the typed page only says what the narration says
                    ditas = {_norm(w) for w in viz.split()}
                    p91 = [_norm(w) for w in str(c.get("trecho") or "").split() if _norm(w)]
                    if len(p91) < 6 or sum(w in ditas for w in p91) < len(p91) * .9:
                        falta.append("trecho não é o texto da narração")
                    c["antes"] = c["depois"] = ""
                if code == "K77":                                 # the 2D reconstruction: known icons and scenery only
                    import doc_pecas7 as P7
                    falta += P7.limpa_reconstrucao(c)[1]
                if code == "K61":                                 # the free 3D scene: data only, checked piece by piece
                    import doc_cena3d as C3
                    falta += C3.limpa_livre(c)[1]
                if code == "K60":                                 # Mac (14/nov): a 3D scene the engine cannot build is refused
                    import doc_cena3d as C3                       # (it used to become a plane) - footage instead
                    if str(c.get("objeto") or "").lower() not in C3.OBJETOS:
                        falta.append(f"objeto 3D '{c.get('objeto')}' não existe no motor")
                    if str(c.get("acao") or "").lower() not in C3.ACOES:
                        falta.append(f"ação 3D '{c.get('acao')}' não existe no motor")
                if code == "K90":                                 # Mac (14/nov): the video's own component, checked
                    import doc_pecas8 as P8                       # against its kit (params and their types)
                    c, falta = P8.limpa_cena(b["c"])
                if code in ("K47", "K75", "K19") and c.get("name"):   # Mac 15/nov: a place's name on screen is spelled
                    nomes = {_norm(w) for w in re.findall(r"\w+", viz) if len(w) > 2}   # EXACTLY as the narration spells it
                    erradas = [w for w in re.findall(r"\w+", str(c["name"])) if len(w) > 2 and _norm(w) not in nomes]
                    if erradas:
                        falta.append(f"nome de lugar na tela fora da narração: {' '.join(erradas)}")
                pt_ = texto_de_outro_idioma(c, viz)              # 18/nov: Portuguese on screen of a video in another language
                if pt_:
                    falta.append(f"text on screen is in Portuguese ({', '.join(pt_[:4])}) but the narration is {NOMES_LANG.get(LANG[:2], LANG)}: write it in {NOMES_LANG.get(LANG[:2], LANG)}")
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
        if b["k"] == "cena" and (plano["assuntos"].get(b["assunto"]) or {}).get("analogia"):   # Mac 14/nov: the bridge video
            dentro = [x["assunto"] for x in reversed(out) if not (plano["assuntos"].get(x["assunto"]) or {}).get("analogia")]
            dentro = dentro or [a for a, v in plano["assuntos"].items() if not v.get("analogia")]
            if dentro:                                                # showed a playground swing and grass: the analogy
                avisos.append(f"{i}: '{b['assunto']}' é comparação, não filmo: fica '{dentro[0]}'")   # stays in the story
                b["assunto"] = dentro[0]
                b.pop("ver", None)
        out.append(b)
    h, n = plano.get("hook_fim"), len(out)
    h, motivo = _escolhe_hook(h, bl, set(paragrafos))              # capped by the video's length, back to a paragraph
    if motivo:
        avisos.append(motivo)
    h = max(1, min(h, n - 1))                                         # a short video: the hook never takes it all
    _tema_no_hook(plano, out, bl, h, avisos)
    teto3d, n3d = int(os.environ.get("DG_CENAS3D_MAX") or 4), 0
    for i, b in enumerate(out):
        if b["k"] == "p" and b.get("p") in ("K60", "K61"):
            n3d += 1
            if n3d > teto3d:
                b["k"] = "cena"
                avisos.append(f"{i}: {b['p']} -> cena (mais de {teto3d} cenas 3D no vídeo)")
    ciclo = {"intenso": ["dolly", "punch", "foco", "punch", "whip", "dolly", "shake"], "equilibrado": ["dolly", "punch", "foco", "dolly"],
             "simples": ["dolly", "foco"]}.get(os.environ.get("DG_RITMO", ""), ["dolly", "punch", "foco", "dolly"])
    import variacao
    if variacao.acaso("fx"):                                          # 31/dez: the moves in this video's own order
        ciclo = list(ciclo)
        variacao.acaso("fx").shuffle(ciclo)
    n_c = 0
    for i, b in enumerate(out):
        if b["k"] != "cena":
            continue
        if not b.get("fx"):
            b["fx"] = ciclo[n_c % len(ciclo)] if (b.get("key") or ciclo[n_c % len(ciclo)] not in ("punch", "shake")) else "dolly"
        ant = [x.get("fx") for x in out[max(0, i - 2):i] if x["k"] == "cena"]
        if len(ant) == 2 and ant[0] == ant[1] == b["fx"]:
            b["fx"] = next(m for m in ciclo + ["dolly", "foco"] if m != b["fx"])
        n_c += 1
    # Mac (14/nov): never three graphics in a row - but the one that goes back to footage is the LEAST important of the
    # three (a ranking card, a map or a 3D chart stays; a sentence in a box or a statement goes)
    for i in range(2, len(out)):
        tri = [j for j in (i - 2, i - 1, i) if out[j]["k"] == "p"]
        if len(tri) == 3:
            fora = min(tri, key=lambda j: (PRIORIDADE.get(out[j]["p"], 1), -j))
            out[fora]["k"] = "cena"
            avisos.append(f"{fora}: {out[fora]['p']} -> cena (3 gráficos seguidos; ficou o mais importante)")
    if out[h]["k"] != "cena" and h >= 1:                               # Mac (14/nov): a ranking card planned on the hook's
        out[h]["titulo_antes"] = True                                    # end block stays; the title moves to the block before
    else:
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



REGRA_LUGAR = """
FAITHFUL TO REAL PLACES (applies only when the narration names real towns, buildings, sites or events; viewers who know
the place punish any picture that is not that place):
- Every town, village, building, bridge, site, person or event the narration NAMES is a subject with "lugar": true, and
  its "desc", "yt" and "foto" carry the EXACT name + county/region + country spelled as the narration spells it
  (e.g. "Kilkee, County Clare, Ireland"); "yt" asks for real footage of THAT place ("Kilkee Clare Ireland drone").
- Free stock never stands in for a named place (it is not that place). When no real footage or photo of the named place
  exists, show the story: a MAP/globe card (K47/K19) naming it, a document, a date/number card or a K90 component - never
  a different place and never an AI picture of it.
- AI pictures ("codex") are only for atmosphere WITHOUT identity: landscape, weather, texture, objects, hands. For a
  "lugar" subject the "codex" text must be a generic scene of that country with no landmark, no signs, no readable text, no
  building that could be mistaken for the real one.
- NEVER invent on-screen signs, nameplates or captions of a place. Place names on screen are EXACTLY as in the narration.
- Everything generic in the film (a field, the sea, a road, weather) must look like the country/region the narration is
  about: its vegetation, walls, architecture, light - never another country's.
"""


def de_epoca(s):
    """Mac (14/nov): a subject that must look like a PAST era (not timeless): no modern stock for it, and the AI that
    watches the footage rejects modern versions (the Titanic video got Queen Mary 2 shots)."""
    e = str((s or {}).get("epoca") or "").strip().lower()
    return bool(e) and e not in ("today", "hoje", "modern", "present", "atual", "2020s") and not (s or {}).get("atemporal")


def rotulo_epoca(s):
    e = str((s or {}).get("epoca") or "").strip()
    return f" (PERIOD {e}: must look like that time, never a modern version)" if de_epoca(s) else (
        f" (timeless: any era looks right)" if e else "")


# 20/nov: canais que colocam marca d'agua no meio da imagem (o CriticalPast foi parar em 2 videos): nunca entram
MARCA_DAGUA = re.compile(r"shutterstock|pond5|getty|storyblocks|envato|criticalpast|critical past|buyout|british path|movietone|periscope|alamy|videoblocks|istock|adobe stock|footage ?farm|bridgeman")


# 21/nov: SO entra filmagem de fonte liberada. Canal que vende imagem de arquivo (CriticalPast, Buyout Footage, British Pathe,
# Movietone, PeriscopeFilm...) poe marca d'agua e cobra licenca: lista de bloqueio nunca acaba, entao o caminho e o inverso -
# so bancos gratis licenciados (Pexels, Pixabay) e arquivos publicos oficiais (dominio publico). DG_FONTE_LIVRE=0 desliga.
FONTES_LIVRES = re.compile(r"pexels|pixabay|national archives|nara\b|library of congress|\bnasa\b|u\.?s\.? navy|united states navy|"
                           r"u\.?s\.? army|u\.?s\.? air force|u\.?s\.? marine corps|dvids|defense visual|smithsonian|prelinger|"
                           r"internet archive|wikimedia|esa\b|european space agency|noaa|usgs|nps|national park service|"
                           r"imperial war museum|iwm\b|coast guard|white house|c-span|u\.?s\. senate|u\.?s\. house")


# 26/nov (o aluno): "todo video do YouTube pode; o problema sao os sites de midia PAGA com marca d'agua". A lista de 21/nov
# (so canais liberados) descartava TODOS os videos reais (0 de ~300 por projeto passavam). Agora o YouTube entra, menos quem
# VENDE filmagem: os nomes conhecidos (MARCA_DAGUA) e qualquer canal que se apresenta como banco/arquivo de imagens pago.
VENDE_MIDIA = re.compile(r"stock|footage|\bfilms? archive|film archive|archive films?|archival|\barchives?\b(?!.*internet)|"
                         r"\blicens|royalty|\bclips? (?:library|store|agency)|\bmedia (?:library|agency)|\bnewsreel|"
                         r"\bvillon\b|huntley|reuters archive|ap archive|framepool|\bfilmbank|nbcuniversal archives|"
                         r"\bwpa film|\bcolourised archive|getty|\bpath[eé]\b")


def vende_midia(canal, titulo=""):
    """Canal/titulo de quem vende filmagem (marca d'agua + licenca paga)."""
    c, t = (canal or "").strip().lower(), (titulo or "").lower()
    return bool(MARCA_DAGUA.search(t + " " + c) or VENDE_MIDIA.search(c) or "stock footage" in t or "licensing" in t
                or "royalty free" in t or "royalty-free" in t)


def fonte_livre(canal, titulo=""):
    """Pode usar esta filmagem do YouTube? Sim, menos quem vende midia (DG_FONTE_LIVRE=estrita volta a lista de 21/nov:
    so canais oficiais/bancos gratis)."""
    c = (canal or "").strip().lower()
    if c and FONTES_LIVRES.search(c) and not MARCA_DAGUA.search((titulo + c).lower()):
        return True                                                  # Pexels, NASA, National Archives...: sempre
    if os.environ.get("DG_FONTE_LIVRE", "") == "estrita":
        return False
    return bool(c) and not vende_midia(canal, titulo)


CIDADE_MAX_VIDEOS = int(os.environ.get("DG_CIDADE_MAX_VIDEOS", "2") or 2)   # 8/dez: generic city videos when it is only the setting


def papeis(plano):
    """8/dez: (main-subject subjects, generic-city subjects) when the ficha says the place is only the SETTING; (set(), set())
    otherwise (a video about the place itself works exactly as before)."""
    try:
        A = plano["assuntos"]
        if not PROM.cenario(FICHA):                                # 14/dez: the person in the title is the main subject
            return {a for a, v in A.items() if PROM.mostra_pessoa(a, v, FICHA)}, set()
        return ({a for a, v in A.items() if PROM.principal(a, v, FICHA)}, {a for a, v in A.items() if PROM.generico(a, v, FICHA)})
    except Exception as e:                                         # noqa: BLE001 - blindagem: as before
        LOG(f"  assunto principal: {type(e).__name__} — segue como antes")
        return set(), set()


def buscar_videos(plano, blocos_ok, h, work, n_assuntos=28, youtube=True):
    """YouTube search (yt-dlp, free) for the most-seen subjects; the AI reads each result list (title, channel, length)
    and keeps only a video likely to hold real footage of the subject — or none. Free stock after it (estoque.py)."""
    f = work / "busca_yt.json"
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    import yt_busca as YH
    uso = _uso(blocos_ok, h)
    princ, gener = papeis(plano)
    gente = PROM.protagonista(FICHA) if FICHA else None            # 14/dez
    dele = {a for a, v in plano["assuntos"].items() if PROM.mostra_pessoa(a, v, FICHA)} if gente else set()
    if gente:
        LOG(f"  personagem do título: {gente[0]} — {len(dele)} assuntos mostram a pessoa (na frente, sem banco grátis)")
    for b_ in blocos_ok if princ else []:                          # 8/dez: a dish shown only as a beat ("ver") is on screen too
        for v_ in b_.get("ver") or []:
            if v_.get("assunto") in princ:
                uso[v_["assunto"]] = uso.get(v_["assunto"], 0) + .5
    peso = lambda a: uso[a] * (2 if a in princ else .5 if a in gener else 1)   # noqa: E731 - 8/dez: the subject first
    if princ:
        LOG(f"  assunto principal: {FICHA.get('assunto_principal')} — {len(princ)} assuntos na frente da cota de vídeos; "
            f"cidade genérica ({len(gener)} assuntos) com no máximo {CIDADE_MAX_VIDEOS} vídeos")
    alvos = [a for a in sorted(uso, key=lambda a: -peso(a)) if plano["assuntos"].get(a, {}).get("yt")
             and not plano["assuntos"][a].get("analogia")][:n_assuntos]
    travas = {}                                                    # 26/nov: subject -> the names its footage must carry
    try:
        travas = {k: g for k, v in plano["assuntos"].items() if (g := PROM.trava(k, v, FICHA))} if FICHA else {}
    except Exception as e:                                         # noqa: BLE001 - blindagem: no lock, as before
        LOG(f"  promessa: trava {type(e).__name__} — busca como antes")
    alvos += [a for a in sorted(travas, key=lambda a: -uso.get(a, 0)) if a not in alvos and uso.get(a)
              and plano["assuntos"][a].get("yt")][:10]           # a promised place is always searched
    alvos += [a for a in sorted(princ, key=lambda a: -uso.get(a, 0)) if a not in alvos and uso.get(a)
              and plano["assuntos"][a].get("yt")][:12]           # 8/dez: every dish on screen is searched too
    if travas:
        LOG(f"  promessa: {len(travas)} assuntos só aceitam filmagem do lugar certo: "
            + ", ".join(f"{a} ({travas[a][0]})" for a in list(travas)[:6]))

    def fonte_ok(a, canal, titulo):
        """26/nov: the same rule for every subject now (any YouTube channel except the ones that sell footage)."""
        return fonte_livre(canal, titulo)
    fb = work / "busca_yt_bruta.json"
    if not youtube:
        res = {}
    elif fb.exists():
        res = json.loads(fb.read_text(encoding="utf-8"))
        faltam_yt = [a for a in alvos if a not in res and plano["assuntos"].get(a, {}).get("yt")]
        if faltam_yt:
            with ThreadPoolExecutor(T_BUSCA) as ex:
                res.update(dict(ex.map(lambda a: (a, YH.search(plano["assuntos"][a]["yt"], n=8)), faltam_yt)))
            fb.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    else:
        with ThreadPoolExecutor(T_BUSCA) as ex:
            res = dict(ex.map(lambda a: (a, YH.search(plano["assuntos"][a]["yt"], n=8)), alvos))
        fb.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    vazios = [a for a in alvos if a in princ and youtube and not res.get(a)]
    if vazios:                                                     # 8/dez: "chana masala ladled into takeaway containers close
        q_curta = lambda a: f"{gente[0]} highlights interview" if a in dele else " ".join(a.split("_")[:3]) + " cooking food close up"   # noqa: E731
        with ThreadPoolExecutor(T_BUSCA) as ex:
            for a, r in zip(vazios, ex.map(lambda a: YH.search(q_curta(a), n=8), vazios)):
                res[a] = r
        fb.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    if youtube and FICHA:                                          # 26/nov: the promise's own searches (local language +
        try:                                                       # English), kept apart from the raw search file
            fx = work / "busca_yt_promessa.json"
            extra = json.loads(fx.read_text(encoding="utf-8")) if fx.exists() else {}
            pend = [(a, q) for a in alvos for q in PROM.buscas_extra(a, plano["assuntos"][a], FICHA) if f"{a}|{q}" not in extra]
            if pend:
                with ThreadPoolExecutor(T_BUSCA) as ex:
                    for (a, q), r in zip(pend, ex.map(lambda aq: YH.search(aq[1], n=8), pend)):
                        extra[f"{a}|{q}"] = r
                fx.write_text(json.dumps(extra, ensure_ascii=False, indent=1), encoding="utf-8")
            res = {k: list(v) for k, v in res.items()}
            n_extra = 0
            for k, r in extra.items():
                a = k.split("|", 1)[0]
                ja = {c["id"] for c in res.get(a, [])}
                novos = [c for c in r if c.get("id") and c["id"] not in ja]
                res[a] = (novos + res.get(a, [])) if a in travas else (res.get(a, []) + novos)   # the place's own first
                n_extra += len(novos)
            if pend or n_extra:
                LOG(f"  promessa: {len(pend)} buscas a mais pela ficha, {n_extra} vídeos novos para escolher")
        except Exception as e:                                     # noqa: BLE001 - blindagem: the searches as before
            LOG(f"  promessa: buscas a mais {type(e).__name__} {str(e)[:100]} — segue com a busca normal")
    local = []                                                     # the clip library already on this computer comes first
    for sj in (CLIPS.glob("*.source.json") if youtube else []):
        try:
            j = json.loads(sj.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if (CLIPS / f"{j.get('id')}.mp4").exists() and not MARCA_DAGUA.search((str(j.get("title") or "") + str(j.get("channel") or "")).lower()):
            local.append({"id": j["id"], "title": "(ALREADY DOWNLOADED) " + str(j.get("title") or ""), "channel": str(j.get("channel") or ""),
                          "dur": float(j.get("dur") or 0), "views": 0, "local": True})
    listas = {}
    for a in alvos:
        trv = travas.get(a)
        if trv:                                                    # 26/nov: a promised place - its NAME in the title
            cita = lambda c, trv=trv: PROM.contem(c["title"] + " " + str(c.get("desc") or ""), trv)   # noqa: E731
            meus = [c for c in local if cita(c) and fonte_ok(a, c["channel"], c["title"])]
        else:                                                      # 26/nov: 'city', 'aerial', 'cinematic' no longer match
            chave = PROM.palavras_chave(plano["assuntos"][a]["yt"] + " " + plano["assuntos"][a]["desc"])   # another film's clip
            chave -= PROM.PONTOS                                   # 8/dez: "South Asian" matched "South Africa"
            meus = [c for c in local if chave & PROM.palavras_chave(c["title"]) and fonte_livre(c["channel"], c["title"])]
            if a in princ:                                         # 8/dez: "documents on the table" is not a dish
                meus = [c for c in meus if PROM.contem(c["title"], FICHA.get("palavras_assunto") or [])]
            cita = lambda c: True                                  # noqa: E731
        if a in dele:                                              # 14/dez: the person's own subject = the name in the title
            meus = [c for c in local if PROM.contem(c["title"], gente[1]) and fonte_ok(a, c["channel"], c["title"])]
            cita = lambda c: PROM.contem(c["title"] + " " + str(c.get("desc") or ""), gente[1])   # noqa: E731
        cs = meus + [c for c in res.get(a, []) if c["id"] and 20 <= c["dur"] <= 1200 and not any(v in c["title"].lower() for v in YH.VETO_TITLE)
                     and fonte_ok(a, c["channel"], c["title"]) and cita(c)]
        if not trv and FICHA:                                      # 26/nov: a subject that names the place - its own first
            try:
                pref = PROM.prefere(a, plano["assuntos"][a], FICHA)
                if pref:
                    cs = sorted(cs, key=lambda c: not PROM.contem(c["title"], pref))
            except Exception:                                      # noqa: BLE001
                pass
        if cs:
            listas[a] = cs
        elif trv:
            LOG(f"  promessa: {a}: nenhum vídeo com '{trv[0]}' no título — fotos reais e mapa no lugar (nunca outro lugar)")
    NL = "\n"
    quer = {a: 2 if (k < YT_DOIS or a in princ) and a not in gener else 1 for k, a in enumerate(listas)}      # listas follows alvos: the most seen first
    rot_trava = lambda a: (f" (LOCKED to the promised place {travas[a][0]}: only real footage of exactly {travas[a][0]}; "   # noqa: E731
                           "[] when none shows it - never another city or region)") if a in travas else ""
    rot_princ = lambda a: (f" (THE PERSON OF THE TITLE: only footage that really shows {gente[0]}; games, interviews, press "   # noqa: E731
                           "conferences and features are all good)") if a in dele else (" (MAIN SUBJECT of the video: cooking, recipe, kitchen and restaurant-food videos are GOOD b-roll here - "   # noqa: E731
                           "their close-ups of the thing itself are what we need; it looks the same in any decade)") if a in princ else ""
    txt = (NL * 2).join(f"SUBJECT {a} (up to {quer[a]}): {plano['assuntos'][a]['desc']}"
                        f"{'' if a in princ else rotulo_epoca(plano['assuntos'][a])}{rot_trava(a)}{rot_princ(a)}" + NL + NL.join(
        f"  [{k}] {c['title']} | {c['channel']} | {int(c['dur'])}s | {c['views'] or 0} views" for k, c in enumerate(cs))
        for a, cs in listas.items())
    contexto_p = ""
    if FICHA:
        contexto_p = (f"THE VIDEO'S PROMISE (what the viewer clicked for): {FICHA.get('promessa') or FICHA.get('titulo') or ''}"
                      + (f" NEVER footage of: {'; '.join(FICHA.get('confunde') or [])}." if FICHA.get("confunde") else "") + NL * 2)
    pedido = (contexto_p + "You pick YouTube videos to take b-roll from for a documentary. For each SUBJECT choose up to the number of "
              "results given (the best first; two DIFFERENT videos when two fit) most likely "
              "to contain real, clean footage OF that subject (drone and landscape footage, site walk-throughs, museum or "
              "lab footage, nature footage, archival film). Reject lectures and slides, news desks and anchors, talking-head "
              "interviews, vlogs about other things, homes/real estate, compilations and 'top 10' lists, anything about a "
              "different place. Results marked (ALREADY DOWNLOADED) cost nothing: prefer them when they fit. A partial match "
              "(the right place or thing, even if not the exact detail) is better than nothing - EXCEPT for a LOCKED subject, where only "
              "that exact place counts; answer -1 only when every "
              "result is clearly unusable (answer []). The same video may serve two subjects. A subject marked PERIOD "
              "must look like its time: archive film, period reconstructions, CGI/animations of it; NEVER the modern "
              "version (a cruise ship tour for a 1912 liner, today's city for a medieval street)." + NL * 2 + txt + NL * 2 +
              'Answer with ONE JSON object only: {"<subject id>": [<index>, ...], ...}')
    obj, nota = (llm.ask_json(pedido, effort="medium", timeout=600, tag="diretor_videos", tipo=dict, exige=lambda o: bool(o))
                 if listas else ({}, "sem resultados"))
    escolhidos, vistos = {}, set()
    n_gen, n_ok, resp = [0], {}, {}
    for a, cs in listas.items():
        ks = (obj or {}).get(a, [])
        resp[a] = [ks] if isinstance(ks, int) else ks if isinstance(ks, list) else []
    # 8/dez: food in a city - first ONE video for every subject (the main subject first), then the second ones; before, the
    # first 6 subjects took 2 each and the 18 were gone before the dishes
    pp = sorted((a for a in listas if a in princ), key=lambda a: -peso(a) if a in uso else 0)
    oo = [a for a in listas if a not in princ]
    alterna = [x for par in zip_longest(pp, oo) for x in par if x]   # a dish, a place of the story, a dish...
    voltas = [(1, alterna), (None, pp + oo)] if princ else [(None, list(listas))]
    for teto, ordem in voltas:
        for a in ordem:
            cs = listas[a]
            for k in resp[a]:
                lim = quer[a] if teto is None else min(teto, quer[a])
                if n_ok.get(a, 0) >= lim or len(escolhidos) >= MAX_VIDEOS or not (isinstance(k, int) and 0 <= k < len(cs)):
                    continue
                c = cs[k]
                if c["id"] in vistos:
                    continue
                if a in gener and n_gen[0] >= CIDADE_MAX_VIDEOS:   # 8/dez: the setting city does not eat the quota
                    continue
                if a in gener:
                    n_gen[0] += 1
                vistos.add(c["id"])
                n_ok[a] = n_ok.get(a, 0) + 1
                guarda = c["dur"] if c["dur"] <= INTEIRO_ATE else SECAO_S
                escolhidos[a if a not in escolhidos else f"{a}~{c['id']}"] = {
                    "id": c["id"], "titulo": c["title"], "canal": c["channel"], "dur": c["dur"], "views": c["views"], "assunto": a,
                    "mb": round(guarda * MB_POR_S), "ja_temos": (CLIPS / f"{c['id']}.mp4").exists(), **({"trava": True} if a in travas else {})}
    if EST.ligado():                                               # free stock for EVERY subject on screen (the user: "we
        com_yt = set(escolhidos)                                   # have Pexels, Pixabay... no block should sit on one
        todos = [a for a in sorted(uso, key=lambda a: -peso(a)) if a in plano["assuntos"]
                 and a not in gener and a not in dele and (not de_epoca(plano["assuntos"][a]) or a in princ) and not plano["assuntos"][a].get("analogia")
                 and not plano["assuntos"][a].get("lugar") and a not in travas][:ESTOQUE_ASSUNTOS]   # stock is not THAT place   # picture") - stock is TODAY: not for a past era

        def consulta(a):
            s = plano["assuntos"][a]
            return s.get("yt") or " ".join(str(s.get("desc") or a).split()[:8])
        with ThreadPoolExecutor(T_BUSCA) as ex:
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
                     "different scene; answer [] when none truly fits (an unrelated clip is worse than none); never a "
                     "clip with children, and never a clip that leaves the documentary's own world." +          # specimen)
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
    alvos = [a for a in sorted(uso, key=lambda a: -uso[a]) if consulta(a) and not plano["assuntos"].get(a, {}).get("analogia")]

    def s_foto(a):                                                     # the plan asked for a real photo of it
        return bool(plano["assuntos"].get(a, {}).get("foto"))

    prota = PROM.protagonista(FICHA) if FICHA else None

    def um(a):
        q = consulta(a)
        if prota and reais and PROM.mostra_pessoa(a, plano["assuntos"].get(a, {}), FICHA):   # 15/dez: banco gratis trazia
            sobre = prota[0].replace(" Jr.", "").replace(" Sr.", "").split()[-1].lower()      # um desconhecido no lugar dela
            achadas = []
            termos = FICHA.get("contexto_nome") or []               # 31/dez: nome + clube/profissao (homonimo)
            for consulta_ in (q, *[f"{prota[0]} {t}" for t in termos[:5]], prota[0], prota[0] + " in action",
                              prota[0] + " career", prota[0] + " press conference"):
                try:
                    achadas += FR.buscar(consulta_, n=10, largura=330)
                except Exception as e:                                   # noqa: BLE001
                    LOG(f"  fotos {a}: {type(e).__name__}")
                if len({c["url"] for c in achadas if sobre in str(c.get("titulo") or c.get("title")).lower()
                        and not PROM.outro_homonimo(c, FICHA)}) >= 14:
                    break
            vistas, boas = set(), []
            for c in achadas:
                t = str(c.get("titulo") or c.get("title"))
                if sobre in t.lower() and c["url"] not in vistas and not PROM.outro_homonimo(c, FICHA):
                    vistas.add(c["url"])
                    boas.append(c)
            i = sorted(x for x in plano["assuntos"] if PROM.mostra_pessoa(x, plano["assuntos"][x], FICHA)).index(a)
            giro = (i * 3) % len(boas) if boas else 0                    # cada assunto comeca numa foto diferente
            return a, (boas[giro:] + boas[:giro])[:6]   # 15/dez: até 14 fotos distintas dele, cada assunto começa numa
        try:
            cands = FR.buscar(q, n=4, largura=330) if reais and s_foto(a) else []
        except Exception as e:                                           # noqa: BLE001 - one search down is not fatal
            LOG(f"  fotos {a}: {type(e).__name__}")
            cands = []
        if FICHA:
            cands = [c for c in cands if not PROM.outro_homonimo(c, FICHA)]
        if EST.ligado():                                                # free stock for every subject, after the real
            cands = cands[:3] + EST.fotos(q, n=6 - len(cands[:3]))      # photos and before any AI picture
        return a, cands
    with ThreadPoolExecutor(T_FOTOS_SITES) as ex:                                   # subjects side by side (each site stays serial)
        out = {a: c for a, c in ex.map(um, alvos) if c}
    de_novo = [a for a in alvos if f"{consulta(a)} filetype:bitmap" in FR.FALHADAS]
    if de_novo:                                                        # 30/dez: segunda volta, uma de cada vez
        LOG(f"  Wikimedia: repetindo {len(de_novo)} busca(s) recusada(s)…")
        for a in de_novo:
            a, c = um(a)
            if c:
                out[a] = c
    if FR.FALHADAS:
        LOG(f"  AVISO: Wikimedia ocupado: {len(FR.FALHADAS)} busca(s) de foto ficaram sem resposta ({len(out)} assuntos com foto)")
    if out or not FR.FALHADAS:                    # busca que falhou nao fica gravada como "sem fotos": a Continuar tenta de novo
        f.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return out



def _ff(args, **kw):
    """21/dez: ffmpeg do PREPARO (quadros, cropdetect, cenas): no máximo N juntos no computador inteiro, para vários vídeos
    não travarem o Mac (o render tem a própria trava)."""
    import vagas
    with vagas.uma("cpu", int(os.environ.get("DG_CPU_GLOBAL", "3") or 3)):
        return subprocess.run(args, **kw)


_YT_VAGAS = threading.Semaphore(int(os.environ.get("DG_YT_VAGAS", "3") or 3))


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
        import vagas                                                     # 21/dez: o limite vale para TODOS os vídeos juntos (outros processos)
        with _YT_VAGAS, vagas.uma("yt", int(os.environ.get("DG_YT_GLOBAL", "4") or 4)):
            time.sleep(random.uniform(0.4, 2.0))
            r = YH.sh(args + [f"https://www.youtube.com/watch?v={vid}"], timeout=420)
            if r.returncode and re.search(r"not a bot|Sign in|HTTP Error 40[13]|cookies", r.stderr or ""):
                import youtube_conta                                      # a cópia dos cookies estragou: renova e tenta 1 vez
                youtube_conta.renova(max_horas=0.03)
                time.sleep(random.uniform(2, 5))
                r = YH.sh(args + [f"https://www.youtube.com/watch?v={vid}"], timeout=420)
            elif r.returncode and not (CLIPS / f"{vid}.mp4").exists() and not re.search(
                    r"unavailable|private|removed|copyright|age|members|live event|not available|premiere", r.stderr or "", re.I):
                time.sleep(random.uniform(4, 9))                          # falha passageira (rede, limite do YouTube): 1 nova tentativa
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
            _ff(["ffmpeg", "-v", "error", "-y", "-i", str(whole), "-t", str(max(secao, INTEIRO_ATE)), "-c", "copy",
                            "-movflags", "+faststart", str(final)], check=False)
            whole.unlink(missing_ok=True)
    info = next((json.loads(x) for x in (r.stdout or "").splitlines() if x.startswith("{")), {})
    if r.returncode and not final.exists():                             # 15/dez: antes falhava calado
        linhas_ = [x for x in (r.stderr or "").strip().splitlines() if x.strip()]
        motivo_ = next((x for x in reversed(linhas_) if "ERROR" in x), linhas_[-1] if linhas_ else f"código {r.returncode}, sem mensagem")
        LOG(f"  vídeo {vid}: download falhou — {motivo_[:200]}")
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
        r = _ff(["ffmpeg", "-ss", f"{t:.1f}", "-t", "3", "-i", str(p), "-vf", "cropdetect=24:2:0", "-f", "null", "-"],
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
    r = _ff(["ffmpeg", "-i", str(p), "-vf", "scale=320:-1,select='gt(scene,0.28)',showinfo", "-an", "-f", "null", "-"],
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
        _ff(["ffmpeg", "-v", "error", "-y", "-ss", f"{a + ln / 2:.2f}", "-i", str(p), "-frames:v", "1", "-vf",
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


TEXTO_POR_CIMA_MAX = float(os.environ.get("DG_TEXTO_POR_CIMA_MAX", "0.6") or 0.6)   # 8/dez: fracao de takes com escrita
                                                                                     # por cima que descarta o video inteiro


def sem_vinheta(vid, takes, work):
    """19/dez: vinheta "SUBSCRIBE" e tela final do outro canal nunca entram (o juiz so ve o quadro do meio do take).
    Corta o take para o pedaco limpo ou o descarta. Qualquer erro = takes como estavam."""
    try:
        g = work / "tomadas" / f"{vid}_vinheta.json"
        if g.exists():
            ruins = json.loads(g.read_text(encoding="utf-8"))
        else:
            ruins = vinheta.instantes(CLIPS / f"{vid}.mp4")
            g.parent.mkdir(parents=True, exist_ok=True)
            g.write_text(json.dumps(ruins), encoding="utf-8")
        out, mexidos = [], 0
        for t in takes:
            r = vinheta.limpa(t["ss"], t["len"], ruins)
            mexidos += r != (t["ss"], t["len"])
            if r:
                out.append({**t, "ss": r[0], "len": r[1]})
        if mexidos:
            LOG(f"  tomadas {vid}: {mexidos} take(s) tinham vinheta de inscrição ou tela final: cortados ({len(takes) - len(out)} fora)")
        return out
    except Exception as e:                                            # noqa: BLE001
        LOG(f"  tomadas {vid}: não deu para procurar vinheta ({str(e)[:80]})")
        return takes


def escolher_tomadas(vid, a, plano, work):
    f = work / "tomadas" / f"{vid}.json"
    if f.exists():
        return sem_vinheta(vid, json.loads(f.read_text(encoding="utf-8")), work)
    p = CLIPS / f"{vid}.mp4"
    sh, folha = tomadas(p, work / "tomadas")
    princ = papeis(plano)[0]                                          # 8/dez: a dish looks the same in any decade
    ids = "\n".join(f"- {k}: {v['desc']}{'' if k in princ else rotulo_epoca(v)}" for k, v in plano["assuntos"].items())
    prom = ""
    try:                                                              # 26/nov: the video's promise guides the judge
        trv = PROM.trava(a, plano["assuntos"].get(a, {}), FICHA) if FICHA else []
        if trv:
            conf = "; ".join(FICHA.get("confunde") or [])
            prom = (f"\nTHIS VIDEO WAS FOUND FOR THE PROMISED PLACE {trv[0]} (the viewer clicked to see it): REJECT shots that "
                    f"clearly show another city, region or country{' (for example ' + conf + ')' if conf else ''}; a shot that "
                    f"plausibly is {trv[0]} or its everyday life is fine.\n")
    except Exception:                                                 # noqa: BLE001 - the judge as before
        prom = ""
    if FICHA and PROM.mostra_pessoa(a, plano["assuntos"].get(a, {}), FICHA):   # 31/dez: coletivas e jogos dele saiam 0 de 30
        prom += (f"\nTHIS VIDEO IS ABOUT {PROM.protagonista(FICHA)[0]} ({FICHA.get('identidade') or 'the person in the title'}). "
                 "Shots showing this person are WANTED, including press conferences and interviews where they speak (this "
                 "overrides 'nobody talking to the camera') and old match footage with the small TV score or clock (not text "
                 "on top). Still reject presenters, pundits or anyone else talking to the camera, and subtitles or name strips.\n")
    pedido = (prom + f"These are numbered shots (#n, length in seconds) from a YouTube video found for: {plano['assuntos'][a]['desc']}.\n"
              "Our documentary needs clean b-roll. KEEP only shots that are real footage and have: nothing written ON TOP of "
              "the picture by the other channel's editor (see TEXT ON TOP below); nobody talking to the camera; no black or blank frames; no heavy blur; no children; "
              "and that truly SHOW the subject or its setting (reject unrelated content, lab specimens or body parts shown for "
              "another topic, maps and diagrams with labels)" + (
                  ", AND when the subject is a named real place, REJECT any shot that clearly does not look like that "
                  "place's country or climate (palm trees or desert for a cold green land, other countries' architecture, "
                  "signs in another language)") +
              ", and NOTHING ANACHRONISTIC: for a subject marked PERIOD, "
              "reject shots of modern things (modern ships, cars, phones, clothes, buildings, screens) - they look wrong. "
              "ALSO reject any shot where a swastika, SS runes, a Nazi flag or eagle, armband, KKK robes or any other hate symbol "
              "is visible (YouTube would not like it). "
              "A SMALL channel logo or watermark that stays in the same corner is fine (we crop it away): report where it is.\n"
              "TEXT ON TOP = anything the other channel ADDED over the footage: subtitles or captions of ANY size (also small "
              "yellow/white lines at the bottom), a name/title strip (lower third), the channel's avatar, face badge or name, "
              "subscribe / like / bell buttons, location pins or place labels, big titles. List EVERY shot that shows any of "
              "these in \"texto_por_cima\" and do not keep them - ONLY when you can actually SEE that added text in that shot's picture (a person talking, a dark or plain shot is NOT text on top: judge those by the other rules). NOT text on top (keep these shots): words that are part of the "
              "real scene - shop signs, street signs, menus, price tags, product labels, posters, banners - and the small "
              "corner logo above.\n"
              "Return ONE JSON object: {\"logo\": \"top-left\" | \"top-right\" | \"bottom-left\" | \"bottom-right\" | "
              "\"bottom\" (a strip of small text along the bottom) | \"\", \"texto_por_cima\": [<n>, ...], \"tomadas\": [{\"n\": <int>, \"nota\": <1-5, how "
              "striking and cinematic>, \"assunto\": \"<the best matching subject id from the list>\", \"desc\": \"<what it "
              f"shows, max 8 words>\"}}]}}\nSubjects:\n{ids}")
    resp = (_visao_json([folha], pedido, f"diretor_tomadas_{vid}", tipo=dict) if sh else {}) or {}
    obj = resp.get("tomadas") if isinstance(resp.get("tomadas"), list) else []
    vf = ",".join(x for x in (recorte(p), LOGO_CROP.get(str(resp.get("logo") or "").strip().lower(), "")) if x)
    # 8/dez (o aluno): escrita colocada POR CIMA da filmagem pelo outro canal (legenda gravada, faixa de nome, avatar,
    # botao de inscricao, pino de lugar) nunca entra. Sai so o take com escrita; o video inteiro sai so quando a escrita
    # aparece na maioria dos takes (o canal Sachvora: legenda em todo quadro, mesmo nos takes em que a folha nao mostra).
    sujos = set()
    for x in resp.get("texto_por_cima") or []:
        try:
            sujos.add(int(x))
        except (TypeError, ValueError):
            pass
    sujos &= set(range(len(sh)))
    if sh and len(sh) >= 4 and len(sujos) >= len(sh) * TEXTO_POR_CIMA_MAX:
        LOG(f"  tomadas {vid}: escrita por cima em {len(sujos)} de {len(sh)} takes (legenda/botão/nome do outro canal): vídeo descartado")
        obj = []
    elif sujos:
        LOG(f"  tomadas {vid}: {len(sujos)} take(s) com escrita por cima ficaram de fora")
    kept = []
    for o in obj:
        try:
            n = int(o["n"])
        except (KeyError, TypeError, ValueError):
            continue
        if 0 <= n < len(sh) and n not in sujos:
            kept.append({"src": vid, "ss": sh[n][1], "len": sh[n][2], "vf": vf, "nota": int(o.get("nota") or 3),
                         "assunto": o.get("assunto") if o.get("assunto") in plano["assuntos"] else a, "desc": str(o.get("desc") or "")})
    kept = sem_vinheta(vid, kept, work)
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
OLHO_SEGURANCA = ("gemini", "claude")    # Mac (17/nov): AGY Ultra (Flash) na frente, sem travar no Gemini grátis nem gastar Claude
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
                               effort="low", timeout=180, tag=f"seguranca_fotos_texto_{n}", so=("claude",))
            ok = _veredito(txt, total)
            quem = "claude (só o texto)" if ok is not None else ""
        return [(ak, i in (ok or set()), quem) for i, ak in enumerate(grupo)]
    grupos = [alvo[i:i + por_folha] for i in range(0, len(alvo), por_folha)]
    with ThreadPoolExecutor(T_FOLHAS) as ex:                                   # the sheets are looked at side by side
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
        d = json.loads(f.read_text(encoding="utf-8"))
        if all(list(img_dir.glob(n + ".*")) for ns in d.values() for n in ns):   # 15/dez: a limpeza apaga as fotos:
            return d                                                             # lista sem arquivo = escolher de novo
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
    with ThreadPoolExecutor(T_MINI) as ex:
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
                  "people posing for the camera, and ANY photo where a swastika, SS runes, a Nazi flag or eagle, armband or any other hate symbol is visible. Photos marked A come from open archives (Wikimedia Commons, archive.org): "
                  "among THOSE, never keep anything +18 or unsuitable for a family audience. Answer ONE JSON object: {\"<row number>\": [good photo numbers, best first, "
                  "at most 3], ...} with [] for a row with no good photo.")
        if FICHA and PROM.protagonista(FICHA) and FICHA.get("identidade"):
            pedido += (f" IMPORTANT: \"{PROM.protagonista(FICHA)[0]}\" here means {FICHA['identidade']}. Reject every photo of "
                       "another person who has the same or a similar name.")
        obj = _visao_json([out], pedido, f"diretor_fotos_{n}", tipo=dict) or {}
        return {a: [int(x) for x in (obj.get(str(r)) or []) if str(x).isdigit() and (a, int(x)) in thumbs][:3]
                for r, a in enumerate(grupo)}
    grupos = [assuntos[i:i + por_folha] for i in range(0, len(assuntos), por_folha)]
    with ThreadPoolExecutor(T_FOLHAS) as ex:                                   # the sheets are looked at side by side
        escolha = {}
        for r in ex.map(lambda ng: folha(*ng), enumerate(grupos)):
            escolha.update(r)
    if FICHA and PROM.protagonista(FICHA):          # 15/dez: foto do acervo com o nome dela vale (o juiz recusava "pose")
        for a in cands:
            if not escolha.get(a) and PROM.mostra_pessoa(a, plano["assuntos"].get(a, {}), FICHA):
                escolha[a] = [k for k in range(min(6, len(cands[a]))) if (a, k) in thumbs
                              and cands[a][k].get("fonte") in ("commons", "archive.org")][:3]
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
         "_3": " A close-up of one telling detail, shallow depth of field.",                     # subject seen often
         "_4": " A dramatic low angle at dusk, cinematic lighting.",                            # Mac (14/nov): the hook
         "_5": " From far away, small in a vast landscape, atmospheric.",
         "_6": " Seen at another moment of the day, with people going about their business.",   # 29/nov: uma imagem de IA
         "_7": " A medium shot from behind, showing what the scene looks at.",                  # aparecia em 20 blocos
         "_8": " An overhead view looking straight down, graphic composition."}
IA_USO_MAX = int(os.environ.get("DG_IA_REPETE", "2") or 2)        # 29/nov: cada imagem de IA em no maximo 2 blocos
IA_VARIACOES = int(os.environ.get("DG_IA_VARIACOES", "12") or 12)  # e ate 12 variacoes do mesmo assunto
REPETE_JANELA_S = float(os.environ.get("DG_REPETE_JANELA", "90") or 90)   # 29/nov: a mesma imagem nunca volta antes disso
REPETE_MAX = int(os.environ.get("DG_REPETE_MAX", "2") or 2)               # e no maximo 2 vezes no video (no hook: 1)                       # needs NEW pictures of
                                                                                                # what is said (Flow is fast now)
CLIPBG_OK = {"K1", "K2", "K3", "K4", "K6", "K11", "K12", "K14", "K24", "K25", "K26", "K29", "K31", "K33", "K34", "K35", "K36",
             "K41", "K42", "K45"}


CORTE_HOOK_S = {"impacto": 1.4, "cinema": 1.6}.get(os.environ.get("DG_HOOK", ""), 2.2)   # the hook: a new picture this often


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
PRIORIDADE = {"K40": 5, "K47": 5, "K50": 5, "K60": 5, "K61": 5, "K77": 5, "K75": 5, "K71": 5, "K72": 4, "K73": 4, "K76": 4,
              "K70": 4, "K74": 3, "K53": 4, "K51": 4, "K19": 4, "K48": 4, "K13": 4, "K21": 4, "K33": 4, "K44": 4, "K43": 3, "K41": 3, "K12": 3,
              "K11": 3, "K4": 2, "K2": 2, "K46": 2, "K49": 2, "K42": 1, "K25": 1, "K1": 1}   # which graphic matters most
MOVIMENTOS = ("dolly", "punch", "shake", "whip", "glitch", "foco")   # camera moves on footage blocks (doc_engine.movimento)
PAR_MAX_S = 12.0          # Mac (14/nov): two graphics in a row are fine up to this long together
ANIMADAS = {"K13", "K15", "K19", "K21", "K22", "K33", "K34", "K44", "K47", "K48", "K49", "K50", "K51", "K53", "K60", "K61",
            "K70", "K71", "K72", "K73", "K74", "K75", "K76", "K77"}   # maps and charts keep moving: they may stay longer
ANIMADA_MAX_S = 13.0
ANIMADAS |= set(CASO_REAL) | set(ANTIGO)
PRIORIDADE.update({"K91": 5, "K92": 5, "K93": 4, "K94": 4})
PRIORIDADE.update({"K75": 5, "K79": 5, "K80": 5, "K81": 5, "K87": 5, "K88": 4, "K84": 4, "K89": 4, "K83": 3, "K85": 3, "K86": 3, "K82": 3, "K78": 2})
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
    if HOOK_MODO not in ("manchetes", "impacto") or not h:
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


CORES = {"laranja": "#F7931E", "vermelho": "#E63946", "amarelo": "#FFC23D", "ciano": "#2EC4D6", "verde": "#3DDC84",
         "roxo": "#9B5DE5", "dourado": "#D4A84B", "rosa": "#FF5D8F", "azul": "#3A86FF"}
VISUAL_REGRA = """You are the art director of a YouTube documentary channel. Read the narration below and choose its look:
- "tema": "grafite" (the standard look, dark graphite ground: any topic - rankings, lists, numbers, money, cars, business),
  or "dossie" (investigative documentary: graphite, red, paper labels, wanted files, evidence boards, documents,
  reconstructions: crime, cartels, mafia, spies, scandals, manhunts, wars, cases, investigations),
  or "arquivo" (HISTORY: sepia archive photos, parchment charts, gold: empires, ancient times, biographies of the past,
  the old world, centuries), or "natureza" (NATURE: vivid colour, clean green: animals, oceans, planet, travel, food),
  or "ciencia" (SCIENCE/SPACE/TECH: deep blue and cyan: universe, physics, medicine, inventions, AI, the future).
- "cor": the accent colour for highlights, numbers and lines, matching the topic's mood: one of
  laranja, vermelho, amarelo, ciano, verde, roxo, dourado, rosa, azul.
Answer ONE JSON object only: {"tema": "...", "cor": "...", "porque": "<8 words>"}

NARRATION (excerpt):
"""


def corte_hook(i):
    """The hook's pace at block i: uneven when this video's edit is varied."""
    import variacao
    return CORTE_HOOK_S * variacao.jitter(.7, 1.45, "hook", i)


def edicao_do_video(pasta, work):
    """variacao.py draws this video's edit; the constants read at import are refreshed here."""
    global HOOK_MODO, CORTE_HOOK_S, VIDEO_PCT
    try:
        import variacao
        c = variacao.aplica(pasta, work, log=LOG)
    except Exception as e:                                            # noqa: BLE001 - the style as it is
        LOG(f"  edição variada: {type(e).__name__} {str(e)[:100]} — segue o estilo como está")
        return
    if not c:
        return
    HOOK_MODO = os.environ.get("DG_HOOK", "classico")
    CORTE_HOOK_S = {"impacto": 1.4, "cinema": 1.6, "rapida": 1.15, "longa": 4.0}.get(HOOK_MODO, c.get("corte_hook", 2.2))
    VIDEO_PCT = max(0, min(100, int(os.environ.get("DG_VIDEO_PCT", "100"))))


def escolhe_visual(bl, work):
    """DOCGERAL_TEMA=auto: the AI picks the look and the accent once (visual.json: a retry does not ask again) and they
    go into this process's environment, which the engine inherits. Without an answer: "grafite", its own accent."""
    if (os.environ.get("DOCGERAL_TEMA") or "").lower() != "auto":
        return
    f = work / "visual.json"
    d = {}
    if f.exists():
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            d = {}
    if not d:
        texto = " ".join(bl)
        trecho = texto[:1800] + (" [...] " + texto[len(texto) // 2:len(texto) // 2 + 900] if len(texto) > 2700 else "")
        obj, nota = llm.ask_json(VISUAL_REGRA + trecho, effort="low", timeout=180, tag="diretor_visual", tipo=dict,
                                 exige=lambda o: o.get("tema") in ("grafite", "dossie", "arquivo", "natureza", "ciencia"))
        d = {"tema": (obj or {}).get("tema") or "grafite", "cor": (obj or {}).get("cor") if (obj or {}).get("cor") in CORES else "",
             "porque": str((obj or {}).get("porque") or nota or "")[:80], "ia": bool(obj)}
        f.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.environ["DOCGERAL_TEMA"] = d["tema"]
    if d.get("cor"):
        os.environ["DOCGERAL_COR"] = CORES[d["cor"]]
    LOG(f"  visual: {d['tema']}" + (f", destaque {d['cor']}" if d.get("cor") else "") + (f" ({d['porque']})" if d.get("porque") else ""))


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


def _imgs_do_bloco(blk):
    """29/nov: os nomes de imagem que um bloco mostra (fundo, cortes e as imagens dentro do grafico)."""
    out = []

    def w(x):
        if isinstance(x, str) and x[:2] in ("c_", "q_", "r_"):
            out.append(x)
        elif isinstance(x, dict):
            for v in x.values():
                w(v)
        elif isinstance(x, (list, tuple)):
            for v in x:
                w(v)
    w(blk.get("img"))
    for it in blk.get("seq") or []:
        w(it.get("img"))
    w(blk.get("c"))
    return list(dict.fromkeys(out))


def poupa_imagens(B, desenhos, h, assuntos, img_dir, segundos, prontas=()):
    """24/dez (o aluno: video longo gera imagem demais e demora): acima de DG_POUPA_MIN (40) minutos, cerca de metade das
    imagens de IA. Sai variacao do mesmo assunto, que e trocada pela irma que esta ha mais tempo fora da tela. O que ja
    chegou e o hook ficam; cada assunto guarda pelo menos uma. DG_POUPA_IMAGENS=0 desliga."""
    if os.environ.get("DG_POUPA_IMAGENS") == "0" or segundos <= float(os.environ.get("DG_POUPA_MIN", "40") or 40) * 60:
        return B, desenhos

    def tema(n):
        a = n[2:]
        return a if a in assuntos else re.sub(r"_\d{1,2}$", "", a)

    def nomes(v):
        if isinstance(v, str):
            if v in desenhos:
                yield v
        elif isinstance(v, dict):
            for x in v.values():
                yield from nomes(x)
        elif isinstance(v, (list, tuple)):
            for x in v:
                yield from nomes(x)

    existe = lambda n: n in prontas or bool(img_dir) and (Path(img_dir) / f"{n}.png").exists()
    fixas = {n for b in B[:h] for n in nomes(b)} | {n for n in desenhos if existe(n)}
    # as que ficam vao para os assuntos que mais aparecem: ninguem repete muito mais que os outros
    usa = {}
    for b in B:
        for k in {tema(n) for n in nomes(b)}:
            usa[k] = usa.get(k, 0) + 1
    ficam, resto = {}, {}
    for n in sorted(desenhos, key=lambda n: (len(n), n)):
        (ficam if n in fixas else resto).setdefault(tema(n), []).append(n)
    for k, v in resto.items():
        if k not in ficam:
            ficam[k] = [v.pop(0)]
    alvo = (len(desenhos) + 1) // 2
    total = sum(len(v) for v in ficam.values())
    while total < alvo:
        podem = [k for k, v in resto.items() if v]
        if not podem:
            break
        k = max(podem, key=lambda k: (usa.get(k, 0) / len(ficam[k]), k))
        ficam[k].append(resto[k].pop(0))
        total += 1
    vivas = {n for v in ficam.values() for n in v}
    visto, usos = {}, {}

    def troca(v, i, no_bloco):
        if isinstance(v, str):
            if v not in desenhos:
                return v
            if v not in vivas:
                irmas = ficam[tema(v)]
                v = min(irmas, key=lambda n: (n in no_bloco, visto.get(n, -999), usos.get(n, 0), n))
            no_bloco.add(v)
            visto[v], usos[v] = i, usos.get(v, 0) + 1
            return v
        if isinstance(v, dict):
            return {k: troca(x, i, no_bloco) for k, x in v.items()}
        if isinstance(v, list):
            return [troca(x, i, no_bloco) for x in v]
        if isinstance(v, tuple):
            return tuple(troca(x, i, no_bloco) for x in v)
        return v

    novo = [troca(b, i, set()) for i, b in enumerate(B)]
    usadas = {n for b in novo for n in nomes(b)}
    saida = {n: d for n, d in desenhos.items() if n in usadas}
    LOG(f"  video longo ({segundos / 60:.0f} min): {len(saida)} imagens de IA em vez de {len(desenhos)}")
    return novo, saida


def montar(bl, blocos_ok, h, plano, shots, fotos, duracoes=None):
    """Footage first, then real photos and free stock, then stills of the subject's own footage, Codex last (none in
    no-AI mode); the hook as fast cuts with the strongest pictures."""
    livres = {}
    for s in shots:
        livres.setdefault(s["assunto"], []).append(s)
    for a in livres:
        livres[a].sort(key=lambda s: -s["nota"])
    abre = [bb["assunto"] for bb in blocos_ok[:3] if bb["k"] == "cena"] + [blocos_ok[h]["assunto"]]
    princ, gener = papeis(plano)                                      # 8/dez: food video in a city - the city is the setting
    cenario = [x for x in dict.fromkeys(abre) if len(livres.get(x, [])) >= 4 and x not in gener][:2]   # the film's place: its opening and
                                                                                    # title shots, never a side topic
    if princ:                                                         # 8/dez: the filler is the MAIN SUBJECT (the dishes), not
        cenario = (cenario + sorted((x for x in livres if x in princ and len(livres[x]) >= 4 and x not in cenario),   # the
                                    key=lambda x: -len(livres[x])))[:2]                                              # skyline
    desenhos, B, quadros = {}, [], _QUADROS
    quadros.clear()
    cota_v = [0, 0]                                                   # [blocos depois do hook, blocos com filmagem]

    def quer_video():                                                 # VIDEO_PCT: esta vez vai filmagem?
        cota_v[0] += 1
        return cota_v[1] < round(VIDEO_PCT * cota_v[0] / 100)

    usados_foto, usados_src, src_ant = {}, {}, [""]               # src_ant: the footage source of the block before
    usados_ia = {}                                                   # 29/nov: em quantos blocos cada imagem de IA ja entrou
    usos_img, ultimo_uso, uso_bloco, cur_i, em_hook = {}, {}, {}, [0], [False]   # 29/nov: toda imagem mostrada

    def pode(nome):
        """29/nov (o aluno: midia repetida e enjoativa, pior no inicio): uma imagem so volta se NAO apareceu no hook,
        nao apareceu nos ultimos REPETE_JANELA_S segundos e apareceu menos de REPETE_MAX vezes."""
        if not nome:
            return False
        if uso_bloco.get(nome) == cur_i[0]:
            return False                                             # nunca duas vezes no mesmo bloco
        if em_hook[0] and nome in usos_img:
            return False                                             # o hook nunca mostra nada duas vezes
        t = ultimo_uso.get(nome)
        if t is not None and agora[0] - t < REPETE_JANELA_S:
            return False
        return usos_img.get(nome, 0) < REPETE_MAX

    def registra(nome):
        if nome and uso_bloco.get(nome) != cur_i[0]:
            usos_img[nome] = usos_img.get(nome, 0) + 1
            uso_bloco[nome] = cur_i[0]
        if nome:
            ultimo_uso[nome] = agora[0]

    def _ia_nome(a, evita=()):
        """A variacao de IA do assunto menos usada (c_a, c_a_2 ... c_a_8), nunca uma de `evita`; cria o prompt dela."""
        if FICHA and PROM.mostra_pessoa(a, plano["assuntos"].get(a, {}), FICHA):   # 14/dez: pessoa real nunca vira IA
            reais = [n for k_, ns in (fotos or {}).items()
                     if PROM.mostra_pessoa(k_, plano["assuntos"].get(k_, {}), FICHA) for n in ns
                     if n not in evita and pode(n)]                  # 31/dez: uma foto so cobria metade do video
            if reais:                                                # a foto real dela menos usada, mesmo que volte
                nome = min(reais, key=lambda n: (uso_bloco.get(n) == cur_i[0], usos_img.get(n, 0), ultimo_uso.get(n, -1e9)))
                registra(nome)
                return nome
        base = plano["assuntos"].get(a, {}).get("codex") or plano["assuntos"].get(a, {}).get("desc") or a
        if FICHA and PROM.mostra_pessoa(a, plano["assuntos"].get(a, {}), FICHA):   # 21/dez: sem foto real, nunca um rosto inventado
            base += (" IMPORTANT: no recognizable real person and no face of the named person: show only hands, a silhouette seen "
                     "from behind, objects of the scene or the place itself.")
        sufs = [""] + [f"_{k}" for k in range(2, IA_VARIACOES + 1)]
        livres_ = [s_ for s_ in sufs if f"c_{a}{s_}" not in evita]
        if not livres_:
            return None
        suf = next((s_ for s_ in livres_ if usados_ia.get(f"c_{a}{s_}", 0) < IA_USO_MAX and pode(f"c_{a}{s_}")), None)
        if suf is None:                                              # nenhuma livre agora: a que esta ha mais tempo fora da tela
            suf = min(livres_, key=lambda s_: (usos_img.get(f"c_{a}{s_}", 0), ultimo_uso.get(f"c_{a}{s_}", -1e9)))
        nome = f"c_{a}{suf}"
        desenhos[nome] = base + VARIA.get(suf, " A different composition and framing of the same scene, another moment.")
        usados_ia[nome] = usados_ia.get(nome, 0) + 1
        registra(nome)
        return nome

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
            if nome != anterior and pode(nome):                    # 29/nov: antes ia ate 3x, sem olhar o hook nem a janela
                usados_foto[nome] = usados_foto.get(nome, 0) + 1
                registra(nome)
                return nome
        nome = still(a)                                                # a still of a shot nobody has shown yet
        if nome:
            return nome
        if FICHA and PROM.mostra_pessoa(a, plano["assuntos"].get(a, {}), FICHA):   # 31/dez: quadro de outra
            for x in sorted((x for x in livres if livres[x] and x != a             # filmagem DELA antes de repetir foto
                             and PROM.mostra_pessoa(x, plano["assuntos"].get(x, {}), FICHA)), key=lambda x: -len(livres[x])):
                nome = still(x)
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
        return _ia_nome(a, evita=(anterior,)) or f"c_{a}"             # 29/nov: variacao menos usada, nunca a anterior

    def codex_outro(a, ja):
        """Another Codex view of the subject (wider, then a close detail) that is not in `ja`; None in no-AI mode."""
        if SEM_IA:
            return None
        return _ia_nome(a, evita=set(ja))                             # 29/nov: a menos usada no video inteiro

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

    # Mac (14/nov): decide BEFORE building which graphics go back to footage, with the voice's real lengths. Two graphics
    # in a row held too long: the LESS important one goes (the loop below always dropped the second - the Black Death's
    # "millions died" counter fell behind a route map). A graphic too long for its kind goes first, so a pair is judged
    # on what is really left.
    blocos_ok = [dict(x) for x in blocos_ok]
    dur_de = lambda j: duracoes[j] if duracoes else len(bl[j].split()) / PALAVRAS_POR_S
    for j, x in enumerate(blocos_ok):
        if j > h and x["k"] == "p" and dur_de(j) > (ANIMADA_MAX_S if x["p"] in ANIMADAS else PECA_MAX_S) and \
                (x["p"] not in CLIPBG_OK or not any(livres.values())):
            blocos_ok[j]["k"] = "cena"
            LOG(f"  bloco {j}: {x['p']} com {dur_de(j):.1f} s é longo demais para gráfico parado: vira filmagem")
    for j in range(h + 2, len(blocos_ok)):
        x, y = blocos_ok[j - 1], blocos_ok[j]
        if x["k"] == "p" and y["k"] == "p" and dur_de(j - 1) + dur_de(j) > PAR_MAX_S:
            fora = min((j - 1, j), key=lambda q: (PRIORIDADE.get(blocos_ok[q]["p"], 1), -q))
            LOG(f"  blocos {j - 1}-{j}: 2 gráficos seguidos ({dur_de(j - 1) + dur_de(j):.0f} s); fica "
                f"{blocos_ok[(j - 1) if fora == j else j]['p']}, {blocos_ok[fora]['p']} vira filmagem")
            blocos_ok[fora]["k"] = "cena"
    ultimo = ""
    hook_fonte, hook_fotos = {}, set()                           # what the hook already showed
    blocos_src = {}                                                   # how many blocks each source video appeared in
    seg_ant = 99.0
    for i, (t, b) in enumerate(zip(bl, blocos_ok)):
        cur_i[0], em_hook[0] = i, i <= h
        if i:
            seg_ant = seg
        a, seg = b["assunto"], len(t.split()) / PALAVRAS_POR_S
        if duracoes:
            agora[0], seg = sum(duracoes[:i]), duracoes[i]            # the block's real start and length in the voice
        else:
            agora[0] += 0 if i == 0 else len(bl[i - 1].split()) / PALAVRAS_POR_S
        if i < h and b["k"] == "p" and seg > PECA_HOOK_MAX_S:
            b = dict(b, k="cena")                                     # a graphic held 10 s stalled the hook: fast cuts
        elif i > h and b["k"] == "p" and B and B[-1]["k"] == "p" and \
                (len(B) > 1 and B[-2]["k"] == "p" or seg_ant + seg > PAR_MAX_S):
            b = dict(b, k="cena")                                     # two graphics in a row held 19 s: the second is footage
            # (Mac 14/nov: a short pair - a ranking card then its map, ~3 s + 6 s - stays; three in a row never)
        elif i > h and b["k"] == "p" and seg > (ANIMADA_MAX_S if b["p"] in ANIMADAS else PECA_MAX_S) and \
                (b["p"] not in CLIPBG_OK or not any(livres.values())):
            b = dict(b, k="cena")                                     # a framed photo held 15 s read as stuck: cuts
        blk = {"k": b["k"], "t": t}
        if b.get("key"):
            blk["key"] = b["key"]
        import variacao
        if variacao.ed("movimentos") == "poucos" and variacao.jitter(0, 1, "move", i) > .35:
            b.pop("fx", None)                                         # this video moves the camera only now and then
        if os.environ.get("DG_MOVIMENTOS") == "0" and variacao.ed("movimentos") == "nenhum":
            b.pop("fx", None)
        if b.get("fx") and b["k"] == "cena" and i >= h and os.environ.get("DG_MOVIMENTOS") != "0":
            blk["fx"] = b["fx"]
        if b["k"] == "cena":
            if b.get("ver") and os.environ.get("DG_BATIDAS") != "0":  # Mac (14/nov): each named thing ON its word
                com_video = (i < h or quer_video()) and any(livres.get(v["assunto"]) for v in b["ver"])
                if com_video and i >= h:
                    cota_v[1] += 1
                itens, ja = [], set()
                pal = t.split()                                         # each beat lasts until the next beat's word
                pos = [next((k for k, w in enumerate(pal) if _norm(w) == _norm(v["diz"])), 0) for v in b["ver"]]
                pos = [0] + pos[1:] + [len(pal)]
                for q, v in enumerate(b["ver"]):
                    parte = max(1.5, seg * (pos[q + 1] - pos[q]) / max(1, len(pal)))
                    x, it = v["assunto"], None
                    if i < h and parte > corte_hook(i) * 1.5:        # Mac (14/nov): the hook's pace with the SAME
                        mais = max(1, min(4, round(parte / corte_hook(i))))   # thing (more shots / photos of it)
                        sub = []
                        for _ in range(mais):
                            cl = pega_shots(x, parte / mais + .3, 1) if com_video and livres.get(x) else []
                            if cl:
                                sub.append({"clip": cl})
                                usados_src[cl[0][0]] = usados_src.get(cl[0][0], 0) + 1
                                continue
                            nome = next((f for f in fotos.get(x, []) if f not in ja and f not in hook_fotos and pode(f)), None) \
                                or still(x) or codex_outro(x, ja | hook_fotos)
                            if not nome or nome in ja or nome in hook_fotos:
                                break                                 # nothing NEW of it: fewer cuts, never a repeat
                            ja.add(nome)
                            sub.append({"img": nome})
                        if sub:
                            sub[0]["diz"] = v["diz"]
                            for it2 in sub:
                                mostra(it2)
                            itens += sub
                            continue
                    if com_video and livres.get(x):
                        cl = pega_shots(x, parte + .4, 2 if parte > 5 else 1)
                        if cl:
                            it = {"clip": cl}
                            for c in cl:
                                usados_src[c[0]] = usados_src.get(c[0], 0) + 1
                    if not it:
                        nome = imagem(x, ultimo)
                        if i < h and (nome in hook_fotos or nome in ja):   # the hook never shows a picture twice
                            nome = next((f for f in fotos.get(x, []) if f not in ja and f not in hook_fotos and pode(f)), None) \
                                or still(x) or codex_outro(x, ja | hook_fotos) or nome
                        if nome in ja:
                            nome = imagem(x, nome)
                        if nome in ja:
                            nome = codex_outro(x, ja) or nome
                        ja.add(nome)
                        it = {"img": nome}
                    it["diz"] = v["diz"]
                    if i >= h:
                        it["som"] = None                                  # the hook keeps its swish on every cut
                    mostra(it)
                    itens.append(it)
                blk["seq"] = itens
                blk["batidas"] = True
                abre = itens[0]
                blk["img"] = fundo_de(abre["clip"][0]) if abre.get("clip") else abre["img"]
                if i < h:
                    hook_fotos.update(it["img"] for it in itens if it.get("img"))
            elif i < h:                                                 # the hook: a new picture every ~2.2 s
                seg_real = duracoes[i] if duracoes else len(t.split()) / PALAVRAS_POR_S
                n = max(2, min(12, math.ceil(seg_real / corte_hook(i))))  # the block's real length, not its word count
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
                           if nome not in hook_fotos and not ja_visto({"img": nome}, 999) and pode(nome)][:3]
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
                do_hook = [] if os.environ.get("DG_HOOK_MISTURA") != "1" else \
                    [x for x in dict.fromkeys(bb["assunto"] for bb in blocos_ok[:h + 1]) if x != a]
                # Mac (14/nov): the other hook subjects' shots and "the film's best footage" as filler put the rugby team on
                # "one of the greatest survival stories" - the hook now shows only what its sentence is about
                for x in list(cenario) + do_hook:                       # the film's place, the other hook subjects' good
                    while len(seq) + len(extra) < n:                    # shots (they keep 3 for their own blocks)
                        c = toma(x, 3, 0 if x in cenario else 2)
                        if not c:
                            break
                        extra.append(c)
                for x in do_hook:                                       # their real photos
                    for nome in [f for f in fotos.get(x, []) if f not in hook_fotos and not ja_visto({"img": f}, 999) and pode(f)][:2]:
                        if len(seq) + len(extra) < n and {"img": nome} not in seq + extra:
                            extra.append({"img": nome})
                while os.environ.get("DG_HOOK_MISTURA") == "1" and len(seq) + len(extra) < n:   # a teaser (off)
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
                cl = pega_shots(a, seg) if quer_video() else []
                if cl:
                    cota_v[1] += 1
                if not cl and SEM_IA and not fotos.get(a) and VIDEO_PCT >= 100:                 # no AI: the film's other footage, rotating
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
            if b["p"] in CLIPBG_OK and any(livres.values()) and (i < h or quer_video()):   # over footage: the
                cl = pega_shots(a, seg) if livres.get(a) else []       # subject's, else the film's main place (a
                for x in cenario:                                       # graphic on a still photo read as stuck)
                    if not cl and livres.get(x) and blocos_src.get(livres[x][0]["src"], 0) < 3:
                        cl = pega_shots(x, seg)
                for x in sorted((x for x in livres if livres[x] and x != a and blocos_src.get(livres[x][0]["src"], 0) < 3
                                 and x not in gener),                  # 8/dez: never the setting city's drone as filler
                                key=lambda x: (x not in princ, usados_src.get(livres[x][0]["src"], 0), -livres[x][0]["nota"])):   # (the best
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
                    if i >= h:
                        cota_v[1] += 1
                    for c in cl:
                        usados_src[c[0]] = usados_src.get(c[0], 0) + 1
                        mostra({"clip": [c]})
        for nm in _imgs_do_bloco(blk):                                # 29/nov: tudo o que o bloco mostra conta como visto
            registra(nm)
        B.append(blk)
        for src in {c[0] for c in blk.get("clip") or []} | {it["clip"][0][0] for it in blk.get("seq") or [] if it.get("clip")}:
            blocos_src[src] = blocos_src.get(src, 0) + 1                # one source in 3 blocks: no more as a reinforcement
        prox = (blk.get("clip") or [None])[0] or next((it["clip"][0] for it in blk.get("seq") or [] if it.get("clip")), None)
        src_ant[0] = prox[0] if prox else ""                           # what the next block must not repeat
    B[0]["sons"] = [(0.02, "hit")]
    B[h - 1]["sons"] = [(-1.8, "riser")]
    alvo_t = h - 1 if (B[h].get("k") != "cena" and h >= 1) else h        # a graphic on the hook's end: the title closes
    B[alvo_t]["titulo"] = (plano.get("titulo") or "").upper(), (plano.get("sub") or "").upper()   # the block before it
    if alvo_t != h:
        B[alvo_t]["titulo_fim"] = True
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
        _ff(["ffmpeg", "-v", "error", "-y", "-ss", f"{s['ss'] + s['len'] / 2:.2f}", "-i", str(CLIPS / f"{s['src']}.mp4"),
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


def _tema_do_motor():
    """O visual que vai para o render: qualquer um que o motor conheça (24/dez: a lista fixa daqui não tinha "antigo" nem
    "casofile", e esses vídeos saíam coloridos, no visual Dia)."""
    import doc_pecas
    t = os.environ.get("DOCGERAL_TEMA") or ""
    return t if t in doc_pecas.THEMES else "dia"


def _env_motor(slug, a, roteiro):
    _, work, job = base.projeto(slug)
    e = dict(os.environ, MOTOR_JOB=str(job), MOTOR_ROTEIRO=str(roteiro), MOTOR_OUT=str(Path(a.out) if a.out else
             base.projeto(slug)[0] / f"{slug}.mp4"), CADERNO_VOZ=a.voz, CADERNO_LANG=a.lang,
             DOCGERAL_TEMA=_tema_do_motor(),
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


def herda_imagens(plano, img_dir, pai):
    """Filho herda do pai: as imagens de IA do video pai cujo assunto este plano tambem usa entram prontas (nao se gera de novo)."""
    if not pai:
        return
    try:
        ia = base.HERDEIROS / pai / "ia"
        if not ia.is_dir():
            LOG(f"  herança: o vídeo pai ({pai}) não deixou imagens guardadas; tudo certo, as imagens saem normalmente")
            return
        img_dir.mkdir(parents=True, exist_ok=True)
        n = 0
        for f in sorted(ia.glob("c_*.png")):
            m = re.match(r"^c_(.+?)(?:_\d+)?\.png$", f.name)
            aid = m.group(1) if m else ""
            if (aid in plano["assuntos"] or f.stem[2:] in plano["assuntos"]) and not (img_dir / f.name).exists():
                shutil.copyfile(f, img_dir / f.name)
                n += 1
        LOG(f"  herança do vídeo pai ({pai}): {n} imagens de IA herdadas, sem gerar de novo")
    except Exception as e:                                       # noqa: BLE001 - herdar nunca derruba o video
        LOG(f"  herança: {type(e).__name__}: {str(e)[:100]}")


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
            try:
                import gerador_imagens as gerador                    # the style's image queue (Flow and/or Codex)
            except Exception:                                        # noqa: BLE001
                import codex_img as gerador
            import doc_engine
            jobs = [(f"c_{x}", doc_engine.STYLE + (plano["assuntos"][x].get("codex") or plano["assuntos"][x]["desc"]),
                     img_dir / f"c_{x}.png") for x in certos]
            gerador.gen_many(jobs, workers=8, ref=None,
                             log=lambda m: LOG("  [cedo]" + m) if re.search(r"rajada|aceita|pronta|parou|FALHOU|⛔|ritmo", m) else None)
        except Exception as e:                                       # noqa: BLE001 - the engine draws what is missing
            LOG(f"  codex cedo: {type(e).__name__}: {str(e)[:120]}")
        finally:
            (img_dir / "_cedo_fim").write_text("1", encoding="utf-8")
    th = threading.Thread(target=vai, daemon=True)
    th.start()
    LOG(f"  imagens cedo: {len(certos)} imagens de IA começaram junto com os downloads")
    return th


# ── main ──────────────────────────────────────────────────────────────────────────────────────────────
def main():
    global DICAS_EX
    if sys.platform == "darwin" and os.environ.get("DG_PRIORIDADE_BAIXA", "1") != "0":   # Mac 14/nov: see motor.main
        try:
            os.nice(8)
        except OSError:
            pass
    ap = argparse.ArgumentParser()
    ap.add_argument("txt")
    ap.add_argument("--slug", required=True)
    ap.add_argument("--herda", default="", help="slug of the PARENT video (this one is its adaptation): its subjects and AI pictures are inherited")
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
    global SEM_IA, LANG
    LANG = (a.lang or "en").lower()
    SEM_IA = a.sem_ia
    t_all = time.time()
    tempos = {}
    pasta, work, job = base.projeto(a.slug)
    work.mkdir(parents=True, exist_ok=True)
    if a.herda:
        try:
            pl_pai = json.loads((base.PROJETOS / a.herda / "diretor" / "plano_ia.json").read_text(encoding="utf-8"))
            PAI.update({k: (v or {}).get("desc", "") for k, v in (pl_pai.get("assuntos") or {}).items()})
            LOG(f"  herança: vídeo pai {a.herda} ({len(PAI)} assuntos)")
        except Exception as e:                                   # noqa: BLE001
            LOG(f"  herança: sem plano do pai ({type(e).__name__})")
    os.environ["ESP_MOTORES_DIR"] = str(work)                        # the engines' log of who answered goes with the video
    img_dir = job / "img"
    global IMG_DIR
    IMG_DIR = img_dir
    if os.environ.get("DG_PROMESSA", "1") != "0":                    # 26/nov: title + description -> the b-roll's promise
        try:
            FICHA.clear()
            FICHA.update(PROM.ficha(work, base.RAIZ, lambda pr: llm.ask_json(
                pr, effort="low", timeout=180, tag="promessa", tipo=dict, exige=lambda o: bool(o))[0], log=LOG))
        except Exception as e:                                        # noqa: BLE001 - blindagem: no promise, as before
            FICHA.clear()
            LOG(f"  promessa: {type(e).__name__} {str(e)[:100]} — segue como antes")
    edicao_do_video(Path(a.txt).parent, work)      # 31/dez: a different edit every video, inside the same style
    texto, notas = tira_notas(Path(a.txt).read_text(encoding="utf-8"))
    bl = blocos(texto, *tamanho_bloco(work))
    NOTAS.clear()
    NOTAS.update(notas_nos_blocos(notas, bl))
    if NOTAS:
        (work / "notas.json").write_text(json.dumps({str(k): v for k, v in NOTAS.items()}, ensure_ascii=False, indent=1),
                                         encoding="utf-8")
        LOG(f"  notas de direção: {sum(len(v) for v in NOTAS.values())} (não são narradas)")
    etapa("blocos", n=len(bl), palavras=len(texto.split()), min=round(len(texto.split()) / PALAVRAS_POR_S / 60, 1))
    LOG(f"1 blocos: {len(bl)} ({len(texto.split())} palavras, ~{len(texto.split()) / PALAVRAS_POR_S / 60:.1f} min)")
    pv = voz_ja(a.slug, bl, a, work) if a.rodar else None
    if pv:
        LOG("  voz: o Fish começou junto com o plano")
    etapa("plano")
    t0 = time.time()
    # Mac (17/nov): largada imediata no segundo zero (a voz roda em paralelo sem segurar o plano!).
    # Se a voz já estava pronta de antes (words.json existe), carrega os tempos exatos em 0s; só espera a voz se DG_ESPERA_VOZ=1.
    ja_tem_voz = (Path(job) / "words.json").exists()
    if fila_diretor() and (ja_tem_voz or os.environ.get("DG_ESPERA_VOZ", "0") == "1"):
        t_v = time.time()
        try:
            dv = duracoes_da_voz(job, bl, None if ja_tem_voz else pv) if (ja_tem_voz or pv) else None
        except Exception:                                             # noqa: BLE001 - plans with the word counts
            dv = None
        if dv:
            DURACOES[:] = dv
            LOG(f"  narração pronta em {time.time() - t_v:.0f} s: o plano vai com o tempo real de cada frase")
    usa_subagentes = bool(fila_diretor() and len(bl) > 75 and os.environ.get("DG_SUBAGENTES", "1") != "0")
    kit_f = work / "kit.json"
    if arte_ligada() and (kit_f.exists() or (work / "kit_bruto.json").exists() or not fila_diretor()):
        try:                                                          # a kept kit, or the separate call when DeepSeek directs
            kit_visual(bl, work)
        except Exception as e:                                        # noqa: BLE001 - the presets alone, as before
            LOG(f"  diretor de arte: {type(e).__name__} {str(e)[:120]} — segue só com os presets")
    if not usa_subagentes and arte_ligada() and fila_diretor() and not os.environ.get("DG_KIT") and "K90" not in AUTO:
        AUTO.append("K90")                                            # the kit comes inside the single-call plan (short videos)
        DICAS["K90"] = ("YOUR OWN components (see YOUR OWN MOTION DESIGN below): c = {\"comp\": \"<name of one of your "
                        "components>\", <its params>}; texto/numero params from THIS block's words, img = \"@<subject>\"")
    tempos["2_kit"] = round(time.time() - t0)
    plano = planejar(bl, work)
    tempos["2_plano"] = round(time.time() - t0)
    _, DICAS_EX = catalogo()
    paragrafos = inicios_de_paragrafo(texto, bl)
    try:                                                              # 18/nov: todo texto de tela no idioma do video (uma chamada barata)
        import tela_idioma
        if LANG[:2] and tela_idioma.traduz_plano(
                plano, texto, LANG[:2], NOMES_LANG.get(LANG[:2], LANG),
                lambda pr: llm.ask_json(pr, effort="low", timeout=300, tag="traduz_tela", tipo=dict,
                                        exige=lambda o: isinstance(o.get("t"), dict))[0], log=LOG):
            (work / "plano_ia.json").write_text(json.dumps(plano, ensure_ascii=False, indent=1), encoding="utf-8")
        elif plano.get("tela_idioma") == LANG[:2]:
            (work / "plano_ia.json").write_text(json.dumps(plano, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception as e:                                            # noqa: BLE001
        LOG(f"  idioma da tela: {type(e).__name__} {str(e)[:120]} — confira o idioma depois")
    presenca_da_pessoa(plano, bl)
    blocos_ok, h, avisos = conferir(plano, bl, DICAS_EX, paragrafos)
    try:
        if corrige_pecas(plano, bl, avisos, work, fila_diretor()):   # Mac (13/nov): call 2, only when needed
            presenca_da_pessoa(plano, bl)
            blocos_ok, h, avisos = conferir(plano, bl, DICAS_EX, paragrafos)
    except Exception as e:                                            # noqa: BLE001 - the plan as it was
        LOG(f"  conferência pelo diretor: {type(e).__name__} — segue o plano como estava")
    for x in avisos:
        LOG("  conferência: " + x)
    n_p = sum(b["k"] == "p" for b in blocos_ok)
    LOG(f"2 plano: {n_p} peças, {len(bl) - n_p} cenas, {len(plano['assuntos'])} assuntos; hook até o bloco {h} "
        f"(~{sum(len(t.split()) for t in bl[:h]) / PALAVRAS_POR_S:.0f} s); título: {plano.get('titulo')} / {plano.get('sub')}")
    etapa("busca", cenas=len(blocos_ok))

    def visual():
        try:
            escolhe_visual(bl, work)                                  # Mac (13/nov): "Automático" picks look + accent
        except Exception as e:                                        # noqa: BLE001
            LOG(f"  visual: {type(e).__name__} — segue no visual Dia")
            os.environ["DOCGERAL_TEMA"] = "dia"
    ex_m = ThreadPoolExecutor(3)                                      # the hook's headlines (option) beside the search
    fut_v = ex_m.submit(visual)                                       # Mac (14/nov): the look too (it was waited for)
    fut_m = ex_m.submit(manchetes_do_hook, bl, h, work, [b.get("k") for b in blocos_ok])
    fut_e = ex_m.submit(efeitos_da_narrativa, bl, h, work, paragrafos) \
        if (os.environ.get("DG_EFEITOS") or "").strip().lower() == "narrativa" else None   # the film effects' cues
    t0 = time.time()
    with ThreadPoolExecutor(2) as ex_b:                               # Mac (14/nov): videos and photos searched together
        f_vid = ex_b.submit(lambda: buscar_videos(plano, blocos_ok, h, work, youtube=a.youtube) if a.youtube or EST.ligado() else {})
        f_fot = ex_b.submit(lambda: buscar_fotos(plano, blocos_ok, h, work, reais=a.fotos) if a.fotos or EST.ligado() else {})
        videos, cands = f_vid.result(), f_fot.result()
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
    herda_imagens(plano, img_dir, a.herda)
    prim_img = (os.environ.get("DG_FILA_IMAGEM") or "").split(",")[0].strip().lower()
    usa_dp = prim_img == "dp"
    # Mac (17/nov): com DarkPlanner assistido ligado, NÃO manda prompts parciais cedo! Aguarda fechar TODAS as escolhas de
    # vídeo/foto em montar() para mandar 100% dos prompts do projeto juntos de uma única vez só no DarkPlanner.
    if usa_dp and a.rodar and not SEM_IA:
        for f in (img_dir / "_cedo.json", img_dir / "_cedo_fim"):
            f.unlink(missing_ok=True)
        LOG("  imagens: DarkPlanner ativo — aguardando fechar toda a seleção do vídeo para entregar todos os prompts de uma só vez")
    cx = codex_cedo(plano, blocos_ok, img_dir, videos, cands) if (a.rodar and not SEM_IA and not usa_dp) else None
    if SEM_IA:                                                        # an early list of an older attempt never counts
        for f in (img_dir / "_cedo.json", img_dir / "_cedo_fim"):
            f.unlink(missing_ok=True)
    img_dir.mkdir(parents=True, exist_ok=True)
    t_fotos = time.time()
    ex_fotos = ThreadPoolExecutor(1)                                    # the photos are chosen while the videos download
    fut_fotos = ex_fotos.submit(escolher_fotos, cands, plano, work, img_dir)
    etapa("downloads", videos=len(videos), fotos=sum(len(v) for v in cands.values()))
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
    # Mac (14/nov): a conveyor - every video is analysed the moment ITS download ends, while the others still download
    # (it was: all downloads, then all analyses). The same 6 at a time, the same AI calls.
    def baixa_e_olha(kv):
        g = (kv[1].get("assunto") or kv[0], kv[1]["id"], baixar_video(kv[1]["id"], dur=kv[1].get("dur") or 0, item=kv[1]))
        return g, tomadas_de(g)
    got = []
    etapa("escolha", videos=len(videos))
    with ThreadPoolExecutor(T_BAIXA) as ex:
        for g, kept in ex.map(baixa_e_olha, videos.items()):
            got.append(g)
            shots += kept
    tempos["4_baixar_e_olhar"] = round(time.time() - t0)
    LOG(f"4 vídeos: {sum(1 for g in got if g[2])} de {len(got)} baixados e olhados ({tempos['4_baixar_e_olhar']} s)")
    yt_ = [g for g in got if not str(g[1]).startswith(("px_", "pb_"))]           # 14/dez: YouTube pediu "nao sou robo" e o
    if len(yt_) >= 3 and not any(g[2] for g in yt_) and os.environ.get("DG_SEM_YOUTUBE_SEGUE") != "1":   # video saia so com banco
        ex_fotos.shutdown(wait=False)
        LOG(f"⛔ PAROU: o YouTube recusou os {len(yt_)} vídeos deste filme (bloqueio \"confirme que você não é um robô\"). "
            "Sem eles não há cena real da pessoa nem do lugar. Espere algumas horas (ou troque de internet) e clique Continuar.")
        import youtube_conta
        youtube_conta.bloqueou(Path(job).parent.name, len(yt_))
        raise SystemExit(5)
    fotos = fut_fotos.result()
    ex_fotos.shutdown()
    tempos["5_fotos_total"] = round(time.time() - t_fotos)
    fut_v.result()                                                    # the look (asked beside the search)
    duracoes = duracoes_da_voz(job, bl, pv) if pv or (Path(job) / "words.json").exists() else None
    B, desenhos, quadros = montar(bl, blocos_ok, h, plano, shots, fotos, duracoes)
    try:
        B, desenhos = poupa_imagens(B, desenhos, h, plano.get("assuntos") or {}, img_dir,
                                    sum(duracoes) if duracoes else sum(len(x.split()) for x in bl) / PALAVRAS_POR_S)
    except Exception as e:                                           # noqa: BLE001 - saving is a bonus, never fatal
        LOG(f"  economia de imagens: {type(e).__name__} {str(e)[:100]}")
    if (os.environ.get("DOCGERAL_TEMA") or "").lower() == "casofile" and len(B) == len(bl):
        import doc_pecas9
        doc_pecas9.marca(B, bl)                    # Mac 14/dez: captions, years, figures and frames, from the words (no AI)
    if (os.environ.get("DOCGERAL_TEMA") or "").lower() == "antigo" and len(B) == len(bl):
        import doc_pecas10
        try:                                       # Mac 24/dez: transcription context + the spotlight on the photos
            doc_pecas10.prepara(B, bl, img_dir, work, LOG)
        except Exception as e:                     # noqa: BLE001
            LOG(f"  visual Arquivo Antigo: sem a luz nas fotos ({str(e)[:100]})")
    if FICHA:                                                        # 26/nov: how much of the film shows what the title promised
        try:
            ids_lugar = {v["id"] for v in videos.values() if v.get("trava")}
            fotos_lugar = {n for a_, ns in (fotos or {}).items() if PROM.trava(a_, plano["assuntos"].get(a_, {}), FICHA) for n in ns}
            fotos_lugar |= {n for n, q in (quadros or {}).items() if q.get("src") in ids_lugar}
            if ids_lugar or fotos_lugar or (FICHA.get("lugar")):
                cob = PROM.cobertura(B, duracoes, bl, ids_lugar, fotos_lugar, h, PALAVRAS_POR_S)
                nome = (FICHA.get("lugar") or {}).get("nome") or FICHA.get("titulo") or "a promessa"
                (work / "promessa_cobertura.json").write_text(json.dumps(dict(cob, lugar=nome, videos_do_lugar=sorted(ids_lugar)),
                                                                         ensure_ascii=False, indent=1), encoding="utf-8")
                minimo = int(os.environ.get("DG_PROMESSA_MIN", "30") or 30)
                LOG(f"  promessa: {cob['total']}% do vídeo e {cob['hook']}% do hook mostram {nome} de verdade "
                    f"({len(ids_lugar)} vídeos do lugar, {len(fotos_lugar)} fotos/quadros)"
                    + (f" ⚠ abaixo de {minimo}%: pouca filmagem real de {nome} foi achada" if cob["total"] < minimo else ""))
        except Exception as e:                                        # noqa: BLE001 - a report only: never fatal
            LOG(f"  promessa: conferência {type(e).__name__} {str(e)[:100]}")
        try:                                                          # 8/dez: food in a city - how much shows the FOOD
            princ, gener = papeis(plano)
            if princ:
                def de(conj):
                    ids = {v["id"] for v in videos.values() if v.get("assunto") in conj}
                    imgs = {n for a_, ns in (fotos or {}).items() if a_ in conj for n in ns}
                    imgs |= {n for n, q in (quadros or {}).items() if q.get("src") in ids}
                    imgs |= {n for n in desenhos if any(n == f"c_{a_}" or n.startswith(f"c_{a_}_") for a_ in conj)}
                    return PROM.cobertura(B, duracoes, bl, ids, imgs, h, PALAVRAS_POR_S)
                cp, cg = de(princ), de(gener)
                (work / "assunto_cobertura.json").write_text(json.dumps(
                    {"assunto": FICHA.get("assunto_principal"), "principal": cp, "cidade_generica": cg,
                     "assuntos_principais": sorted(princ), "cidade": sorted(gener)}, ensure_ascii=False, indent=1), encoding="utf-8")
                LOG(f"  assunto principal: {cp['total']}% das cenas e {cp['hook']}% do hook mostram "
                    f"{FICHA.get('assunto_principal')}; cidade genérica (drone, skyline, passeio): {cg['total']}%")
                if PROM.protagonista(FICHA) and cp["total"] < int(os.environ.get("DG_PESSOA_MIN", "45") or 45):
                    LOG(f"  ⚠ pouca imagem real da pessoa do título: só {cp['total']}% das cenas mostram {PROM.protagonista(FICHA)[0]} "
                        f"(o resto é cenário, gráfico ou imagem sem rosto)")
        except Exception as e:                                        # noqa: BLE001 - a report only: never fatal
            LOG(f"  assunto principal: conferência {type(e).__name__} {str(e)[:100]}")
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
    if HOOK_MODO in ("manchetes", "impacto") and h < len(B):
        B[h]["titulo_estilo"] = "manchete"
    if HOOK_MODO == "foto" and B:                    # 31/dez: the first picture as a print that grows to full screen
        B[0]["abertura"] = "foto"
    if HOOK_MODO == "pergunta":                      # 31/dez: the hook's spoken question, big over the picture
        for i in range(min(h, len(B))):
            if "?" in bl[i] and B[i].get("k") == "cena":
                B[i]["abertura"] = "pergunta"
                break
    if HOOK_MODO == "cinema":                        # Mac (14/nov): the hook SHOWS - pictures only, punch on every cut
        for b in B[:h]:
            b["sem_legenda"] = True
            if b.get("seq"):
                b["punch_cortes"] = True
        if h < len(B):
            B[h]["titulo_fim"] = B[h].get("titulo_fim", False)
    if HOOK_MODO == "impacto" and B:                 # Mac (14/nov): the first sentence on black, then flash cuts
        B[0]["abertura"] = "impacto"
        for b in B[:h]:
            if b.get("seq"):
                b["flash_cortes"] = True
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
    try:                                                              # 21/nov: auditoria sem IA das fontes de filmagem
        import auditoria
        try:                                                          # 26/nov: a promised place's own footage is allowed
            ok_lugar = {(str(v.get("canal") or ""), str(v.get("titulo") or "")) for v in json.loads(
                (work / "busca_yt.json").read_text(encoding="utf-8")).values() if v.get("trava")}
        except (OSError, ValueError):
            ok_lugar = set()
        tit_lugar = {x[1] for x in ok_lugar}
        auditoria.auditar(a.slug, work, CLIPS, lambda c, t: fonte_livre(c, t) or t in tit_lugar, log=LOG)
    except Exception as e:                                            # noqa: BLE001
        LOG(f"  auditoria: {type(e).__name__} {str(e)[:100]}")
    tempos["TOTAL"] = round(time.time() - t_all)
    (work / "tempos.json").write_text(json.dumps(tempos, indent=1), encoding="utf-8")
    (pasta / "creditos.txt").write_text((img_dir / "creditos.txt").read_text(encoding="utf-8")
                                        if (img_dir / "creditos.txt").exists() else "", encoding="utf-8")
    LOG(f"8 vídeo: {'pronto' if r.returncode == 0 else 'FALHOU'} — motor {tempos['8_motor']} s; TOTAL {tempos['TOTAL'] / 60:.1f} min")
    if r.returncode == 4:                                             # 28/nov: parou porque faltaram imagens de IA
        try:
            fm = json.loads((job / "FALTAM_IMAGENS.json").read_text(encoding="utf-8"))
            LOG(f"⛔ PAROU: faltam {len(fm.get('faltam') or [])} imagens de IA (DarkPlanner/Flow). Nada foi trocado por outra imagem. "
                f"{fm.get('blocos_prontos', 0)} blocos já prontos ficam guardados. Termine as imagens no DarkPlanner "
                f"(ou logue o Flow em Configurações › Contas do Flow) e clique Continuar.")
        except (OSError, ValueError):
            LOG("⛔ PAROU: faltaram imagens de IA. Termine as imagens e clique Continuar.")
    # (v21 cleaned the work files here, before the studio checked the MP4; here the studio's delivery cleans them AFTER the
    # MP4 is checked and delivered - estudio/entrega.py - and only when the style's "limpar" option is on)
    etapa("pronto" if r.returncode == 0 else "falhou", total_s=tempos["TOTAL"])
    sys.exit(r.returncode)


if __name__ == "__main__":
    main()
