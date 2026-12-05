# DOC GERAL, round 6 (Mac, 14/nov): animated 3D scenes drawn by the engine itself (free, no AI video credits):
#   K50 a route on the 3D globe - a plane, ship or car travels in an arc from one place to another, leaving a trail
#   K51 a giant 3D number counting up while the camera turns
#   K53 a 3D timeline - the camera travels down a corridor and the years come towards it
import json

import doc_pecas as P
from doc_pecas import A, W, H, cfg, fit, page, piece, rgba  # noqa: F401
from doc_pecas5 import _mundo

VEICULO = {   # silhouettes pointing to +x, about 120 px long, centred on (0, 0)
    "aviao": "M60 0 L36 -6 L10 -6 L-14 -40 L-26 -40 L-12 -6 L-40 -6 L-50 -18 L-58 -18 L-52 0 L-58 18 L-50 18 L-40 6 L-12 6 "
             "L-26 40 L-14 40 L10 6 L36 6 Z",
    "navio": "M62 0 L40 -16 L-52 -16 L-60 0 L-52 16 L40 16 Z M10 -10 L-30 -10 L-30 10 L10 10 Z",
    "carro": "M48 -18 L48 18 L-48 18 L-48 -18 Z M30 -14 L30 14 L8 14 L8 -14 Z",
}


@piece("K50", "Rota no globo 3D")
def k50(c):
    """The globe frames two places; a plane (ship, car) travels the arc between them, lifted off the surface, leaving a
    trail; the start pin is there from the beginning, the end pin lands when the vehicle arrives."""
    c = cfg(c, de=[-46.63, -23.55, "SÃO PAULO"], para=[-9.14, 38.72, "LISBOA"], veiculo="aviao", kicker="A ROTA")
    ac = P.AMBAR
    mundo = _mundo()
    terra = [r for rs in mundo.values() for r in rs]
    de, para = list(c["de"])[:3], list(c["para"])[:3]
    dados = json.dumps({"terra": terra, "a": [float(de[0]), float(de[1])], "b": [float(para[0]), float(para[1])],
                        "v": VEICULO.get(str(c.get("veiculo") or "aviao"), VEICULO["aviao"])}, separators=(",", ":"))
    nome = lambda x: str(x[2] if len(x) > 2 else "").upper()  # noqa: E731
    body = ("<div style='position:absolute;inset:0;background:radial-gradient(ellipse at 50% 45%,#0B1A2C 0%,#05080E 70%,#020306 100%)'></div>"
            "<canvas id='rota' width='1920' height='1080' style='position:absolute;inset:0'></canvas>"
            f"<div id='r-a' style='position:absolute;opacity:0;font-family:Cond;font-size:44px;color:#fff;text-shadow:0 3px 14px #000;z-index:5;"
            f"white-space:nowrap'>{nome(de)}</div>"
            f"<div id='r-b' style='position:absolute;opacity:0;font-family:Cond;font-size:44px;color:{ac};text-shadow:0 3px 14px #000;z-index:5;"
            f"white-space:nowrap'>{nome(para)}</div>"
            f"<div {A('rise', .1)} style='position:absolute;left:110px;top:90px;font-family:Cond;font-size:34px;letter-spacing:.24em;"
            f"color:{ac}'>{c['kicker']}</div>"
            f"<script>(function(){{const D={dados};const cv=document.getElementById('rota'),g=cv.getContext('2d');const AC='{ac}';"
            "const rad=Math.PI/180,la=document.getElementById('r-a'),lb=document.getElementById('r-b');"
            "function vec(lo,l){lo*=rad;l*=rad;return [Math.cos(l)*Math.cos(lo),Math.cos(l)*Math.sin(lo),Math.sin(l)]}"
            "function ll(v){const n=Math.hypot(v[0],v[1],v[2]);return [Math.atan2(v[1],v[0])/rad,Math.asin(v[2]/n)/rad]}"
            "const A=vec(D.a[0],D.a[1]),B=vec(D.b[0],D.b[1]);const om=Math.acos(Math.max(-1,Math.min(1,A[0]*B[0]+A[1]*B[1]+A[2]*B[2])));"
            "function sl(p){if(om<1e-6)return A;const s=Math.sin(om),a=Math.sin((1-p)*om)/s,b=Math.sin(p*om)/s;return [a*A[0]+b*B[0],a*A[1]+b*B[1],a*A[2]+b*B[2]]}"
            "const M=ll(sl(.5));const E=p=>{p=Math.max(0,Math.min(1,p));return p<.5?2*p*p:1-Math.pow(-2*p+2,2)/2};"
            "function proj(l0,f0,R,cx,cy){const s0=Math.sin(f0*rad),c0=Math.cos(f0*rad);return function(lo,lt,h){h=h||1;"
            "const l=(lo-l0)*rad,f=lt*rad,cf=Math.cos(f);const x=cf*Math.sin(l),y=c0*Math.sin(f)-s0*cf*Math.cos(l),z=s0*Math.sin(f)+c0*cf*Math.cos(l);"
            "return [cx+R*x*h,cy-R*y*h,z]}}"
            "(window.EXTRA=window.EXTRA||[]).push(function(t){"
            "const a=E(t/1.4),Rf=Math.max(380,Math.min(1900,300/Math.max(.12,Math.sin(Math.min(1.3,om/2+.18)))));"
            "const R=320+(Rf-320)*a,l0=M[0]+50*(1-a),f0=M[1]*a+10*(1-a),cx=960,cy=560;g.clearRect(0,0,1920,1080);"
            "const gl=g.createRadialGradient(cx,cy,R*.9,cx,cy,R*1.16);gl.addColorStop(0,'rgba(80,160,255,.3)');gl.addColorStop(1,'rgba(80,160,255,0)');"
            "g.fillStyle=gl;g.beginPath();g.arc(cx,cy,R*1.16,0,7);g.fill();"
            "const oc=g.createRadialGradient(cx-R*.35,cy-R*.35,R*.1,cx,cy,R);oc.addColorStop(0,'#1F4F7A');oc.addColorStop(1,'#0A1B2E');"
            "g.fillStyle=oc;g.beginPath();g.arc(cx,cy,R,0,7);g.fill();const P=proj(l0,f0,R,cx,cy);"
            "g.save();g.beginPath();g.arc(cx,cy,R,0,7);g.clip();g.beginPath();for(const r of D.terra){let on=false;for(const q of r){const p=P(q[0],q[1]);"
            "if(p[2]<0){on=false;continue}if(!on){g.moveTo(p[0],p[1]);on=true}else g.lineTo(p[0],p[1])}}g.fillStyle='#2C3A2E';g.fill();"
            "g.strokeStyle='rgba(255,255,255,.16)';g.lineWidth=1;g.stroke();g.restore();"
            "const pr=E((t-1.5)/2.6);"   # the trip
            "function pt(p){const v=ll(sl(p));return P(v[0],v[1],1+.07*Math.sin(Math.PI*p))}"
            "if(pr>0){g.beginPath();for(let k=0;k<=60;k++){const q=pt(pr*k/60);k?g.lineTo(q[0],q[1]):g.moveTo(q[0],q[1])}"
            "g.strokeStyle=AC;g.lineWidth=5;g.setLineDash([16,12]);g.stroke();g.setLineDash([])}"
            "const pa=P(D.a[0],D.a[1]),pb=P(D.b[0],D.b[1]);"
            "function pino(p,o){if(o<=0||p[2]<0)return;g.globalAlpha=o;g.fillStyle=AC;g.strokeStyle='#fff';g.lineWidth=4;"
            "g.beginPath();g.arc(p[0],p[1],12,0,7);g.fill();g.stroke();g.globalAlpha=1}"
            "const oa=Math.min(1,Math.max(0,(t-1.0)/.4)),ob=Math.min(1,Math.max(0,(pr-.97)/.03));pino(pa,oa);pino(pb,ob);"
            "la.style.opacity=oa;la.style.left=(pa[0]+22)+'px';la.style.top=(pa[1]-26)+'px';"
            "lb.style.opacity=ob;lb.style.left=(pb[0]+22)+'px';lb.style.top=(pb[1]-26)+'px';"
            "if(pr>0&&pr<1){const q=pt(pr),q2=pt(Math.min(1,pr+.01));const ang=Math.atan2(q2[1]-q[1],q2[0]-q[0]);"
            "g.save();g.translate(q[0],q[1]+16);g.rotate(ang);g.fillStyle='rgba(0,0,0,.35)';g.fill(new Path2D(D.v));g.restore();"
            "g.save();g.translate(q[0],q[1]);g.rotate(ang);g.fillStyle='#fff';g.strokeStyle=AC;g.lineWidth=3;const pv=new Path2D(D.v);"
            "g.fill(pv);g.stroke(pv);g.restore()}"
            "});})();</script>")
    return page(body, exit=False)


@piece("K51", "Contador 3D gigante")
def k51(c):
    """A giant number in 3D relief counts up while the camera turns around it; the label above, the detail below."""
    c = cfg(c, kicker="VEÍCULOS EMPLACADOS EM 2026", value="2.410.505", sub="ATÉ OUTUBRO")
    from doc_pecas4 import _num
    ac = P.AMBAR
    val = str(c["value"])
    s = fit(val, 1500, 300, "Cond", floor=120)
    relevo = ",".join(f"0 {k * 2}px 0 {rgba(ac, max(.15, .9 - k * .07))}" for k in range(1, 12)) + ",0 30px 40px rgba(0,0,0,.7)"
    n = _num(val)
    conta = (f"{A('count', .3, 2.0, to=n[1], pre=n[0] or None, suf=n[2] or None)}" if n and n[1] >= 10 else f"{A('pop2', .3, .5)}")
    body = ("<div style='position:absolute;inset:0;background:radial-gradient(ellipse at 50% 45%,#2B323B 0%,#11151B 70%,#07090C 100%)'></div>"
            "<div style='position:absolute;inset:0;perspective:1200px'><div id='n3' style='position:absolute;inset:0;transform-style:preserve-3d;"
            "display:flex;flex-direction:column;align-items:center;justify-content:center'>"
            f"<div style='font-family:Cond;font-size:36px;letter-spacing:.3em;color:{ac};transform:translateZ(80px)'>{c['kicker']}</div>"
            f"<div {conta} style='font-family:Cond;font-size:{s}px;line-height:1;color:#fff;text-shadow:{relevo};margin:10px 0'>{val}</div>"
            + (f"<div style='font-family:Cond;font-size:32px;letter-spacing:.22em;color:rgba(255,255,255,.7);transform:translateZ(60px)'>"
               f"{c['sub']}</div>" if c.get("sub") else "")
            + "</div></div>"
            "<script>(window.EXTRA=window.EXTRA||[]).push(function(t){const e=document.getElementById('n3');if(!e)return;"
            "const u=Math.min(1,t/5),q=1-Math.pow(1-Math.min(1,t/1.2),3);"
            "e.style.transform='translateZ('+(-500+500*q)+'px) rotateX('+(16-12*u).toFixed(2)+'deg) rotateY('+(-22+30*u).toFixed(2)+'deg)';"
            "e.style.opacity=Math.min(1,t/.35).toFixed(3)});</script>")
    return page(body, exit=False)


@piece("K53", "Linha do tempo 3D")
def k53(c):
    """The camera travels down a dark corridor; each year comes towards it on its own card, lit in the accent as it passes."""
    c = cfg(c, kicker="COMO CHEGAMOS AQUI", itens=[["2020", "Pandemia trava as fábricas"], ["2023", "Os elétricos chegam"],
                                                     ["2026", "Recorde de vendas"]])
    ac = P.AMBAR
    itens = [(str(a), str(b)) for a, b in (c.get("itens") or [])[:5]]
    passo = 900
    cards = ""
    for k, (ano, txt) in enumerate(itens):
        lado = -1 if k % 2 == 0 else 1
        cards += (f"<div class='t3' data-z='{-k * passo}' style='position:absolute;left:{960 + lado * 260 - 330:.0f}px;top:330px;width:660px;"
                  f"transform:translateZ({-k * passo}px) rotateY({-lado * 18}deg);transform-style:preserve-3d'>"
                  f"<div style='background:rgba(18,21,25,.9);border-left:10px solid {ac};padding:26px 34px;box-shadow:0 40px 80px -30px #000'>"
                  f"<div style='font-family:Cond;font-size:120px;line-height:1;color:{ac}'>{ano}</div>"
                  f"<div style='font-family:Sans;font-size:{fit(txt, 580, 44)}px;line-height:1.15;color:#fff;margin-top:8px'>{txt}</div></div></div>")
    total = max(1, len(itens) - 1) * passo
    body = ("<div style='position:absolute;inset:0;background:radial-gradient(ellipse at 50% 40%,#1E242C 0%,#0A0D11 75%)'></div>"
            f"<div {A('rise', .1)} style='position:absolute;left:0;width:{W}px;top:90px;text-align:center;font-family:Cond;font-size:34px;"
            f"letter-spacing:.3em;color:{ac};z-index:5'>{c['kicker']}</div>"
            "<div style='position:absolute;inset:0;perspective:1100px;perspective-origin:50% 40%'>"
            "<div id='tl3' style='position:absolute;inset:0;transform-style:preserve-3d'>"
            f"<div style='position:absolute;left:940px;top:700px;width:40px;height:{total + 3000}px;transform-origin:top;"
            f"transform:rotateX(90deg) translateY(-400px);background:linear-gradient(180deg,{ac},{rgba(ac, 0)})'></div>"
            + cards + "</div></div>"
            f"<script>(window.EXTRA=window.EXTRA||[]).push(function(t){{const e=document.getElementById('tl3');if(!e)return;"
            f"const D=(window.PLAN&&window.PLAN.dur)||6,u=Math.max(0,Math.min(1,(t-.4)/Math.max(1,D-1.4))),q=u<.5?2*u*u:1-Math.pow(-2*u+2,2)/2;"
            f"e.style.transform='translateZ('+(q*{total}+200).toFixed(1)+'px)';"
            "document.querySelectorAll('.t3').forEach(function(c){const z=+c.dataset.z+q*" + str(total) + "+200;"
            "c.style.opacity=(z>700?Math.max(0,1-(z-700)/300):Math.min(1,(z+2600)/1200)).toFixed(3)})});</script>")
    return page(body, exit=False)
