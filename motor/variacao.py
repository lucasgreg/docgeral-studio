"""Edicao diferente a cada video, dentro do MESMO estilo (31/dez, pedido do aluno).

O estilo continua mandando no visual (tema), na voz e na legenda. Muda o jeito de montar: abertura, transicao,
ritmo, filmagem x foto e, no Caso Real, onde e como entram palavras, anos, valores, molduras e cortinas.
Sorteio com memoria por estilo (dados/edicao.json). A escolha fica em <projeto>/diretor/edicao.json: retomar o video
nao sorteia de novo. DG_VARIAR=0 desliga."""
import json
import os
import random
from pathlib import Path

HIST = Path(__file__).resolve().parent.parent / "dados" / "edicao.json"
PROPRIOS = ("casofile", "antigo")        # visuais com jeito proprio de montar: nao trocam abertura/transicao


def eixos(tema, ritmo, video_pct):
    """O que pode variar neste estilo: {eixo: [opcoes]}."""
    ritmos = {"simples": ["simples", "equilibrado"], "intenso": ["intenso", "equilibrado"]}.get(ritmo, ["equilibrado", "intenso", "simples"])
    e = {"ritmo": ritmos,
         "video_pct": sorted({max(10, min(100, video_pct + d)) for d in (-15, -7, 0, 7, 15)}),
         "corte_hook": [1.7, 2.0, 2.3, 2.6],
         "efeitos": ["nenhum", "poeira", "luz", "poeira+luz", "completo"],   # nem todo video tem efeito
         "luz_cada": [2, 3, 4, 6],
         "velho_cada": [6, 9, 13],
         "movimentos": ["muitos", "poucos", "nenhum"]}
    if tema == "casofile":
        e.update({"efeitos": ["nenhum", "poeira", "luz", "poeira+luz"],
                  "hook": ["classico", "cinema"],
                  "posicao": ["esquerda", "direita", "alto"],
                  "traco": ["faixa", "sublinhado", "bloco"],
                  "cores": ["ouro-vermelho", "vermelho-ouro", "ambar-carmim", "ouro-petroleo"],
                  "moldura": ["reta", "inclinada", "dupla"],
                  "moldura_cada": [5, 7, 9],
                  "cortina": ["diagonal", "inversa", "de-baixo"],
                  "cortina_cada": [7, 9, 12],
                  "ano": ["gigante", "caixa"]})
    elif tema == "antigo":                                   # o arquivo antigo aceita so a poeira
        e.update({"efeitos": ["nenhum", "poeira"], "par_cada": [4, 6, 9]})
        del e["movimentos"], e["luz_cada"], e["velho_cada"]
    else:
        e.update({"hook": ["classico", "manchetes", "impacto", "cinema"],
                  "transicao": ["corte", "flash", "zoom", "misto"]})
    return e


def _le(arq):
    try:
        return json.loads(Path(arq).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def escolhe(opcoes, antigas):
    """A combinacao mais diferente das ultimas 8, ao acaso entre as melhores; sem ordem de rodizio."""
    ultima = antigas[-1] if antigas else {}

    def uma():
        return {k: random.choice([x for x in v if len(v) < 3 or x != ultima.get(k)]) for k, v in opcoes.items()}

    def distancia(c):
        return min((sum(c[k] != a.get(k) for k in c) for a in antigas[-8:]), default=len(c))
    cands = [uma() for _ in range(40)]
    melhor = max(distancia(c) for c in cands)
    return random.choice([c for c in cands if distancia(c) >= melhor - 1 and distancia(c) > 0] or cands)


def sorteia(chave, tema, ritmo, video_pct, arq=HIST):
    """Sorteia e anota na memoria do estilo (trava: dois videos podem comecar juntos)."""
    arq = Path(arq)
    arq.parent.mkdir(parents=True, exist_ok=True)
    with open(str(arq) + ".lock", "w") as trava:
        try:
            import fcntl
            fcntl.flock(trava, fcntl.LOCK_EX)
        except ImportError:
            pass
        d = _le(arq)
        hist = d.get(chave) or []
        c = escolhe(eixos(tema, ritmo, video_pct), hist)
        c["semente"] = random.randrange(1, 10 ** 9)          # os tempos irregulares deste video
        d[chave] = (hist + [c])[-200:]
        tmp = Path(str(arq) + ".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, arq)
    return c


def aplica(pasta_projeto, work, log=print, arq=HIST):
    """Poe a edicao deste video no ambiente. -> o que foi aplicado (ou {}). Video ja planejado antes disto fica como era."""
    if os.environ.get("DG_VARIAR") == "0":
        return {}
    f = Path(work) / "edicao.json"
    c = _le(f)
    if not c:
        if (Path(work) / "plano_ia.json").exists() or (Path(work) / "blocos_tam.json").exists():
            return {}
        ped = _le(Path(pasta_projeto) / "pedido.json")
        tema = (os.environ.get("DOCGERAL_TEMA") or "auto").lower()
        try:
            pct = int(os.environ.get("DG_VIDEO_PCT", "100"))
        except ValueError:
            pct = 100
        c = sorteia(str(ped.get("estilo") or ped.get("estilo_nome") or tema), tema, os.environ.get("DG_RITMO", "equilibrado"), pct, arq)
        f.write_text(json.dumps(c, ensure_ascii=False, indent=1), encoding="utf-8")
    for chave, var in (("hook", "DG_HOOK"), ("transicao", "DG_TRANSICAO"), ("ritmo", "DG_RITMO"), ("video_pct", "DG_VIDEO_PCT")):
        if chave in c:
            os.environ[var] = str(c[chave])
    ef = c.get("efeitos")
    if ef == "nenhum":
        os.environ["DG_EFEITOS"] = "0"
    elif ef and not (ef == "completo" and os.environ.get("DG_EFEITOS") == "narrativa"):
        os.environ["DG_EFEITOS"] = "contagem"
    if c.get("movimentos") == "nenhum":
        os.environ["DG_MOVIMENTOS"] = "0"
    os.environ["DG_ED"] = json.dumps(c)
    log("  edição deste vídeo: " + " · ".join(f"{k.replace('_', ' ')} {v}" for k, v in c.items()))
    return c


def ed(chave, padrao=None):
    """Um item da edicao deste video (DG_ED)."""
    try:
        return json.loads(os.environ.get("DG_ED") or "{}").get(chave, padrao)
    except ValueError:
        return padrao


def acaso(*chave):
    """Sorteio repetivel deste video para um ponto do video (o mesmo em um re-render); None sem edicao variada."""
    s = ed("semente")
    return random.Random(f"{s}|" + "|".join(map(str, chave))) if s else None


def jitter(a, b, *chave):
    """Um fator entre a e b para este ponto (1.0 sem edicao variada)."""
    r = acaso(*chave)
    return r.uniform(a, b) if r else 1.0
