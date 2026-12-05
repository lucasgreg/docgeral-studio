# DOC GERAL, the 3D scene engine (Mac, 14/nov): K60 "Cena 3D animada". The director writes a tiny recipe (JSON) and this
# builds the scene locally with three.js (assets/js/three.min.js, MIT) in the same Chromium that renders the video:
#   {"objeto": aviao|helicoptero|carro|tanque|navio|foguete|missil|moeda, "acao": decolar|passar|orbitar|cair|explodir|
#    atirar|subir, "ambiente": ceu|pista|deserto|cidade|mar|espaco, "camera": orbita|segue|baixa|fixa, "texto": "..."}
# Low-poly models are built from code (no downloads, no licences). Fire, smoke, sparks and debris are particles. Every frame
# is a pure function of the time (window.EXTRA), so the render is exact. The matching sounds (sfx_lib: explosao, tiro,
# turbina, foguete, motor) land on their frames.
import json

import base
import doc_pecas as P
from doc_pecas import A, W, cfg, fit, page, piece, url  # noqa: F401

OBJETOS = ("aviao", "helicoptero", "carro", "tanque", "navio", "foguete", "missil", "moeda")
ACOES = ("decolar", "passar", "orbitar", "cair", "explodir", "atirar", "subir")
AMBIENTES = ("ceu", "pista", "deserto", "cidade", "mar", "espaco")
CAMERAS = ("orbita", "segue", "baixa", "fixa")
CEU = {"ceu": ("#5B8DC9", "#DCE8F2"), "pista": ("#E58A4E", "#F6D3A0"), "deserto": ("#C98A4B", "#F3D9A6"),
       "cidade": ("#2A3445", "#6B7A90"), "mar": ("#4C86C6", "#CFE3F2"), "espaco": ("#020308", "#0B1020")}


def receita(c):
    """The recipe, cleaned: unknown words fall back to a sensible scene instead of failing."""
    o = str(c.get("objeto") or "aviao").lower()
    a = str(c.get("acao") or "orbitar").lower()
    amb = str(c.get("ambiente") or "").lower()
    o = o if o in OBJETOS else "aviao"
    a = a if a in ACOES else "orbitar"
    if a == "decolar" and o not in ("aviao", "helicoptero"):
        a = "passar"
    if a == "subir" and o not in ("foguete", "missil", "helicoptero"):
        a = "orbitar"
    if amb not in AMBIENTES:
        amb = {"aviao": "pista" if a == "decolar" else "ceu", "navio": "mar", "foguete": "deserto", "tanque": "deserto",
               "carro": "cidade"}.get(o, "ceu")
    cam = str(c.get("camera") or "").lower()
    cam = cam if cam in CAMERAS else ("segue" if a in ("decolar", "passar", "subir") else "orbita")
    return {"objeto": o, "acao": a, "ambiente": amb, "camera": cam, "texto": str(c.get("texto") or "")[:60]}


def sons(r, dur):
    """[(t, sound)] of the recipe on this block's timeline (the same fractions the scene uses)."""
    o, a = r["objeto"], r["acao"]
    out = []
    if o in ("aviao", "missil"):
        out.append((.1, "turbina"))
    elif o in ("foguete",):
        out.append((.1, "foguete"))
    elif o in ("carro", "tanque"):
        out.append((.1, "motor"))
    elif o == "helicoptero":
        out.append((.1, "helice"))
    if a == "atirar":
        out += [(dur * .35, "tiro"), (dur * .55, "explosao")]
    elif a in ("explodir",):
        out.append((dur * .45, "explosao"))
    elif a == "cair":
        out.append((dur * .62, "explosao"))
    return out


RUNTIME = r"""
(function(){
const R=__RECEITA__, AC=new THREE.Color('__AC__');
const cv=document.getElementById('c3d');
const rd=new THREE.WebGLRenderer({canvas:cv,antialias:true,alpha:true,preserveDrawingBuffer:true});
rd.setSize(1920,1080,false);rd.setPixelRatio(1);rd.outputEncoding=THREE.sRGBEncoding;rd.toneMapping=THREE.ACESFilmicToneMapping;
rd.toneMappingExposure=.82;rd.shadowMap.enabled=true;rd.shadowMap.type=THREE.PCFSoftShadowMap;
const sc=new THREE.Scene(), cam=new THREE.PerspectiveCamera(45,16/9,.1,6000);
sc.fog=new THREE.Fog(new THREE.Color(R.ambiente==='espaco'?'#020308':'__FOG__'),R.ambiente==='espaco'?2000:420,R.ambiente==='espaco'?5000:2200);
sc.add(new THREE.HemisphereLight(0xffffff,0x445566,R.ambiente==='espaco'?.25:.5));
const sol=new THREE.DirectionalLight(0xfff1dd,R.ambiente==='espaco'?1.6:1.25);sol.position.set(120,200,90);sol.castShadow=true;
sol.shadow.mapSize.set(1024,1024);const sc2=sol.shadow.camera;sc2.left=-120;sc2.right=120;sc2.top=120;sc2.bottom=-120;sc2.far=600;sc.add(sol);
let seed=7;const rnd=()=>{seed=(seed*16807)%2147483647;return (seed-1)/2147483646};
const M=(c,o)=>new THREE.MeshStandardMaterial(Object.assign({color:c,roughness:.55,metalness:.15,flatShading:true},o||{}));
function box(w,h,d,m){const x=new THREE.Mesh(new THREE.BoxGeometry(w,h,d),m);x.castShadow=x.receiveShadow=true;return x}
function cyl(r1,r2,h,m,s){const x=new THREE.Mesh(new THREE.CylinderGeometry(r1,r2,h,s||14),m);x.castShadow=true;return x}
// ── the ground of each place
if(R.ambiente!=='ceu'&&R.ambiente!=='espaco'){
  const cor={pista:'#465F37',deserto:'#9E6A35',cidade:'#30353D',mar:'#174C7A'}[R.ambiente];
  const g=new THREE.Mesh(new THREE.PlaneGeometry(4000,4000,R.ambiente==='mar'?120:1,R.ambiente==='mar'?120:1),
    M(cor,{roughness:R.ambiente==='mar'?.25:.95,metalness:R.ambiente==='mar'?.3:0}));
  g.rotation.x=-Math.PI/2;g.receiveShadow=true;sc.add(g);window.__chao=g;
  if(R.ambiente==='pista'){const p=box(600,.2,26,M('#2B2D31',{roughness:.9}));p.position.set(150,.1,0);sc.add(p);
    for(let k=0;k<30;k++){const f=box(10,.25,1.2,M('#EDEDED'));f.position.set(-140+k*20,.15,0);sc.add(f)}}
  if(R.ambiente==='cidade'){for(let k=0;k<160;k++){const h=8+rnd()*70,b=box(10+rnd()*12,h,10+rnd()*12,M(['#55606E','#6B7686','#47505C','#7C8797'][k%4]));
    const ang=rnd()*6.28,rr=170+rnd()*420;b.position.set(Math.cos(ang)*rr,h/2,Math.sin(ang)*rr);sc.add(b)}}
  if(R.ambiente==='deserto'){for(let k=0;k<40;k++){const r=new THREE.Mesh(new THREE.DodecahedronGeometry(2+rnd()*7),M('#A8794A'));
    r.position.set((rnd()-.5)*600,1,(rnd()-.5)*600);r.castShadow=true;sc.add(r)}}
}
if(R.ambiente==='ceu'||R.ambiente==='mar'||R.ambiente==='pista'){for(let k=0;k<26;k++){const n=new THREE.Group();
  for(let j=0;j<5;j++){const s=new THREE.Mesh(new THREE.IcosahedronGeometry(8+rnd()*10,1),M('#FFFFFF',{roughness:1,transparent:true,opacity:.92}));
  s.position.set(j*10-20,rnd()*6,rnd()*8);n.add(s)}n.position.set((rnd()-.5)*1400,90+rnd()*160,(rnd()-.5)*1400);sc.add(n)}}
if(R.ambiente==='espaco'){const gq=new THREE.BufferGeometry(),pts=[];for(let k=0;k<2500;k++)pts.push((rnd()-.5)*4000,(rnd()-.5)*4000,(rnd()-.5)*4000);
  gq.setAttribute('position',new THREE.Float32BufferAttribute(pts,3));sc.add(new THREE.Points(gq,new THREE.PointsMaterial({color:0xffffff,size:2.2})))}
// ── the models (low-poly, built from code; +X is forward)
function aviao(){const g=new THREE.Group(),b=M('#E9ECEF'),a=M('#'+AC.getHexString());
  const f=cyl(2.2,1.6,24,b,16);f.rotation.z=Math.PI/2;g.add(f);const n=new THREE.Mesh(new THREE.ConeGeometry(2.2,5,16),b);n.rotation.z=-Math.PI/2;n.position.x=14.5;g.add(n);
  const w=box(9,.5,30,b);w.position.set(1,-.6,0);g.add(w);const t=box(3.5,.4,11,b);t.position.set(-11,.4,0);g.add(t);
  const v=box(4,6,.4,a);v.position.set(-11,3.4,0);g.add(v);for(const z of[-7,7]){const e=cyl(1,1,4.5,M('#9AA3AD'),12);e.rotation.z=Math.PI/2;e.position.set(2,-1.8,z);g.add(e)}
  const s=box(14,.6,4.6,a);s.position.set(2,-.2,0);s.scale.set(1,.5,1);g.add(s);g.userData.fogo=[-13,0,0];return g}
function helicoptero(){const g=new THREE.Group(),b=M('#3F5B3A'),k=M('#20262B');const c=new THREE.Mesh(new THREE.SphereGeometry(4,16,12),b);c.scale.set(1.5,1,1);g.add(c);
  const cauda=box(14,1.2,1.2,b);cauda.position.x=-11;g.add(cauda);const r=new THREE.Group();for(let i=0;i<4;i++){const p=box(26,.25,1.2,k);p.rotation.y=i*Math.PI/4;r.add(p)}
  r.position.y=4.6;g.add(r);g.userData.rotor=r;for(const z of[-3,3]){const e=box(10,.4,.4,k);e.position.set(0,-4.2,z);g.add(e)}return g}
function carro(){const g=new THREE.Group(),a=M('#'+AC.getHexString(),{metalness:.4}),k=M('#15181C');const c=box(9,2.2,4.4,a);c.position.y=2;g.add(c);
  const t=box(5,1.8,3.9,M('#1C2530',{metalness:.6,roughness:.2}));t.position.set(-.5,3.9,0);g.add(t);for(const x of[-2.9,2.9])for(const z of[-2.2,2.2]){
  const r=cyl(1.1,1.1,.8,k,16);r.rotation.x=Math.PI/2;r.position.set(x,1.1,z);g.add(r)}return g}
function tanque(){const g=new THREE.Group(),b=M('#5B6B3E'),k=M('#2B2F2A');const c=box(12,3,7,b);c.position.y=2.6;g.add(c);
  for(const z of[-3.8,3.8]){const e=box(13,2.4,1.6,k);e.position.set(0,1.4,z);g.add(e)}const tu=box(6,2.4,5,b);tu.position.set(-.5,5.2,0);g.add(tu);
  const ca=cyl(.45,.45,11,k,10);ca.rotation.z=Math.PI/2;ca.position.set(7.5,5.4,0);g.add(ca);g.userData.boca=[13,5.4,0];return g}
function navio(){const g=new THREE.Group(),b=M('#2E3A48'),w=M('#E3E6EA');const c=box(46,6,11,b);c.position.y=1;g.add(c);
  const p=new THREE.Mesh(new THREE.ConeGeometry(5.6,10,4),b);p.rotation.z=-Math.PI/2;p.rotation.x=Math.PI/4;p.position.set(27.5,1,0);g.add(p);
  const s=box(14,8,8,w);s.position.set(-8,8,0);g.add(s);const ch=cyl(1.8,2.2,7,M('#'+AC.getHexString()),12);ch.position.set(-6,15,0);g.add(ch);
  const ca=cyl(.5,.5,9,b,10);ca.rotation.z=Math.PI/2;ca.position.set(14,6,0);g.add(ca);g.userData.boca=[19,6,0];return g}
function foguete(){const g=new THREE.Group(),b=M('#EEF1F4'),a=M('#'+AC.getHexString());const c=cyl(2.4,2.4,26,b,18);c.position.y=13;g.add(c);
  const n=new THREE.Mesh(new THREE.ConeGeometry(2.4,7,18),a);n.position.y=29.5;g.add(n);for(let i=0;i<4;i++){const f=box(.4,6,4,a);
  f.position.set(Math.cos(i*Math.PI/2)*2.6,3,Math.sin(i*Math.PI/2)*2.6);f.rotation.y=-i*Math.PI/2;g.add(f)}g.userData.fogo=[0,-1,0];return g}
function missil(){const g=new THREE.Group(),b=M('#C9CED4'),a=M('#'+AC.getHexString());const c=cyl(.9,.9,14,b,12);c.rotation.z=Math.PI/2;g.add(c);
  const n=new THREE.Mesh(new THREE.ConeGeometry(.9,3,12),a);n.rotation.z=-Math.PI/2;n.position.x=8.5;g.add(n);for(let i=0;i<4;i++){const f=box(2.4,.2,2.4,a);
  f.position.x=-6;f.rotation.x=i*Math.PI/4;g.add(f)}g.userData.fogo=[-7.5,0,0];return g}
function moeda(){const g=new THREE.Group();const c=cyl(6,6,1.2,M('#E8B64A',{metalness:.9,roughness:.25}),40);c.rotation.x=Math.PI/2;g.add(c);return g}
const obj=({aviao,helicoptero,carro,tanque,navio,foguete,missil,moeda})[R.objeto]();sc.add(obj);
// ── particles: fire, smoke, sparks, debris (sprites from a drawn radial texture)
function tex(a,b){const c=document.createElement('canvas');c.width=c.height=128;const x=c.getContext('2d'),gr=x.createRadialGradient(64,64,0,64,64,64);
  gr.addColorStop(0,a);gr.addColorStop(.4,b);gr.addColorStop(1,'rgba(0,0,0,0)');x.fillStyle=gr;x.fillRect(0,0,128,128);const t=new THREE.CanvasTexture(c);return t}
const TF=tex('rgba(255,255,230,1)','rgba(255,140,30,.85)'),TS=tex('rgba(120,120,120,.9)','rgba(70,70,70,.5)');
function nuvem(n,tx,add){const ps=[];for(let i=0;i<n;i++){const m=new THREE.SpriteMaterial({map:tx,transparent:true,depthWrite:false,
  blending:add?THREE.AdditiveBlending:THREE.NormalBlending,opacity:0});const s=new THREE.Sprite(m);s.userData={v:[rnd()-.5,rnd()*.9+.1,rnd()-.5],k:rnd()};sc.add(s);ps.push(s)}return ps}
const BOOM={fogo:nuvem(110,TF,true),fumo:nuvem(70,TS,false),cacos:[]};
for(let i=0;i<40;i++){const d=box(.6+rnd()*1.4,.4+rnd(),.6+rnd()*1.4,M(i%2?'#2A2A2A':'#'+AC.getHexString()));d.visible=false;d.userData={v:[(rnd()-.5)*2,rnd()*1.6+.4,(rnd()-.5)*2],r:rnd()*8};sc.add(d);BOOM.cacos.push(d)}
const luz=new THREE.PointLight(0xffa040,0,400,2);sc.add(luz);
const RASTRO=nuvem(70,TS,false), CHAMA=nuvem(24,TF,true);
function explode(p,t0,t,esc){const d=t-t0;if(d<0){BOOM.fogo.concat(BOOM.fumo).forEach(s=>s.material.opacity=0);BOOM.cacos.forEach(c=>c.visible=false);luz.intensity=0;return 0}
  BOOM.fogo.forEach(s=>{const u=s.userData,q=1-Math.pow(1-Math.min(1,d/(.35+u.k*.6)),2);
    s.position.set(p[0]+u.v[0]*esc*34*q,p[1]+(u.v[1]-.2)*esc*26*q,p[2]+u.v[2]*esc*34*q);
    s.scale.setScalar(esc*(2.5+7*u.k+5*q));s.material.opacity=Math.max(0,(1-d/(.45+u.k*.75)))*(.6+.4*u.k)});
  BOOM.fumo.forEach(s=>{const u=s.userData,q=Math.min(1,d/(2.2+u.k*1.5));
    s.position.set(p[0]+u.v[0]*esc*30*q,p[1]+esc*(2+u.v[1]*30*q+8*q*q),p[2]+u.v[2]*esc*30*q);
    s.scale.setScalar(esc*(5+u.k*6+16*q));s.material.opacity=d<.15?0:Math.max(0,.62*(1-q))});
  BOOM.cacos.forEach(c=>{const u=c.userData;c.visible=d<3.5;c.position.set(p[0]+u.v[0]*esc*30*d,Math.max(.5,p[1]+u.v[1]*esc*30*d-14*d*d),p[2]+u.v[2]*esc*30*d);
    c.rotation.set(u.r*d,u.r*d*.7,0)});luz.position.set(p[0],p[1]+5,p[2]);luz.intensity=Math.max(0,8*(1-d/.7));return Math.max(0,1-d/.8)}
function rastro(pts,on){RASTRO.forEach((s,i)=>{const p=pts[i];if(!on||!p){s.material.opacity=0;return}s.position.set(p[0],p[1],p[2]);
  s.scale.setScalar(4+i*.25);s.material.opacity=Math.max(0,.55-i*.008)})}
function chama(p,on,esc){CHAMA.forEach((s,i)=>{if(!on){s.material.opacity=0;return}const u=s.userData;s.position.set(p[0]-u.k*esc*6,p[1]+(u.v[1]-.5)*esc*1.5,p[2]+u.v[2]*esc*1.5);
  s.scale.setScalar(esc*(2.5+u.k*3));s.material.opacity=.8*(1-u.k)})}
const hist=[];
(window.EXTRA=window.EXTRA||[]).push(function(t){
  const D=(window.PLAN&&window.PLAN.dur)||6, f=t/D, E=x=>{x=Math.max(0,Math.min(1,x));return x<.5?2*x*x:1-Math.pow(-2*x+2,2)/2};
  let x=0,y=0,z=0,rx=0,ry=0,rz=0,vis=true,shake=0,boom=0,alvo=null;
  const a=R.acao, o=R.objeto;
  if(obj.userData.rotor)obj.userData.rotor.rotation.y=t*22;
  if(window.__chao&&R.ambiente==='mar'){const ps=window.__chao.geometry.attributes.position;for(let i=0;i<ps.count;i++){ps.setZ(i,Math.sin(ps.getX(i)*.03+t*1.6)*1.4+Math.cos(ps.getY(i)*.025+t)*1.2)}ps.needsUpdate=true}
  if(a==='decolar'){const run=E(f/.55);x=-120+260*run+160*E((f-.5)/.5);y=(o==='aviao'?3.6:0)+70*Math.pow(Math.max(0,(f-.42)/.58),1.6);rz=f>.42?Math.min(.32,(f-.42)*1.4):0;
    if(o==='helicoptero'){x=0;y=4+90*E(f);rz=Math.sin(t*2)*.04}}
  else if(a==='passar'){x=-160+320*f;y=(o==='aviao'||o==='missil'||o==='helicoptero')?60:(o==='navio'?0:0);if(o==='moeda'){y=10;ry=t*3}}
  else if(a==='orbitar'){y=(o==='aviao'||o==='helicoptero'||o==='missil'||o==='moeda')?40+Math.sin(t*1.2)*2:(o==='navio'?0:0);
    if(o==='aviao'||o==='missil'){x=Math.cos(t*.5)*60;z=Math.sin(t*.5)*60;ry=-t*.5-Math.PI/2;rx=.35}if(o==='moeda'){ry=t*2.2}}
  else if(a==='subir'){y=E(f/.9)*260+(o==='foguete'?0:20);rz=o==='missil'?Math.PI/2.4:0;x=o==='missil'?E(f)*120:0}
  else if(a==='cair'){const q=Math.min(1,f/.62);x=-80+90*q;y=Math.max(0,120*(1-q*q))+4;rz=-.5*q;rx=.8*q;vis=f<.62;if(f>=.62){boom=explode([x,6,z],D*.62,t,1.6);shake=boom}}
  else if(a==='explodir'){y=(o==='aviao'||o==='helicoptero'||o==='missil'||o==='moeda')?40:(o==='navio'?1:0);ry=t*.3;vis=f<.45;boom=explode([0,y+6,0],D*.45,t,1.7);shake=boom}
  else if(a==='atirar'){ry=0;y=(o==='aviao'||o==='helicoptero')?50:0;const bo=obj.userData.boca||[14,y,0];alvo=[95,4,-18];
    const tt=D*.35,ti=D*.55;if(t>=tt&&t<ti){const q=(t-tt)/(ti-tt);chama([bo[0]+(alvo[0]-bo[0])*q,bo[1]+(alvo[1]-bo[1])*q+Math.sin(q*Math.PI)*10,bo[2]+(alvo[2]-bo[2])*q],true,.6)}
    else chama([0,0,0],false,1);boom=explode(alvo,ti,t,1.5);shake=Math.max(boom,t>=tt&&t<tt+.15?.6:0);
    const fl=document.getElementById('c3d-flash');if(fl)fl.style.opacity=(t>=tt&&t<tt+.08)?.55:0}
  obj.position.set(x,y,z);obj.rotation.set(rx,ry,rz);obj.visible=vis;
  // smoke trail behind what flies or launches
  const fo=obj.userData.fogo;if(fo&&(a==='decolar'||a==='subir'||a==='passar'||a==='orbitar')&&vis){const v=new THREE.Vector3(fo[0],fo[1],fo[2]).applyEuler(obj.rotation).add(obj.position);
    hist.length=0;for(let i=0;i<70;i++){const tb=t-i*.05;if(tb<0)break;hist.push([v.x-i*(a==='subir'?0:1.2),v.y-(a==='subir'?i*2.6:0),v.z])}
    rastro(hist,o==='foguete'||o==='missil'||(o==='aviao'&&a!=='orbitar'));chama([v.x,v.y,v.z],o==='foguete'||o==='missil',o==='foguete'?2.2:1)}
  else if(a!=='atirar'){rastro([],false);chama([0,0,0],false,1)}
  // camera
  const p=obj.position, d0=o==='navio'?120:(o==='moeda'?40:(o==='foguete'?110:70));let cx,cy,cz,lx=p.x,ly=p.y+3,lz=p.z;
  if(R.camera==='orbita'){const ang=t*.35+.6;cx=p.x+Math.cos(ang)*d0;cz=p.z+Math.sin(ang)*d0;cy=p.y+d0*.32}
  else if(R.camera==='segue'){cx=p.x-d0*.55;cy=p.y+d0*.22;cz=p.z+d0*.8}
  else if(R.camera==='baixa'){cx=p.x-d0*.4;cy=Math.max(2,p.y*.2+2);cz=p.z+d0*.7;ly=p.y+8}
  else{cx=40;cy=50;cz=d0*1.8;lx=p.x*.5;ly=p.y*.6+10;lz=0}
  if(a==='atirar'&&alvo){const tt=D*.55;if(t<tt){cx=p.x-26;cy=p.y+11;cz=p.z+34;lx=p.x+40;ly=p.y+5;lz=p.z-6}
    else{const u=Math.min(1,(t-tt)/.6);cx=p.x-26+40*u;cy=p.y+11+6*u;cz=p.z+34+30*u;lx=alvo[0];ly=alvo[1]+8;lz=alvo[2]}}
  if(a==='explodir'||a==='cair'){if(f>.4){cx=p.x-60;cz=p.z+110;cy=40}}
  const sh=shake*3.5;cam.position.set(cx+Math.sin(t*61)*sh,cy+Math.cos(t*47)*sh,cz);cam.lookAt(lx,ly,lz);
  rd.render(sc,cam);
});
})();
"""


@piece("K60", "Cena 3D animada")
def k60(c):
    """The 3D scene from the director's recipe (objeto, acao, ambiente, camera); its sounds land with it."""
    c = cfg(c, objeto="aviao", acao="decolar", ambiente="pista", camera="segue", texto="")
    r = receita(c)
    dur = float(((P.MODE.get("plan") or {}).get("dur")) or 6)
    ceu = CEU[r["ambiente"]]
    tres = url(base.ASSETS / "js" / "three.min.js")
    js = (RUNTIME.replace("__RECEITA__", json.dumps(r, ensure_ascii=False)).replace("__AC__", P.AMBAR)
          .replace("__FOG__", ceu[1]))
    som = "".join(f"<i {A('fade', round(t, 3), .1, sfx=n)} style='position:absolute;opacity:0'></i>" for t, n in sons(r, dur))
    rot = ""
    if r["texto"]:
        t = r["texto"].upper()
        rot = (f"<div {A('rise', .4)} style='position:absolute;left:0;width:{W}px;top:90px;text-align:center;font-family:Cond;"
               f"font-size:{fit(t, 1400, 64, 'Cond')}px;letter-spacing:.06em;color:#fff;text-shadow:0 4px 18px rgba(0,0,0,.7);z-index:5'>{t}</div>")
    body = (f"<div style='position:absolute;inset:0;background:linear-gradient(180deg,{ceu[0]} 0%,{ceu[1]} 100%)'></div>"
            "<canvas id='c3d' width='1920' height='1080' style='position:absolute;inset:0'></canvas>"
            "<div id='c3d-flash' style='position:absolute;inset:0;background:#fff;opacity:0;z-index:4;pointer-events:none'></div>"
            + rot + som + f"<script src='{tres}'></script><script>{js}</script>")
    return page(body, exit=False)


# ── K61 "Cena 3D livre" (Mac, 14/nov): the director BUILDS any scene from basic pieces - pure data, never code ──────────
FORMAS = ("caixa", "cilindro", "esfera", "cone", "toro", "plano")
MATS = ("fosco", "metal", "vidro", "madeira", "brilho", "pedra")
MOVS = ("mover", "girar", "girar_sempre", "subir", "cair", "orbitar", "pulsar", "sumir", "aparecer", "balancar")
EFEITOS = ("explosao", "fumaca", "fogo", "faiscas")
SONS3D = ("explosao", "tiro", "turbina", "foguete", "motor", "helice", "whoosh", "hit", "thud", "riser")
MAX_PECAS = 80
EXEMPLO_LIVRE = {
    "ambiente": "pista", "camera": {"modo": "segue", "alvo": "trem"}, "texto": "",
    "pecas": [
        {"id": "trem", "forma": "caixa", "tam": [0.1, 0.1, 0.1], "cor": "#000000", "pos": [-60, 0, 0]},
        {"id": "loco", "pai": "trem", "forma": "caixa", "tam": [14, 7, 6], "cor": "#8C1C13", "mat": "metal", "pos": [0, 5, 0]},
        {"id": "caldeira", "pai": "trem", "forma": "cilindro", "tam": [2.6, 10], "cor": "#2B2B2B", "mat": "metal", "pos": [9, 6, 0], "rot": [0, 0, 90]},
        {"id": "chamine", "pai": "trem", "forma": "cilindro", "tam": [0.9, 4], "cor": "#1B1B1B", "pos": [12, 10, 0]},
        {"id": "roda1", "pai": "trem", "forma": "cilindro", "tam": [2, 1], "cor": "#111111", "mat": "metal", "pos": [-4, 2, 3.3], "rot": [90, 0, 0]},
        {"id": "roda2", "pai": "trem", "forma": "cilindro", "tam": [2, 1], "cor": "#111111", "mat": "metal", "pos": [6, 2, 3.3], "rot": [90, 0, 0]},
        {"id": "vagao", "pai": "trem", "forma": "caixa", "tam": [16, 6, 6], "cor": "#C9A227", "mat": "madeira", "pos": [-17, 4.5, 0]}],
    "movimentos": [{"alvo": "trem", "tipo": "mover", "de": [-60, 0, 0], "para": [70, 0, 0], "ini": 0, "fim": 1},
                   {"alvo": "roda1", "tipo": "girar_sempre", "eixo": "y", "vel": -6},
                   {"alvo": "roda2", "tipo": "girar_sempre", "eixo": "y", "vel": -6}],
    "efeitos": [{"tipo": "fumaca", "em": "chamine"}],
    "sons": [{"som": "motor", "quando": 0.02}]}


def _num3(v, n=3, padrao=0.0):
    try:
        xs = [float(x) for x in (v if isinstance(v, (list, tuple)) else [v])][:n]
    except (TypeError, ValueError):
        xs = []
    return xs + [padrao] * (n - len(xs))


def limpa_livre(c):
    """The free scene, checked and cleaned: only known shapes, materials, moves, effects and sounds; numbers clamped.
    -> (scene, problems). A scene with no usable piece is a problem (the director gets it back / footage goes in)."""
    import re as _re
    probs = []
    pecas, ids = [], set()
    for p in (c.get("pecas") or [])[:MAX_PECAS]:
        if not isinstance(p, dict) or str(p.get("forma") or "").lower() not in FORMAS:
            continue
        pid = _re.sub(r"[^a-z0-9_]", "", str(p.get("id") or f"p{len(pecas)}").lower())[:24] or f"p{len(pecas)}"
        cor = str(p.get("cor") or "#9AA3AD")
        pecas.append({"id": pid, "forma": str(p["forma"]).lower(),
                      "tam": [max(.01, min(400.0, x)) if x else 0.0 for x in _num3(p.get("tam"), 3, 0)],   # 0 = "not given"
                      "cor": cor if _re.fullmatch(r"#[0-9A-Fa-f]{6}", cor) else "#9AA3AD",
                      "mat": str(p.get("mat") or "fosco").lower() if str(p.get("mat") or "fosco").lower() in MATS else "fosco",
                      "pos": [max(-800.0, min(800.0, x)) for x in _num3(p.get("pos"))],
                      "rot": [max(-720.0, min(720.0, x)) for x in _num3(p.get("rot"))],
                      "pai": _re.sub(r"[^a-z0-9_]", "", str(p.get("pai") or "").lower())[:24]})
        ids.add(pid)
    if not [p for p in pecas if p["tam"][0] > .2]:
        probs.append("a cena 3D não tem nenhuma peça visível")
    movs = []
    for m in (c.get("movimentos") or [])[:60]:
        if isinstance(m, dict) and str(m.get("tipo") or "").lower() in MOVS and str(m.get("alvo") or "").lower() in ids:
            movs.append({"alvo": str(m["alvo"]).lower(), "tipo": str(m["tipo"]).lower(), "eixo": str(m.get("eixo") or "y")[:1].lower(),
                         "de": _num3(m.get("de")), "para": _num3(m.get("para")), "centro": _num3(m.get("centro")),
                         "raio": max(0.0, min(500.0, _num3(m.get("raio"), 1, 30)[0])), "voltas": _num3(m.get("voltas"), 1, 1)[0],
                         "graus": _num3(m.get("graus"), 1, 360)[0], "vel": _num3(m.get("vel"), 1, 1)[0],
                         "altura": _num3(m.get("altura"), 1, 40)[0], "amp": _num3(m.get("amp"), 1, .15)[0],
                         "ini": max(0.0, min(1.0, _num3(m.get("ini"), 1, 0)[0])), "fim": max(0.0, min(1.0, _num3(m.get("fim"), 1, 1)[0]))})
    efs = []
    for e in (c.get("efeitos") or [])[:12]:
        if isinstance(e, dict) and str(e.get("tipo") or "").lower() in EFEITOS:
            em = e.get("em")
            efs.append({"tipo": str(e["tipo"]).lower(), "em": str(em).lower() if isinstance(em, str) and str(em).lower() in ids else None,
                        "pos": _num3(em) if isinstance(em, (list, tuple)) else [0, 0, 0],
                        "quando": max(0.0, min(1.0, _num3(e.get("quando"), 1, .5)[0])),
                        "escala": max(.2, min(4.0, _num3(e.get("escala"), 1, 1.4)[0]))})
    sons_ = [{"som": str(s.get("som")).lower(), "quando": max(0.0, min(1.0, _num3(s.get("quando"), 1, 0)[0]))}
             for s in (c.get("sons") or [])[:10] if isinstance(s, dict) and str(s.get("som") or "").lower() in SONS3D]
    for e in efs:                                       # an explosion always sounds
        if e["tipo"] == "explosao" and not any(s["som"] == "explosao" and abs(s["quando"] - e["quando"]) < .05 for s in sons_):
            sons_.append({"som": "explosao", "quando": e["quando"]})
    cam = c.get("camera") if isinstance(c.get("camera"), dict) else {"modo": str(c.get("camera") or "orbita")}
    modo = str(cam.get("modo") or "orbita").lower()
    amb = str(c.get("ambiente") or "ceu").lower()
    return ({"ambiente": amb if amb in AMBIENTES else "ceu", "texto": str(c.get("texto") or "")[:60],
             "camera": {"modo": modo if modo in CAMERAS else "orbita", "alvo": str(cam.get("alvo") or "").lower(),
                        "dist": _num3(cam.get("dist"), 1, 0)[0], "pos": _num3(cam.get("pos")) if cam.get("pos") else None},
             "pecas": pecas, "movimentos": movs, "efeitos": efs, "sons": sons_}, probs)


LIVRE_JS = r"""
const G={}, raiz=new THREE.Group();sc.add(raiz);const MATR={fosco:{roughness:.85,metalness:.05},metal:{roughness:.3,metalness:.85},
  vidro:{roughness:.05,metalness:.2,transparent:true,opacity:.45},madeira:{roughness:.8,metalness:0},pedra:{roughness:1,metalness:0},brilho:{roughness:.4,metalness:.1}};
for(const p of R.pecas){const t=p.tam;let g;
  if(p.forma==='caixa')g=new THREE.BoxGeometry(t[0],t[1]||t[0],t[2]||t[0]);
  else if(p.forma==='cilindro')g=new THREE.CylinderGeometry(t[0],t[2]||t[0],t[1]||t[0]*2,24);
  else if(p.forma==='esfera')g=new THREE.SphereGeometry(t[0],24,16);
  else if(p.forma==='cone')g=new THREE.ConeGeometry(t[0],t[1]||t[0]*2,24);
  else if(p.forma==='toro')g=new THREE.TorusGeometry(t[0],t[1]||t[0]*.25,12,32);
  else g=new THREE.PlaneGeometry(t[0],t[1]||t[0]);
  const o=Object.assign({color:p.cor,flatShading:p.forma==='caixa'},MATR[p.mat]||{});if(p.mat==='brilho'){o.emissive=p.cor;o.emissiveIntensity=.9}
  const m=new THREE.Mesh(g,new THREE.MeshStandardMaterial(o));m.castShadow=m.receiveShadow=true;
  if(p.forma==='plano')m.material.side=THREE.DoubleSide;
  m.position.set(p.pos[0],p.pos[1],p.pos[2]);m.rotation.set(p.rot[0]*Math.PI/180,p.rot[1]*Math.PI/180,p.rot[2]*Math.PI/180);
  m.userData.p0=m.position.clone();m.userData.r0=m.rotation.clone();G[p.id]=m}
for(const p of R.pecas){(p.pai&&G[p.pai]?G[p.pai]:raiz).add(G[p.id])}
const caixa=new THREE.Box3().setFromObject(raiz),tam=caixa.getSize(new THREE.Vector3()).length()||20;
const alvoCam=G[R.camera.alvo]||raiz;const hists={};
(window.EXTRA=window.EXTRA||[]).push(function(t){
  const D=(window.PLAN&&window.PLAN.dur)||6,f=t/D,E=x=>{x=Math.max(0,Math.min(1,x));return x<.5?2*x*x:1-Math.pow(-2*x+2,2)/2};
  for(const k in G){const m=G[k];m.position.copy(m.userData.p0);m.rotation.copy(m.userData.r0);m.scale.set(1,1,1);m.visible=true}
  for(const v of R.movimentos){const m=G[v.alvo];if(!m)continue;const u=E((f-v.ini)/Math.max(.01,v.fim-v.ini)),ax=v.eixo==='x'?'x':(v.eixo==='z'?'z':'y');
    if(v.tipo==='mover')m.position.set(v.de[0]+(v.para[0]-v.de[0])*u,v.de[1]+(v.para[1]-v.de[1])*u,v.de[2]+(v.para[2]-v.de[2])*u);
    else if(v.tipo==='girar')m.rotation[ax]+=v.graus*u*Math.PI/180;
    else if(v.tipo==='girar_sempre')m.rotation[ax]+=v.vel*t;
    else if(v.tipo==='subir')m.position.y+=v.altura*u;
    else if(v.tipo==='cair'){m.position.y=m.userData.p0.y*(1-u*u);m.rotation.z+=.6*u}
    else if(v.tipo==='orbitar'){const a=u*v.voltas*Math.PI*2;m.position.set(v.centro[0]+Math.cos(a)*v.raio,m.position.y,v.centro[2]+Math.sin(a)*v.raio);m.rotation.y=-a}
    else if(v.tipo==='pulsar'){const s=1+v.amp*Math.sin(t*v.vel*6.28);m.scale.set(s,s,s)}
    else if(v.tipo==='balancar')m.rotation[ax]+=Math.sin(t*v.vel*3)*v.graus*Math.PI/180/12;
    else if(v.tipo==='sumir')m.visible=f<v.ini;
    else if(v.tipo==='aparecer'){m.visible=f>=v.ini;const s=Math.min(1,(f-v.ini)/.08);m.scale.set(s,s,s)}}
  raiz.updateMatrixWorld(true);let shake=0,fumou=false,fogou=false;
  for(const e of R.efeitos){const w=new THREE.Vector3();if(e.em&&G[e.em])G[e.em].getWorldPosition(w);else w.set(e.pos[0],e.pos[1],e.pos[2]);
    if(e.tipo==='explosao'){const b=explode([w.x,w.y,w.z],e.quando*D,t,e.escala);shake=Math.max(shake,b);if(f>=e.quando&&e.em&&G[e.em])G[e.em].visible=false}
    else if(e.tipo==='faiscas'){const b=explode([w.x,w.y,w.z],e.quando*D,t,e.escala*.35);shake=Math.max(shake,b*.3)}
    else if(e.tipo==='fumaca'&&!fumou){fumou=true;const h=hists[e.em||'x']=hists[e.em||'x']||[];h.unshift([w.x,w.y+2,w.z]);if(h.length>70)h.pop();
      rastro(h.map((p,i)=>[p[0]-i*.15,p[1]+i*.9,p[2]]),true)}
    else if(e.tipo==='fogo'&&!fogou){fogou=true;chama([w.x,w.y,w.z],true,e.escala)}}
  if(!fumou)rastro([],false);if(!fogou)chama([0,0,0],false,1);
  const p=new THREE.Vector3();alvoCam.getWorldPosition(p);if(alvoCam===raiz)caixa.getCenter(p);
  const d0=R.camera.dist||Math.max(30,tam*1.15);let cx,cy,cz,lx=p.x,ly=p.y+2,lz=p.z;const md=R.camera.modo;
  if(md==='orbita'){const a=t*.35+.6;cx=p.x+Math.cos(a)*d0;cz=p.z+Math.sin(a)*d0;cy=p.y+d0*.35}
  else if(md==='segue'){cx=p.x-d0*.5;cy=p.y+d0*.25;cz=p.z+d0*.85}
  else if(md==='baixa'){cx=p.x-d0*.45;cy=Math.max(1.5,p.y*.2+1.5);cz=p.z+d0*.75;ly=p.y+d0*.12}
  else{const q=R.camera.pos||[d0*.6,d0*.45,d0*1.2];cx=q[0];cy=q[1];cz=q[2]}
  const sh=shake*3.5;cam.position.set(cx+Math.sin(t*61)*sh,cy+Math.cos(t*47)*sh,cz);cam.lookAt(lx,ly,lz);rd.render(sc,cam)});
})();
"""


@piece("K61", "Cena 3D livre")
def k61(c):
    """Any scene the narration asks for, built by the director from basic pieces (shapes, materials, moves, effects,
    sounds) - data, checked by limpa_livre; the same ground, sky, particles and sounds as K60."""
    c = cfg(c, **EXEMPLO_LIVRE)
    r, _ = limpa_livre(c)
    dur = float(((P.MODE.get("plan") or {}).get("dur")) or 6)
    ceu = CEU[r["ambiente"]]
    tres = url(base.ASSETS / "js" / "three.min.js")
    ini = RUNTIME.index("// ── the models")
    a_, b_ = RUNTIME.index("// ── particles"), RUNTIME.index("const hist=[];")
    js = ((RUNTIME[:ini] + RUNTIME[a_:b_] + LIVRE_JS)
          .replace("__RECEITA__", json.dumps(r, ensure_ascii=False)).replace("__AC__", P.AMBAR).replace("__FOG__", ceu[1]))
    som = "".join(f"<i {A('fade', round(s['quando'] * dur, 3), .1, sfx=s['som'])} style='position:absolute;opacity:0'></i>"
                  for s in r["sons"])
    rot = ""
    if r["texto"]:
        t = r["texto"].upper()
        rot = (f"<div {A('rise', .4)} style='position:absolute;left:0;width:{W}px;top:90px;text-align:center;font-family:Cond;"
               f"font-size:{fit(t, 1400, 64, 'Cond')}px;color:#fff;text-shadow:0 4px 18px rgba(0,0,0,.7);z-index:5'>{t}</div>")
    body = (f"<div style='position:absolute;inset:0;background:linear-gradient(180deg,{ceu[0]} 0%,{ceu[1]} 100%)'></div>"
            "<canvas id='c3d' width='1920' height='1080' style='position:absolute;inset:0'></canvas>"
            + rot + som + f"<script src='{tres}'></script><script>{js}</script>")
    return page(body, exit=False)
