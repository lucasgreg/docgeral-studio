# Doc Geral Studio

Uma ferramenta local que transforma um roteiro em documentário. Você entrega o roteiro da narração; ela gera um MP4
pronto em 1080p / 24 fps com voz, filmagens de arquivo, fotos reais, gráficos animados, legendas e música.

Roda inteiramente no seu computador (uma tela no navegador, em `127.0.0.1`) e coordena serviços externos (voz, modelos
de IA, geradores de imagem e fontes de mídia) que você conecta com as suas próprias contas e chaves.

> **Situação do projeto:** funciona e é usado em produções reais, mas está no começo como projeto de código aberto.
> Ainda não há testes automáticos, a tela e a maior parte dos comentários do código estão em português, e a licença
> ainda está em decisão (veja [Licença](#licença)). Leia as [Limitações conhecidas](#limitações-conhecidas) antes de adotar.

---

## O problema que resolve

Produzir um vídeo narrado em estilo documentário é uma longa sequência de etapas manuais: gravar a narração, procurar e
cortar filmagens, achar fotos, desenhar os gráficos, encaixar os cortes na voz e renderizar. O Doc Geral Studio
automatiza essa sequência de ponta a ponta e deixa cada etapa retomável, para uma pessoa só conseguir ir do roteiro ao
vídeo pronto em um notebook.

## O que faz hoje

Estes recursos existem no código deste repositório:

- **Narração** com Fish Audio (várias chaves em rodízio, vozes clonadas) ou DarkPlanner como alternativa; o tempo de
  cada palavra guia os cortes e as legendas. Os números são preparados para a fala (regras para pt/es/en).
- **Detecção automática do idioma** do roteiro (por IA, com uma reserva local).
- **Plano de edição por IA:** a IA divide o roteiro em blocos e decide, em cada um, filmagem, foto ou gráfico animado,
  movimento de câmera e texto na tela. Há uma fila de reserva entre vários motores (Codex CLI, Claude CLI, Gemini,
  Antigravity CLI, DeepSeek); motor sem cota é pulado sozinho.
- **Busca de mídia:** filmagens do YouTube (`yt-dlp`), fotos reais (Wikimedia Commons, archive.org) e banco grátis
  (Pexels, Pixabay), com a IA escolhendo as tomadas. As filmagens baixadas são reaproveitadas entre vídeos.
- **Filtro de segurança** nas fotos de arquivo (lista de palavras em cerca de 25 idiomas + análise visual por IA).
- **Imagens de IA** só para o que a mídia real não cobre (Google Flow por um perfil do Chrome com login, Codex ou
  modelos de imagem do Gemini).
- **Biblioteca de gráficos animados** em HTML/CSS/JS (mapas, rankings, contadores, linhas do tempo, documentos, rotas em
  satélite com imagens da NASA GIBS, cenas de "reconstrução" em 2D e outros), com temas visuais.
- **Render:** cenas desenhadas no Chromium via Playwright, mixadas e codificadas com ffmpeg; usa o codificador da placa
  quando o autoteste passa (Apple VideoToolbox, NVIDIA NVENC, AMD AMF, Intel QSV), senão `libx264`.
- **Efeitos de filme:** vazamento de luz, poeira, visual VHS, cenas envelhecidas; QR code opcional na tela.
- **Fila:** um vídeo renderiza enquanto o próximo se prepara; renders nunca se sobrepõem.
- **Conferência na entrega:** o MP4 só é entregue depois de verificado (resolução, áudio, duração igual à da narração,
  começo e fim abrem); os arquivos de trabalho são limpos depois.
- **Gerador de roteiros** ("Roteiros"): perfis de canal, pesquisa na web, plano, capítulos, revisão, conferência de
  fatos em uma segunda fonte e adaptação cultural para outros idiomas. O roteiro pronto pode ir direto para a fila de vídeo.
- **Estilos de edição** que juntam voz, música, fontes, tipo de abertura, efeitos e ritmo de cada canal.

Vários recursos são recentes e só foram usados em poucas produções ou testados com respostas simuladas; eles aparecem
como experimentais em [Próximos passos](#próximos-passos).

## Tecnologias

| Área | Tecnologia |
|---|---|
| Linguagem | Python 3.10+ (desenvolvido no 3.12–3.14) |
| Tela | Uma página HTML/JS servida pelo `http.server` do Python (sem framework, sem build) |
| Desenho das cenas | Playwright + Chromium, HTML/CSS/Canvas, three.js (incluído) |
| Vídeo e áudio | ffmpeg / ffprobe, numpy, scipy, Pillow |
| Download de mídia | yt-dlp |
| Motores de IA | Codex CLI, Claude CLI, API do Gemini, Antigravity (agy) CLI, API do DeepSeek |
| Voz | API do Fish Audio, API do DarkPlanner |
| Opcional | faster-whisper (revisão da narração, só NVIDIA), psutil, opencv |

## Arquitetura

```
 Tela no navegador (estudio/ui.html)
        │  HTTP, só 127.0.0.1
        ▼
 estudio/studio.py ──── fila, estilos, chaves, entrega (estudio/entrega.py)
        │  um processo por vídeo
        ▼
 motor/diretor.py  ──── plano: idioma, voz, plano de edição por IA, busca e escolha de mídia,
        │                       imagens de IA, filtro de segurança, regras de ritmo
        ▼
 motor/motor.py    ──── render: cenas no Chromium (doc_engine, doc_pecas*), mixagem no ffmpeg
        │
        ▼
 output/<vídeo>/<vídeo>.mp4  (+ creditos.txt)
```

Módulos principais:

- `motor/llm.py`: fila de motores por tipo de tarefa (texto, visão, imagem) com reserva automática.
- `motor/*_esp.py`: um adaptador para cada motor de IA (Codex, Claude, Gemini, agy, DeepSeek, Ollama).
- `motor/fish.py`, `motor/darkplanner.py`: serviços de narração.
- `motor/yt_busca.py`, `motor/fontes_reais.py`: busca de mídia.
- `motor/doc_engine.py`, `motor/doc_pecas*.py`: motor de cenas e gráficos.
- `motor/render_hw.py`: detecção do codificador e da placa de vídeo.
- `motor/trava_render.py`, `motor/processos.py`: trava do render e controle dos processos.
- `estudio/roteirista*.py`: gerador de roteiros.

## Requisitos

- macOS (testado em Apple Silicon) ou Windows 10/11
- Python 3.10+, ffmpeg, Node.js, yt-dlp
- Espaço em disco: a biblioteca de filmagens cresce rápido (dezenas de GB com uso pesado)
- Contas e chaves dos serviços que quiser usar (todas opcionais, mas um vídeo completo precisa de pelo menos um motor
  de IA e um serviço de narração)

## Instalação

### macOS

Precisa do [Homebrew](https://brew.sh).

```bash
git clone https://github.com/lucasgreg/docgeral-studio.git
cd docgeral-studio
./INSTALAR.command
```

O `INSTALAR.command` instala o que falta (`ffmpeg`, `yt-dlp`, `node`, `python@3.12`), cria o `.venv`, instala o
`requirements.txt`, instala o Chromium do Playwright e roda uma conferência do computador. O equivalente manual:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m playwright install chromium
.venv/bin/python estudio/checar.py
```

### Windows

Rode o `INSTALAR.bat`. Ele instala o Python 3.12, se precisar, e depois roda `estudio/instalar.py --completo`.

> Os atalhos do Windows vêm da versão original para Windows. As mudanças para Mac deste repositório não foram retestadas
> no Windows; avise se encontrar problemas.

## Configuração

1. Abra o estúdio (abaixo) e vá em **Configurações › Chaves**. Cole as chaves que você tem. Cada chave é testada no
   serviço ao salvar e fica guardada só em `dados/chaves.json` (fora do Git).
2. Faça login nos motores de linha de comando que for usar: `codex login`, `claude auth login`, `agy`.
3. Opcional: adicione contas do Google Flow em **Configurações › Contas do Flow** (abre uma janela do Chrome para o login).
4. Rode a conferência para ver o que está pronto:

```bash
.venv/bin/python estudio/checar.py
```

Os nomes das variáveis estão em [`.env.example`](.env.example). O estúdio não lê um arquivo `.env`; as variáveis só são
necessárias se você rodar o `motor/diretor.py` direto.

## Como abrir

**macOS:** dois cliques em `ABRIR_ESTUDIO.command`, ou:

```bash
.venv/bin/python estudio/studio.py
```

**Windows:** dois cliques em `ABRIR_ESTUDIO.bat`, ou `python estudio\studio.py`.

A tela abre em `http://127.0.0.1:7788` (ou na próxima porta livre). Só um estúdio roda por computador; abrir de novo
apenas mostra o que já está aberto.

## Exemplo de uso

1. **Estúdio › Novo vídeo:** cole um roteiro (há exemplos em [`exemplos/`](exemplos)), dê um nome, escolha um estilo de
   edição e comece.
2. Acompanhe em **Andamento**. Cada vídeo tem a sua pasta de trabalho em `projetos/<nome>/`.
3. O arquivo pronto sai em `output/<nome>/<nome>.mp4`, com um `creditos.txt` listando as fontes das mídias.

Uso pela linha de comando (avançado):

```bash
.venv/bin/python motor/diretor.py exemplos/roteiro_teste_EN.txt --slug moai-test --lang en --rodar --voz <id_da_voz_fish>
```

Rode `.venv/bin/python motor/diretor.py --help` para ver todas as opções.

### Onde olhar quando algo dá errado

| Arquivo | O que tem |
|---|---|
| `projetos/<nome>/diretor.log` | Etapas do plano; um `Traceback` aqui é um erro |
| `projetos/<nome>/motor/run.log` | Andamento do render e decisões sobre a placa de vídeo |
| `projetos/<nome>/diretor/_motores.jsonl` | Qual motor de IA respondeu cada chamada |

## Pastas

```
estudio/            Servidor local, tela, estilos, entrega, gerador de roteiros
motor/              Produção: diretor, render, adaptadores de IA e voz, busca de mídia
motor/flow_rc/      Geração de imagens no Google Flow pelo Chrome
assets/             Fontes (com licenças), efeitos, mapas, three.js
exemplos/           Roteiros de exemplo
_originais_windows/ Versões originais (Windows) dos arquivos alterados para o Mac
INSTALAR.*          Instaladores (.command no macOS / .bat no Windows)
ABRIR_ESTUDIO.*     Atalhos para abrir
AGENTE_INSTALACAO.md  Guia de instalação passo a passo para um assistente de IA

Criadas durante o uso (fora do Git): dados/ (chaves, ajustes, logins), projetos/, output/,
biblioteca/ (filmagens baixadas), roteiros/, musicas/
```

## Limitações conhecidas

- **Ainda não há testes automáticos.** O `estudio/bateria_titulos.py` é uma conferência manual que chama IAs de verdade.
- **Tela, logs e muitos comentários estão em português.**
- **Módulos grandes** (`motor/diretor.py`, `estudio/roteirista_motor.py`) concentram muita lógica.
- **Termos de terceiros:** baixar do YouTube e automatizar o Google Flow pelo navegador pode contrariar os termos de uso
  desses serviços. Você é responsável por como usa e pelos direitos das mídias dos seus vídeos. Cada vídeo sai com um
  arquivo de créditos.
- **Computador:** a revisão da narração precisa de placa NVIDIA; sem um codificador compatível, o render usa o processador.
- **Não é instalável como pacote:** roda a partir da pasta do repositório.

## Próximos passos

Experimental (está no código, com pouco teste real):

- Contas do Google Flow em paralelo e envio de imagens em lotes
- Imagens pelo DarkPlanner em modo assistido e a narração pelo site do DarkPlanner como reserva
- Componentes animados sob medida criados pela IA ("diretor de arte", K90)
- Planejamento com subagentes em paralelo em vídeos longos
- Gerador de roteiros: fidelidade narrativa, verificação de listas, adaptação cultural

Planejado:

- Testes automáticos das partes determinísticas (números, ritmo, leitura do ffprobe, conferência do plano)
- Tela em inglês
- Documentação de todas as opções `DG_*`
- Dividir os maiores módulos sem mudar o comportamento
- Conferência automática (lint + testes) no GitHub Actions

## Relatar problemas

Abra uma [issue](https://github.com/lucasgreg/docgeral-studio/issues) com o modelo de erro. Anexe o trecho importante do
`diretor.log` / `motor/run.log`. **Nunca anexe a pasta `dados/` nem cole chaves de API.**
Para problemas de segurança, veja [SECURITY.md](SECURITY.md).

## Como contribuir

Veja [CONTRIBUTING.md](CONTRIBUTING.md) e o [Código de conduta](CODE_OF_CONDUCT.md).

## Licença

Nenhuma licença foi escolhida ainda. Enquanto não houver um arquivo `LICENSE`, valem os direitos autorais padrão e o
código **não** está liberado para reuso. Os arquivos de terceiros mantêm as próprias licenças: fontes sob a SIL Open Font
License (`assets/fonts/LICENCAS/`), three.js sob MIT.

## Autoria

Mantido por [@lucasgreg](https://github.com/lucasgreg). O Doc Geral Studio começou como uma ferramenta para Windows
compartilhada na comunidade de criadores Dark Palace; este repositório tem a adaptação para Mac e as extensões criadas
em cima dela.
