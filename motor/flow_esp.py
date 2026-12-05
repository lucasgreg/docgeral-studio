# -*- coding: utf-8 -*-
"""flow_esp.py - contas e imagens do Google Flow para o estúdio, com a MESMA lógica do CineForge (pacote flow_rc/).

    contas() -> [{"apelido", "email", "estado", "detalhe", "hoje"}]   estado: pronta | entrar | limite | verificar | incomum | erro
    adicionar(apelido, email="") -> {"ok": True, ...} | {"erro": "..."}   (cria o perfil; guarda apelido/e-mail; NUNCA senha)
    remover(apelido) -> {"ok"} | {"erro"}
    entrar(apelido)  -> abre o Chrome VISÍVEL da conta na escolha de conta do Google, para o login manual, SEM a porta do
                        DevTools (com ela o Google recusou o login); volta na hora. Quando o aluno fecha a janela,
                        um vigia reabre a conta com a porta por alguns segundos, confere o login e fecha
    abrir(apelido)   -> abre o Flow na conta (janela do aluno, também sem a porta); volta na hora
    testar(apelido)  -> a linha da conta, conferida agora (abre o Chrome da conta por alguns segundos se ele estiver fechado;
                        com a janela do aluno aberta, só avisa para fechá-la)
    gen_many(jobs, workers=None, log=print, **_) -> {key: segundos | None}   jobs = [(key, prompt, png_saida)]
                        mesmo contrato do codex_img.gen_many: png que já existe é pulado (0.0); 16:9, 1920x1080

Regras (as do CineForge): uma conta por vez e uma geração de imagem por PC; a conta que bate 'atividade incomum' (depois de limpar
os dados do site uma vez), o limite do dia ou pede login/2FA sai do rodízio e a PRÓXIMA conta livre assume na hora — a geração
de imagem nunca pausa por inteiro. Só imagem (Nano Banana 2 → Lite), nunca vídeo, nunca o modelo Pro.
contas(), adicionar/remover, entrar e abrir respondem na hora; testar e gen_many abrem o Chrome e demoram.
"""
import json
import re
import threading
import time
from pathlib import Path

from flow_rc import contas as CT
from flow_rc import gerador_flow as GF

MIN_BYTES = 5000                    # igual ao codex_img: png menor que isto não conta como pronto
VIGIA_PASSO_S = 2.0                 # o vigia olha a cada 2 s se a janela do aluno fechou…
VIGIA_MAX_S = 60 * 60               # …por até 1 h
TESTE_ESPERA_S = 45.0               # testar(): tempo para o Flow dizer se está logado
_GERANDO = threading.Lock()         # uma geração por PROCESSO (a trava da máquina deixa o mesmo processo reentrar)
_VIGIAS = {}
_VIGIAS_LOCK = threading.Lock()


def _nada(_msg):
    return None


def _hhmm(ts):
    lt, hj = time.localtime(ts), time.localtime()
    return time.strftime("%H:%M" if (lt.tm_year, lt.tm_yday) == (hj.tm_year, hj.tm_yday) else "%d/%m %H:%M", lt)


def _pronto(p):
    p = Path(p)
    try:
        return p.is_file() and p.stat().st_size > MIN_BYTES
    except OSError:
        return False


# ── estado das contas ─────────────────────────────────────────────────────────────────────────────────────────────
def _portas_ouvindo():
    """Portas escutando neste PC (uma consulta só). None = sem psutil: aí pergunta porta a porta (0,3 s cada)."""
    try:
        import psutil
        return {c.laddr.port for c in psutil.net_connections(kind="tcp4") if c.status == "LISTEN" and c.laddr}
    except Exception:
        return None


def _janela_aberta(pt, ouvindo):
    # no Windows, perguntar numa porta fechada leva ~2 s: só pergunta ao Chrome quando a porta está escutando
    escutando = (pt in ouvindo) if ouvindo is not None else CT._porta_ouvindo(pt)
    return bool(escutando) and CT.chrome_aberto(pt)


def _estado(r, ouvindo=None, paredes=None):
    """(estado, detalhe) de uma conta, só com o que está no disco (e, se a janela dela estiver aberta, o endereço das abas)."""
    agora = time.time()
    d = CT.info(r)
    if not d.get("porta"):
        return "erro", "o arquivo da conta (conta.json) está ilegível: remova a conta e adicione de novo"
    if not CT.chrome_exe():
        return "erro", "Google Chrome não encontrado neste PC: instale o Chrome"
    pt = CT.porta("flow_img", r)
    aberta = _janela_aberta(pt, ouvindo)
    humana = (not aberta) and CT.perfil_aberto(r)            # janela do aluno (sem a porta): login ou olhando o Flow
    lim, lmot, rel = CT.limite_ate(r), CT.limite_motivo(r), CT.relogar_motivo(r)
    if lim > agora and lmot == "incomum":
        return "incomum", (f"o Flow mostrou 'atividade incomum': esta conta descansa até {_hhmm(lim)} "
                           "(as outras contas seguem gerando)")
    if rel == "verificar":
        return "verificar", ("o Google pediu verificação de identidade (2FA): clique em Entrar, resolva na janela "
                             "e depois em Testar")
    if rel or not CT.tem_login(r):
        if humana or aberta:
            return "entrar", ("janela de login aberta: entre na conta Google, espere o Flow aparecer e FECHE a janela "
                              "(no Mac: Cmd+Q nessa janela; o estúdio confere sozinho)")
        if rel == "login":
            return "entrar", "a sessão do Google saiu: clique em Entrar e faça o login de novo"
        return "entrar", "falta fazer o login: clique em Entrar"
    if lim > agora:
        return "limite", f"limite do dia do Flow nesta conta: volta às {_hhmm(lim)}"
    extra = []
    try:
        dsc = GF.descanso_ate(r.name, paredes)
    except Exception:
        dsc = 0.0
    if dsc > agora:
        extra.append(f"teve 'atividade incomum': fica no fim da fila até {_hhmm(dsc)}")
    if CT.em_uso_por_outro(r):
        extra.append("gerando imagens agora")
    elif humana:
        extra.append("janela do Chrome aberta (feche para o estúdio poder gerar nesta conta)")
    elif aberta:
        extra.append("janela do Chrome aberta")
    return "pronta", "logada" + ("".join(" · " + x for x in extra))


def _linha(r, ouvindo=None, paredes=None):
    d = CT.info(r)
    try:
        est, det = _estado(r, ouvindo, paredes)
    except Exception as e:                                           # noqa: BLE001 - a lista nunca cai por uma conta
        est, det = "erro", f"{type(e).__name__}: {str(e)[:80]}"
    return {"apelido": r.name, "email": str(d.get("email") or ""), "estado": est, "detalhe": det, "hoje": CT.hoje(r)}


def contas():
    """Todas as contas, na ordem do rodízio. Não abre navegador nenhum."""
    ouvindo = _portas_ouvindo()
    try:
        paredes = GF._ler_paredes()
    except Exception:
        paredes = {"paredes": []}
    return [_linha(r, ouvindo, paredes) for r in CT.listar("flow_img")]


def _conta(apelido):
    r = CT.achar(apelido)
    return r, (None if r is not None else {"erro": f"não existe conta com o apelido '{apelido}'"})


# ── cadastro ──────────────────────────────────────────────────────────────────────────────────────────────────────
def adicionar(apelido, email=""):
    try:
        r = CT.criar(apelido, email)
    except ValueError as e:
        return {"erro": str(e)}
    except OSError as e:
        return {"erro": f"não consegui criar a pasta da conta ({e.strerror or e})"}
    return {"ok": True, "apelido": r.name,
            "detalhe": "conta criada: clique em Entrar e faça o login na janela do Chrome que vai abrir"}


def remover(apelido):
    r, erro = _conta(apelido)
    if erro:
        return erro
    try:
        CT.remover(r)
    except ValueError as e:
        return {"erro": str(e)}
    with _VIGIAS_LOCK:
        _VIGIAS.pop(r.name, None)
    return {"ok": True}


# ── janelas ───────────────────────────────────────────────────────────────────────────────────────────────────────
def _janela_humana_aberta(r):
    """A janela do ALUNO (sem a porta do motor) está aberta nesta conta?"""
    return CT.perfil_aberto(r) and not CT.chrome_aberto(CT.porta("flow_img", r))


def _vigia(r, proc, duracao, passo, sempre=True):
    """Espera a janela do aluno fechar (o processo e o perfil livres) e então confere o login com a porta, uma vez:
    logada = apaga o RELOGAR.flag; senão marca 'login' ou 'verificar'. É o vigia de login do CineForge, mas sem nunca
    encostar na janela em que o aluno digita a senha."""
    fim, subiu = time.time() + duracao, time.time() + 60
    try:
        while not CT.perfil_aberto(r):                    # 1) a janela ainda está subindo (o Chrome prende o 'lockfile')
            if time.time() > subiu or not r.exists():
                return
            time.sleep(passo)
        while CT.perfil_aberto(r):                        # 2) espera o aluno fechar e o Chrome largar o perfil (o processo
            if time.time() > fim or not r.exists():       #    em si pode levar mais uns segundos para sair: não importa)
                return
            time.sleep(passo)
        time.sleep(1.0)                                   # o Chrome termina de gravar os cookies
        precisa = sempre or CT.relogar_motivo(r) or not CT.tem_login(r)   # 'abrir' numa conta pronta: não reabre à toa
        if precisa and r.exists() and not CT.em_uso_por_outro(r):
            _conferir(r)
    except Exception:                                     # noqa: BLE001 - o vigia nunca derruba o estúdio
        pass
    finally:
        with _VIGIAS_LOCK:
            if _VIGIAS.get(r.name) is threading.current_thread():
                _VIGIAS.pop(r.name, None)


def _vigiar(r, proc, sempre=True):
    with _VIGIAS_LOCK:
        th = _VIGIAS.get(r.name)
        if th is not None and th.is_alive():
            return
        th = threading.Thread(target=_vigia, args=(r, proc, VIGIA_MAX_S, VIGIA_PASSO_S, sempre), daemon=True,
                              name=f"vigia-login-{r.name}")
        _VIGIAS[r.name] = th
    th.start()


RETOMA_FOLGA_S = 20.0               # o motor e o _conferir fecham o Chrome logo depois de gravar o RELOGAR.flag (os cookies
                                    # mudam uns segundos depois): só um login feito pelo aluno deixa os cookies bem mais novos


def retomar_vigias():
    """O vigia mora no processo do estúdio. Se o estúdio reiniciou no meio de um login (27/set: o estúdio reiniciou às
    13:20:40 com a janela de login aberta; a conta ficou 'falta fazer o login' com o aluno já logado), ele volta aqui:
    janela do aluno ainda aberta = vigia de novo; janela já fechada sem ninguém olhando (cookies gravados depois do
    RELOGAR.flag) = confere uma vez. 2FA ('verificar') continua com o aluno. Devolve os apelidos retomados."""
    retomados = []
    for r in CT.listar("flow_img"):
        try:
            mot = CT.relogar_motivo(r)
            if not mot or mot == "verificar" or CT.em_uso_por_outro(r):
                continue
            if _janela_humana_aberta(r):
                _vigiar(r, None, True)
                retomados.append(r.name)
                continue
            ck = CT.arq_cookies(r)
            if (CT.tem_login(r) and not CT.perfil_aberto(r)
                    and ck.stat().st_mtime > (r / "RELOGAR.flag").stat().st_mtime + RETOMA_FOLGA_S):
                threading.Thread(target=_conferir, args=(r,), daemon=True, name=f"confere-login-{r.name}").start()
                retomados.append(r.name)
        except Exception:                                 # noqa: BLE001 - uma conta nunca impede as outras
            continue
    return retomados


def _janela(apelido, url, sempre):
    r, erro = _conta(apelido)
    if erro:
        return erro
    if CT.em_uso_por_outro(r):
        return {"erro": "esta conta está gerando imagens agora: espere terminar"}
    if not CT.chrome_exe():
        return {"erro": "Google Chrome não encontrado neste PC: instale o Chrome"}
    proc = CT.abrir_janela_humana(r, url, callback=_nada)
    if proc is None:
        return {"erro": "o Chrome da conta não abriu: tente de novo"}
    _vigiar(r, proc, sempre)
    return {"ok": True}


def entrar(apelido):
    """Janela VISÍVEL do Chrome desta conta na escolha de conta do Google (volta para o Flow), SEM a porta do DevTools. O login
    é feito à mão pelo aluno; o estúdio nunca vê a senha. Os cookies ficam no perfil (dados/flow_contas/<apelido>/chrome).
    Volta na hora; quando a janela fechar, o vigia confere o login sozinho."""
    res = _janela(apelido, CT.LOGIN_URLS["flow_img"], True)
    if res.get("ok"):
        res["detalhe"] = ("janela do Chrome aberta: entre na sua conta Google nela, espere o Flow aparecer e FECHE a janela "
                          "(no Mac: Cmd+Q nessa janela). O estúdio confere o login sozinho quando ela fechar.")
    return res


def abrir(apelido):
    """Abre o Flow nesta conta numa janela do aluno (sem a porta do motor). Volta na hora."""
    res = _janela(apelido, CT.URLS["flow_img"], False)
    if res.get("ok"):
        res["detalhe"] = "Flow aberto. Feche a janela quando terminar (no Mac: Cmd+Q nessa janela): com ela aberta, o estúdio não gera nesta conta."
    return res


_JS_SESSAO = r"""(()=>{const h=location.hostname, p=location.pathname;
 if(h.includes('accounts.google')) return 'login';
 if(!h.includes('flow.google.com')) return 'fora';
 if(p.includes('/project/')) return 'logada';
 const b=document.querySelector('button.new-project-button')||[...document.querySelectorAll('button')].find(x=>/novo projeto|new project|nuevo proyecto|nouveau projet|neues projekt|nuovo progetto/i.test(x.innerText||''));
 if(b) return 'logada';
 const cta=[...document.querySelectorAll('button,a')].find(x=>/crie com o google flow|create with google flow|crear con google flow|cr[ée]er avec google flow|mit google flow erstellen|crea con google flow/i.test((x.innerText||'')+(x.getAttribute('aria-label')||'')));
 if(cta||p.startsWith('/about')) return 'vitrine';
 return 'carregando';})()"""


def _abas(pt):
    from urllib.parse import urlparse
    return [(a, urlparse(str(a.get("url") or ""))) for a in GF._alvos(pt) if a.get("type") == "page"]


def _clicar_cta(cdp):
    """A vitrine /about: o botão 'Crie com o Google Flow' leva ao app (logada) ou ao login — o mesmo passo do motor."""
    pos = json.loads(cdp.eval(GF._JS_CTA, 10) or "null")
    if not pos:
        return False
    for tipo, extra in (("mouseMoved", {}), ("mousePressed", {"button": "left", "clickCount": 1}),
                        ("mouseReleased", {"button": "left", "clickCount": 1})):
        cdp.call("Input.dispatchMouseEvent", dict({"type": tipo, "x": int(pos["x"]), "y": int(pos["y"])}, **extra), 10)
        time.sleep(0.12)
    return True


def _sessao(pt, espera=TESTE_ESPERA_S, clicar=True):
    """'logada' | 'login' | 'verificar' | '?' pela aba do Flow desta porta. Página do Google (login/2FA) é lida só pelo
    ENDEREÇO: o estúdio nunca se conecta a ela. Não cria projeto e não gera nada."""
    fim, cdp, clicou, visto = time.time() + espera, None, False, ""
    try:
        while time.time() < fim:
            abas = _abas(pt)
            if any((u.hostname or "").startswith("accounts.google.") for _, u in abas):
                return "verificar" if GF._url_de_verificacao(pt) else "login"
            flow = [a for a, u in abas if u.hostname == "flow.google.com"]
            if not flow:
                if cdp is not None:
                    cdp.close()
                    cdp = None
                time.sleep(1.0)
                continue
            if cdp is None:
                try:
                    cdp = GF._Cdp(flow[0]["webSocketDebuggerUrl"])
                except Exception:
                    time.sleep(1.0)
                    continue
            try:
                visto = str(cdp.eval(_JS_SESSAO, 10) or "")
            except Exception:
                visto = ""
                cdp.close()
                cdp = None
            if visto == "logada":
                return "logada"
            if visto == "login":
                time.sleep(0.5)
                continue                                  # a aba foi para o Google: decide pelo endereço acima
            if visto == "vitrine" and clicar and not clicou:
                clicou = True
                try:
                    if _clicar_cta(cdp):
                        time.sleep(8.0)
                        continue
                except Exception:
                    pass
            time.sleep(1.0)
        return "login" if visto == "vitrine" else "?"
    finally:
        if cdp is not None:
            cdp.close()


def _conferir(r):
    """Abre a conta com a porta do motor (se estiver fechada), olha o Flow, fecha só o Chrome que abriu. Grava o resultado
    (RELOGAR.flag) e devolve a falha ('' = conferiu)."""
    pt = CT.porta("flow_img", r)
    ja_aberta = CT.chrome_aberto(pt)
    if not CT.travar_uso(r):
        return "esta conta está em uso agora"
    try:
        if not ja_aberta and not CT.abrir_chrome(r, "flow_img", callback=_nada, url=CT.URLS["flow_img"]):
            return "o Chrome da conta não abriu: tente de novo"
        if not ja_aberta:
            time.sleep(3.0)                               # a aba do Flow ainda carrega quando a porta responde
        s = _sessao(pt, clicar=not ja_aberta)
        if s == "logada":
            try:
                (r / "RELOGAR.flag").unlink()
            except FileNotFoundError:
                pass
            return ""
        if s in ("login", "verificar"):
            CT.marcar_relogar(r, s)
            return ""
        return "não consegui confirmar: a página do Flow não carregou como esperado. Tente de novo."
    finally:
        CT.soltar_uso(r)
        if not ja_aberta:
            CT.fechar_chrome(pt)


def testar(apelido):
    """Confere agora se a conta está logada no Flow. Durante o descanso de 'atividade incomum' não abre nada (é o que protege
    a conta); conta sem login salvo nem abre; com a janela do aluno aberta, só avisa para fechá-la (nunca se conecta à
    página de login). Se a conta estiver fechada, abre com a porta, olha e fecha (só a desta conta)."""
    r, erro = _conta(apelido)
    if erro:
        return erro
    if (CT.limite_ate(r) > time.time() and CT.limite_motivo(r) == "incomum") or CT.em_uso_por_outro(r) or not CT.chrome_exe():
        return _linha(r)
    if _janela_humana_aberta(r):
        linha = _linha(r)
        linha["detalhe"] = "a janela desta conta está aberta: termine o que estiver fazendo e FECHE a janela (no Mac: Cmd+Q nessa janela); o estúdio confere sozinho"
        return linha
    if not CT.chrome_aberto(CT.porta("flow_img", r)) and not CT.tem_login(r):
        if not CT.relogar_motivo(r):
            CT.marcar_relogar(r, "entrar")
        return _linha(r)
    falha = _conferir(r)
    linha = _linha(r)
    if falha:
        linha.update(estado="erro", detalhe=falha)
    return linha


# ── imagens ───────────────────────────────────────────────────────────────────────────────────────────────────────
_RISCO = re.compile(r"[\"'\\=&<>]")


def _prompt_flow(p):
    """Uma linha só e, no começo, nada que a resposta do Flow devolva escapado ( " ' \\ = & < > ): o motor reconhece a
    resposta de cada imagem pelos primeiros 120 caracteres do pedido, como no CineForge."""
    p = " ".join(str(p or "").split())
    cab, resto = p[:200], p[200:]
    cab = _RISCO.sub(lambda m: "" if m.group(0) in "\"'" else " ", cab)
    return " ".join((cab + resto).split())


def gen_many(jobs, workers=None, log=print, abortar=None, **_):
    """jobs = [(key, prompt, png_saida)] -> {key: segundos | None}. Uma conta por vez (workers não se aplica: uma geração do
    Flow por PC). Segundos = do começo da chamada até a imagem ficar pronta; 0.0 = já existia."""
    log = log or _nada
    t0 = time.time()
    took, pend = {}, []
    for key, prompt, out in jobs:
        out = Path(out)
        if _pronto(out):
            took[key] = 0.0
        else:
            pend.append((key, _prompt_flow(prompt), out))
    if not pend:
        return took
    if not CT.listar("flow_img"):
        log("  Flow: nenhuma conta cadastrada (Configurações › Contas do Flow)")
        took.update({k: None for k, _, _ in pend})
        return took
    with _GERANDO:
        falta = []
        for key, prompt, out in pend:
            if _pronto(out):                                  # outra chamada deste processo fez enquanto esta esperava
                took[key] = 0.0
            else:
                falta.append((key, prompt, out))
        if not falta:
            return took
        for _, _, out in falta:
            out.parent.mkdir(parents=True, exist_ok=True)
        log(f"  Flow: {len(falta)} imagem(ns) · contas: {', '.join(r.name for r in CT.listar('flow_img'))}")
        try:
            got = GF.gerar_lote({i: p for i, (_, p, _) in enumerate(falta)}, {i: str(o) for i, (_, _, o) in enumerate(falta)},
                                callback=log, abortar=abortar)
        except Exception as e:                                # noqa: BLE001 - o motor usa a próxima fila de imagem
            log(f"  Flow: erro inesperado ({type(e).__name__}: {str(e)[:120]})")
            got = {}
        for i, (key, _, out) in enumerate(falta):
            ok = i in got and _pronto(out)
            took[key] = round(max(0.1, out.stat().st_mtime - t0), 1) if ok else None
            log(f"  {key}: {'OK' if ok else 'FALHOU'} (Flow)")
    return took

