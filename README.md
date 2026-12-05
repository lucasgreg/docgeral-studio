# Doc Geral Studio

A local, script-to-documentary production tool. You give it a narration script; it produces a finished
1080p / 24 fps MP4 with voice-over, archive footage, real photos, animated graphics, subtitles and music.

It runs entirely on your own machine (a local web UI on `127.0.0.1`) and orchestrates several external
services — text-to-speech, LLMs, image generators and media sources — that you connect with your own
accounts and keys.

> **Project status:** working software used for real productions, but early as an open-source project.
> There are no automated tests yet, the UI and most code comments are in Portuguese, and the license is
> still being decided (see [License](#license)). Read [Known limitations](#known-limitations) before adopting it.

---

## The problem it addresses

Producing a narrated documentary-style video is a long chain of manual steps: recording narration,
searching and trimming footage, finding photos, designing on-screen graphics, timing cuts to the voice,
and rendering. Doc Geral Studio automates that chain end to end and keeps each step resumable, so a single
person can go from script to a deliverable video on a laptop.

## What it does today

These features exist in the code in this repository:

- **Narration** with Fish Audio (several keys in rotation, cloned voices) or DarkPlanner as an alternative
  provider; word-level timestamps drive cuts and subtitles. Numbers are normalized for speech (pt/es/en rules).
- **Automatic language detection** of the script (LLM, with a local fallback).
- **AI edit plan**: an LLM splits the script into blocks and decides, per block, footage vs. photo vs.
  animated graphic, camera movement and on-screen text. Multiple LLM engines in a fallback queue
  (Codex CLI, Claude CLI, Gemini, Antigravity CLI, DeepSeek); an engine out of quota is skipped automatically.
- **Media search**: YouTube footage (`yt-dlp`), real photos (Wikimedia Commons, archive.org) and free stock
  (Pexels, Pixabay), with an LLM choosing shots. A local footage library is reused across videos.
- **Content safety filter** for archive photos (keyword list in ~25 languages + LLM vision review).
- **AI images** only for what real media cannot cover (Google Flow via a logged-in Chrome profile, Codex,
  or Gemini image models).
- **Animated graphics library** rendered as HTML/CSS/JS scenes (maps, rankings, counters, timelines, documents,
  satellite map routes with NASA GIBS imagery, 2D "reconstruction" scenes, and more), with visual themes.
- **Rendering**: scenes drawn in Chromium via Playwright, mixed and encoded with ffmpeg; hardware encoders
  are used when a self-test passes (Apple VideoToolbox, NVIDIA NVENC, AMD AMF, Intel QSV), otherwise `libx264`.
- **Film effects**: light leaks, dust, VHS look, aged scenes; optional QR code overlay.
- **Queue**: one video renders while the next one prepares; renders never overlap (system lock).
- **Delivery check**: the MP4 is only delivered after verification (resolution, audio, duration vs. narration,
  first/last frames decode); working files are cleaned up afterwards.
- **Script writer module** ("Roteiros"): channel profiles, web research, outline, chapters, review, fact
  verification by a second source, and cultural adaptation to other languages. Finished scripts can be sent
  straight to the video queue.
- **Edit styles** (presets) that bundle voice, music, sources, hook type, effects and pacing per channel.

Several features are recent and have only been exercised in a few productions or with simulated responses;
they are marked as experimental in [Roadmap](#roadmap).

## Tech stack

| Area | Technology |
|---|---|
| Language | Python 3.10+ (developed on 3.12–3.14) |
| UI | Single-page HTML/JS served by Python's `http.server` (no framework, no build step) |
| Scene rendering | Playwright + Chromium, HTML/CSS/Canvas, three.js (vendored) |
| Video/audio | ffmpeg / ffprobe, numpy, scipy, Pillow |
| Media download | yt-dlp |
| AI engines | Codex CLI, Claude CLI, Gemini API, Antigravity (agy) CLI, DeepSeek API |
| TTS | Fish Audio API, DarkPlanner API |
| Optional | faster-whisper (narration self-review, NVIDIA only), psutil, opencv |

## Architecture

```
 Browser UI (estudio/ui.html)
        │  HTTP, 127.0.0.1 only
        ▼
 estudio/studio.py ──── queue, styles, keys, delivery (estudio/entrega.py)
        │  one child process per video
        ▼
 motor/diretor.py  ──── plan: language, voice, LLM edit plan, media search & selection,
        │                       AI images, safety filter, pacing rules
        ▼
 motor/motor.py    ──── render: scenes in Chromium (doc_engine, doc_pecas*), ffmpeg mix/encode
        │
        ▼
 output/<video>/<video>.mp4  (+ creditos.txt)
```

Key modules:

- `motor/llm.py` — engine queue per task type (text, vision, image) with automatic fallback.
- `motor/*_esp.py` — one adapter per AI engine (Codex, Claude, Gemini, agy, DeepSeek, Ollama).
- `motor/fish.py`, `motor/darkplanner.py` — narration providers.
- `motor/yt_busca.py`, `motor/fontes_reais.py` — media search.
- `motor/doc_engine.py`, `motor/doc_pecas*.py` — scene and graphics engine.
- `motor/render_hw.py` — hardware encoder/GPU detection.
- `motor/trava_render.py`, `motor/processos.py` — render lock and process-tree control.
- `estudio/roteirista*.py` — script writer module.

## Requirements

- macOS (Apple Silicon tested) or Windows 10/11
- Python 3.10+, ffmpeg, Node.js, yt-dlp
- Disk space: the footage library grows quickly (tens of GB with heavy use)
- Accounts/keys for the services you want to use (all optional, but you need at least one LLM engine
  and one narration provider for a full video)

## Installation

### macOS

Requires [Homebrew](https://brew.sh).

```bash
git clone https://github.com/lucasgreg/docgeral-studio.git
cd docgeral-studio
./INSTALAR.command
```

`INSTALAR.command` installs what is missing (`ffmpeg`, `yt-dlp`, `node`, `python@3.12`), creates `.venv`,
installs `requirements.txt`, installs Playwright's Chromium and runs a system check. Manual equivalent:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m playwright install chromium
.venv/bin/python estudio/checar.py
```

### Windows

Run `INSTALAR.bat`. It installs Python 3.12 if needed and then runs `estudio/instalar.py --completo`.

> The Windows launchers come from the original Windows version. The macOS changes in this repository
> have not been re-tested on Windows; please report issues.

## Configuration

1. Start the studio (below) and open **Configurações › Chaves**. Paste the keys you have. Each key is
   tested against its service when saved and stored only in `dados/chaves.json` (git-ignored).
2. Log in to the CLI engines you want to use: `codex login`, `claude auth login`, `agy`.
3. Optional: add Google Flow accounts in **Configurações › Contas do Flow** (a Chrome window opens for you to log in).
4. Run the check to see what is ready:

```bash
.venv/bin/python estudio/checar.py
```

The variable names are listed in [`.env.example`](.env.example). The studio does not read a `.env` file;
the variables are only needed if you run `motor/diretor.py` directly.

## Running

**macOS:** double-click `ABRIR_ESTUDIO.command`, or:

```bash
.venv/bin/python estudio/studio.py
```

**Windows:** double-click `ABRIR_ESTUDIO.bat`, or `python estudio\studio.py`.

The UI opens at `http://127.0.0.1:7788` (or the next free port). Only one studio runs per computer;
starting it again just opens the existing one.

## Usage example

1. **Estúdio › Novo vídeo**: paste a script (sample scripts in [`exemplos/`](exemplos)), give it a name,
   choose an edit style, and start.
2. Follow progress in **Andamento**. Each video has its working folder in `projetos/<name>/`.
3. The finished file is written to `output/<name>/<name>.mp4` with a `creditos.txt` listing media sources.

Command-line use of the pipeline (advanced):

```bash
.venv/bin/python motor/diretor.py exemplos/roteiro_teste_EN.txt --slug moai-test --lang en --rodar --voz <fish_voice_id>
```

Run `.venv/bin/python motor/diretor.py --help` for all options.

### Logs when something goes wrong

| File | Content |
|---|---|
| `projetos/<name>/diretor.log` | Planning steps; a `Traceback` here is an error |
| `projetos/<name>/motor/run.log` | Render progress, GPU/encoder decisions |
| `projetos/<name>/diretor/_motores.jsonl` | Which AI engine answered each call |

## Directory structure

```
estudio/            Local web server, UI, styles, delivery, script writer
motor/              Pipeline: director, render engine, AI/TTS adapters, media search
motor/flow_rc/      Google Flow image generation via Chrome
assets/             Fonts (with licenses), effects, maps, three.js
exemplos/           Sample scripts
_originais_windows/ Original Windows versions of files changed for macOS
INSTALAR.*          Installers (macOS .command / Windows .bat)
ABRIR_ESTUDIO.*     Launchers
AGENTE_INSTALACAO.md  Step-by-step install guide (Portuguese) for an AI coding agent

Created at runtime (git-ignored): dados/ (keys, settings, logins), projetos/, output/,
biblioteca/ (footage cache), roteiros/, musicas/
```

## Known limitations

- **No automated test suite** yet. `estudio/bateria_titulos.py` is a manual check that calls real LLMs.
- **UI, logs and many comments are in Portuguese.**
- **Large modules** (`motor/diretor.py`, `estudio/roteirista_motor.py`) concentrate a lot of logic.
- **Third-party terms:** downloading from YouTube and automating Google Flow through a browser may conflict
  with those services' terms of use. You are responsible for how you use them and for the rights to the media
  in your videos. Each video includes a credits file.
- **Hardware:** narration self-review needs an NVIDIA GPU; rendering is CPU-bound on machines without a
  supported encoder.
- **Not installable as a package**: it runs from the repository folder.

## Roadmap

Experimental (present in code, limited real-world testing):

- Parallel Google Flow accounts and batched image submission
- DarkPlanner image generation in assisted mode, and the DarkPlanner website fallback for voice
- "Art director" custom animated components generated by the LLM (K90)
- Parallel sub-agent planning for long videos
- Script writer: narrative fidelity mode, list verification, cultural adaptation

Planned:

- Automated tests for the deterministic parts (number normalization, pacing rules, ffprobe parsing, plan validation)
- English UI / i18n
- A `config` layer that documents all `DG_*` environment switches
- Splitting the largest modules without changing behavior
- CI (lint + tests) on GitHub Actions

## Reporting problems

Open an [issue](https://github.com/lucasgreg/docgeral-studio/issues) using the bug template. Attach the relevant
`diretor.log` / `motor/run.log` excerpt. **Never attach `dados/` or paste API keys.**
For security issues, see [SECURITY.md](SECURITY.md).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) and the [Code of Conduct](CODE_OF_CONDUCT.md).

## License

No license has been chosen yet. Until a `LICENSE` file is added, default copyright applies and the code is
**not** licensed for reuse. Third-party assets keep their own licenses: fonts under the SIL Open Font License
(`assets/fonts/LICENCAS/`), three.js under MIT.

## Authorship

Maintained by [@lucasgreg](https://github.com/lucasgreg). Doc Geral Studio started as a Windows tool shared within
the Dark Palace creator community; this repository contains the macOS port and the extensions developed on top of it.
