/* Shorts (Doc Geral Studio, 8/dez): fatia um vídeo longo em Shorts verticais. Carregado pelo ui.html depois da tela principal.
   Usa o que o ui.html já tem: API(), esc(), toast(), vai(), SECOES, ULTIMA, $, $$. O trabalho pesado roda no shorts_motor.py. */
(function(){
"use strict";
if(typeof SECOES==="undefined"||typeof API!=="function") return;

const S={e:{trabalhos:[],videos:[]},cur:null,it:null,marc:{},n:8,claude:false,forma:"crop",tocando:null};
const num=c=>String(c.k+1).padStart(2,"0");
const fmt=s=>{s=Math.max(0,Math.round(+s||0));return Math.floor(s/60)+":"+String(s%60).padStart(2,"0")};
const ativo=()=>{const b=$(".item[data-secao='shorts']");return b&&b.classList.contains("ativo")};
const ETAPA={preparando:"lendo o vídeo",analisando:"a IA está escolhendo",gerando:"gerando os Shorts",pronto:"pronto",erro:"erro"};

/* ── menu e página ── */
SECOES.shorts={titulo:"Shorts",sub:"corta o vídeo que deu certo em Shorts verticais para trazer inscritos",abas:[["cortes","Fatiar vídeo"]]};
ULTIMA.shorts="cortes";
const nav=document.createElement("button");nav.className="item";nav.dataset.secao="shorts";
nav.innerHTML='<span class="ico"><svg viewBox="0 0 24 24"><rect x="7" y="2.5" width="10" height="19" rx="2.5"/><path d="M10.5 9.5v5l4-2.5z"/></svg></span><span class="nm"><b>Shorts</b><small>fatiar · vertical · legenda</small></span><span id="sh-bdg"></span>';
const estudioBt=$(".item[data-secao='estudio']");estudioBt.parentNode.insertBefore(nav,estudioBt.nextSibling);
nav.onclick=()=>vai("shorts");
const pag=document.createElement("section");pag.className="pag";pag.dataset.pag="shorts/cortes";pag.innerHTML='<div id="sh-main"></div>';
$("main.conteudo").appendChild(pag);
const vai0=window.vai;
window.vai=function(secao,aba){vai0(secao,aba);if(secao==="shorts")poll(true)};

function setH(el,h){if(!el||el._h===h)return;el.innerHTML=h;el._h=h}

/* ── dados ── */
async function poll(forca){
  const e=await API("/api/shorts/estado");if(!e||e.erro)return;
  S.e=e;
  const n=e.trabalhos.filter(t=>["preparando","analisando","gerando"].includes((t.estado||{}).etapa)).length;
  $("#sh-bdg").innerHTML=n?`<span class="pill on" style="padding:3px 8px;font-size:11px"><i></i>${n}</span>`:"";
  if(S.cur){const it=await API("/api/shorts/item?id="+encodeURIComponent(S.cur));if(it&&!it.erro)S.it=it;else{S.cur=null;S.it=null}}
  if(ativo()||forca)desenha();
}
setInterval(()=>{if(document.visibilityState!=="hidden")poll()},2500);

/* ── telas ── */
function desenha(){
  const m=$("#sh-main");if(!m)return;
  if(S.cur&&S.it){
    if(m.dataset.det!==S.cur){                       // o player é criado uma vez: a barra de andamento não o reinicia
      m.dataset.det=S.cur;m._h=null;
      m.innerHTML=`<div id="sh-cab"></div><div class="sh-cols"><div class="sh-esq" id="sh-esq"></div>
        <div class="sh-dir"><div class="card sh-player"><div class="sh-pl-t" id="sh-pl-t">Prévia</div><video id="sh-video" controls playsinline preload="metadata"></video>
        <div class="dica" id="sh-pl-d">Clique em ▶ Trecho para ouvir o momento no vídeo original, ou em "Ver o Short" depois de gerado.</div></div></div></div>`}
    const [cab,esq]=detalhe(S.it);setH($("#sh-cab"),cab);setH($("#sh-esq"),esq);return}
  m.dataset.det="";setH(m,inicio());filtra();
}

function barra(e){
  e=e||{};const et=e.etapa||"";
  if(et==="erro")return `<div class="card sh-erro"><b>Deu erro.</b> ${esc(e.erro||"")}</div>`;
  if(["preparando","analisando","gerando"].includes(et))
    return `<div class="card sh-and"><div class="sh-and-t"><span class="pill on"><i></i>${esc(ETAPA[et])}</span> ${esc(e.msg||"")}</div>
      <div class="sh-barra"><i style="width:${Math.max(3,Math.min(100,e.pct||0))}%"></i></div></div>`;
  return e.msg?`<div class="dica" style="margin:0 0 14px">${esc(e.msg)}</div>`:"";
}

function inicio(){
  const vs=S.e.videos||[],tr=S.e.trabalhos||[];
  const importar=`<div class="card"><h3 class="sh-h">Importar um vídeo</h3><p class="dica" style="margin:0 0 12px">Qualquer MP4 do Mac. O estúdio ouve a fala no próprio Mac (grátis) e marca o tempo de cada palavra. O arquivo fica onde está.</p>
   <div class="sh-forma">${formaBt("crop","Recorte no centro","tela cheia: bom para filmagem e pessoa falando")}${formaBt("fit","Inteiro com fundo desfocado","nada é cortado: bom para tela com texto ou gráfico")}</div>
   <button class="bt" data-sh="importar" style="margin-top:12px">Escolher vídeo no Mac…</button></div>`;
  const seus=tr.length?`<div class="card"><h3 class="sh-h">Seus Shorts</h3>${tr.map(t=>{const e=t.estado||{};
    return `<div class="sh-lin" data-sh="abrir" data-id="${esc(t.id)}"><div><b>${esc(t.nome)}</b><small>${t.tipo==="estudio"?"vídeo do estúdio":"vídeo importado"} · ${t.n_cortes?t.n_cortes+" momentos":"sem momentos ainda"} · ${t.n_feitos} Short(s) prontos</small></div>
      <span class="sh-st ${esc(e.etapa||"")}">${esc(ETAPA[e.etapa]||"")}</span></div>`}).join("")}</div>`:"";
  const grade=S.verVideos?`<input type="text" class="sh-busca" data-sh="busca" placeholder="Procurar pelo nome do vídeo…" value="${esc(S.busca||"")}">
     <div class="sh-grid">${vs.map(v=>`<div class="sh-v" data-nome="${esc((v.nome||"").toLowerCase())}"><b>${esc(v.nome)}</b><small>${esc((v.lang||"").toUpperCase())}${v.dur?" · "+esc(v.dur)+" min":""}</small>
     <button class="bt pq" data-sh="${v.tem?"abrir":"estudio"}" data-id="e-${esc(v.slug)}" data-slug="${esc(v.slug)}">${v.tem?"Abrir":"Fatiar"}</button></div>`).join("")}</div>`:"";
  const estudio=`<div class="card"><div class="sh-dobra"><div><h3 class="sh-h">Vídeos feitos pelo estúdio</h3><p class="dica" style="margin:0">Já têm o tempo de cada palavra e sabem o que é filmagem e o que é gráfico: não precisa transcrever nada.</p></div>
   ${vs.length?`<button class="bt pq" data-sh="ver-videos">${S.verVideos?"Esconder ▴":`Mostrar os ${vs.length} vídeos ▾`}</button>`:""}</div>
   ${vs.length?grade:`<div class="dica">Nenhum vídeo entregue com o tempo das palavras guardado.</div>`}</div>`;
  return `<p class="dica" style="margin:0 0 16px">Escolha um vídeo longo que já foi bem. A IA acha os momentos que funcionam sozinhos (gancho nos 2 primeiros segundos, revelação no fim), você confere e o estúdio gera cada Short em pé, com legenda grande e o gancho no topo. Os prontos vão para <b>output/&lt;vídeo&gt;/shorts</b>.</p>
  ${importar}${estudio}${seus}`;
}
function filtra(){const q=(S.busca||"").toLowerCase().trim();$$("#sh-main .sh-v").forEach(x=>x.style.display=!q||x.dataset.nome.includes(q)?"":"none")}
function formaBt(v,t,d){return `<button class="sh-op ${S.forma===v?"on":""}" data-sh="forma-nova" data-v="${v}"><b>${t}</b><small>${d}</small></button>`}

function detalhe(it){
  const e=it.estado||{},an=it.analise||{},cs=an.cortes||[],ocup=["preparando","analisando","gerando"].includes(e.etapa);
  const lido=e.etapa!=="preparando"&&!(e.etapa==="erro"&&!it.duracao);
  if(!(it.id in S.marc))S.marc[it.id]=new Set(cs.filter(c=>!c.feito).map(c=>c.k));
  const marc=S.marc[it.id];
  const topo=`<div class="sh-topo"><button class="bt pq" data-sh="voltar">← Voltar</button><h2>${esc(it.nome)}</h2>
    <small>${it.tipo==="estudio"?"vídeo do estúdio":"vídeo importado"}${it.lang?" · "+esc(it.lang.toUpperCase()):""}${it.duracao?" · "+fmt(it.duracao):""}</small>
    <span style="flex:1"></span>${it.n_feitos?`<button class="bt pq" data-sh="pasta">Abrir pasta dos Shorts</button>`:""}<button class="bt pq" data-sh="apagar" title="Apaga só o trabalho desta aba. Os Shorts já gerados ficam em output/.">Apagar</button></div>`;
  const pedir=`<div class="card sh-pedir"><div><b>${cs.length?"Escolher os momentos de novo":"Escolher os melhores momentos"}</b><small>uma chamada barata de IA (DeepSeek/AGY/Gemini/Codex)${cs.length?" · os momentos de agora são trocados":""}</small></div>
    <label>Quantos <select data-sh="n">${[3,5,6,8,10,12,15].map(x=>`<option ${x===S.n?"selected":""}>${x}</option>`).join("")}</select></label>
    <label class="sh-chk"><input type="checkbox" data-sh="claude" ${S.claude?"checked":""}> pode usar o Claude se as outras falharem</label>
    <button class="bt" data-sh="analisar" ${ocup?"disabled":""}>${cs.length?"Escolher de novo":"Escolher momentos"}</button></div>`;
  const forma=it.tipo==="importado"?`<div class="sh-forma pq">${["crop","fit"].map(v=>`<button class="sh-op ${it.forma===v?"on":""}" data-sh="forma" data-v="${v}"><b>${v==="crop"?"Recorte no centro":"Inteiro com fundo desfocado"}</b></button>`).join("")}</div>`:"";
  const lista=cs.length?`<div class="sh-acoes"><span>${marc.size} de ${cs.length} marcados</span>
     <button class="bt pq" data-sh="marca-todos">Marcar todos</button><button class="bt pq" data-sh="desmarca">Desmarcar</button>
     <button class="bt" data-sh="gerar" ${ocup||!marc.size?"disabled":""} style="border-color:rgba(var(--gold-rgb),.7);color:var(--gold2)">Gerar ${marc.size} Short(s)</button></div>
     ${cs.map(c=>corte(it,c,marc.has(c.k))).join("")}
     ${an.cta?`<div class="dica">Chamada no fim de cada Short: <b>${esc(an.cta)}</b></div>`:""}`:"";
  return [topo+barra(e),lido?pedir+forma+lista:""];
}

function corte(it,c,on){
  const risco=c.risco_yt==null?"":`<span class="sh-tag ${c.risco_yt>=50?"alto":c.risco_yt>=20?"medio":""}" title="Quanto deste Short usa filmagem de canal do YouTube (o resto é foto, banco grátis, gráfico ou imagem de IA). Mais alto = mais chance de reivindicação de Content ID.">filmagem do YouTube: ${c.risco_yt}%</span>`;
  return `<div class="card sh-c ${on?"on":""}" data-k="${c.k}">
   <div class="sh-c-top"><label class="sh-chk"><input type="checkbox" data-sh="marca" data-k="${c.k}" ${on?"checked":""}></label>
    <span class="sh-num" title="o mesmo número do arquivo em output/.../shorts">Short ${num(c)}</span>
    <span class="sh-nota" title="chance de views e inscritos, pela IA (0 a 100)">nota ${c.nota}</span>
    <span class="sh-tempo">${fmt(c.s)} → ${fmt(c.e)} · <b>${c.dur} s</b></span>${risco}${c.feito?`<span class="sh-tag ok">✓ gerado</span>`:""}
    <span style="flex:1"></span><button class="bt pq" data-sh="ouvir" data-k="${c.k}">▶ Trecho</button>${c.feito?`<button class="bt pq" data-sh="ver" data-k="${c.k}">Ver o Short</button>`:""}</div>
   <div class="sh-c-corpo">${c.feito?`<img class="sh-thumb" title="Short ${num(c)}" src="/shorts/arq/${esc(it.id)}/${String(c.k).padStart(2,"0")}.jpg?t=${c.feito_t}" data-sh="ver" data-k="${c.k}">`:""}
    <div class="sh-campos"><label>Título do Short<input type="text" data-sh="campo" data-f="titulo" data-k="${c.k}" value="${esc(c.titulo)}"></label>
    <label>Gancho no topo da tela<input type="text" data-sh="campo" data-f="gancho" data-k="${c.k}" value="${esc(c.gancho)}"></label>
    <label>Descrição<textarea rows="2" data-sh="campo" data-f="descricao" data-k="${c.k}">${esc(c.descricao)}</textarea></label>
    <div class="dica">💡 ${esc(c.porque)}</div>
    <div class="sh-ajuste"><span>Começa</span><button class="bt pq" data-sh="aj" data-k="${c.k}" data-c="de_mais" data-v="-1" title="uma frase antes">− frase</button><button class="bt pq" data-sh="aj" data-k="${c.k}" data-c="de_mais" data-v="1" title="uma frase depois">+ frase</button>
     <span>Termina</span><button class="bt pq" data-sh="aj" data-k="${c.k}" data-c="ate_mais" data-v="-1">− frase</button><button class="bt pq" data-sh="aj" data-k="${c.k}" data-c="ate_mais" data-v="1">+ frase</button>
     <button class="bt pq" data-sh="texto" data-k="${c.k}">Ver o texto</button></div></div></div></div>`;
}

/* ── prévia ── */
function toca(src,ini,fim,titulo,vertical){
  const v=$("#sh-video");if(!v)return;
  v.classList.toggle("vert",!!vertical);
  if(v.dataset.src!==src){v.src=src;v.dataset.src=src;v.load()}
  S.tocando=fim!=null?{fim}:null;
  const vai=()=>{v.currentTime=ini||0;v.play().catch(()=>{})};
  if(v.readyState>=1)vai();else v.addEventListener("loadedmetadata",vai,{once:true});
  $("#sh-pl-t").textContent=titulo;
  $("#sh-pl-d").textContent=vertical?"O Short pronto, como vai para o YouTube.":"Trecho no vídeo original (o Short sai em pé, com legenda e gancho).";
  v.scrollIntoView({block:"nearest",behavior:"smooth"});
}
document.addEventListener("timeupdate",ev=>{const v=ev.target;if(v.id==="sh-video"&&S.tocando&&v.currentTime>=S.tocando.fim){v.pause();S.tocando=null}},true);

/* ── ações ── */
const achaC=k=>((S.it&&S.it.analise&&S.it.analise.cortes)||[]).find(c=>c.k===+k);
async function age(d,el){
  const a=d.sh,id=S.cur;
  if(a==="abrir"){S.cur=d.id;S.it=null;return poll(true)}
  if(a==="voltar"){S.cur=null;S.it=null;return poll(true)}
  if(a==="estudio"){const r=await API("/api/shorts/novo",{slug:d.slug});if(r.erro)return toast(r.erro);S.cur=r.id;return poll(true)}
  if(a==="forma-nova"){S.forma=d.v;return desenha()}
  if(a==="ver-videos"){S.verVideos=!S.verVideos;desenha();filtra();if(S.verVideos){const b=$("#sh-main .sh-busca");if(b)b.focus()}return}
  if(a==="importar"){toast("Escolha o vídeo na janela do Finder…");const r=await API("/api/shorts/escolher",{});
    if(r.erro)return toast(r.erro);if(!r.caminho)return;
    const n=await API("/api/shorts/novo",{caminho:r.caminho,forma:S.forma});if(n.erro)return toast(n.erro);S.cur=n.id;return poll(true)}
  if(a==="analisar"){const r=await API("/api/shorts/analisar",{id,n:S.n,claude:S.claude});if(r.erro)return toast(r.erro);delete S.marc[id];return poll(true)}
  if(a==="forma"){await API("/api/shorts/forma",{id,forma:d.v});toast("Vale para os próximos Shorts gerados");return poll(true)}
  if(a==="marca"){const s=S.marc[id];el.checked?s.add(+d.k):s.delete(+d.k);return desenha()}
  if(a==="marca-todos"){S.marc[id]=new Set(S.it.analise.cortes.map(c=>c.k));return desenha()}
  if(a==="desmarca"){S.marc[id]=new Set();return desenha()}
  if(a==="gerar"){const ks=[...S.marc[id]];const r=await API("/api/shorts/gerar",{id,ks});if(r.erro)return toast(r.erro);
    toast(`Gerando ${ks.length} Short(s)…`);S.marc[id]=new Set();return poll(true)}
  if(a==="ouvir"){const c=achaC(d.k);if(c)toca(`/shorts/arq/${encodeURIComponent(id)}/fonte`,c.s,c.e+0.3,`Short ${num(c)} · ${c.titulo}`,false);return}
  if(a==="ver"){const c=achaC(d.k);if(c)toca(`/shorts/arq/${encodeURIComponent(id)}/${String(c.k).padStart(2,"0")}.mp4?t=${c.feito_t}`,0,null,`Short ${num(c)} · ${c.titulo}`,true);return}
  if(a==="aj"){const r=await API("/api/shorts/editar",{id,k:+d.k,[d.c]:+d.v});if(r.erro)return toast(r.erro);return poll(true)}
  if(a==="texto"){const r=await API("/api/shorts/texto?id="+encodeURIComponent(id)+"&k="+d.k);if(r.erro)return toast(r.erro);
    const c=achaC(d.k);const box=el.closest(".sh-campos");let t=box.querySelector(".sh-texto");
    if(t){t.remove();return}t=document.createElement("div");t.className="sh-texto";t.textContent=r.texto;box.appendChild(t);return}
  if(a==="pasta"){const r=await API("/api/shorts/abrir",{id});if(r.erro)toast(r.erro);return}
  if(a==="apagar"){if(!confirm("Apagar este trabalho da aba Shorts? Os Shorts já gerados continuam em output/."))return;
    const r=await API("/api/shorts/apagar",{id});if(r.erro)return toast(r.erro);S.cur=null;S.it=null;return poll(true)}
}
document.addEventListener("click",ev=>{const el=ev.target.closest("[data-sh]");if(!el||!el.closest("#sh-main"))return;
  const a=el.dataset.sh;if(["n","claude","campo","marca","busca"].includes(a))return;if(el.disabled)return;age(el.dataset,el)});
document.addEventListener("input",ev=>{const el=ev.target;if(el.dataset&&el.dataset.sh==="busca"&&el.closest("#sh-main")){S.busca=el.value;filtra()}});
document.addEventListener("change",async ev=>{const el=ev.target;if(!el.closest||!el.closest("#sh-main")||!el.dataset.sh)return;
  const a=el.dataset.sh;
  if(a==="n"){S.n=+el.value;return}
  if(a==="claude"){S.claude=el.checked;return}
  if(a==="marca")return age(el.dataset,el);
  if(a==="campo"){const r=await API("/api/shorts/editar",{id:S.cur,k:+el.dataset.k,[el.dataset.f]:el.value});
    if(r.erro)return toast(r.erro);toast("Salvo");const c=achaC(el.dataset.k);if(c)c[el.dataset.f]=el.value}
});

poll();
})();
