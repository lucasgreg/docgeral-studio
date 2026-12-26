# Doc Geral Studio: perfil do projeto de código aberto

Repositório: https://github.com/lucasgreg/docgeral-studio
Responsável: [@lucasgreg](https://github.com/lucasgreg)

## Visão geral

O Doc Geral Studio é um aplicativo local que transforma um roteiro de narração em um vídeo pronto no estilo
documentário (MP4 1080p, 24 fps). Ele junta voz sintética, decisões de edição feitas por IA, busca de imagens de
arquivo e de banco, gráficos animados feitos por código e um render com ffmpeg e Chromium, tudo controlado por uma
tela no navegador servida em `127.0.0.1`.

Começou como uma ferramenta para Windows compartilhada na comunidade de criadores Dark Palace. Este repositório tem a
adaptação para Mac feita pelo responsável e os recursos desenvolvidos em cima dela.

## O problema que resolve

Um documentário narrado exige muitas etapas manuais e demoradas: narração, busca de filmagens e fotos, gráficos,
encaixe de cada corte na voz e render. Fazer isso para vários vídeos por semana não é viável para uma pessoa só. O Doc
Geral Studio automatiza a cadeia inteira e deixa cada etapa retomável e conferível (cada decisão fica gravada na pasta
do projeto, em JSON e logs).

## Para quem serve

- Criadores independentes de vídeos narrados de explicação, história, ciência ou viagem.
- Desenvolvedores interessados em produção de mídia orquestrada por IA: reserva entre vários motores, controle de cota,
  render no tempo de cada palavra e animação por código.
- Professores e equipes pequenas que precisam de material em estilo documentário sem um editor de vídeo.

## O que já existe neste repositório

- Roteiro → narração (Fish Audio, DarkPlanner) com o tempo de cada palavra e números preparados para a fala.
- Detecção automática do idioma do roteiro.
- Plano de edição feito por IA, com fila de reserva entre Codex CLI, Claude CLI, Gemini, Antigravity CLI e DeepSeek;
  motor sem cota sai da fila até a hora em que volta.
- Busca de mídia: YouTube (yt-dlp), Wikimedia Commons, archive.org, Pexels, Pixabay; a IA escolhe as tomadas; as
  filmagens baixadas são reaproveitadas.
- Filtro de conteúdo nas fotos de arquivo (palavras em vários idiomas + análise visual por IA).
- Imagens de IA para o que faltar (Google Flow por perfis do Chrome, Codex, Gemini).
- Biblioteca de gráficos animados em HTML/CSS/Canvas (mapas, rankings, contadores, linhas do tempo, rotas em satélite,
  documentos, reconstruções 2D) com temas visuais.
- Render das cenas em Chromium/Playwright, mixagem no ffmpeg e uso do codificador da placa quando há.
- Fila de render com trava única no computador; o MP4 é conferido antes da entrega.
- Gerador de roteiros: pesquisa, plano, capítulos, revisão, conferência de fatos em segunda fonte e adaptação cultural.

Experimental (está no código, com pouco teste real): contas do Google Flow em paralelo, modo assistido de imagens do
DarkPlanner, componentes de cena criados pela IA, planejamento com subagentes em vídeos longos, modo de fidelidade
narrativa.

## Tecnologias

Python 3, Playwright + Chromium, ffmpeg, numpy/scipy/Pillow, yt-dlp, three.js, tela em HTML/JS puro (sem etapa de
build) e integrações por linha de comando e HTTP com vários serviços de IA e de voz.

## Destaques técnicos

- **Camada de IA sem depender de um motor** (`motor/llm.py`): filas por tarefa (texto, visão, imagem), troca imediata
  em caso de erro, motor sem cota fora da fila até o horário informado pelo serviço, registro de uso sem guardar o texto.
- **Edição no tempo da palavra:** cortes e gráficos acompanham o momento em que cada palavra é falada.
- **Travas locais sobre a saída da IA:** o plano é conferido antes do render (número na tela tem de estar na narração,
  texto no idioma do vídeo, regras de ritmo e repetição).
- **Retomada:** cada etapa grava o que fez; o "Continuar" pula o que já está pronto e não paga a narração duas vezes.
- **Controle de processos em macOS e Windows** sem travar ferramentas do sistema.

## Situação atual, com franqueza

- Usado em produções reais pelo responsável.
- Ainda sem testes automáticos; a conferência é manual.
- Tela, logs e muitos comentários em português.
- Alguns módulos são muito grandes e precisam ser divididos com cuidado.
- Sem licença escolhida ainda (em decisão; veja o README).
- Algumas integrações (download do YouTube, automação do Google Flow no navegador) dependem dos termos de terceiros.

## Uso possível por outras pessoas

- Como ferramenta local completa para criadores (depois de instalar e colocar as próprias chaves).
- Como peças reutilizáveis: a camada de reserva entre IAs, a biblioteca de gráficos (`motor/doc_pecas*.py`), a detecção
  do codificador de vídeo (`motor/render_hw.py`), a leitura do ffprobe e a trava de render.

## Plano de evolução (ainda não feito)

1. Testes automáticos da lógica determinística e integração contínua no GitHub Actions.
2. Tela em inglês e documentação de todas as opções de configuração.
3. Empacotar as peças reutilizáveis com interfaces claras.
4. Dividir os módulos maiores sem mudar o comportamento, guiado por testes.
5. Deixar opcionais e isoladas as integrações sensíveis a termos de terceiros.

## Como outros desenvolvedores podem ajudar

- Escrever testes das funções puras (números, ritmo, conferência do plano).
- Traduzir a tela e a documentação.
- Relatar e corrigir problemas de sistema (retestar no Windows, suporte a Linux).
- Criar modelos de gráficos ou temas visuais.
- Melhorar a instalação em computadores novos.

Veja o [CONTRIBUTING.md](CONTRIBUTING.md).

## Como uma assinatura do Claude ajudaria

O responsável já usa o Claude Code no desenvolvimento (correção de erros, adaptação para Mac, mudanças e notas internas
do projeto), e o próprio estúdio pode usar o Claude CLI como um dos motores de IA. Um acesso maior seria usado para:

- **Testes:** criar os testes que faltam para as partes determinísticas.
- **Manutenção:** revisar e dividir com segurança os módulos maiores, com cobertura de testes.
- **Documentação:** documentar arquitetura, configuração e biblioteca de gráficos.
- **Internacionalização:** traduzir a tela e as mensagens.
- **Expansão:** suporte a Linux e reteste no Windows depois das mudanças do Mac.
- **Rodar o processo:** o plano de vídeos longos gasta muita IA; limites maiores permitem mais testes completos.

Este documento não afirma nenhum número de uso, download ou impacto.
