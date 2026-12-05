# -*- coding: utf-8 -*-
"""DOCGERAL_STUDIO — PORTE FIEL de `PROJETO ROTEIRO CLAUDE/modulos/acervo_midia/gerador_flow.py` (versão de 26/set/2026, a que o
CineForge usa em produção). Só o que o estúdio exige mudou, sempre em linha marcada `# DOCGERAL`:
  - contas: `flow_rc/contas.py` (dados/flow_contas/<apelido>/, portas 9961+) no lugar de modulos/acervo_midia/contas.py;
  - trava da máquina PRÓPRIA (%TEMP%/docgeral_flow/flow_img_MAQUINA.lock) e, só LENDO, a trava do CineForge (se ele existir neste
    PC): enquanto o CineForge gera imagem, o estúdio espera a vez — nunca escreve nem apaga a trava dele;
  - registro de paredes em dados/flow_contas/_flow_img_paredes.json;
  - sem psutil, "o dono da trava está vivo?" usa a checagem do Windows das contas (antes: supunha vivo até 45 min);
  - RELOGAR.flag diz se é login ou verificação (2FA); HOJE.json conta as imagens do dia de cada conta (a tela mostra);
  - o log "ficam para o GPT/stock" virou "ficam para o próximo motor da fila".
O resto (JS da página, clique real, a verdade pela rede, 1º degrau limpar-site na 'atividade incomum', descanso de 5 h/24 h, fila
de reincidente, cascata de modelos, modelo mudo, trava com pulso, 'nunca pausa por inteiro') é o texto do RC, linha por linha.

MOTOR DE IMAGEM DO FLOW (flow.google.com) POR CDP PURO — portado do PROJETO ROTEIRO CLAUDE (modulos/flow_cdp.py, 22/set/2026),
só o caminho de IMAGEM (Nano Banana). A lógica é a mesma que fechou lotes em produção lá:
  1. acha a aba do Flow no Chrome da conta (CDP /json/list) ou abre uma;
  2. na home, clica "Novo projeto" e espera a URL virar /project/<uuid>;
  3. configura o popover por ESTRUTURA/ÍCONE (não por rótulo — a UI segue o idioma da conta): modo imagem · 16:9 · x1 · modelo
     (casado por SUFIXO do rótulo: "Nano Banana 2" ≠ "Nano Banana 2 Lite"; menu tem que ficar ESTÁVEL em 2 leituras);
  4. digita no ProseMirror e clica "Iniciar geração" com MOUSE REAL (Input.dispatchMouseEvent — o click() sintético morreu em 22/set);
     prova de aceite = a caixa esvaziou;
  5. A VERDADE VEM DA REDE: a resposta do batchexecute ecoa o PRÓPRIO PROMPT + URL assinada em flow-content.google → casa prompt→URL;
     eco SEM URL = recusa PROVADA; nada = timeout (stall mudo NÃO é recusa);
  6. baixa a URL do Python (dispensa cookies) com polling; converte para PNG.
Paredes lidas no TILE de erro (flow-error-tile): cota diária do MODELO → troca modelo; "atividade incomum" → parede da CONTA (limpa dados
do site 1x e recarrega; se persistir, troca de conta e a conta descansa 5 h).
26/set — RESFRIAMENTO: cada parede de CONTA vai para PROCESSOS TEMP/flow_img_paredes.json (por máquina); a conta com parede fica 24 h
no FIM do rodízio de imagem (as contas ainda não usadas vão antes). 26/set 20h: a geração de imagem NUNCA pausa por inteiro —
a pausa geral da máquina e a espera 'todas descansando' são OPT-IN (FLOW_RESFRIAR_MIN>0 / FLOW_DESCANSO_ESTRITO=1). FLOW_RESFRIAR=0 desliga.
Contas/portas: app/contas.py (tipo "flow_img", CDP 9650+NN).
"""
from __future__ import annotations
import io, json, os, random, re, tempfile, time, urllib.error, urllib.request   # DOCGERAL: + tempfile (trava da máquina)
from pathlib import Path   # 14/nov: RITMO.json of each account
from typing import Callable, Dict, Optional, Tuple

from . import contas as CT   # DOCGERAL: contas do estúdio (flow_rc/contas.py)

FLOW_HOME = "https://flow.google.com/"
MODELOS = ["Nano Banana 2", "Nano Banana 2 Lite"]          # só os que geram sem crédito (o Pro fica fora)
INTERVALO = (9.0, 15.0)                                   # ritmo "ultraleve" entre prompts (anti 'atividade incomum')
DESCANSO_INCOMUM_H, DESCANSO_COTA_H = 5.0, 6.0
_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/152.0.0.0 Safari/537.36"


def _log(cb, msg):
    try: (cb or print)(msg)
    except Exception: pass


def eh_url_flow(u: str) -> bool:
    u = str(u or ""); return ("flow.google.com" in u) or ("labs.google" in u and "/flow" in u)


# ─────────────────────────── CDP mínimo ───────────────────────────
class _Cdp:
    """Websocket de UMA aba. `call` é síncrono; eventos que chegam no meio ficam na fila."""
    def __init__(self, ws_url: str):
        from websocket import create_connection
        self.ws = create_connection(ws_url, timeout=5, suppress_origin=True); self.n = 0; self.fila: list = []; self.morto = False

    def close(self):
        try: self.ws.close()
        except Exception: pass

    def _send(self, m: str, p: Optional[dict] = None) -> int:
        self.n += 1; self.ws.send(json.dumps({"id": self.n, "method": m, "params": p or {}})); return self.n

    def _recv(self):
        try: return json.loads(self.ws.recv())
        except Exception as e:
            n = type(e).__name__
            if "Timeout" in n or "timed out" in str(e).lower(): return None
            self.morto = True; return None

    def call(self, m: str, p: Optional[dict] = None, timeout: float = 30.0) -> dict:
        i = self._send(m, p); fim = time.time() + timeout
        while time.time() < fim:
            msg = self._recv()
            if msg is None: continue
            if msg.get("id") == i: return msg.get("result") or {}
            self.fila.append(msg)
        raise TimeoutError(f"CDP {m} sem resposta em {timeout}s")

    def eval(self, js: str, timeout: float = 60.0):
        r = self.call("Runtime.evaluate", {"expression": js, "returnByValue": True, "awaitPromise": True}, timeout)
        if r.get("exceptionDetails"): raise RuntimeError(json.dumps(r["exceptionDetails"])[:300])
        return (r.get("result") or {}).get("value")

    def eventos(self) -> list:
        out, self.fila = self.fila, []; self.ws.settimeout(0.2)
        try:
            while True:
                m = self._recv()
                if m is None: break
                out.append(m)
        finally: self.ws.settimeout(5)
        return out


def _alvos(porta: int) -> list:
    try: return json.load(urllib.request.urlopen(f"http://127.0.0.1:{porta}/json/list", timeout=4))
    except Exception: return []


def _aba_flow(porta: int) -> Optional[dict]:
    for a in _alvos(porta):
        if a.get("type") == "page" and eh_url_flow(a.get("url", "")): return a
    return None


_RE_VERIFICAR = re.compile(r"/challenge/(?!pwd)|/speedbump|/interstitial|deniedsigninrejected|/signin/rejected", re.I)   # DOCGERAL


def _url_de_verificacao(porta: int) -> bool:   # DOCGERAL: a aba parou na verificação de identidade (2FA), não no login simples
    for a in _alvos(porta):
        u = str(a.get("url") or "")
        if a.get("type") == "page" and "accounts.google." in u and _RE_VERIFICAR.search(u): return True
    return False


def _abrir_aba(porta: int, url: str) -> None:
    for metodo in ("PUT", "GET"):
        try: urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{porta}/json/new?{url}", method=metodo), timeout=5).read(); return
        except Exception: continue


def abrir_flow(porta: int, callback=None, espera: float = 40.0) -> Optional[_Cdp]:
    a = _aba_flow(porta)
    if not a:
        if not _alvos(porta): _log(callback, f"   [flow] porta {porta} não responde — Chrome da conta não está no ar"); return None
        _abrir_aba(porta, FLOW_HOME); fim = time.time() + espera
        while time.time() < fim and not a: time.sleep(1.0); a = _aba_flow(porta)
        if not a: _log(callback, "   [flow] aba do Flow não abriu"); return None
    return _Cdp(a["webSocketDebuggerUrl"])


# ─────────────────────────── JS da UI ───────────────────────────
_JS_ONDE = r"""(()=>{const p=location.pathname, h=location.hostname;
 if(h.includes('accounts.google')) return 'login';
 if(!h.includes('flow.google.com')) return 'fora:'+h;
 if(p.includes('/project/')) return 'projeto';
 return 'home';})()"""

_JS_NOVO_PROJETO = r"""(async()=>{const s=ms=>new Promise(r=>setTimeout(r,ms));
 if (location.pathname.includes('/project/')) return 'ja_em_projeto';
 let b=null; for(let i=0;i<40;i++){ b=document.querySelector('button.new-project-button')
   || [...document.querySelectorAll('button')].find(x=>/novo projeto|new project|nuevo proyecto|nouveau projet|neues projekt|nuovo progetto/i.test(x.innerText||'')); if(b) break; await s(500);}
 if(!b) return 'sem_botao';
 b.click(); for(let i=0;i<80;i++){ await s(500); if(location.pathname.includes('/project/')) return 'ok'; }
 return 'nao_entrou';})()"""

_JS_CTA = r"""(()=>{const b=[...document.querySelectorAll('button,a')].find(x=>/crie com o google flow|create with google flow|crear con google flow|cr[ée]er avec google flow|mit google flow erstellen|crea con google flow/i.test((x.innerText||'')+(x.getAttribute('aria-label')||'')));
 if(!b) return null; const r=b.getBoundingClientRect(); return JSON.stringify({x:r.x+r.width/2,y:r.y+r.height/2});})()"""

_JS_PREFLIGHT = r"""(async()=>{const s=ms=>new Promise(r=>setTimeout(r,ms)); const r={dialogos:0,agente:'?'};
 for (const b of [...document.querySelectorAll("button[aria-label], mat-dialog-container button")].filter(b=>/dispensar|descartar|dismiss|ignorar|fermer|schlie[sß]en|chiudi|^fechar$|^cerrar$|^close$/i.test(b.getAttribute('aria-label')||''))) { try{ b.click(); r.dialogos++; }catch(_){} }
 const ag=document.querySelector('flow-agent-mode-toggle-chip button, flow-agent-mode-toggle-chip [role=button]');
 if (ag){ const on = ag.getAttribute('aria-pressed')==='true' || ag.getAttribute('aria-checked')==='true' || /\bselected\b|\bactive\b|mat-mdc-chip-selected/.test(ag.className+' '+(ag.parentElement?.className||''));
   r.agente = on ? 'ligado' : 'desligado'; if (on){ ag.click(); await s(300); r.agente='desligado_agora'; } }
 return JSON.stringify(r);})()"""


def _js_config(modelo: str) -> str:
    """Popover: Modo imagem · 16:9 · x1 · modelo (endsWith do rótulo). Grupos achados pelo CONTEÚDO das opções (ícone Material / valor)."""
    return r"""(async()=>{const s=ms=>new Promise(r=>setTimeout(r,ms)); const r={};
 const GAT=/^(gatilho de configura|activador de ajustes|settings trigger|open settings|configuration trigger|bot[oó]n de configuraci|bot[aã]o de configura|settings button|ajustes|configuraci[oó]n)/i, GRADE=/grade|cuadr|grid|bloco|recuadro|tile|tarjeta|card/i;
 const achaGatEstr=()=>{const box=document.querySelector('div.base-prompt-box'); if(!box) return null;
   return [...box.querySelectorAll('div.submit-controls button')].find(b=>!b.closest('flow-generate-icon-button') && !b.closest('flow-add-menu') && !b.closest('flow-agent-mode-toggle-chip'));};
 const achaGat=()=>achaGatEstr()||[...document.querySelectorAll('button')].find(b=>{const l=b.getAttribute('aria-label')||''; return GAT.test(l) && !GRADE.test(l);});
 let cfg=null; for(let i=0;i<40;i++){ cfg=achaGat(); if(cfg) break; await s(500);}
 if(!cfg) return JSON.stringify({erro:'sem_gatilho'});
 const aberto=()=>!!document.querySelector('flow-prompt-box-settings');
 for (let k=0;k<3 && !aberto();k++){ cfg.click(); for(let i=0;i<12 && !aberto();i++) await s(250); }
 if(!aberto()) return JSON.stringify({erro:'popover_nao_abriu'});
 const GR={'Modo':/^(modo|mode)\b/i,'Proporção':/propor|aspect|relaci/i,'Quantidade de resultados':/quantidade|cantidad|n[úu]mero|salidas|outputs|number of|count|results/i};
 const GRC={'Modo':/\bvideocam\b|\bimage\b/i,'Proporção':/crop_16_9|16:9/i,'Quantidade de resultados':/^x\d+$/i};
 const t1=e=>((e&&e.innerText)||'').replace(/\s+/g,' ').trim();
 const grupos=()=>[...document.querySelectorAll('flow-prompt-box-settings flow-toggles')];
 const grupoEl=(nome)=>{const rc=GRC[nome]; let g=rc?grupos().find(x=>[...x.querySelectorAll('button[role=radio]')].some(b=>rc.test(t1(b)))):null; if(g) return g;
   const re=GR[nome]||new RegExp('^'+nome+'$','i'); return grupos().find(x=>re.test(x.getAttribute('aria-label')||''));};
 const pick=(grupo,re,re2)=>{const g=grupoEl(grupo); const bs=g?[...g.querySelectorAll('button[role=radio]')]:[];
   let b=bs.find(x=>re.test(t1(x))); if(!b && re2) b=bs.find(x=>re2.test(t1(x)));
   if(!b) return 'ausente'; if(b.getAttribute('aria-checked')!=='true'){ b.click(); return 'clicou'; } return 'ja';};
 r.modo=pick('Modo',/image/,/Imagem|Imagen|Image|Bild|Immagine/); await s(600);
 r.prop=pick('Proporção',/16:9/); await s(300);
 r.qtd=pick('Quantidade de resultados',/^x1$/); await s(300);
 const alvo=__MODELO__;
 const btnM=()=>{const ps=document.querySelector('flow-prompt-box-settings'); if(!ps) return null;
   const bs=[...ps.querySelectorAll('button')].filter(b=>b.getAttribute('role')!=='radio' && !b.closest('flow-toggles'));
   return bs.find(b=>/fam[ií]lia de modelos|familia de modelos|model family|famille de mod|modellfamilie|famiglia di modelli|seleccionar modelo|select model|modelo|model/i.test(b.getAttribute('aria-label')||''))
       || bs.find(b=>/arrow_drop_down/.test(b.innerText||'')) || bs[0] || null;};
 const txt=e=>(e.innerText||'').replace(/\s+/g,' ').trim();
 r.modelo_antes=txt(btnM()||{});
 if (alvo && btnM() && !txt(btnM()).replace(/arrow_drop_down/,'').trim().endsWith(alvo)){
   let its=[], antes=-1;
   for (let k=0;k<3 && !its.length;k++){ btnM().click();
     for(let i=0;i<16;i++){ await s(300); its=[...document.querySelectorAll('.cdk-overlay-container [role=menuitem]')];
       if(its.length && its.length===antes) break; antes=its.length; } }
   const it=its.find(x=>txt(x).endsWith(alvo))||its.find(x=>txt(x).includes(alvo));
   if(it){ it.click(); await s(700); r.modelo='clicou'; } else { r.modelo='nao_achei:'+its.map(txt).join('|'); const bd=document.querySelector('.cdk-overlay-backdrop'); if(bd) bd.click(); await s(300); }
 } else r.modelo='ja';
 r.modelo_depois=txt(btnM()||{});
 r.checados=[...document.querySelectorAll('flow-prompt-box-settings flow-toggles')].map(g=>g.getAttribute('aria-label')+'='+[...g.querySelectorAll('button[role=radio][aria-checked=true]')].map(b=>b.innerText.trim().replace(/\n/g,'/')).join());
 r.creditos=(document.querySelector('flow-prompt-box-settings')?.innerText||'').split('\n').find(l=>/cr[eéè]dit|cr[eé]ditos|punto|ponto|point|kredit|guthaben|crediti/i.test(l))||'';
 cfg.click(); await s(400); if(aberto()){ document.body.click(); await s(300); }
 r.fechou=!aberto(); r.chip=(cfg.innerText||'').replace(/\s+/g,' ').trim();
 return JSON.stringify(r);})()""".replace("__MODELO__", json.dumps(modelo or ""))


def _js_enviar(prompt: str) -> str:
    """DIGITA o prompt e devolve ONDE clicar — quem clica é o Python, com mouse de verdade."""
    return r"""(async()=>{const s=ms=>new Promise(r=>setTimeout(r,ms));
 const ed=document.querySelector("div.ProseMirror[contenteditable='true']"); if(!ed) return 'sem_editor';
 ed.focus(); await s(150); document.execCommand('selectAll',false,null); document.execCommand('delete',false,null);
 document.execCommand('insertText',false,__PROMPT__); await s(400);
 if(!(ed.innerText||'').includes(__PROMPT__.slice(0,40))) return 'texto_nao_entrou';
 const gEstr=document.querySelector('flow-generate-icon-button button');
 const g=gEstr||[...document.querySelectorAll('button')].find(b=>/^(iniciar gera|iniciar generaci|start generat|generate|create|g[ée]n[ée]rer|erstellen|genera)/i.test(b.getAttribute('aria-label')||'')); if(!g) return 'sem_botao_gerar';
 for(let i=0;i<25&&g.disabled;i++) await s(200); if(g.disabled) return 'gerar_desabilitado';
 const r=g.getBoundingClientRect();
 return JSON.stringify({x:Math.round(r.x+r.width/2), y:Math.round(r.y+r.height/2)});})()""".replace("__PROMPT__", json.dumps(prompt))


def _caixa_vazia(cdp: _Cdp) -> bool:
    try: return bool(cdp.eval("(()=>{const e=document.querySelector(\"div.ProseMirror[contenteditable='true']\");return !e || (e.innerText||'').trim().length < 5;})()", 10))
    except Exception: return False


def _clicar_enviar(cdp: _Cdp, prompt: str, callback=None) -> str:
    r = cdp.eval(_js_enviar(prompt), 40)
    if not isinstance(r, str) or not r.startswith("{"): return str(r)
    try: pos = json.loads(r); x, y = int(pos["x"]), int(pos["y"])
    except Exception: return "posicao_invalida"
    for tipo, extra in (("mouseMoved", {}), ("mousePressed", {"button": "left", "clickCount": 1}), ("mouseReleased", {"button": "left", "clickCount": 1})):
        try: cdp.call("Input.dispatchMouseEvent", dict({"type": tipo, "x": x, "y": y}, **extra), 10)
        except Exception as e: _log(callback, f"   [flow] clique real falhou ({str(e)[:60]}) — tento o sintético"); break
        time.sleep(0.12)
    for _ in range(8):
        if _caixa_vazia(cdp): return "enviado"
        time.sleep(0.25)
    try:
        cdp.eval("(()=>{const g=[...document.querySelectorAll('button')].find(b=>/^(iniciar gera|iniciar generaci|start generat|generate|create)/i.test(b.getAttribute('aria-label')||''));if(g&&!g.disabled){g.click(); return 1;} return 0;})()", 20)
    except Exception: pass
    time.sleep(1.0)
    return "enviado" if _caixa_vazia(cdp) else "nao_enviou"


def _escape_real(cdp: _Cdp) -> None:
    for tp in ("keyDown", "keyUp"):
        try: cdp.call("Input.dispatchKeyEvent", {"type": tp, "key": "Escape", "code": "Escape", "windowsVirtualKeyCode": 27}, 10)
        except Exception: pass


# ─────────────────────────── rede: a verdade ───────────────────────────
_RE_WRB = re.compile(r'\[\["wrb\.fr","([A-Za-z0-9]+)","(.*?)",null,null,null,"generic"\]', re.S)
_RE_URL = re.compile(r'https://flow-content\.google/[^"\s]+')


def _decodificar_batch(body: str) -> list:
    out = []
    for m in _RE_WRB.finditer(body or ""):
        try: out.append((m.group(1), json.loads('"' + m.group(2) + '"')))
        except Exception: pass
    return out


def _limpa_url(u: str) -> str:
    u = u.rstrip("\\,]")
    try: u = u.encode().decode("unicode_escape")
    except Exception: pass
    return u.rstrip("\\,]")


def _urls_do(inner: str) -> list: return [_limpa_url(u) for u in _RE_URL.findall(inner)]


def _esperar_resposta(cdp: _Cdp, prompt: str, timeout: float, cb=None) -> Tuple[str, Optional[str], str]:
    """'ok' com URL · 'recusa' (ecoou sem URL) · 'timeout'."""
    fim = time.time() + timeout; corpos: Dict[str, str] = {}; chave = prompt[:120]; t_ini = t_log = time.time()
    while time.time() < fim:
        if getattr(cdp, "morto", False): return "timeout", None, "cdp morto"
        if time.time() - t_log >= 30: t_log = time.time(); _log(cb, f"   [flow] aguardando resposta da rede… {int(time.time()-t_ini)}s")
        for ev in cdp.eventos():
            meth = ev.get("method")
            if meth == "Network.responseReceived":
                u = ev["params"]["response"]["url"]
                if "batchexecute" in u and "flow.google.com" in u: corpos[ev["params"]["requestId"]] = u
            elif meth == "Network.loadingFinished" and ev["params"]["requestId"] in corpos:
                rid = ev["params"]["requestId"]
                try: body = cdp.call("Network.getResponseBody", {"requestId": rid}, 10).get("body", "")
                except Exception: continue
                for rpc, inner in _decodificar_batch(body):
                    if chave in inner:
                        urls = _urls_do(inner)
                        if urls: return "ok", urls[0], rpc
                        return "recusa", None, inner[:300]
        time.sleep(0.25)
    return "timeout", None, ""


def _baixar(url: str, dst: str, timeout: float, min_bytes: int = 15_000, cb=None) -> Tuple[bool, str]:
    fim = time.time() + timeout; ultimo = "?"; t_ini = t_log = time.time()
    while time.time() < fim:
        if time.time() - t_log >= 30: t_log = time.time(); _log(cb, f"   [flow] aguardando a imagem ficar pronta… {int(time.time()-t_ini)}s ({ultimo})")
        try:
            r = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": _UA}), timeout=60); data = r.read()
            if r.status == 200 and len(data) >= min_bytes:
                os.makedirs(os.path.dirname(dst) or ".", exist_ok=True); tmp = dst + ".part"
                try:
                    from PIL import Image, ImageOps
                    im = Image.open(io.BytesIO(data)).convert("RGB")
                    # o Flow entrega 1376x768 (1,79, não 16:9 exato): recorte central + 1920x1080, igual ao GPT — senão o validador recusa
                    ImageOps.fit(im, (1920, 1080), method=Image.Resampling.LANCZOS, centering=(.5, .5)).save(tmp, "PNG")
                except Exception:
                    with open(tmp, "wb") as f: f.write(data)
                if os.path.exists(dst):
                    try: os.remove(dst)
                    except Exception: pass
                os.replace(tmp, dst); return True, f"{len(data)} bytes"
            ultimo = f"HTTP {r.status} ({len(data)} bytes)"
        except urllib.error.HTTPError as e: ultimo = f"HTTP {e.code}"
        except Exception as e: ultimo = str(e)[:50]
        time.sleep(3.0)
    return False, ultimo


# ─────────────────────────── tiles de erro (paredes) ───────────────────────────
_JS_TILES_ERRO = r"""(()=>{ return [...document.querySelectorAll('flow-error-tile')].map((e,i)=>{
 const g=e.closest('flow-grid-tile-container');
 return {i, titulo:(g?.getAttribute('aria-label')||''), texto:(e.querySelector('.error-message-text')?.innerText||e.innerText||'').replace(/\s+/g,' ').trim().slice(0,120)};}).map(x=>JSON.stringify(x)).join('|||'); })()"""
_RE_TILE_INCOMUM = re.compile(r"atividade incomum|actividad inusual|unusual activity|activit[ée] inhabituelle|ungew[oö]hnliche aktivit|attivit[àa] insolita|aguarde|espera unos|wait a|patientez|warte", re.I)
_RE_TILE_COTA = re.compile(r"limite di[aá]rio|daily (limit|quota)|cuota diaria|l[ií]mite diario|quota reached|cota di[aá]ria|limite de gera[çc][õo]es|limite quotidien|t[aä]gliches limit|limite giornaliero", re.I)


def _texto_tiles(cdp: _Cdp) -> str:
    try:
        raw = str(cdp.eval(_JS_TILES_ERRO, 15) or ""); out = ""
        for p in raw.split("|||"):
            if p.strip():
                try: out += " " + str(json.loads(p).get("texto") or "")
                except Exception: pass
        return out.strip()
    except Exception:
        return ""


def _lixeira_do_flow(cdp: _Cdp, callback=None) -> int:
    """Apaga o que flow.google.com guarda (armazenamento + cookies do PRÓPRIO host); nunca .google.com (login)."""
    cdp.call("Storage.clearDataForOrigin", {"origin": "https://flow.google.com", "storageTypes": "local_storage,indexeddb,cache_storage,service_workers,websql,shader_cache,file_systems"}, 20)
    n = 0
    try:
        r = cdp.call("Network.getCookies", {"urls": ["https://flow.google.com/"]}, 20) or {}
        for c in ((r.get("result") or r).get("cookies") or []):
            if str(c.get("domain", "")).lstrip(".").lower() != "flow.google.com": continue
            cdp.call("Network.deleteCookies", {"name": c.get("name"), "domain": c.get("domain"), "path": c.get("path", "/")}, 10); n += 1
    except Exception as e: _log(callback, f"   [flow] (cookies do host não apagados: {str(e)[:50]})")
    return n


# ─────────────────────────── API ───────────────────────────
def preparar_projeto(cdp: _Cdp, callback=None, modelo: str = "", estado: Optional[dict] = None) -> bool:
    fim = time.time() + 40; onde = ""
    while time.time() < fim:
        try: onde = str(cdp.eval(_JS_ONDE, 10) or "")
        except Exception: onde = ""
        # 'fora:' SEM host = about:blank (a aba ainda está carregando o Flow) → continua esperando; só host real é "fora"
        if onde in ("home", "projeto", "login") or (onde.startswith("fora:") and len(onde) > len("fora:")): break
        time.sleep(1.0)
    def mot(m):
        if estado is not None: estado["motivo"] = m
    if onde == "login": _log(callback, "   [flow] ⛔ a conta está DESLOGADA (página de login do Google)"); mot("login"); return False
    if onde == "home":
        r = cdp.eval(_JS_NOVO_PROJETO, 90)
        if r == "sem_botao":  # página /about (vitrine): o CTA "Crie com o Google Flow" leva ao app — ou ao LOGIN, se a sessão do Google morreu
            try:
                pos = json.loads(cdp.eval(_JS_CTA, 10) or "null")
                if pos:
                    for tipo, extra in (("mouseMoved", {}), ("mousePressed", {"button": "left", "clickCount": 1}), ("mouseReleased", {"button": "left", "clickCount": 1})):
                        cdp.call("Input.dispatchMouseEvent", dict({"type": tipo, "x": int(pos["x"]), "y": int(pos["y"])}, **extra), 10); time.sleep(0.12)
                    time.sleep(8.0)
                    try: onde = str(cdp.eval(_JS_ONDE, 10) or "")
                    except Exception: onde = ""
                    if onde == "login": _log(callback, "   [flow] ⛔ a conta está DESLOGADA (o Flow mandou para o login do Google) — precisa logar na aba Contas"); mot("login"); return False
                    if onde == "home": r = cdp.eval(_JS_NOVO_PROJETO, 60)
                    elif onde == "projeto": r = "ja_em_projeto"
            except Exception as e: _log(callback, f"   [flow] CTA da vitrine falhou ({str(e)[:60]})")
        if r not in ("ok", "ja_em_projeto"): _log(callback, f"   [flow] ⛔ não consegui entrar num projeto ({r})"); mot("projeto"); return False
        time.sleep(2.0)
    elif onde != "projeto": _log(callback, f"   [flow] ⛔ página inesperada ({onde or 'sem resposta'})"); mot("pagina"); return False
    try:
        pre = json.loads(cdp.eval(_JS_PREFLIGHT, 20) or "{}")
        if pre.get("dialogos") or str(pre.get("agente", "")).startswith("desligado_agora"): _log(callback, f"   [flow] preflight: {pre.get('dialogos', 0)} diálogo(s) fechado(s)"
                                                                                                        + (" · o botão Agente estava LIGADO: desliguei" if str(pre.get("agente", "")).startswith("desligado_agora") else ""))   # DOCGERAL: diz quando o Agente foi desligado
    except Exception: pass
    try: cfg = json.loads(cdp.eval(_js_config(modelo), 60) or "{}")
    except Exception as e: _log(callback, f"   [flow] ⛔ configurar falhou ({str(e)[:80]})"); mot("config"); return False
    if cfg.get("erro"): _log(callback, f"   [flow] ⛔ configurar: {cfg['erro']}"); mot("config"); return False
    if not cfg.get("fechou"):
        _escape_real(cdp); time.sleep(0.4)
        try: cfg["fechou"] = not bool(cdp.eval("!!document.querySelector('flow-prompt-box-settings')", 10))
        except Exception: pass
    mdep = str(cfg.get("modelo_depois") or "").replace("arrow_drop_down", "").strip()
    _log(callback, f"   [flow] configurado: {cfg.get('chip', '?')}" + (f" · modelo={mdep}" if mdep else "") + (f" · {cfg['creditos']}" if cfg.get("creditos") else ""))
    if not any(re.match(r"^(Modo|Mode)\b", str(c), re.I) and re.search(r"Imagem|Imagen|Image", str(c).split("=", 1)[-1], re.I) for c in cfg.get("checados", [])):
        _log(callback, f"   [flow] ⛔ não ficou no modo IMAGEM: {cfg.get('checados')}"); mot("modo"); return False
    if modelo and str(cfg.get("modelo", "")).startswith("nao_achei"):
        _log(callback, f"   [flow] ⛔ modelo '{modelo}' NÃO está no menu ({cfg.get('modelo')[:120]}) — não gero com outro"); mot("modelo_ausente"); return False
    if modelo and mdep and not mdep.endswith(modelo):
        _log(callback, f"   [flow] ⛔ o Flow ficou em '{mdep}', não em '{modelo}' — não gero (modelo errado = crédito queimado)"); mot("modelo_errado"); return False
    mot("ok"); return True


# ─────────────────────────── rajada (Mac, 14/nov) ───────────────────────────
# One image at a time with a 9-15 s pause cost ~20 s per image (the Saddam video: 5 images = 100 s, the render waiting).
# Now several prompts go out in a row and the answers are matched by their prompt as they come. The pace adapts by
# itself: a clean batch raises it next time (up to 8 in the air), any sign of trouble (an 'unusual activity' / quota tile,
# an image with no answer, a prompt the page refused) drops to the old safe pace for 6 h and the rest of the batch goes
# out the old way. DG_FLOW_RAJADA=0 = always the old way; DG_FLOW_RAJADA=<1-3> = the starting level.
NIVEIS = [(1, (9.0, 15.0)), (3, (3.0, 5.0)), (5, (2.0, 3.5)), (8, (1.5, 2.5)), (10, (1.0, 1.8))]   # (in the air, pause)
NIVEL_MAX = len(NIVEIS) - 1               # 14/nov: the student asked for 10 prompts in the air: level 4, the starting one


# 14/nov (like the student's DarkPlanner "Ritmo de envio"): the student sets the pace in Configurações › Contas do Flow
# (dados/flow_contas/_ritmo_conf.json): prompts in the air PER ACCOUNT, the pause between sends, accounts sending at the
# same time, the browser shown or not. Each account keeps its OWN current number in <account>/RITMO.json: halved when Google
# complains, back up 2 per clean batch ("diminui nessa conta e volta aos poucos").
CONF_PADRAO = {"no_ar": 4, "intervalo": [6.0, 10.0], "paralelo": True, "visivel": False}   # 14/nov: 10 in the air at 3-5 s
# on one account (42 images that day) got "atividade incomum": through the page, more ACCOUNTS is the safe way to go faster


def conf_ritmo() -> dict:
    c = dict(CONF_PADRAO)
    try:
        d = json.loads((CT.ROOT / "dados" / "flow_contas" / "_ritmo_conf.json").read_text(encoding="utf-8"))
        if isinstance(d, dict): c.update({k: d[k] for k in CONF_PADRAO if k in d})
    except Exception:
        pass
    try:
        c["no_ar"] = max(1, min(20, int(c["no_ar"])))
        a, b = (float(x) for x in c["intervalo"][:2]); c["intervalo"] = [max(.5, min(a, b)), max(.5, a, b)]
    except Exception:
        c["no_ar"], c["intervalo"] = CONF_PADRAO["no_ar"], list(CONF_PADRAO["intervalo"])
    if os.environ.get("DG_FLOW_RAJADA", "") == "0": c["no_ar"] = 1
    c["paralelo"], c["visivel"] = bool(c["paralelo"]), bool(c["visivel"] or os.environ.get("DG_FLOW_VISIVEL") == "1")
    return c


def no_ar_da_conta(root) -> int:
    """How many prompts THIS account may have in the air now (its own learnt number, never above the student's)."""
    teto = LOTE                             # 14/nov: the batch size (the student's screen was taken out)
    if root is None: return teto
    try:
        d = json.loads((Path(str(root)) / "RITMO.json").read_text(encoding="utf-8"))
        n = int(d.get("no_ar", teto))
        if d.get("ate", 0) > time.time(): return max(1, min(teto, n))
        return max(1, min(teto, n + 2 if n < teto else n))      # the caution is over: it climbs back
    except Exception:
        return teto


def grava_no_ar(root, n: int, cautela_h: float = 0.0, motivo: str = "") -> None:
    if root is None: return
    try:
        (Path(str(root)) / "RITMO.json").write_text(json.dumps({"no_ar": int(n), "ate": time.time() + cautela_h * 3600,
                                                                "motivo": motivo, "quando": time.strftime("%d/%m %H:%M")}), encoding="utf-8")
    except Exception:
        pass


def _esconde_janela(cdp, callback=None) -> None:
    """The generation window out of the way (minimized): the student sees the results in the studio, not the clicks."""
    try:
        w = cdp.call("Browser.getWindowForTarget", {}, 10).get("windowId")
        if w: cdp.call("Browser.setWindowBounds", {"windowId": w, "bounds": {"windowState": "minimized"}}, 10)
    except Exception as e:
        _log(callback, f"   [flow] não consegui esconder a janela ({str(e)[:60]}) — segue visível")


def _ritmo_arq():
    return CT.ROOT / "dados" / "flow_contas" / "_ritmo.json"


def _ritmo_le() -> int:
    if os.environ.get("DG_FLOW_RAJADA", "") == "0": return 0
    try:
        d = json.loads(_ritmo_arq().read_text(encoding="utf-8"))
        if d.get("ate", 0) > time.time(): return max(0, min(NIVEL_MAX, int(d.get("nivel", NIVEL_MAX))))
        return max(1, min(NIVEL_MAX, int(d.get("nivel", NIVEL_MAX))))   # the 6 h of caution are over: at least level 1
    except Exception:
        try: return max(0, min(NIVEL_MAX, int(os.environ.get("DG_FLOW_RAJADA", str(NIVEL_MAX)) or NIVEL_MAX)))
        except ValueError: return 2


def _ritmo_grava(nivel: int, cautela_h: float = 0.0, motivo: str = "") -> None:
    try:
        _ritmo_arq().parent.mkdir(parents=True, exist_ok=True)
        _ritmo_arq().write_text(json.dumps({"nivel": nivel, "ate": time.time() + cautela_h * 3600, "motivo": motivo,
                                            "quando": time.strftime("%d/%m %H:%M")}), encoding="utf-8")
    except Exception:
        pass


LOTE = max(1, min(6, int(os.environ.get("DG_FLOW_LOTE", "5") or "5")))   # 14/nov (the student): 4-5 at once, wait
LOTE_GAP = (3.0, 7.0)        # between the prompts of one batch (the page's own pace)
LOTE_PAUSA = (5.0, 13.0)     # after a batch is done, before the next one (the old "ultraleve" rhythm)


def _rajada(cdp, ordem, callback, janela, pausa, recusados, abortar, pausa_lote=LOTE_PAUSA):
    """Sends a BATCH of up to `janela` prompts, waits until every one of them answered, pauses, then the next batch.
    -> (urls {i: url}, problem or ''). 14/nov: the sliding window (a new prompt as soon as one answered, 10 in the air)
    got "atividade incomum"; the student asked for 4-5 at once, waiting for them."""
    urls, pend, corpos, fila, problema = {}, {}, {}, list(ordem), ""
    try: base_tiles = _texto_tiles(cdp) or ""
    except Exception: base_tiles = ""
    t_prox = 0.0
    no_lote = 0
    max_janela = janela
    janela = random.randint(max(2, max_janela - 1), max_janela)      # a person does not send the same number every time

    def coleta():
        for ev in cdp.eventos():
            meth = ev.get("method")
            if meth == "Network.responseReceived":
                u = ev["params"]["response"]["url"]
                if "batchexecute" in u and "flow.google.com" in u: corpos[ev["params"]["requestId"]] = u
            elif meth == "Network.loadingFinished" and ev["params"]["requestId"] in corpos:
                rid = ev["params"]["requestId"]; corpos.pop(rid, None)
                try: body = cdp.call("Network.getResponseBody", {"requestId": rid}, 10).get("body", "")
                except Exception: continue
                for rpc, inner in _decodificar_batch(body):
                    for ch, (i, _t) in list(pend.items()):
                        if ch in inner:
                            us = _urls_do(inner); del pend[ch]
                            if us: urls[i] = us[0]; _log(callback, f"   [flow] imagem {i}: aceita (rpc {rpc}) — {len(pend)} no ar")
                            else:
                                _log(callback, f"   [flow] imagem {i}: o Flow RECUSOU o prompt (resposta sem mídia)")
                                if recusados is not None: recusados.add(i)
    pulso = 0.0
    while fila or pend:
        if getattr(cdp, "morto", False): problema = "cdp_morto"; break
        if time.time() - pulso > 10: _pulsar_trava_maquina(); pulso = time.time()
        coleta()
        if abortar and abortar(): problema = "parado"; break
        if any(time.time() - t > 120 for _i, t in pend.values()): problema = "sem resposta em 120 s"; break
        if no_lote >= janela and not pend:                    # the batch is done: a pause, then a new batch
            no_lote = 0
            janela = random.randint(max(2, max_janela - 2), max_janela) if max_janela > 2 else max_janela
            if fila:
                t_prox = time.time() + random.uniform(*pausa_lote)
                _log(callback, f"   [flow] lote pronto · próximo lote de {min(janela, len(fila))} em instantes ({len(fila)} na fila)")
        if fila and no_lote < janela and time.time() >= t_prox and fila[0][1][:120] not in pend:
            i, pr = fila[0]; _pulsar_trava_maquina()
            try: r = _clicar_enviar(cdp, pr, callback)
            except Exception as e: r = f"erro:{str(e)[:60]}"
            if r != "enviado": problema = f"o Flow não aceitou mais um prompt no ar ({r})"; break
            fila.pop(0); pend[pr[:120]] = (i, time.time()); no_lote += 1
            t_prox = time.time() + random.uniform(*pausa)
        elif not fila and not pend:
            break
        time.sleep(0.25)
    if problema and pend:                                     # what is already in the air still has 30 s to answer
        fim = time.time() + 30
        while pend and time.time() < fim and not getattr(cdp, "morto", False):
            coleta(); time.sleep(0.25)
    if problema:
        txt = _texto_tiles(cdp)
        if txt and txt != base_tiles and (_RE_TILE_INCOMUM.search(txt) or _RE_TILE_COTA.search(txt)): problema += f" · tile “{txt[:60]}”"
    return urls, problema


def gerar_imagens(prompts: Dict[int, str], dst_por_idx: Dict[int, str], *, porta: int, callback=None, timeout_por_imagem: float = 120.0,
                  fiscal: Optional[Callable[[str, str], bool]] = None, modelo: str = "", intervalo: Tuple[float, float] = INTERVALO,
                  recusados: Optional[set] = None, estado: Optional[dict] = None, abortar: Optional[Callable[[], bool]] = None,
                  conta_root=None) -> Dict[int, str]:
    """{idx: prompt} + {idx: destino.png} → {idx: destino} dos que ficaram prontos. `estado["motivo"]` diz por que parou."""
    feitos: Dict[int, str] = {}
    if not prompts: return feitos
    cdp = abrir_flow(porta, callback)
    if not cdp:
        if estado is not None: estado["motivo"] = "sem_chrome"
        return feitos
    try:
        if not preparar_projeto(cdp, callback, modelo, estado=estado): return feitos
        cdp.call("Network.enable", {"maxResourceBufferSize": 50_000_000, "maxTotalBufferSize": 100_000_000})
        urls: Dict[int, str] = {}; mudas = 0; limpezas = 0
        # 14/nov: no more "Ritmo de envio" screen - fixed batches of LOTE (5), the window shown as it always was; only an
        # account Google complained about goes smaller for a day (its RITMO.json)
        # 16/nov: batches are back (the student: 4-5 at once, then wait). What went wrong the first time: a batch of 5 takes more
        # than 45 s and an OLD error tile that was already on the page was read as a NEW "atividade incomum" (24 h of rest on an
        # account that worked). Now: 120 s to answer, and only a tile that was NOT there before the batch counts.
        # DG_FLOW_RAJADA=0 = one at a time.
        janela = min(LOTE, no_ar_da_conta(conta_root)) if (len(prompts) > 1 and os.environ.get("DG_FLOW_RAJADA", "") != "0") else 1
        resto = sorted(prompts.keys())
        if janela > 1:
            pausa = LOTE_GAP
            _log(callback, f"   [flow] lotes de {janela}: {len(prompts)} imagens · envia {janela}, espera todas ficarem prontas, depois o próximo lote")
            got, prob = _rajada(cdp, [(i, str(prompts[i])) for i in resto], callback, janela, pausa, recusados, abortar)
            urls.update(got)
            resto = [i for i in resto if i not in urls and not (recusados is not None and i in recusados)]
            if prob.startswith("o Flow não aceitou") and "tile" not in prob:
                grava_no_ar(conta_root, max(1, janela - 2), 1, prob)   # it holds fewer at once: 2 fewer for an hour
                _log(callback, f"   [flow] o Flow segura menos no ar: esta conta vai com {max(1, janela - 2)}; {len(resto)} imagem(ns) do jeito antigo")
            elif prob and (_RE_TILE_INCOMUM.search(prob) or _RE_TILE_COTA.search(prob)):
                # 14/nov: Google showed "atividade incomum" (or the day's limit). STOP on this account - the old code then
                # sent the same images again the old way, on the same account, right after the wall. Now the account
                # rests (gerar_lote: descanso + registro da máquina) and the pace for it drops to 2 in the air for 24 h.
                grava_no_ar(conta_root, 2, 24, prob)
                if estado is not None:
                    estado["motivo"] = "incomum" if _RE_TILE_INCOMUM.search(prob) else "cota"
                _log(callback, f"   [flow] ⛔ o Google reclamou nesta conta ({prob[:80]}): paro aqui, a conta descansa, e na volta "
                               f"ela vai com no máximo 2 no ar por 24 h")
                resto = []
            elif prob:
                grava_no_ar(conta_root, max(1, janela // 2), 1, prob)   # no answer (no wall shown): half, for 1 h
                _log(callback, f"   [flow] rajada parou ({prob}): esta conta cai para {max(1, janela // 2)} no ar por 1 h; {len(resto)} imagem(ns) do jeito antigo")
            elif len(got) >= 3:
                grava_no_ar(conta_root, min(LOTE, janela + 2), 0, "lote limpo")
        for n, i in enumerate(resto):
            p = str(prompts[i]); _pulsar_trava_maquina()
            if abortar and abortar():
                _log(callback, "   [flow] ⏸ Parar pedido — não envio mais prompts")
                if estado is not None: estado["motivo"] = "parado"
                break
            if n and intervalo[1] > 0: time.sleep(random.uniform(max(0.0, intervalo[0]), max(intervalo[0], intervalo[1])))
            cdp.eventos()
            try: r = _clicar_enviar(cdp, p, callback)
            except Exception as e: r = f"erro:{str(e)[:60]}"
            if cdp.morto:
                _log(callback, "   [flow] ⛔ conexão CDP morreu (Chrome fechado?) — paro e devolvo o que há")
                if estado is not None: estado["motivo"] = "cdp_morto"
                break
            if r != "enviado": _log(callback, f"   [flow] imagem {i}: prompt NÃO entrou ({r})"); continue
            est, url, det = _esperar_resposta(cdp, p, 40.0, callback)
            if est == "ok": urls[i] = url; mudas = 0; _log(callback, f"   [flow] imagem {i}: aceita (rpc {det}) — baixando depois")
            elif est == "recusa":
                mudas = 0; _log(callback, f"   [flow] imagem {i}: o Flow RECUSOU o prompt (resposta sem mídia)")
                if recusados is not None: recusados.add(i)
            else:
                mudas += 1; _log(callback, f"   [flow] imagem {i}: sem resposta da rede em 40 s")
                if mudas == 2:
                    txt = _texto_tiles(cdp)
                    if txt:
                        if _RE_TILE_COTA.search(txt) and not _RE_TILE_INCOMUM.search(txt):
                            _log(callback, f"   [flow] tile: COTA DIÁRIA do modelo (“{txt[:60]}”) — troco de modelo")
                            if estado is not None: estado["motivo"] = "cota"
                            break
                        if _RE_TILE_INCOMUM.search(txt):
                            if limpezas < 1:
                                limpezas += 1; _log(callback, f"   [flow] tile: ATIVIDADE INCOMUM (“{txt[:50]}”) — 1º degrau: limpar dados do site + recarregar")
                                try:
                                    nck = _lixeira_do_flow(cdp, callback); cdp.call("Page.reload", {"ignoreCache": True}, 20); time.sleep(6)
                                    if preparar_projeto(cdp, callback, modelo, estado={}): _log(callback, f"   [flow] 🧹 site limpo ({nck} cookie(s) do host; login intacto) — sigo"); mudas = 0; continue
                                except Exception as e: _log(callback, f"   [flow] limpeza falhou ({str(e)[:60]})")
                            _log(callback, "   [flow] tile: ATIVIDADE INCOMUM — parede da CONTA: troco de conta")
                            if estado is not None: estado["motivo"] = "incomum"
                            break
                if mudas >= 3:
                    _log(callback, "   [flow] 3 imagens MUDAS seguidas — paro este lote (motivo mudo)")
                    if estado is not None: estado["motivo"] = "mudo"
                    break
        for i, url in urls.items():
            _pulsar_trava_maquina()
            dst = str(dst_por_idx[i]); t0 = time.time(); ok, det = _baixar(url, dst, timeout_por_imagem, cb=callback)
            if not ok: _log(callback, f"   [flow] imagem {i}: download não veio ({det})"); continue
            if fiscal:
                try:
                    if not fiscal(dst, str(prompts[i])):
                        try: os.remove(dst)
                        except Exception: pass
                        continue
                except Exception: pass
            feitos[i] = dst; _log(callback, f"   [flow] imagem {i} pronta ✓ ({os.path.basename(dst)} · {det} · {time.time()-t0:.0f}s)")
    finally:
        cdp.close()
    return feitos


def _ordem_modelos(root, modelos: list, callback=None) -> list:
    """Ordem dos modelos para ESTA conta: os listados em <conta>/MODELO_MUDO.flag (um por linha, gravado quando o modelo ficou mudo
    3× e o seguinte gerou — conta 05, 24-25/set: 'Nano Banana 2' mudo por 12 h, Lite gerando) vão para o FIM. O arquivo vale 24 h."""
    try:
        f = root / "MODELO_MUDO.flag"
        if not f.is_file() or time.time() - f.stat().st_mtime > 24 * 3600: return list(modelos)
        mudos = [ln.strip() for ln in f.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
        if not mudos: return list(modelos)
        novo = [m for m in modelos if m not in mudos] + [m for m in modelos if m in mudos]
        if novo != list(modelos): _log(callback, f"   [flow] conta {root.name}: modelo(s) mudo(s) {mudos} vão para o fim da fila → {novo}")
        return novo
    except Exception:
        return list(modelos)


def _anotar_mudo(root, modelo: str) -> None:
    """Grava o modelo que ficou mudo nesta conta (para _ordem_modelos)."""
    try:
        f = root / "MODELO_MUDO.flag"
        atuais = [ln.strip() for ln in f.read_text(encoding="utf-8", errors="replace").splitlines()] if f.is_file() else []
        if modelo not in atuais: atuais.append(modelo)
        f.write_text(chr(10).join(x for x in atuais if x), encoding="utf-8")
    except Exception:
        pass


_TRAVA_MAQ = None   # DOCGERAL: caminho da trava global; None = %TEMP%/docgeral_flow/flow_img_MAQUINA.lock


def _trava_maquina_path():
    global _TRAVA_MAQ
    if _TRAVA_MAQ is None:
        from pathlib import Path as _P
        _TRAVA_MAQ = _P(tempfile.gettempdir()) / "docgeral_flow" / "flow_img_MAQUINA.lock"   # DOCGERAL: trava própria do estúdio
    return _TRAVA_MAQ


def _pid_vivo(pid: int) -> bool:
    try:
        import psutil
    except ImportError:   # DOCGERAL: o estúdio não exige psutil — a checagem do Windows das contas prova se o dono morreu
        return CT._pid_vivo(pid)
    try:
        return psutil.pid_exists(int(pid))
    except Exception:
        return True   # sem psutil não dá para provar que morreu: só o mtime velho derruba


_TRAVA_ESPERA_S = 5.0        # entre tentativas
_TRAVA_VELHA_S = 5 * 60      # Mac 14/nov: was 45 min; the holder renews it while it works (every send, every download and
                             # every few seconds of a burst), so 5 min without a pulse = a stuck holder (the "carro" video's
                             # engine waited forever for the director's early-images thread)


def _travas_alheias() -> list:   # DOCGERAL
    """Travas de OUTROS programas que geram imagem no Flow neste PC (só leitura). DG_FLOW_TRAVAS_ALHEIAS = caminhos separados por
    ';' (vazio = nenhuma). Padrão: a trava do CineForge / PROJETO ROTEIRO CLAUDE, se ele estiver ao lado do estúdio."""
    v = os.environ.get("DG_FLOW_TRAVAS_ALHEIAS")
    if v is not None:
        return [p for p in (x.strip() for x in v.split(os.pathsep)) if p]
    return [str(CT.ROOT.parent / "PROJETO ROTEIRO CLAUDE" / "PROCESSOS TEMP" / "flow_img_MAQUINA.lock")]


def _trava_alheia_viva() -> Optional[str]:   # DOCGERAL
    """Quem segura uma trava alheia com dono VIVO e recente (mesma régua da nossa: dono morto ou > 45 min = ignorada). Só lê."""
    from pathlib import Path as _P
    for p in _travas_alheias():
        try:
            alvo = _P(p)
            if not alvo.is_file() or (time.time() - alvo.stat().st_mtime) > _TRAVA_VELHA_S: continue
            with io.open(alvo, encoding="utf-8") as f: pid = (json.loads(f.read() or "{}") or {}).get("pid")
            if pid and pid != os.getpid() and _pid_vivo(pid): return f"{alvo.parent.parent.name}, PID {pid}"
        except Exception:
            continue
    return None


def trava_maquina(callback=None, abortar=None):
    """UMA geração de imagem do Flow por MÁQUINA (25/set: 11/ES + 12/PT juntos = 2 contas com 'atividade incomum' em 6 min).
    Espera a vez (log a cada 30 s); devolve True quando pegou a trava, False se `abortar` pediu parada. FLOW_IMG_TRAVA_GLOBAL=0 desliga."""
    if os.environ.get("FLOW_IMG_TRAVA_GLOBAL", "1") == "0":
        return True
    alvo = _trava_maquina_path(); alvo.parent.mkdir(parents=True, exist_ok=True)
    avisou = 0.0
    while True:
        alheia = _trava_alheia_viva()   # DOCGERAL: outro programa gerando imagem do Flow neste PC → espero a vez (só leio a trava dele)
        if alheia is not None:
            if abortar and abortar():
                return False
            if time.time() - avisou > 30:
                _log(callback, f"   [flow] outra geração de imagem do Flow no ar neste PC ({alheia}) — aguardo a vez (1 por máquina)")
                avisou = time.time()
            time.sleep(_TRAVA_ESPERA_S)
            continue
        try:
            fd = os.open(str(alvo), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"pid": os.getpid(), "quando": time.strftime("%Y-%m-%d %H:%M:%S")}, f)
            return True
        except FileExistsError:
            pass
        dono = None
        try:
            dono = json.loads(io.open(alvo, encoding="utf-8").read() or "{}")
        except Exception:
            dono = None
        vivo = bool(dono) and _pid_vivo(dono.get("pid", -1))
        try:
            velha = (time.time() - alvo.stat().st_mtime) > _TRAVA_VELHA_S
        except FileNotFoundError:
            continue
        if dono is not None and dono.get("pid") == os.getpid():
            return True   # reentrada do próprio processo
        if not vivo or velha:
            try: alvo.unlink()
            except FileNotFoundError: pass
            _log(callback, "   [flow] trava da máquina estava órfã — assumo")
            continue
        if abortar and abortar():
            return False
        if time.time() - avisou > 30:
            _log(callback, f"   [flow] outra geração de imagem no ar nesta máquina (PID {dono.get('pid')}) — aguardo a vez (1 por máquina)")
            avisou = time.time()
        time.sleep(_TRAVA_ESPERA_S)


def soltar_trava_maquina():
    alvo = _trava_maquina_path()
    try:
        dono = json.loads(io.open(alvo, encoding="utf-8").read() or "{}")
        if dono.get("pid") == os.getpid():
            alvo.unlink()
    except FileNotFoundError:
        pass
    except Exception:
        try: alvo.unlink()
        except Exception: pass



def _pulsar_trava_maquina() -> None:
    """O DONO renova o mtime da trava enquanto gera (26/set): sem isto, um lote de imagem com mais de 45 min (148 imagens ≈ 85 min)
    era tomado como 'trava velha' por outro processo que aguardava a vez = 2 geradores na máquina (a rajada dupla de 25/set)."""
    if os.environ.get("FLOW_IMG_TRAVA_GLOBAL", "1") == "0":
        return
    try:
        alvo = _trava_maquina_path()
        if (json.loads(io.open(alvo, encoding="utf-8").read() or "{}") or {}).get("pid") == os.getpid():
            os.utime(str(alvo), None)
    except Exception:
        pass


# ─────────────────────────── RESFRIAMENTO da máquina + DESCANSO de conta (26/set) ───────────────────────────
# Medido (PROCESSOS TEMP/logs, 24-26/set): 8 paredes de CONTA confirmadas, TODAS nas contas 03/04/06 (02 e 05: nenhuma, com 701 e 340
# pedidos); em cascata o intervalo entre a 1ª e a 2ª parede foi 3,3-4,0 min; a conta que bateu a parede voltou a bater 16,5-28,6 h
# depois, com 4 pedidos. Não é trocar IP nem driblar o Google: é baixar o RITMO para a conta não ser marcada.
#   1. REGISTRO por MÁQUINA (PROCESSOS TEMP/flow_img_paredes.json, escrita atômica): hora + conta + processo de cada parede de CONTA
#      (a que sobreviveu ao 1º degrau, limpar dados do site + recarregar, que continua igual).
#   2. RESFRIAMENTO: >= FLOW_RESFRIAR_PAREDES (2) paredes em FLOW_RESFRIAR_JANELA_MIN (15) min nesta máquina → TODA geração de imagem
#      pausa FLOW_RESFRIAR_MIN (60) min antes da próxima conta. Os outros processos leem o mesmo arquivo antes de pegar conta. A pausa
#      corre SEM a trava da máquina e checa abortar() a cada passo.
#   3. DESCANSO: a conta que bateu a parede sai do rodízio de IMAGEM por FLOW_DESCANSO_CONTA_H (24) h (soma-se ao LIMITE.flag de 5 h,
#      que segue igual para quem mais lê a pasta da conta). Conta com parede nas últimas FLOW_REINCIDENTE_H (72) h vai para o FIM da fila.
#      Se TODAS estiverem fora por tempo e o descanso de parede estiver no meio → espera a primeira que volta (não derruba o título).
#   Só o pool de IMAGEM (flow_img); contas de VÍDEO não leem este arquivo. FLOW_RESFRIAR=0 desliga tudo (comportamento de 25/set).
POOL_IMG = "flow_img"
_PAREDES_ARQ = None                 # DOCGERAL: caminho do registro; None = dados/flow_contas/_flow_img_paredes.json
_agora = time.time                  # relógio e sono trocáveis (testes simulam as horas sem esperar)
_dormir = time.sleep
_RESFRIAR_PASSO_S = 5.0             # passo das esperas: abortar() é checado a cada passo
_RESFRIAR_LOG_S = 300.0             # "ainda em pausa" no log a cada ~5 min
_PAREDES_GUARDA_S = 7 * 24 * 3600   # o registro guarda 7 dias de paredes


def resfriar_ligado() -> bool:
    return str(os.environ.get("FLOW_RESFRIAR", "1")).strip().lower() not in ("0", "false", "nao", "não", "off", "no")


def _env_num(nome: str, padrao: float) -> float:
    try:
        v = float(str(os.environ.get(nome, "")).strip().replace(",", "."))
        return v if v >= 0 else padrao
    except ValueError:
        return padrao


def _cfg_resfriar() -> dict:
    return {"paredes": max(1, int(_env_num("FLOW_RESFRIAR_PAREDES", 2))), "janela_s": _env_num("FLOW_RESFRIAR_JANELA_MIN", 15) * 60,
            # 26/set 20h: "nunca deve pausar completamente a geração de imagens" → pausa geral da máquina DESLIGADA (0); >0 liga
            "pausa_s": _env_num("FLOW_RESFRIAR_MIN", 0) * 60, "descanso_s": _env_num("FLOW_DESCANSO_CONTA_H", 24) * 3600,
            "reincidente_s": _env_num("FLOW_REINCIDENTE_H", 72) * 3600}


def _paredes_path():
    global _PAREDES_ARQ
    if _PAREDES_ARQ is None:
        from pathlib import Path as _P
        _PAREDES_ARQ = _P(CT.RAIZ) / "_flow_img_paredes.json"   # DOCGERAL: junto das contas do estúdio
    return _PAREDES_ARQ


def _hhmm(ts: float) -> str:
    return time.strftime("%d/%m %H:%M", time.localtime(ts))


def _ler_paredes() -> dict:
    """{"paredes": [...]} — arquivo ausente = vazio; corrompido = guardado ao lado (.corrompido_<ts>) e recomeça vazio. Nunca levanta."""
    alvo = _paredes_path(); raw = None
    for _ in range(5):
        try:
            with open(str(alvo), "rb") as f: raw = f.read()
            break
        except FileNotFoundError:
            return {"paredes": []}
        except OSError:
            time.sleep(0.05)   # Windows: o arquivo está sendo trocado neste instante por outro processo
    if raw is None:
        return {"paredes": []}
    try:
        d = json.loads(raw.decode("utf-8") or "{}")
        if not isinstance(d, dict) or not isinstance(d.get("paredes", []), list): raise ValueError("formato inesperado")
    except ValueError:
        try: os.replace(str(alvo), f"{alvo}.corrompido_{int(time.time())}")
        except OSError: pass
        return {"paredes": []}
    d["paredes"] = [p for p in d.get("paredes", []) if isinstance(p, dict) and isinstance(p.get("ts"), (int, float)) and str(p.get("conta") or "")]
    return d


def _gravar_paredes(d: dict) -> bool:
    alvo = _paredes_path()
    try:
        alvo.parent.mkdir(parents=True, exist_ok=True)
        tmp = alvo.with_name(f"{alvo.name}.{os.getpid()}.tmp")
        with io.open(str(tmp), "w", encoding="utf-8") as f: json.dump(d, f, ensure_ascii=False, indent=1)
        for _ in range(40):
            try: os.replace(str(tmp), str(alvo)); return True
            except PermissionError: time.sleep(0.05)   # outro processo lendo neste instante (Windows)
        try: os.remove(str(tmp))
        except OSError: pass
    except Exception:
        pass
    return False


def _paredes_img(d: dict, agora: float) -> list:
    """Só o pool de IMAGEM e nada 'do futuro' (relógio torto não pode criar pausa eterna)."""
    return sorted((p for p in d.get("paredes", []) if p.get("pool", POOL_IMG) == POOL_IMG and p["ts"] <= agora + 60), key=lambda p: p["ts"])


def _resfriamento(d: dict, agora: float) -> Tuple[float, str]:
    """(fim da pausa, motivo). Pausa = FLOW_RESFRIAR_MIN depois da parede que completou N paredes dentro da janela."""
    c = _cfg_resfriar(); ps = _paredes_img(d, agora); ate, mot = 0.0, ""
    if c["pausa_s"] <= 0: return 0.0, ""   # padrão (26/set 20h): a máquina NUNCA pausa; a conta com parede só vai para o fim da fila
    for i, p in enumerate(ps):
        jan = [q for q in ps[: i + 1] if p["ts"] - q["ts"] <= c["janela_s"]]
        if len(jan) >= c["paredes"] and p["ts"] + c["pausa_s"] > ate:
            ate = p["ts"] + c["pausa_s"]
            mot = (f"{len(jan)} paredes de conta em {max(1, round((p['ts'] - jan[0]['ts']) / 60))} min nesta máquina ("
                   + ", ".join(f"{q['conta']} às {time.strftime('%H:%M', time.localtime(q['ts']))}" for q in jan) + ")")
    return ate, mot


def descanso_ate(conta: str, d: Optional[dict] = None, agora: Optional[float] = None) -> float:
    """Epoch em que a conta volta ao rodízio de IMAGEM (0 = não está descansando por parede)."""
    if not resfriar_ligado(): return 0.0
    agora = _agora() if agora is None else agora; d = _ler_paredes() if d is None else d
    ts = [p["ts"] for p in _paredes_img(d, agora) if str(p.get("conta")) == str(conta)]
    return (max(ts) + _cfg_resfriar()["descanso_s"]) if ts else 0.0


def _paredes_recentes(conta: str, d: dict, agora: float) -> int:
    jan = _cfg_resfriar()["reincidente_s"]
    return sum(1 for p in _paredes_img(d, agora) if str(p.get("conta")) == str(conta) and agora - p["ts"] <= jan) if jan > 0 else 0


def _processo() -> str:
    try:
        import sys
        return " ".join([os.path.basename(str(sys.argv[0] or "?"))] + [str(a) for a in sys.argv[1:]])[:160]
    except Exception:
        return "?"


def registrar_parede(conta: str, callback=None) -> None:
    """Anota a parede de CONTA (hora + conta + processo) no registro da máquina e avisa descanso/resfriamento. Nunca levanta."""
    if not resfriar_ligado(): return
    try:
        agora = _agora(); c = _cfg_resfriar(); d = _ler_paredes()
        d["paredes"] = [p for p in d["paredes"] if agora - p["ts"] <= _PAREDES_GUARDA_S]
        d["paredes"].append({"ts": round(agora, 1), "quando": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(agora)), "conta": str(conta),
                             "pool": POOL_IMG, "pid": os.getpid(), "processo": _processo()})
        ate, mot = _resfriamento(d, agora)
        d["_leia"] = ("Paredes 'atividade incomum' de CONTA do Flow (imagem) nesta máquina — gerador_flow.registrar_parede. Apagar este "
                      "arquivo libera o descanso das contas e a pausa da máquina. Chaves: FLOW_RESFRIAR, FLOW_RESFRIAR_PAREDES, "
                      "FLOW_RESFRIAR_JANELA_MIN, FLOW_RESFRIAR_MIN, FLOW_DESCANSO_CONTA_H, FLOW_REINCIDENTE_H.")
        d["resumo"] = {"gravado": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(agora)),
                       "resfriar_ate": _hhmm(ate) if ate > agora else "", "resfriar_motivo": mot if ate > agora else "",
                       "descanso_ate": {k: _hhmm(v) for k in sorted({str(p["conta"]) for p in d["paredes"]})
                                        for v in [descanso_ate(k, d, agora)] if v > agora},
                       "regra": f"{c['paredes']} paredes em {c['janela_s'] / 60:g} min = pausa de {c['pausa_s'] / 60:g} min; "
                                f"conta com parede descansa {c['descanso_s'] / 3600:g} h; reincidente ({c['reincidente_s'] / 3600:g} h) vai para o fim da fila"}
        if not _gravar_paredes(d): _log(callback, f"   [flow] (registro de paredes {_paredes_path().name} não gravado — sigo)")
        dsc = descanso_ate(str(conta), d, agora)
        if dsc > agora: _log(callback, f"   [flow] conta {conta}: fora do rodízio de IMAGEM até {_hhmm(dsc)} (descanso de parede, {c['descanso_s'] / 3600:g} h)")
        if ate > agora: _log(callback, f"   [flow] RESFRIAMENTO da máquina: {mot} — toda geração de imagem pausa até {_hhmm(ate)} (não passo para a próxima conta agora)")
    except Exception as e:
        _log(callback, f"   [flow] (registro de parede falhou: {str(e)[:80]} — sigo)")


def resfriamento_ativo() -> Tuple[float, str]:
    """(fim, motivo) se a máquina está em pausa agora; (0, '') se não (ou desligado)."""
    if not resfriar_ligado(): return 0.0, ""
    agora = _agora(); ate, mot = _resfriamento(_ler_paredes(), agora)
    return (ate, mot) if ate > agora else (0.0, "")


def esperar_resfriamento(callback=None, abortar=None, ao_esperar=None) -> bool:
    """Se a máquina está em RESFRIAMENTO, espera o fim (log a cada ~5 min; abortar() a cada passo). `ao_esperar` roda UMA vez antes
    da 1ª espera (quem chama solta a trava da máquina ali). True = pode seguir; False = abortar pediu parada durante a pausa."""
    if not resfriar_ligado(): return True
    avisou = None; esperou = False
    while True:
        agora = _agora(); ate, mot = _resfriamento(_ler_paredes(), agora)
        if ate <= agora:
            if esperou: _log(callback, "   [flow] resfriamento cumprido — volto a gerar imagem")
            return True
        if abortar and abortar():
            _log(callback, "   [flow] ⏸ Parar pedido durante o resfriamento — saio sem gerar")
            return False
        if not esperou and ao_esperar:
            try: ao_esperar()
            except Exception: pass
        esperou = True
        if avisou is None or agora - avisou >= _RESFRIAR_LOG_S:
            _log(callback, f"   [flow] RESFRIAMENTO da máquina: {mot} — nenhuma conta gera imagem até {_hhmm(ate)} "
                           f"(faltam {max(1, round((ate - agora) / 60))} min; é o RITMO, não a conta)")
            avisou = agora
        _dormir(max(0.01, min(_RESFRIAR_PASSO_S, ate - agora)))


def _descanso_estrito() -> bool:
    """FLOW_DESCANSO_ESTRITO=1: descanso de parede TIRA a conta e, sem nenhuma, espera a 1ª que volta. Padrão (26/set 20h):
    desligado — o descanso só ordena; com todas descansando usa a que volta primeiro; a geração de imagem nunca para."""
    return str(os.environ.get("FLOW_DESCANSO_ESTRITO", "0")).strip().lower() in ("1", "sim", "on", "true", "yes")


def _escolher_conta(excluir, callback=None):
    """CT.escolher do pool de IMAGEM + descanso de parede (fim da fila) + reincidente (fim da fila). Desligado = CT.escolher puro."""
    excl = set(excluir)
    if not resfriar_ligado(): return CT.escolher(POOL_IMG, excluir=excl)
    agora = _agora(); d = _ler_paredes(); cands: list = []; fora: dict = {}; raiz_fora: dict = {}
    while len(cands) + len(fora) < 64:
        r = CT.escolher(POOL_IMG, excluir=excl | set(fora) | {x.name for x in cands})
        if r is None: break
        ate = descanso_ate(r.name, d, agora)
        if ate > agora: fora[r.name] = ate; raiz_fora[r.name] = r
        else: cands.append(r)
    if fora: _log(callback, "   [flow] em descanso de parede (fim da fila de imagem): " + ", ".join(f"{k} até {_hhmm(v)}" for k, v in sorted(fora.items())))
    if not cands:
        if not fora or _descanso_estrito(): return None
        nome = min(fora, key=lambda k: fora[k])   # 26/set 20h: nunca parar — usa a que volta primeiro (parede mais antiga)
        _log(callback, f"   [flow] só restam contas em descanso de parede — uso a {nome} (a que voltaria primeiro, {_hhmm(fora[nome])}) "
                       "para não parar a geração de imagem")
        return raiz_fora[nome]
    ordem = sorted(cands, key=lambda r: _paredes_recentes(r.name, d, agora))   # estável: empate mantém a ordem do CT.escolher
    if ordem[0] is not cands[0]:
        h = _cfg_resfriar()["reincidente_s"] / 3600
        rein = [r.name for r in cands if _paredes_recentes(r.name, d, agora)]
        _log(callback, f"   [flow] conta {ordem[0].name} primeiro — {', '.join(rein)} bateram parede nas últimas {h:g} h e vão para o fim da fila")
    return ordem[0]


def _esperar_conta_que_volta(usadas: set, callback=None, abortar=None, ao_esperar=None) -> bool:
    """Sem conta livre. Se as contas de imagem estão fora por TEMPO (LIMITE.flag ou descanso de parede) e o descanso de parede está no
    meio, espera a PRIMEIRA que volta — o descanso nunca derruba o título (lição de 03/set: castigo longo derrubou o plano B).
    True = voltou conta (sai de `usadas`, o laço escolhe de novo); False = nada a esperar (caminho antigo: GPT/stock) ou abortar()."""
    if not resfriar_ligado() or not _descanso_estrito(): return False   # 26/set 20h: padrão nunca espera (caminho antigo: GPT/stock)
    inicio = None; avisou = None
    while True:
        agora = _agora(); d = _ler_paredes(); voltas: dict = {}; por_parede = False; livres = 0
        for r in CT.listar(POOL_IMG):
            try:
                if not CT.tem_login(r, POOL_IMG) or (r / "RELOGAR.flag").exists(): continue   # login é com o aluno: não volta sozinha
                lim = CT.limite_ate(r); dsc = descanso_ate(r.name, d, agora)
            except Exception:
                continue
            if max(lim, dsc) > agora:
                voltas[r.name] = (max(lim, dsc), "parede" if dsc >= lim else "limite")
                por_parede = por_parede or dsc > agora
            else:
                livres += 1   # livre por tempo (usada neste lote, em uso por outro, Chrome caído…): não é "todas descansando"
        if inicio is None:
            if not voltas or not por_parede or livres: return False
            inicio = set(voltas)
            if ao_esperar:
                try: ao_esperar()
                except Exception: pass
        voltou = inicio - set(voltas)
        if voltou or livres:   # voltou do descanso — ou apareceu conta livre no meio da espera (ex.: relogada pelo aluno)
            usadas.difference_update(voltou)
            _log(callback, f"   [flow] conta(s) {', '.join(sorted(voltou))} voltaram do descanso — sigo gerando" if voltou
                 else "   [flow] apareceu conta de imagem livre durante a espera — sigo gerando")
            return True
        if not voltas:
            return True
        if abortar and abortar():
            _log(callback, "   [flow] ⏸ Parar pedido enquanto as contas descansavam — saio sem gerar")
            return False
        nome, (ts, _) = min(voltas.items(), key=lambda kv: kv[1][0])
        if avisou is None or agora - avisou >= _RESFRIAR_LOG_S:
            _log(callback, "   [flow] TODAS as contas de imagem estão descansando (" + ", ".join(f"{k} até {_hhmm(v[0])} [{v[1]}]" for k, v in sorted(voltas.items()))
                 + f") — espero a conta {nome} voltar às {_hhmm(ts)} (não derrubo o título; Parar interrompe)")
            avisou = agora
        _dormir(max(0.01, min(_RESFRIAR_PASSO_S, ts - agora)))


def gerar_lote(prompts: Dict[int, str], dst_por_idx: Dict[int, str], callback=None, fiscal=None, modelos=None, fechar_no_fim: bool = True, abortar=None) -> Dict[int, str]:
    """Orquestra contas + cascata de modelos: escolhe conta livre (app/contas), abre o Chrome dela, gera; 'cota' → próximo modelo;
    'incomum'/'login' → conta descansa (5 h / RELOGAR) e passa à próxima; 'mudo' → próximo modelo, depois próxima conta.
    26/set: 'incomum' também entra no registro da máquina (descanso de 24 h da conta; 2 em 15 min = pausa de 60 min de TODA a máquina,
    feita sem a trava e com abortar()); todas as contas descansando = espera a primeira que volta em vez de largar o título."""
    modelos = list(modelos or MODELOS); feitos: Dict[int, str] = {}; pend = dict(prompts); usadas = set(); recusados: set = set()
    if not esperar_resfriamento(callback, abortar):   # 26/set: máquina em RESFRIAMENTO (2 paredes de conta em 15 min) → espera sem a trava
        return feitos
    if not trava_maquina(callback, abortar):   # 25/set: 1 gerador de imagem por MÁQUINA (rajada dupla = 2 contas em parede em 6 min)
        _log(callback, "   [flow] abortado enquanto aguardava a trava da máquina"); return feitos
    try:
        contas = CT.listar("flow_img")
        if conf_ritmo()["paralelo"] and len(contas) > 1 and len(pend) > 1:   # 14/nov: the accounts send at the same time
            import threading
            k = min(len(contas), len(pend)); ids = sorted(pend)
            partes = [{i: pend[i] for i in ids[j::k]} for j in range(k)]
            _log(callback, f"   [flow] {k} contas ao mesmo tempo · {len(pend)} imagens divididas entre elas")
            ths = [threading.Thread(target=_gerar_lote_travado, args=(parte, dst_por_idx, callback, fiscal, list(modelos),
                                                                      fechar_no_fim, abortar, feitos, parte, usadas, recusados), daemon=True)
                   for parte in partes]
            for t in ths: t.start(); time.sleep(random.uniform(6.0, 12.0))   # 16/nov: the 2nd account starts a little later, like a person
            for t in ths: t.join()
            return feitos
        return _gerar_lote_travado(prompts, dst_por_idx, callback, fiscal, modelos, fechar_no_fim, abortar, feitos, pend, usadas, recusados)
    finally:
        soltar_trava_maquina()


def _gerar_lote_travado(prompts, dst_por_idx, callback, fiscal, modelos, fechar_no_fim, abortar, feitos, pend, usadas, recusados) -> Dict[int, str]:
    while pend and not (abortar and abortar()):
        solta = {"trava": False}
        def _soltar():   # as esperas longas correm SEM a trava da máquina (o outro processo entra, lê o registro e espera também)
            soltar_trava_maquina(); solta["trava"] = True
        if not esperar_resfriamento(callback, abortar, ao_esperar=_soltar): break   # 26/set: 2 paredes em 15 min → pausa ANTES da próxima conta
        if solta["trava"]:
            if not trava_maquina(callback, abortar): break
            continue   # reavalia (outra parede pode ter chegado de outro processo)
        root = _escolher_conta(usadas, callback)   # 26/set: conta em descanso de parede fica fora; reincidente vai para o fim
        if root is None:
            if _esperar_conta_que_volta(usadas, callback, abortar, ao_esperar=_soltar):   # todas descansando → espera a 1ª que volta
                if solta["trava"] and not trava_maquina(callback, abortar): break
                continue
            if abortar and abortar(): break
            _log(callback, f"   [flow] nenhuma conta livre (próxima libera {CT.proxima_liberacao('flow_img') or '?'}) — {len(pend)} imagem(ns) ficam para o próximo motor da fila"); break   # DOCGERAL: texto
        usadas.add(root.name)
        if not CT.travar_uso(root): continue
        pt = CT.porta("flow_img", root)
        modelos = _ordem_modelos(root, modelos, callback)   # 25/set: modelo MUDO na conta vai para o fim (MODELO_MUDO.flag da conta)
        try:
            if not CT.abrir_chrome(root, "flow_img", callback): continue
            time.sleep(3.0)   # a aba do Flow ainda está carregando quando a porta CDP responde
            reaberto = False
            for modelo in modelos:
                if not pend: break
                estado: dict = {}; _pulsar_trava_maquina()
                _log(callback, f"   [flow] conta {root.name} · modelo {modelo} · {len(pend)} imagem(ns)")
                got = gerar_imagens({i: pend[i] for i in pend}, dst_por_idx, porta=pt, callback=callback, fiscal=fiscal, modelo=modelo, recusados=recusados, estado=estado, abortar=abortar, conta_root=root)
                feitos.update(got); CT.contar_hoje(root, len(got))   # DOCGERAL: imagens do dia por conta (a tela mostra)
                for i in list(got) + [i for i in recusados if i in pend]: pend.pop(i, None)
                mot = estado.get("motivo", "ok")
                if mot == "parado": break
                if mot == "ok":
                    try: (root / "RELOGAR.flag").unlink()
                    except FileNotFoundError: pass
                if mot in ("incomum",):
                    CT.marcar_limite(root, DESCANSO_INCOMUM_H, "incomum")   # igual a antes (quem mais lê a pasta da conta vê as 5 h)
                    registrar_parede(root.name, callback)                   # 26/set: registro da máquina → descanso 24 h + resfriamento
                    break
                if mot == "cdp_morto" and pend and not reaberto:   # 25/set: a aba caiu (websocket fechado) antes do 3º mudo — reabro UMA vez e sigo no próximo modelo
                    reaberto = True
                    _log(callback, f"   [flow] conta {root.name}: conexão caiu depois de imagem(ns) muda(s) — reabro o Chrome e tento o próximo modelo")
                    try: CT.fechar_chrome(pt); time.sleep(2.0)
                    except Exception: pass
                    if CT.abrir_chrome(root, "flow_img", callback): time.sleep(3.0); continue
                    break
                if mot in ("login", "sem_chrome", "cdp_morto"):
                    if mot == "login": (root / "RELOGAR.flag").write_text(time.strftime("%Y-%m-%d %H:%M") + (" verificar" if _url_de_verificacao(pt) else " login"), encoding="utf-8")   # DOCGERAL: login x 2FA
                    break
                if mot in ("mudo", "modelo_errado", "modelo_ausente"): _anotar_mudo(root, modelo)   # 14/nov: a model the account
                # does not get (it stays on Nano Banana 2 Lite) goes to the end for 24 h: no 6 s lost on every batch                              # 25/set: da próxima vez este modelo vai para o fim
                if mot in ("cota", "mudo", "modelo_ausente", "modelo_errado"): continue   # próximo modelo
                if pend and mot == "ok": continue                                        # sobrou (timeouts): tenta o próximo modelo
            if pend and estado.get("motivo") in ("cota", "mudo"): CT.marcar_limite(root, DESCANSO_COTA_H, "cota")
        finally:
            CT.soltar_uso(root)
            if fechar_no_fim: CT.fechar_chrome(pt)
    return feitos
