# -*- coding: utf-8 -*-
"""checar.py - what this computer has, and which AI engines are ready. The studio's Instalação tab shows this list and the
engine chips use it (an engine that is not ready shows crossed out). It never reads or shows a key's value.

    python checar.py         # the list on the screen
"""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "motor"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
INST = "INSTALAR.command" if sys.platform == "darwin" else "INSTALAR.bat"   # Mac 14/nov
CHAVES_F = RAIZ / "dados" / "chaves.json"
ENV_CHAVE = {"fish": "FISH_API_KEY", "gemini": "GEMINI_API_KEY", "deepseek": "DEEPSEEK_API_KEY",
             "pexels": "PEXELS_API_KEY", "pixabay": "PIXABAY_API_KEY", "darkplanner": "DARKPLANNER_API_KEY"}


def chaves():
    """{name: value} saved in dados/chaves.json (only this computer)."""
    try:
        d = json.loads(CHAVES_F.read_text(encoding="utf-8-sig"))   # a file saved by Notepad may start with a BOM
        return {k: str(v) for k, v in d.items() if k in ENV_CHAVE and v}
    except Exception:                                  # noqa: BLE001
        return {}


def _roda(argv, timeout=40):
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, creationflags=NOWIN, encoding="utf-8",
                           errors="replace", shell=str(argv[0]).lower().endswith((".cmd", ".bat")))
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except Exception as e:                             # noqa: BLE001
        return -1, str(e)


def _tem_mod(nome):
    return importlib.util.find_spec(nome) is not None


def chromium_ok():
    if not _tem_mod("playwright"):
        return False
    code, out = _roda([sys.executable, "-c", "from playwright.sync_api import sync_playwright\n"
                       "with sync_playwright() as p:\n b = p.chromium.launch(); b.close(); print('ok')"], timeout=90)
    return code == 0 and "ok" in out


def chip_mac():
    """Mac (13/nov): 'Apple M3 · GPU de 10 núcleos' - the chip draws the scenes (Metal) and encodes the video (VideoToolbox)."""
    if sys.platform != "darwin":
        return ""
    code, out = _roda(["sysctl", "-n", "machdep.cpu.brand_string"], timeout=5)
    nome = out.strip() if code == 0 else ""
    if not nome.startswith("Apple"):
        return ""
    code, out = _roda(["system_profiler", "SPDisplaysDataType"], timeout=20)
    m = re.search(r"Total Number of Cores:\s*(\d+)", out or "")
    return nome + (f" · GPU de {m.group(1)} núcleos" if m else "")


def placa():
    """The NVIDIA card's name, found by itself (nvidia-smi comes with the driver); '' = none."""
    exe = shutil.which("nvidia-smi")
    if not exe:
        return ""
    code, out = _roda([exe, "--query-gpu=name", "--format=csv,noheader"], timeout=15)
    linhas = [x.strip() for x in out.splitlines() if x.strip()] if code == 0 else []
    return linhas[0] if linhas else ""


def revisor(nome_placa):
    """(ok, short state, detail) of the narration reviewer. It needs the NVIDIA card, faster-whisper, the card's
    libraries and the Whisper model; INSTALAR.bat puts in what is missing."""
    base = "ouve cada parte e refaz o que sair errado · automático com GPU"
    if not nome_placa:
        return False, "não tem", "sem placa NVIDIA: a narração segue com as outras conferências"
    if not _tem_mod("faster_whisper"):
        return False, "falta", base + " · rode o " + INST
    import revisor_voz
    if revisor_voz.falta_na_placa():
        return False, "falta", "faltam as bibliotecas da placa · rode o " + INST
    if not revisor_voz.modelo_baixado():
        return False, "falta", "falta baixar o modelo que ouve (1,5 GB) · rode o " + INST
    return True, "ligado", base


def flow():
    """(ok, short state, detail) of the Flow image engine: its library and how many accounts are saved."""
    pasta = RAIZ / "dados" / "flow_contas"
    n = len([p for p in pasta.iterdir() if p.is_dir()]) if pasta.is_dir() else 0
    if not _tem_mod("websocket"):
        return False, "falta", "falta a biblioteca websocket-client · rode o " + INST
    if not n:
        return False, "sem conta", "nenhuma conta ainda · Configurações › Contas do Flow"
    return True, "pronto", f"{n} conta(s) em Configurações › Contas do Flow"


def _fora_recente(motor):
    """(until epoch, reason) when a recent video found `motor` over its limit and that time has not come yet.
    `codex login status` only says the login exists (27/set: "logado" on screen while every call answered "You've hit
    your usage limit ... try again at 4:26 PM")."""
    import glob
    import time
    melhor = None
    arqs = glob.glob(str(RAIZ / "projetos" / "*" / "diretor" / "_motores_fora.json"))
    for f in sorted(arqs, key=os.path.getmtime, reverse=True)[:8]:
        try:
            d = json.loads(Path(f).read_text(encoding="utf-8")).get(motor) or {}
        except (OSError, ValueError, AttributeError):
            continue
        for x in d.values():
            ate, motivo = float(x.get("ate") or 0), str(x.get("motivo") or "")
            if not re.search(r"(?i)usage limit|quota|cota|rate.?limit|429", motivo):
                continue
            import base
            quando = os.path.getmtime(f)                # the time the engine gave (counted from when it was said)
            p = base.prazo_do_aviso(motivo, desde=quando)
            if p:
                ate = quando + p
            if ate > time.time() and (melhor is None or ate > melhor[0]):
                melhor = (ate, motivo)
    return melhor


def codex():
    exe = shutil.which("codex") or shutil.which("codex.cmd")
    if not exe:
        return False, "não instalado"
    code, out = _roda([exe, "login", "status"])
    logado = "logged in" in out.lower() and "not logged" not in out.lower()
    if not logado:
        return False, "sem login"
    fora = _fora_recente("codex")
    if fora:
        import time
        return False, "cota até " + time.strftime("%H:%M", time.localtime(fora[0]))
    return True, "logado"


def claude():
    exe = shutil.which("claude") or shutil.which("claude.cmd")
    if not exe:
        return False, "não instalado"
    import claude_esp
    claude_esp._CACHE.pop("login", None)               # a login that fell (or came back) shows on the next check
    ok = claude_esp.logado()
    return ok, "logado" if ok else "sem login"


def agy():
    import agy_esp
    exe = agy_esp.AGY
    if not (shutil.which(exe) or os.path.exists(exe)):
        return False, "não instalado"
    ok = agy_esp.logado(forca=True)
    return ok, "logado" if ok else "sem login"


def tudo(rapido=False):
    """[{id, nome, ok, detalhe, precisa}] — precisa: True = the video cannot be made without it."""
    ch = chaves()
    v = sys.version_info
    itens = [{"id": "python", "nome": "Python 3.10 ou mais novo", "ok": v >= (3, 10), "detalhe": "%d.%d.%d" % v[:3], "precisa": True}]
    ff = shutil.which("ffmpeg") and shutil.which("ffprobe")
    itens.append({"id": "ffmpeg", "nome": "ffmpeg", "ok": bool(ff), "detalhe": "corta, junta e codifica os vídeos", "precisa": True})
    libs = {"PIL": "Pillow", "numpy": "numpy", "scipy": "scipy", "playwright": "Playwright", "yt_dlp": "yt-dlp",
            "num2words": "num2words", "websocket": "websocket-client"}
    faltam = [nome for mod, nome in libs.items() if not _tem_mod(mod)]
    itens.append({"id": "libs", "nome": "Bibliotecas do Python", "ok": not faltam,
                  "detalhe": "faltam: " + ", ".join(faltam) if faltam else ", ".join(libs.values()), "precisa": True})
    if not rapido:
        itens.append({"id": "chromium", "nome": "Navegador do render (Chromium)", "ok": chromium_ok(),
                      "detalhe": "desenha cada quadro das cenas", "precisa": True})
    import fontes_google
    f = fontes_google.faltando()
    itens.append({"id": "fontes", "nome": "Fontes do estilo", "ok": not f, "detalhe": "faltam: " + ", ".join(f) if f else
                  "10 fontes do Google Fonts", "precisa": True})
    mac = chip_mac()
    if mac:                                            # Mac: the Apple chip is the "video card"
        nucleos = os.cpu_count() or 8
        itens.append({"id": "gpu", "nome": "Chip gráfico do Mac", "ok": True, "estado": "em uso",
                      "detalhe": f"{mac} · desenha as cenas (Metal) e grava o vídeo (VideoToolbox) · {nucleos} blocos ao mesmo tempo",
                      "precisa": False})
        itens.append({"id": "revisor", "nome": "Revisor de narração", "ok": True, "estado": "não precisa",
                      "detalhe": "só existe para a voz do Fish com placa NVIDIA; com a voz do DarkPlanner fica de fora",
                      "precisa": False})
    else:
        pl = placa()
        itens.append({"id": "gpu", "nome": "Placa de vídeo (GPU)", "ok": bool(pl), "estado": "em uso" if pl else "não tem",
                      "detalhe": f"{pl} · detectada sozinha" if pl else "sem placa NVIDIA: tudo roda no processador", "precisa": False})
        ok, st, det = revisor(pl)
        itens.append({"id": "revisor", "nome": "Revisor de narração", "ok": ok, "estado": st, "detalhe": det, "precisa": False})
    ok, st, det = flow()
    itens.append({"id": "flow", "nome": "Motor de imagens do Flow", "ok": ok, "estado": st, "detalhe": det, "precisa": False})
    for nome, fn, papel in (("Codex CLI", codex, "conta do ChatGPT · texto, imagem e gerar imagens"),
                            ("Claude CLI", claude, "conta do Claude · texto e imagem"),
                            ("agy (Antigravity)", agy, "conta do Google · texto, imagem e Nano Banana")):
        try:
            ok, st = fn()
        except Exception:                              # noqa: BLE001
            ok, st = False, "não instalado"
        itens.append({"id": nome.split()[0].lower(), "nome": nome, "ok": ok, "detalhe": papel, "estado": st, "precisa": False})
    itens.append({"id": "chave_fish", "nome": "Chave Fish Audio", "ok": "fish" in ch, "detalhe": "a narração",
                  "precisa": "darkplanner" not in ch})         # a voice is needed: Fish or DarkPlanner
    for k, nome in (("darkplanner", "Chave DarkPlanner"), ("gemini", "Chave Gemini"), ("deepseek", "Chave DeepSeek"), ("pexels", "Chave Pexels"), ("pixabay", "Chave Pixabay")):
        itens.append({"id": "chave_" + k, "nome": nome, "ok": k in ch, "detalhe": "opcional", "precisa": False})
    ia = [i for i in itens if i["id"] in ("codex", "claude", "agy") and i["ok"]] or ("gemini" in ch) or ("deepseek" in ch)
    itens.append({"id": "ia", "nome": "Pelo menos uma IA pronta", "ok": bool(ia),
                  "detalhe": "Codex, Claude, agy ou uma chave Gemini/DeepSeek", "precisa": True})
    return itens


def motores(itens=None):
    """Which engine chips are ready: {codex, claude, gemini, agy, deepseek, nano} -> (ok, why)."""
    itens = itens or tudo(rapido=True)
    by = {i["id"]: i for i in itens}
    ch = chaves()
    out = {}
    for k in ("codex", "claude", "agy"):
        i = by.get(k) or {}
        out[k] = (bool(i.get("ok")), i.get("estado") or "não instalado")
    out["gemini"] = ("gemini" in ch, "sem chave" if "gemini" not in ch else "")
    out["deepseek"] = ("deepseek" in ch, "sem chave" if "deepseek" not in ch else "")
    out["fish"] = ("fish" in ch, "sem chave" if "fish" not in ch else "")
    out["darkplanner"] = ("darkplanner" in ch, "sem chave" if "darkplanner" not in ch else "")
    out["nano"] = (out["agy"][0] or out["gemini"][0], "precisa do agy ou da chave Gemini")
    fl = by.get("flow")
    if fl is None:
        ok_fl, _, det = flow()
        fl = {"ok": ok_fl, "detalhe": det}
    out["flow"] = (bool(fl.get("ok")), "" if fl.get("ok") else fl.get("detalhe") or "sem conta do Flow")
    return out


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:                                  # noqa: BLE001
        pass
    for i in tudo():
        print("%-4s %-34s %s" % ("ok" if i["ok"] else ("--" if not i["precisa"] else "FALTA"), i["nome"], i.get("estado") or i["detalhe"]))
