"""Estrutura de cada roteiro SEM Fidelidade narrativa: o estudio sorteia 3 combinacoes (conducao + abertura + final)
que o canal nao usou ha pouco; o diretor escolhe a que os fatos sustentam. Sem ordem fixa: e sorteio, nao rodizio."""
import json
import os
import random
import threading
import time
import uuid

FORMAS = {
    "Linha do tempo": "do comeco ate hoje, em ordem",
    "De tras para frente": "mostra onde tudo terminou e volta, passo a passo, ate a origem",
    "Investigacao": "uma pergunta e pistas, uma de cada vez, ate a resposta",
    "Mito contra fato": "o que se acredita confrontado com o que aconteceu",
    "O dia da decisao": "tudo gira em torno de uma escolha: o que levou a ela e o que veio depois",
    "Duas vidas": "compara duas pessoas, epocas ou lugares, alternando entre os dois",
    "Siga o dinheiro": "de onde o dinheiro vem, por onde passa e para onde vai (ou o custo, o tempo, o esforco)",
    "Um dia na vida": "acompanha um dia, da manha a noite, e os fatos entram onde o dia pede",
    "Por objetos ou lugares": "cada objeto ou lugar conta um pedaco da historia",
    "Contagem": "do menos ao mais surpreendente",
    "Queda e volta": "o auge, a crise e o que veio depois",
    "Julgamento": "argumentos a favor, argumentos contra e um veredito",
    "Efeito domino": "cada acontecimento provoca o seguinte, em cadeia",
    "Bastidores": "o que todo mundo viu e, a cada passo, o que estava por tras",
    "Camadas": "da explicacao superficial ate a mais funda, cada uma mudando o sentido da anterior",
    "Varias vozes": "cada envolvido mostra um lado da historia (so com o que a ficha traz de cada um)",
}
ABERTURAS = {
    "Cena em andamento": "comeca no meio de um acontecimento real, sem apresentacao",
    "Numero que choca": "um numero da ficha que surpreende, com o que ele significa",
    "Frase de alguem": "uma frase que alguem realmente disse (so se estiver na ficha)",
    "Objeto ou lugar": "um objeto ou lugar concreto que guarda a historia",
    "Contradicao": "dois fatos que parecem nao combinar",
    "Pergunta direta": "uma pergunta concreta que o espectador quer ver respondida",
    "Fim antecipado": "mostra o resultado SEM explicar como se chegou la",
    "Detalhe do dia a dia": "um detalhe pequeno e cotidiano que leva ao assunto",
    "Comparacao inesperada": "compara o assunto com algo que ninguem ligaria a ele",
    "Voce na situacao": "coloca o espectador diante da mesma situacao ou escolha",
    "Data exata": "um dia preciso da ficha e o que aconteceu nele",
    "O que estava em jogo": "o que podia ser ganho ou perdido",
    "Antes e agora": "o contraste entre como era e como e hoje",
    "Regra quebrada": "algo que nao se fazia, e alguem fez",
    "Algo que falta": "o que se esperava encontrar e nao esta la",
    "Sensacao concreta": "o que se veria, ouviria ou sentiria ali, sem inventar fato",
}
FINAIS = {
    "Resposta a pergunta": "responde com clareza a pergunta central do video",
    "Cena de hoje": "uma cena concreta de como as coisas estao agora",
    "O que ainda esta em aberto": "o que os fatos ainda nao decidiram",
    "Conselho pratico": "algo que o espectador pode fazer ou observar",
    "Volta a origem": "volta ao ponto de partida do ASSUNTO com um sentido novo, sem repetir a frase da abertura",
    "Consequencia para o publico": "o que isso muda para quem esta assistindo",
    "Opiniao do narrador": "o julgamento do narrador, apresentado como opiniao",
    "Frase de um personagem": "termina com algo que um personagem realmente disse (so se estiver na ficha)",
    "Numero que resume": "um dado da ficha que condensa a historia",
    "O que vem agora": "o proximo passo ja anunciado ou esperado, segundo a ficha",
    "Duas leituras": "duas maneiras honestas de ver o caso, deixando a escolha ao espectador",
    "Cena guardada": "um episodio ainda nao contado que muda o olhar sobre tudo",
    "Retrato de uma pessoa": "fecha em quem viveu a historia, num gesto ou costume",
    "O preco pago": "o que isso custou e a quem",
    "Medida da coisa": "uma comparacao que da o tamanho real do que foi mostrado",
    "Detalhe que faltava": "um detalhe pequeno que encaixa a ultima peca",
}
EIXOS = (("forma", FORMAS), ("abertura", ABERTURAS), ("final", FINAIS))
DESCANSO = (8, 11)     # videos que cada peca descansa: sorteado a cada vez, para a volta nao ter intervalo fixo
HISTORICO = 1000       # quantos videos por canal ficam guardados (trio completo nunca repete dentro deles)
_TRAVA = threading.Lock()


def _le(arq):
    try:
        with open(arq, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _grava(arq, d):
    os.makedirs(os.path.dirname(arq), exist_ok=True)
    with open(arq + ".tmp", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(arq + ".tmp", arq)


def _tres(todas, usadas, reservadas):
    """3 opcoes ao acaso. Fora: as usadas ha pouco, as reservadas por roteiros rodando agora e as que ja vieram
    logo depois da ultima (para a ordem antiga nao voltar). Se faltar opcao, afrouxa nessa ordem."""
    bloq = usadas[-random.randint(*DESCANSO):]
    seguiu = {b for a, b in zip(usadas, usadas[1:]) if a == usadas[-1]} if usadas else set()
    for fora in (set(bloq) | reservadas | seguiu, set(bloq) | seguiu, set(bloq)):
        livres = [x for x in todas if x not in fora]
        if len(livres) >= 3:
            return random.sample(livres, 3)
    while len(livres) < 3:
        bloq = bloq[1:]
        livres = [x for x in todas if x not in bloq]
    return random.sample(livres, 3)


def sorteia(arq, canal):
    """-> (id do sorteio, [3 combinacoes {forma, abertura, final}]). Reserva na hora."""
    with _TRAVA:
        d = _le(arq)
        hist = d.get(canal or "-") or []
        usados = [h["escolhida"] for h in hist if h.get("escolhida")]
        pend = [o for h in hist if not h.get("escolhida") and time.time() - h.get("ts", 0) < 2 * 3600 for o in h.get("opcoes") or []]
        trios = {tuple(u.get(k) for k, _ in EIXOS) for u in usados}
        for _ in range(50):
            col = [_tres(list(tab), [u.get(k) for u in usados], {o.get(k) for o in pend}) for k, tab in EIXOS]
            if not trios.intersection(zip(*col)):
                break
        opcoes = [dict(zip(("forma", "abertura", "final"), t)) for t in zip(*col)]
        sid = uuid.uuid4().hex[:12]
        d[canal or "-"] = (hist + [{"id": sid, "ts": time.time(), "opcoes": opcoes}])[-HISTORICO:]
        _grava(arq, d)
    return sid, opcoes


def escolhe(arq, canal, sid, resposta):
    """Grava a combinacao que o diretor escolheu (1, 2 ou 3; sem resposta valida = 1) e a devolve."""
    with _TRAVA:
        d = _le(arq)
        for h in d.get(canal or "-") or []:
            if h.get("id") == sid:
                digitos = "".join(ch for ch in str(resposta) if ch.isdigit())
                n = int(digitos) if digitos in ("1", "2", "3") else 1
                h["escolhida"] = h["opcoes"][n - 1]
                _grava(arq, d)
                return h["escolhida"]
    return None


def pedido(opcoes):
    linhas = "\n".join(
        f"{i}) CONDUCAO: {o['forma']} ({FORMAS[o['forma']]}). ABERTURA: {o['abertura']} ({ABERTURAS[o['abertura']]}). "
        f"FINAL: {o['final']} ({FINAIS[o['final']]})." for i, o in enumerate(opcoes, 1))
    return ("ESTRUTURA OBRIGATORIA: escolha UMA das 3 combinacoes abaixo (a que os fatos da ficha sustentam melhor e que cumpre "
            "o titulo) e planeje o video inteiro nela. Nao troque partes entre elas nem crie outra.\n" + linhas + "\n")


def resumo(o):
    return f"conducao {o['forma']} ({FORMAS[o['forma']]}); abertura {o['abertura']} ({ABERTURAS[o['abertura']]}); final {o['final']} ({FINAIS[o['final']]})"


# ── Fidelidade narrativa como APOIO (31/dez): a referencia da o motor; a ordem do meio, a abertura e o final sao sorteados,
#    com memoria por referencia (o 2o e o 3o video da mesma referencia nao podem sair como o 1o).
MESMA_ORDEM = "Como na referencia"
ORDENS = {
    MESMA_ORDEM: "o meio segue a ordem das partes da referencia",
    "Comeca pela queda": "o meio abre no pior momento e depois mostra como se chegou ate ele",
    "Investigacao": "o meio e uma investigacao: cada parte e uma pista que responde uma duvida e abre outra",
    "Volta no tempo": "do presente para tras ate a origem, e so entao o desfecho",
    "Duas frentes": "o meio alterna duas linhas (duas pessoas, dois lados ou duas epocas) ate elas se cruzarem",
    "Do efeito a causa": "cada parte mostra primeiro a consequencia e depois o que a causou",
    "Degraus": "do menos grave ao mais grave, cada parte sobe um degrau",
    "Por temas": "cada parte e um lado diferente do assunto, sem seguir as datas",
}


def sorteia_fid(arq, canal, ref):
    """-> (id, [3 combinacoes {ordem, abertura, final}]). 1o video da referencia: ordem dela; depois, nunca a mesma."""
    with _TRAVA:
        d = _le(arq)
        hist = d.get(canal or "-") or []
        usados = [h["escolhida"] for h in hist if h.get("escolhida")]
        pend = [o for h in hist if not h.get("escolhida") and time.time() - h.get("ts", 0) < 2 * 3600 for o in h.get("opcoes") or []]
        desta = [h.get("escolhida") or (h.get("opcoes") or [{}])[0] for h in hist
                 if h.get("ref") == ref and (h.get("escolhida") or time.time() - h.get("ts", 0) < 2 * 3600)]
        cols = []
        for k, tab in (("abertura", ABERTURAS), ("final", FINAIS)):
            cols.append(_tres(list(tab), [u.get(k) for u in usados], {o.get(k) for o in pend} | {u.get(k) for u in desta}))
        if not desta:
            ordens = [MESMA_ORDEM] * 3
        else:
            ja = [u.get("ordem") for u in desta]
            livres = [x for x in ORDENS if x != MESMA_ORDEM and x not in ja]
            if len(livres) < 3:                       # a referencia ja usou quase todas: descansam as mais recentes
                livres = [x for x in ORDENS if x != MESMA_ORDEM and x not in ja[-4:]]
            ordens = random.sample(livres, 3)
        opcoes = [dict(zip(("ordem", "abertura", "final"), t)) for t in zip(ordens, *cols)]
        sid = uuid.uuid4().hex[:12]
        d[canal or "-"] = (hist + [{"id": sid, "ts": time.time(), "ref": ref, "opcoes": opcoes}])[-HISTORICO:]
        _grava(arq, d)
    return sid, opcoes


def marca_ref(arq, canal, sid, ref):
    """O nivel Leve usa o sorteio normal; anota de qual referencia saiu, para os niveis se enxergarem."""
    with _TRAVA:
        d = _le(arq)
        for h in d.get(canal or "-") or []:
            if h.get("id") == sid:
                h["ref"] = ref
                _grava(arq, d)


def pedido_fid(opcoes):
    linhas = "\n".join(
        f"{i}) ORDEM DO MEIO: {o['ordem']} ({ORDENS[o['ordem']]}). ABERTURA: {o['abertura']} ({ABERTURAS[o['abertura']]}). "
        f"FINAL: {o['final']} ({FINAIS[o['final']]})." for i, o in enumerate(opcoes, 1))
    return ("ESTRUTURA OBRIGATORIA DESTE VIDEO: escolha UMA das 3 combinacoes abaixo (a que os fatos da ficha sustentam melhor) e "
            "planeje o video inteiro nela. Ela vale mais que a abertura, a ordem e o final da referencia.\n" + linhas + "\n")


def resumo_fid(o):
    return (f"ordem do meio: {o['ordem']} ({ORDENS[o['ordem']]}); abertura {o['abertura']} ({ABERTURAS[o['abertura']]}); "
            f"final {o['final']} ({FINAIS[o['final']]})")
