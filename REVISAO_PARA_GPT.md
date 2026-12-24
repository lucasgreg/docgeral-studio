# Pedido de revisão (cole tudo no GPT)

Você é um revisor de roteiros de YouTube e de código. Gero documentários narrados em canais faceless, em vários idiomas.
Um assistente de IA ajustou a geração de roteiros. Confira, no CÓDIGO abaixo, se ele cumpre o que eu pedi. Não presuma que está certo.

## O que eu pedi
1. Mudar a duração não pode gerar repetição nem enchimento. Se faltar material real, o roteiro sai menor.
2. Poucos itens num vídeo longo (ex.: "3 coisas engraçadas de 1994"): os mesmos itens, com mais profundidade.
3. Biblioteca única de mecanismos narrativos para qualquer duração (hook, open loops, desenvolvimento progressivo, microtensões, tensões, escalada, rehooks, quebra de expectativa, payoffs intermediários, recontextualização, transições causais, vales, clímax, payoff principal, conclusão), mais ritmo, densidade, identificação emocional e imprevisibilidade.
4. Sem checklist, ordem obrigatória, rodízio ou quantidade mínima. Cada vídeo com curva própria, para não virar conteúdo em série.
5. Nunca inventar fatos, tensões ou revelações.
6. Sem complexidade artificial, prompts maiores sem necessidade ou chamadas novas de IA na curva narrativa.

## Como funciona
Pesquisa (Codex) -> plano (Claude) -> capítulos escritos em paralelo (DeepSeek) -> corte de repetição (DeepSeek).
No modo padrão NÃO há revisão de qualidade por IA depois da escrita, nem segunda conferência dos fatos.
Os ajustes foram testados só com IA simulada: nenhum roteiro real foi gerado com eles.

## Responda
a) Cada um dos 6 pedidos: cumprido, parcial ou não, citando a linha.
b) Instruções que se contradizem (ex.: "momento" x "momentos", regras de duração x curva livre, estrutura em % das referências x curva própria).
c) Onde o texto ainda pode sair repetitivo, padronizado, inventado ou fraco.
d) Até 5 correções, por ordem de impacto na retenção, sem aumentar custo sem necessidade.


## Código atual

### CRAFT_V2
```python
CRAFT_V2 = """Voce e um roteirista de elite de YouTube. O roteiro sera NARRADO (voice-over): escreva para o OUVIDO, com naturalidade de quem conta uma historia boa.

O QUE PRENDE O ESPECTADOR (principios, nao formulas):
- VALOR CEDO E SEMPRE: confirme logo a promessa do titulo e entregue a primeira descoberta relevante cedo. Cada trecho entrega algo concreto (um fato, uma cena, uma explicacao, uma virada); a curiosidade nasce do que foi entregue, nunca de suspense vazio.
- PROGRESSAO: as revelacoes ficam mais significativas ao longo do video; o fecho pode ressignificar o que ja foi mostrado, em vez de revelar algo escondido o video inteiro.
- CONTEXTO DENTRO DA CENA: explicacao entra quando o espectador precisa dela para entender o que esta acontecendo, nunca em bloco.
- ESPECIFICIDADE: nomes, numeros, lugares, objetos, datas. Nada generico ("muitas pessoas", "algo incrivel").
- NATURALIDADE: frases que alguem diria em voz alta no idioma do canal; ritmo variado conforme o momento; pergunta retorica so quando e genuina; sem "mas isso nao e tudo", sem teaser vazio, sem repetir o que ja foi dito, sem resumo no fim de cada capitulo, sem encher linguiça.
- NUNCA invente fatos. Se nao tiver certeza de um dado, use formulacao cautelosa ou omita.
- NUMEROS: escreva SEMPRE em ALGARISMOS (7, 1928, 2.750, "15 milhoes"). O estudio de video le os numeros do texto para montar os graficos.
- Saida: texto corrido de narracao, paragrafos separados por linha em branco. SEM titulos, SEM markdown, SEM marcacoes de direcao, SEM comentarios sobre o que voce fez."""
```

### HIERARQUIA
```python
HIERARQUIA = """HIERARQUIA DAS INSTRUCOES (quando duas regras discordarem, vale a de cima):
1. Precisao factual (so a ficha de pesquisa) e o CONTRATO DO TITULO.
2. Exigencias e configuracoes do dono do canal (CTA, venda, lista, duracao, proibidos, observacoes; e, no modo FIDELIDADE, a estrutura da referencia).
3. A DIRECAO CRIATIVA deste video (definida pelo diretor no plano).
4. Guia cultural e naturalidade da lingua.
5. Regras gerais de oficio."""
```

### PLANO_V2
```python
PLANO_V2 = """
COMO VOCE (DIRETOR CRIATIVO) DEVE USAR O MATERIAL DO CANAL:
- A ESTRUTURA MESTRE / BLUEPRINT acima e uma BIBLIOTECA de mecanismos que funcionaram nas referencias deste canal, NAO um molde. Escolha os mecanismos que servem a ESTE titulo, a ESTA pesquisa, a este publico e a esta duracao. Percentuais e curvas sao referencia flexivel (exceto no modo FIDELIDADE, em que a estrutura da referencia manda). Nao crie vale de tensao, capitulo de contexto ou suspense prolongado so porque aparecem na referencia; separe o que e marca do canal (voz, humor, tipo de abertura, tipo de payoff) do que foi acidente de um video.
- Preserve o que torna o canal diferente: voz, registro, humor, tipo de abertura, tipo de payoff, relacao com o espectador.
- Valor progressivo: a promessa do titulo e confirmada cedo; a primeira descoberta relevante vem logo; cada capitulo entrega algo concreto; as revelacoes crescem; o climax pode ressignificar o que ja foi mostrado. Nunca guarde todo o valor para o fim.
- Resolva AQUI os conflitos entre estrutura mestre, guia cultural, regras gerais e pedidos do dono (ex.: tom solene x conversacional: diga como equilibrar). O escritor NAO deve resolver conflito criativo sozinho.
- Extensao: distribua as palavras pela DENSIDADE da ficha e pela importancia narrativa (capitulo com mais fatos e momento forte = mais palavras); a soma deve ficar perto da DURACAO ALVO. Se a pesquisa nao sustenta essa duracao com qualidade, diga em "aviso_extensao" (sem encher).

ALEM do JSON pedido acima, inclua (o escritor de cada capitulo so vera o capitulo dele + estes campos, nunca a estrutura mestre crua):
- "direcao": texto da DIRECAO CRIATIVA deste video para o escritor: voz e registro, ritmo, humor, como abrir e fechar, quanto e que tipo de curiosidade usar, como equilibrar os conflitos acima, e os mecanismos do canal escolhidos para este video (com o como). Compacte redundancias, nao conhecimento: o tamanho que for preciso, sem repetir o que ja esta nas regras.
- "mapa_loops": [{"pergunta": "pergunta genuina que o video abre", "abre": 1, "fecha": 4}]  (toda pergunta aberta tem capitulo que a fecha)
- "aviso_extensao": "" ou o motivo de a pesquisa nao sustentar a duracao.
E, em CADA capitulo, alem dos campos ja pedidos:
- "entrega": o valor concreto que o espectador recebe aqui;
- "momento": o tipo de momento e a intensidade (ex.: "descoberta 6/10", "contexto dentro da cena 4/10", "climax que ressignifica 9/10");
- "revela": o que este capitulo revela (fatos exclusivos dele);
- "nao_repetir": o que ja foi contado antes e nao volta;
- "reservado": o que fica para capitulos posteriores (nao antecipar);
- "transicao": a funcao narrativa da passagem para o proximo (ex.: "a consequencia puxa a proxima pergunta");
- "words": as palavras deste capitulo pela densidade e importancia (nao todas iguais)."""
```

### REGRA_DURACAO
```python
REGRA_DURACAO = """
REGRAS DE DURACAO E NAO-REPETICAO (valem sobre a estrutura mestre):
- Tempo extra se preenche com CAMADA NOVA (caso, historia, erro comum, comparacao, objecao, exemplo), NUNCA reafirmando ou resumindo.
- Cada item/bloco tem um FORMATO proprio em "formato" (ex.: cena, erro comum, antes/depois, historia, duvida do espectador, teste pratico); dois seguidos nunca iguais.
- Ritual fixo (um teste, um bordao, um fecho-padrao) aparece em NO MAXIMO 3 itens do video, e voce diz em quais.
- Cada conselho, regra, ressalva ou conceito recorrente tem UM UNICO capitulo dono: liste em "ideias_proprias" do capitulo (frases curtas). Um conceito-lente do canal aparece no maximo 3 vezes, cada vez com algo novo.
- Nunca recapitule itens no meio do video ("ja vimos A e B"). Resumo, se houver, so no ultimo capitulo.
"""
```

### curva_instr
```python
def curva_instr(anteriores=""):
    """Pedido ao diretor: curva de retencao INEDITA por video, com uma biblioteca unica de mecanismos para qualquer duracao."""
    return """
CURVA DE RETENCAO DESTE VIDEO (crie do zero, a partir DESTA historia; nao e um molde):
- Biblioteca (para qualquer duracao): hook, open loops, desenvolvimento progressivo, microtensoes, tensoes, escalada narrativa, rehooks, quebra de expectativa, payoffs intermediarios, recontextualizacao, transicoes causais, vales narrativos, climax, payoff principal, conclusao.
- Nao e checklist, sequencia, rodizio nem quantidade minima: escolha quais usar, onde, quando, com que intensidade e frequencia, pela historia, o publico, a promessa do titulo, a duracao e a riqueza dos fatos. Video curto pode ser sofisticado; video longo pode ser simples.
- Sempre presentes como principios: ritmo, densidade de informacao, identificacao emocional e imprevisibilidade.
- A duracao muda a distribuicao e a profundidade: toda curiosidade tem recompensa, e o espectador nao passa muito tempo sem algo novo.
- Todo gancho e toda recompensa saem de um fato da ficha. Sem material, encurte: nunca invente nem repita.
No JSON, inclua "forma" (1 frase: o desenho desta curva) e, em cada capitulo, "momentos": lista em ordem de {"recurso": "...", "fato_ou_pergunta": "o que concretamente", "paga": "onde e como e respondido"}. "open_loop" e "rehook_end" podem ficar vazios onde a historia nao pedir.
""" + (("FORMAS JA USADAS NESTE CANAL (a deste video tem de ser claramente DIFERENTE na abertura, no desenho e no fecho):\n" + anteriores + "\n") if anteriores else "")
```

### formas_anteriores
```python
def formas_anteriores(canal_id, n=6):
    """O desenho das curvas (e o hook) dos ultimos roteiros do canal, para o proximo nao sair igual."""
    achou = []
    for d in sorted(glob.glob(os.path.join(DIRS["output"], "*")), reverse=True):
        try:
            if json.load(open(os.path.join(d, "meta.json"), encoding="utf-8")).get("profile") != canal_id:
                continue
            pl = json.load(open(os.path.join(d, "plano.json"), encoding="utf-8"))
            txt = " | ".join(str(x) for x in (pl.get("forma"), (pl.get("hook") or {}).get("idea")) if x)
        except (OSError, ValueError, AttributeError):
            continue
        if txt:
            achou.append("- " + txt[:300])
        if len(achou) >= n:
            break
    return "\n".join(achou)
```

### ganchos_instr
```python
def ganchos_instr(c):
    """O capitulo segue os momentos que o diretor criou para ELE."""
    ms = [m for m in (c.get("momentos") or []) if isinstance(m, dict)]
    base = ("RETENCAO: no ritmo que ESTA historia pede, com intervalos desiguais e sempre algo novo. Nunca anuncie o recurso, use frase pronta, repita ou invente.")
    if not ms:
        return base
    return base + "\nMOMENTOS PLANEJADOS PARA ESTE CAPITULO (em ordem; encaixe com naturalidade e pule o que os fatos nao sustentarem):\n" + "\n".join(
        f"- {m.get('recurso', '')}: {m.get('fato_ou_pergunta', '')}" + (f" (paga: {m.get('paga')})" if m.get("paga") else "") for m in ms)
```

### capacidade
```python
def capacidade(facts, itens):
    """Quantas palavras a ficha sustenta sem repetir. Calibrado no historico: biografias com 13-22 fatos sairam bem com 3.000-3.700; broches (62 fatos, 10 itens) repetiu ao pedir 7.500."""
    if itens:
        por_fato = 90 if len(itens) <= 5 else 35        # poucos itens: o video conta a historia de cada um a fundo
        return 450 + sum(min(3500, 220 + por_fato * sum(1 for f in facts if f.get("item") == k)) for k in range(len(itens)))
    return 600 + 170 * len(facts)
```

### aprofunda
```python
def aprofunda(itens, info, title, p, facts, cfg, log, falta=0, rodada=0):
    """Pesquisa uma camada nova por rodada (angulos NOVOS) quando a duracao pedida passa do que a 1a pesquisa sustenta. 3 itens por chamada."""
    camadas = ("historia ou caso concreto ligado ao item; o erro mais comum e por que acontece; como muda conforme ocasiao, estacao, corpo ou orcamento; "
               "onde quem entende DISCORDA ou a duvida que o publico teria; combinacao ou exemplo especifico")
    camadas = ["como comecou, quem fazia primeiro e por que pegou", "casos concretos: pessoas, cenas, lugares, datas e falas registradas",
               "reacoes da epoca, o que deu errado, polemicas e consequencias", "como acabou, o que veio depois e o que se diz hoje"][rodada % 4] + "; " + camadas
    grupos = []
    if itens:
        for i in range(0, len(itens), 3):
            g = [(k, itens[k]) for k in range(i, min(i + 3, len(itens)))]
            alvo = "\n".join(f"ITEM {k}: {it['nome']}\n  JA SABEMOS (nao repita): " +
                             " | ".join(f.get("claim", "")[:90] for f in facts if f.get("item") == k) for k, it in g)
            grupos.append((g, alvo))
    else:
        ja_ = "JA SABEMOS (nao repita): " + " | ".join(f.get("claim", "")[:90] for f in facts[-60:])
        angulos = ["origem e historia anterior ao que ja sabemos", "bastidores, pessoas, decisoes e conflitos", "numeros, dinheiro, lugares e comparacoes", "o que aconteceu depois, consequencias e o que se discute hoje"]
        grupos = [([], f"ANGULO DESTA BUSCA: {a}\n{ja_}") for a in angulos[:max(1, min(4, -(-int(falta) // 1700)))]]

    def um(gr):
        g, alvo = gr
        return call("research", "Pesquisador rigoroso. Use busca na web. Nunca invente: se nao achar, nao liste.",
                    f"""TEMA DO VIDEO: {title}
Publico: {p.get('language', '')} / {p.get('audience', '')}
O video ficou mais longo e precisa de MATERIAL NOVO, nao das mesmas ideias com outras palavras. Camadas: {camadas}.
{alvo}

Ate 2 buscas por item. 4 a 6 fatos NOVOS por item (ou 8 a 12 do tema, se nao houver itens), UM JSON POR LINHA:
{{"item": 0, "claim": "fato novo", "url": "http...", "publication": "...", "excerpt": "50-200 chars", "source_type": "primaria|institucional|academica|jornalismo|secundaria", "date": "YYYY-MM-DD", "confidence": "alta|media|baixa"}}
NAO invente. Fato que so reformula um que ja sabemos nao conta. Sem intro/conclusao.""", cfg, "research", log)
    novos = []
    with ThreadPoolExecutor(max_workers=4) as ex:
        for (g, _), fut in zip(grupos, [ex.submit(um, gr) for gr in grupos]):
            try:
                txt = fut.result()
            except Exception as e:                     # noqa: BLE001
                log(f"aprofundamento falhou num lote: {str(e)[:100]}")
                continue
            for ln in str(txt or "").splitlines():
                d = _linhas_json(ln)
                if not d:
                    continue
                fs = [f for f in parse_facts([ln]) if f.get("claim") and f.get("url")]
                if itens:
                    try:
                        k = int(d[0].get("item"))
                        nome = itens[k]["nome"] if k >= 0 else None
                    except (TypeError, ValueError, IndexError):
                        continue
                    for f in fs:
                        f.update(item=k, item_nome=nome, claim=f"[{nome}] {f['claim']}")
                novos += fs
    return dedup_and_number_facts(facts + novos)
```

### enxuga
```python
def enxuga(results, chs, sub_map, cfg, lang, log, itens=None):
    """Ultima passada: a IA barata le o roteiro INTEIRO e aponta trechos que repetem algo ja dito. So APAGA, e so o que o codigo confere:
    o trecho existe, a ideia original aparece ANTES dele (citacao literal) e o total apagado nao passa de 15%."""
    texto = "\n\n".join(f"[[CAPITULO {i + 1}]]\n{results[i]}" for i in range(len(chs)))
    try:
        d = call_json("qa", "Voce e editor de retencao. So corta, nunca reescreve.", f"""Roteiro narrado ({lang}). Os capitulos foram escritos em separado. Leia inteiro como o espectador.
Aponte trechos que o espectador JA OUVIU: mesma regra/conselho/explicacao/conceito dito de novo (mesmo com outras palavras), recapitulacao no meio do video,
rotulo de roteiro vazado na narracao, despedida ou "no proximo video" antes do final sobre algo que ainda vem neste video, paragrafo que so enche.
Cada corte: "trecho" = frases inteiras copiadas EXATAMENTE (o texto tem de continuar fluindo sem elas); "ja_dito" = frase copiada EXATAMENTE de um ponto ANTERIOR que ja disse aquilo (vazio so para rotulo vazado ou despedida fora de hora).
NAO corte: o nome/numero que abre cada item, venda (⟦CTA⟧), pedido de inscricao, resumo do ultimo capitulo.
Responda SOMENTE JSON: {{"cortes": [{{"trecho": "...", "ja_dito": "...", "motivo": "repeticao|recap|rotulo|despedida|enchimento"}}]}}

ROTEIRO:
{texto}""", cfg, "qa", log)
    except Exception as e:                             # noqa: BLE001 - nunca derruba o roteiro
        log(f"enxugamento pulado ({str(e)[:90]})")
        return
    cortes = [c for c in (d.get("cortes") or []) if isinstance(c, dict)]
    total = sum(len(results[i].split()) for i in range(len(chs))) or 1
    fora, n = 0, 0
    for c in cortes:
        t = str(c.get("trecho") or "").strip()
        antes = str(c.get("ja_dito") or "").strip()
        if len(t) < 6 or "CTA⟧" in t or len(t.split()) > 160 or (not antes and str(c.get("motivo")) not in ("rotulo", "despedida")):
            continue
        for i in range(len(chs)):
            pos = results[i].find(t)
            if pos < 0:
                continue
            anterior = "\n".join([results[j] for j in range(i)] + [results[i][:pos]])
            venda_ = any(m.start() < pos + len(t) and pos < m.end() for m in re.finditer(r"⟦CTA⟧.*?⟦/CTA⟧", results[i], re.S))
            # a frase curta que apresenta um item (o "titulo" falado dele) nunca sai; nem o fecho do video
            abre_item = any(len(fr.split()) <= 8 and any(_tem_talo(x, _norm_nome(fr)) for x in _talos(it))
                            for fr in re.split(r"(?<=[.!?…])\s+", t) for it in (itens or []))
            fecho = i == len(chs) - 1 and pos > 0.75 * len(results[i])
            insc = (i + 1) in sub_map and re.search(r"odeb|odb[eě]r|subscri|inscr|abonn|suscri|iscriv|подпи|підпи", t, re.I)
            if venda_ or insc or abre_item or fecho or (antes and antes not in anterior) or fora + len(t.split()) > 0.15 * total:
                break
            results[i] = re.sub(r"\n[ \t]*(\n[ \t]*)+", "\n\n", (results[i][:pos] + results[i][pos + len(t):]).replace("  ", " ")).strip()
            fora += len(t.split())
            n += 1
            break
    log(f"enxugamento: {n} trecho(s) repetido(s) cortado(s), {fora} palavras" if n else "enxugamento: nada repetido para cortar")
```

### Trecho do pedido do plano
```python
    plan_prompt = f"""{ctx}
{facts_in_plan}
{ITENS_PLANO}
TITULO DO VIDEO: {title}
{('NOTAS DO PRODUTOR: ' + extra) if extra else ''}
DURACAO ALVO: ~{total} palavras narradas.
{('ROTEIRO DE REFERENCIA (o video que viralizou; base da FORMULA, nao para traduzir):' + chr(10) + original + chr(10) + 'Antes dos capitulos, preencha "winning_formula": 8 a 12 itens curtos dizendo O QUE faz esse roteiro funcionar, OBRIGATORIAMENTE incluindo: (1) CONFLITO CENTRAL (o motor dramatico), (2) TESE e PERSPECTIVA NARRATIVA (angulo: critica, investigacao, denuncia, decadencia, revelacao, etc.), (3) NATUREZA DA ABORDAGEM (o que NÃO mudar: se e denuncia, nao virar inovacao; se e decadencia, nao virar superacao), (4) PROGRESSAO DRAMATICA e ESCALADA EMOCIONAL (como a tensao sobe, picos, jornada do espectador), (5) PROMESSA DO TITULO/THUMBNAIL (expectativa criada e como e cumprida/traida/superada), (6) LOGICA DO CLIMAX E CONCLUSAO (cadeia causal, revelacoes encadeadas, payoff final), (7) mecanismo do hook, (8) ganchos abertos e payoffs nos mesmos pontos, (9) ritmo e tom. No plano, o capitulo k cobre o k-esimo bloco de ~' + str(per) + ' palavras da referencia, na MESMA ordem; em "beats" liste as batidas reais daquele bloco (o que acontece, qual numero, qual virada) ja ADAPTADAS ao publico do canal; "adaptation_map" diz o que trocou e por que — a FUNCAO NARRATIVA de cada beat deve ser preservada, nao o fato em si. Mesmo mecanismo de hook do original, com palavras e exemplos do publico-alvo.') if original else ''}

Crie o PLANO COMPLETO do roteiro com EXATAMENTE {n} capitulos (~{per} palavras cada). Pense como estrategista de retencao: cada curiosidade aberta precisa de recompensa.
IMPORTANTE (FIDELIDADE NARRATIVA): o plano deve espelhar a ENGENHARIA DRAMATICA da referencia — mesmo conflito central, mesma tese/perspectiva, mesma natureza de abordagem, mesma progressao emocional, mesma logica do climax. Em cada capitulo, os "beats" devem cumprir a MESMA FUNCAO NARRATIVA dos beats correspondentes da referencia (ex.: se a referencia tem um beat de "revelacao chocante que quebra a expectativa", o novo capitulo deve ter um beat com essa mesma funcao, usando fatos do novo assunto). O "adaptation_map" deve explicar qual fato/evidencia nova cumpre a funcao do beat original. Se nao houver evidencia suficiente para um beat critico, marque no adaptation_map como "LIMITACAO: evidencias insuficientes para sustentar [funcao do beat original]" em vez de inventar.
Se ha adaptacao de outra cultura, crie o mapa de adaptacao (original -> equivalente na cultura-alvo).
{('VENDA ATIVADA: inclua no JSON o campo "ctas" com as chamadas de venda e em que capitulo entram. Posicao: ' + ('so no ultimo capitulo (tipo principal)' if venda.get('onde') == 'fim' else 'uma insercao curta no meio do video (tipo ponte) e a principal no ultimo capitulo') + f'; no maximo {min(2, int(venda.get("n_ctas") or 2))} no total. Em "objetivo", diga qual necessidade do PUBLICO DA OFERTA o roteiro ja despertou ali (nunca o problema especifico do video como algo que o produto resolve).') if venda else ''}
{'Em cada capitulo, liste em "facts" os IDs (ex.: "F3") dos fatos da ficha que ele vai usar (5 a 12 por capitulo; o mesmo fato pode aparecer em mais de um se necessario). Cada capitulo so recebera os fatos que voce listar.' if facts else ''}

Responda SOMENTE com JSON:
{{"title_promise": "cada promessa do titulo e COMO ela e cumprida (com o fato); nunca o que nao sera entregue",
 "hook": {{"type": "...", "idea": "como abrir em 30s"}},
 "winning_formula": ["..."],
 {SUB_PLANO if sub_on else ''}"adaptation_map": [{{"original": "...", "adapted": "..."}}],
 {'"ctas": [{"chapter": 3, "tipo": "ponte|principal", "objetivo": "o que essa chamada faz"}],' if venda else ''}
 "chapters": [{{"n": 1, "items": [], "title": "nome interno", "job": "funcao narrativa", "beats": ["batidas em ordem"], "facts": ["F1"], "open_loop": "pergunta aberta no capitulo",
   "payoff": "o que e entregue", "rehook_end": "gancho final p/ o proximo", "opens_with": "como abre (ponte do anterior)", "words": {per}}}]}}"""
    if v2:
        plan_prompt = HIERARQUIA + "\n\n" + plan_prompt + "\n" + PLANO_V2 + REGRA_DURACAO
        plan_prompt += '- "formato": o formato proprio do capitulo/itens dele; "ideias_proprias": [conselhos, regras e conceitos que SO este capitulo diz].\n'
        if not fid:
            plan_prompt += curva_instr(formas_anteriores(p.get("id")))
        ia_plano = os.environ.get("DG_ROT_PLANO_IA", "claude-cli:sonnet")
        cfg_pl = dict(cfg, roles={**cfg["roles"], "plan": ia_plano})
        sys_pl = "Voce e o DIRETOR CRIATIVO de um canal de YouTube: interpreta o material do canal e decide a direcao de cada video.\n\n" + CRAFT
        try:
            plan = call_json("plan", sys_pl, plan_prompt, cfg_pl, "plan", log, only=ia_plano)
            log(f"plano V2 (direção criativa) feito por {NOME_IA.get(prov_de(ia_plano), ia_plano)}")
        except Exception as e:                         # noqa: BLE001 - nunca cai calado no Codex (cota da pesquisa)
```

### Trecho do pedido de cada capítulo
```python
        return f"""{ctx_cap}
{facts_block(c)}
TITULO: {title}
PLANO GERAL: {plan_compact}
ROTEIRO COMPLETO (resumo dos capitulos):
{outline}

VOCE ESCREVE SOMENTE O CAPITULO {c['n']} de {len(chs)}: "{c.get('title','')}"
Funcao: {c.get('job','')}
Batidas (em ordem): {json.dumps(c.get('beats',[]), ensure_ascii=False)}
Pergunta em aberto: {c.get('open_loop','')}
Payoff: {c.get('payoff','')}
{('Termina com gancho: ' + str(c['rehook_end'])) if c.get('rehook_end') else ''}
Abertura/ponte: {c.get('opens_with','')}
{v2c}
{orig_block(idx)}
{('Capitulo anterior termina com: ' + prev_c.get('rehook_end','')) if prev_c else ''}
{('Proximo capitulo abre com: ' + next_c.get('opens_with','')) if next_c else ''}
{'ESTE E O CAPITULO DE ABERTURA: aplique a regra de HOOK com maxima forca; nada de saudacao.' if first else 'Continue direto da ponte, sem recapitular nem cumprimentar.'}
{('ESTE E O ULTIMO CAPITULO: ultima dica, um resumo curto, a venda principal e so entao a despedida.' if venda else 'ESTE E O ULTIMO CAPITULO: entregue o payoff final, uma conclusao com peso emocional e o CTA conforme as regras do canal. Nao resuma o video.') if last else ('Nao conclua o video; termine no gancho indicado.' if c.get('rehook_end') else 'Nao conclua o video; passe ao proximo assunto com naturalidade.')}
{cta_instr(c['n'])}
{sub_instr(c['n'])}
{itens_instr(c)}
{recap_instr(c)}
{'' if fid else ganchos_instr(c)}
{PRECISAO}
{extra_fix}
TAMANHO: {c.get('words', per)} palavras (±15%). DENSIDADE DE INFORMAÇÃO > CONTAGEM DE PALAVRAS.
PROIBIDO: repetir informações já ditas, recapitular o óbvio, encher linguiça para atingir contagem.
Cada frase deve avançar a narrativa ou trazer fato novo. Não recapitule itens anteriores. Nunca escreva rótulos ("Rehook", "Teste:", "Nota:", "Confissão"). Se a ficha acabar antes do tamanho, TERMINE: menor é melhor que repetido. Escreva apenas a narracao."""

    use_qa = job.get("qa", True)

    def cycle(i):
```
