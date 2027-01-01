/* Roteiros (Doc Geral Studio): tela do gerador de roteiros. Carregado pelo ui.html depois da tela principal.
   Usa o que o ui.html já tem: API(), esc(), toast(), vai(), SECOES, ULTIMA, $, $$. */
(function(){
"use strict";
if(typeof SECOES==="undefined"||typeof API!=="function") return;

const R={e:{canais:[],referencias:[],jobs:[],historico:[],estilos:[],presets:{},roles:{},agora:0,deepseek:false},skew:0,view:"home",cur:null,tab:"rot",fila:[],ver:null,conex:null};
/* 22/dez: o F5 mantém o canal e a aba abertos */
try{const g=JSON.parse(sessionStorage.getItem("dg-rot")||"null");if(g&&g.cur){R.view="canal";R.cur=g.cur;R.tab=g.tab||"rot"}}catch(e){}
const DUR={1500:"~10 min",3000:"~20 min",3750:"~25 min",4500:"~30 min",6000:"~40 min",7500:"~50 min",9000:"~1h",12000:"~1h20",18000:"~2h",27000:"~3h"};
const PROV={"agy-cli":"AGY Ultra","claude-cli":"Claude","codex-cli":"ChatGPT",deepseek:"DeepSeek",anthropic:"Anthropic API",openai:"OpenAI API"};
const ROLES={plan:"Plano / estrutura",draft:"Escrita dos capítulos",qa:"Revisão",desc:"Descrição",blueprint:"Análise de referência e guia cultural",research:"Pesquisa web (agy-cli, codex-cli ou claude-cli)"};
const agora=()=>Date.now()/1000+R.skew;
const fmt=s=>{s=Math.max(0,Math.round(s));return Math.floor(s/60)+":"+String(s%60).padStart(2,"0")};
const canal=()=>R.e.canais.find(c=>c.id===R.cur);
const nomeEstilo=id=>{const s=R.e.estilos.find(x=>x.id===id);return s?s.nome:""};
const ativo=()=>$(".item[data-secao='roteiros']").classList.contains("ativo");
const pagAtual=()=>($(".pag.ativo")||{dataset:{}}).dataset.pag||"";

/* ── menu e páginas (criados aqui para o ui.html mudar só uma linha) ── */
SECOES.roteiros={titulo:"Roteiros",sub:"canais, referências e roteiros prontos para a produção",abas:[["canais","Canais"],["andamento","Andamento e prontos"],["motores","Motores de IA"]]};
ULTIMA.roteiros="canais";
const nav=document.createElement("button");nav.className="item";nav.dataset.secao="roteiros";
nav.innerHTML='<span class="ico"><svg viewBox="0 0 24 24"><path d="M6 3h9l4 4v14H6z"/><path d="M14 3v5h5M9 12h7M9 16h7"/></svg></span><span class="nm"><b>Roteiros</b><small>canais · referências · gerar</small></span><span id="rt-bdg"></span>';
const estudioBt=$(".item[data-secao='estudio']");estudioBt.parentNode.insertBefore(nav,estudioBt);
nav.onclick=()=>vai("roteiros");
const conteudo=$("main.conteudo");
[["canais",'<div id="rt-canais"></div>'],["andamento",'<div id="rt-and"></div>'],["motores",'<div id="rt-mot"></div>']].forEach(([k,h])=>{
  const s=document.createElement("section");s.className="pag rt-card";s.dataset.pag="roteiros/"+k;s.innerHTML=h;conteudo.appendChild(s)});
const vai0=window.vai;
window.vai=function(secao,aba){vai0(secao,aba);if(secao==="roteiros")entra(aba||ULTIMA.roteiros)};

function entra(aba){
  if(aba==="canais")desenha();
  if(aba==="andamento")desenhaAnd();
  if(aba==="motores")desenhaMot();
  poll();
}

/* ── dados ── */
/* só troca o HTML quando mudou: senão o "Ver estrutura" fechava a cada 2,5 s */
function setH(el,h){if(el._h===h)return;const ab=[...el.querySelectorAll("details")].map(d=>d.open);el.innerHTML=h;el._h=h;el.querySelectorAll("details").forEach((d,i)=>{if(ab[i])d.open=true})}
async function poll(){
  const e=await API("/api/rot/estado");if(e.erro)return;
  R.skew=e.agora-Date.now()/1000;R.e=e;
  const n=e.jobs.filter(j=>j.status==="rodando"&&j.tipo==="roteiro").length;
  $("#rt-bdg").innerHTML=n?`<span class="pill on" style="padding:3px 8px;font-size:11px"><i></i>${n}</span>`:"";
  const primeiro=!R.pronto;R.pronto=true;
  if(ativo()){if(primeiro&&pagAtual()==="roteiros/canais")desenha();dinamico()}
  perguntaClaude(e.jobs||[]);
}
/* 7/dez: as outras IAs sem cota → o trabalho PAUSA e pergunta antes de gastar o limite do Claude (aparece em qualquer tela) */
function botoesClaude(j){
  return `<div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:10px">
   <button class="bt" style="border-color:rgba(var(--gold-rgb),.7);color:var(--gold2)" data-rt="claude-resp" data-j="${j.id}" data-e="tentar" title="Colocou crédito ou renovou a IA? Tenta de novo">↻ Tentar de novo</button>
   <button class="bt" data-rt="claude-resp" data-j="${j.id}" data-e="gpt" title="O ChatGPT (Codex) assume este roteiro até o fim">Continuar com o GPT</button>
   <button class="bt" data-rt="claude-resp" data-j="${j.id}" data-e="claude" title="Usa o Claude até o fim DESTE roteiro: gasta o seu limite de 5 h">Continuar com o Claude</button>
   <button class="bt pq" data-rt="claude-resp" data-j="${j.id}" data-e="cancelar">Cancelar</button></div>`}
function perguntaClaude(jobs){
  const pend=jobs.filter(j=>j.pede_claude);
  let box=document.getElementById("rt-claude-pop");
  if(!pend.length){if(box)box.remove();return}
  if(!box){box=document.createElement("div");box.id="rt-claude-pop";
    box.style.cssText="position:fixed;right:20px;bottom:20px;z-index:10000;max-width:460px;display:flex;flex-direction:column;gap:10px";
    document.body.appendChild(box)}
  const h=pend.map(j=>{const p=j.pede_claude;return `<div class="card" style="margin:0;padding:16px 18px;border:1px solid rgba(var(--gold-rgb),.6);box-shadow:0 10px 30px rgba(0,0,0,.45)">
   <div style="font-weight:700;margin-bottom:4px">⏸ Roteiro pausado: sem IA de reserva</div>
   <div class="rt-sub"><b>${esc(j.titulo)}</b> · etapa: ${esc(p.etapa)}</div>
   <div class="rt-sub" style="margin-top:6px">As outras IAs não responderam${(p.motivos||[]).length?":":"."}</div>
   ${(p.motivos||[]).map(m=>`<div class="rt-sub" style="opacity:.8">• ${esc(m)}</div>`).join("")}
   <div class="rt-sub" style="margin-top:6px"><b>Continuar com o GPT</b> passa o texto para o ChatGPT. Se colocou crédito no DeepSeek, clique em <b>Tentar de novo</b>. <b>Continuar com o Claude</b> usa o seu limite de 5 h até o fim deste roteiro (pesquisa na web pelo Claude gasta muito).</div>
   ${botoesClaude(j)}</div>`}).join("");
  if(box._h!==h){box.innerHTML=h;box._h=h}
}
setInterval(()=>{if(document.visibilityState!=="hidden")poll()},2500);
setInterval(()=>$$(".rt-tm").forEach(x=>x.textContent=fmt(agora()-(+x.dataset.s))),1000);
poll();

/* ── pedaços de HTML ── */
function bpHtml(b){
  const li=a=>(a||[]).map(x=>`<li>${esc(typeof x==="string"?x:Object.values(x).join(" — "))}</li>`).join("");
  return `<div class="rt-bp"><button class="bt pq" data-rt="copiar-bp" style="float:right">Copiar tudo</button>${b.dna_summary?`<h4>DNA do canal</h4>${esc(b.dna_summary)}`:""}<h4>Hook</h4>${esc((b.hook||{}).type||"")} — ${esc((b.hook||{}).technique||"")}
  <h4>Estrutura (desenvolvimento)</h4><ul>${(b.structure||[]).map(a=>`<li><b>${esc(a.act)}</b> (${esc(a.pct_range)}%): ${esc(a.function)}</li>`).join("")}</ul>
  <h4>Rehooks</h4><ul>${(b.rehooks||[]).map(r=>`<li>aos ${esc(r.at_pct)}%: ${esc(r.technique)}</li>`).join("")}</ul>
  <h4>Microtensões</h4><ul>${li(b.microtension_techniques)}</ul><h4>Curva de tensão</h4>${esc(b.tension_curve)}
  <h4>Payoffs</h4>${esc(b.payoff_pattern)}<h4>Conclusão</h4>${esc((b.ending||{}).type)} — ${esc((b.ending||{}).technique)}
  ${(b.variations||[]).length?`<h4>Variações entre as referências</h4><ul>${li(b.variations)}</ul>`:""}
  <h4>Elementos culturais a adaptar</h4><ul>${(b.culture_bound_elements||[]).map(c=>`<li>${esc(c.element)} → ${esc(c.adaptation_hint)}</li>`).join("")}</ul></div>`;
}
function etapasHtml(et,fim,tl){
  let o=[];
  if(tl)o=Object.entries(tl).map(([k,v])=>`<span>${esc(k)} ${fmt(v)}</span>`);
  else et.forEach((s,i)=>{const f=i+1<et.length?et[i+1][1]:fim;o.push(`<span>${esc(s[0])} ${fmt(f-s[1])}${i+1===et.length?" …":""}</span>`)});
  return `<div class="rt-chips">${o.join("")}</div>`;
}
function usoHtml(u){
  if(!u)return"";const k=n=>n>=1000?Math.round(n/1000)+"k":n;
  return Object.entries(u).map(([p,r])=>`${PROV[p]||p}: ${r.calls} chamadas${r.in||r.out?` · ${k(r.in+(r.cache||0))} entrada / ${k(r.out)} saída`:""}`).join(" &nbsp;|&nbsp; ");
}
function jobHtml(j){
  const c=R.e.canais.find(x=>x.id===j.canal);
  const t=`<div class="t">${j.ordem?`<span class="rt-etapa">${j.ordem}/${j.lote_n}</span> `:""}<b>${esc(j.titulo)}</b>${c&&R.view!=="canal"?` <span class="rt-sub">· ${esc(c.name)}</span>`:""}`;
  if(j.status==="erro"){
    const pr=j.parado;let bt="";
    if(pr&&pr.pode){const m=(pr.nomes||[]).length;
      bt=`<div style="margin-top:8px;display:flex;gap:8px;align-items:center;flex-wrap:wrap"><span class="rt-sub">Seguir com</span><input type="number" min="2" max="${m}" value="${m}" id="rt_pn_${j.id}" style="width:70px"><span class="rt-sub">${esc(pr.item||"itens")} (o que já foi verificado: ${esc((pr.nomes||[]).join(", "))})</span><button class="bt pq" data-rt="continuar-parado" data-j="${j.id}">Ajustar o título e continuar</button></div>`}
    bt+=`<div style="margin-top:8px;display:flex;gap:8px;flex-wrap:wrap">${j.refazer?`<button class="bt pq" data-rt="ajustar-abre" data-j="${j.id}">✏️ Ajustar e tentar de novo</button>`:""}<button class="bt pq" data-rt="job-tirar" data-j="${j.id}">✕ Tirar da lista</button></div>`;
    return `<div class="rt-job">${t}<div class="rt-err">${esc(j.erro)}</div>${bt}</div></div>`}
  if(j.pede_claude)return `<div class="rt-job">${t}<div class="rt-warn">⏸ pausado na ${esc(j.pede_claude.etapa)}: as outras IAs não responderam. Escolha:</div>${botoesClaude(j)}</div></div>`;
  const canc=j.tipo==="roteiro"?`<button class="bt pq" data-rt="job-cancelar" data-j="${j.id}" title="Parar este roteiro">✕ Cancelar</button>`:"";
  return `<div class="rt-job">${t}<div class="rt-sub">${esc(j.ultima)}</div>${etapasHtml(j.etapas,agora())}<div class="rt-bar"><i></i></div></div>
   <span class="rt-tm" data-s="${j.inicio||j.criado}"></span><span class="rt-etapa">${esc(j.etapa)}</span>${canc}</div>`;
}
function seloDados(h){
  const d=h.dados;if(!d)return"";
  if(d.verificado)return `<div class="rt-sub" style="color:#6fcf97">✓ dados conferidos por 2ª fonte · ${d.confirmados} confirmados${d.contraditos?` · ${d.contraditos} corrigidos`:""}${d.frases_corrigidas?` · ${d.frases_corrigidas} frase(s) ajustadas`:""}${d.sem_verificar?` · ${d.sem_verificar} atribuídos à fonte`:""}</div>`;
  return `<div class="rt-sub" style="color:var(--gold2)">⚠ sem 2ª fonte (IA de conferência sem cota): números atribuídos à fonte e auditados · ${d.frases_corrigidas||0} frase(s) ajustadas <button class="bt pq" data-rt="conferir" data-dir="${h.dir}" title="Gasta IA: confere os números por uma 2ª fonte e corrige o texto. Faça ANTES de enviar para a produção.">🔎 Conferir ${(h.producao||{}).ok?"(já enviado: só vale se ainda estiver na fila)":"antes de enviar"}</button></div>`}
function popInfo(dir){
  const h=R.e.historico.find(x=>x.dir===dir);if(!h)return;
  const lin=(a,b)=>`<div class="rt-info"><span>${a}</span><b>${b}</b></div>`;
  popup("Detalhes do roteiro",`<p style="margin:0 0 12px;line-height:1.45"><b>${esc(h.title)}</b></p>
   ${lin("Palavras",h.words.toLocaleString("pt-BR"))}${lin("Feito em",fmt(h.seconds))}${lin("Criado",new Date(h.created*1000).toLocaleString("pt-BR"))}
   ${h.timeline?`<h4 class="rt-info-t">Etapas</h4>${etapasHtml([],0,h.timeline)}`:""}
   ${h.usage?`<h4 class="rt-info-t">IAs usadas</h4><div class="rt-sub" style="line-height:1.7">${usoHtml(h.usage).split(" &nbsp;|&nbsp; ").join("<br>")}</div>`:""}
   ${h.dados?`<h4 class="rt-info-t">Conferência dos dados</h4>${seloDados(h)}`:""}
   <h4 class="rt-info-t">Ficha de variação</h4><div id="rt_ficha" class="rt-sub">comparando…</div>
   <div class="bts" style="display:flex;gap:6px;flex-wrap:wrap;margin-top:16px"><a class="bt pq" href="/rot/zip/${h.dir}" download>⬇ Tudo .zip</a>${h.ordem&&h.lote_n>1&&!h.adaptado_de?`<a class="bt pq" href="/rot/zip/lote_${h.lote}" download>⬇ Envio todo (em ordem)</a>`:""}${(h.producao||{}).ok?`<button class="bt pq" data-rt="enviar" data-dir="${h.dir}" data-reenvia="1">↻ Mandar para produção de novo</button>`:""}</div>`);
 if(window.fichaEm) window.fichaEm(document.getElementById("rt_ficha"),dir);
}
function prontoHtml(h){
  const p=h.producao||{},c=R.e.canais.find(x=>x.id===h.profile),d=h.dados;
  const prod=p.ok?`<button class="bt pq rt-enviado" data-ir="estudio/andamento" title="Ver o andamento">✓ Enviado</button>`
    :`<button class="bt pq" style="border-color:rgba(var(--gold-rgb),.6);color:var(--gold2)" data-rt="enviar" data-dir="${h.dir}">▶ Produzir</button>`;
  return `<div class="rt-job rt-pronto" data-dir="${h.dir}"><input type="checkbox" class="rt_hist_sel" data-dir="${h.dir}"><div class="t">${h.num?`<span class="rt-num">${String(h.num).padStart(2,"0")}</span> `:""}${h.adaptado_de&&h.lang_iso?`<span class="rt-lang" title="${esc(h.idioma||"")}">${esc(h.lang_iso.toUpperCase())}</span> `:""}<b>${esc(h.title)}</b>
   <div class="rt-sub">${c&&R.view!=="canal"?esc(c.name)+" · ":""}${h.words.toLocaleString("pt-BR")} palavras · ${new Date(h.created*1000).toLocaleDateString("pt-BR")}${h.venda?" · com venda":""}${d&&!d.verificado?' · <span style="color:var(--gold2)">⚠ dados sem 2ª fonte</span>':""}</div>
   ${p.ok===false&&p.erro?`<div class="rt-err">produção recusou: ${esc(p.erro)}</div>`:""}</div>
   <div class="bts">${prod}<button class="bt pq" data-rt="ver" data-dir="${h.dir}" data-f="roteiro.txt">Ver</button><a class="bt pq" href="/rot/arq/${h.dir}/roteiro.txt?baixar=1${h.nq?"&n="+h.nq:""}" download title="Baixar o texto">⬇</a>${h.adaptado_de?"":`<button class="bt pq" data-rt="adaptar-abre" data-dir="${h.dir}" title="Adaptar para outros idiomas">🌍</button>`}<button class="bt pq" data-rt="editar-titulo" data-dir="${h.dir}" title="Editar título">✏️</button><button class="bt pq" data-rt="info" data-dir="${h.dir}" title="Detalhes: etapas, IAs, dados e downloads">ⓘ</button><button class="bt pq" data-rt="apagar" data-dir="${h.dir}" title="Apagar">🗑</button></div></div>`;
}
function histHtml(lista){
  const dirs=new Set(lista.map(h=>h.dir)),filhos={};
  lista.forEach(h=>{if(h.adaptado_de&&dirs.has(h.adaptado_de))(filhos[h.adaptado_de]=filhos[h.adaptado_de]||[]).push(h)});
  return lista.filter(h=>!(h.adaptado_de&&dirs.has(h.adaptado_de))).map(h=>{
    const fs=(filhos[h.dir]||[]).sort((x,y)=>(x.idioma||"").localeCompare(y.idioma||""));
    return prontoHtml(h)+(fs.length?`<details class="rt-filhos"><summary>🌍 ${fs.length} adaptaç${fs.length>1?"ões":"ão"} · ${fs.map(x=>esc((x.lang_iso||"").toUpperCase()||x.idioma)).join(" · ")}</summary>${fs.map(prontoHtml).join("")}</details>`:"")}).join("")
}
/* 16/dez: abas "Do dia" e "Todos", para achar o que acabou de ser gerado */
function prontosHtml(lista){
  const hoje=new Date().toDateString(),dia=lista.filter(h=>new Date(h.created*1000).toDateString()===hoje),aba=R.dia||"hoje";
  const bt=(k,t,n)=>`<button class="${aba===k?"ativo":""}" data-rt="dia" data-dia="${k}">${t} (${n})</button>`;
  /* 26/dez: no "do dia" a contagem comeca em 01 (por canal) e os novos ficam em cima, como em "Todos"; adaptacao leva o numero do pai */
  const conta={},nd={};[...dia].sort((x,y)=>(x.created||0)-(y.created||0)).forEach(h=>{if(!(h.adaptado_de&&nd[h.adaptado_de]))nd[h.dir]=conta[h.profile]=(conta[h.profile]||0)+1});
  const doDia=dia.map(h=>{const n=nd[h.dir]||nd[h.adaptado_de];return {...h,num:n,nq:n}});
  return `<div class="rt-tabs rt-dias">${bt("hoje","Roteiros do dia",dia.length)}${bt("todos","Todos",lista.length)}</div>`+
    (histHtml([...(aba==="hoje"?doDia:lista)].sort((x,y)=>(y.created||0)-(x.created||0)))||`<span class="rt-sub">${aba==="hoje"?"Nenhum roteiro gerado hoje ainda. Os anteriores estão na aba Todos.":"Nenhum roteiro gerado ainda."}</span>`);
}
/* popup simples (organização): fecha no X, fora do quadro ou Esc */
function popup(titulo,corpo){
  fechaPopup();const m=document.createElement("div");m.className="rt-modal";m.id="rt-modal";
  m.innerHTML=`<div class="rt-modal-box"><button class="rt-modal-x" data-rt="pop-fecha" aria-label="Fechar">✕</button><h2>${titulo}</h2>${corpo}</div>`;
  m.addEventListener("mousedown",ev=>{if(ev.target===m)fechaPopup()});document.body.appendChild(m);return m;
}
function fechaPopup(){const m=$("#rt-modal");if(m&&m.parentNode)m.parentNode.removeChild(m);if(R.audio){try{R.audio.pause()}catch(e){}}}
document.addEventListener("keydown",ev=>{if(ev.key==="Escape")fechaPopup()});
const IDIOMAS=["Inglês (EUA)","Inglês (Reino Unido)","Espanhol (Espanha)","Espanhol (México)","Francês (França)","Alemão","Italiano","Português (Brasil)","Português (Portugal)","Holandês","Polonês","Tcheco","Russo","Ucraniano","Turco","Árabe","Hindi","Japonês","Coreano","Chinês (Mandarim)","Indonésio","Vietnamita","Tailandês","Sueco","Grego","Romeno","Húngaro"];
async function popApagar(dirs){
  const r=await API("/api/rot/roteiro/videos",{dirs});
  if(r.erro)return toast(r.erro);
  const vs=r.videos||[],n=dirs.length,vivo=vs.some(v=>v.estado==="rodando agora");
  R.apagar=dirs;
  popup(n>1?`Apagar ${n} roteiros`:"Apagar roteiro",`${vs.length?`<label class="rt-chk"><input type="checkbox" id="rt_ap_video"><span><b>Apagar também o vídeo do meu computador</b> (${vs.length})</span></label>
     <div class="rt-sub" style="margin:6px 0 10px 26px;line-height:1.7">${vs.map(v=>`${esc(v.nome)} · ${esc(v.estado)}`).join("<br>")}</div>
     <p class="dica" style="margin:0 0 6px">Marcando, o projeto e o MP4 entregue (com os Shorts dele) são apagados de vez, sem ir para a Lixeira.${vivo?" <b>Há vídeo rodando agora: ele será parado.</b>":""} Sem marcar, só o roteiro sai.</p>`
    :`<p class="dica" style="margin:0 0 6px">${n>1?"Estes roteiros não têm":"Este roteiro não tem"} vídeo no computador.</p>`}
   <div class="rt-ctrl" style="display:flex;gap:10px"><button class="bt perigo" data-rt="apagar-ok">🗑 Apagar</button><button class="bt" data-rt="pop-fecha">Cancelar</button></div>`);
}
function popAdaptar(dir){
  const h=R.e.historico.find(x=>x.dir===dir)||{};
  const feitos=new Set(R.e.historico.filter(x=>x.adaptado_de===dir).map(x=>(x.idioma||"").toLowerCase()));
  const norm=t=>String(t||"").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g,"").split(/[ (]/)[0];
  const lista=IDIOMAS.filter(i=>norm(i)!==norm(h.idioma));
  popup("🌍 Adaptar para outros idiomas",`<p class="dica" style="margin:0 0 10px"><b>${esc(h.title||"")}</b> <span class="rt-sub">(${esc(h.idioma||"")})</span><br>Marque os idiomas e clique em Adaptar. Cada um vira um roteiro filho, todos ao mesmo tempo. Não é tradução: é adaptação cultural para o público daquele idioma.</p>
   <div class="rt-idiomas">${lista.map(i=>`<label class="rt-chk"><input type="checkbox" class="rt_ad_i" value="${esc(i)}"><span>${esc(i)}${feitos.has(i.toLowerCase())?' <span class="rt-sub">· já adaptado</span>':""}</span></label>`).join("")}</div>
   <label class="eyebrow">Outro idioma (opcional)</label><input type="text" id="rt_ad_outro" placeholder="Ex.: Norueguês (Noruega)">
   <div class="rt-ctrl"><button class="rt-ouro" data-rt="adaptar" data-dir="${esc(dir)}">Adaptar</button></div>`);
}
async function popVozCanal(){
  const c=canal();if(!c)return;
  const m=popup(`🎙 Voz do canal “${esc(c.name)}”`,`<p class="dica" style="margin:0 0 8px">Idioma do canal: <b>${esc(c.language)}</b> · estilo atual: <b>${esc(nomeEstilo(c.estilo)||"não escolhido")}</b></p>
   <div id="rt_vc_voz_box"><span class="rt-sub">Carregando as vozes…</span></div>
   <div class="rt-ctrl" style="display:flex;align-items:center;gap:14px"><button class="rt-ouro" id="rt_vc_ok" data-rt="voz-canal-ok" disabled>Salvar voz</button><button class="bt" id="rt_vc_limpar" data-rt="voz-canal-limpar" style="margin-left:auto">Limpar (usa a do estilo)</button><span id="rt_vc_resumo"></span></div>`);
  const box=m.querySelector("#rt_vc_voz_box"),ok=m.querySelector("#rt_vc_ok");
  let dp=R.dpv;if(!dp){dp=await fetch("/api/darkplanner/vozes",{headers:{"X-DG":"1"}}).then(r=>r.json()).catch(()=>({vozes:[]}));if(!dp.erro)R.dpv=dp}
  if(dp.erro||!(dp.vozes||[]).length){box.innerHTML=`<span class="rt-sub">Não consegui listar as vozes (${esc(dp.erro||"vazio")}).</span>`;ok.disabled=false;return}
  const iso=c.lang_iso||"",favs=new Set((dp.favoritas||[]).map(String)),atual=dp.vozes.find(v=>v.id===c.voz_dp);
  R.ev={vozes:dp.vozes,favs,iso,estilo:"",sel:(atual&&(!iso||atual.idioma===iso))?atual.id:"",fav:false,todos:!iso,q:"",precisa:true,evOrigem:"canal"};
  box.innerHTML=`<label class="eyebrow">Voz da narração em ${esc(c.language||"este idioma")}</label>
   <div class="rt-voz-filtros"><input type="search" id="rt_ev_q" placeholder="Buscar voz, sotaque…"><button class="bt pq" data-rt="voz-fav" type="button">★ Favoritas</button><button class="bt pq" data-rt="voz-todos" type="button" ${iso?"":"hidden"}>Todos os idiomas</button><span class="rt-sub" id="rt_ev_n"></span></div>
   <div class="rt-voz-lista" id="rt_ev_lista"></div>`;
  m.querySelector("#rt_ev_q").addEventListener("input",e=>{R.ev.q=e.target.value;evLista()});
  evLista();
}
function evLista(){
  const E=R.ev,box=$("#rt_ev_lista");if(!box)return;
  const q=(E.q||"").toLowerCase();
  // Inclui vozes multilíngues (v.multilingue=true) além do idioma exato
  const vs=E.vozes.filter(v=>(E.todos||!E.iso||v.idioma===E.iso||v.multilingue)&&(!E.fav||E.favs.has(v.id))&&(!q||(v.nome+" "+v.sotaque+" "+v.genero).toLowerCase().includes(q)))
    .sort((a,b)=>(E.favs.has(b.id)-E.favs.has(a.id))||a.nome.localeCompare(b.nome));
  const top=box.scrollTop;
  box.innerHTML=`${E.iso&&!E.todos&&E.evOrigem!=="enviar"?`<div class="rt-warn" style="margin-bottom:8px;padding:8px;background:rgba(var(--gold-rgb),.15);border:1px solid var(--gold);border-radius:8px;font-size:12px">⚠ <b>Atenção:</b> As prévias do DarkPlanner <b>não mudam de idioma</b> — todas tocam em PT-BR. A voz <b>final no vídeo</b> sai no idioma correto. O Fish Audio tem prévias corretas por idioma.</div>`:""}${vs.map(v=>`<div class="rt-voz ${E.sel===v.id?"on":""}" data-rt="voz-sel" data-id="${esc(v.id)}">
    <button class="rt-voz-play" data-rt="voz-play" data-id="${esc(v.id)}" title="${v.multilingue?'Voz multilíngue — a prévia é genérica (PT-BR), mas a voz final sai no idioma do roteiro':'Ouvir a amostra'}" type="button">▶</button>
    <div class="rt-voz-nome"><b>${E.favs.has(v.id)?'<span class="rt-voz-fav">★</span> ':""}${esc(v.nome)}</b>
      <span class="rt-sub">${[v.sotaque,v.genero==="male"?"masculina":v.genero==="female"?"feminina":v.genero,E.estilo===v.id?"voz do estilo":"",v.multilingue?"🌐 multilíngue":"",v.idioma&&E.iso&&v.idioma!==E.iso&&!v.multilingue?"idioma da voz: "+v.idioma.toUpperCase():""].filter(Boolean).map(esc).join(" · ")}</span></div>
    <span class="rt-voz-ok">${E.sel===v.id?"✓":""}</span></div>`).join("")||`<div class="rt-sub" style="padding:14px">Nenhuma voz com esse filtro.${E.iso&&!E.todos?" Tente “Todos os idiomas”. ":""}</div>`}`;
  box.scrollTop=top;
  const n=$("#rt_ev_n");if(n)n.textContent=`${vs.length} voz${vs.length===1?"":"es"}`;
  const sel=E.vozes.find(v=>v.id===E.sel);
  const disabled=E.precisa&&!E.sel;
  const aviso = sel && E.iso && sel.idioma && sel.idioma!==E.iso && !sel.multilingue
    ? `<span class="rt-err" style="display:inline">· é uma voz em ${esc(sel.idioma).toUpperCase()}: pode sair com sotaque</span>`
    : (sel && sel.multilingue ? `<span class="rt-ok" style="display:inline">· 🌐 voz multilíngue (serve para qualquer idioma)</span>` : "");
  // Botão do popup "Enviar para produção"
  const ok1=$("#rt_ev_ok");if(ok1)ok1.disabled=disabled;
  const r1=$("#rt_ev_resumo");if(r1)r1.innerHTML=sel?`Voz escolhida: <b>${esc(sel.nome)}</b>${aviso}`:`<span class="rt-sub">Escolha a voz da narração.</span>`;
  // Botão do popup "Voz do canal" (Ajustes)
  const ok2=$("#rt_vc_ok");if(ok2)ok2.disabled=disabled;
  const r2=$("#rt_vc_resumo");if(r2)r2.innerHTML=sel?`Voz escolhida: <b>${esc(sel.nome)}</b>${aviso}`:`<span class="rt-sub">Escolha a voz da narração.</span>`;
}
async function popEnviar(dir,reenvia){
  const h=R.e.historico.find(x=>x.dir===dir)||{},c=R.e.canais.find(x=>x.id===h.profile)||{},ev=c.estilo_voz||{};
  if(!c.estilo)return toast("Escolha o estilo de edição do canal em Ajustes antes de enviar para a produção.");
  const m=popup("▶ Enviar para a produção",`<p class="dica" style="margin:0 0 8px"><b>${esc(h.title||"")}</b><br><span class="rt-lang">${esc((h.lang_iso||"").toUpperCase())} ${esc(h.idioma||"")}</span> <span class="rt-sub">estilo “${esc(nomeEstilo(c.estilo)||c.estilo)}”</span></p>
   ${h.adaptado_de?`<div class="rt-warn" style="margin:0 0 12px">🧬 Este roteiro é <b>filho</b> de outro: herda do pai as imagens de IA e os assuntos já prontos, e as filmagens já baixadas ficam em cache. A voz, o plano e a narração são decididos aqui, para o idioma dele.</div>`:""}
   ${c.voz_dp?`<div class="rt-ok" style="margin:0 0 8px;font-size:12px">✓ Canal tem voz definida: <b>${esc(c.voz_dp_nome)}</b> (será usada se você não escolher outra aqui)</div>`:""}
   ${c.qr_code&&c.qr_code.ativo==="true"?`<div class="rt-ok" style="margin:0 0 8px;font-size:12px">✓ QR Code ativo: <b>@${esc(c.qr_code.handle)}</b> · ${({"sempre":"vídeo todo","final":"últimos 20%","narracao":"quando diz inscrever","intervalos":"a cada 2 min"})[c.qr_code.modo||"sempre"]} · ${esc(c.qr_code.tamanho||"120")}px · ${({"canto_dir_inf":"canto dir. inf.","canto_esq_inf":"canto esq. inf.","canto_dir_sup":"canto dir. sup.","canto_esq_sup":"canto esq. sup."})[c.qr_code.posicao||"canto_dir_inf"]}</div>`:""}
   <div id="rt_ev_voz_box"><span class="rt-sub">Carregando as vozes…</span></div>
   <div class="rt-ctrl" style="display:flex;align-items:center;gap:14px"><button class="rt-ouro" id="rt_ev_ok" data-rt="enviar-ok" data-dir="${esc(dir)}" data-reenvia="${reenvia?1:""}" disabled>Enviar</button><span id="rt_ev_resumo"></span></div>`);
  const box=m.querySelector("#rt_ev_voz_box"),ok=m.querySelector("#rt_ev_ok");
  R.ev=null;
  if(ev.motor==="fish"){box.innerHTML=`<span class="rt-sub">Este estilo usa a voz do Fish Audio (a do estilo). Para outra voz, troque no estilo do canal.</span>`;ok.disabled=false;return}
  let dp=R.dpv;if(!dp){dp=await fetch("/api/darkplanner/vozes",{headers:{"X-DG":"1"}}).then(r=>r.json()).catch(()=>({vozes:[]}));if(!dp.erro)R.dpv=dp}
  if(dp.erro||!(dp.vozes||[]).length){box.innerHTML=`<span class="rt-sub">Não consegui listar as vozes (${esc(dp.erro||"vazio")}). Vai com a voz do estilo: ${esc(ev.voz_dp_nome||"—")}.</span>`;ok.disabled=false;return}
  const iso=h.lang_iso||"",favs=new Set((dp.favoritas||[]).map(String));
  // prioridade: voz do canal > voz do estilo
  const voz_canal=dp.vozes.find(v=>v.id===c.voz_dp);
  const voz_estilo=dp.vozes.find(v=>v.id===ev.voz_dp);
  const atual=voz_canal||voz_estilo;
  R.ev={vozes:dp.vozes,favs,iso,estilo:ev.voz_dp||"",sel:(atual&&(!iso||atual.idioma===iso))?atual.id:"",fav:false,todos:!iso,q:"",precisa:true,evOrigem:"enviar"};
  box.innerHTML=`<label class="eyebrow">Voz da narração em ${esc(h.idioma||"este idioma")}</label>
   <div class="rt-voz-filtros"><input type="search" id="rt_ev_q" placeholder="Buscar voz, sotaque…"><button class="bt pq" data-rt="voz-fav" type="button">★ Favoritas</button><button class="bt pq" data-rt="voz-todos" type="button" ${iso?"":"hidden"}>Todos os idiomas</button><span class="rt-sub" id="rt_ev_n"></span></div>
   <div class="rt-voz-lista" id="rt_ev_lista"></div>`;
  m.querySelector("#rt_ev_q").addEventListener("input",e=>{R.ev.q=e.target.value;evLista()});
  evLista();
}
function popEditarTitulo(dir){
  const h=R.e.historico.find(x=>x.dir===dir)||{};
  popup(`✏️ Editar título`,`<p class="dica" style="margin:0 0 10px">Roteiro: <b>${esc(h.idioma||"")}</b> · ${esc(h.title||"")}</p>
   <label class="eyebrow">Novo título</label><input type="text" id="rt_ed_tit" value="${esc(h.title||"")}" style="width:100%;font-size:14px">
   <label style="display:flex;gap:8px;align-items:flex-start;margin-top:10px;font-size:13px"><input type="checkbox" id="rt_ed_ajusta" checked style="margin-top:3px"><span><b>Ajustar o roteiro ao novo título</b> (IA, ~1 min, sem escrever de novo): troca o gancho, o tratamento do público e o fecho; o conteúdo e os fatos ficam iguais. Guarda uma cópia do texto antigo.</span></label>
   <div class="rt-ctrl"><button class="rt-ouro" data-rt="salvar-titulo" data-dir="${esc(dir)}">Salvar</button></div>`);
}
const viewerHtml=`<div class="card rt-viewer" style="display:none"></div>`;
function mostraViewer(){
  if(!R.ver)return;
  const hh=R.e.historico.find(x=>x.dir===R.ver.dir)||{files:[]};
  const m=popup(esc(hh.title||"Roteiro"),`<div class="rt-topo"><div style="flex:1">${[["roteiro.txt","Roteiro"],["ctas.md","CTAs de venda"],["descricao.md","Descrição"],["pesquisa.md","Pesquisa e fontes"],["capitulos.md","Por capítulo"],["plano.json","Plano"],["adaptacao.json","Adaptação"]].filter(([f])=>hh.files.includes(f)||f==="roteiro.txt").map(([f,l])=>`<button class="bt pq" ${f===R.ver.f?'style="border-color:var(--gold)"':""} data-rt="ver" data-dir="${R.ver.dir}" data-f="${f}">${l}</button>`).join(" ")}</div>
   <a class="bt pq" href="/rot/arq/${R.ver.dir}/${R.ver.f}?baixar=1" download>⬇ Baixar ${esc(R.ver.f)}</a> <button class="bt pq" data-rt="copiar">Copiar</button></div><div class="rt-pre"></div>`);
  const v=m.querySelector(".rt-modal-box");v.classList.add("rt-largo");
  v.querySelector(".rt-pre").textContent=R.ver.texto;
}

/* 16/dez: Projetos › Roteiro abre o mesmo popup do botão Ver (roteiro, descrição, pesquisa...) */
window.rtVerRoteiro=async function(dir){
  if(!dir)return false;
  if(!R.e.historico.some(x=>x.dir===dir))await poll();
  if(!R.e.historico.some(x=>x.dir===dir))return false;
  const t=await fetch(`/rot/arq/${dir}/roteiro.txt`).then(r=>r.ok?r.text():"(arquivo não encontrado)");
  R.ver={dir,f:"roteiro.txt",texto:t};mostraViewer();return true;
};

/* ── tela: canais ── */
function refsAdd(id){
  return `<div class="linha" style="flex-wrap:wrap"><label class="bt pq" style="cursor:pointer">📎 Escolher arquivos (.txt / .md)<input type="file" data-rt-file multiple accept=".txt,.md,text/plain" style="display:none"></label><span class="dica" style="margin:0">ou cole o texto abaixo</span></div>
  <input type="text" id="${id}_n" placeholder="Nome da referência (opcional)" style="margin:10px 0 8px"><textarea id="${id}_t" style="min-height:140px" placeholder="Cole aqui o roteiro de referência (qualquer idioma)"></textarea>
  <button class="bt pq" style="margin-top:8px" data-rt="pq" data-id="${id}">+ Adicionar texto colado à lista</button><div class="rt-lista-q"></div>`;
}
function desenhaFila(){$$(".rt-lista-q").forEach(el=>el.innerHTML=R.fila.map((q,i)=>`<div class="rt-q"><span>${esc(q.nome)} <span class="rt-sub">(${q.texto.split(/\s+/).length} palavras)</span></span><button class="bt pq" data-rt="q-del" data-i="${i}">✕</button></div>`).join(""))}
function coletaRefs(id){const t=($("#"+id+"_t")||{}).value||"";if(t.trim())R.fila.push({nome:($("#"+id+"_n").value||"Referência "+(R.fila.length+1)),texto:t});const r=R.fila;R.fila=[];return r}
function optEstilos(sel){return `<option value="">— escolha —</option>`+R.e.estilos.map(s=>`<option value="${esc(s.id)}" ${s.id===sel?"selected":""}>${esc(s.nome)}</option>`).join("")}
function optDur(sel,padrao){const D={...DUR};if(sel&&!D[sel])D[sel]="~"+Math.round(sel/150)+" min ("+sel+" palavras)";return (padrao?`<option value="">${padrao}</option>`:"")+Object.entries(D).sort((a,b)=>a[0]-b[0]).map(([k,v])=>`<option value="${k}" ${+k===+sel?"selected":""}>${v}</option>`).join("")}
function optSel(sel,vals,labels){return vals.map((v,i)=>`<option value="${esc(v)}" ${v===sel?"selected":""}>${esc(labels[i]||v)}</option>`).join("")}

function desenha(){
  const m=$("#rt-canais");
  if(R.view==="canal"&&!R.pronto)return;             // ainda sem os dados: o poll desenha
  sessionStorage.setItem("dg-rot",JSON.stringify(R.view==="canal"?{cur:R.cur,tab:R.tab}:null));
  if(R.view==="home"){m.innerHTML=`<div class="rt-grid" id="rt-home"></div>`}
  else if(R.view==="novo"){
    const sug=R.e.estilos.find(s=>false);
    m.innerHTML=`<button class="bt pq" data-rt="home" style="margin-bottom:16px">← Canais</button>
    <div class="card"><div class="passo"><b>01</b><h2>Novo canal</h2></div><p class="dica" style="margin:0 0 6px">Só o essencial. O resto o sistema deduz.</p>
     <div class="rt-linha"><div><label class="eyebrow">Nome do canal</label><input type="text" id="rt_nome"></div>
	     <div><label class="eyebrow">Idioma do vídeo final</label><input type="text" id="rt_idioma" list="rt-langs" placeholder="Ex.: Inglês britânico"><datalist id="rt-langs"><option>Português do Brasil<option>Português (Portugal)<option>Inglês americano<option>Inglês britânico<option>Inglês (Austrália)<option>Inglês (Canadá)<option>Espanhol (México)<option>Espanhol (Espanha)<option>Espanhol (Argentina)<option>Espanhol (Colômbia)<option>Francês (França)<option>Francês (Canadá)<option>Alemão (Alemanha)<option>Alemão (Áustria)<option>Alemão (Suíça)<option>Italiano (Itália)<option>Italiano (Suíça)<option>Russo (Rússia)<option>Ucraniano (Ucrânia)<option>Polonês (Polônia)<option>Tcheco (República Tcheca)<option>Holandês (Holanda)<option>Holandês (Bélgica)<option>Turco (Turquia)<option>Árabe (Egito)<option>Árabe (Arábia Saudita)<option>Chinês (Mandarim)<option>Chinês (Taiwan)<option>Japonês (Japão)<option>Coreano (Coreia do Sul)<option>Hindi (Índia)<option>Indonésio (Indonésia)<option>Vietnamita (Vietnã)<option>Tailandês (Tailândia)<option>Sueco (Suécia)<option>Grego (Grécia)<option>Romeno (Romênia)<option>Húngaro (Hungria)<option>Norueguês (Noruega)<option>Dinamarquês (Dinamarca)<option>Finlandês (Finlândia)<option>Hebraico (Israel)<option>Tcheco (República Tcheca)<option>Eslovaco (Eslováquia)<option>Búlgaro (Bulgária)<option>Croata (Croácia)<option>Sérvio (Sérvia)<option>Esloveno (Eslovênia)<option>Lituano (Lituânia)<option>Letão (Letônia)<option>Estoniano (Estônia)</datalist></div></div>
     <label class="eyebrow">Quem é o público?</label><input type="text" id="rt_publico" placeholder="Ex.: britânicos de 35 a 65 anos, curiosos por história e lugares esquecidos"><p class="dica">País, idade, interesses. Com isso o sistema cria o guia de fala e cultura.</p>
     <div class="rt-linha"><div><label class="eyebrow">Duração padrão dos vídeos</label><select id="rt_dur">${optDur(6000)}</select></div>
     <div><label class="eyebrow">Estilo de edição (da produção)</label><select id="rt_estilo">${optEstilos("")}</select></div></div>
     <p class="dica">O estilo de edição é o preset do Estúdio (voz, música, imagens). É ele que será usado quando você mandar o roteiro para a produção.</p>
     <label class="rt-chk"><input type="checkbox" id="rt_auto"><span>Enviar para a produção automaticamente assim que o roteiro ficar pronto</span></label></div>
    <div class="card"><div class="passo"><b>02</b><h2>Roteiros de referência</h2></div>
     <p class="dica" style="margin:0 0 12px">Anexe quantos quiser (arquivos .txt/.md ou texto colado), em qualquer idioma. O sistema detecta o idioma, extrai só a <b>estrutura</b> (hook, rehooks, microtensões, tensões, payoffs, desenvolvimento e conclusão) e <b>nunca copia o texto</b>. Quanto mais referências do mesmo canal, mais afiada fica a estrutura. Dá para adicionar mais depois.</p>${refsAdd("rt_novo")}</div>
    <button class="rt-ouro" data-rt="criar">Criar canal</button>`;
    desenhaFila();
  }else{
    const c=canal();if(!c){R.view="home";return desenha()}
    m.innerHTML=`<button class="bt pq" data-rt="home" style="margin-bottom:14px">← Canais</button>
    <div class="rt-topo"><h2>${esc(c.name)}</h2></div><div class="rt-sub">${esc(c.language)} · ${esc(c.audience||"")} · estilo de edição: <b>${esc(nomeEstilo(c.estilo)||"— não escolhido —")}</b></div>
    <div class="rt-tabs">${[["rot","Roteiros"],["ref","Referências"],["guia","Guia cultural"],["aj","Ajustes"]].map(([k,l])=>`<button class="${R.tab===k?"ativo":""}" data-rt="tab" data-t="${k}">${l}</button>`).join("")}</div><div id="rt-aba"></div>`;
    const a=$("#rt-aba");
    if(R.tab==="rot")a.innerHTML=`<div id="rt-prep"></div><div class="card"><div class="passo"><b>01</b><h2>Gerar roteiros</h2></div>
      <div class="rt-linha"><div><label class="eyebrow">Duração do vídeo</label><select id="rt_gdur">${optDur("",`Padrão do canal (${DUR[c.target_words]||c.target_words+" palavras"})`)}</select></div></div>
      <label class="eyebrow">Títulos dos vídeos</label><textarea id="rt_titulos" style="min-height:130px" placeholder="Um título por linha, já no idioma final do vídeo. Todos rodam ao mesmo tempo."></textarea>
      <label class="rt-chk"><input type="checkbox" id="rt_gfid"><span>🎯 Fidelidade narrativa <span class="rt-sub">(usa o roteiro de referência como apoio: entende por que ele funcionou e cria um roteiro novo para o seu público, sem traduzir nem copiar frases. A abertura, a ordem e o final mudam a cada vídeo.)</span></span></label>
      <div id="rt_gfid_ref" style="margin:0 0 8px 26px">${(c.refs_base||[]).length>1?`<label class="eyebrow">Referência-base</label><select id="rt_gbase">${c.refs_base.map(r=>`<option value="${esc(r.id)}">${r.e?"E"+r.e+" &gt; ":""}${esc(r.nome)} (${r.palavras} palavras)</option>`).join("")}</select>`:((c.refs_base||[]).length?`<span class="rt-sub">Base: ${c.refs_base[0].e?"E"+c.refs_base[0].e+" &gt; ":""}${esc(c.refs_base[0].nome)}</span>`:`<span class="rt-sub">Este canal ainda não tem referência com o texto salvo (Referências › adicionar).</span>`)}</div>
      <div class="rt-sub" style="margin:6px 0">🗣 Opinião do narrador: <b class="${R.e.opiniao?"rt-ok":""}">${R.e.opiniao?"✓ ligada":"desligada"}</b> <span style="opacity:.7">· muda em Roteiros › Motores de IA</span></div>
      <label class="rt-chk"><input type="checkbox" id="rt_genv" ${c.auto_producao?"checked":""}><span>Enviar para a produção assim que ficar pronto <span class="rt-sub">(usa o estilo “${esc(nomeEstilo(c.estilo)||"—")}”; o título vira o nome do vídeo)</span></span></label>
      <label class="rt-chk"><input type="checkbox" id="rt_gvenda" ${c.venda_ok?"":"disabled"} ${c.venda_ok&&(c.venda||{}).ativa==="1"?"checked":""}><span>💰 Incluir venda neste lote <span class="rt-sub">${c.venda_ok?`(oferta: ${esc(c.venda.produto)}. Já vem marcado quando a venda está ligada em Ajustes › Vendas; sem marcar, o roteiro não vende)`:"(desligado: preencha a oferta em Ajustes › Vendas para poder usar)"}</span></span></label>
      <label class="eyebrow" style="margin-top:8px">Próximo vídeo (opcional)</label><textarea id="rt_gprox" style="min-height:44px" placeholder="Título do vídeo que sai depois deste. Com vários títulos: uma linha para cada, na mesma ordem. Vazio = o pedido de inscrição fala só da série."></textarea>
      <details><summary>Opções avançadas</summary><div class="rt-linha"><div><label class="eyebrow">Pesquisa na web</label><select id="rt_gpes"><option value="1">Ligada (recomendado: fatos e fontes reais)</option><option value="0">Desligada (mais rápido)</option></select></div>
      <div><label class="eyebrow">Revisão de qualidade</label><select id="rt_gqa"><option value="1">Ligada (recomendado)</option><option value="0">Desligada (mais rápido)</option></select></div></div>
      <label class="eyebrow">Instruções só para este lote</label><textarea id="rt_gextra" style="min-height:60px" placeholder="Ex.: focar no lado humano, incluir o caso X"></textarea>
      <label class="eyebrow" style="margin-top:10px">Lista obrigatória (opcional · só 1 título por vez)</label><textarea id="rt_glista" style="min-height:80px" placeholder="Cole aqui a lista verificada, uma por linha. Ex.:&#10;Svalovychi — Volyn, fim da estrada&#10;Bilashi — 4 casas&#10;O roteiro usa EXATAMENTE estes itens. Sem lista, o estúdio pesquisa e verifica sozinho; se não achar o que o título promete, ele para e avisa."></textarea></details>
      <div class="rt-ctrl"><button class="rt-ouro" id="rt-genbtn" data-rt="gerar">Gerar roteiros</button></div></div>
      <div class="card"><div class="passo"><b>02</b><h2>Em andamento</h2></div><div id="rt-jobs"></div></div>${viewerHtml}
      <div class="card"><div class="passo"><b>03</b><h2>Roteiros prontos</h2></div>
       <div class="rt-ctrl" style="margin-bottom:8px">
         <label class="rt-chk" style="margin-right:12px"><input type="checkbox" id="rt_hist_todos" data-rt="hist-todos"><span>Selecionar todos</span></label>
         <button class="bt pq" id="rt_hist_baixar_sel" disabled data-rt="baixar-selecionados">⬇ Baixar selecionados</button>
         <button class="bt perigo" id="rt_hist_apagar_sel" disabled data-rt="apagar-selecionados">🗑 Apagar selecionados</button>
       </div>
       <div id="rt-hist"></div></div>`;
    if(R.tab==="ref"){a.innerHTML=`<div id="rt-prep"></div><div class="card"><div class="passo"><b>01</b><h2>Estrutura mestre</h2></div><p class="dica" style="margin:0 0 10px">A fusão de todas as referências. É isso que os roteiros usam: quanto mais referências, mais precisa.</p><div id="rt-mestre"></div></div>
      <div class="card"><div class="passo"><b>02</b><h2>Referências do canal</h2></div><div id="rt-refs"></div></div>
      <div class="card"><div class="passo"><b>03</b><h2>Adicionar mais referências</h2></div>${refsAdd("rt_mais")}<div class="rt-ctrl"><button class="rt-ouro" data-rt="add-refs">Analisar e adicionar</button></div></div>`;desenhaFila()}
    if(R.tab==="guia")a.innerHTML=`<div id="rt-prep"></div><div class="card"><div class="passo"><b>01</b><h2>Guia cultural do público</h2></div><p class="dica" style="margin:0 0 10px">Gerado automaticamente com base no idioma e no público. Edite à vontade: ele guia o jeito de falar de todos os roteiros deste canal.</p>
      <textarea id="rt_guia" style="min-height:360px">${esc(c.culture_guide||"")}</textarea><div class="rt-ctrl"><button class="rt-ouro" data-rt="salvar-guia">Salvar guia</button><button class="bt" data-rt="refaz-guia">Refazer do zero</button></div></div>`;
    if(R.tab==="aj")a.innerHTML=`<div class="card"><div class="passo"><b>01</b><h2>Ajustes do canal</h2></div>
      <div class="rt-linha"><div><label class="eyebrow">Nome</label><input type="text" id="rt_a_nome" value="${esc(c.name)}"></div><div><label class="eyebrow">Idioma do vídeo final</label><input type="text" id="rt_a_idioma" value="${esc(c.language)}"></div></div>
      <label class="eyebrow">Público</label><input type="text" id="rt_a_publico" value="${esc(c.audience||"")}"><p class="dica">Se mudar o idioma ou o público, o guia cultural é refeito.</p>
      <div class="rt-linha"><div><label class="eyebrow">Duração padrão</label><select id="rt_a_dur">${optDur(c.target_words)}</select></div>
      <div><label class="eyebrow">Estilo de edição (da produção)</label><select id="rt_a_estilo">${optEstilos(c.estilo)}</select></div></div>
      <div class="card" style="margin-top:12px"><div class="passo"><b>🎙</b><h2>Voz da narração (DarkPlanner)</h2></div>
      <p class="dica" style="margin:0 0 10px">Escolha a voz para <b>este canal</b> (override do estilo). A lista já vem filtrada pelo idioma do canal (${esc(c.language)}). Se o estilo usa Fish Audio, esta voz só vale se você trocar o estilo para DarkPlanner.</p>
      <div class="rt-linha">
        <div style="flex:1"><label class="eyebrow">Voz selecionada</label><input type="text" id="rt_a_voz_nome" value="${esc(c.voz_dp_nome||"")}" readonly placeholder="Nenhuma (usa a do estilo)" style="background:var(--card)"></div>
        <div><label class="eyebrow">&nbsp;</label><button class="bt pq" id="rt_a_voz_bt" data-rt="voz-canal" style="margin-top:26px">Escolher voz</button></div>
      </div>
      <input type="hidden" id="rt_a_voz_id" value="${esc(c.voz_dp||"")}">
      ${c.voz_dp?`<p class="dica" style="margin:8px 0 0"><span class="rt-ok">✓</span> Voz do canal: <b>${esc(c.voz_dp_nome)}</b> · o estilo <b>${esc(nomeEstilo(c.estilo)||"")}</b> será ignorado para a voz.</p>`:`<p class="dica" style="margin:8px 0 0">Sem voz definida: usa a voz do estilo de edição (${esc(nomeEstilo(c.estilo)||"não escolhido")}).</p>`}
      </div>
      <label class="rt-chk"><input type="checkbox" id="rt_a_auto" ${c.auto_producao?"checked":""}><span>Enviar para a produção automaticamente assim que o roteiro ficar pronto</span></label>
      <label class="eyebrow">Observações sobre o canal</label><textarea id="rt_a_obs" style="min-height:80px" placeholder="Tom, tipo de narrador, assuntos a evitar">${esc(c.instructions||"")}</textarea>
      <label class="eyebrow">Palavras e clichês proibidos (um por linha)</label><textarea id="rt_a_proib" style="min-height:80px">${esc(c.banned||"")}</textarea>
      <label class="eyebrow">Chamada para ação (CTA)</label><textarea id="rt_a_cta" style="min-height:70px">${esc(c.cta||"")}</textarea>
      <div class="rt-ctrl"><button class="rt-ouro" data-rt="salvar-aj">Salvar ajustes</button><button class="bt" data-rt="standby" data-id="${c.id}" data-sim="${c.standby?"":"1"}">${c.standby?"▶ Reativar canal":"⏸ Deixar em stand-by"}</button><button class="bt perigo" data-rt="apagar-canal">Apagar este canal</button></div></div>
      <div class="card"><div class="passo"><b>02</b><h2>Vendas (opcional)</h2></div>
      <p class="dica" style="margin:0 0 6px">Com a venda desligada os roteiros <b>nunca vendem</b>, mesmo que a referência venda. Com ela ligada (ou o lote marcado), o roteiro leva no máximo <b>2 vendas</b> (uma curta no meio e a principal no fim) e <b>1 pedido de inscrição</b>. A venda parte da necessidade do público e liga pela falta de um plano simples, sem prometer resolver o problema do vídeo. A IA usa <b>somente</b> o que estiver escrito abaixo. Sai também um arquivo <b>CTAs de venda</b>.</p>
      <label class="rt-chk" style="margin:0 0 10px"><input type="checkbox" id="rt_v_ativa" ${(c.venda||{}).ativa==="1"?"checked":""}><span><b>Venda ligada neste canal</b> <span class="rt-sub">(ligada: todo roteiro novo já sai com as CTAs. Vale depois de clicar em Salvar oferta)</span></span></label>
      ${(()=>{const v=c.venda||{};const f=(k,l,ph,t,val=v[k]||"")=>`<label class="eyebrow">${l}</label>${t?`<textarea id="rt_v_${k}" style="min-height:64px" placeholder="${ph}">${esc(val)}</textarea>`:`<input type="text" id="rt_v_${k}" value="${esc(val)}" placeholder="${ph}">`}`;
       const oque=[...new Set([v.descricao,v.promessa].map(x=>(x||"").trim()).filter(Boolean))].join("\n");   // ofertas antigas tinham 2 campos
       return f("produto","Produto *","Ex.: Curso Método X")+f("descricao","O que é e o que promete *","Ex.: curso em vídeo com 12 aulas; a pessoa aprende X (sem exagero)",1,oque)+f("publico","Para quem e qual dor","Ex.: quem quer aprender X do zero e não sabe por onde começar",1)+f("acesso","Como acessar (dito na narração) *","",0,v.acesso||"link no primeiro comentário fixado e na descrição")+
       `<details style="margin-top:10px"><summary class="eyebrow" style="cursor:pointer">Mais detalhes</summary><div class="rt-linha"><div>${f("preco","Preço (opcional)","Ex.: R$ 97")}</div><div>${f("bonus","Bônus / garantia (opcional)","Ex.: 7 dias de garantia")}</div></div>`+f("prova","Prova verificável (opcional)","Só o que for verdadeiro e comprovável",1)+
       `<div class="rt-linha"><div><label class="eyebrow">Tom da venda</label><select id="rt_v_tom"><option value="direto" ${v.tom!=="suave"?"selected":""}>Direto (convite claro)</option><option value="suave" ${v.tom==="suave"?"selected":""}>Suave (curiosidade e convite natural)</option></select></div>
       <div><label class="eyebrow">Onde entram as CTAs</label><select id="rt_v_onde"><option value="meio_fim" ${v.onde!=="fim"?"selected":""}>Uma no primeiro terço e outra mais para o fim (varia)</option><option value="fim" ${v.onde==="fim"?"selected":""}>Só no fim</option></select></div></div></details>`})()}
      <div class="rt-ctrl"><button class="rt-ouro" data-rt="salvar-venda">Salvar oferta</button></div></div>
      <div class="card"><div class="passo"><b>03</b><h2>QR Code Inscrição no Canal</h2></div>
        <p class="dica" style="margin:0 0 10px">Aparece no vídeo como overlay fixo. O texto "Inscreva-se no canal" usa o idioma do canal. Quando a narração diz "inscrever", o QR ganha destaque.</p>
        <label class="rt-chk"><input type="checkbox" id="rt_qr_ativo" ${(c.qr_code&&c.qr_code.ativo==="true")?"checked":""}><span>Ativar QR Code de inscrição</span></label>
        <div class="rt-linha"><div><label class="eyebrow">Handle do YouTube</label><input type="text" id="rt_qr_handle" value="${esc((c.qr_code||{}).handle||"")}" placeholder="@seucanal ou UC..."></div>
        <div><label class="eyebrow">Posição</label><select id="rt_qr_pos">${optSel((c.qr_code||{}).posicao||"canto_dir_inf",["canto_dir_inf","canto_esq_inf","canto_dir_sup","canto_esq_sup"],["Canto dir. inf.","Canto esq. inf.","Canto dir. sup.","Canto esq. sup."])}</select></div></div>
        <div class="rt-linha"><div><label class="eyebrow">Tamanho (px)</label><select id="rt_qr_tam">${optSel((c.qr_code||{}).tamanho||"120",["80","120","160","200"],["80","120","160","200"])}</select></div>
        <div><label class="eyebrow">Quando aparece</label><select id="rt_qr_modo">${optSel((c.qr_code||{}).modo||"sempre",["sempre","final","narracao","intervalos"],["Sempre (vídeo todo)","Só no final (últimos 20%)","Quando narra 'inscrever'","A cada 2 min (15s)"])}</select></div></div>
        <div><label class="eyebrow">Texto personalizado (opcional)</label><input type="text" id="rt_qr_txt" value="${esc((c.qr_code||{}).texto_personalizado||"")}" placeholder="Deixe vazio para usar o texto nativo do idioma"></div></div>
        <hr style="margin:16px 0;border-color:rgba(255,255,255,.15)">
        <div class="rt-linha"><div><label class="eyebrow">⚡ CTA AGRESSIVA (DISTRIBUIÇÃO AUTOMÁTICA)</label><input type="checkbox" id="rt_qr_cta_agg" ${(c.qr_code&&c.qr_code.cta_agressiva==="true")?"checked":""}><span style="margin-left:8px;color:var(--gold)">ATIVAR DISTRIBUIÇÃO AUTOMÁTICA DE CTAs</span></div></div>
        <div id="rt_qr_agg_box" style="display:${(c.qr_code&&c.qr_code.cta_agressiva==="true")?"block":"none"};margin-top:12px;padding:16px;background:rgba(var(--gold-rgb),.1);border:1px solid var(--gold);border-radius:12px">
          <p class="dica" style="margin:0 0 12px;color:var(--gold)"><b>⚡ MODO AUTOMÁTICO ATIVO:</b> O roteiro pede inscrição:<br>• No começo: depois do gancho e da primeira entrega<br>• No meio: 1 ou 2 vezes<br>• No final</p>
          <div class="rt-linha"><div><label class="eyebrow">🔥 Modo máximo</label><input type="checkbox" id="rt_qr_cta_max" ${(c.qr_code&&c.qr_code.cta_maxima==="true")?"checked":""}><span style="margin-left:8px">Mais pedidos: até 6, espalhados pelo roteiro</span></div></div>
          <div class="rt-linha"><div><label class="eyebrow">Destaque Visual EXTREMO</label><input type="checkbox" id="rt_qr_cta_destaque" ${(c.qr_code&&c.qr_code.cta_destaque==="true")?"checked":""}><span style="margin-left:8px">QR centralizado + fundo 80% preto + zoom + shake</span></div></div>
        </div>
        <div><label class="eyebrow">Texto personalizado (opcional)</label><input type="text" id="rt_qr_txt" value="${esc((c.qr_code||{}).texto_personalizado||"")}" placeholder="Deixe vazio para usar o texto nativo do idioma"></div></div>
        <div class="rt-ctrl"><button class="bt" data-rt="qr-gerar">Gerar e ver QR Code</button><button class="bt" data-rt="qr-preview" style="margin-left:8px;display:none" id="rt_qr_preview_btn">🎬 Ver no vídeo</button><span id="rt_qr_prev" style="margin-left:12px"></span></div>
        <div id="rt_qr_canvas" style="margin-top:12px;text-align:center;display:none"></div>
        <!-- Preview Modal - Compact centered popup (960x540 = 50% of 1920x1080) -->
        <div id="rt_qr_modal" style="display:none;position:fixed;inset:0;z-index:10000;background:rgba(0,0,0,.85);backdrop-filter:blur(4px);align-items:center;justify-content:center">
          <div id="rt_qr_modal_frame" style="position:relative;width:960px;height:540px;background:#0a0a0f;border:2px solid #333;box-shadow:0 0 60px rgba(0,0,0,.8);overflow:hidden;border-radius:8px">
            <!-- Simulated video content at 50% scale -->
            <div style="width:100%;height:100%;background:linear-gradient(135deg,#0d1520 0%,#1a0d1a 50%,#0d1515 100%);position:relative">
              <div style="position:absolute;inset:0;background:url('data:image/svg+xml,%3Csvg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 1920 1080%22%3E%3Cfilter id=%22n%22%3E%3CfeTurbulence type=%22fractalNoise%22 baseFrequency=%220.003%22 numOctaves=%224%22 stitchTiles=%22stitch%22/%3E%3C/filter%3E%3Crect width=%221920%22 height=%221080%22 filter=%22url(%23n)%22 opacity=%220.03%22/%3E%3C/svg%3E') center/cover"></div>
              <!-- Simulated caption area (scaled positions) -->
              <div class="cap" style="position:absolute;bottom:70px;left:50%;transform:translateX(-50%);width:80%;max-width:600px;text-align:center;pointer-events:none">
                <div style="background:rgba(0,0,0,.7);padding:8px 12px;border-radius:6px;font-size:14px;color:#fff;font-weight:500;text-shadow:0 2px 8px rgba(0,0,0,.9);font-family:Inter,sans-serif">Legenda simulada do vídeo aparecendo aqui...</div>
              </div>
              <!-- Simulated FONTE line (scaled) -->
              <div class="fonte-rodape" style="position:absolute;bottom:30px;left:30px;pointer-events:none">
                <div style="background:rgba(0,0,0,.6);padding:3px 6px;border-radius:4px;font-size:6px;color:rgba(255,255,255,.7);font-family:monospace;white-space:nowrap">FONTE · Canal/Arquivo/Ilustração gerada por IA</div>
              </div>
              <!-- Simulated credit badge (scaled) -->
              <div class="credit" style="position:absolute;top:30px;left:30px;pointer-events:none">
                <div style="background:rgba(0,0,0,.6);padding:3px 6px;border-radius:4px;font-size:6px;color:rgba(255,255,255,.7);font-family:monospace;white-space:nowrap">@canal_exemplo</div>
              </div>
            </div>
          </div>
          <div style="margin-top:12px;display:flex;gap:12px;justify-content:center">
            <button class="bt" id="rt_qr_modal_close" style="padding:10px 24px;font-size:14px">Fechar</button>
            <button class="bt" id="rt_qr_modal_copy" style="padding:10px 24px;font-size:14px">Copiar config</button>
          </div>
        </div>
        <div class="rt-ctrl"><button class="rt-ouro" data-rt="salvar-aj">Salvar ajustes</button><button class="bt" data-rt="standby" data-id="${c.id}" data-sim="${c.standby?"":"1"}">${c.standby?"▶ Reativar canal":"⏸ Deixar em stand-by"}</button><button class="bt perigo" data-rt="apagar-canal">Apagar este canal</button></div></div>`;
  }
  dinamico();
}

function desenhaAnd(){$("#rt-and").innerHTML=`<div class="card"><div class="passo"><b>01</b><h2>Em andamento</h2></div><div id="rt-jobs"></div></div>${viewerHtml}<div class="card"><div class="passo"><b>02</b><h2>Roteiros prontos</h2></div><div id="rt-hist"></div></div>`;dinamico()}

function desenhaMot(){
  $("#rt-mot").innerHTML=`<div class="card"><div class="passo"><b>01</b><h2>Conexões</h2></div>
   <div class="rt-job"><div class="t"><b>AGY (Google Ultra)</b> <span class="rt-sub" id="rt-c-agy">verificando…</span><div class="rt-sub">Motor principal: usa sua conta Google Ultra no Antigravity (Claude Sonnet 4.6, Gemini 4 Carbon e Gemini 3.8 Flash, inclusive pesquisa web).</div></div></div>
   <div class="rt-job"><div class="t"><b>DeepSeek</b> <span class="rt-sub" id="rt-c-ds"></span><div class="rt-sub">Usa a chave de Configurações › Chaves (ótima para escala em paralelo).</div></div></div>
   <div class="rt-job"><div class="t"><b>ChatGPT (Codex)</b> <span class="rt-sub" id="rt-c-codex">verificando…</span><div class="rt-sub">Reserva automática pela sua conta ChatGPT (login do Codex).</div></div></div>
   <div class="rt-job"><div class="t"><b>Claude CLI</b> <span class="rt-sub" id="rt-c-claude">verificando…</span><div class="rt-sub">Poupado como reserva final de emergência (não gasta seus tokens no dia a dia).</div></div></div></div>
   <div class="card"><div class="passo"><b>02</b><h2>Velocidade × qualidade × economia</h2></div><div id="rt-fora"></div><p class="dica" style="margin:0 0 6px">Se um modelo ficar sem limite no meio do trabalho, a mesma tarefa passa na hora para o próximo pool (AGY → DeepSeek → ChatGPT). O Claude CLI só entra com a sua autorização: o roteiro pausa e pergunta se você quer tentar de novo ou continuar com o Claude, sem perder nada.</p><p class="dica" style="margin:0 0 6px">Define qual IA faz cada etapa do roteiro. Cada roteiro pronto mostra quanto cada IA gastou.</p><div id="rt-presets"></div></div>
   <div class="card"><div class="passo"><b>03</b><h2>Jeito de escrever</h2></div><label class="rt-chk"><input type="checkbox" id="rt_opin" ${R.e&&R.e.opiniao===false?"":"checked"}><span>🗣 Opinião do narrador <span class="rt-sub">(vale para todos os canais: comentários curtos em primeira pessoa, com quantidade, tipo e lugar diferentes a cada vídeo)</span></span></label></div>
   <div class="card"><div class="passo"><b>04</b><h2>Avançado</h2></div><details><summary>Escolher a IA de cada etapa</summary><p class="dica">Formato <code>programa:modelo</code>: <code>agy-cli:sonnet</code>, <code>agy-cli:carbon</code>, <code>agy-cli:flash</code>, <code>agy-cli:opus</code>, <code>deepseek:deepseek-chat</code>, <code>codex-cli:default</code>, <code>claude-cli:sonnet</code>.</p><div class="rt-linha" id="rt-roles"></div><div class="rt-ctrl"><button class="bt" data-rt="salvar-roles">Salvar etapas</button></div></details>
   <details><summary>Testar uma IA</summary><div class="linha"><input type="text" id="rt_tspec" value="agy-cli:sonnet"><button class="bt pq" data-rt="testar">Testar</button></div><div class="rt-sub" id="rt_tout" style="margin-top:8px"></div></details></div>`;
  $("#rt_opin").onchange=async x=>{await API("/api/rot/opiniao",{ligada:x.target.checked});toast(x.target.checked?"Opinião do narrador ligada.":"Opinião do narrador desligada.");poll()};
  dinamico();
  API("/api/rot/conexoes").then(s=>{["agy","claude","codex"].forEach(k=>{const e=$("#rt-c-"+k);if(e&&s[k]){e.textContent="· "+s[k].msg;e.className="rt-sub "+(s[k].ok?"rt-ok":"rt-err")}})});
}

/* ── partes que se atualizam sozinhas (sem mexer no que você está digitando) ── */
function dinamico(){
  const e=R.e;
  const home=$("#rt-home");
  if(home&&R.view==="home"){
    const cartao=c=>{
      const run=e.jobs.filter(j=>j.canal===c.id&&j.status==="rodando").length,n=e.historico.filter(h=>h.profile===c.id).length,est=nomeEstilo(c.estilo);
      return `<div class="rt-ch rt-so${c.standby?" rt-parado":""}" data-rt="abrir" data-id="${c.id}" title="${n} roteiro(s) · ${est?"estilo: "+esc(est):"sem estilo de edição"}"><button class="rt-sb" data-rt="standby" data-id="${c.id}" data-sim="${c.standby?"":"1"}" title="${c.standby?"Voltar a usar este canal":"Deixar em stand-by (nada é apagado)"}">${c.standby?"▶ Reativar":"⏸"}</button><h3>${esc(c.name)}</h3>${est?"":'<small class="rt-sem">⚠ sem estilo</small>'}${run?`<div class="rodando">● ${run} em andamento</div>`:""}</div>`};
    const ativos=e.canais.filter(c=>!c.standby),parados=e.canais.filter(c=>c.standby);
    home.innerHTML=ativos.map(cartao).join("")+`<div class="rt-ch rt-novo" data-rt="novo">+ Novo canal</div>`+
      (parados.length?`<button class="bt rt-sb-titulo" data-rt="ver-standby">⏸ Em stand-by (${parados.length}) ${R.verStandby?"▴":"▾"}</button>${R.verStandby?parados.map(cartao).join(""):""}`:"");
  }
  if(R.view==="canal"||pagAtual()==="roteiros/andamento"){
    const c=R.view==="canal"?canal():null,f=x=>!c||x===c.id;
    const prep=c?e.jobs.filter(j=>j.canal===c.id&&j.tipo==="canal"&&j.status==="rodando"):[];
    const fora=Object.values(e.fora||{}),hora=t=>new Date(t*1000).toLocaleTimeString("pt-BR",{hour:"2-digit",minute:"2-digit"});
    const foraTxt=fora.length?`${fora.map(f=>`${esc(f.nome)} sem limite até ${hora(f.ate)}`).join(" · ")}`:"";
    const pn=$("#rt-prep");if(pn){let h="";
      if(prep.length)h+=`<div class="rt-warn">⏳ ${esc(prep[0].etapa)} <b class="rt-tm" style="font-size:inherit" data-s="${prep[0].inicio||prep[0].criado}"></b> — dá para olhar outras abas enquanto isso.${foraTxt?`<br><span class="rt-sub">${foraTxt}: outra IA assume e, quando a principal voltar, o sistema refaz sozinho com ela.</span>`:""}</div>`;
      else if(c&&((c.pendentes||[]).length||c.aguardando))h+=`<div class="rt-warn">⏳ ${(c.pendentes||[]).length?`${c.pendentes.length} referência(s) guardada(s), aguardando uma IA ficar disponível. `:"Faltam etapas do canal. "}${foraTxt?`(${foraTxt}) `:""}Nada se perde: o sistema tenta sozinho a cada 2 min. <button class="bt pq" data-rt="tentar">Tentar agora</button></div>`;
      else if(c&&foraTxt)h+=`<div class="rt-warn"><span class="rt-sub">${foraTxt}: as etapas usam a próxima IA da reserva automaticamente.</span></div>`;
      pn.innerHTML=h}
    const gb=$("#rt-genbtn");if(gb)gb.disabled=prep.length>0;
    const jb=$("#rt-jobs");if(jb)setH(jb,e.jobs.filter(j=>j.tipo==="roteiro"&&f(j.canal)).map(jobHtml).join("")||'<span class="rt-sub">Nada rodando.</span>');
    const hb=$("#rt-hist");if(hb)setH(hb,prontosHtml(e.historico.filter(h=>f(h.profile))));
    if(c&&R.tab==="ref"){
      const mb=$("#rt-mestre");if(mb)setH(mb,c.master_blueprint?`<div class="rt-sub">Construída a partir de ${c.master_blueprint.n_refs} referência(s).</div><details><summary>Ver estrutura mestre</summary>${bpHtml(c.master_blueprint)}</details>`:'<span class="rt-sub">Ainda sem referências. Adicione abaixo.</span>');
      const rb=$("#rt-refs");if(rb&&!rb.contains(document.activeElement))setH(rb,(c.pendentes||[]).map(r=>`<div class="rt-job"><div class="t"><b>${esc(r.nome)}</b> <span class="rt-etapa">guardada · aguardando IA</span><div class="rt-sub">${r.palavras} palavras · o texto está salvo; será analisado sozinho assim que alguma IA responder.${r.erro?` Último aviso: ${esc(r.erro.slice(0,120))}`:""}</div></div><button class="bt pq" data-rt="rm-ref" data-id="${r.id}">Remover</button></div>`).join("")+e.referencias.filter(b=>(c.blueprints||[]).includes(b.id)).sort((x,y)=>nRef(c,x.id)-nRef(c,y.id)).map(b=>`<div class="rt-job"><div class="t"><b>${(x=>x&&x.e?"E"+x.e+" &gt; ":"")((c.refs_base||[]).find(r=>r.id===b.id))}${esc(b.name)}</b> ${b.motor?`<span class="rt-sub">· analisada pelo ${esc((e.nomes_ia||{})[b.motor]||b.motor)}${(b.motor_rank||3)<(e.alvo_rank||3)?" (provisória: será refeita pelo "+esc(e.alvo)+" quando ele voltar)":""}</span>`:""}<div class="rt-sub">${esc(b.language||"")} · ${b.ref_words} palavras · hook: ${esc((b.hook||{}).type||"")}</div><details><summary>Ver estrutura desta referência</summary>${bpHtml(b)}</details></div>${nRef(c,b.id)<999&&(c.refs_base||[]).length>1?`<select data-refpos="${b.id}" title="Posição na sequência" style="width:auto">${c.refs_base.map((_,i)=>`<option value="${i+1}" ${i+1===nRef(c,b.id)?"selected":""}>E${i+1}</option>`).join("")}</select>`:""}<button class="bt pq" data-rt="ren-ref" data-id="${b.id}" data-nome="${esc(b.name)}">Renomear</button><button class="bt pq" data-rt="rm-ref" data-id="${b.id}">Remover</button></div>`).join("")||'<span class="rt-sub">Nenhuma referência.</span>');
      const mb2=$("#rt-mestre");if(mb2&&c.master_blueprint&&(c.master_blueprint.motor_rank||3)<(e.alvo_rank||3))mb2.insertAdjacentHTML("afterbegin",`<div class="rt-sub rt-sem">Montada provisoriamente pelo ${esc((e.nomes_ia||{})[c.master_blueprint.motor]||c.master_blueprint.motor)}; o sistema refaz com o ${esc(e.alvo)} quando ele voltar.</div>`);
    }
  }
  if(pagAtual()==="roteiros/motores"){
    const pr=$("#rt-presets");if(pr)pr.innerHTML=Object.entries(e.presets).map(([k,v])=>`<div class="rt-opt ${v.on?"sel":""}" data-rt="preset" data-id="${k}"><b>${v.on?"✓ ":""}${esc(v.label)}</b><div class="rt-sub">${esc(v.desc)}</div></div>`).join("");
    const ro=$("#rt-roles");if(ro&&!ro.contains(document.activeElement))ro.innerHTML=Object.entries(e.roles).map(([k,v])=>`<div><label class="eyebrow">${ROLES[k]||k}</label><input type="text" data-role="${k}" value="${esc(v)}"></div>`).join("");
    const rf=$("#rt-fora");if(rf)rf.innerHTML=Object.values(e.fora||{}).map(f=>`<div class="rt-warn">⚠ ${esc(f.nome)} sem limite até ${new Date(f.ate*1000).toLocaleTimeString("pt-BR",{hour:"2-digit",minute:"2-digit"})}. As etapas dele estão com a IA reserva.</div>`).join("");
    const ds=$("#rt-c-ds");if(ds){ds.textContent=e.deepseek?"· chave salva":"· sem chave (Configurações › Chaves)";ds.className="rt-sub "+(e.deepseek?"rt-ok":"rt-err")}
  }
}

/* ── ações (um único ouvinte para tudo) ── */
const val=id=>(($("#"+id)||{}).value||"").trim();
document.addEventListener("change",async ev=>{
  const inp=ev.target.closest("[data-rt-file]");if(!inp)return;
  for(const f of inp.files)R.fila.push({nome:f.name.replace(/\.[^.]+$/,""),texto:await f.text()});
  inp.value="";desenhaFila();
  // Toggle CTA Agressiva box
  if(ev.target.id==="rt_qr_cta_agg"){
    const box=$("#rt_qr_agg_box");
    if(box)box.style.display=ev.target.checked?"block":"none";
  }
});
document.addEventListener("click",async ev=>{
  const b=ev.target.closest("[data-rt]");if(!b)return;
  const a=b.dataset.rt,d=b.dataset;
  if(a==="novo"){R.view="novo";R.fila=[];return desenha()}
  if(a==="home"){R.view="home";R.fila=[];return desenha()}
  if(a==="abrir"){R.view="canal";R.cur=d.id;R.tab="rot";R.ver=null;R.fila=[];return desenha()}
  if(a==="tab"){R.tab=d.t;R.fila=[];return desenha()}
  if(a==="dia"){
    R.dia=d.dia;const t=$("#rt_hist_todos");if(t){t.checked=false;$("#rt_hist_apagar_sel").disabled=$("#rt_hist_baixar_sel").disabled=true}
    $$(".rt_hist_sel").forEach(x=>{x.checked=false});return dinamico();
  }
  if(a==="hist-todos"){
    const cb=b;$$(".rt_hist_sel").forEach(x=>{x.checked=cb.checked;});
    $("#rt_hist_apagar_sel").disabled=$("#rt_hist_baixar_sel").disabled=!cb.checked;
    return;
  }
  if(a==="pq"){const t=val(d.id+"_t");if(!t)return;R.fila.push({nome:val(d.id+"_n")||"Referência "+(R.fila.length+1),texto:t});$("#"+d.id+"_t").value="";$("#"+d.id+"_n").value="";return desenhaFila()}
  if(a==="q-del"){R.fila.splice(+d.i,1);return desenhaFila()}
  if(a==="criar"){
    if(!val("rt_nome")||!val("rt_idioma"))return toast("Preencha o nome e o idioma.");
    const refs=coletaRefs("rt_novo");
    if(!refs.length&&!confirm("Sem roteiro de referência o canal fica sem estrutura aprendida. Criar assim mesmo?"))return;
    const r=await API("/api/rot/canal",{nome:val("rt_nome"),idioma:val("rt_idioma"),publico:val("rt_publico"),palavras:+val("rt_dur"),estilo:val("rt_estilo"),auto_producao:$("#rt_auto").checked,referencias:refs});
    if(r.erro)return toast(r.erro);
    await poll();R.view="canal";R.cur=r.id;R.tab="rot";return desenha();
  }
  if(a==="add-refs"){const refs=coletaRefs("rt_mais");if(!refs.length)return toast("Escolha arquivos ou cole um roteiro.");const c=canal();
    const r=await API("/api/rot/canal",{id:c.id,nome:c.name,idioma:c.language,publico:c.audience||"",palavras:c.target_words,referencias:refs});if(r.erro)return toast(r.erro);
    toast("Analisando as referências…");R.tab="rot";await poll();return desenha()}
  if(a==="ren-ref"){const n=prompt("Novo nome desta referência:",d.nome||"");if(n&&n.trim()){const r=await API("/api/rot/ref/editar",{canal:R.cur,id:d.id,nome:n.trim()});toast(r.erro||"Nome trocado");ev.target.blur();poll()}return}
  if(a==="rm-ref"){if(confirm("Remover esta referência? A estrutura mestre será refeita.")){await API("/api/rot/ref/remover",{canal:R.cur,id:d.id});toast("Atualizando a estrutura…");poll()}return}
  if(a==="salvar-guia"){const r=await API("/api/rot/canal",{id:R.cur,nome:canal().name,idioma:canal().language,publico:canal().audience||"",guia:$("#rt_guia").value});toast(r.erro||"Guia salvo.");return poll()}
  if(a==="refaz-guia"){if(confirm("Refazer o guia do zero? Suas edições serão perdidas.")){await API("/api/rot/guia",{canal:R.cur});R.tab="rot";await poll();desenha()}return}
  if(a==="salvar-aj"){
    const qr_code={ativo:$("#rt_qr_ativo").checked?"true":"false",handle:val("rt_qr_handle"),posicao:val("rt_qr_pos"),tamanho:val("rt_qr_tam"),texto_personalizado:val("rt_qr_txt"),modo:val("rt_qr_modo"),cta_agressiva:$("#rt_qr_cta_agg").checked?"true":"false",cta_destaque:$("#rt_qr_cta_destaque").checked?"true":"false",cta_maxima:$("#rt_qr_cta_max").checked?"true":"false"};
    const r=await API("/api/rot/canal",{id:R.cur,nome:val("rt_a_nome"),idioma:val("rt_a_idioma"),publico:val("rt_a_publico"),palavras:+val("rt_a_dur"),estilo:val("rt_a_estilo"),auto_producao:$("#rt_a_auto").checked,observacoes:val("rt_a_obs"),proibidos:val("rt_a_proib"),cta:val("rt_a_cta"),qr_code:qr_code});
    if(r.erro)return toast(r.erro);toast("Ajustes salvos.");R.tab="rot";await poll();return desenha()}
  if(a==="salvar-venda"){const c=canal(),v={};["produto","descricao","publico","acesso","preco","bonus","prova","tom","onde"].forEach(k=>v[k]=val("rt_v_"+k));v.promessa="";v.ativa=$("#rt_v_ativa").checked?"1":"0";v.n_ctas=v.onde==="fim"?"1":"2";
    const r=await API("/api/rot/canal",{id:c.id,nome:c.name,idioma:c.language,publico:c.audience||"",venda:v});toast(r.erro||(v.ativa==="1"?"Oferta salva. Venda LIGADA: os próximos roteiros já saem com as CTAs.":"Oferta salva. Venda desligada neste canal."));return poll()}
  if(a==="qr-gerar"){
    const handle=val("rt_qr_handle").trim();if(!handle){toast("Preencha o handle do YouTube (@seucanal ou UC...).");return}
    const link=handle.startsWith("@")?`https://www.youtube.com/${handle}?sub_confirmation=1`:(handle.startsWith("UC")?`https://www.youtube.com/channel/${handle}?sub_confirmation=1`:handle);
    const canvas=$("#rt_qr_canvas");canvas.style.display="block";canvas.innerHTML="";
    await new Promise(r=>{const s=document.createElement("script");s.src="https://cdn.jsdelivr.net/npm/qrcodejs@1.0.0/qrcode.min.js";s.onload=r;document.head.appendChild(s)});
    new QRCode(canvas,{text:link,width:200,height:200,colorDark:"#000000",colorLight:"#ffffff",correctLevel:QRCode.CorrectLevel.M});
    $("#rt_qr_prev").innerHTML=`<a href="${esc(link)}" target="_blank" style="font-size:11px">Abrir link de teste ↗</a>`;
    $("#rt_qr_preview_btn").style.display="inline-block";  // Show preview button
    toast("QR Code gerado — teste com o celular ou clique em 'Ver no vídeo'");
    return
  }
  if(a==="qr-preview"){
    // Build QR config from form
    const handle=val("rt_qr_handle").trim()||"@seucanal";
    const pos=val("rt_qr_pos")||"canto_dir_inf";
    const tam=val("rt_qr_tam")||"140";
    const txt=val("rt_qr_txt").trim();
    const modo=val("rt_qr_modo")||"sempre";
    const ativo=$("#rt_qr_ativo").checked;
    if(!ativo){toast("Ative o toggle primeiro.");return}
    // Inject QR into modal using the same glassmorphism render
    const link=handle.startsWith("@")?`https://www.youtube.com/${handle}?sub_confirmation=1`:(handle.startsWith("UC")?`https://www.youtube.com/channel/${handle}?sub_confirmation=1`:handle);
    await new Promise(r=>{const s=document.createElement("script");s.src="https://cdn.jsdelivr.net/npm/qrcodejs@1.0.0/qrcode.min.js";s.onload=r;document.head.appendChild(s)});
    const qrDiv=document.createElement("div");qrDiv.style.display="none";document.body.appendChild(qrDiv);
    new QRCode(qrDiv,{text:link,width:200,height:200,colorDark:"#000000",colorLight:"#ffffff",correctLevel:QRCode.CorrectLevel.M});
    await new Promise(r=>setTimeout(r,100));
    const qrImg=qrDiv.querySelector("img");const qrDataUri=qrImg?qrImg.src:"";
    qrDiv.remove();
    // Build glassmorphism frame HTML (mirrors doc_pecas._qr_code_overlay)
    const lang=(navigator.language||"pt").split("-")[0];
    const txtMap={"pt":"Inscreva-se no canal","en":"Subscribe to channel","es":"Suscríbete al canal","fr":"Abonnez-vous à la chaîne","de":"Kanal abonnieren","it":"Iscriviti al canale","ru":"Подпишись на канал","ja":"チャンネル登録","ko":"채널 구독","zh":"订阅频道","ar":"اشترك في القناة","hi":"चैनल को सब्सक्राइब करें","tr":"Kanalına abone ol","pl":"Zasubskrybuj kanał"};
    const texto=txt||txtMap[lang]||"Subscribe to channel";
    const size=parseInt(tam);const qrDisplay=Math.max(80,Math.min(180,size-24));
    const frameHTML=`
      <div class="qr-frame" style="
        display:inline-flex;flex-direction:column;align-items:center;gap:10px;
        padding:16px 18px 14px;
        background:linear-gradient(135deg,rgba(255,255,255,.18),rgba(255,255,255,.06));
        backdrop-filter:blur(18px) saturate(150%);
        -webkit-backdrop-filter:blur(18px) saturate(150%);
        border:1px solid rgba(255,255,255,.25);
        border-radius:22px;
        box-shadow:0 8px 32px rgba(0,0,0,.45),0 2px 8px rgba(0,0,0,.3),inset 0 1px 0 rgba(255,255,255,.3),inset 0 -1px 0 rgba(0,0,0,.15);
        /* No min-width - let content dictate size, cap at reasonable max */
        max-width:90vw;
      ">
        <!-- QR Code container - prevents clipping -->
        <div style="
          display:flex;align-items:center;justify-content:center;
          width:${qrDisplay}px;height:${qrDisplay}px;
          background:#fff;border-radius:14px;
          box-shadow:inset 0 0 0 1px rgba(0,0,0,.06),0 4px 16px rgba(0,0,0,.25),0 0 0 2px rgba(255,255,255,.15);
          flex-shrink:0; /* QR never shrinks */
        ">
          <img src="${qrDataUri}" width="${qrDisplay-8}" height="${qrDisplay-8}" style="display:block" alt="QR Code">
        </div>
        <!-- Text - allows wrapping if needed, centered -->
        <div style="
          color:#fff;font-size:clamp(15px,3.2vw,20px);font-weight:700;letter-spacing:.02em;
          text-shadow:0 2px 10px rgba(0,0,0,.9),0 0 2px rgba(0,0,0,.8);
          line-height:1.2;text-align:center;
          max-width:100%;word-break:keep-all;overflow-wrap:anywhere;
        ">${texto}</div>
        <!-- Subtle pulse ring (CSS animation) -->
        <div class="qr-pulse" style="
          position:absolute;inset:-8px;border-radius:26px;
          border:2px solid rgba(255,255,255,.35);
          opacity:0;animation:qrPulse 3s ease-out infinite;
          pointer-events:none;
        "></div>
      </div>
      <style>
        @keyframes qrPulse {0%{transform:scale(1);opacity:.4}70%{transform:scale(1.08);opacity:0}100%{transform:scale(1.08);opacity:0}}
        .qr-pulse{position:absolute;inset:-8px;border-radius:26px;border:2px solid rgba(255,255,255,.35);opacity:0;animation:qrPulse 3s ease-out infinite;pointer-events:none}
        /* Ensure frame contains everything properly */
        .qr-frame{position:relative;overflow:visible}
      </style>
    `;
    // Position classes
    const posMap={"canto_dir_inf":"qr-pos-br","canto_esq_inf":"qr-pos-bl","canto_dir_sup":"qr-pos-tr","canto_esq_sup":"qr-pos-tl"};
    const posClass=posMap[pos]||"qr-pos-br";
    // Show modal
    const modal=$("#rt_qr_modal");
    const frame=$("#rt_qr_modal_frame");
    frame.innerHTML=`
      <div style="width:100%;height:100%;background:linear-gradient(135deg,#0d1520 0%,#1a0d1a 50%,#0d1515 100%);position:relative">
        <div style="position:absolute;inset:0;background:url('data:image/svg+xml,%3Csvg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 1920 1080%22%3E%3Cfilter id=%22n%22%3E%3CfeTurbulence type=%22fractalNoise%22 baseFrequency=%220.003%22 numOctaves=%224%22 stitchTiles=%22stitch%22/%3E%3C/filter%3E%3Crect width=%221920%22 height=%221080%22 filter=%22url(%23n)%22 opacity=%220.03%22/%3E%3C/svg%3E') center/cover"></div>
        <div class="cap" style="position:absolute;bottom:140px;left:50%;transform:translateX(-50%);width:80%;max-width:1200px;text-align:center;pointer-events:none">
          <div style="background:rgba(0,0,0,.7);padding:16px 24px;border-radius:12px;font-size:28px;color:#fff;font-weight:500;text-shadow:0 2px 8px rgba(0,0,0,.9);font-family:Inter,sans-serif">Legenda simulada do vídeo aparecendo aqui...</div>
        </div>
        <div class="fonte-rodape" style="position:absolute;bottom:60px;left:60px;pointer-events:none">
          <div style="background:rgba(0,0,0,.6);padding:6px 12px;border-radius:8px;font-size:11px;color:rgba(255,255,255,.7);font-family:monospace;white-space:nowrap">FONTE · Canal/Arquivo/Ilustração gerada por IA</div>
        </div>
        <div class="credit" style="position:absolute;top:60px;left:60px;pointer-events:none">
          <div style="background:rgba(0,0,0,.6);padding:6px 12px;border-radius:8px;font-size:11px;color:rgba(255,255,255,.7);font-family:monospace;white-space:nowrap">${handle}</div>
        </div>
        <div id="qr-overlay" class="qr-auto-pos ${posClass}" style="position:fixed;z-index:9999;pointer-events:none;font-family:Inter,sans-serif;transition:transform .4s cubic-bezier(.2,.8,.2,1),opacity .4s,box-shadow .4s;opacity:1">
          ${frameHTML}
        </div>
      </div>
    `;
    modal.style.display="flex";
    document.body.style.overflow="hidden";
    // Fixed 960x540 popup - no scaling needed
    // Close handlers
    const close=()=>{modal.style.display="none";document.body.style.overflow="";};
    $("#rt_qr_modal_close").onclick=close;
    modal.onclick=(e)=>{if(e.target===modal)close();};
    document.addEventListener("keydown",function esc(e){if(e.key==="Escape"){close();document.removeEventListener("keydown",esc);}});
    // Copy config
    $("#rt_qr_modal_copy").onclick=()=>{const cfg={ativo,handle,posicao:pos,tamanho:tam,texto_personalizado:txt,modo};navigator.clipboard.writeText(JSON.stringify(cfg,null,2)).then(()=>toast("Config copiada!"));};
    return
  }
  if(a==="voz-canal"){return popVozCanal()}
  if(a==="claude-resp"){const r=await API("/api/rot/claude",{id:d.j,escolha:d.e});if(r.erro)return toast(r.erro);
    toast(d.e==="tentar"?"Tentando de novo com as outras IAs…":d.e==="claude"?"Seguindo com o Claude neste roteiro":"Roteiro cancelado");return poll()}
  if(a==="job-cancelar"){if(confirm("Cancelar este roteiro? O que já foi feito dele é perdido.")){await API("/api/rot/job/apagar",{id:d.j});toast("Roteiro cancelado");return poll()}return}
  if(a==="job-tirar"){await API("/api/rot/job/apagar",{id:d.j});return poll()}
  if(a==="ajustar-abre"){const j=(R.e.jobs||[]).find(x=>x.id===d.j),f=j&&j.refazer;if(!f)return toast("Esse trabalho não está mais na lista.");
    popup("Ajustar e tentar de novo",`<div class="rt-err" style="margin-bottom:12px">${esc(j.erro)}</div>
      <label class="rt-sub">Título</label><input id="rt_aj_t" style="width:100%" value="${esc(f.sugerido||f.titulo)}">${f.sugerido?`<div class="rt-sub">Preenchido com a sugestão. Original: ${esc(f.titulo)}</div>`:""}
      <label class="rt-sub" style="display:block;margin-top:10px">Instruções para este roteiro (opcional)</label><textarea id="rt_aj_x" rows="4" style="width:100%">${esc(f.extra||"")}</textarea>
      ${f.promessa?`<label style="display:flex;gap:8px;margin-top:10px"><input type="checkbox" id="rt_aj_l"> Gerar mesmo assim com o meu título</label>`:""}
      <div class="rt-ctrl" style="margin-top:14px"><button class="rt-ouro" data-rt="ajustar-vai" data-j="${j.id}">Tentar de novo</button></div>`);
    const c=$("#rt_aj_l");if(c)c.onchange=()=>{if(c.checked)$("#rt_aj_t").value=f.titulo};return}
  if(a==="ajustar-vai"){const r=await API("/api/rot/refazer",{id:d.j,titulo:val("rt_aj_t"),extra:val("rt_aj_x"),livre:!!($("#rt_aj_l")&&$("#rt_aj_l").checked)});
    if(r.erro)return toast(r.erro);fechaPopup();toast("Tentando de novo…");return poll()}
  if(a==="continuar-parado"){const jid=d.j,n=+(($("#rt_pn_"+jid)||{}).value||0);const r=await API("/api/rot/continuar-parado",{id:jid,n});if(r.erro)return toast(r.erro);toast("Continuando com: "+r.titulo);return poll()}
  if(a==="conferir"){fechaPopup();const r=await API("/api/rot/conferir",{dir:d.dir});if(r.erro)return toast(r.erro);toast("Conferindo os dados desse roteiro…");return poll()}
  if(a==="tentar"){await API("/api/rot/tentar",{canal:R.cur});toast("Tentando de novo…");return poll()}
  if(a==="apagar-canal"){if(confirm(`Apagar o canal "${canal().name}" e as referências dele? Os roteiros já gerados continuam salvos.`)){await API("/api/rot/canal/apagar",{id:R.cur});R.view="home";await poll();desenha()}return}
  if(a==="gerar"){
    const titulos=($("#rt_titulos").value||"").split("\n").map(s=>s.trim()).filter(Boolean);if(!titulos.length)return toast("Coloque ao menos um título.");
    const fidelidade=$("#rt_gfid").checked;
    const enviar=$("#rt_genv").checked;
    if(enviar&&!canal().estilo)return toast("Escolha o estilo de edição do canal em Ajustes antes de enviar para a produção.");
    const r=await API("/api/rot/gerar",{canal:R.cur,titulos,palavras:+val("rt_gdur")||null,pesquisa:val("rt_gpes")==="1",qa:val("rt_gqa")==="1",extra:val("rt_gextra"),lista:val("rt_glista"),proximos:($("#rt_gprox")||{}).value||"",fidelidade,base:($("#rt_gbase")||{}).value||"",enviar,vender:!!($("#rt_gvenda")&&$("#rt_gvenda").checked)});
    if(r.erro)return toast(r.erro);$("#rt_titulos").value="";toast(titulos.length>1?titulos.length+" roteiros começaram":"Roteiro começou");return poll();
  }
  if(a==="ver"){const t=await fetch(`/rot/arq/${d.dir}/${d.f}`).then(r=>r.ok?r.text():"(arquivo não encontrado)");R.ver={dir:d.dir,f:d.f,texto:t};return mostraViewer()}
  if(a==="pop-fecha")return fechaPopup();
  if(a==="info")return popInfo(d.dir);
  if(a==="adaptar-abre")return popAdaptar(d.dir);
  if(a==="adaptar"){
    const destinos=[...$$(".rt_ad_i:checked")].map(i=>({idioma:i.value}));
    const o=val("rt_ad_outro");if(o)destinos.push({idioma:o});
    if(!destinos.length)return toast("Marque pelo menos um idioma.");
    const r=await API("/api/rot/adaptar",{dir:d.dir,destinos});
    if(r.erro)return toast(r.erro);fechaPopup();toast(destinos.length+" adaptaç"+(destinos.length>1?"ões começaram":"ão começou")+". Acompanhe em “Em andamento”.");return poll()}
  if(a==="voz-sel"&&R.ev){R.ev.sel=d.id;return evLista()}
  if(a==="voz-fav"&&R.ev){R.ev.fav=!R.ev.fav;b.classList.toggle("on",R.ev.fav);return evLista()}
  if(a==="voz-todos"&&R.ev){R.ev.todos=!R.ev.todos;b.classList.toggle("on",R.ev.todos);return evLista()}
  if(a==="voz-play"){ev.stopPropagation();const v=(R.dpv&&R.dpv.vozes||[]).find(x=>x.id===d.id);if(!v||!v.amostra)return toast("Sem amostra para esta voz.");if(R.audio)try{R.audio.pause()}catch(e){}R.audio=new Audio(v.amostra);R.audio.play().catch(()=>toast("Não consegui tocar a amostra."));return}
  if(a==="voz-canal-ok"){
    const vv=R.ev&&R.ev.vozes.find(v=>v.id===R.ev.sel);
    if(!vv)return toast("Escolha uma voz.");
    await API("/api/rot/canal",{id:R.cur,nome:canal().name,idioma:canal().language,publico:canal().audience||"",voz_dp:vv.id,voz_dp_nome:vv.nome});
    fechaPopup();toast("Voz salva para este canal.");await poll();return desenha();
  }
  if(a==="voz-canal-limpar"){
    await API("/api/rot/canal",{id:R.cur,nome:canal().name,idioma:canal().language,publico:canal().audience||"",voz_dp:"",voz_dp_nome:""});
    fechaPopup();toast("Voz limpa: volta a usar a do estilo.");await poll();return desenha();
  }
  if(a==="copiar-bp"){const t=(b.closest(".rt-bp")||{}).innerText||"";try{await navigator.clipboard.writeText(t.replace(/^Copiar tudo\s*/,""));toast("Estrutura copiada.")}catch(e){toast("Não consegui copiar.")}return}
  if(a==="copiar"){try{await navigator.clipboard.writeText(R.ver.texto);toast("Copiado.")}catch(e){toast("Não consegui copiar.")}return}
  if(a==="enviar")return popEnviar(d.dir,!!d.reenvia);
  if(a==="enviar-ok"){
    if(d.reenvia&&!confirm("Este roteiro já foi enviado. Mandar para a produção de novo (vai gerar outro vídeo)?"))return;
    const vv=R.ev&&R.ev.vozes.find(v=>v.id===R.ev.sel),voz=vv?{voz_dp:vv.id,voz_dp_nome:vv.nome}:null;
    const r=await API("/api/rot/enviar",{dir:d.dir,forcar:!!d.reenvia,voz});
    if(r.erro){toast(r.erro);return poll()}
    fechaPopup();toast("Enviado! O vídeo entrou na fila da produção.");return poll();
  }
  if(a==="editar-titulo"){return popEditarTitulo(d.dir)}
  if(a==="salvar-titulo"){
    const novo=($("#rt_ed_tit")||{}).value||"";
    if(!novo.trim())return toast("Preencha o título.");
    const aj=!!($("#rt_ed_ajusta")||{}).checked;
    const r=await API(aj?"/api/rot/retitular":"/api/rot/editar-titulo",{dir:d.dir,titulo:novo.trim()});
    if(r&&r.erro){toast(r.erro);return}
    fechaPopup();toast(aj?"Ajustando o roteiro ao novo título… acompanhe em Trabalhos.":"Título salvo.");await poll();return desenha();
  }
  if(a==="ver-standby"){R.verStandby=!R.verStandby;return dinamico()}
  if(a==="standby"){const r=await API("/api/rot/canal/standby",{id:d.id,sim:!!d.sim});if(r.erro)return toast(r.erro);
    toast(d.sim?"Canal em stand-by. Nada foi apagado.":"Canal de volta.");await poll();return R.view==="canal"?desenha():dinamico()}
  if(a==="apagar")return popApagar([d.dir]);
  if(a==="apagar-ok"){
    const dirs=R.apagar||[],video=!!($("#rt_ap_video")||{}).checked;R.apagar=null;fechaPopup();
    let erro="",n=0;
    for(const dir of dirs){const r=await API("/api/rot/roteiro/apagar",{dir,video});if(r.erro)erro=r.erro;else n++}
    toast(erro||`${n} roteiro${n===1?"":"s"} apagado${n===1?"":"s"}${video?" com o vídeo":""}.`);await poll();return desenha();
  }
  if(a==="baixar-selecionados"){
    const sel=[...$$(".rt_hist_sel:checked")].map(x=>x.dataset.dir);
    if(!sel.length)return toast("Nenhum roteiro selecionado.");
    toast(`Baixando ${sel.length} roteiro${sel.length>1?"s":""}… Se o navegador perguntar, permita baixar vários arquivos.`);
    for(const dir of sel){const l=document.createElement("a");l.href=($(`.rt-pronto[data-dir="${dir}"] a[download]`)||{}).href||`/rot/arq/${dir}/roteiro.txt?baixar=1`;l.download="";document.body.appendChild(l);l.click();l.remove();await new Promise(r=>setTimeout(r,600))}
    return;
  }
  if(a==="apagar-selecionados"){
    const sel=[...$$(".rt_hist_sel:checked")].map(x=>x.dataset.dir);
    if(!sel.length)return toast("Nenhum roteiro selecionado.");
    return popApagar(sel);
  }
  if(a==="preset"){await API("/api/rot/preset",{id:d.id});return poll()}
  if(a==="salvar-roles"){const roles={};$$("[data-role]").forEach(i=>roles[i.dataset.role]=i.value);await API("/api/rot/roles",{roles});toast("Salvo.");return poll()}
  if(a==="testar"){const o=$("#rt_tout");o.textContent="testando…";const r=await API("/api/rot/testar",{spec:val("rt_tspec")});o.textContent=r.ok?`OK em ${r.segundos}s — “${r.saida}”`:"FALHOU: "+r.erro}
});
document.addEventListener("change",ev=>{
  const cb=ev.target.closest(".rt_hist_sel");
  if(cb){
    const any=$$(".rt_hist_sel:checked").length>0;
    $("#rt_hist_apagar_sel").disabled=$("#rt_hist_baixar_sel").disabled=!any;
    const all=$$(".rt_hist_sel").length>0 && $$(".rt_hist_sel:checked").length===$$(".rt_hist_sel").length;
    $("#rt_hist_todos").checked=all;
  }
});
})();

/* 16/dez: opções de marcar mostram só o nome; a explicação abre no ⓘ */
(function(){
  function enxuga(){
    document.querySelectorAll(".rt-chk > span > .rt-sub").forEach(sub=>{
      const t=sub.textContent.trim();if(sub.dataset.ex||!t.startsWith("("))return;
      sub.dataset.ex="1";sub.textContent=t.replace(/^\(|\)$/g,"");sub.classList.add("rt-ex");
      const b=document.createElement("button");b.type="button";b.className="rt-inf";b.textContent="i";b.title="O que essa opção faz";b.setAttribute("aria-expanded","false");
      b.onclick=e=>{e.preventDefault();e.stopPropagation();b.setAttribute("aria-expanded",sub.classList.toggle("aberta"))};
      sub.before(b);
    });
  }
  new MutationObserver(enxuga).observe(document.body,{childList:true,subtree:true});enxuga();
})();
// 29/dez: referencias em sequencia (E1, E2...) e troca de posicao pela caixinha
function nRef(c,id){const r=(c.refs_base||[]).find(r=>r.id===id);return r&&r.e?r.e:999}
document.addEventListener("change",async ev=>{const s=ev.target.closest&&ev.target.closest("select[data-refpos]");if(!s)return;
  const r=await API("/api/rot/ref/editar",{canal:R.cur,id:s.dataset.refpos,pos:+s.value});toast(r.erro||"Ordem salva");s.blur();poll()});
