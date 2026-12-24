# Diagnóstico técnico: uso do Codex CLI no Doc Geral Studio

> Este relatório é **somente leitura**. Nada foi alterado para escrevê-lo. Não há chaves, tokens nem credenciais aqui.
> Data: 11/dez/2026. Máquina: Mac (Apple M3), macOS (Darwin 25.6).
> Legenda: **[MEDIDO]** = tirado de log ou comando real · **[ESTIMADO]** = conta a partir do código · **[CÓDIGO]** = o que o código faz.

---

## 1. Arquitetura

### 1.1 O que é o Studio
O Studio é um servidor Python local (`estudio/studio.py`, só escuta `127.0.0.1:7788`) com uma tela HTML. Ele tem duas partes:
- **Roteiros** (`estudio/roteirista.py` para trabalhos e fila, `estudio/roteirista_motor.py` para o pipeline): transforma um título em roteiro narrado, com pesquisa na web, plano, capítulos e revisão.
- **Vídeos** (`motor/diretor.py`, `motor/llm.py`, `motor/codex_esp.py`): transforma um roteiro em MP4.

### 1.2 Como o Claude Code e o Codex entram
O Studio **não** usa o Claude Code nem o Codex como agentes de programação. Ele os chama como **CLIs de linha de comando, sem estado**. Cada chamada é um processo novo:
- **Codex CLI** (`codex exec`), com o login ChatGPT **Plus** do usuário. O limite é de 5 h, mais um limite semanal.
- **Claude CLI** (`claude -p`), com o login Claude Pro/Max do usuário.
- **DeepSeek**, pela API HTTP (`deepseek-chat`, chave em `dados/chaves.json`).
- Gemini (API) só nos vídeos. O AGY (Antigravity) foi **removido de tudo** em 10/dez (`DG_ROT_AGY`/`DG_USA_AGY` = 0).

Não existe sessão nem conversa entre chamadas. Todo contexto vai **dentro do prompt** de cada chamada.

### 1.3 Papéis nos roteiros: `dados/roteirista/config.json` [MEDIDO]
```json
"roles": {
  "research":  "codex-cli:default",   // pesquisa na web
  "plan":      "codex-cli:default",   // plano dos capítulos (e curadoria/adaptação)
  "blueprint": "codex-cli:default",   // análise de roteiros de referência (estrutura narrativa)
  "draft":     "deepseek:deepseek-chat",  // escrita dos capítulos
  "qa":        "deepseek:deepseek-chat",  // revisão, classificações baratas, divisão das promessas do título
  "desc":      "deepseek:deepseek-chat"   // descrição do vídeo
}
```

### 1.4 Fila de reserva: `roteirista_motor.call()` [CÓDIGO]
- A IA da etapa vai primeiro. Depois vêm as reservas de `ORDEM_RESERVA`.
- **research:** só Codex e Claude (precisa de busca na web).
- **Outras etapas:** o Codex é tirado da reserva quando a etapa não é do Codex (regra de 9/dez para poupar a cota).
- **Claude sempre por último.** Quando ele vai entrar como reserva, o trabalho **pausa** e pergunta ao usuário: "Tentar de novo", "Continuar com o Claude" ou "Cancelar".
- **Erros:**
  - Erro de cota (`LIMITE_RX`): a IA sai da fila até o horário informado e a **mesma** chamada segue na próxima.
  - Login expirado (`LOGIN_RX`): a IA sai por 30 min.
  - Queda de rede (`REDE_RX`): a mesma IA é tentada até 4 vezes, com espera crescente.
  - Resposta vazia conta como erro.
- **Concorrência máxima por provedor:** `codex-cli: 6`, `deepseek: 16`, `claude-cli: 8`.

### 1.5 Autenticação
- **Codex:** OAuth do ChatGPT em `~/.codex/auth.json`. A "casa limpa" do Studio (`dados/codex_leve/`) tem só um **link simbólico** para esse arquivo; ele nunca é copiado.
- **Claude:** login do CLI no Keychain.
- **DeepSeek:** chave de API.

### 1.6 Modelos
- **Codex, pesquisa (`--search`):** `gpt-6-luna` (modelo leve; `DG_CODEX_MODELO_PESQUISA`).
- **Codex, plano e blueprint:** modelo padrão da conta (`gpt-6.2-sol` no catálogo do CLI).
- **Esforço de raciocínio:** `model_reasoning_effort="low"` em todas as chamadas dos roteiros (`DG_CODEX_ESFORCO`).
- **Claude:** `--setting-sources ""` com system prompt curto (o roteirista). O diretor de vídeo usa `sonnet`.

---

## 2. Fluxo de geração de um roteiro

Função principal: `roteirista_motor.generate()` (a última cópia no arquivo, ~linha 3790). O arquivo tem cópias antigas mortas de `generate`/`adapta`; vale a última definição.

| # | Etapa | Função | IA (papel) | Codex? | Busca web |
|---|---|---|---|---|---|
| 0 | Natureza do título (lista? factual × opinião?) | `natureza_do_titulo` | DeepSeek (`qa`) | não | não |
| 1 | **Contrato do título**: separar as promessas | `contrato_do_titulo` | DeepSeek (`qa`) | não | não |
| 1b | **Contrato do título**: provar cada promessa | `contrato_do_titulo.prova` | **Codex (`research`)** | **1 por promessa (0-6; costuma ser 0-3)** | sim (até 4 buscas) |
| 2 | Lista do título: descobrir os N itens (só título com número) | `descobre_lista` | **Codex (`research`)** | **1 por rodada, até 2 rodadas** (3 ângulos juntos desde 10/dez) | sim (até 8 buscas) |
| 2' | Curadoria (lista de opinião) | `curadoria` | Codex (`research`), depois `plan` | 1-3 | sim |
| 3a | Pesquisa por item (lista) | `pesquisa_por_item` | **Codex (`research`)** | **⌈N/3⌉** (lotes de 3 desde 10/dez; o contexto vai no último lote) | sim (até 3 buscas por item) |
| 3a' | Itens de reserva (quando algum ficou "fraco", com menos de 3 fatos com fonte) | idem | Codex | 0 a ⌈r/3⌉ | sim |
| 3b | Pesquisa normal (título sem lista) | `research()` em `generate` | **Codex (`research`)** | **3 (um por ângulo)** | sim (até 3 buscas cada) |
| 4 | Verificação independente dos números | `verifica_fatos` | Codex (`research`, `only=`) | **0-1** (até 20 fatos; cache de 30 dias) | sim |
| 5 | **Plano** dos capítulos | `call_json("plan", CRAFT, plan_prompt)` | **Codex (`plan`, modelo padrão)** | **1** (2 se o JSON vier inválido) | não |
| 6 | Capítulos, revisão e correção, em paralelo | draft/qa | DeepSeek | não | não |
| 7 | Conferências locais (itens, CTAs, dados fora da ficha, promessa) | regex + DeepSeek | DeepSeek | não | não |
| 8 | Descrição | `desc` | DeepSeek | não | não |
| — | Análise de referência (só quando o canal ganha referência nova, não por roteiro) | `blueprint`/`master`/`culture` | Codex | 1-3 por referência | não |

### 2.1 Chamadas do Codex por roteiro [ESTIMADO pelo código atual]
| Tipo de título | Chamadas Codex |
|---|---|
| Sem lista (ex.: "Como a gente vivia em 1993") | contrato 0-3 + pesquisa 3 + verificação 0-1 + plano 1 ≈ **5-8** |
| Lista de 5 | contrato 0-3 + descoberta 1-2 + itens 2 + verificação 0-1 + plano 1 ≈ **5-9** |
| Lista de 9 | contrato 0-3 + descoberta 1-2 + itens 3 + verificação 0-1 + plano 1 ≈ **6-10** |
| Lista de 15 | … itens 5 … ≈ **8-12** |

**Antes de 10/dez**, uma lista de 9 fazia ~16: 3 chamadas de descoberta, 9 por item, 1 de contexto, contrato, verificação e plano.

### 2.2 O que vai e o que volta
- **Pesquisa (ida):** título, notas, idioma/público, critério da lista, itens com grafias e fontes já achadas, limites de busca e um **formato de saída em JSON Lines**.
- **Pesquisa (volta):** 1 JSON por fato, com `claim`, `url`, `publication`, `excerpt`, `source_type`, `date`, `confidence` (e `item` quando vem em lote).
- **Plano (ida):** instruções de ofício (`CRAFT`), blueprint/estrutura mestre do canal, guia cultural, contrato do título, **toda a ficha de fatos numerada (F1…Fn)**, itens obrigatórios, roteiro de referência (no modo Fidelidade) e o formato JSON do plano.
- **Plano (volta):** JSON com `chapters[]`; cada capítulo traz `beats`, `facts` (IDs) e `items`.

### 2.3 Como a pesquisa pesa na qualidade
- Os capítulos (DeepSeek) recebem **só os fatos que o plano listou** para eles. Sem ficha, não há número no texto.
- **Regras de rigor:**
  - título factual com menos de 6 fatos com fonte **para** o roteiro (`RoteiroParado`);
  - item com menos de 3 fatos com fonte é "fraco" e é trocado pela reserva;
  - `audita_dados` (local) pega número fora da ficha e manda corrigir.
- O contrato do título garante que o roteiro **cumpre** o clickbait com um dado real ("ENTREGA"/"ANCORA") e para em caso de "FALSO".

---

## 3. Configuração atual do Codex

### 3.1 Versão [MEDIDO]
`codex-cli 0.170.0`

### 3.2 Comando exato: roteiros (`roteirista_motor._call_codex_cli`) [CÓDIGO]
```bash
# cwd = pasta temporária vazia (tempfile.mkdtemp(prefix="rot_")), apagada no fim
# env: CODEX_HOME=<Studio>/dados/codex_leve
codex [--search] exec --skip-git-repo-check -s read-only --ephemeral --json -o <cwd>/out.txt \
  -c model_reasoning_effort="low" \
  -c model_instructions_file=<Studio>/dados/codex_leve/instrucoes.txt \
  -c mcp_servers={} \
  [-m gpt-6-luna]        # só quando --search (pesquisa) e modelo "default"
  -                      # o prompt vai pelo stdin: (system + "\n\n" + prompt)
```
- `--search` só no papel `research`.
- `--ephemeral`: a sessão não é gravada em disco, sem histórico.
- `--json`: eventos em JSONL no stdout, usados só para ler `turn.completed.usage`.
- `-o`: só a mensagem final vai para o arquivo; esse texto é a resposta.
- Timeout: 900 s.

### 3.3 Vídeos (`motor/codex_esp.py`) [CÓDIGO]
`codex exec … -s read-only` com as mesmas opções leves (`codex_leve.args()` e `env`). A exceção é a geração de imagem, que usa o `CODEX_HOME` normal porque precisa da ferramenta de imagem. Hoje os vídeos **quase não usam o Codex**:
- plano no DeepSeek;
- visão no Gemini;
- Codex só como reserva.

### 3.4 `config.toml` efetivo (casa limpa, `dados/codex_leve/config.toml`) [MEDIDO]
```toml
[features]
plugins = false
multi_agent = false
multi_agent_v2 = false
apps = false
skill_search = false
skill_mcp_dependency_install = false
goals = false
hooks = false
tool_suggest = false
computer_use = false
browser_use = false
browser_use_external = false
in_app_browser = false
image_generation = false
sleep_tool = false
shell_tool = false
unified_exec = false
collaboration_modes = false

[skills.bundled]
enabled = false
```
**Fica ligado de propósito:** `code_mode_host` (ver a seção 4.3).

### 3.5 `config.toml` do usuário (`~/.codex/config.toml`), que o Studio **não** usa mais [MEDIDO]
Resumo, sem segredos:
- `notify` para o Computer Use;
- marketplaces `openai-bundled` e `openai-primary-runtime`;
- **plugins ligados:** codex-app-tools, browser, unified-computer-use, visualize, computer-use, documents, pdf, spreadsheets, presentations, template-creator;
- **MCP** `node_repl` (do app ChatGPT, com browser-use).

### 3.6 Instruções carregadas
- **Instruções-base:** no lugar das ~7 mil tokens de "agente de programação" do Codex, vai `instrucoes.txt` [MEDIDO]:
  > "Voce e um assistente de pesquisa, analise e texto chamado por um programa. Faca SO o que o pedido diz, com o minimo de passos, e responda exatamente no formato pedido. Nao edite arquivos, nao rode comandos, nao crie agentes. Use a busca na web so quando o pedido pedir pesquisa."
- **AGENTS.md:** o cwd é uma pasta temporária vazia, então nenhum AGENTS.md de projeto é carregado. O `~/.codex/AGENTS.md` global (que inclui `@RTK.md`) **não** é lido na casa limpa. [MEDIDO no prompt-input: na casa padrão aparecia "AGENTS.md instructions … RTK.md"; na casa limpa sobra um bloco pequeno de ambiente/AGENTS de ~220 tokens.]
- **MCP:** `mcp_servers={}`, nenhum.
- **Skills:** `skills.bundled.enabled=false`. Ainda sobra um bloco `<skills_instructions>` de ~1,4 mil tokens (ver a seção 5.4).

### 3.7 Sessões, contexto e histórico
- Cada chamada é **um turno, uma sessão efêmera, sem histórico**. Nada é reaproveitado entre chamadas pelo Codex.
- O "contexto" repetido (título, público, regras de formato) é **reenviado** em toda chamada.
- O cache de prompt do servidor da OpenAI (`cached_input_tokens`) acontece sozinho no prefixo idêntico, que é a bagagem fixa.

---

## 4. Otimizações já feitas

| Data | O que mudou | Antes | Depois | Por quê |
|---|---|---|---|---|
| 9/dez | `model_reasoning_effort="low"` | padrão do modelo | low | pesquisa = buscar e anotar |
| 9/dez | Codex só na pesquisa (texto que falha não cai mais no Codex) | Codex reserva de tudo | só research/plan/blueprint | uma queda do DeepSeek ("reset by peer") era lida como cota e o Codex fazia plano, rascunho e revisão (41 chamadas num roteiro) |
| 9/dez | `LIMITE_RX` ignora "reset by peer"; `REDE_RX` tenta a mesma IA de novo | — | — | idem |
| 9/dez | Itens de reserva só quando algum fica fraco | pesquisava N+4 sempre | N | menos chamadas |
| 9/dez | Descoberta para na 1ª rodada com N+1 candidatos | sempre 2 rodadas | 1 quando basta | idem |
| 10/dez | AGY removido | AGY 1º na fila | fora | não usado, atrasava a fila |
| 10/dez | `gpt-6-luna` na pesquisa | `gpt-6.2-sol` | luna | no teste lado a lado achou as mesmas fontes |
| 10/dez | **Pesquisa por item em lotes de 3** (`DG_ROT_ITENS_POR_CHAMADA`) | 1 chamada por item + 1 de contexto | ⌈N/3⌉ | cada chamada paga a bagagem fixa |
| 10/dez | **Descoberta: 3 ângulos numa chamada** (`DG_ROT_ANGULOS_JUNTOS`) | 3 chamadas por rodada | 1 | idem |
| 10/dez | **"Casa limpa" `CODEX_HOME`** (`motor/codex_leve.py`) | bagagem ~19,4 mil tokens | ~9,0 mil tokens | ferramentas e instruções inúteis para pesquisa |
| 10/dez | Vídeos sem Codex (plano DeepSeek, visão Gemini) | Codex 1º nos vídeos (~30 chamadas/vídeo) | reserva | 2 vídeos acabaram metade da janela de 5 h |
| 10/dez | Log de uso `dados/roteirista/_codex_usage.csv` | não havia | 1 linha por chamada | medir |
| 11/dez | **`code_mode_host` religado** | desligado | ligado | quebrava a busca (ver 4.3) |

### 4.1 Bagagem por chamada, medida com `codex debug prompt-input` (não gasta cota) [MEDIDO]
Prompt de teste: "Pesquise 5 fatos sobre X".

| Configuração | Tokens antes do pedido (~chars/4) |
|---|---|
| Codex padrão do usuário | **~19.360** |
| Só `mcp_servers={}` + `features.plugins=false` | ~16.500 |
| + features desligadas (multi_agent, apps, skills, computer/browser use, imagem, sleep) | ~15.850 |
| + instruções curtas (`model_instructions_file`) | ~8.890 |
| + `shell_tool`/`unified_exec`/`code_mode_host` desligados (10/dez, **quebrou a busca**) | ~7.450 |
| **Atual (code_mode_host ligado, 11/dez)** | **~9.050** |

### 4.2 Composição da bagagem no Codex padrão [MEDIDO, em tokens aprox.]
| Bloco | Padrão | Casa limpa (10/dez) |
|---|---|---|
| `additional_tools` (ferramentas) | ~5.680 | ~4.770 |
| ├ `functions.exec` (orquestração JS, "code mode") | ~2.760 (11.050 chars) | ~500 (2.000 chars) |
| ├ `wait`, `request_user_input(_async)`, `send_message_to_user_async` | ~1.300 | ~1.300 |
| ├ `clock.sleep` | ~110 | — |
| └ `collaboration` (spawn_agent, wait_agent, send_message…) | ~1.400 | ~1.400 (não desliga) |
| Instruções-base "You are Codex, an agent…" | ~7.100 | ~130 (instrucoes.txt) |
| `<skills_instructions>` | ~2.550 | ~1.390-1.960 |
| `<multi_agent_role>` + `<multi_agent_mode>` | ~820 | ~820 (não desliga) |
| AGENTS.md + ambiente | ~270 | ~220 |

### 4.3 O problema do `code_mode` (11/dez)
- **Sintoma [MEDIDO]:** toda pesquisa voltou vazia, e o stderr dizia:
  `ERROR codex_core::tools::router: error=code-mode`
  O Studio entendeu "ChatGPT sem resposta", marcou cota e pausou o roteiro pedindo o Claude, com cota sobrando.
- **Causa:** no Codex 0.170 a busca na web (e as outras ferramentas) é **orquestrada pelo "code mode"**, a ferramenta `exec` que roda JS para compor chamadas de ferramenta. Com `features.code_mode_host=false`, o roteador de ferramentas não tem para onde mandar a chamada de busca e falha.
- **Correção:** `code_mode_host` volta a ficar ligado. **Teste real:** 2 buscas, resposta com a fonte (Stats SA), `rc 0`, sem ERROR.
- **Dependência que não pode ser removida:** `code_mode_host`. O bloco `collaboration`, `multi_agent_role` e `request_user_input` **não desligaram** com nenhuma flag testada (`multi_agent`, `multi_agent_v2`, `collaboration_modes`, `request_user_input`, `code_mode`; `agents.max_threads=0` dá erro).

---

## 5. Consumo real de tokens

### 5.1 Log por chamada: `dados/roteirista/_codex_usage.csv` [MEDIDO]
Todas as linhas existentes, de 11/dez de manhã. Era a casa limpa **com o bug do code_mode**: `ok=0` = sem resposta.
```
hora                modelo      busca chars_pedido lidos  cache  escritos pensamento buscas ok
2026-12-11 11:58:45 gpt-6-luna  1     833          22572  14592  541      0          0      1
2026-12-11 11:58:56 gpt-6-luna  1     1552         31273  22656  245      0          0      0
2026-12-11 11:59:11 gpt-6-luna  1     1689         31573  23040  278      0          0      0
2026-12-11 11:59:16 gpt-6-luna  1     1699         47761  44544  1332     0          0      1
2026-12-11 11:59:17 gpt-6-luna  1     1552         31261  22656  584      0          0      1
2026-12-11 11:59:22 gpt-6-luna  1     1689         23547  7552   204      0          0      0
2026-12-11 12:00:20 gpt-6-luna  1     1689         31442  15232  206      0          0      0
2026-12-11 12:00:31 gpt-6-luna  1     1689         23529  7680   194      0          0      0
```
**Como ler:**
- `lidos` = `input_tokens` **acumulados de todos os sub-passos** do turno. O Codex faz várias idas ao modelo num turno (decide, busca, lê o resultado, responde), e **cada ida reenvia a bagagem e o histórico do turno**.
- Por isso uma chamada com ~1,7 mil caracteres de pedido mostrou 23-48 mil tokens lidos, mesmo com a bagagem em ~7,5 mil.
- `cache` = parte desses tokens que veio do cache do servidor.
- `buscas=0`: a contagem procura "web_search" no stdout `--json`. Com o bug, nenhuma busca aconteceu. **Ainda não está validado** se o evento de busca aparece com esse nome numa chamada que funciona.
- `pensamento=0`: o campo `reasoning_output_tokens` veio 0 ou ausente (esforço low).

### 5.2 Medições anteriores, antes da casa limpa [MEDIDO, 10/dez, uma chamada de pesquisa de teste]
| Config | input_tokens | cached |
|---|---|---|
| Codex padrão | 44.071 | 33.792 |
| `mcp_servers={}` + plugins off | 35.467 | — |
| idem + `gpt-6-luna` | 34.864 | — |

### 5.3 Vídeos (`projetos/<slug>/diretor/_codex_usage.csv`) [MEDIDO, 10/dez]
- **Vídeo Khoisan (40 min), Codex como 1º da fila:** ~31 chamadas.
  - Plano em 6 partes: ~27-30 mil tokens de entrada cada.
  - Visão (tomadas, fotos, filtro +18): ~20-22 mil cada.
- **Vídeo dos sobrenomes:** 7 chamadas, até bater a cota às 20:03/20:13.
- Junto com 2 roteiros, isso **consumiu a janela de 5 h** do Plus. O usuário viu "66%" e depois "50%+ em 2 roteiros".

### 5.4 De onde vêm os ~9 mil tokens de bagagem atual [MEDIDO pelo prompt-input, aprox. chars/4]
| Bloco | ~tokens |
|---|---|
| Ferramentas (exec/code-mode + wait + request_user_input + send_message + collaboration) | ~5.500 |
| `<skills_instructions>` (lista de skills do sistema: imagegen, openai-docs, skill-creator, skill-installer…) | ~1.400-2.000 |
| `<multi_agent_role>`/`<multi_agent_mode>` | ~820 |
| Ambiente + AGENTS | ~220 |
| instrucoes.txt | ~130 |

### 5.5 Por pesquisa e por roteiro [ESTIMADO]
- **Por chamada de pesquisa, com 2-3 buscas:** ~4-6 idas ao modelo × (bagagem ~9k + pedido ~0,5k + resultados da busca acumulados).
  - Ordem de grandeza: **25-45 mil tokens de entrada** (60-90% em cache) e **0,3-1,5 mil de saída**.
  - Coerente com a tabela de 5.1.
- **Por roteiro (lista de 9, ~8 chamadas Codex):** ~250-350 mil de entrada (maioria em cache) e ~5-10 mil de saída.
- **Plano** (sem busca, uma ida, mas com ficha de 40-80 fatos + CRAFT + blueprint): ~15-30 mil de entrada e ~3-6 mil de saída.
- **Não sabemos** como a OpenAI converte tokens (com e sem cache) em "% da janela de 5 h" do Plus. A relação tokens → % não é pública.

---

## 6. Prompts enviados ao Codex (templates reais, resumidos só onde indicado)

O system prompt de cada chamada vai **concatenado no stdin** antes do pedido (`system + "\n\n" + prompt`).

### 6.1 Pesquisa por item em lote (`pesquisa_por_item.lote`, 10/dez)
```
[system] Pesquisador rigoroso. Use busca na web. Nunca invente: se nao achar, nao liste.
TEMA DO VIDEO: {title}
CRITERIO DO TITULO que cada item cumpre: {criterio}
Publico: {idioma} / {publico}
PESQUISE CADA UM DESTES ITENS, um de cada vez:
ITEM 0: {nome} ({aliases}) | NOTA DO DONO: … | FONTES JA ACHADAS: …
ITEM 1: …
ITEM 2: …
[ITEM "contexto": CONTEXTO GERAL (…)]   ← só no último lote

Regra: ate 3 buscas POR ITEM, as melhores paginas (no idioma local tambem). 6 a 8 fatos POR ITEM ({assunto}), UM JSON POR LINHA, sempre com o campo "item":
{"item": 0, "claim": "...", "url": "http...", "publication": "...", "excerpt": "trecho (50-200 chars)", "source_type": "primaria|institucional|academica|jornalismo|testemunhal|secundaria", "date": "YYYY-MM-DD", "confidence": "alta|media|baixa"}
NUNCA misture itens … NAO invente. Confianca 'alta' SO com URL+excerpt+fonte primaria/institucional/testemunhal. Divergencia entre fontes = 2 linhas. Sem intro/conclusao.
```
(O modo antigo, 1 item por chamada com "ate 4 buscas", ainda existe com `DG_ROT_ITENS_POR_CHAMADA=1`.)

### 6.2 Descoberta da lista (`descobre_lista.uma`)
```
[system] Pesquisador rigoroso. Use busca na web. Nunca invente: se nao achar, nao liste.
TITULO DO VIDEO: {title}   NOTAS: …   Publico: …
ANGULO DESTA BUSCA: (1) reportagens… (2) idioma local/blogs/museus/ONGs… (3) dados oficiais/censos… Cubra os 3 angulos nesta mesma pesquisa.
[JA ACHEI (nao repita; ache OUTROS diferentes): …]   ← rodada 2
Primeiro decida: o titulo promete uma LISTA de N itens…
LINHA 1 (JSON): {"cabecalho": true, "lista": true|false, "n": N, "tipo_do_item": "...", "criterio": "..."}
Se lista=true, de 6 a 12 CANDIDATOS, UM JSON POR LINHA:
{"nome", "aliases", "cumpre_criterio", "fontes": [{"url","publication","excerpt"}], "confianca"}
REGRAS: itens REAIS e DISTINTOS; cada candidato com 1+ fonte com URL; use ate 8 buscas; … NAO invente.
```

### 6.3 Pesquisa normal (título sem lista, 3 chamadas paralelas)
```
[system] Pesquisador rigoroso. Use busca na web. Nunca invente… O título é a pauta do canal: você junta os fatos que o CUMPREM, não audita o título.
TEMA: {title}  NOTAS  Público
ÂNGULO: (a) CONTEXTO E CRONOLOGIA | (b) PERSONAGENS E NÚMEROS | (c) VIRADAS E DETALHES
Regra: máx 3 buscas, 2 melhores páginas. 8 a 10 fatos, UM JSON POR LINHA: {claim,url,publication,excerpt,source_type,date,confidence}
Regras: NÃO invente. Confiança 'alta' SÓ com URL+excerpt>50+… Sem intro/conclusão. 1 LINHA = 1 JSON = 1 FATO.
```

### 6.4 Prova de promessa do título (`contrato_do_titulo.prova`, 1 por promessa)
Prompt longo (~2,5 mil caracteres) com:
- as regras de clickbait ("espírito, não letra");
- os vereditos ENTREGA / ANCORA / FALSO / SEM_BASE, com exemplos (Sutherland, R150k terreno, "No Tap Water");
- "até 4 buscas, 3 melhores páginas";
- saída em JSON: `veredito, numero_titulo, numero_real, dado_real, frase, troca, fatos[]`.

### 6.5 Verificação independente (`verifica_fatos`, até 20 fatos numéricos não "BEM_FUNDAMENTADO")
```
Voce e um VERIFICADOR INDEPENDENTE e CETICO… Para CADA uma, use a busca na web e procure uma fonte DIFERENTE da citada…
"confirmada" | "contradita" (diga o valor certo) | "nao_verificavel"
UM JSON POR LINHA: {"id": "F10", "veredito": "...", "valor_correto": "...", "url": "..."}  Seja BREVE.
F3: {claim}  [fonte citada: {publication} {url}]
…
```

### 6.6 Plano (`call_json("plan", CRAFT, plan_prompt)`, sem busca, modelo padrão)
System = `CRAFT` (instruções longas de roteirista de retenção). O prompt leva:
- contexto do canal (blueprint, estrutura mestre, guia cultural, Fidelidade);
- `FICHA DE PESQUISA NUMERADA` inteira;
- `ITENS OBRIGATORIOS` com os IDs dos fatos de cada um;
- título, notas, duração alvo;
- roteiro de referência (no modo Fidelidade);
- pedido de `EXATAMENTE {n} capitulos`;
- JSON de saída: `title_promise, hook, winning_formula, subscribe, adaptation_map, ctas, chapters[{n, items, title, job, beats, facts, open_loop, payoff, rehook_end, opens_with, words}]`.

### 6.7 Instruções de base da casa limpa
Ver a seção 3.6.

---

## 7. Estratégias atuais de economia

| Estratégia | Onde | Estado |
|---|---|---|
| **Cache de candidatos da lista** | `dados/roteirista/descobertas.json` (chave = título sem o número); gerar de novo soma, não repete do zero | ativo |
| **Cache de verificação** | `dados/roteirista/verificados.json`, 30 dias, por fato | ativo |
| **Reaproveitar a pesquisa ao continuar** | `RELANCA`/`itens_prontos`/`fatos_prontos`/`contrato_pronto` quando o roteiro parou e o usuário ajustou o título (só em memória: some ao reiniciar o Studio) | ativo |
| **Agrupar pesquisas** | 3 itens por chamada; 3 ângulos da descoberta numa chamada | ativo (10/dez) |
| **Limites de busca no prompt** | "até 3/4/8 buscas" (é instrução, não limite técnico) | ativo |
| **Raciocínio low** e **modelo leve** na pesquisa | `_call_codex_cli` | ativo |
| **Casa limpa** | `motor/codex_leve.py` | ativo |
| **Concorrência** | 6 Codex ao mesmo tempo | ativo |
| **Retries** | rede: mesma IA até 4x; outros erros: 2 tentativas; cota: troca na hora | ativo |
| **Fallbacks** | research: Codex → Claude (com "sim" do usuário); plan: Codex → DeepSeek → Claude | ativo |
| **Controle de cota** | `marca_fora` em memória até o horário informado; não há leitura do % restante do Plus | ativo |
| **Medição** | `_codex_usage.csv` por chamada | ativo (10/dez) |

---

## 8. Gargalos e oportunidades ainda não exploradas

1. **Turno de agente com várias idas.** Cada `codex exec` com busca faz várias idas ao modelo, e cada ida reenvia bagagem + histórico do turno. É por isso que 1,7 mil caracteres de pedido viram 23-48 mil tokens lidos. Opções:
   - menos buscas por chamada;
   - pedir "faça todas as buscas de uma vez" (se o code mode permitir buscas paralelas num passo só);
   - **trocar a busca do Codex por uma API de busca barata** (Perplexity Search ~US$ 0,0025/busca, Tavily, Brave) e mandar ao Codex ou ao DeepSeek só os trechos, numa chamada **sem ferramentas**, de uma ida só.
2. **Bagagem fixa que não desliga (~9 mil):** `collaboration`, `request_user_input`, `send_message_to_user_async`, `multi_agent_role`, `skills_instructions`. Caminhos possíveis:
   - outro perfil/`profile` do Codex;
   - versão do CLI com flags novas;
   - chamar a **API da OpenAI direto** (mas o Plus não dá crédito de API; é cobrança à parte).
3. **Plano no Codex com ficha inteira.** O plano recebe todos os fatos (40-80 linhas JSON longas, com URL e excerpt). Dá para mandar só `id + claim` curto (sem excerpt/URL) e economizar entrada. Ou fazer o plano no DeepSeek (ele já é reserva), com perda possível de qualidade.
4. **Contrato do título:** até 6 chamadas de prova, uma por promessa. Dá para juntar todas as promessas numa chamada, como nos lotes de itens.
5. **Verificação:** roda uma chamada extra com busca. Dá para desligar por padrão e manter só o "Conferir agora" manual, ou juntar com o último lote de pesquisa.
6. **Pesquisa normal (sem lista) em 3 chamadas** (um ângulo cada). Ainda não foi juntada como a descoberta: daria 1 chamada.
7. **Pesquisa redundante:** contrato, descoberta e pesquisa por item podem buscar as mesmas páginas (a mesma cidade, o mesmo censo). Não há cache de URL/resultado entre etapas nem entre roteiros do mesmo canal ou tema.
8. **Prompts repetidos:** as regras de formato JSON (~500-800 caracteres) se repetem em toda chamada. É pouco perto da bagagem, mas soma.
9. **Erro tratado como cota.** Qualquer stderr com palavras de limite vira "sem cota". O bug do code_mode mostrou que um erro de configuração pode derrubar todo o fluxo para o Claude. Falta distinguir "erro do CLI" de "cota".
10. **Contagem de buscas no log** depende de achar "web_search" no stdout; ainda falta validar numa chamada com sucesso.
11. **Cópias mortas de `generate`/`adapta`** no `roteirista_motor.py` (~4,7 mil linhas). Não afetam os tokens, mas confundem quem lê.

---

## 9. Arquivos relevantes

| Arquivo | Papel |
|---|---|
| `estudio/roteirista_motor.py` | pipeline de roteiros. `_call_codex_cli` (~l.290), `_anota_codex`, `_codex_leve`, `call` (~l.520), `call_json` (l.606), `natureza_do_titulo`, `curadoria` (~l.2878), `descobre_lista` (~l.2900-3000), `pesquisa_por_item` (~l.3040), `verifica_fatos` (~l.3196), `contrato_do_titulo` (~l.3580), `generate` (~l.3790; plano ~l.3998) |
| `estudio/roteirista.py` | trabalhos, fila, pergunta do Claude, logs (`dados/roteirista/logs/`) |
| `motor/codex_leve.py` | "casa limpa" do Codex (CODEX_HOME, config.toml, instruções curtas) |
| `motor/codex_esp.py` | Codex nos vídeos (`_argv`, `_roda`) |
| `motor/llm.py`, `motor/diretor.py`, `estudio/studio.py` (`_dispara`) | filas de IA dos vídeos |
| `dados/roteirista/config.json` | papéis das IAs nos roteiros |
| `dados/codex_leve/config.toml`, `instrucoes.txt`, `auth.json` (link) | configuração efetiva do Codex do Studio |
| `dados/roteirista/_codex_usage.csv` | consumo por chamada (roteiros) |
| `projetos/<slug>/diretor/_codex_usage.csv` | consumo por chamada (vídeos) |
| `dados/roteirista/descobertas.json`, `verificados.json` | caches |

### 9.1 Trecho: `motor/codex_leve.py` (completo, sem segredos)
```python
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CASA = os.path.join(RAIZ, "dados", "codex_leve")
INSTR = os.path.join(CASA, "instrucoes.txt")
DESLIGA = ["plugins", "multi_agent", "multi_agent_v2", "apps", "skill_search", "skill_mcp_dependency_install", "goals",
           "hooks", "tool_suggest", "computer_use", "browser_use", "browser_use_external", "in_app_browser",
           "image_generation", "sleep_tool", "shell_tool", "unified_exec", "collaboration_modes"]   # code_mode_host fica LIGADO
def casa():   # cria a pasta, symlink auth.json -> ~/.codex/auth.json, grava config.toml e instrucoes.txt
def env(base=None):  # devolve o ambiente com CODEX_HOME=CASA (se DG_CODEX_LEVE != "0")
def args():   # ["-c", f"model_instructions_file={INSTR}", "-c", "mcp_servers={}"]
```

### 9.2 Trecho: `_call_codex_cli` (roteiros)
```python
def _call_codex_cli(model, system, prompt, cfg, timeout=900, web=False):
    cwd = tempfile.mkdtemp(prefix="rot_"); out = os.path.join(cwd, "out.txt")
    full = (system + "\n\n" if system else "") + prompt
    cmd = ["codex"] + (["--search"] if web else []) + ["exec", "--skip-git-repo-check", "-s", "read-only", "--ephemeral", "--json", "-o", out]
    cmd += ["-c", 'model_reasoning_effort="%s"' % os.environ.get("DG_CODEX_ESFORCO", "low")]
    cmd += _codex_leve().args()
    if (not model or model == "default") and web:
        model = os.environ.get("DG_CODEX_MODELO_PESQUISA", "gpt-6-luna")
    if model and model != "default":
        cmd += ["-m", model]
    cmd.append("-")
    r = subprocess.run(cmd, input=full, capture_output=True, text=True, cwd=cwd, timeout=timeout, env=_codex_leve().env())
    txt = open(out).read().strip() if os.path.exists(out) else ""
    _anota_codex(cmd, r.stdout, web, len(full), bool(txt))   # lê turn.completed.usage do --json
    if txt: return txt
    raise RuntimeError("codex-cli sem resposta: " + (r.stderr or r.stdout or "")[-400:])
```

### 9.3 Trecho: lote de pesquisa por item
Ver o prompt em 6.1. A divisão da resposta funciona assim: cada linha JSON vai para `resultados[int(item)]`, e o `"contexto"` vai para a ficha geral. Depois, `parse_facts` roda por item; item com menos de 3 fatos com fonte = "fraco".

---

## 10. Perguntas para a segunda opinião
1. Há como, no Codex CLI 0.170, remover `collaboration`/`request_user_input`/`multi_agent_role`/`skills_instructions` sem quebrar o code mode e a busca?
2. Vale mais **reduzir as idas por turno** (menos buscas por chamada) ou **reduzir o número de chamadas** (lotes maiores, por exemplo 5 itens)? Lotes maiores fazem turnos mais longos, e cada ida reenvia o histórico.
3. Busca externa barata + modelo sem ferramentas (1 ida) vs busca nativa do Codex: qual a melhor relação qualidade × cota?
4. Como estimar a conversão tokens (com e sem cache) → "% da janela de 5 h" do ChatGPT Plus?
