# DOC GERAL, round 5 (Mac, 14/nov): 3D pieces - the camera moves INTO the scene. Plain browser 3D (canvas math and CSS 3D
# transforms), drawn frame by frame by the same runtime (window.EXTRA), so the render stays exact and repeatable.
#   K47 3D globe that turns and dives to the place · K48 3D bars with the camera orbiting · K49 photo floating in 3D depth
import json
import math

import doc_pecas as P
from doc_pecas import A, W, H, cfg, fit, page, photo_full, pic, piece, rgba  # noqa: F401

_GLOBO = {}


def _mundo(passo=.55):
    """Every country's outline as [[lon, lat], ...] rings, thinned once (the same world file as the flat map K19)."""
    if passo not in _GLOBO:
        import vitrine_mapa as VM
        out = {}
        for cid, cc in VM._topo().items():
            rs = []
            for ring in cc["rings"]:
                t = VM._thin(ring, passo)
                if t and len(t) > 2:
                    rs.append([[round(a, 2), round(b, 2)] for a, b in t])
            if rs:
                out[cid] = rs
        _GLOBO[passo] = out
    return _GLOBO[passo]


@piece("K47", "Globo 3D até o lugar")
def k47(c):
    """The Earth in space turns to the place and the camera dives to it; its country lights up and the pin lands."""
    c = cfg(c, lon=-54.62, lat=-20.47, name="CAMPO GRANDE", sub="MATO GROSSO DO SUL", hot=["br"])
    import vitrine_mapa as VM
    mundo = _mundo()
    hot_ids = {VM.ISO[x] for x in (c.get("hot") or []) if x in VM.ISO}
    terra = [r for cid, rs in mundo.items() if cid not in hot_ids for r in rs]
    quente = [r for cid, rs in mundo.items() if cid in hot_ids for r in rs]
    lon, lat = float(c["lon"]), float(c["lat"])
    ac = P.AMBAR
    nome = str(c["name"]).upper()
    dados = json.dumps({"terra": terra, "quente": quente, "lon": lon, "lat": lat}, separators=(",", ":"))
    body = ("<div style='position:absolute;inset:0;background:radial-gradient(ellipse at 50% 45%,#0B1A2C 0%,#05080E 70%,#020306 100%)'></div>"
            "<canvas id='globo' width='1920' height='1080' style='position:absolute;inset:0'></canvas>"
            f"<div id='g-pino' style='position:absolute;left:{W // 2 - 16}px;top:{H // 2 - 16}px;width:32px;height:32px;border-radius:50%;"
            f"background:{ac};border:5px solid #fff;box-shadow:0 0 0 12px {rgba(ac, .25)},0 6px 18px rgba(0,0,0,.6);opacity:0;z-index:5'></div>"
            f"<div id='g-nome' style='position:absolute;left:{W // 2 + 40}px;top:{H // 2 - 64}px;opacity:0;z-index:6'>"
            f"<div style='font-family:Cond;font-size:{fit(nome, 760, 88, 'Cond')}px;line-height:1;color:#fff;text-shadow:0 4px 18px rgba(0,0,0,.8)'>{nome}</div>"
            + (f"<div style='font-family:Cond;font-size:28px;letter-spacing:.22em;color:{ac};margin-top:6px;text-shadow:0 2px 10px #000'>"
               f"{str(c['sub']).upper()}</div>" if c.get("sub") else "")
            + "</div>"
            f"<script>(function(){{const D={dados};const cv=document.getElementById('globo'),g=cv.getContext('2d');"
            f"const AC='{ac}';const rad=Math.PI/180;"
            "const pino=document.getElementById('g-pino'),nm=document.getElementById('g-nome');"
            "function E(p){p=Math.max(0,Math.min(1,p));return p<.5?4*p*p*p:1-Math.pow(-2*p+2,3)/2}"
            "function proj(l0,f0,R,cx,cy){const s0=Math.sin(f0*rad),c0=Math.cos(f0*rad);return function(lo,la){"
            "const l=(lo-l0)*rad,f=la*rad,cf=Math.cos(f);const x=cf*Math.sin(l),y=c0*Math.sin(f)-s0*cf*Math.cos(l),"
            "z=s0*Math.sin(f)+c0*cf*Math.cos(l);return [cx+R*x,cy-R*y,z]}}"
            "function aneis(P,rs,fill,stroke,lw){g.beginPath();for(const r of rs){let on=false;for(const q of r){const p=P(q[0],q[1]);"
            "if(p[2]<0){on=false;continue}if(!on){g.moveTo(p[0],p[1]);on=true}else g.lineTo(p[0],p[1])}}"
            "if(fill){g.fillStyle=fill;g.fill()}if(stroke){g.strokeStyle=stroke;g.lineWidth=lw;g.stroke()}}"
            "(window.EXTRA=window.EXTRA||[]).push(function(t){"
            "const a=E(t/2.2),b=E((t-1.7)/2.0);"
            "const l0=D.lon+75*(1-a),f0=D.lat*.35+(D.lat*.65)*a+12*(1-a);"
            "const R=330+(2600-330)*b*b+(80*a),cx=960,cy=540;"
            "g.clearRect(0,0,1920,1080);"
            "const gl=g.createRadialGradient(cx,cy,R*.9,cx,cy,R*1.18);gl.addColorStop(0,'rgba(80,160,255,.35)');gl.addColorStop(1,'rgba(80,160,255,0)');"
            "g.fillStyle=gl;g.beginPath();g.arc(cx,cy,R*1.18,0,7);g.fill();"
            "const oc=g.createRadialGradient(cx-R*.35,cy-R*.35,R*.1,cx,cy,R);oc.addColorStop(0,'#1F4F7A');oc.addColorStop(1,'#0A1B2E');"
            "g.fillStyle=oc;g.beginPath();g.arc(cx,cy,R,0,7);g.fill();"
            "g.save();g.beginPath();g.arc(cx,cy,R,0,7);g.clip();const P=proj(l0,f0,R,cx,cy);"
            "g.strokeStyle='rgba(255,255,255,.07)';g.lineWidth=1;for(let lo=-180;lo<180;lo+=15){g.beginPath();let on=false;"
            "for(let la=-90;la<=90;la+=3){const p=P(lo,la);if(p[2]<0){on=false;continue}if(!on){g.moveTo(p[0],p[1]);on=true}else g.lineTo(p[0],p[1])}g.stroke()}"
            "aneis(P,D.terra,'#2C3A2E','rgba(255,255,255,.18)',1);"
            "const h=Math.max(0,Math.min(1,(t-2.2)/.6));aneis(P,D.quente,'rgba('+parseInt(AC.slice(1,3),16)+','+parseInt(AC.slice(3,5),16)+','"
            "+parseInt(AC.slice(5,7),16)+','+(.25+.45*h)+')',AC,2);"
            "const sh=g.createRadialGradient(cx+R*.3,cy+R*.3,R*.2,cx,cy,R*1.02);sh.addColorStop(0,'rgba(0,0,0,0)');sh.addColorStop(1,'rgba(0,0,0,.55)');"
            "g.fillStyle=sh;g.fillRect(0,0,1920,1080);g.restore();"
            "const k=Math.max(0,Math.min(1,(t-3.0)/.35)),q=1-Math.pow(1-k,3);"
            "pino.style.opacity=k?1:0;pino.style.transform='scale('+(q*1.0+(k<1?.4*(1-q):0)).toFixed(3)+')';"
            "const m=Math.max(0,Math.min(1,(t-3.25)/.5));nm.style.opacity=m;nm.style.transform='translateX('+((1-m)*-40).toFixed(1)+'px)'});"
            "})();</script>")
    return page(body, exit=False)


@piece("K48", "Barras 3D")
def k48(c):
    """Bars as 3D blocks rising from a floor while the camera turns around them; the first one in the accent."""
    c = cfg(c, kicker="OS MAIS VENDIDOS", barras=[["STRADA", "142.291"], ["POLO", "94.123"], ["ARGO", "80.401"]])
    from doc_pecas4 import _num
    ac = P.AMBAR
    itens = [(str(a), str(b)) for a, b in (c.get("barras") or [])[:5]]
    vals = [(_num(b) or ("", 0, ""))[1] for _, b in itens]
    mx = max(vals + [1])
    n = max(1, len(itens))
    larg, gap = 150, 110
    total = n * larg + (n - 1) * gap
    blocos = ""
    for k, ((rot, txt), v) in enumerate(zip(itens, vals)):
        x = -total / 2 + k * (larg + gap)
        frente = f"linear-gradient(180deg,{ac},{rgba(ac, .75)})" if k == 0 else "linear-gradient(180deg,#9AA3AD,#5F6873)"
        lado = rgba(ac, .55) if k == 0 else "#3F464F"
        topo = f"color-mix(in srgb,{ac} 55%,#ffffff)" if k == 0 else "#C4CBD2"
        blocos += (f"<div class='b3' data-h='{max(30, 460 * v / mx):.0f}' data-k='{k}' style='position:absolute;left:{x:.0f}px;bottom:0;"
                   f"width:{larg}px;height:1px;transform-style:preserve-3d'>"
                   f"<div style='position:absolute;inset:0;background:{frente}'></div>"
                   f"<div style='position:absolute;top:0;right:0;width:{larg}px;height:100%;background:{lado};transform-origin:right;"
                   f"transform:rotateY(-90deg)'></div>"
                   f"<div class='b3t' style='position:absolute;left:0;top:0;width:{larg}px;height:{larg}px;background:{topo};"
                   f"transform-origin:top;transform:rotateX(90deg)'></div>"
                   f"<div class='b3v' style='position:absolute;left:-60px;right:-60px;top:-118px;text-align:center;font-family:Cond;"
                   f"font-size:{fit(txt, larg + 110, 60, 'Cond')}px;color:#fff;transform:translateZ({larg / 2:.0f}px)'>{txt}</div>"
                   f"<div style='position:absolute;left:-60px;right:-60px;bottom:-56px;text-align:center;font-family:Cond;font-size:28px;"
                   f"letter-spacing:.14em;color:rgba(255,255,255,.75);transform:translateZ({larg / 2:.0f}px)'>{rot}</div></div>")
    body = ("<div style='position:absolute;inset:0;background:radial-gradient(ellipse at 50% 30%,#2B323B 0%,#141820 70%,#0B0D11 100%)'></div>"
            f"<div {A('rise', .1)} style='position:absolute;left:0;width:{W}px;top:110px;text-align:center;font-family:Cond;font-size:34px;"
            f"letter-spacing:.3em;color:{ac}'>{c['kicker']}</div>"
            "<div style='position:absolute;left:0;top:0;width:1920px;height:1080px;perspective:1700px;perspective-origin:50% 30%'>"
            "<div id='cena3' style='position:absolute;left:960px;top:820px;width:0;height:0;transform-style:preserve-3d'>"
            "<div style='position:absolute;left:-900px;top:-900px;width:1800px;height:1800px;transform:rotateX(90deg);"
            "background-image:linear-gradient(rgba(255,255,255,.08) 1px,transparent 1px),linear-gradient(90deg,rgba(255,255,255,.08) 1px,"
            "transparent 1px);background-size:90px 90px;-webkit-mask-image:radial-gradient(circle,#000 30%,transparent 70%)'></div>"
            + blocos + "</div></div>"
            "<script>(window.EXTRA=window.EXTRA||[]).push(function(t){const E=p=>{p=Math.max(0,Math.min(1,p));return 1-Math.pow(1-p,3)};"
            "const c=document.getElementById('cena3');if(!c)return;const u=Math.min(1,t/5);"
            "c.style.transform='rotateX('+(-16-6*u).toFixed(2)+'deg) rotateY('+(-34+30*u).toFixed(2)+'deg)';"
            "document.querySelectorAll('.b3').forEach(function(b){const k=+b.dataset.k,h=+b.dataset.h*E((t-.5-k*.35)/1.1);"
            "b.style.height=Math.max(1,h).toFixed(1)+'px';const v=b.querySelector('.b3v');if(v)v.style.opacity=h>20?Math.min(1,(h-20)/60):0})});</script>")
    return page(body, exit=False)


@piece("K49", "Foto em 3D com profundidade")
def k49(c):
    """The photo floats in 3D space: the camera comes closer and turns a little, two other prints wait further back, and
    the title rides on a layer nearer to the viewer (parallax)."""
    c = cfg(c, img="doc_giza", img2="doc_giza", img3="doc_giza", kicker="BELÉM · PARÁ", title="O PREÇO DESPENCOU")
    ac = P.AMBAR
    t = str(c["title"]).upper()

    def card(nome, w, h, z, x, y, extra=""):
        return (f"<div class='c3' data-z='{z}' style='position:absolute;left:{x - w / 2:.0f}px;top:{y - h / 2:.0f}px;width:{w}px;"
                f"height:{h}px;transform:translateZ({z}px);background:#F4F1EA;padding:10px;box-shadow:0 50px 90px -30px rgba(0,0,0,.9){extra}'>"
                f"<img src='{pic(nome)}' style='width:100%;height:100%;object-fit:cover;display:block'></div>")
    body = ("<div style='position:absolute;inset:0;background:radial-gradient(ellipse at 50% 40%,#232A33 0%,#10141A 70%,#07090C 100%)'></div>"
            "<div style='position:absolute;inset:0;perspective:1400px;perspective-origin:50% 45%'>"
            "<div id='cena3f' style='position:absolute;inset:0;transform-style:preserve-3d'>"
            + card(c.get("img3") or c["img"], 620, 400, -700, 120, 250) + card(c.get("img2") or c["img"], 660, 420, -500, 1820, 820)
            + card(c["img"], 1040, 640, 0, 960, 520)
            + f"<div style='position:absolute;left:0;width:{W}px;top:820px;text-align:center;transform:translateZ(260px)'>"
              f"<div style='font-family:Cond;font-size:30px;letter-spacing:.3em;color:{ac};text-shadow:0 2px 10px #000'>{c['kicker']}</div>"
              f"<div style='font-family:Cond;font-size:{fit(t, 1300, 110, 'Cond')}px;line-height:1;color:#fff;margin-top:6px;"
              f"text-shadow:0 8px 30px rgba(0,0,0,.85)'>{t}</div></div>"
            + "</div></div>"
            "<script>(window.EXTRA=window.EXTRA||[]).push(function(t){const c=document.getElementById('cena3f');if(!c)return;"
            "const u=Math.min(1,t/6),e=1-Math.pow(1-Math.min(1,t/1.2),3);"
            "c.style.transform='translateZ('+(-420+300*u+120*e).toFixed(1)+'px) rotateY('+(14-20*u).toFixed(2)+'deg) rotateX('+(5-6*u).toFixed(2)+'deg)';"
            "c.style.opacity=Math.min(1,t/.4).toFixed(3)});</script>")
    return page(body, exit=False)
