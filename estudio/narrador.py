"""Voz propria do narrador (1/jan, pedido do aluno): opinioes variadas, vicios de texto de IA e frases repetidas no canal.
Tudo vai dentro do pedido que o roteirista ja faz: nenhuma chamada nova de IA. DG_ROT_OPINIAO=0 desliga as opinioes."""
import json
import os
import random
import re
import threading
from pathlib import Path

TIPOS = {
    "veredito": "diga o que voce acha daquilo, sem rodeio",
    "comparacao com hoje": "compare com algo de hoje que este publico conhece",
    "contra a maioria": "discorde do que quase todo mundo pensa sobre esse ponto",
    "o pior ou o melhor": "eleja: a pior decisao, o melhor detalhe, o momento mais estranho",
    "torcida": "conte para onde voce estava torcendo naquele momento",
    "gosto pessoal": "diga do que voce gosta ou nao gosta ali",
    "o que eu faria": "diga o que voce teria feito no lugar",
    "pergunta a quem assiste": "pergunte o que a pessoa teria feito e admita sua duvida",
    "surpresa": "confesse o que voce nao esperava nesse fato",
    "ironia leve": "um comentario seco e bem-humorado, sem ofender ninguem",
    "indignacao": "reclame do que nao parece justo",
    "admiracao": "elogie algo que merece e quase ninguem elogia",
    "detalhe esquecido": "aponte o detalhe que voce acha mais importante e quase ninguem nota",
    "mudei de ideia": "diga o que voce pensava antes desse fato e o que pensa agora",
    "duvida honesta": "diga que nao tem certeza do que pensar e por que",
    "conta do lado humano": "diga como voce imagina que isso pesa para uma pessoa comum, deixando claro que e imaginacao",
    "escala": "traduza o tamanho daquilo em uma comparacao do dia a dia e comente",
    "concordo em parte": "separe o que voce aceita e o que nao aceita",
    "licao sem sermao": "diga o que voce levaria disso, sem mandar ninguem fazer nada",
    "provocacao": "lance uma ideia que divide opinioes sobre esse fato, sem atacar ninguem",
}
POR_PALAVRAS = (190, 290)          # uma opiniao a cada tanto, sorteado por video (cerca de 1,5 a 2 minutos)
MINIMO = 5
_TRAVA = threading.Lock()

def pedido_vicios(ja_escrito=""):
    """A ordem contra os vicios, dita no FIM do pedido. "nao e X, e Y" pode 1 vez no video: se ja saiu, nenhuma."""
    usou = any(n == "\u201cn\u00e3o \u00e9 X, \u00e9 Y\u201d" for n, _ in vicios(ja_escrito))
    cota = "ja saiu neste video: agora NENHUMA vez" if usou else "no MAXIMO 1 vez no video inteiro"
    return ("ANTES DE ENTREGAR, releia o texto e troque estes vicios de IA (em qualquer idioma):\n"
            f"- negar uma coisa para depois afirmar outra, na mesma frase ou em duas ('Nao e vergonha. E um habito.'): {cota}. "
            "Diga direto o que e ('E um habito.').\n"
            "- 'imagine a cena' ou 'imagine isso': no maximo 1 vez no video. 'guarde essa informacao' e 'e tudo mudou': nunca.\n"
            "- trios 'sem X, sem Y, sem Z', cena aberta so com lugar e ano repetidas vezes, final que repete o comeco: nao faca.")


def _le(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


# ── opinioes ────────────────────────────────────────────────────────────────────────────────────────
def sorteia_opinioes(arq, canal, capitulos):
    """capitulos = palavras de cada um. -> {indice: [tipos]}; quantidade, tipos e lugares mudam a cada video."""
    if os.environ.get("DG_ROT_OPINIAO") == "0" or not capitulos:
        return {}
    total = sum(capitulos) or 1
    quantas = max(MINIMO, round(total / random.uniform(*POR_PALAVRAS)))
    with _TRAVA:
        d = _le(arq)
        hist = d.get(canal or "-") or []
        tipos = []
        while len(tipos) < quantas:                  # os que estao ha mais tempo sem sair, com sorteio entre eles
            livres = [t for t in TIPOS if t not in tipos[-(len(TIPOS) - 1):]]
            idade = {t: next((n for n, h in enumerate(reversed(hist + tipos)) if h == t), 10 ** 6) for t in livres}
            velhos = sorted(livres, key=lambda t: (-idade[t], random.random()))[:6]
            tipos.append(random.choice(velhos))
        d[canal or "-"] = (hist + tipos)[-200:]
        arq = Path(arq)
        arq.parent.mkdir(parents=True, exist_ok=True)
        arq.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    onde = {}
    for t in tipos:                                  # capitulo maior recebe mais, com acaso (sem posicao fixa)
        i = max(range(len(capitulos)), key=lambda k: capitulos[k] / (1 + len(onde.get(k, []))) * random.uniform(.5, 1.5))
        onde.setdefault(i, []).append(t)
    return onde


def pedido_opinioes(tipos):
    if not tipos:
        return ""
    linhas = "\n".join(f"- {t}: {TIPOS[t]}" for t in tipos)
    return (f"OPINIAO DO NARRADOR NESTE CAPITULO ({len(tipos)}, 1 ou 2 frases cada, logo depois do fato que a provoca, e volte ao assunto):\n{linhas}\n"
            "Fale como pessoa ('para mim', 'eu acho' e variacoes, no idioma do canal, nunca a mesma formula duas vezes). Opiniao nao e fato: nao traga dado novo. "
            "Nunca invente profissao, diploma nem experiencia vivida; nada de conselho de saude, dinheiro ou lei; sem briga politica. "
            "Nao comece o video com opiniao sem contexto.")


# ── frases repetidas ────────────────────────────────────────────────────────────────────────────────
def frases(texto):
    """{frase sem pontuacao e caixa: frase como foi escrita}, so as de 6 palavras ou mais."""
    out = {}
    for f in re.split(r"(?<=[.!?…])\s+|\n+", re.sub(r"⟦/?CTA⟧|\(F\d+\)", " ", texto or "")):
        w = re.findall(r"[^\W_]+", f.lower())
        if len(w) >= 6:
            out[" ".join(w)] = f.strip()
    return out


def repetidas(textos, minimo=2):
    """[(frase, em quantos roteiros)] que ja sairam em `minimo` roteiros ou mais, as mais repetidas primeiro."""
    conta, como = {}, {}
    for t in textos:
        for k, f in frases(t).items():
            conta[k] = conta.get(k, 0) + 1
            como.setdefault(k, f)
    return [(como[k], n) for k, n in sorted(conta.items(), key=lambda x: (-x[1], x[0])) if n >= minimo]


def textos_do_canal(saida, canal, n=30):
    """Os textos dos ultimos n roteiros do canal (adaptacoes fora)."""
    achou = []
    for d in Path(saida).iterdir() if Path(saida).exists() else []:
        m = _le(d / "meta.json")
        if m.get("profile") == canal and not m.get("adaptado_de"):
            achou.append((m.get("created") or 0, d))
    out = []
    for _, d in sorted(achou, reverse=True)[:n]:
        try:
            out.append((d / "roteiro.txt").read_text(encoding="utf-8"))
        except OSError:
            pass
    return out


def pedido_frases(lista, n=12):
    if not lista:
        return ""
    return ("FRASES JA REPETIDAS NESTE CANAL (proibido reutilizar; se precisar dizer a mesma coisa, como um aviso ou um pedido, "
            "use outra construcao):\n" + "\n".join(f"- {f[:180]}" for f, _ in lista[:n]))


# ── comeco da venda (1/jan: 23 de 33 vendas do canal tcheco comecavam com "E se para voce...") ─────────
ABRE_VENDA = {
    "cena": "uma pequena cena concreta do dia a dia (alguem fazendo algo, num lugar), em 1 frase",
    "pergunta direta": "uma pergunta direta e curta sobre algo que a pessoa faz ou quer (sem comecar com 'se')",
    "confissao": "o narrador conta algo dele, sem inventar profissao, diploma nem resultado com o produto",
    "produto primeiro": "o nome do produto ja na primeira frase, dizendo o que ele e, sem rodeio",
    "constatacao": "uma constatacao sobre o publico, afirmativa ('Muita gente depois dos 50...'), sem numero inventado",
    "numero da oferta": "um numero que esta nos campos da oferta (dias, minutos, paginas), dito logo de cara",
    "convite": "um convite calmo, no imperativo",
    "contraste": "o que a pessoa costuma fazer e o que gostaria de fazer, em frases afirmativas",
}


def sorteia_abertura_venda(arq, canal, quantas):
    """Um jeito diferente para cada venda do video; os usados ha pouco no canal ficam descansando."""
    with _TRAVA:
        d = _le(arq)
        chave = "venda:" + (canal or "-")
        hist = d.get(chave) or []
        saem = []
        for _ in range(quantas):
            idade = {t: next((n for n, h in enumerate(reversed(hist + saem)) if h == t), 10 ** 6) for t in ABRE_VENDA if t not in saem}
            saem.append(random.choice(sorted(idade, key=lambda t: (-idade[t], random.random()))[:3]))
        d[chave] = (hist + saem)[-40:]
        Path(arq).parent.mkdir(parents=True, exist_ok=True)
        Path(arq).write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    return saem


def pedido_abertura(tipo, anteriores=""):
    """anteriores = copias de vendas passadas: os comecos delas ficam proibidos."""
    usados = []
    for linha in (anteriores or "").splitlines():
        w = linha.lstrip("- ").split()
        if w:
            usados.append(" ".join(w[:3]))
    return (f"COMO ESTA VENDA COMECA (obrigatorio): {ABRE_VENDA[tipo]}.\n"
            "PROIBIDO comecar com condicional dirigida a quem ouve ('E se para voce...', 'Se voce sente que...', 'E se, no meio disso, parece...'), em qualquer idioma."
            + (("\nNao comece como nenhuma destas: " + " | ".join(f"«{u}»" for u in dict.fromkeys(usados))) if usados else ""))


# ── vicios encontrados no texto pronto (so para avisar na ficha) ──────────────────────────────────────
VICIOS = {
    "“não é X, é Y”": [r"\b(?:it(?:'s| is)|this is|that(?:'s| is)) not [^.!?]{2,50}[,.;] ?(?:it(?:'s| is)|but)\b", r"\bn[aã]o é [^.!?]{2,50}[,;] ?(?:é|mas)\b",
                       r"\bce n'est pas [^.!?]{2,50}[,.;] ?(?:c'est|mais)\b", r"\b(?:das|es) ist nicht [^.!?]{2,50}[,.;] ?(?:es ist|sondern|das ist)\b",
                       r"\bno es [^.!?]{2,50}[,.;] ?(?:es|sino)\b", r"\bnen[ií] to [^.!?]{2,50}[,.;] ?(?:je to|ale)\b"],
    "“imagine a cena”": [r"\bpicture this\b|\bimagine (?:the scene|this)\b|\bimagine a cena\b|\bimaginez la sc[èe]ne\b|\bstell(?:en sie sich|' dir)[^.!?]{0,10} vor\b|"
                        r"\bimagina la escena\b|\bp[řr]edstavte si\b"],
    "“e tudo mudou”": [r"\b(?:and )?everything changed\b|\be tudo mudou\b|\bet tout (?:a chang[ée]|bascula)\b|\b(?:und )?alles (?:änderte sich|veränderte sich)\b|"
                      r"\by todo cambi[óo]\b|\ba v[šs]echno se zm[ěe]nilo\b"],
    "“guarde essa informação”": [r"\bremember (?:this|that) (?:detail|number|name)\b|\bguarde? (?:essa|esta) informa[çc][ãa]o\b|\bretenez bien\b|\bmerk(?:en sie sich|' dir) (?:das|diese)\b|"
                                r"\bzapamatujte si\b"],
}


def vicios(texto):
    """[(nome do vicio, trecho)] achados no texto."""
    out = []
    for nome, padroes in VICIOS.items():
        for p in padroes:
            for m in re.finditer(p, texto or "", re.I):
                out.append((nome, " ".join(texto[max(0, m.start() - 20):m.end() + 30].split())))
    return out
