"""K90 · CENA SOB MEDIDA (Mac, 14/nov) - the video's OWN motion design.

The presets (K1-K77) are a fixed menu: good, but the same piece serves every subject. The reference the student brought
(a Pepsi story "made with Claude") is a custom scene for every sentence, in the brand's colours, with a recurring motif and
a visual metaphor for each idea (two glasses filling, bottle caps raining with the number 349, a stamp on a document...).

So, once per video, Claude (the art director) reads the whole narration and builds a KIT (diretor.kit_visual):
  identidade = the video's palette and motif;
  componentes = 8-12 animated scene components written as small HTML/CSS/JS, each with typed params.
The plan then uses K90 = {"comp": "<component>", <params>} beside the presets. The engine draws it frame by frame exactly
like every other piece (window.EXTRA hook, t in seconds).

Safety: the kit is DATA checked here - forbidden words (network, eval, timers, storage, external URLs), a size cap, the JS
checked by node, the page under a CSP with no network. A broken component never breaks a block: the call is wrapped and an
unknown component falls back to a big-text card made from its params.
"""
import html as _html
import json
import os
import re
import subprocess
import tempfile

import doc_pecas as P
from doc_pecas import cfg, page, piece, pic

PROIBIDO = re.compile(r"fetch|XMLHttpRequest|WebSocket|EventSource|import\s*\(|\beval\b|(?-i:(?<![\w.])Function)\s*\(|require\s*\(|"
                      r"localStorage|sessionStorage|indexedDB|document\.cookie|window\.open|location\s*[.=]|navigator|postMessage|"
                      r"Worker\s*\(|<script|<iframe|<link|<meta|<object|<embed|@import|https?:|//[a-z0-9-]+\.[a-z]|"
                      r"setTimeout|setInterval|requestAnimationFrame|Date\.now|new\s+Date|performance\.now|Math\.random",
                      re.I)
TIPOS = ("texto", "numero", "img", "lista")
MAX_COMP = 6000                      # characters of html + css + js per component
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
_KIT = {"path": None, "mtime": None, "d": None}


def kit():
    """The current video's kit (DG_KIT = its path), cached; None without one."""
    p = os.environ.get("DG_KIT") or ""
    if not p or not os.path.exists(p):
        return None
    m = os.path.getmtime(p)
    if _KIT["path"] != p or _KIT["mtime"] != m:
        try:
            _KIT.update(path=p, mtime=m, d=json.loads(open(p, encoding="utf-8").read()))
        except (OSError, ValueError):
            _KIT.update(path=p, mtime=m, d=None)
    return _KIT["d"]


def _js_ok(js):
    """node --check of the component's body wrapped as a function; '' = fine."""
    f = tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8")
    f.write("(function(t,D,R,P,U){\n" + js + "\n});")
    f.close()
    try:
        r = subprocess.run(["node", "--check", f.name], capture_output=True, text=True, timeout=20)
        return "" if r.returncode == 0 else (r.stderr.strip().splitlines() or ["erro"])[-1][:160]
    except (OSError, subprocess.SubprocessError):
        return ""                                    # no node here: the page's try/catch is the guard
    finally:
        os.unlink(f.name)


def limpa_kit(k):
    """The kit Claude sent, checked. -> (kit, problems per component). A component with a problem is left out."""
    k = k if isinstance(k, dict) else {}
    idt = k.get("identidade") if isinstance(k.get("identidade"), dict) else {}
    padrao = {"bg": "#0B0F1A", "acc": "#E63946", "acc2": "#2F6FED", "txt": "#F4F1EA", "papel": "#EFE6D2"}
    ident = {c: (str(idt.get(c)) if HEX.match(str(idt.get(c) or "")) else v) for c, v in padrao.items()}
    ident["motivo"] = str(idt.get("motivo") or "")[:200]
    comps, probs = {}, {}
    for nome, c in list((k.get("componentes") or {}).items())[:14]:
        nome = re.sub(r"[^a-z0-9_]", "", str(nome).lower())[:40]
        if not nome or not isinstance(c, dict):
            continue
        h, s, j = (str(c.get(x) or "") for x in ("html", "css", "js"))
        tudo = h + s + j
        params = {re.sub(r"[^a-zA-Z0-9_]", "", str(p))[:30]: (str(t) if str(t) in TIPOS else "texto")
                  for p, t in (c.get("params") or {}).items()} if isinstance(c.get("params"), dict) else {}
        if not h.strip():
            probs[nome] = "sem html"
        elif len(tudo) > MAX_COMP:
            probs[nome] = f"grande demais ({len(tudo)} caracteres)"
        elif PROIBIDO.search(tudo):
            probs[nome] = f"usa algo proibido ({PROIBIDO.search(tudo).group(0)})"
        else:
            erro = _js_ok(j) if j.strip() else ""
            if erro:
                probs[nome] = "JS com erro: " + erro
        if nome in probs:
            continue
        comps[nome] = {"desc": str(c.get("desc") or "")[:240], "params": params,
                       "exemplo": c.get("exemplo") if isinstance(c.get("exemplo"), dict) else {},
                       "html": h, "css": s, "js": j}
    return {"identidade": ident, "componentes": comps}, probs


def dica(k=None):
    """The kit as a line of the director's catalogue."""
    k = k or kit()
    if not k or not k.get("componentes"):
        return ""
    lin = "; ".join(f"{n} ({c['desc']}) params {json.dumps(c['params'], ensure_ascii=False)}" for n, c in k["componentes"].items())
    return ("THIS VIDEO'S OWN MOTION DESIGN, made by the art director for THIS narration (motif: "
            f"{k['identidade'].get('motivo') or '-'}). c = {{\"comp\": \"<name>\", <its params>}}; texto/numero params "
            "come from THIS block's words (numbers exactly as spoken), img params take \"@<subject id>\", lista params "
            "are arrays of 2-6 short strings. USE THEM GENEROUSLY: for every metaphor, every strong moment, every number, "
            "date, person or chapter turn they express better than a preset. Components: " + lin)


def limpa_cena(c):
    """K90 content checked against the kit. -> (content, missing)."""
    c = c if isinstance(c, dict) else {}
    k = kit()
    nome = str(c.get("comp") or "")
    if not k or nome not in (k.get("componentes") or {}):
        return {"comp": nome}, [f"componente '{nome}' não existe no kit deste vídeo"]
    out, falta = {"comp": nome}, []
    for p, tipo in k["componentes"][nome]["params"].items():
        v = c.get(p)
        if v in (None, "", []):
            falta.append(p)
            continue
        if tipo == "numero":
            try:
                v = float(str(v).replace(",", ".")) if not isinstance(v, (int, float)) else v
            except ValueError:
                falta.append(p)
                continue
        elif tipo == "lista":
            v = [str(x)[:60] for x in (v if isinstance(v, list) else [v])][:8]
        else:
            v = str(v)[:160]
        out[p] = v
    return out, falta


U_JS = """const U={clamp:(x,a,b)=>Math.max(a,Math.min(b,x)),lerp:(a,b,x)=>a+(b-a)*x,
ease:x=>{x=Math.max(0,Math.min(1,x));return x<.5?4*x*x*x:1-Math.pow(-2*x+2,3)/2},
prog:(t0,d)=>U.ease((T-t0)/Math.max(.01,d)),
rand:s=>{const x=Math.sin(s*12.9898+78.233)*43758.5453;return x-Math.floor(x)},
num:(n,dec)=>{dec=dec||0;const t=Number(n).toFixed(dec);const p=t.split('.');p[0]=p[0].replace(/\\B(?=(\\d{3})+(?!\\d))/g,SEPM);return p.join(SEPD)},
diz:w=>{const nm=s=>String(s).toLowerCase().normalize('NFD').replace(/[\\u0300-\\u036f]/g,'').replace(/[^a-z0-9]/g,'');
  const a=nm(w),L=(window.PLAN&&window.PLAN.words)||[];for(const x of L){if(nm(x[0])===a)return x[1]}return null}};"""


def _escapa(v):
    return _html.escape(str(v), quote=True)


@piece("K90", "Cena sob medida")
def k90(c):
    """One component of the video's own kit, filled with this block's params, drawn frame by frame."""
    c = cfg(c, comp="")
    k = kit() or {}
    comp = (k.get("componentes") or {}).get(str(c.get("comp") or ""))
    ident = k.get("identidade") or {}
    vars_ = ";".join(f"--{x}:{ident.get(x, v)}" for x, v in (("bg", "#0B0F1A"), ("acc", "#E63946"), ("acc2", "#2F6FED"),
                                                              ("txt", "#F4F1EA"), ("papel", "#EFE6D2")))
    if not comp:                                       # never an empty screen: the params as a big statement
        txt = next((str(v) for kk, v in c.items() if kk != "comp" and isinstance(v, str) and not v.startswith("@")), "")
        s = P.fit(txt.upper() or " ", 1500, 260, "Sans", floor=70)
        body = (f"<div style='position:absolute;inset:0;{vars_};background:radial-gradient(ellipse at 50% 45%,#1d2433,#07090e 75%)'></div>"
                f"<div {P.A('rise', .1, .7)} style='position:absolute;left:0;width:1920px;top:400px;text-align:center;"
                f"font-family:Sans;font-size:{s}px;color:#fff'>{_escapa(txt.upper())}</div>")
        return page(body, exit=False)
    params = {}
    h = comp["html"]
    for p, tipo in comp["params"].items():
        v = c.get(p)
        if tipo == "img":
            v = pic(str(v)) if v else ""
            h = h.replace("{{" + p + "}}", str(v))
        elif tipo == "lista":
            v = v if isinstance(v, list) else ([] if v is None else [v])
            h = h.replace("{{" + p + "}}", _escapa(" · ".join(map(str, v))))
        else:
            h = h.replace("{{" + p + "}}", _escapa("" if v is None else v))
        params[p] = v
    h = re.sub(r"\{\{[a-zA-Z0-9_]+\}\}", "", h)
    lang = (os.environ.get("CADERNO_LANG") or "en")[:2]
    sepm, sepd = (",", ".") if lang in P.PONTO_DECIMAL else (".", ",")
    js = comp["js"]
    body = (f"<div style='position:absolute;inset:0;{vars_};background:var(--bg)'></div>"
            f"<style>#x{{{vars_};color:var(--txt);font-family:Sans}}{comp['css']}</style>"
            f"<div id='x' style='position:absolute;inset:0'>{h}</div>"
            "<script>(function(){let T=0;const SEPM=" + json.dumps(sepm) + ",SEPD=" + json.dumps(sepd) + ";" + U_JS
            + "const P=" + json.dumps(params, ensure_ascii=False) + ";const R=document.getElementById('x');"
            "let F=null;try{F=function(t,D,R,P,U){\n" + js + "\n}}catch(e){}"
            "(window.EXTRA=window.EXTRA||[]).push(function(t){T=t;const D=(window.PLAN&&window.PLAN.dur)||6;"
            "if(F){try{F(t,D,R,P,U)}catch(e){}}});})();</script>")
    out = page(body, exit=False)
    return out.replace("<head>", "<head><meta http-equiv='Content-Security-Policy' content=\"connect-src 'none'; "
                                 "frame-src 'none'; worker-src 'none'\">", 1)
