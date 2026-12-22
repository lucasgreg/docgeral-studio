/* 16/dez: histórico de produção (botão antes do modo claro/escuro) */
(function(){
"use strict";
const tema=document.getElementById("bt-tema");if(!tema||typeof API!=="function")return;
const b=document.createElement("button");b.className="redondo";b.id="bt-hist";b.title="Sua produção";b.setAttribute("aria-label","Sua produção");
b.innerHTML='<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M5 20v-7M12 20V4M19 20v-11"/></svg>';
tema.before(b);
const fecha=()=>{const p=document.getElementById("hist-pop");if(p)p.remove()};
b.onclick=async()=>{
  if(document.getElementById("hist-pop"))return fecha();
  const c=await API("/api/historico");if(c.erro)return toast(c.erro);
  const hoje=c.dias.find(d=>d.dia===c.hoje)||{videos:[],roteiros:[]};
  const ini=new Date(c.hoje+"T12:00:00");ini.setDate(ini.getDate()-((ini.getDay()+6)%7));   // segunda-feira desta semana
  const seg=ini.getFullYear()+"-"+String(ini.getMonth()+1).padStart(2,"0")+"-"+String(ini.getDate()).padStart(2,"0");
  const sem=c.dias.filter(d=>d.dia>=seg&&d.dia<=c.hoje);
  const mes=c.dias.filter(d=>d.dia.slice(0,7)===c.hoje.slice(0,7)),soma=(l,k)=>l.reduce((n,d)=>n+d[k].length,0);
  const num=(n,t)=>`<div style="display:flex;align-items:baseline;justify-content:center;gap:5px"><b style="font-size:30px;line-height:1.15;font-variant-numeric:tabular-nums">${n}</b></div><div style="font-size:11px;font-weight:600;letter-spacing:.05em;text-transform:uppercase;color:var(--tx3)">${t}</div>`;
  const caixa=(t,v,r,on)=>`<div style="border-radius:14px;padding:12px 8px 14px;text-align:center;background:rgba(var(--gold-rgb),${on?".13":".05"});border:1px solid rgba(var(--gold-rgb),${on?".55":".18"})">
    <div style="font-size:12px;font-weight:700;color:var(--gold);margin-bottom:10px">${t}</div>${num(v,"vídeos")}<div style="height:1px;margin:10px 14px;background:rgba(var(--gold-rgb),.22)"></div>${num(r,"roteiros")}</div>`;
  const p=document.createElement("div");p.id="hist-pop";
  p.style.cssText="position:fixed;right:18px;top:70px;z-index:955;width:min(400px,94vw);background:var(--el);border:1px solid rgba(var(--gold-rgb),.35);border-radius:18px;padding:16px;box-shadow:0 18px 50px rgba(0,0,0,.35)";
  p.innerHTML=`<div style="font-weight:700;font-size:15px;margin:0 2px 12px">Sua produção</div>
   <div style="display:grid;grid-template-columns:repeat(3,1fr);gap:8px">${caixa("Hoje",hoje.videos.length,hoje.roteiros.length,true)}${caixa("Semana",soma(sem,"videos"),soma(sem,"roteiros"))}${caixa("Este mês",soma(mes,"videos"),soma(mes,"roteiros"))}</div>`;
  document.body.appendChild(p);
};
document.addEventListener("click",e=>{if(!e.target.closest("#hist-pop,#bt-hist"))fecha()});
document.addEventListener("keydown",e=>{if(e.key==="Escape")fecha()});
})();
