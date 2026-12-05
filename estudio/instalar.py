# -*- coding: utf-8 -*-
"""instalar.py - prepares this computer for the studio. INSTALAR.bat installs Python when it is missing and then calls
`instalar.py --completo`; ABRIR_ESTUDIO.bat calls `instalar.py --rapido` when a new version brings a library that is not
here yet. Installs only what is missing (never upgrades the student's other packages, never uninstalls anything):

  1 the Python libraries (requirements.txt)          pip, into this Python (yt-dlp always to the newest)
  2 the render browser (Chromium)                    python -m playwright install chromium
  3 ffmpeg                                           winget (Gyan.FFmpeg), when it is not on the PATH
  4 the style's fonts                                Google Fonts, when one is missing from assets/fonts
  5 Google Chrome                                    winget, when missing: the Flow accounts open in it
  6 Microsoft Visual C++ runtime                     winget, when missing: the reviewer's libraries need it
  7 Node.js, Codex CLI and Claude CLI                winget (Node.js LTS) + npm, each only when missing. The LOGIN is
                                                     the student's: at the end the script offers to open it (S/N)
  8 the NVIDIA card and the narration reviewer       found by itself (nvidia-smi); with a card: faster-whisper, the
                                                     card's libraries (cuBLAS 12, cuDNN 9) and the Whisper model
                                                     (~3.5 GB the first time). Without a card nothing is installed.
  9 shortcut "Doc Geral Studio" on the Desktop       to ABRIR_ESTUDIO.bat
Then it shows the same checklist as the studio's Instalação page (checar.py). It never asks for or stores a password.
A program winget installs is found in THIS window (the PATH is read again from Windows): no need to reopen it.
Support/tests: DG_INSTALAR_PULAR="8,9" skips those steps.
"""
import importlib
import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent
sys.path.insert(0, str(AQUI))
sys.path.insert(0, str(RAIZ / "motor"))
PASSOS = 9
PULAR = {x.strip() for x in (os.environ.get("DG_INSTALAR_PULAR") or "").split(",") if x.strip()}
WINGET = ["--accept-source-agreements", "--accept-package-agreements", "--disable-interactivity"]


def passo(n, txt):
    print(f"\n[{n}/{PASSOS}] {txt}", flush=True)
    if str(n) in PULAR:
        print("   (pulado: DG_INSTALAR_PULAR)")
        return False
    return True


def roda(argv):
    print("   > " + " ".join(str(a) for a in argv[:6]) + (" ..." if len(argv) > 6 else ""), flush=True)
    try:
        return subprocess.call(argv)
    except OSError as e:
        print(f"   não consegui rodar ({e})")
        return 1


def pip(*pacotes):
    return roda([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", *pacotes])


def atualiza_path():
    """The PATH Windows has NOW (machine + user), in front of this window's: what winget/npm just installed is found
    without closing the window."""
    if os.name != "nt":
        return
    import winreg
    partes = []
    for raiz, chave in ((winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
                        (winreg.HKEY_CURRENT_USER, "Environment")):
        try:
            with winreg.OpenKey(raiz, chave) as k:
                partes += [os.path.expandvars(p) for p in str(winreg.QueryValueEx(k, "Path")[0]).split(";") if p]
        except OSError:
            pass
    partes += [os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WinGet\Links"), os.path.expandvars(r"%APPDATA%\npm"),
               r"C:\Program Files\nodejs"]
    vistos, novo = set(), []
    for p in partes + os.environ.get("PATH", "").split(";"):
        if p and p.lower() not in vistos:
            vistos.add(p.lower())
            novo.append(p)
    os.environ["PATH"] = ";".join(novo)


def winget(pacote, nome, extra=()):
    if not shutil.which("winget"):
        print(f"   o winget (instalador do Windows) não existe neste PC: instale o {nome} à mão e rode de novo.")
        return False
    roda(["winget", "install", "--id", pacote, "-e", *WINGET, *extra])
    atualiza_path()
    return True


def exe(nome):
    return shutil.which(nome) or shutil.which(nome + ".cmd") or shutil.which(nome + ".exe")


# ── os passos ────────────────────────────────────────────────────────────────────────────────────────────────────────
def bibliotecas():
    pip("-r", str(RAIZ / "requirements.txt"))
    pip("--upgrade", "yt-dlp")                        # YouTube changes: always the newest
    importlib.invalidate_caches()


def chromium():
    roda([sys.executable, "-m", "playwright", "install", "chromium"])


def ffmpeg():
    if exe("ffmpeg") and exe("ffprobe"):
        print("   já instalado")
        return
    if winget("Gyan.FFmpeg", "ffmpeg"):
        print("   ffmpeg: " + ("instalado" if exe("ffmpeg") else "não apareceu ainda: rode o INSTALAR.bat de novo"))
    else:
        print("   Baixe o ffmpeg em https://www.gyan.dev/ffmpeg/builds/ (release essentials), descompacte e ponha a pasta\n"
              "   bin no PATH do Windows. O guia COMECE_AQUI mostra o passo a passo.")


def fontes():
    import fontes_google
    if fontes_google.faltando():
        fontes_google.baixa_tudo()
    else:
        print("   todas aqui")


def chrome():
    from flow_rc import contas as CT
    if CT.chrome_exe():
        print("   já instalado")
        return
    winget("Google.Chrome", "Google Chrome")
    print("   Google Chrome: " + ("instalado" if CT.chrome_exe() else "não apareceu: instale em google.com/chrome"))


def vcredist():
    sis = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    if all((sis / f).exists() for f in ("vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll")):
        print("   já instalado")
        return
    winget("Microsoft.VCRedist.2015+.x64", "Visual C++ (x64)")


def node_codex_claude():
    if not exe("node") or not exe("npm"):
        print("   Node.js (o Codex e o Claude CLI rodam nele)")
        winget("OpenJS.NodeJS.LTS", "Node.js")
    npm = exe("npm")
    if not npm:
        print("   sem Node.js: o Codex e o Claude CLI ficam de fora (o estúdio funciona com a chave Gemini).")
        return
    for nome, pacote in (("codex", "@openai/codex"), ("claude", "@anthropic-ai/claude-code")):
        if exe(nome):
            print(f"   {nome}: já instalado")
            continue
        roda([npm, "install", "-g", pacote])
        atualiza_path()
        print(f"   {nome}: " + ("instalado" if exe(nome) else "não deu certo agora (rode o INSTALAR.bat de novo)"))


def revisor_da_narracao():
    """Only with an NVIDIA card. Each piece is checked before, so a second run downloads nothing."""
    import checar
    nome = checar.placa()
    if not nome:
        print("   sem placa NVIDIA: tudo roda no processador. O revisor da narração fica desligado\n"
              "   (a narração continua com as outras conferências).")
        return
    print(f"   placa encontrada: {nome}")
    if importlib.util.find_spec("faster_whisper") is None:
        pip("faster-whisper>=1.0")
        importlib.invalidate_caches()
    import revisor_voz
    if revisor_voz.falta_na_placa():
        print("   bibliotecas da placa (cuBLAS e cuDNN, cerca de 2 GB, só uma vez)")
        pip("nvidia-cublas-cu12", "nvidia-cudnn-cu12>=9,<10")
    else:
        print("   bibliotecas da placa: já instaladas")
    if not revisor_voz.modelo_baixado():
        print(f"   modelo que ouve a narração: Whisper {revisor_voz.MODELO} (cerca de 1,5 GB, só uma vez)")
        try:
            from faster_whisper.utils import download_model
            download_model(revisor_voz.MODELO)
        except Exception as e:                         # noqa: BLE001
            print(f"   não consegui baixar agora ({type(e).__name__}). Rode o INSTALAR.bat de novo com a internet ligada.")
    else:
        print(f"   modelo que ouve a narração: já baixado ({revisor_voz.MODELO})")
    print("   revisor da narração: " + ("LIGADO na placa de vídeo" if revisor_voz.ativo() else "desligado · " + revisor_voz.motivo()))


def atalho():
    bat, pasta = (str(p).replace("'", "''") for p in (RAIZ / "ABRIR_ESTUDIO.bat", RAIZ))   # a folder like D'Angelo
    ps = ("$d=[Environment]::GetFolderPath('Desktop'); $l=Join-Path $d 'Doc Geral Studio.lnk'; "
          "if (Test-Path $l) { 'ja existe' } else { $s=(New-Object -ComObject WScript.Shell).CreateShortcut($l); "
          f"$s.TargetPath='{bat}'; $s.WorkingDirectory='{pasta}'; $s.Save(); 'criado' }}")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True)
    print("   atalho 'Doc Geral Studio' na Área de Trabalho: " + ((r.stdout or "").strip().replace("ja existe", "já existe")
                                                              or "não consegui criar"))


def pergunta(txt):
    try:
        return input(f"   {txt} (S/N): ").strip().lower().startswith("s")
    except (EOFError, KeyboardInterrupt):
        print()
        return False


def logins():
    """The logins are the student's (the browser opens; the studio never sees the password). Only offered."""
    import checar
    for nome, fn, cmd, conta in (("Codex", checar.codex, ["login"], "ChatGPT"),
                                 ("Claude CLI", checar.claude, ["auth", "login"], "Claude")):
        try:
            ok, st = fn()
        except Exception:                              # noqa: BLE001
            ok, st = False, "não instalado"
        if ok or st != "sem login":
            continue
        base = exe(nome.split()[0].lower())
        if base and pergunta(f"{nome} instalado e sem login. Quer entrar agora na sua conta do {conta}?"):
            roda([base, *cmd])


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:                                  # noqa: BLE001
        pass
    rapido = "--rapido" in sys.argv
    print("DOC GERAL STUDIO · instalação" + (" (só as peças novas)" if rapido else ""))
    if sys.version_info < (3, 10):
        print("Este Python é antigo (%d.%d). Rode o INSTALAR.bat: ele instala o Python 3.12." % sys.version_info[:2])
        return 1
    atualiza_path()
    etapas = [(1, "Bibliotecas do Python", bibliotecas), (2, "Navegador do render (Chromium)", chromium)]
    if not rapido:
        etapas += [(3, "ffmpeg", ffmpeg), (4, "Fontes do estilo", fontes), (5, "Google Chrome (contas do Flow)", chrome),
                   (6, "Microsoft Visual C++ (x64)", vcredist), (7, "Node.js, Codex CLI e Claude CLI", node_codex_claude),
                   (8, "Placa de vídeo e revisor da narração", revisor_da_narracao),
                   (9, "Atalho na Área de Trabalho", atalho)]
    for n, txt, fn in etapas:
        if passo(n, txt):
            try:
                fn()
            except Exception as e:                     # noqa: BLE001 - one step never stops the others
                print(f"   não deu certo agora ({type(e).__name__}: {e}). Rode o INSTALAR.bat de novo depois.")
    if rapido:
        return 0
    print("\n──────── o que este computador tem (igual à tela Configurações › Instalação) ────────")
    import checar
    ok = True
    for i in checar.tudo():
        estado = i.get("estado") or ("ok" if i["ok"] else ("FALTA" if i["precisa"] else "--"))
        print("  %-15s %-32s %s" % (estado, i["nome"], i["detalhe"]))
        ok = ok and (i["ok"] or not i["precisa"] or i["id"] in ("chave_fish", "ia"))
    print()
    logins()
    print("\nAs chaves (Fish Audio obrigatória; Gemini, Pexels, Pixabay opcionais) você coloca no estúdio, em\n"
          "Configurações › Chaves. As contas do Google Flow, em Configurações › Contas do Flow.")
    print("Pronto: abra o estúdio pelo atalho 'Doc Geral Studio' (ou ABRIR_ESTUDIO.bat)." if ok
          else "Falta algo acima marcado com FALTA: rode o INSTALAR.bat de novo.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
