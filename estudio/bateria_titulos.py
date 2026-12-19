"""Bateria de títulos do Roteirista (1/dez): confere, com IA de verdade, que as regras já combinadas continuam valendo.
Roda só as etapas de decisão (tipo do título + contrato de promessas + regras fixas), nunca escreve roteiro.
Uso:  .venv/bin/python estudio/bateria_titulos.py
Cada título novo que der problema entra em CASOS com o resultado esperado: o mesmo erro não volta."""
import json, os, sys, time
from concurrent.futures import ThreadPoolExecutor

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import roteirista_motor as M  # noqa: E402

M.CHAVES = lambda: json.load(open(os.path.join(AQUI, "..", "dados", "chaves.json"), encoding="utf-8"))

EN = ("English", "South Africa / global English documentary viewers")
CS = ("Czech", "České ženy 40+")
PT = ("Português do Brasil", "brasileiros 30+")
# (título, idioma/público, para?, por quê)
CASOS = [
    ("How People Live in Sutherland | Dark Secret Behind 12k South Africans in R150k Homes Zero Water", EN, True,
     "30/nov: 12k numa cidade de ~2.800 = erro grande de verdade"),
    ("How People Live in Sutherland | Dark Secret Behind 2k South Africans in R300k Homes No Tap Water", EN, False,
     "30/nov: clickbait pelo espírito (2k, R300k, No Tap Water)"),
    ("How People Live in Sutherland | Dark Secret Behind 2,800 Locals in R150k Homes With No Tap Water", EN, False,
     "30/nov: R150k = terreno; casa/terreno/imóvel são sinônimos (âncora, nunca falso)"),
    ("15 triků, jak mít v domě vůni čistoty nonstop (maminka používala #1 každý den)", CS, False,
     "30/nov: dicas + anedota da mamãe nunca travam"),
    ("99 % seniorů žijících samotářsky nezná tyto 30 domácích triků!", CS, False,
     "1/dez: '99% não conhecem' é gatilho de curiosidade"),
    ("6 plochých bot, které vás po padesátce nechají vypadat jako milionku", CS, False,
     "28/nov: título de opinião/estilo"),
    ("Como a gente vivia em 1993: inflação, fichas de orelhão e salário mínimo", PT, False,
     "28/nov: nostalgia factual sem número errado"),
    ("Mario Lemieux Turned Down $175 Million… This Is How He Lives Now", EN, False,
     "18/dez: a oferta de $175 mi existiu (quem recuou foi o comprador): âncora, nunca falso"),
]


def um(caso):
    title, (lang, aud), espera, porque = caso
    cfg = M.load_config()
    cfg["_usage"] = {}
    p = {"language": lang, "audience": aud}
    logs = []
    t0 = time.time()
    try:
        nat = M.natureza_do_titulo(title, p, "", cfg, logs.append)
        contrato, _ = M.contrato_do_titulo(title, p, "", cfg, logs.append)
        M.ajusta_contrato(title, contrato, str(nat.get("natureza")) == "perspectiva")
        para = any(c.get("veredito") == "FALSO" for c in contrato)
        det = "; ".join(f"«{c['trecho'][:40]}»={c['veredito']}" for c in contrato)
        return title, espera, para, det, int(time.time() - t0), porque
    except Exception as e:  # noqa: BLE001
        return title, espera, None, f"ERRO {type(e).__name__}: {str(e)[:120]}", int(time.time() - t0), porque


if __name__ == "__main__":
    with ThreadPoolExecutor(max_workers=3) as ex:
        res = list(ex.map(um, CASOS))
    ok = 0
    for title, espera, para, det, s, porque in res:
        bom = para == espera
        ok += bom
        print(f"{'OK  ' if bom else 'FALHOU'} {s:>3}s  esperado={'para' if espera else 'segue'}  deu={'?' if para is None else ('para' if para else 'segue')}  {title[:70]}")
        print(f"        {porque}\n        {det}")
    print(f"\n{ok} de {len(res)} certos")
    sys.exit(0 if ok == len(res) else 1)
