# -*- coding: utf-8 -*-
"""ollama_esp.py - Ollama local engine (100% free, no quota, runs on your Mac).
Same contract as other engines: disponivel(), fora(papel), ask_text(...), ask_vision(...)."""
import json
import os
import re
import subprocess
import threading
import time

OLLAMA = os.environ.get("OLLAMA_BIN") or "/opt/homebrew/bin/ollama"
MODELO_TEXTO = os.environ.get("DG_OLLAMA_MODELO", "qwen2.5:7b")
MODELO_VISAO = os.environ.get("DG_OLLAMA_MODELO_VISAO", "llava:7b")
# Conservative parallelism for local inference - adjust based on your RAM
PARALELO = int(os.environ.get("DG_OLLAMA_PARALELO", "2") or "2")
_SEM = threading.BoundedSemaphore(max(1, PARALELO))
_FORA = {"motivo": "", "ate": 0.0}
_CACHE = {}
# Ollama doesn't have quota, but can be busy or model not loaded
RX_BUSY = re.compile(r"connection refused|model not found|not installed|no such model", re.I)
# Strip ANSI escape codes (spinner, colors) from ollama output
RX_ANSI = re.compile(r"\x1b\[[0-9;?]*[a-zA-Z]|\x1b\][^\x07]*\x07|\x07|\x1b[P^_][^\x1b]*\x1b\\")
# Strip Unicode braille spinner characters (⠁⠂⠃⠄⠅⠆⠇⠈⠉⠊⠋⠌⠍⠎⠏⠐⠑⠒⠓⠔⠕⠖⠗⠘⠙⠚⠛⠜⠝⠞⠟⠠⠡⠢⠣⠤⠥⠦⠧⠨⠩⠪⠫⠬⠭⠮⠯⠰⠱⠲⠳⠴⠵⠶⠷⠸⠹⠺⠻⠼⠽⠾⠿)
RX_BRAILLE = re.compile(r"[⠀-⣿]")


def _limpa(txt):
    txt = RX_ANSI.sub("", txt)
    txt = RX_BRAILLE.sub("", txt)
    return txt.strip()

# Usage logging for consumption monitoring
_USAGE_LOG = os.environ.get("ESP_MOTORES_DIR") or os.path.dirname(os.path.abspath(__file__))
_USAGE_LOG = os.path.join(_USAGE_LOG, "_ollama_usage.jsonl")
_USAGE_LOCK = threading.Lock()


def _log_usage(tag, modelo, chars_prompt, chars_resp):
    """Log usage for consumption monitoring."""
    try:
        with _USAGE_LOCK:
            entry = {
                "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "tag": str(tag or "")[:60],
                "modelo": modelo,
                "chars_prompt": chars_prompt,
                "chars_resposta": chars_resp,
            }
            with open(_USAGE_LOG, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _env():
    """Clean environment for subprocess."""
    e = dict(os.environ)
    # Remove any Claude Code env vars that might interfere
    for k in list(e):
        ku = k.upper()
        if ku.startswith(("CLAUDE_", "ANTHROPIC_")):
            e.pop(k, None)
    return e


def logado():
    """Check if Ollama server is running and model is available."""
    if "login" in _CACHE:
        return _CACHE["login"]
    ok = False
    try:
        # Check server
        r = subprocess.run([OLLAMA, "list"], capture_output=True, text=True, timeout=10,
                           env=_env(), encoding="utf-8", errors="replace")
        if r.returncode == 0 and MODELO_TEXTO.split(":")[0] in r.stdout:
            ok = True
    except Exception:
        ok = False
    _CACHE["login"] = ok
    return ok


def disponivel():
    return bool(os.path.exists(OLLAMA)) and logado()


def fora(papel="texto"):
    if papel == "imagem":
        return "Ollama não gera imagem diretamente (use Nano Banana/Flow)"
    if _FORA["ate"] > time.time():
        return _FORA["motivo"]
    if not disponivel():
        return "Ollama não está rodando ou modelo não instalado"
    return ""


def _roda_ollama(prompt, modelo, timeout, is_json=False):
    """Run ollama with prompt via stdin."""
    argv = [OLLAMA, "run", modelo]
    if is_json:
        argv += ["--format", "json"]

    with _SEM:
        p = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, env=_env(),
                             text=True, encoding="utf-8", errors="replace")
        try:
            out, _ = p.communicate(prompt, timeout=timeout)
        except subprocess.TimeoutExpired:
            p.kill()
            raise TimeoutError(f"ollama {modelo} passou de {timeout}s")

    if p.returncode != 0:
        if RX_BUSY.search(out):
            _FORA.update(motivo=f"Ollama ocupado/sem modelo: {out[:120]}", ate=time.time() + 300)
        raise RuntimeError(f"ollama {modelo}: {out[:160]}")

    return _limpa(out)


def ask_text(prompt, effort="high", timeout=600, tag="text", valida=None):
    """Text generation via Ollama."""
    # Add instruction for JSON if validator provided (ollama follows prompt better than --format json)
    if valida is not None:
        prompt += "\n\nResponda APENAS com JSON válido, sem texto extra."

    resp = _roda_ollama(prompt, MODELO_TEXTO, timeout)
    _log_usage(tag, MODELO_TEXTO, len(prompt), len(resp))
    return resp


def ask_vision(frames, prompt, effort="medium", timeout=300, tag="visao"):
    """Vision via Ollama (llava). Frames are file paths."""
    frames = [str(f) for f in (frames or []) if f and os.path.exists(str(f))]
    if not frames:
        return ""

    # For Ollama vision, we need to pass image paths
    # llava expects: ollama run llava:7b "prompt" --image image1.jpg --image image2.jpg
    argv = [OLLAMA, "run", MODELO_VISAO]
    for f in frames:
        argv += ["--image", f]
    argv.append(prompt)

    with _SEM:
        p = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             env=_env(), text=True, encoding="utf-8", errors="replace")
        try:
            out, _ = p.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            p.kill()
            raise TimeoutError(f"ollama vision passou de {timeout}s")

    if p.returncode != 0:
        if RX_BUSY.search(out):
            _FORA.update(motivo=f"Ollama vision ocupado: {out[:120]}", ate=time.time() + 300)
        raise RuntimeError(f"ollama vision: {out[:160]}")

    _log_usage(tag, MODELO_VISAO, len(prompt), len(out))
    return out.strip()


ask_images = ask_vision


if __name__ == "__main__":
    print("disponivel:", disponivel())
    print("fora(texto):", fora("texto"))
    print("fora(visao):", fora("visao"))
    # Quick test
    if disponivel():
        try:
            r = ask_text("Diga apenas: OK", timeout=30)
            print("teste ask_text:", r[:50])
        except Exception as e:
            print("erro teste:", e)