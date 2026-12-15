"""Regua da referencia (14/dez): com Fidelidade narrativa, o roteiro final nao pode sair abaixo da referencia.

  momentos()  antes do plano: que CENAS/QUEDAS/FALAS/REVELACOES fazem a referencia prender, e o que pesquisar no assunto novo.
  pesquisa()  busca na web o equivalente de cada momento (vira fato na ficha, como os outros).
  julga()     depois de escrito: nota referencia x roteiro por eixo e o que reescrever.
Roda com as funcoes do roteirista_motor passadas em M (sem import circular).
"""
import json
import os

EIXOS = ("gancho", "cenas_vivas", "conflito_queda", "revelacoes_payoffs", "final")
FOLGA = 1          # nota ate 1 ponto abaixo da referencia = aviso; 2 ou mais = o roteiro nao sai


def ia():
    return os.environ.get("DG_ROT_REGUA_IA", "codex-cli:default")


def _json(M, sistema, pedido, cfg, log, etapa):
    a = ia()
    c = dict(cfg, roles={**cfg["roles"], "qa": a})
    return M.call_json("qa", sistema, pedido, c, etapa, log, only=a)


def momentos(M, title, original, cfg, log):
    d = _json(M, "Voce desmonta roteiros virais de YouTube. So JSON.", f"""TITULO NOVO (assunto a pesquisar): {title}

Leia o roteiro de REFERENCIA e liste os 6 a 10 momentos que mais prendem: cena viva (lugar, dia, o que a pessoa fazia), fala real de alguem,
queda/rejeicao/perigo e a volta, segredo ou revelacao, recompensa de uma promessa, gesto pessoal. Para cada um diga o que procurar sobre o
assunto NOVO para ter o equivalente VERDADEIRO (busca em ingles ou no idioma do assunto, com o nome da pessoa/lugar).
JSON: {{"momentos": [{{"tipo": "cena|fala|queda|segredo|payoff|gesto", "na_referencia": "o que acontece", "funcao": "por que prende", "buscar": "..."}}]}}

REFERENCIA:
{original}""", cfg, log, "regua_momentos")
    return [m for m in (d.get("momentos") or []) if isinstance(m, dict) and m.get("buscar")][:10]


def pesquisa(M, title, moms, cfg, log):
    """Duas chamadas com busca (metade dos momentos cada). -> textos com 1 fato JSON por linha."""
    partes = []
    for grupo in (moms[0::2], moms[1::2]):
        if not grupo:
            continue
        alvos = "\n".join(f"- ({m.get('tipo')}) {m['buscar']}" for m in grupo)
        try:
            partes.append(M.call("research", "Pesquisador de historias. Use busca na web. Nunca invente cena nem fala.", f"""TEMA: {title}
Ache material VERDADEIRO para contar uma historia, um item de cada vez:
{alvos}

Quero detalhes de cena (data, lugar, objeto, o que fez), falas entre aspas com quem disse e onde, momentos de queda, rejeicao, lesao, escandalo ou
perda e como saiu deles, e coisas que pouca gente sabe. 2 a 3 fatos por item, UM JSON POR LINHA, sem introducao:
{{"claim": "fato com nomes/datas/fala", "url": "http...", "publication": "...", "excerpt": "trecho da fonte (50-200 chars)", "source_type": "primaria|institucional|jornalismo|testemunhal|secundaria", "date": "YYYY-MM-DD", "confidence": "alta|media|baixa"}}""", cfg, "research", log))
        except Exception as e:                         # noqa: BLE001
            log(f"pesquisa de momentos falhou ({str(e)[:90]})")
    return partes


def bloco(moms):
    if not moms:
        return ""
    linhas = "\n".join(f"- {m.get('tipo')}: na referencia \"{str(m.get('na_referencia'))[:200]}\" -> funcao: {str(m.get('funcao'))[:120]}" for m in moms)
    return ("REGUA DA REFERENCIA (o roteiro final NAO pode ficar abaixo dela): cada momento abaixo precisa de um equivalente VERDADEIRO, tirado da ficha, "
            "contado como CENA (quando, onde, o que fez, o que disse), nunca como explicacao. Sem material para um momento: nao invente e nao repita "
            "numeros para preencher.\n" + linhas)


def julga(M, title, original, chs, results, cfg, log):
    texto = "\n\n".join(f"[[CAPITULO {i + 1}]]\n{results[i]}" for i in range(len(chs)))
    d = _json(M, "Voce e um editor-chefe exigente de retencao no YouTube. Compara sem piedade e sem elogio. So JSON.", f"""TITULO: {title}
Dê nota de 0 a 10 para a REFERENCIA e para o ROTEIRO NOVO em cada eixo: {', '.join(EIXOS)}.
gancho = os primeiros 30 s; cenas_vivas = cenas com lugar, acao e fala, contra explicacao; conflito_queda = ha alguem querendo algo, um obstaculo real e
uma virada; revelacoes_payoffs = o que se promete e entregue com algo novo; final = fecha a promessa e a abertura com forca.
Repetir o mesmo numero ou ideia derruba a nota. Onde o NOVO ficar abaixo, aponte os capitulos a reescrever e diga concretamente o que fazer com o
material que ja esta no roteiro ou na ficha (nunca pedir fato inventado, nunca desmentir o titulo).
JSON: {{"ref": {{"gancho": 8}}, "novo": {{"gancho": 6}}, "reescrever": [{{"cap": 1, "instrucao": "..."}}]}}

REFERENCIA:
{original}

ROTEIRO NOVO:
{texto}""", cfg, log, "regua_julga")
    ref, novo = d.get("ref") or {}, d.get("novo") or {}
    falta = {}
    for e in EIXOS:
        try:
            dif = float(ref[e]) - float(novo[e])
        except (KeyError, TypeError, ValueError):
            continue
        if dif > 0:
            falta[e] = dif
    if not ref or not novo:
        raise ValueError("a regua voltou sem notas")
    return {"ref": ref, "novo": novo, "abaixo": falta, "reescrever": d.get("reescrever") or []}
