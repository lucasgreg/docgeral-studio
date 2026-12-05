# -*- coding: utf-8 -*-
# REVISOR DO DOC GERAL — the finished video looked at by the AI, in sheets, and the broken blocks fixed and rendered again.
#   1 two frames of every block (a quarter and three quarters in) -> sheets of 12 blocks
#   2 the AI looks at the sheets side by side and lists the blocks with a problem:
#       alheio   text or graphics that are not ours (TV news banners, "BREAKING NEWS", channel logos, burned-in subtitles)
#       cortado  our own text cut off at the frame's edge or overflowing its box
#       preto    black, blank or broken frames
#   3 fixes in the roteiro: a footage source with foreign text is banned from the whole video (the blocks that used it fall
#     back to their photo / Codex picture); a piece whose text overflows becomes a plain scene of its picture; a black
#     block gets another picture
#   4 only those blocks are rendered again (CADERNO_SO_BLOCOS), then the join and the music
# Opt-in in the studio ("Revisão automática", +5 to 10 min): the director calls revisar_e_refazer() after the video.
import argparse
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
import base  # noqa: E402
import diretor as D  # noqa: E402  (its AI layer, sheets and engine settings)
import llm  # noqa: E402  (engine queue with Ollama first for vision)

PEDIDO = ("These are frames from a documentary video: two frames per block, the block number in yellow. OUR OWN graphics "
          "are fine: clean white captions at the bottom, titled boxes, counters, labels, bullet lists, maps, timelines, "
          "cards, framed photos, a title card. Find the blocks with a PROBLEM:\n"
          "  \"logo\"    a SMALL channel logo or watermark sitting in one corner — say which corner in \"canto\": "
          "\"top-left\" | \"top-right\" | \"bottom-left\" | \"bottom-right\";\n"
          "  \"alheio\"  other text or graphics that are NOT ours: TV news banners or tickers, 'BREAKING NEWS', burned-in "
          "subtitles in any language, big titles, a website or phone screenshot;\n"
          "  \"cortado\" our own text cut off at the frame's edge or spilling out of its box;\n"
          "  \"preto\"   black, blank or broken frames.\n"
          "Answer ONE JSON array: [{\"bloco\": <number>, \"problema\": \"logo\" | \"alheio\" | \"cortado\" | \"preto\", "
          "\"canto\": \"<only for logo>\", \"nota\": \"<a few words>\"}] — [] when every block is fine.")


def _seg(job, i, b):
    """The block's rendered segment (the engine may have turned a broken piece into a scene)."""
    cands = [job / "seg" / f"{i:02d}_{b['k']}.mp4", job / "seg" / f"{i:02d}_cena.mp4", job / "seg" / f"{i:02d}_p.mp4"]
    cands = [c for c in cands if c.exists()]
    return max(cands, key=lambda c: c.stat().st_mtime) if cands else None


def folhas(job, B, pasta, por=12):
    """Two frames of every block (25 % and 75 % in) on sheets of `por` blocks: [(sheet, [block numbers])]."""
    from PIL import Image, ImageDraw, ImageFont
    pasta.mkdir(parents=True, exist_ok=True)

    def quadros(i):
        p = _seg(job, i, B[i])
        if not p:
            return i, []
        d = D._dur(p)
        out = []
        for k, frac in enumerate((.25, .75)):
            f = pasta / f"_{i:03d}_{k}.jpg"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{d * frac:.2f}", "-i", str(p), "-frames:v", "1",
                            "-vf", "scale=320:180", str(f)], check=False)
            if f.exists():
                out.append(f)
        return i, out
    with ThreadPoolExecutor(8) as ex:
        qs = dict(ex.map(quadros, range(len(B))))
    F = ImageFont.truetype(D.FONT, 22)
    res = []
    for s in range(0, len(B), por):
        grupo = list(range(s, min(len(B), s + por)))
        S = Image.new("RGB", (3 * 660, ((len(grupo) + 2) // 3) * 214), "#111")
        dr = ImageDraw.Draw(S)
        for j, i in enumerate(grupo):
            x, y = (j % 3) * 660, (j // 3) * 214
            dr.text((x + 6, y + 4), f"#{i}", fill="#ffd400", font=F)
            for k, f in enumerate(qs.get(i, [])):
                S.paste(Image.open(f).convert("RGB"), (x + k * 322, y + 30))
                f.unlink(missing_ok=True)
        out = pasta / f"revisao_{s:03d}.jpg"
        S.save(out, quality=82)
        res.append((out, grupo))
    return res


def revisar(slug, work, job):
    """The AI's list of problem blocks: {block: (problem, note)}."""
    B = json.loads((work / "roteiro.json").read_text(encoding="utf-8"))["B"]
    fs = folhas(job, B, work / "revisao")

    def olha(item):
        folha, grupo = item
        # Use llm.ask_vision directly with the vision queue (Ollama first, local, free)
        txt = llm.ask_vision([str(folha)], PEDIDO, effort="low", timeout=300, tag=f"revisor_{folha.stem}")
        obj = llm.acha_json(txt, list) or []
        return [(int(o["bloco"]), str(o.get("problema") or ""), (str(o.get("canto") or ""), str(o.get("nota") or "")))
                for o in obj if isinstance(o, dict) and str(o.get("bloco", "")).isdigit() and int(o["bloco"]) in grupo]
    with ThreadPoolExecutor(4) as ex:
        achados = [x for lst in ex.map(olha, fs) for x in lst]
    return {i: (p, n) for i, p, n in achados if p in ("logo", "alheio", "cortado", "preto")}


def _fontes(b):
    srcs = [s[0] for s in b.get("clip") or []]
    for it in b.get("seq") or []:
        srcs += [s[0] for s in it.get("clip") or []]
    return set(srcs)


def consertar(work, problemas):
    """The fixes, written into roteiro.json (the old one kept as roteiro_antes_revisao.json): the blocks to render again."""
    f = work / "roteiro.json"
    R = json.loads(f.read_text(encoding="utf-8"))
    (work / "roteiro_antes_revisao.json").write_text(json.dumps(R, ensure_ascii=False, indent=1), encoding="utf-8")
    B, DES = R["B"], R["DESENHOS"]
    banidos, cortes = set(), {}
    for i, (p, (canto, _)) in problemas.items():
        if p == "alheio" or (p == "cortado" and B[i]["k"] == "cena"):  # a banner or subtitles (a scene has no text of
            banidos |= _fontes(B[i])                                   # ours to be cut): that source leaves the video
        elif p == "logo" and canto in D.LOGO_CROP:                     # a corner watermark: that source is cropped instead
            for src in _fontes(B[i]):
                cortes.setdefault(src, D.LOGO_CROP[canto])
    mexidos = set()

    def corta(shot):
        s = list(shot) + [""] * (4 - len(shot))
        c = cortes.get(s[0])
        if c and c not in s[3]:
            s[3] = ",".join(x for x in (s[3], c) if x)
        return s
    for i, b in enumerate(B):                                          # every block of a cropped source is made again
        if not (_fontes(b) & set(cortes)) or (_fontes(b) & banidos):
            continue
        if b.get("clip"):
            b["clip"] = [corta(s) for s in b["clip"]]
        for it in b.get("seq") or []:
            if it.get("clip"):
                it["clip"] = [corta(s) for s in it["clip"]]
        mexidos.add(i)
    for i, b in enumerate(B):                                          # a banned source leaves every block that used it
        if not _fontes(b) & banidos:
            continue
        if b.get("clip"):
            b["clip"] = [s for s in b["clip"] if s[0] not in banidos]
            if not b["clip"]:
                del b["clip"]
        if b.get("seq"):
            b["seq"] = [it for it in b["seq"] if not ({s[0] for s in it.get("clip") or []} & banidos)]
            if len({json.dumps(it, sort_keys=True) for it in b["seq"]}) < 2:
                del b["seq"]
        mexidos.add(i)
    for i, (p, _) in problemas.items():
        b = B[i]
        if p == "cortado" and b["k"] == "p":                            # the piece's text does not fit: a plain scene
            c = b.get("c") or {}
            img = c.get("img") if isinstance(c.get("img"), str) else b.get("img")
            B[i] = {k: v for k, v in {"k": "cena", "t": b["t"], "img": img or next(iter(DES), ""), "key": b.get("key"),
                                     "sons": b.get("sons"), "titulo": b.get("titulo")}.items() if v}
            mexidos.add(i)
        elif p == "preto":
            if b.get("clip"):
                del b["clip"]
            elif b.get("img", "").startswith("c_") and not b["img"].endswith("_2"):
                novo = b["img"] + "_2"
                DES[novo] = DES.get(b["img"], "") + D.VARIA["_2"]
                b["img"] = novo
            mexidos.add(i)
    mexidos |= set(_preenche_vazios(B, DES))
    f.write_text(json.dumps(R, ensure_ascii=False, indent=1), encoding="utf-8")
    return sorted(mexidos), sorted(banidos), cortes


def _img_do_bloco(b):
    if not isinstance(b, dict):
        return None
    for v in [b.get("img")] + [it.get("img") for it in b.get("seq") or [] if isinstance(it, dict)] + [(b.get("c") or {}).get("img") if isinstance(b.get("c"), dict) else None]:
        if isinstance(v, str) and v and not v.startswith("@"):
            return v
    return None


def _preenche_vazios(B, DES):
    """21/nov: tirar a filmagem com logo/faixa deixava o bloco SEM imagem e o motor punha uma foto de exemplo (rua/avenida).
    Agora o bloco ganha a imagem do vizinho mais próximo (de preferência uma imagem do próprio vídeo, não a de exemplo)."""
    feitos = []
    for i, b in enumerate(B):
        if b.get("k") == "p" or _img_do_bloco(b) or b.get("clip") or any(isinstance(it, dict) and it.get("clip") for it in b.get("seq") or []):
            continue
        for d in range(1, 12):
            achou = next((x for x in (_img_do_bloco(B[j]) for j in (i - d, i + d) if 0 <= j < len(B)) if x and (x in DES or str(x).startswith(("r_", "q_")))), None)
            if achou:
                b["img"] = achou
                b.pop("seq", None)
                feitos.append(i)
                break
    return feitos


def revisar_e_refazer(slug, env, log=print):
    """The whole review of a finished video: look, fix the roteiro, render the fixed blocks again, rebuild the video."""
    t0 = time.time()
    _, work, job = base.projeto(slug)
    problemas = revisar(slug, work, job)
    mexidos, banidos, cortes = consertar(work, problemas) if problemas else ([], [], {})
    log(f"revisão: {len(problemas)} blocos com problema, {len(mexidos)} para refazer ({time.time() - t0:.0f} s)")
    D.etapa("revisao_achou", problemas=len(problemas), refazer=len(mexidos))
    if not mexidos:
        return 0
    fila_rev = ",".join(x.strip() for x in (env.get("DG_FILA_IMAGEM") or "").split(",") if x.strip() and x.strip().lower() != "dp")
    e = dict(env, CADERNO_SO_BLOCOS=",".join(map(str, mexidos)), **({"DG_FILA_IMAGEM": fila_rev} if fila_rev else {}))
    with open(job / "run_revisao.log", "w", encoding="utf-8") as lg:
        r = subprocess.run([sys.executable, "-u", str(D.MOTOR)], cwd=str(HERE), env=e, stdout=lg, stderr=subprocess.STDOUT,
                           creationflags=D.NOWIN)
    log(f"revisão: {len(mexidos)} blocos refeitos — {'ok' if r.returncode == 0 else 'FALHOU'}")
    return len(mexidos)


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--slug", required=True)
    ap.add_argument("--voz", default="")
    ap.add_argument("--lang", default="en")
    ap.add_argument("--musica", default="")
    ap.add_argument("--musica-db", type=float, default=-28.0)
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    a.youtube, a.vhs = True, True
    revisar_e_refazer(a.slug, D._env_motor(a.slug, a, base.projeto(a.slug)[1] / "roteiro.json"), log=D.LOG)
