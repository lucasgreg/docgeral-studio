# Doc Geral Studio — Open Source Profile

Repository: https://github.com/lucasgreg/docgeral-studio
Maintainer: [@lucasgreg](https://github.com/lucasgreg)

## Overview

Doc Geral Studio is a local application that turns a narration script into a finished documentary-style video
(1080p, 24 fps MP4). It combines text-to-speech, LLM-driven editing decisions, archive and stock media search,
programmatic animated graphics and an ffmpeg/Chromium render pipeline, all controlled from a browser UI served
on `127.0.0.1`.

It started as a Windows tool shared within the Dark Palace creator community. This repository contains the
maintainer's macOS port and the features developed on top of it.

## Problem it solves

Narrated documentary videos require many manual, time-consuming steps: narration, research of footage and photos,
graphics, timing every cut to the voice, and rendering. Doing this for several videos per week is not feasible for a
single creator. Doc Geral Studio automates the full chain and makes each step resumable and inspectable (every
decision is written to a project folder as JSON and logs).

## Who can benefit

- Independent creators producing narrated explainer, history, science or travel videos.
- Developers interested in LLM-orchestrated media pipelines: multi-engine fallback, quota handling,
  word-timed rendering, programmatic motion graphics.
- Educators and small teams who need documentary-style material without a video editor.

## Existing features (implemented in this repository)

- Script → narration (Fish Audio, DarkPlanner) with word-level timing and number normalization.
- Automatic script language detection.
- LLM edit plan with a fallback queue across Codex CLI, Claude CLI, Gemini, Antigravity CLI and DeepSeek;
  engines out of quota are removed until their reset time.
- Media search: YouTube (yt-dlp), Wikimedia Commons, archive.org, Pexels, Pixabay; LLM shot selection;
  reusable local footage cache.
- Content filter for archive photos (multilingual keywords + LLM vision review).
- AI image generation for gaps (Google Flow via Chrome profiles, Codex, Gemini).
- Library of animated HTML/CSS/Canvas graphics (maps, rankings, counters, timelines, satellite routes,
  documents, 2D reconstructions) with visual themes.
- Chromium/Playwright scene render, ffmpeg mix, hardware encoder detection (VideoToolbox, NVENC, AMF, QSV).
- Render queue with a system-wide lock; delivery verification of the output MP4.
- Script writer module: research, outline, chapters, review, second-source fact checking, cultural adaptation.

Experimental (in code, limited real-world testing): parallel Google Flow accounts, DarkPlanner assisted image mode,
LLM-generated custom scene components, parallel sub-agent planning for long videos, narrative fidelity mode.

## Technologies

Python 3, Playwright + Chromium, ffmpeg, numpy/scipy/Pillow, yt-dlp, three.js, plain HTML/JS UI (no build step),
CLI and HTTP integrations with several LLM and TTS providers.

## Technical highlights

- **Engine-agnostic LLM layer** (`motor/llm.py`): per-task queues (text, vision, image), immediate fallback on errors,
  quota-aware exclusion with provider-reported reset times, usage logging without storing prompt content.
- **Word-timed editing**: cuts and on-screen graphics are aligned to the actual spoken word timestamps.
- **Deterministic guards around LLM output**: plans are validated locally (numbers on screen must be in the narration,
  on-screen text must match the narration language, pacing and repetition rules) before rendering.
- **Resumability**: every stage writes its artifacts; "Continue" skips work already done and never pays twice for narration.
- **Cross-platform process control** (macOS/Windows) without blocking system tools.

## Current state, honestly

- Used for real video productions by the maintainer.
- No automated test suite yet; checks are manual.
- UI, logs and many comments are in Portuguese.
- Some modules are very large and would benefit from careful splitting.
- No license chosen yet (being decided; see README).
- Some integrations (YouTube downloads, browser automation of Google Flow) depend on third-party terms of use.

## Potential use by third parties

- As a complete local tool for creators (after installation and their own API keys).
- As reusable components: the LLM fallback layer, the graphics library (`motor/doc_pecas*.py`), the hardware
  encoder detection (`motor/render_hw.py`), the ffprobe parsing helpers and the render lock.

## Evolution plan (not implemented yet)

1. Automated tests for deterministic logic and a GitHub Actions CI.
2. English UI (i18n) and English documentation of all configuration switches.
3. Package the reusable components with clear interfaces.
4. Refactor the largest modules without behavior changes, guided by tests.
5. Make third-party-terms-sensitive integrations optional and clearly isolated.

## How external developers can contribute

- Write tests for pure functions (number normalization, pacing rules, plan validation).
- Translate the UI and documentation.
- Report and fix platform issues (Windows re-testing, Linux support).
- Add graphics templates or visual themes.
- Improve installation on clean machines.

See [CONTRIBUTING.md](CONTRIBUTING.md).

## How a Claude subscription would help

The maintainer already uses Claude Code in the development workflow (debugging, macOS porting, writing changes and
the project's internal notes), and the studio itself can use the Claude CLI as one of its LLM engines. Extended access
would be used for:

- **Tests:** building the missing test suite for the deterministic parts of the pipeline.
- **Maintenance:** reviewing and safely splitting the largest modules with test coverage.
- **Documentation:** English documentation of architecture, configuration and the graphics library.
- **Internationalization:** translating the UI and messages.
- **Expansion:** Linux support and re-testing the Windows build after the macOS changes.
- **Running the pipeline:** the plan step of long videos is LLM-intensive; higher limits allow more end-to-end testing.

No usage, download or impact numbers are claimed in this document.
