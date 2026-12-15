"""YouTube pediu "confirme que voce nao e um robo" (14/dez): o aluno confirma numa janela do Chrome SO do estudio
(dados/youtube_conta) e o yt-dlp passa a baixar com os cookies desse perfil. O estudio nunca resolve a verificacao."""
import atexit
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PERFIL = RAIZ / "dados" / "youtube_conta"
OK = PERFIL / "confirmado.flag"
COOKIES = PERFIL / "cookies.txt"
AVISO = RAIZ / "dados" / "youtube_bloqueado.json"
TESTE = "https://www.youtube.com/watch?v=wnIPDmxBU_Q"


def renova(max_horas=0.33):
    """15/dez: o aluno nao precisa abrir a janela: se a copia tem mais de `max_horas`, o Chrome escondido visita o YouTube e
    exporta cookies novos (uma vez, mesmo com varios downloads juntos). Janela do aluno aberta = nao mexe."""
    if not OK.exists() or _aberto():
        return
    import fcntl
    PERFIL.mkdir(parents=True, exist_ok=True)
    with open(PERFIL / "renova.lock", "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        if COOKIES.exists() and time.time() - COOKIES.stat().st_mtime < max_horas * 3600:
            return
        try:
            n = exporta()
            msg = f"{n} cookies renovados"
        except Exception as e:                                   # noqa: BLE001 - segue com a copia que existe
            msg = f"renovação falhou: {type(e).__name__} {str(e)[:100]}"
        with open(PERFIL.parent / "youtube_conta.log", "a", encoding="utf-8") as f:
            f.write(time.strftime("%F %T ") + msg + "\n")


def cookies_args():
    """Copia descartavel por download: varios yt-dlp ao mesmo tempo nao escrevem no mesmo arquivo."""
    renova()
    if not (OK.exists() and COOKIES.exists()):
        return []
    fd, tmp = tempfile.mkstemp(prefix="yt_", suffix=".txt", dir=PERFIL)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(COOKIES.read_text(encoding="utf-8"))
    atexit.register(lambda: Path(tmp).unlink(missing_ok=True))
    return ["--cookies", tmp]


def exporta():
    """O Chrome 159 grava os cookies num formato que o yt-dlp nao le ("v11"): quem os entrega e o proprio Chrome, aberto
    escondido no perfil do estudio. So youtube/google; arquivo so para este usuario (600)."""
    from websocket import create_connection
    porta_f = PERFIL / "DevToolsActivePort"
    porta_f.unlink(missing_ok=True)
    pr = subprocess.Popen([_chrome(), f"--user-data-dir={PERFIL}", "--profile-directory=Default", "--headless=new",
                           "--remote-debugging-port=0", "--no-first-run", "about:blank"],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            if porta_f.exists() and len(porta_f.read_text().split()) >= 2:
                break
            time.sleep(.2)
        porta, caminho = porta_f.read_text().split()[:2]
        ws = create_connection(f"ws://127.0.0.1:{porta}{caminho}", timeout=30, suppress_origin=True)
        ws.send(json.dumps({"id": 2, "method": "Target.createTarget", "params": {"url": "https://www.youtube.com/"}}))
        time.sleep(9)                    # o navegador visita o YouTube e o YouTube renova a sessao, como quando voce abria a janela
        ws.send(json.dumps({"id": 1, "method": "Storage.getCookies"}))
        while True:
            m = json.loads(ws.recv())
            if m.get("id") == 1:
                break
        ws.close()
    finally:
        pr.terminate()
        try:
            pr.wait(10)
        except subprocess.TimeoutExpired:
            pr.kill()
    linhas = ["# Netscape HTTP Cookie File"]
    for c in m["result"]["cookies"]:
        d = c["domain"]
        if not d.lstrip(".").endswith(("youtube.com", "google.com")):
            continue
        linhas.append("\t".join([d, "TRUE" if d.startswith(".") else "FALSE", c["path"], "TRUE" if c["secure"] else "FALSE",
                                 str(int(c["expires"])) if c.get("expires", -1) > 0 else "0", c["name"], c["value"]]))
    fd = os.open(COOKIES, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("\n".join(linhas) + "\n")
    return len(linhas) - 1


def bloqueou(projeto, n):
    AVISO.parent.mkdir(parents=True, exist_ok=True)
    AVISO.write_text(json.dumps({"projeto": projeto, "n": n, "quando": time.time()}, ensure_ascii=False), encoding="utf-8")


def estado():
    try:
        return {"bloqueado": json.loads(AVISO.read_text(encoding="utf-8")), "confirmado": OK.exists()}
    except (OSError, ValueError):
        return {"bloqueado": None, "confirmado": OK.exists()}


def _chrome():
    for p in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
              os.path.expanduser("~/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
              r"C:\Program Files\Google\Chrome\Application\chrome.exe",
              r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"):
        if os.path.exists(p):
            return p
    return None


def abrir():
    exe = _chrome()
    if not exe:
        return {"erro": "não achei o Google Chrome neste computador"}
    PERFIL.mkdir(parents=True, exist_ok=True)
    subprocess.Popen([exe, f"--user-data-dir={PERFIL}", "--profile-directory=Default", "--no-first-run",
                      "--no-default-browser-check", TESTE])
    return {"ok": True}


def _aberto():
    """A trava do Chrome e um link "maquina-PID"; sobra de um Chrome encerrado nao conta."""
    try:
        os.kill(int(os.readlink(PERFIL / "SingletonLock").rsplit("-", 1)[1]), 0)
        return True
    except (OSError, ValueError, IndexError):
        return False


def _fecha_janela():
    """Equivale ao Cmd+Q, so para o Chrome DESTE perfil (nunca o Chrome normal do aluno)."""
    r = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True).stdout
    for linha in r.splitlines():
        pid, _, cmd = linha.strip().partition(" ")
        if f"--user-data-dir={PERFIL}" in cmd and "--type=" not in cmd and "Helper" not in cmd:
            try:
                os.kill(int(pid), 15)
            except OSError:
                pass
    for _ in range(40):
        if not _aberto():
            return
        time.sleep(.5)


def testar():
    if _aberto():
        _fecha_janela()
    if _aberto():
        return {"erro": "a janela do YouTube ainda está aberta: aperte Cmd+Q nela e teste de novo"}
    try:
        exporta()
        r = subprocess.run([sys.executable, "-m", "yt_dlp", "--simulate", "--no-warnings", "--cookies", str(COOKIES), TESTE],
                           capture_output=True, text=True, timeout=90)
    except Exception as e:                                     # noqa: BLE001
        return {"erro": f"não consegui testar ({type(e).__name__}: {str(e)[:120]})"}
    if r.returncode:
        return {"erro": "o YouTube ainda não liberou: " + (r.stderr or "").strip().splitlines()[-1][:160]}
    OK.write_text(time.strftime("%F %T"), encoding="utf-8")
    AVISO.unlink(missing_ok=True)
    return {"ok": True}
