/* 1/jan: ficha de variação do roteiro e do vídeo (cálculo local, sem IA) */
(function(){
"use strict";
const esc=s=>String(s==null?"":s).replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const lin=(a,b)=>`<div style="display:flex;justify-content:space-between;gap:14px;padding:5px 0;border-bottom:1px solid var(--line2);font-size:13px"><span style="color:var(--tx3)">${a}</span><span style="text-align:right">${b}</span></div>`;
const tit=t=>`<h4 style="margin:16px 0 6px;font-size:14px">${t}</h4>`;
const nota=t=>`<div style="font-size:12.5px;color:var(--tx3);line-height:1.5;margin:6px 0">${t}</div>`;
const selo=(ok,t)=>`<div style="font-size:13px;line-height:1.5;margin:8px 0">${ok?"✅":"⚠️"} ${t}</div>`;
function roteiro(r){
  let h=tit("Roteiro");
  if(!r.itens.length) h+=nota("Sem estrutura sorteada neste roteiro (feito antes das variações, ou com Fidelidade Forte).");
  else{
    h+=r.itens.map(i=>lin(i.campo,`<b>${esc(i.valor)}</b><br><small style="color:var(--tx3)">${i.ha?`já saiu há ${i.ha} roteiro${i.ha>1?"s":""}: “${esc(i.onde)}”`:"primeira vez neste canal"}</small>`)).join("");
    h+=r.combinacao_igual?selo(false,`Combinação igual à de “${esc(r.combinacao_igual)}”.`)
      :selo(true,r.estruturas_antes?`Combinação inédita entre os ${r.estruturas_antes+1} roteiros com estrutura anotada neste canal.`:"Primeiro roteiro deste canal com estrutura anotada: ainda não há com o que comparar.");
  }
  h+=tit("Opinião do narrador");
  h+=r.opinioes.length?nota(`${r.opinioes.length} comentários pedidos: ${esc(r.opinioes.join(", "))}.`):nota("Roteiro sem opinião pedida (feito antes, ou com a opção desmarcada).");
  h+=tit("Vícios de texto de IA");
  h+=r.vicios_total?selo(false,`${r.vicios_total} encontrado${r.vicios_total>1?"s":""}:`)+r.vicios.map(v=>nota(`${esc(v.nome)}: <i>…${esc(v.trecho)}…</i>`)).join("")
    :selo(true,"Nenhum dos vícios mais comuns.");
  h+=tit("Frases repetidas no canal");
  h+=r.repetidas_total?selo(false,`${r.repetidas_total} frase${r.repetidas_total>1?"s":""} em 3 vídeos ou mais:`)+r.repetidas.map(f=>nota(`<i>${esc(f.frase)}</i> · ${f.videos} vídeos`)).join("")
    :selo(true,"Nenhuma frase igual em 3 vídeos ou mais.");
  h+=tit("Começo e final do texto");
  if(!r.antes) return h+nota("Não há roteiro anterior deste canal para comparar.");
  h+=r.texto.map(t=>t.total?selo(false,`<b>${t.parte}</b> parecido com ${t.total} roteiro${t.total>1?"s":""} deste canal:`)
      +t.achados.map(a=>nota(`“${esc(a.titulo)}”${a.frase?` · em comum: <i>${esc(a.frase)}</i>`:""}`)).join("")
    :selo(true,`<b>${t.parte}</b> sem frases parecidas com os ${r.antes} anteriores.`)).join("");
  return h;
}
function video(v){
  const e=v.edicao; let h=tit("Edição do vídeo");
  if(!e) h+=nota("Este vídeo não tem edição sorteada anotada (planejado antes das variações).");
  else{
    const n=e.itens.filter(i=>i.igual).length;
    h+=e.itens.map(i=>lin(i.campo,`<b>${esc(i.valor)}</b>${i.igual?' <small title="igual ao vídeo anterior">↺</small>':""}`)).join("");
    h+=!e.antes?selo(true,`Primeiro vídeo deste ${v.por} com edição anotada: ainda não há com o que comparar.`)
      :e.combinacao_igual?selo(false,`Edição toda igual à de “${esc(e.combinacao_igual)}”.`)
      :selo(true,`Edição inédita neste ${v.por}. ↺ = igual ao vídeo anterior (“${esc(e.anterior)}”): ${n} de ${e.itens.length} itens.`);
  }
  return h+(v.roteiro?roteiro(v.roteiro):tit("Roteiro")+nota("Vídeo sem roteiro guardado em Roteiros."));
}
const rodape=nota("Compara só o que está salvo no seu computador. Não usa IA nem gasta token. Mostra o que mudou; não garante a análise do YouTube.");
async function busca(tipo,id){ const r=await API(`/api/ficha?tipo=${tipo}&id=${encodeURIComponent(id)}`);
  return r.erro?nota("Não deu para montar a ficha: "+esc(r.erro==="não achei"?"feche e abra o estúdio (botão ⏻).":r.erro)):(tipo==="video"?video(r):roteiro(r))+rodape; }
window.fichaEm=async(el,dir)=>{ if(el) el.innerHTML=await busca("roteiro",dir); };
const fecha=()=>{const p=document.getElementById("ficha-pop");if(p)p.remove()};
window.fichaVideo=async slug=>{
  fecha(); const html=await busca("video",slug);
  const p=document.createElement("div");p.id="ficha-pop";
  p.style.cssText="position:fixed;inset:0;z-index:200;background:rgba(0,0,0,.55);display:flex;align-items:center;justify-content:center;padding:24px";
  p.innerHTML=`<div role="dialog" aria-label="Ficha de variação" style="background:var(--el);border:1px solid var(--line2);border-radius:14px;width:min(560px,100%);max-height:85vh;overflow:auto;padding:20px 22px"><div style="display:flex;justify-content:space-between;align-items:center;gap:12px"><b style="font-size:16px">Ficha de variação</b><button class="bt pq" id="ficha-x">Fechar</button></div>${html}</div>`;
  p.onclick=e=>{ if(e.target===p||e.target.id==="ficha-x") fecha(); };
  document.body.appendChild(p);
};
document.addEventListener("keydown",e=>{ if(e.key==="Escape") fecha(); });
})();
