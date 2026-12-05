# Contributing to Doc Geral Studio

Thanks for your interest. This project is a working production tool, so the main rule is:
**do not change behavior unless the change is the point of the pull request.**

## Before you start

- Open an issue first for anything larger than a small fix, so we can agree on the approach.
- The UI, logs and many comments are in Portuguese. Issues and pull requests can be written in English or Portuguese.
- Read the [README](README.md), especially *Architecture* and *Known limitations*.

## Development setup

```bash
git clone https://github.com/lucasgreg/docgeral-studio.git
cd docgeral-studio
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m playwright install chromium
.venv/bin/python estudio/checar.py
```

You also need `ffmpeg`, `yt-dlp` and Node.js on your PATH.

## Checks before opening a pull request

There is no automated test suite yet. At minimum:

```bash
.venv/bin/python -m compileall -q motor estudio
for f in estudio/*.js; do node --check "$f"; done
```

If you touched the render or the plan, run a short video with a sample from `exemplos/` and describe the result
in the pull request. Tests for deterministic parts are very welcome (see the roadmap in the README).

## Guidelines

- Keep changes small and focused; no mass reformatting or renaming.
- Do not add heavy imports (PyTorch, faster-whisper) to the studio process (`estudio/`); they slow down the UI.
- Platform-specific code must keep both branches working (`sys.platform == "darwin"` / Windows).
- Any new external call must fail gracefully: an engine that fails or is out of quota must let the next one take over.
- Never commit anything from `dados/`, `projetos/`, `output/`, `biblioteca/` or `roteiros/`, and never commit keys,
  tokens, cookies or browser profiles. `.gitignore` covers these; check `git status` before committing.
- Media and assets you add must have a license that allows redistribution; state the source.

## Pull requests

Fill in the pull request template: what changed, why, how you tested it, and on which OS.
