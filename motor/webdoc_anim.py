# WEBDOC motion — serious and quiet, our own code (built on the Vitrine machinery: word sync, follow chains, sound hooks).
# Rules: nothing bounces; photos rack into focus and drift; documents are typed with a cursor, redaction bars cover or lift;
# a scanner line sweeps a document; the map crosshair closes in; captions are typed as they are spoken, dossier-style;
# a faint film flicker and grain sit over everything.
# Extra kinds: type · redact · unredact · scan · focus · cross · typecap (+ all the Vitrine kinds)
RUNTIME = r"""<script>
(function(){
const q=s=>Array.from(document.querySelectorAll(s)), C=x=>Math.max(0,Math.min(1,x));
const eX=p=>p<=0?0:p>=1?1:1-Math.pow(2,-10*p);                  // fast in, slow settle
const eOut=p=>1-Math.pow(1-p,3);
const eIO=p=>p<=0?0:p>=1?1:(p<.5?4*p*p*p:1-Math.pow(-2*p+2,3)/2);
const eSoft=p=>{if(p<=0)return 0;if(p>=1)return 1;const c1=1.15,c3=c1+1;return 1+c3*Math.pow(p-1,3)+c1*Math.pow(p-1,2)};
window.q=q; window.C=C;                                          // the engine's frame script uses these too
const nrm=s=>(s||'').toLowerCase().normalize('NFKD').replace(/[̀-ͯ]/g,'').replace(/[^a-z0-9 ]+/g,' ');
const toks=s=>nrm(s).split(' ').filter(Boolean), sig=w=>w.length>=4||/^\d+$/.test(w);
const eq=(a,b)=>a===b||(b.length>4&&a.startsWith(b.slice(0,5)));
function cands(W,text){const T=toks(text), out=[]; if(!T.length) return out;
  for(let j=0;j<W.length;j++) for(let k0=0;k0<T.length;k0++){ if(!eq(W[j][0],T[k0])) continue;
    let k=k0,jj=j,sc=0,hit=false,skip=0; const used=[];
    while(k<T.length&&jj<W.length){ if(eq(W[jj][0],T[k])){sc+=sig(T[k])?2:1; hit=hit||sig(T[k]); used.push(jj); k++; jj++;}
      else if(skip<1&&jj+1<W.length&&eq(W[jj+1][0],T[k])){skip++; jj++;} else k++; }
    if(hit||sc>=3||T.length===1) out.push({s:sc-.25*k0-.6*skip,j:j,used:used}); }
  return out}
function sync(){                                                 // every text enters on its own spoken words
  const PL=window.PLAN; if(!PL||!PL.words||!PL.words.length) return;
  const W=PL.words.map(w=>[nrm(w[0]).replace(/ /g,''),w[1]]).filter(w=>w[0]), claimed=new Set();
  const items=q('[data-say],[data-a=count]').filter(e=>!e.dataset.times).map(e=>({e,text:e.dataset.say||e.dataset.to||e.textContent}));
  items.forEach(it=>{it.c=cands(W,it.text); it.best=it.c.reduce((m,c)=>Math.max(m,c.s),-1)});
  items.slice().sort((a,b)=>b.best-a.best).forEach(it=>{const ok=it.c.filter(c=>c.used.every(u=>!claimed.has(u))).sort((a,b)=>b.s-a.s||a.j-b.j);
    if(ok.length){ok[0].used.forEach(u=>claimed.add(u)); it.e.dataset.hit='1';
      it.e.dataset.t0=Math.max(+(it.e.dataset.min||.05),W[ok[0].j][1]-(+(it.e.dataset.lead||.25))).toFixed(2)}});   // data-min: not before its stage is set
  q('[data-need]').forEach(e=>{if(!e.dataset.hit) e.style.display='none'});   // e.g. the subscribe button: only if the voice asks for it
}
function arrows(){                                               // an arrow from one element to another, measured on the page
  q('[data-arrow]').forEach(p=>{const A=document.getElementById(p.dataset.from), B=document.getElementById(p.dataset.to); if(!A||!B) return;
    const a=A.getBoundingClientRect(), b=B.getBoundingClientRect();
    const x0=a.left-22, y0=a.top+a.height*.5, x1=b.left+18, y1=b.bottom+14;
    const c1=[x0-120,y0+10], c2=[x1-70,y1+70];
    p.setAttribute('d',`M${x0.toFixed(0)} ${y0.toFixed(0)} C ${c1[0].toFixed(0)} ${c1[1].toFixed(0)}, ${c2[0].toFixed(0)} ${c2[1].toFixed(0)}, ${x1.toFixed(0)} ${y1.toFixed(0)}`);
    const h=document.getElementById(p.id+'h'); if(h){const ang=Math.atan2(y1-c2[1],x1-c2[0]), L=26;
      const pa=[x1-L*Math.cos(ang-.5),y1-L*Math.sin(ang-.5)], pb=[x1-L*Math.cos(ang+.5),y1-L*Math.sin(ang+.5)];
      h.setAttribute('d',`M${pa[0].toFixed(0)} ${pa[1].toFixed(0)} L${x1.toFixed(0)} ${y1.toFixed(0)} L${pb[0].toFixed(0)} ${pb[1].toFixed(0)}`)}})}
window.prep=function(){
  arrows();
  sync();                                                        // spoken words first, then defaults, then who follows whom
  q('[data-a]').forEach((e,i)=>{if(e.dataset.t0===undefined&&!e.dataset.follow) e.dataset.t0=(0.15+i*0.12).toFixed(2)});
  q('[data-follow]').forEach(e=>{const m=document.getElementById(e.dataset.follow);
    e.dataset.t0=m&&m.dataset.t0!==undefined?(+m.dataset.t0+(+(e.dataset.gap||.15))).toFixed(2):(e.dataset.t0||'0.4')});
  const D=(window.PLAN&&window.PLAN.dur)||99;                     // everything has landed before the block ends
  q('[data-a]').forEach(e=>{const t0=+e.dataset.t0, d=Math.min(+(e.dataset.dur||.7),1);
    if(!['words','karaoke','typecap','bell'].includes(e.dataset.a)&&t0+d>D-.35) e.dataset.t0=Math.max(.02,D-.35-d).toFixed(2)});
  q('[data-a]').forEach(e=>{e.dataset.bt=e.style.transform||''});
};
const DUR={type:1.0,redact:.45,unredact:.45,scan:1.6,focus:1.1,cross:.9,rise:.7,card:.9,mask:.8,swing:.8,wipe:.8,wipeup:.9,count:1.6,check:.7,stampx:.45,pop2:.5,marker:.45,draw:.9,fade:.5,bell:1.2};
window.SFX=function(){                                           // the sounds this page asks for, at the moment each motion lands
  const out=[], seen={};
  q('[data-a]').forEach(e=>{const k=e.dataset.a, t0=+e.dataset.t0, d=+(e.dataset.dur||DUR[k]||.7); if(!(t0>=0)) return;
    if(e.closest('.cap')&&k!=='marker') return;
    if(e.dataset.sfx){out.push([e.dataset.sfx,+t0.toFixed(3),{}]); return}
    if(e.dataset.silent&&k!=='type') return;                        // a motion that should land without a sound
    let n=null, t=t0, x={};
    if(k==='karaoke') return;
    if(k==='typecap') return; if(k==='type'&&e.dataset.silent) return;
    if(k==='type') {out.push(['type',+t0.toFixed(3),{d:Math.min(d,2)}]); return} if(k==='redact'||k==='unredact') {out.push(['marker',+t0.toFixed(3),{d:.3}]); return}
    if(k==='scan') {out.push(['rise',+t0.toFixed(3),{}]); return} if(k==='focus') {out.push(['swish',+t0.toFixed(3),{}]); return}
    if(k==='cross') {out.push(['tick',+(t0+d*.8).toFixed(3),{}]); return}
    if(['card','cardup','flagin','move','reveal','flip','open'].includes(k)) n='swish'; else if(k==='drop') {n='pop'; t=t0+d*.6}
    else if(k==='unroll') n='rise'; else if(k==='slidex') return;
    else if(k==='zoomin') {n='thud'; t=t0+d*.55} else if(k==='ripple') return;
    else if(k==='swing'||k==='pop2') {n='pop'; t=t0+.04} else if(k==='stampx') {n='thud'; t=t0+.1}
    else if(k==='check') {n='tick'; t=t0+d*.35} else if(k==='count') {n='count'; x.d=d} else if(k==='marker') n='marker'
    else if(k==='draw') {const sw=+(e.getAttribute('stroke-width')||0); n=sw>=15?'zip':'pen'; x.d=Math.min(d,.9)}
    else if(k==='mask') {if(seen.mask) return; seen.mask=1; n='rise'} else if(k==='bell') n='bell';
    if(n) out.push([n,+t.toFixed(3),x])});
  return out};
window.render=function(t){
  const D=(window.PLAN&&window.PLAN.dur)||6;
  q('[data-a]').forEach(e=>{
    const k=e.dataset.a, t0=+e.dataset.t0, d=+(e.dataset.dur||DUR[k]||.7), p=C((t-t0)/d), bt=e.dataset.bt||'';
    let tf='', op=null;
    switch(k){
    case 'rise': {const u=eX(p); tf=`translateY(${((1-u)*40).toFixed(1)}px)`; op=C(p*2.2); e.style.filter=u<1?`blur(${((1-u)*7).toFixed(2)}px)`:''; break}
    case 'card': {const u=eX(p); tf=`translateY(${((1-u)*70).toFixed(1)}px) scale(${(.94+.06*u).toFixed(4)})`; op=C(p*3); break}
    case 'mask': {tf=`translateY(${((1-eX(p))*112).toFixed(2)}%)`; op=p>0?1:0; break}
    case 'swing': {const u=Math.max(0,t-t0), a=+(e.dataset.amp||-26);
      const ang=a*Math.exp(-2.6*u)*Math.cos(7.2*u)+Math.sin(t*1.5+(+e.dataset.ph||0))*.9;
      tf=`translateY(${((1-eX(p))*-70).toFixed(1)}px) rotate(${ang.toFixed(2)}deg)`; op=C(p*4); break}
    case 'wipe': {const u=eX(p); e.style.clipPath=`inset(-5% ${((1-u)*100).toFixed(2)}% -5% 0)`; op=p>0?1:0; break}
    case 'wipeup': {const u=eX(p); e.style.clipPath=`inset(${((1-u)*100).toFixed(2)}% -5% 0 -5%)`; op=p>0?1:0; break}
    case 'count': {const to=+e.dataset.to, fr=+(e.dataset.from||0), dec=+(e.dataset.dec||0), v=fr+(to-fr)*eX(p);
      e.textContent=(e.dataset.pre||'')+(e.dataset.fmt==='plain'?String(Math.round(v)):v.toLocaleString(window.LOC||'pt-BR',{minimumFractionDigits:dec,maximumFractionDigits:dec}))+(e.dataset.suf||'');
      tf=`translateY(${((1-eX(C(p*2)))*30).toFixed(1)}px)`; op=C(p*4); break}
    case 'check': {const c=e.querySelector('.ckc'), ph=e.querySelector('.ckp'); if(c) c.style.transform=`scale(${eSoft(C(p*1.8)).toFixed(4)})`;
      if(ph){if(!ph.dataset.len){const L=ph.getTotalLength(); ph.dataset.len=L; ph.style.strokeDasharray=`${L} ${L}`}
        ph.style.strokeDashoffset=(+ph.dataset.len*(1-eOut(C((p-.35)/.65)))).toFixed(1)} op=p>0?1:0; break}
    case 'stampx': {const u=eX(p); tf=`scale(${(1.35-.35*u).toFixed(4)}) rotate(${(-12+5*u).toFixed(2)}deg)`; op=C(p*3); break}
    case 'pop2': {tf=`scale(${eSoft(p).toFixed(4)})`; op=p>0?1:0; break}
    case 'marker': {e.style.transformOrigin='0 50%'; tf=`scaleX(${eX(p).toFixed(4)})`; op=p>0?1:0; break}
    case 'draw': {if(!e.dataset.len){const L=e.getTotalLength(); e.dataset.len=L; e.style.strokeDasharray=`${L} ${L}`}
      e.style.strokeDashoffset=(+e.dataset.len*(1-eOut(p))).toFixed(1); op=p>0?1:0; break}
    case 'fade': {op=eOut(p); break}
    case 'flagin': {const u=eX(p), s=e.dataset.side==='R'?1:-1;           // from its side, turning in 3D, out of focus into focus
      tf=`perspective(1400px) translateX(${(s*(1-u)*300).toFixed(1)}px) rotateY(${(s*(1-u)*-42).toFixed(2)}deg) scale(${(.86+.14*u).toFixed(4)})`;
      op=C(p*2.5); e.style.filter=u<1?`blur(${((1-u)*10).toFixed(2)}px)`:''; break}
    case 'type': {const full=e.dataset.full||(e.dataset.full=e.innerHTML); const plain=full.replace(/<[^>]+>/g,''); const n=Math.floor(plain.length*C(p));
      let c=0, out=''; full.split(/(<[^>]+>)/).forEach(s=>{if(s.startsWith('<')){if(c<n)out+=s;return} const take=Math.max(0,Math.min(s.length,n-c)); out+=s.slice(0,take); c+=s.length});
      const after=t-(t0+d); e.innerHTML=out+(p>0&&e.dataset.cursor!=='no'&&(p<1||(after<.9&&Math.floor(t*2.2)%2===0))?"<span class='cur'>▌</span>":''); op=p>0?1:0; break}
    case 'redact': {e.style.transformOrigin='0 50%'; tf=`scaleX(${eX(p).toFixed(4)})`; op=p>0?1:0; break}
    case 'unredact': {e.style.transformOrigin='100% 50%'; tf=`scaleX(${(1-eX(p)).toFixed(4)})`; op=1; break}
    case 'scan': {const u=eIO(p); tf=`translateY(${(u*(+e.dataset.h||800)).toFixed(1)}px)`; op=p>0&&p<1?1:0; break}
    case 'focus': {const u=eX(p); e.style.filter=u<1?`blur(${((1-u)*14).toFixed(2)}px) brightness(${(.7+.3*u).toFixed(3)})`:''; tf=`scale(${(1.05-.05*u).toFixed(4)})`; op=C(p*2.5); break}
    case 'cross': {const u=eX(p); tf=`scale(${(2.2-1.2*u).toFixed(4)}) rotate(${((1-u)*-40).toFixed(2)}deg)`; op=C(p*2.5); break}
    case 'typecap': {const TT=e.dataset.times.split(',').map(Number), ws=e.querySelectorAll('.w'); let last=-1;
      ws.forEach((c,j)=>{const a=TT[j]!==undefined?TT[j]:TT[TT.length-1], u=C((t-a)/.18), full=c.dataset.w||(c.dataset.w=c.textContent);
        const n=Math.ceil(full.length*u); c.textContent=full.slice(0,n); c.style.visibility=n?'visible':'hidden'; if(u>0) last=j});
      const cu=e.querySelector('.cur'); if(cu){cu.style.opacity=(Math.floor(t*2.2)%2===0||last<ws.length-1)?1:0}; op=1; break}
    case 'cardup': {const u=eX(p); tf=`translateY(${((1-u)*460).toFixed(1)}px) scale(${(.9+.1*u).toFixed(4)})`; op=C(p*2.5); break}
    case 'open': {const u=eIO(p); tf=`translateX(${((+e.dataset.dir||1)*u*(+e.dataset.dist||480)).toFixed(1)}px)`; op=1; break}
    case 'karaoke': {const TT=e.dataset.times.split(',').map(Number), ws=e.querySelectorAll('.w');   // the spoken word lights up, one at a time
      ws.forEach((c,j)=>{const a=TT[j], b=j+1<TT.length?TT[j+1]:a+.6, on=t>=a-.03&&t<b-.03;
        c.style.color=on?'#D6F25C':'#fff'; c.style.transform=on?'scale(1.06)':'scale(1)'}); op=1; break}
    case 'move': {const u=eX(p); tf=`translate(${((1-u)*(+e.dataset.dx||0)).toFixed(1)}px,${((1-u)*(+e.dataset.dy||0)).toFixed(1)}px)`; op=C(p*4); break}
    case 'reveal': {const u=eIO(p), to=+(e.dataset.to||50); e.style.clipPath=`inset(0 0 0 ${(100+(to-100)*u).toFixed(2)}%)`; op=1; break}
    case 'slidex': {const u=eIO(p), to=+(e.dataset.to||50); tf=`translateX(${((100-to)*(1-u)*19.2).toFixed(1)}px)`; op=C(p*6); break}
    case 'unroll': {const u=eOut(p); e.style.clipPath=`inset(-2% -5% ${((1-u)*100).toFixed(2)}% -5%)`; op=p>0?1:0; break}
    case 'drop': {const u=eSoft(p); tf=`translateY(${((1-u)*-70).toFixed(1)}px)`; op=C(p*4); break}
    case 'flip': {const u=eSoft(p); e.style.transformStyle='preserve-3d'; tf=`perspective(2200px) rotateY(${(180*u).toFixed(2)}deg)`; op=1; break}
    case 'gray': {const u=eOut(p); e.style.filter=`grayscale(${u.toFixed(3)}) opacity(${(1-.45*u).toFixed(3)}) drop-shadow(0 26px 26px rgba(0,0,0,.18))`; break}
    case 'ripple': {const u=eOut(p); tf=`scale(${(1+1.3*u).toFixed(4)})`; op=p>0&&p<1?(1-u)*.7:0; break}
    case 'zoomin': {const u=eX(p); tf=`scale(${(2.8-1.8*u).toFixed(4)})`; op=C(p*3); e.style.filter=u<1?`blur(${((1-u)*24).toFixed(2)}px)`:''; break}
    case 'bell': {const u=Math.max(0,t-t0); tf=`rotate(${(Math.exp(-2.2*u)*Math.sin(u*20)*18).toFixed(2)}deg)`; op=1; e.style.transformOrigin='50% 8%'; break}
    case 'words': {const TT=e.dataset.times.split(',').map(Number);      // the whole phrase is there; each word darkens as it is spoken
      e.querySelectorAll('.w').forEach((c,j)=>{const u=C((t-(TT[j]!==undefined?TT[j]:TT[TT.length-1]))/.22);
        c.style.transform=`translateY(${((1-eX(u))*-3).toFixed(1)}px)`; c.style.opacity=(.3+.7*eOut(u)).toFixed(3)}); op=1; break}
    }
    e.style.transform=`${bt} ${tf}`.trim(); if(op!==null) e.style.opacity=op;
  });
  // flags: a soft cloth wave runs across the slices, with its light and shade
  q('.wave').forEach((w,k)=>{const sl=w.querySelectorAll('.sl'), n=sl.length;
    sl.forEach((s,i)=>{const x=i/n, ph=x*5.2-t*3.1+k*1.3, amp=2.2+4.2*x;       // the free edge moves more than the hoist
      s.style.transform=`translateY(${(Math.sin(ph)*amp).toFixed(2)}px)`;
      const sh=s.firstElementChild; if(sh){const c=Math.cos(ph); sh.style.background=c>0?'#fff':'#000'; sh.style.opacity=(Math.abs(c)*(c>0?.13:.1)*(.4+.6*x)).toFixed(3)}})});
  // photos: slow push and drift over the whole block
  q('.kb').forEach(e=>{const u=C(t/D), z=+(e.dataset.z||1.07), px=+(e.dataset.px||0), py=+(e.dataset.py||0);
    e.style.transform=`translate(${(px*u).toFixed(1)}px,${(py*u).toFixed(1)}px) scale(${(1.02+(z-1.02)*u).toFixed(4)})`});
  // 2.5D: the subject lifts off its own background, which slowly softens behind it
  (window.EXTRA||[]).forEach(f=>f(t));
  const fl=document.getElementById('film'); if(fl) fl.style.opacity=(.5+.08*Math.sin(t*23.1)+.06*Math.sin(t*37.7+1.3)).toFixed(3);                          // pieces that draw on their own (the globe)
  const cam=document.getElementById('cam');                        // a graphic leaves by going out of focus into the paper
  if(cam&&document.body.dataset.exit==='blur'&&window.PLAN&&window.PLAN.dur){const u=C((t-(D-.32))/.3);
    cam.style.filter=u>0?`blur(${(u*18).toFixed(2)}px)`:''; cam.style.opacity=(1-u*.85).toFixed(3)}
  q('.lift').forEach(e=>{const u=eOut(C((t-.2)/2.2)), s=C(t/D);
    const fg=e.querySelector('.fg'), bg=e.querySelector('.bg');
    if(fg){fg.style.transform=`translateY(${(-10*u-6*s).toFixed(1)}px) scale(${(1.02+.045*u+.02*s).toFixed(4)})`;
      fg.style.filter=`drop-shadow(0 ${(8+22*u).toFixed(0)}px ${(12+26*u).toFixed(0)}px rgba(10,12,16,${(.18+.22*u).toFixed(2)}))`}
    if(bg){bg.style.transform=`scale(${(1.03+.025*s).toFixed(4)})`; bg.style.filter=`blur(${(2.4*u).toFixed(2)}px) brightness(${(1-.08*u).toFixed(3)})`}});
};
})();
</script>"""
