# Como contribuir com o Doc Geral Studio

Obrigado pelo interesse. Este é um projeto usado em produção de verdade, então a regra principal é:
**não mude o comportamento, a menos que a mudança seja o objetivo do pull request.**

## Antes de começar

- Para algo maior que uma correção pequena, abra uma issue primeiro, para combinarmos o caminho.
- A tela, os logs e muitos comentários estão em português. Issues e pull requests podem ser em português ou inglês.
- Leia o [README](README.md), principalmente *Arquitetura* e *Limitações conhecidas*.

## Preparar o ambiente

```bash
git clone https://github.com/lucasgreg/docgeral-studio.git
cd docgeral-studio
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m playwright install chromium
.venv/bin/python estudio/checar.py
```

Você também precisa de `ffmpeg`, `yt-dlp` e Node.js no PATH.

## Conferências antes de abrir um pull request

Ainda não há testes automáticos. No mínimo:

```bash
.venv/bin/python -m compileall -q motor estudio
for f in estudio/*.js; do node --check "$f"; done
```

Se mexeu no render ou no plano, gere um vídeo curto com um exemplo de `exemplos/` e descreva o resultado no
pull request. Testes para as partes determinísticas são muito bem-vindos (veja os próximos passos no README).

## Orientações

- Mudanças pequenas e focadas; sem reformatar ou renomear em massa.
- Não importe bibliotecas pesadas (PyTorch, faster-whisper) no processo do estúdio (`estudio/`): a tela fica lenta.
- Código específico de sistema precisa manter os dois caminhos funcionando (`sys.platform == "darwin"` / Windows).
- Toda chamada externa nova precisa falhar sem quebrar: um motor com erro ou sem cota deixa o próximo assumir.
- Nunca envie nada de `dados/`, `projetos/`, `output/`, `biblioteca/` ou `roteiros/`, nem chaves, tokens, cookies ou
  perfis de navegador. O `.gitignore` cobre isso; confira o `git status` antes do commit.
- Mídias e arquivos que você adicionar precisam de licença que permita redistribuir; informe a fonte.

## Pull requests

Preencha o modelo de pull request: o que mudou, por quê, como testou e em qual sistema.
