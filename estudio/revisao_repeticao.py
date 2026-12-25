"""Revisao final OBRIGATORIA contra repeticao (25/dez). Todo roteiro passa por aqui antes de ir para a producao.

O revisor (Claude) le o roteiro inteiro com as frases numeradas e aponta o que so repete. O codigo protege numeros, nomes,
itens da lista, posicoes do ranking e CTAs; um segundo juiz barato (DeepSeek, no maximo 1 chamada por leitura) confirma que
o corte nao leva informacao exclusiva e que a frase "sem base" realmente nao tem apoio na ficha.
"Revisao executada" nao e "roteiro aprovado": o resultado traz os dois campos, o que mudou e o que foi recusado, com o motivo.
"""
import os
import re

import sanitiza as S

SEM_BASE_MAX = 8      # frases sem apoio na ficha que podem sair (mais que isso o revisor esta errando)
VOLTAS = 2            # revisao + uma conferencia. Mais voltas = o revisor passa a cortar o que so foi dito uma vez
TETO = 0.35           # cortar mais que isso do roteiro e sinal de revisor errando: segura em vez de entregar mutilado
NUM_RX = re.compile(r"\d+(?:[.,]\d+)*")
CTA_RX = re.compile(r"⟦/?CTA⟧")
SUB_RX = re.compile(r"subscri|inscr|abonn|abbon|suscri|iscriv|odeb|odb[eě]r|подпи|підпи|구독|zasubskry|subskry|prenumer", re.I)


def _divide(results, n):
    """-> {id: [capitulo, paragrafo, frase]} na ordem da narracao, e a estrutura para remontar."""
    ids, caps, k = {}, [], 0
    for c in range(n):
        ps = []
        for p, par in enumerate(x for x in re.split(r"\n\s*\n", results[c]) if x.strip()):
            fs = S.frases(par)
            ps.append(fs)
            for f in range(len(fs)):
                k += 1
                ids[k] = (c, p, f)
        caps.append(ps)
    return ids, caps


def _monta(caps):
    return ["\n\n".join(" ".join(f for f in fs if f) for fs in ps if any(fs)) for ps in caps]


JUIZ = "claude-cli:sonnet"
JUIZ2 = "deepseek:deepseek-chat"
CHAVES = ("apagar", "reescrever", "costurar", "sem_base")
# marca de posicao de ranking: a frase que a carrega nunca sai, e a sequencia tem de ser a mesma no fim
_EXTENSO = ("one two three four five six seven eight nine ten|um dois três quatro cinco seis sete oito nove dez|uno dos tres cuatro cinco seis siete ocho nueve diez|"
            "eins zwei drei vier fünf sechs sieben acht neun zehn|un deux trois quatre cinq six sept huit neuf dix|jedna dva tři čtyři pět šest sedm osm devět deset")
EXTENSO = {w: str(i + 1) for lingua in _EXTENSO.split("|") for i, w in enumerate(lingua.split())}
POS_RX = re.compile(r"(?i)(?:\b(?:number|numero|número|nummer|numéro|číslo|top)\b|№|#)\s*\.?\s*(\d{1,2}|" + "|".join(sorted(EXTENSO, key=len, reverse=True)) + r")\b")


class RespostaInvalida(RuntimeError):
    pass


def _valida(d):
    """Resposta que serve: um objeto com pelo menos uma das 4 listas, e listas onde se esperam listas."""
    if not isinstance(d, dict) or not any(k in d for k in CHAVES) or any(not isinstance(d.get(k) or [], list) for k in CHAVES):
        raise RespostaInvalida("o revisor respondeu em formato inesperado")
    return d


def _pede(M, ids, caps, lang, cfg, log, facts=None):
    linhas, ultimo = [], None
    for k, (c, p, f) in ids.items():
        if (c, p) != ultimo:
            linhas.append("")
            ultimo = (c, p)
        linhas.append(f"[{k}] {caps[c][p][f]}")
    ia = os.environ.get("DG_ROT_REVISAO_IA", JUIZ)
    cfg = dict(cfg, roles={**cfg["roles"], "qa": ia})
    system, prompt = ("Voce e o editor final de um canal de YouTube. Seu trabalho: tirar a redundancia escancarada, sem mexer na repeticao que tem funcao.",
                      f"""Roteiro narrado ({lang}), frases numeradas. Leia do comeco ao fim como o espectador, que lembra de tudo.
Procure so a redundancia ESCANCARADA, a que um espectador reclamaria: a mesma informacao entregue de novo sem acrescentar nada
(logo em seguida ou em outra parte), recapitulacao do que acabou de ser dito, a mesma previa ou promessa anunciada duas vezes, a mesma
ficha de dados recontada, dois pedidos de inscricao ou dois fechos dizendo a mesma coisa.
{M.CRITERIO_RETOMADA}
A previa da abertura contada depois por inteiro tambem fica. Na duvida, DEIXE.
Quando a frase e SO repeticao: apague. Quando mistura repeticao com informacao nova, ou quando apagar quebraria a fala: reescreva so essa frase, MENOR,
sem acrescentar nenhum fato ou numero. Frase que fica sem sentido depois do corte (ponte, "agora voltando...") tambem sai.
Faca tambem duas conferencias:
"costurar": frase que ficou SOLTA ou sem sentido (comeca com "entao", "isso", "essa historia vai mais longe" sem antecedente, transicao para algo que nao vem, frase vazia):
reescreva menor e ligada ao que esta em volta, ou texto "" para tirar. Sem nenhum fato, nome ou numero novo.
"sem_base": frase que afirma um acontecimento, data, comparacao historica, ordem no tempo, causa ou conta (sobra, falta, prejuizo) que a FICHA abaixo nao sustenta.
Opiniao, pergunta, cena generica e convite ao espectador NAO entram. Na duvida, NAO liste. Se so um detalhe da frase nao tem apoio, mande em "texto" a frase sem o detalhe.
Tambem em "costurar": anunciar como proximo video algo ou alguem que ESTE video ja contou (tire o anuncio).
Responda SOMENTE JSON: {{"costurar": [{{"id": 7, "texto": "..."}}], "sem_base": [{{"id": 9, "texto": "frase so com o que tem apoio, ou vazio", "porque": "..."}}], "apagar": [{{"ids": [12, 13], "ja_dito": 3, "motivo": "..."}}], "reescrever": [{{"id": 20, "texto": "...", "ja_dito": 3}}]}}
"ja_dito" = numero (ou lista de numeros) de frase(s) ANTERIOR(es) que ja disseram aquilo. Se nao ha nada: {{"apagar": [], "reescrever": [], "costurar": [], "sem_base": []}}

FICHA:
""" + "\n".join("- " + str(f.get("claim") or "")[:300] + (" [fonte: " + str(f.get("excerpt"))[:400] + "]" if f.get("excerpt") else "") for f in facts or []) + """

ROTEIRO:
""" + "\n".join(linhas))
    try:
        return _valida(M.call_json("qa", system, prompt, cfg, "qa", log, only=ia)), ia
    except Exception as e:                           # noqa: BLE001 - Claude sem cota nao para a producao
        log(f"revisão: {ia} indisponível ou resposta inválida ({str(e)[:80]}), usando o DeepSeek")
        return _valida(M.call_json("qa", system, prompt, cfg, "qa", log, only=JUIZ2)), JUIZ2


def _palavras(t):
    return {w[:5] for w in re.findall(r"[^\W\d_]{4,}", t.lower())}


def _nomes(t):
    """Palavras com maiuscula no meio da frase (nomes proprios, na maioria dos idiomas)."""
    return {w.lower()[:5] for w in re.findall(r"(?<![.!?…\"“]\s)(?<!^)\b[A-ZÀ-ÖØ-Þ][^\W\d_]{2,}", t)}


def _nums(t):
    return {re.sub(r"[.,]", "", n) for n in NUM_RX.findall(t)}


def exclusivo(velho, novo, resto):
    """Numeros e nomes que deixariam de existir no roteiro se `velho` virasse `novo`. `resto` = todas as OUTRAS frases."""
    fica = resto + " " + novo
    perdidos = sorted(_nums(velho) - _nums(fica))
    perdidos += sorted(_nomes(velho) - _palavras(fica))
    return perdidos


def posicoes(textos):
    """Sequencia das posicoes anunciadas, sem repeticoes seguidas ("number four ... they're number four" = uma so)."""
    seq = [EXTENSO.get(m.lower(), m) for t in textos for m in POS_RX.findall(t)]
    return [x for i, x in enumerate(seq) if not i or x != seq[i - 1]]


def _refs(v, k, ids, texto):
    """ "ja_dito" valido: so frases que existem, ainda tem texto e vem ANTES."""
    lst = v if isinstance(v, list) else [v]
    return [r for r in lst if isinstance(r, int) and r in ids and r < k and texto(r)]


def _segundo_juiz(M, pares, sem_base, facts, cfg, lang, log):
    """1 chamada barata. -> ({id: informacao que se perderia ou ""}, {id: ID do fato que sustenta ou ""})"""
    ficha = "\n".join(f"[{f.get('id', '?')}] " + str(f.get("claim") or "")[:300] + (" | trecho da fonte: " + str(f.get("excerpt"))[:300] if f.get("excerpt") else "")
                       for f in facts or [])
    blocos = ""
    if pares:
        blocos += "TAREFA 1 - para cada item: a FRASE vai sair (ou virar a NOVA). O que o espectador deixaria de saber, que as ANTERIORES nao dizem? " \
                  "Informacao exclusiva = fato, causa, consequencia, relacao, quem fez o que, negacao, detalhe de cena. Outra escolha de palavras NAO conta. " \
                  "Tambem NAO sao informacao: anuncio do que vem, transicao, enchimento, 'voltando a historia', pedido de inscricao repetido e " \
                  "o mesmo dado atribuido a outra fonte. " \
                  "Responda \"exclusiva\": true SO se algo se perde de verdade (e diga o que em \"perde\"); senao \"exclusiva\": false.\n" + "\n".join(
                      f"id {k}\n  FRASE: {v}\n  NOVA: {n or '(apagada)'}\n  ANTERIORES: {a}" for k, v, n, a in pares) + "\n"
    if sem_base:
        blocos += "\nTAREFA 2 - para cada frase: a FICHA sustenta a afirmacao INTEIRA (inclusive causa, ordem no tempo, comparacao e conta)? " \
                  "Se sim, \"apoio\": o ID do fato; se qualquer parte nao se sustenta, \"apoio\": \"\".\n" \
                  + "\n".join(f"id {k}: {v}" for k, v in sem_base) + "\n\nFICHA:\n" + ficha
    d = M.call_json("qa", "Voce confere cortes de um roteiro. Literal e rigoroso. Responda so JSON.",
                    f"""Roteiro em {lang}.
{blocos}
Responda SOMENTE JSON: {{"cortes": [{{"id": 1, "exclusiva": false, "perde": ""}}], "apoio": [{{"id": 2, "apoio": ""}}]}}""", cfg, "qa", log, only=JUIZ2)
    if not isinstance(d, dict):
        raise RespostaInvalida("o segundo juiz respondeu em formato inesperado")
    perde = {}
    for x in d.get("cortes") or []:
        if isinstance(x, dict) and isinstance(x.get("exclusiva"), bool):          # sem o sim/nao, fica sem resposta (nao corta)
            perde[x.get("id")] = (str(x.get("perde") or "").strip() or "informação não detalhada") if x["exclusiva"] else ""
    apoio = {x.get("id"): str(x.get("apoio") or "").strip() for x in d.get("apoio") or [] if isinstance(x, dict)}
    return perde, apoio


def _aplica(d, ids, caps, checa, reg, rej, juiz, facts):
    """Aplica o que o codigo consegue conferir. -> (quantas mudancas, pendencias que impedem aprovar)."""
    def texto(k):
        c, p, f = ids[k]
        return caps[c][p][f]

    def poe(k, novo):
        c, p, f = ids[k]
        caps[c][p][f] = novo

    def resto(k):
        return " ".join(texto(j) for j in ids if j != k and texto(j))

    def _na_venda(k):
        c, p, f = ids[k]
        antes = " ".join(" ".join(x) for x in caps[c][:p]) + " " + " ".join(caps[c][p][:f])
        return antes.count("⟦CTA⟧") > antes.count("⟦/CTA⟧")

    def alvo(k, tipo, novo):
        """A frase apontada pode ser mexida? -> motivo da recusa ou ''."""
        if not isinstance(k, int) or k not in ids:
            return "número de frase inexistente"
        if not texto(k):
            return "frase já removida"
        if CTA_RX.search(texto(k)) or CTA_RX.search(novo) or _na_venda(k):
            return "trecho de venda é intocável"
        return ""

    def recusa(k, tipo, novo, motivo):
        reg_velho = texto(k) if isinstance(k, int) and k in ids else ""
        rej.append({"id": k, "tipo": tipo, "frase": reg_velho, "proposta": novo, "motivo": motivo})

    cortes, costuras, bases = [], [], []
    for c in d.get("reescrever") or []:
        if isinstance(c, dict):
            cortes.append((c.get("id"), str(c.get("texto") or "").strip(), c.get("ja_dito"), "reescrever", str(c.get("motivo") or "")))
    for c in d.get("apagar") or []:
        if isinstance(c, dict):
            cortes += [(k, "", c.get("ja_dito"), "apagar", str(c.get("motivo") or "")) for k in c.get("ids") or []]
    for c in d.get("costurar") or []:
        if isinstance(c, dict):
            costuras.append((c.get("id"), str(c.get("texto") or "").strip()))
    for c in d.get("sem_base") or []:
        if isinstance(c, dict):
            bases.append((c.get("id"), str(c.get("texto") or "").strip(), str(c.get("porque") or "")))

    # 1) travas do codigo
    bons_c, bons_b = [], []
    for k, novo, ref, tipo, motivo in cortes:
        m = alvo(k, tipo, novo)
        refs = [] if m else _refs(ref, k, ids, texto)
        if not m and not refs:
            m = "não apontou frase anterior que já diga isso"
        if not m and novo and (len(novo.split()) > len(texto(k).split()) + 3 or _nums(novo) - _nums(texto(k))):
            m = "reescrita cresce ou traz número novo"
        if not m and exclusivo(texto(k), novo, resto(k)):
            m = "informação exclusiva (número ou nome que sumiria): " + ", ".join(exclusivo(texto(k), novo, resto(k)))[:120]
        if m:
            recusa(k, tipo, novo, m)
        else:
            bons_c.append((k, novo, refs, tipo, motivo))
    for k, novo, porque in bases:
        if isinstance(k, int) and k in ids and texto(k) and (len(novo.split()) > len(texto(k).split()) or _nums(novo) - _nums(texto(k))):
            novo = ""
        m = alvo(k, "sem_base", novo)
        if not m and len(bons_b) >= SEM_BASE_MAX:
            m = f"acima de {SEM_BASE_MAX} frases sem base por leitura (revisor suspeito)"
        if m:
            recusa(k, "sem_base", novo, m)
        else:
            bons_b.append((k, novo, porque))

    # 2) segundo juiz (uma chamada so)
    perde, apoio, pend = {}, {}, []
    if bons_c or bons_b:
        try:
            perde, apoio = juiz([(k, texto(k), novo, " / ".join(texto(r) for r in refs)) for k, novo, refs, _, _ in bons_c],
                                [(k, texto(k)) for k, _, _ in bons_b])
        except Exception as e:                       # noqa: BLE001
            pend.append(f"segundo juiz indisponível ({str(e)[:80]}): {len(bons_c)} corte(s) e {len(bons_b)} frase(s) sem base ficaram sem decisão")

    n, usadas = 0, set()

    def tenta(k, novo, tipo):
        velho = texto(k)
        if k in usadas and not novo:
            recusa(k, tipo, novo, "é a frase que justificou outro corte")
            return False
        poe(k, novo)
        m = checa(_monta(caps))
        if m:
            poe(k, velho)
            recusa(k, tipo, novo, m)
            return False
        return True

    for k, novo, refs, tipo, motivo in bons_c:
        if k not in perde:
            recusa(k, tipo, novo, "o segundo juiz não confirmou")
        elif perde[k]:
            recusa(k, tipo, novo, "informação exclusiva: " + perde[k][:200])
        elif not (texto(k) and all(texto(r) for r in refs)):
            recusa(k, tipo, novo, "a frase de referência já foi removida")
        else:
            velho, antes = texto(k), " / ".join(texto(r) for r in refs)
            if tenta(k, novo, tipo):
                usadas.update(refs)
                reg.append({"cap": ids[k][0] + 1, "tipo": tipo, "era": velho, "ficou": novo, "ja_dito": antes, "motivo": motivo})
                n += 1
    for k, novo in costuras:
        m = alvo(k, "costurar", novo)
        if not m:
            velho = texto(k)
            if not novo and (len(velho.split()) > 14 or NUM_RX.findall(velho)):
                m = "só frase curta e sem número pode sair numa costura"
            elif len(novo.split()) > len(velho.split()) + 3 or _nums(novo) - _nums(velho) or _nomes(novo) - _palavras(" ".join(texto(j) for j in ids)):
                m = "costura traz informação nova"
            elif exclusivo(velho, novo, resto(k)):
                m = "informação exclusiva (número ou nome que sumiria)"
        if m:
            recusa(k, "costurar", novo, m)
        else:
            velho = texto(k)
            if tenta(k, novo, "costurar"):
                reg.append({"cap": ids[k][0] + 1, "tipo": "costura", "era": velho, "ficou": novo})
                n += 1
    ids_fatos = {str(f.get("id")) for f in facts or []}
    for k, novo, porque in bons_b:
        if k not in apoio:
            recusa(k, "sem_base", novo, "o segundo juiz não respondeu sobre esta frase")
        elif apoio[k].strip("[] ") in ids_fatos:
            recusa(k, "sem_base", novo, f"tem apoio na ficha ({apoio[k]}): informação correta não sai")
        elif texto(k):
            velho = texto(k)
            if tenta(k, novo, "sem_base"):
                reg.append({"cap": ids[k][0] + 1, "tipo": "sem_base", "era": velho, "ficou": novo, "porque": porque})
                n += 1
    return n, pend


def revisa(M, results, chs, sub_map, cfg, lang, log, itens=None, facts=None):
    """Revisa `results` no lugar.
    -> {"executou", "aprovado", "motivo", "sem_releitura", "leituras", "mudancas", "rejeitadas", ...}
    "aprovado" aqui e so o da revisao; o generate ainda valida a versao final."""
    n = len(chs)

    def achados(textos):
        junto = M._norm_nome(" ".join(textos))
        return {k for k, it in enumerate(itens or []) if any(M._tem_talo(t, junto) for t in M._talos(it))}

    originais = [results[i] for i in range(n)]
    presentes = achados(originais)
    pos0 = posicoes(originais)
    subs0 = {i: len(SUB_RX.findall(originais[i])) for i in range(n)}
    planejado = {c_ - 1: len(v) for c_, v in (sub_map or {}).items()}
    antes = sum(len(t.split()) for t in originais)

    def checa(textos):
        """Invariantes que nenhum corte pode quebrar. -> motivo ou ''."""
        if not presentes <= achados(textos):
            return "sumiria um item da lista"
        if posicoes(textos) != pos0:
            return "mudaria a sequência de posições do ranking"
        for i in range(n):
            if len(SUB_RX.findall(textos[i])) < min(subs0[i], planejado.get(i, 0)):
                return "sumiria um pedido de inscrição planejado"
            if not textos[i].strip():
                return "o capítulo ficaria vazio"
        return ""

    reg, rej, leituras = [], [], []

    def fim(aprovado, motivo, executou=True, sem_releitura=False):
        depois = sum(len(results[i].split()) for i in range(n))
        return {"executou": executou, "aprovado": aprovado, "motivo": motivo, "sem_releitura": sem_releitura, "leituras": leituras,
                "palavras_antes": antes, "palavras_depois": depois, "mudancas": reg, "rejeitadas": rej}

    ultima, pend = 0, []
    for volta in range(VOLTAS):
        ids, caps = _divide(results, n)
        try:
            d, quem = _pede(M, ids, caps, lang, cfg, log, facts)
        except Exception as e:                       # noqa: BLE001 - sem revisao valida o roteiro nao sai
            log(f"⚠ revisão de repetições não rodou: {str(e)[:120]}")
            return fim(False, f"a revisão de repetições não conseguiu rodar ({str(e)[:90]})", executou=volta > 0)
        guarda = [results[i] for i in range(n)]
        nr = len(rej)
        ultima, pend = _aplica(d, ids, caps, checa, reg, rej,
                               lambda p, b: _segundo_juiz(M, p, b, facts, cfg, lang, log), facts)
        leituras.append({"ia": quem, "resposta": d, "aplicadas": ultima, "rejeitadas": len(rej) - nr})
        if sum(len(t.split()) for t in _monta(caps)) < (1 - TETO) * antes:
            log("⚠ o revisor quis cortar demais; fica a versão anterior e o roteiro é segurado para conferência")
            for i, t in enumerate(guarda):
                results[i] = t
            return fim(False, "a revisão de repetições quis cortar mais de um terço do roteiro")
        for i, t in enumerate(_monta(caps)):
            results[i] = t
        log(f"revisão de repetições, leitura {volta + 1}: {ultima} mudança(s), {len(rej) - nr} recusada(s)")
        if pend:
            return fim(False, "; ".join(pend))
        if not ultima:
            break
    log(f"revisão de repetições: {antes} → {sum(len(results[i].split()) for i in range(n))} palavras")
    return fim(True, "", sem_releitura=bool(ultima))
