# -*- coding: utf-8 -*-
"""30/dez: o roteiro tem de sair no idioma do canal. O pedido a IA e em portugues e um canal frances recebeu um roteiro
inteiro em portugues, sem nenhuma conferencia. Aqui: conferencia local (sem IA), por paragrafo, pelas palavras que so
um idioma usa."""
import re

MARCAS = {k: set(v.split()) for k, v in {
    "pt": "não você então também uma isso são já até ainda ele eles pelo pela",
    "en": "the and with was were that this from they have which their",
    "es": "el los las y pero muy más también fue",
    "fr": "le les des est et dans pas une qui pour avec ce il elle",
    "de": "der das und ist nicht ein eine mit auch wird dem",
    "it": "il gli che della nella sono anche più degli"}.items()}


def paragrafo_errado(p, alvo):
    """True quando o paragrafo esta claramente em outro idioma que nao `alvo` (codigo ISO)."""
    w = re.findall(r"[^\W\d_]+", p.lower())
    if not alvo or len(w) < 12:
        return False
    hits = {c: sum(1 for x in w if x in m) for c, m in MARCAS.items()}
    meu = hits.pop(alvo, 0)
    n = max(hits.values())
    return n >= 3 and n > 2 * meu and n / len(w) >= 0.04


def fora_do_idioma(texto, alvo):
    """Fracao das palavras do texto que esta em outro idioma."""
    ps = [p for p in (texto or "").split("\n") if p.strip()]
    total = sum(len(p.split()) for p in ps) or 1
    return sum(len(p.split()) for p in ps if paragrafo_errado(p, alvo)) / total
