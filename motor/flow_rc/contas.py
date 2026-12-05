"""Contas do Flow (IMAGEM) — PORTE para o DOCGERAL_STUDIO de `PROJETO ROTEIRO CLAUDE/modulos/acervo_midia/contas.py` (26/set/2026),
só o tipo "flow_img" (o GPT não vem). Mesmas regras e os mesmos arquivos de estado na pasta da conta:
  EM_USO.lock "pid ts" (1 conta por processo; dono vivo = em uso) · LIMITE.flag "epoch motivo" (conta fora até o horário) ·
  RELOGAR.flag (precisa de login; quem apaga é o vigia de login ou o motor no 1º projeto aberto) · MODELO_MUDO.flag (gerador_flow).
Regras herdadas (medidas lá): nunca headless nem minimizado (aba escondida para de gerar); 1 conta por processo; só matar o Chrome
da PORTA da conta; login é interativo (janela visível, os cookies ficam no perfil; nenhuma senha é pedida, vista ou guardada).

DOCGERAL (o que mudou do RC — cada linha marcada `# DOCGERAL`):
  - pasta: dados/flow_contas/<apelido>/ (RC: conf/flow_accounts_img/<NN>/), perfil do Chrome em <apelido>/chrome/ (RC: config/chrome_profile);
  - conta.json guarda apelido, e-mail (opcional; nunca senha), porta e número; porta 9961, 9962… (RC: 9550+NN);
  - conta nova nasce com RELOGAR.flag: só entra no rodízio depois que o login for conferido;
  - Chrome SEM --remote-allow-origins=* (o cliente CDP já conecta sem Origin; a opção deixava qualquer site falar com a porta);
  - LOGIN (e a janela que o aluno abre para olhar o Flow) SEM a porta do DevTools (argv_login/abrir_janela_humana): com a porta
    o Google respondeu "Algo deu errado" no login (27/set). O motor só abre com a porta quando a janela do aluno fechou
    (perfil_aberto = o 'lockfile' do Chrome no perfil); o RC abria o login com a porta;
  - abrir_chrome(criar=True) cria o perfil se preciso; o motor nunca abre conta sem perfil;
  - saída do Chrome em DEVNULL (a linha "DevTools listening…" não vai para o log do vídeo) e PowerShell sem janela;
  - criar/remover/info/achar e HOJE.json (imagens do dia) — no RC as contas eram cadastradas à mão.
"""
from __future__ import annotations
import json, os, re, shutil, subprocess, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]                                       # DOCGERAL: a pasta do estúdio (DOCGERAL_STUDIO)
RAIZ = Path(os.environ.get("DG_FLOW_CONTAS") or (ROOT / "dados" / "flow_contas"))   # DOCGERAL: dados/flow_contas/<apelido>/
PORTA_BASE = 9960                                                                  # DOCGERAL: 9961, 9962… (RC: 9550+NN)
BASES = {"flow_img": PORTA_BASE}
URLS = {"flow_img": "https://flow.google.com/"}
# login: o Flow deslogado cai na vitrine /about — abre direto a escolha de conta do Google com volta para o app
LOGIN_URLS = {"flow_img": "https://accounts.google.com/AccountChooser?continue=https%3A%2F%2Fflow.google.com%2F"}
STALE_S = 1500
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)                                 # DOCGERAL: PowerShell sem piscar janela


def _log(cb, m):
    try: (cb or print)(m)
    except Exception: pass


def chrome_exe():
    for p in (r"C:\Program Files\Google\Chrome\Application\chrome.exe", r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
              os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
              "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",                # Mac
              os.path.expanduser("~/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")):
        if p and os.path.exists(p): return p
    return None


# ----------------------------------------------------------------------------- DOCGERAL: cadastro por apelido
_RESERVADOS = {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)}


def _ordem(p: Path):   # DOCGERAL: ordem natural ("Conta 2" antes de "Conta 10")
    return [int(x) if x.isdigit() else x.lower() for x in re.split(r"(\d+)", Path(p).name)]


def limpar_apelido(apelido: str) -> str:   # DOCGERAL
    """Apelido que vira nome de pasta. ValueError com a mensagem pronta para a tela."""
    a = " ".join(str(apelido or "").split())
    if not a: raise ValueError("Dê um apelido para a conta (ex.: Conta 1).")
    if "@" in a: raise ValueError("Use um apelido, não o e-mail (ex.: Conta 1). O e-mail vai no campo próprio.")
    if len(a) > 40: raise ValueError("Apelido longo demais (máximo 40 letras).")
    if not re.fullmatch(r"[\w .\-()]+", a) or a[0] in "._-" or a.endswith("."):
        raise ValueError("Use só letras, números, espaço, ponto, hífen e parênteses (sem começar com ponto ou traço).")
    if a.split(".")[0].upper() in _RESERVADOS: raise ValueError("Esse nome é reservado pelo Windows. Escolha outro.")
    return a


def info(root: Path) -> dict:   # DOCGERAL
    try:
        d = json.loads((Path(root) / "conta.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def achar(apelido: str) -> Path | None:   # DOCGERAL: sem diferenciar maiúsculas
    alvo = " ".join(str(apelido or "").split()).lower()
    for r in listar("flow_img"):
        if r.name.lower() == alvo: return r
    return None


def _porta_ouvindo(pt: int) -> bool:   # DOCGERAL: só na hora de escolher a porta de uma conta nova
    import socket
    try:
        with socket.create_connection(("127.0.0.1", int(pt)), timeout=0.3): return True
    except OSError:
        return False


def criar(apelido: str, email: str = "") -> Path:   # DOCGERAL
    """Pasta + conta.json (apelido, e-mail opcional, porta, número; NUNCA senha) + RELOGAR.flag (falta o login)."""
    a = limpar_apelido(apelido)
    em = str(email or "").strip()
    if em and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", em): raise ValueError("E-mail inválido (pode deixar em branco).")
    if achar(a) is not None: raise ValueError(f"Já existe uma conta com o apelido '{a}'.")
    RAIZ.mkdir(parents=True, exist_ok=True)
    root = RAIZ / a
    if root.exists(): raise ValueError(f"Já existe uma pasta '{a}' em dados/flow_contas. Escolha outro apelido.")
    usadas = {int(info(r).get("porta") or 0) for r in listar("flow_img")}
    ns = {int(info(r).get("n") or 0) for r in listar("flow_img")}
    pt = next(p for p in range(PORTA_BASE + 1, PORTA_BASE + 400) if p not in usadas and not _porta_ouvindo(p))
    n = next(k for k in range(1, 1000) if k not in ns)
    root.mkdir(parents=True)
    (root / "conta.json").write_text(json.dumps({"apelido": a, "email": em, "porta": pt, "n": n,
                                                 "criada": time.strftime("%Y-%m-%d %H:%M")}, ensure_ascii=False, indent=1), encoding="utf-8")
    marcar_relogar(root, "entrar")
    return root


def remover(root: Path) -> None:   # DOCGERAL: fecha o Chrome DESTA conta (pela porta) e apaga a pasta (perfil + login salvo)
    root = Path(root)
    if em_uso_por_outro(root): raise ValueError("Esta conta está gerando imagens agora. Espere terminar.")
    pt = porta("flow_img", root)
    if chrome_aberto(pt): fechar_chrome(pt)
    for _ in range(20):
        shutil.rmtree(root, ignore_errors=True)
        if not root.exists(): return
        time.sleep(0.5)
    raise ValueError("Não consegui apagar a pasta da conta (o Chrome dela ainda está fechando?). Tente de novo em alguns segundos.")


def marcar_relogar(root: Path, motivo: str = "login") -> None:   # DOCGERAL: "data hora motivo" (login | verificar | entrar)
    try: (Path(root) / "RELOGAR.flag").write_text(f"{time.strftime('%Y-%m-%d %H:%M')} {motivo}", encoding="utf-8")
    except Exception: pass


def relogar_motivo(root: Path) -> str:   # DOCGERAL: '' = sem RELOGAR.flag
    f = Path(root) / "RELOGAR.flag"
    if not f.is_file(): return ""
    try: txt = f.read_text(encoding="utf-8", errors="replace").split()
    except Exception: txt = []
    return txt[-1] if txt and txt[-1] in ("login", "verificar", "entrar") else "login"


def hoje(root: Path) -> int:   # DOCGERAL: imagens geradas hoje nesta conta
    try:
        d = json.loads((Path(root) / "HOJE.json").read_text(encoding="utf-8"))
        return int(d.get("n") or 0) if d.get("data") == time.strftime("%Y-%m-%d") else 0
    except Exception:
        return 0


def contar_hoje(root: Path, n: int) -> None:   # DOCGERAL: nunca levanta (o lote não pode cair por causa do contador)
    try:
        if int(n) <= 0: return
        f = Path(root) / "HOJE.json"; tmp = f.with_name(f"HOJE.json.{os.getpid()}.tmp")
        tmp.write_text(json.dumps({"data": time.strftime("%Y-%m-%d"), "n": hoje(root) + int(n)}), encoding="utf-8")
        os.replace(str(tmp), str(f))
    except Exception:
        pass


# ----------------------------------------------------------------------------- pastas (RC, só flow_img)
def raiz(tipo: str = "flow_img") -> Path:
    return RAIZ   # DOCGERAL: um só tipo (flow_img); RC escolhia entre os pools do CineForge e a cópia


def listar(tipo: str = "flow_img") -> list:
    r = raiz(tipo)   # DOCGERAL: qualquer apelido com conta.json, em ordem natural (RC: pastas numéricas NN)
    return sorted([p for p in r.glob("*") if p.is_dir() and (p / "conta.json").is_file() and "BLOQUEAD" not in p.name.upper()], key=_ordem) if r.exists() else []


def perfil(root: Path) -> Path: return Path(root) / "chrome"   # DOCGERAL (RC: config/chrome_profile)


def numero(root: Path) -> int:
    try: return int(info(root).get("n") or 0)   # DOCGERAL: número gravado no conta.json (RC: o nome da pasta)
    except (TypeError, ValueError): return 0


def porta(tipo: str, root: Path) -> int:
    """A porta CDP gravada no conta.json (DOCGERAL; RC: 9550+NN)."""
    try: return int(info(root).get("porta") or 0) or BASES[tipo] + numero(root)
    except (TypeError, ValueError): return BASES[tipo] + numero(root)


# ----------------------------------------------------------------------------- login / limite / uso
def arq_cookies(root: Path) -> Path:   # Mac: Default/Cookies; Windows: Default/Network/Cookies
    ck = perfil(root) / "Default" / "Network" / "Cookies"
    return ck if os.name == "nt" or ck.exists() else perfil(root) / "Default" / "Cookies"


def tem_login(root: Path, tipo: str = "flow_img") -> bool:
    ck = arq_cookies(root)
    return ck.exists() and ck.stat().st_size >= 4096   # (o ramo do GPT, com o cookie de sessão, não vem)


def limite_ate(root: Path) -> float:
    try: return float((Path(root) / "LIMITE.flag").read_text(encoding="utf-8").split()[0])
    except Exception: return 0.0


def limite_motivo(root: Path) -> str:   # DOCGERAL: 'cota' | 'incomum' | '' (a tela mostra)
    try: partes = (Path(root) / "LIMITE.flag").read_text(encoding="utf-8").split()
    except Exception: return ""
    return partes[1] if len(partes) > 1 else ""


def em_limite(root: Path) -> bool: return time.time() < limite_ate(root)


def marcar_limite(root: Path, horas: float = 3.0, motivo: str = "") -> None:
    (Path(root) / "LIMITE.flag").write_text(f"{time.time() + horas * 3600:.0f} {motivo}".strip(), encoding="utf-8")


def _pid_vivo(pid: int) -> bool:
    try:
        pid = int(pid)
        if pid <= 0: return False
        if os.name == "nt":
            import ctypes
            k = ctypes.WinDLL("kernel32", use_last_error=True); h = k.OpenProcess(0x1000, False, pid)
            if h:
                cod = ctypes.c_ulong(); ok = k.GetExitCodeProcess(h, ctypes.byref(cod)); k.CloseHandle(h)
                return cod.value == 259 if ok else True
            return ctypes.get_last_error() == 5
        os.kill(pid, 0); return True
    except ProcessLookupError:   # Mac 14/nov: the process does not exist = dead (it fell into "except" -> True, so a dead
        return False             # director's locks were never freed: the "carro" render waited forever, the Flow saw no account)
    except PermissionError:      # it exists but belongs to someone else = alive
        return True
    except Exception:
        return True


def em_uso_por_outro(root: Path) -> bool:
    try:
        pid, ts = (Path(root) / "EM_USO.lock").read_text(encoding="utf-8").split()[:2]
        if int(pid) == os.getpid(): return False
        return _pid_vivo(int(pid))   # dono VIVO = em uso, por mais longo que seja o lote (o ts fica só como informação)
    except Exception:
        return False


def travar_uso(root: Path) -> bool:
    if em_uso_por_outro(root): return False
    (Path(root) / "EM_USO.lock").write_text(f"{os.getpid()} {time.time():.0f}", encoding="utf-8"); return True


def soltar_uso(root: Path) -> None:
    try:
        p = Path(root) / "EM_USO.lock"
        if p.exists() and p.read_text(encoding="utf-8").split()[0] == str(os.getpid()): p.unlink()
    except Exception: pass


# ----------------------------------------------------------------------------- Chrome
def chrome_aberto(porta_: int) -> bool:
    try: urllib.request.urlopen(f"http://127.0.0.1:{porta_}/json/version", timeout=3).read(); return True
    except Exception: return False


def _limpar_locks_perfil(prof: Path) -> None:
    for nome in ("SingletonLock", "SingletonCookie", "SingletonSocket"):
        try: (prof / nome).unlink()
        except FileNotFoundError: pass
        except Exception: pass


def _saida_limpa(prof: Path) -> None:
    """Sem a bolha 'Restaurar páginas?' (Chrome fechado pelo kill)."""
    try:
        p = prof / "Default" / "Preferences"; d = json.loads(p.read_text(encoding="utf-8"))
        d.setdefault("profile", {})["exit_type"] = "Normal"; d["profile"]["exited_cleanly"] = True
        p.write_text(json.dumps(d), encoding="utf-8")
    except Exception: pass


def argv_chrome(exe: str, prof: Path, pt: int, n: int, url: str) -> list:   # DOCGERAL: separado para o teste conferir as opções
    return [exe, f"--user-data-dir={prof}", "--profile-directory=Default", f"--remote-debugging-port={pt}",   # DOCGERAL: sem --remote-allow-origins=*
            "--start-maximized", f"--window-position={40 * (n % 6)},{30 * (n % 4)}", "--window-size=1280,900",
            "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding", "--disable-background-timer-throttling",
            "--disable-session-crashed-bubble", "--hide-crash-restore-bubble", "--no-first-run", "--no-default-browser-check", "--no-service-autorun",
            url]


def argv_login(exe: str, prof: Path, url: str) -> list:   # DOCGERAL
    """Janela do ALUNO (login / olhar o Flow): SEM a porta do DevTools e sem nenhuma opção de automação. Medido 27/set: com a
    porta aberta o Google respondeu "Algo deu errado. Tente novamente" no login (o RC loga COM a porta; o pacote do dia 25 já
    abria sem). O motor reabre com a porta depois que a janela fecha."""
    return [exe, f"--user-data-dir={prof}", "--profile-directory=Default", "--no-first-run", "--no-default-browser-check",
            "--start-maximized", url]


def perfil_aberto(root: Path) -> bool:   # DOCGERAL
    """Algum Chrome está usando este perfil (com ou sem porta)? No Windows o Chrome segura <perfil>/lockfile enquanto roda
    (medido 27/set: abrir para escrita dá PermissionError; depois de um kill o arquivo fica preso de 5 a 10 s e some sozinho).
    Arquivo solto (sobra de queda do PC) ou ausente = livre. Não apaga nada. Rápido: a tela pode perguntar a toda hora.
    Mac: não há 'lockfile'; o Chrome cria o link <perfil>/SingletonLock -> "<máquina>-<pid>" e o apaga ao sair. Link de um pid
    morto, ou de um pid que hoje é outro programa, = livre."""
    if os.name != "nt":
        try:
            pid = int(os.readlink(perfil(root) / "SingletonLock").rsplit("-", 1)[1])
            r = subprocess.run(["ps", "-o", "stat=,command=", "-p", str(pid)], capture_output=True, text=True, timeout=5)
        except (OSError, ValueError, IndexError, subprocess.SubprocessError):
            return False
        return "Chrome" in r.stdout and not r.stdout.lstrip().startswith("Z")
    try:
        fd = os.open(str(perfil(root) / "lockfile"), os.O_RDWR)
    except FileNotFoundError:
        return False
    except OSError:
        return True
    os.close(fd)
    return False


def _esperar_perfil_livre(root: Path, espera: float) -> bool:   # DOCGERAL
    fim = time.time() + espera
    while perfil_aberto(root):
        if time.time() >= fim: return False
        time.sleep(0.5)
    return True


def abrir_janela_humana(root: Path, url: str | None = None, callback=None):   # DOCGERAL
    """Abre a janela VISÍVEL do aluno nesta conta (padrão: a escolha de conta do Google, que volta para o Flow), SEM a porta.
    Se a janela de automação desta conta (com porta) estiver aberta, ela sai antes (senão o login cairia nela). Não espera o
    Chrome subir. Devolve o Popen (quem chama vigia quando a janela fecha) ou None."""
    exe = chrome_exe(); prof = perfil(root); pt = porta("flow_img", root)
    if not exe:
        _log(callback, "   [contas] chrome.exe não encontrado"); return None
    if chrome_aberto(pt):
        fechar_chrome(pt); _esperar_perfil_livre(root, 20.0)
    prof.mkdir(parents=True, exist_ok=True); _saida_limpa(prof)
    try:
        return subprocess.Popen(argv_login(exe, prof, url or LOGIN_URLS["flow_img"]), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        _log(callback, f"   [contas] falha ao abrir Chrome: {str(e)[:80]}"); return None


def abrir_chrome(root: Path, tipo: str = "flow_img", callback=None, espera: float = 25.0, url: str | None = None, criar: bool = False) -> bool:
    exe = chrome_exe(); prof = perfil(root); pt = porta(tipo, root)
    if exe and criar: prof.mkdir(parents=True, exist_ok=True)                      # DOCGERAL: cria o perfil se preciso
    if not exe or not (criar or (prof / "Default").is_dir()):                      # DOCGERAL: + criar
        _log(callback, f"   [contas] chrome.exe ou perfil ausente ({tipo}/{Path(root).name})"); return False
    if chrome_aberto(pt): return True
    if not _esperar_perfil_livre(root, espera):                                    # DOCGERAL: janela do aluno (sem porta) aberta
        _log(callback, f"   [contas] a janela do Chrome da conta {Path(root).name} está aberta sem a porta do motor (login?) — feche-a"); return False
    _limpar_locks_perfil(prof); _saida_limpa(prof); n = numero(root)
    try:
        subprocess.Popen(argv_chrome(exe, prof, pt, n, url or URLS[tipo]),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)      # DOCGERAL: "DevTools listening…" fora do log
    except Exception as e:
        _log(callback, f"   [contas] falha ao abrir Chrome: {str(e)[:80]}"); return False
    fim = time.time() + espera
    while time.time() < fim:
        if chrome_aberto(pt): _log(callback, f"   [contas] Chrome da conta {tipo}/{Path(root).name} no ar (CDP {pt})"); return True
        time.sleep(1.0)
    _log(callback, f"   [contas] Chrome da conta {tipo}/{Path(root).name} não respondeu na porta {pt}"); return False


def fechar_chrome(porta_: int) -> None:
    """Só o Chrome desta porta (regex exato: 9961 não pega 99610) E com o perfil dentro da pasta das contas (RAIZ).
    DOCGERAL 27/set (medido): um teste com conta de mentira na porta 9961 fechou o Chrome REAL da conta que gerava as
    imagens de um vídeo; e outro programa no mesmo PC (ROTEIRO CLAUDE) pode usar a mesma porta. Perfil fora de RAIZ = nunca."""
    if os.name != "nt":
        return _fechar_chrome_mac(porta_)
    raiz = str(RAIZ).lower().replace("'", "''")
    try:
        subprocess.run(["powershell", "-NoProfile", "-Command",
                        "Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" | "
                        f"Where-Object {{ $_.CommandLine -match 'remote-debugging-port={int(porta_)}(\\s|$)' -and "
                        f"$_.CommandLine.ToLower().Contains('{raiz}') }} | "
                        "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"],
                       capture_output=True, timeout=40, creationflags=NOWIN)     # DOCGERAL: sem janela
        time.sleep(1.5)
    except Exception: pass


def _fechar_chrome_mac(porta_: int) -> None:
    """A mesma regra do fechar_chrome, pelo `ps`: SIGTERM (o Chrome grava os cookies e sai) e, se não sair em 8 s, SIGKILL."""
    import signal
    rx, raiz = re.compile(rf"--remote-debugging-port={int(porta_)}(\s|$)"), str(RAIZ).lower()

    def achados():
        out = subprocess.run(["ps", "-axww", "-o", "pid=,command="], capture_output=True, text=True, timeout=20).stdout
        return [int(pid) for pid, cmd in (x.strip().split(None, 1) for x in out.splitlines() if len(x.split()) > 1)
                if rx.search(cmd) and raiz in cmd.lower()]
    try:
        for sinal in (signal.SIGTERM, signal.SIGKILL):
            pids = achados()
            for pid in pids:
                try: os.kill(pid, sinal)
                except OSError: pass
            fim = time.time() + 8
            while pids and time.time() < fim and achados():
                time.sleep(0.5)
        time.sleep(1.5)
    except Exception: pass


def abrir_login(root: Path, tipo: str = "flow_img", callback=None) -> bool:
    """Janela VISÍVEL na página de login (Flow: escolha de conta do Google com volta para o app). Os cookies ficam no perfil.
    DOCGERAL: SEM a porta do DevTools (ver argv_login); o RC abria com a porta. Quem apaga o RELOGAR.flag é o vigia do
    flow_esp (confere quando a janela fecha) ou o motor no 1º projeto aberto."""
    return abrir_janela_humana(root, LOGIN_URLS[tipo], callback) is not None   # DOCGERAL


def logado_na_tela(root: Path, tipo: str = "flow_img"):
    """Pela URL das abas (sem mexer na página): True = o app abriu logado; False = login/vitrine na tela; None = não dá para saber."""
    pt = porta(tipo, root)
    if not chrome_aberto(pt): return None
    try: abas = [a for a in json.load(urllib.request.urlopen(f"http://127.0.0.1:{pt}/json/list", timeout=4)) if a.get("type") == "page"]
    except Exception: return None
    from urllib.parse import urlparse
    urls = [urlparse(a.get("url", "")) for a in abas]
    if any(u.hostname == "flow.google.com" and not u.path.startswith("/about") for u in urls): return True
    if any(u.hostname and ("accounts.google" in u.hostname or (u.hostname == "flow.google.com" and u.path.startswith("/about"))) for u in urls): return False
    return None


def vigiar_login(tipo: str = "flow_img") -> list:
    """Contas com RELOGAR.flag cujo Chrome já mostra o app logado → apaga a flag. Devolve os nomes liberados."""
    liberadas = []
    for r in listar(tipo):
        f = r / "RELOGAR.flag"
        if f.exists() and logado_na_tela(r, tipo):
            try: f.unlink(); liberadas.append(r.name)
            except Exception: pass
    return liberadas


# ----------------------------------------------------------------------------- visão geral / escolha
def status(tipo: str = "flow_img") -> list:
    out = []
    for r in listar(tipo):
        pt = porta(tipo, r); lim = limite_ate(r)
        relogar = (r / "RELOGAR.flag").exists()
        out.append({"tipo": tipo, "nome": r.name, "root": str(r), "porta": pt, "login": tem_login(r, tipo) and not relogar, "relogar": relogar, "aberto": chrome_aberto(pt),
                    "em_uso_outro": em_uso_por_outro(r), "limite_ate": time.strftime("%d/%m %H:%M", time.localtime(lim)) if lim > time.time() else "",
                    "livre": tem_login(r, tipo) and not relogar and not em_limite(r) and not em_uso_por_outro(r)})
    return out


def escolher(tipo: str = "flow_img", excluir=()) -> Path | None:
    """Primeira conta logada, fora de limite e livre (na ordem das contas)."""
    cands = [r for r in listar(tipo) if r.name not in set(excluir) and tem_login(r, tipo) and not (r / "RELOGAR.flag").exists() and not em_limite(r) and not em_uso_por_outro(r)]
    return cands[0] if cands else None


def proxima_liberacao(tipo: str = "flow_img") -> str:
    ts = [limite_ate(r) for r in listar(tipo) if limite_ate(r) > time.time()]
    return time.strftime("%H:%M", time.localtime(min(ts))) if ts else ""

