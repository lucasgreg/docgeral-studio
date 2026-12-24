# Diagnóstico narrativo do Roteirista: como a inteligência dos canais chega (ou não) ao texto

> Somente leitura: nada foi alterado. Base: código real de `estudio/roteirista_motor.py` (a última `generate()`, ~l.3790-4330) e `estudio/roteirista.py`, mais os 11 canais em `dados/roteirista/canais/`. Data: 11/dez/2026.
> **[MEDIDO]** = visto no código ou nos dados · **[INFERIDO]** = conclusão a partir do código, ainda sem teste com roteiro real.

---

## 0. Como o roteiro é montado hoje (resumo fiel)

1. **Contexto do canal (`ctx`)**, montado uma vez: `profile_block` + `blueprint_block` (+ `FIDELIDADE` quando ligada).
   - `profile_block`: nome, idioma ("soe nativo, nunca tradução"), público, **guia cultural inteiro**, aviso de adaptação cultural, campos opcionais (voz, formato, regras de estilo, proibidos, CTA, observações) e o bloco de venda.
   - `blueprint_block`: a **estrutura mestre do canal** (`master_blueprint`) em **JSON cru**. Quando não existe, vão os blueprints de cada referência. Cabeçalho: "aplique os PRINCÍPIOS e crie estrutura PRÓPRIA".
2. **Pesquisa (Codex)**: gera a ficha F1…Fn.
3. **Plano**: `call_json("plan", CRAFT, ctx + ficha inteira + itens + título + duração + [referência] + formato JSON)`. **IA: Codex (modelo padrão).** O Claude só entra como reserva, com o "sim" do usuário.
4. **Capítulos em paralelo (DeepSeek)**: todos escritos ao mesmo tempo. Cada um recebe:
   - `ctx` **inteiro** (estrutura mestre + guia);
   - os fatos dele com URL e trecho;
   - o plano compacto (sem os capítulos);
   - o sumário de 1 linha por capítulo;
   - as próprias batidas, open loop, payoff, rehook e abertura;
   - **só a frase de gancho** do capítulo anterior e a de abertura do próximo;
   - instruções de CTA, itens e recap;
   - `PRECISAO`;
   - tamanho.
5. **Revisão por capítulo (DeepSeek, `qa`)**: compara com o plano e a ficha, com foco forte em auditoria fatual e anti-redundância. **Não recebe `ctx`** (nem estrutura mestre nem guia cultural); recebe só a função e o gancho do capítulo.
6. **Correção**: com qualquer problema "alto", o capítulo inteiro é **reescrito** com a lista de problemas.
7. **Conferências locais e globais pontuais**: itens presentes, CTAs, dados fora da ficha, promessa do título, recap. Cada uma reescreve trechos ou o fecho.
8. **Montagem**: os capítulos são concatenados.

Tamanho real da estrutura mestre [MEDIDO]: **10,5 mil a 25,6 mil caracteres** por canal (~3 a 7 mil tokens). Guia cultural: 2,2 a 3 mil caracteres. 7 das 11 estruturas mestre foram feitas pelo Claude e 4 pelo Codex.

---

## 1. O que o Studio já faz corretamente

- **Separação entre fatos e estilo.** A ficha numerada, os status (CONFIRMADO, CONTRADITO, NÃO_COMPROVADO), `PRECISAO`, `audita_dados` e a revisão fatual seguram bem os números. O contrato do título garante que a promessa é **cumprida** ("espírito, não letra").
- **A estrutura mestre já é rica e certa no conteúdo.** Ela já diz "dente de serra", "a revelação principal de cada bloco chega no 1º ou 2º terço", "respostas pequenas e frequentes" e "o clímax reinterpreta a tese inicial". Ou seja, a **entrega progressiva de valor e o clímax que ressignifica já estão descritos nos dados**. O problema é o que acontece com eles (seções 2-3).
- **O guia cultural é bom e prático:** registro, nativo × traduzido, humor, referências.
- **A referência não é copiada:** o blueprint extrai mecânica, não frases ("aplique os PRINCÍPIOS, crie estrutura PRÓPRIA").
- **Modo Fidelidade:** cada capítulo recebe o trecho correspondente da referência, e a revisão barra batida omitida ou reordenada.
- **O plano por capítulo** (`job`, `beats`, `open_loop`, `payoff`, `rehook_end`, `opens_with`) é a peça certa para passar intenção ao escritor.
- **O prompt de capítulo já proíbe enrolação** ("DENSIDADE > CONTAGEM", "não recapitule") e tem tolerância de ±15% no tamanho.
- **Economia:** a escrita (o maior volume) está no DeepSeek, pela API.

---

## 2. O que existe no planejamento, mas não chega à escrita

1. **A curva de tensão e o padrão de payoff não viram decisões concretas por capítulo.** O plano pede `beats/open_loop/payoff`, mas não pede **"o que é entregue de valor aqui"** nem **"o nível de tensão / o tipo de momento"**. O escritor recebe a curva só como JSON genérico dentro do `ctx` e precisa adivinhar em que ponto dela está.
2. **`winning_formula`** (no modo Fidelidade) e **`title_promise`** vão para o `plan_compact`, mas misturados com o resto. Não há uma ordem explícita do tipo "neste capítulo, cumpra o item 3 da fórmula".
3. **Os conflitos entre fontes de estilo não são resolvidos no plano** (ver a seção 4). O plano não tem um campo de "direção de voz" que diga como equilibrar estrutura mestre, guia e CRAFT.
4. **A revisão por capítulo não conhece a estrutura mestre nem o guia cultural.** O "soa traduzido / não nativo" é julgado sem o guia que define o que é nativo para aquele canal.
5. **Os fatos que o capítulo vizinho já usou** não são informados ao escritor. Ele recebe os IDs dele, mas não sabe quais fatos os outros capítulos vão contar.

---

## 3. O que chega à escrita, mas provavelmente não é executado [INFERIDO]

1. **A estrutura mestre inteira em todo capítulo.** São 3-7 mil tokens de mecânica do vídeo **todo** (hook, atos com %, ending, CTAs da referência…) para escrever **um** capítulo. O DeepSeek tende a:
   - aplicar regras que não são do capítulo dele (hook no meio, "recap" de fecho);
   - diluir a atenção nas instruções específicas (beats, payoff).
2. **Continuidade real.** Como a escrita é paralela, o capítulo N não vê o **texto** do N-1, só uma frase de gancho prevista. Riscos:
   - ponte "anunciada" que não casa com o que o anterior realmente disse;
   - o mesmo fato, cena ou argumento contado duas vezes em capítulos diferentes (o anti-redundância da revisão só olha **dentro** do capítulo);
   - um open loop aberto num capítulo que nenhum outro fecha;
   - o mesmo maneirismo ou abertura retórica em vários capítulos ("Imagine…", pergunta retórica no começo de todos).
3. **"Microtensões a cada 3-5 frases" + "sempre há uma pergunta em aberto" + rehook obrigatório em todo capítulo (CRAFT).** Aplicadas ao pé da letra por um modelo de execução, geram **suspense artificial**: perguntas retóricas em série, "mas isso não é tudo", teasers vazios. É o contrário do "curiosidade sustentada por valor entregue".
4. **Tamanho como meta.** A revisão marca "curto demais" abaixo de 75% e manda expandir. Somado ao `per` fixo (total ÷ capítulos), isso empurra para enchimento quando a pesquisa do capítulo é rala, mesmo com a regra "densidade > contagem".
5. **A correção reescreve o capítulo inteiro**, que pode perder qualidade que já estava boa e não resolve problemas entre capítulos.

---

## 4. Conflitos entre estrutura mestre, guia cultural e CRAFT [MEDIDO nos textos]

| Tema | CRAFT (fixo para todos os canais) | Estrutura mestre (exemplo: famílias ricas UK) | Guia cultural (UK) |
|---|---|---|---|
| Tensão | "sempre uma pergunta aberta"; microtensão a cada 3-5 frases | "o meio pode ter um vale longo de explicação (3-5)"; "fecho é um vale reflexivo" | — |
| Tom | retenção agressiva, ganchos | "didático, investigativo, equilibrado, sem posicionamento forte" | "autoridade calma, com ironia; evite o tom 'INSANE secrets!'" |
| Ritmo de frase | "alterne curtas e médias" | média de 17 palavras, frases longas com enumerações | contrações, registro articulado |
| Fecho | "conclusão com peso emocional, não resuma" | "payoff final = tese unificadora, **com as origens recapituladas em lista**" | — |
| Hook | "promessa concreta + pergunta" nos 15-30 s | "0-5%: reconhecimento + enigma + escala com números + prometer clímax" | — |

Hoje o DeepSeek recebe **os três ao mesmo tempo, sem hierarquia**, e resolve sozinho em cada capítulo. Pode resolver de um jeito diferente a cada capítulo, e a voz oscila.

Também há **redundância**: CRAFT, estrutura mestre (`pacing`, `voice`, `transitions`, `retention_devices`) e guia dizem coisas parecidas com palavras diferentes. São milhares de tokens repetidos em todo capítulo.

---

## 5. Gargalos narrativos prováveis

1. **Ninguém lê o roteiro inteiro como experiência contínua.** Não há auditoria global. As conferências globais que existem são pontuais (itens, CTA, promessa, dados).
2. **O plano é feito pelo Codex**, que hoje está sendo poupado para a pesquisa. É a etapa criativa mais importante e não está com a IA criativa (Claude).
3. **Escrita paralela sem memória do texto vizinho**: o principal risco de repetição e de ponte artificial.
4. **CRAFT genérico e "agressivo" igual para todos os canais**: conflita com canais de tom calmo (UK, nostalgia BR, dicas tchecas).
5. **Contextualização**: a estrutura mestre de vários canais prevê "vale de explicação". Sem um plano que diga onde a contextualização se **integra à cena**, ela tende a virar bloco.
6. **Valor tardio**: o plano não tem o campo "primeira descoberta relevante em X%" nem "o que já foi entregue até aqui". A regra "não guardar tudo para o fim" depende da boa vontade do modelo.

---

## 6. Proposta de distribuição entre as IAs

| IA | Faz | Chamadas por roteiro |
|---|---|---|
| **Codex** | pesquisa, descoberta da lista, contrato do título (prova), verificação | as mesmas de hoje (~5-10) |
| **Claude** | (a) **Direção criativa + plano**, numa chamada só: lê estrutura mestre, guia, perfil, ficha, título, duração e referência; resolve os conflitos; devolve o plano por capítulo com "valor entregue", tipo de momento, fatos exclusivos e uma **diretriz de voz** curta e já resolvida. (b) **Auditoria criativa global**: uma chamada com o roteiro montado, devolvendo **correções cirúrgicas** (trecho → problema → instrução). | **2** |
| **DeepSeek** | escrita dos capítulos, revisão fatual por capítulo, correções cirúrgicas pedidas pelo Claude, descrição, classificações | as mesmas de hoje + as correções pontuais |

Análise de referências, estrutura mestre e guia cultural já são feitos uma vez por canal (7 de 11 pelo Claude). **Continuam como estão**, e são reaproveitados sem chamadas novas.

---

## 7. Mudanças mínimas necessárias (sem criar etapa nova além da auditoria)

1. **O plano passa para o Claude** (`roles.plan` = `claude-cli:sonnet`). O Codex vira reserva do plano e o DeepSeek a última reserva. O Claude, quando é a IA da própria etapa, não pede "sim" (a regra do "sim" vale para o Claude como **reserva**).
2. **O prompt do plano ganha 3 campos por capítulo** e 1 bloco global (custo: algumas linhas no JSON de saída):
   - `entrega`: o valor concreto que o espectador recebe ali (micro-payoff genuíno);
   - `momento`: tipo e nível de tensão (ex.: "descoberta 6/10", "contexto integrado à cena 4/10", "clímax que ressignifica 9/10");
   - `nao_repetir`: o que já foi contado antes e não deve voltar;
   - global `direcao`: **5-8 linhas** que resolvem os conflitos (tom, ritmo de frase, quanto suspense, como fechar), específicas deste vídeo.
   - Regra no prompt: "a estrutura mestre é uma **biblioteca de mecanismos**, não uma fórmula; percentuais são referência, exceto no modo Fidelidade; não crie vale, contexto ou suspense só porque aparecem na referência; confirme a promessa cedo; a primeira descoberta relevante vem logo; o clímax pode ressignificar em vez de esconder."
3. **O capítulo do DeepSeek deixa de receber a estrutura mestre crua.** Recebe a `direcao` (curta, já resolvida), o guia cultural (curto, essencial para a fala nativa), o plano do capítulo e os fatos. **Prompt menor e mais claro.** No modo Fidelidade, continua com o trecho da referência.
4. **CRAFT mais leve e sem conflito.** Tirar as metas mecânicas ("microtensão a cada 3-5 frases", "sempre uma pergunta aberta") e trocar por "curiosidade sustentada por valor entregue; sem suspense artificial; siga a DIREÇÃO do plano". O resto (números em algarismos, nada de inventar, para o ouvido) fica.
5. **Continuidade sem perder velocidade**, escolhendo uma das opções:
   - **(a)** escrita em **2 ondas**: capítulos ímpares primeiro, depois os pares recebendo o **final real** do anterior e o **começo real** do seguinte (~2x o tempo de escrita, mesmo custo);
   - **(b)** manter o paralelo e deixar a **auditoria global** do Claude consertar as pontes (mais barato, depende da auditoria).
   - Recomendação: **(b)** primeiro, **(a)** só se as pontes continuarem ruins.
6. **Auditoria criativa global (Claude, 1 chamada).** Recebe o roteiro montado + o plano + a direção. Devolve **no máximo ~10-15 correções** em JSON: `{trecho exato, problema (repetição | ponte | revelação tardia | contexto em bloco | loop sem fecho | promessa | suspense artificial | ritmo), instrução}`. O DeepSeek aplica cada correção **só no parágrafo apontado** (o mecanismo de busca e troca já existe na adaptação cultural). Sem nota numérica de "retenção prevista".
7. **A revisão por capítulo (DeepSeek) continua**, mas focada no fatual. A parte de "retenção" sai, porque a auditoria global faz melhor. Ela passa a receber o guia cultural, para julgar a naturalidade.
8. **Meta de tamanho mais flexível:** "curto demais" só abaixo de 60%, sem mandar "expandir" quando o capítulo não tem fatos suficientes. O plano distribui as palavras pela densidade da ficha, não por `total/n`.

---

## 8. Impacto nas cotas [ESTIMADO]

| | Hoje | Proposta |
|---|---|---|
| Codex | pesquisa + **plano** (~5-10 chamadas) | só pesquisa (**−1 chamada**, justamente a mais pesada sem busca) |
| Claude | 0 (só reserva com "sim") | **2 chamadas**: plano (~15-30 mil de entrada; ~4-7 mil de saída) + auditoria (roteiro de 3-6 mil palavras ≈ 5-9 mil de entrada; ~1-2 mil de saída). Com as flags leves já usadas no roteirista (base ~800 tokens). |
| DeepSeek | capítulos com `ctx` cheio (~5-9 mil tokens a mais por capítulo) | capítulos **menores** (sem a estrutura mestre crua); + ~10-15 correções curtas |

- **Claude por roteiro:** ~25-45 mil tokens de entrada e ~6-9 mil de saída. Pelo histórico (o diretor de vídeo com as flags leves gastou ~125 mil de entrada num vídeo), dá para **vários roteiros por janela de 5 h**. Vale medir com `claude_usage`.
- **Risco:** com o Claude sem cota, o plano cai no Codex, depois no DeepSeek, e a auditoria é **pulada** (não bloqueia o roteiro).

---

## 9. Estratégia de comparação (mesma pesquisa, mesmas referências)

1. Escolher **6 títulos reais** de canais diferentes: UK (tom calmo), Sul-Africano (sobrevivência), Tcheco (dicas/opinião), Nostalgia BR, Marcas USA e um com **Fidelidade** ligada.
2. Para cada um, **congelar a pesquisa**: guardar `fatos` + contrato + itens (os campos `fatos_prontos`/`itens_prontos`/`contrato_pronto` já existem). As duas versões usam a **mesma ficha**: nenhum Codex extra.
3. Gerar **A = pipeline atual** e **B = pipeline novo** com a mesma ficha e o mesmo canal.
4. **Comparação cega:** o usuário (e, se quiser, um juiz de IA que não sabe qual é qual) lê os dois e marca, por roteiro:
   - em que % do texto a promessa foi confirmada;
   - repetições entre capítulos;
   - perguntas retóricas sem entrega;
   - "parece traduzido";
   - o que ficou para o fim.
   - Métricas locais automáticas: frases repetidas entre capítulos, contagem de "?" por capítulo, posição do primeiro fato com número, palavras por capítulo × fatos usados.
5. **Depois**, quando der, publicar 2-3 pares no mesmo canal e olhar a retenção nos primeiros 30 s e a média (sem fazer análise individual agora).

---

## 10. Plano de implementação e rollback

| Passo | O que | Liga/desliga |
|---|---|---|
| 0 | Backup de `roteirista_motor.py`, `roteirista.py`, `dados/roteirista/config.json` | — |
| 1 | Prompt do plano: campos `entrega`, `momento`, `nao_repetir`, `direcao` + regra "biblioteca de mecanismos" | `DG_ROT_PLANO_V2=0` volta ao prompt antigo |
| 2 | Papel `plan` → Claude (Codex e DeepSeek de reserva) | config.json (`roles.plan`) |
| 3 | Capítulo recebe `direcao` + guia, não a estrutura mestre crua; CRAFT sem metas mecânicas | `DG_ROT_CTX_ENXUTO=0` |
| 4 | Revisão por capítulo só fatual + guia; limite de tamanho mais flexível | `DG_ROT_QA_V2=0` |
| 5 | Auditoria global do Claude + correções cirúrgicas do DeepSeek | `DG_ROT_AUDITORIA=0` |
| 6 | (Só se precisar) escrita em 2 ondas | `DG_ROT_ONDAS=1` |
| 7 | Comparação A/B com os 6 títulos (seção 9) | — |

- **Rollback:** cada passo tem um interruptor. Também dá para voltar ao arquivo de backup inteiro.
- **Nada muda:** dados dos canais (estrutura mestre, guias, blueprints, referências), Fidelidade, adaptação, contrato do título, rigor fatual.

**Ordem sugerida:** 1-3 juntos (o coração da mudança), comparar, depois 4-5, comparar de novo.

---

## Resumo para decisão
- **A inteligência existe e está boa nos dados.** O problema é a **entrega**: a estrutura mestre crua vai para cada capítulo, sem hierarquia com o CRAFT e o guia, e quem decide é o DeepSeek, capítulo por capítulo, sem ver os vizinhos.
- **Mudança mínima de maior efeito:**
  1. o Claude faz **um** plano que já resolve a direção;
  2. o DeepSeek recebe instrução curta e sem conflito;
  3. o Claude faz **uma** auditoria global com correções cirúrgicas.
- **Custo:** −1 chamada do Codex, +2 do Claude, capítulos do DeepSeek mais baratos.
