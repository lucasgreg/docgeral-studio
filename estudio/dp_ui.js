/* Imagens pelo DarkPlanner (modo assistido): cartão em Configurações › Contas do Flow e aviso flutuante enquanto o estúdio espera
   você colar os prompts no app. Usa o que o ui.html já tem: API(), esc(), toast(). */
(function(){
"use strict";
if(typeof API!=="function") return;
const $=(s,r=document)=>r.querySelector(s);
const copia=async(t,ok)=>{try{await navigator.clipboard.writeText(t);toast(ok)}catch(e){toast("Não consegui copiar.")}};

async function cartao(){
  const pag=$('[data-pag="config/flow"]');if(!pag||$("#dp-card"))return;
  const c=await API("/api/dp-imagens");if(c.erro)return;
  const d=document.createElement("div");d.className="card";d.id="dp-card";
  d.innerHTML=`<div class="passo"><b>·</b><h2>Imagens pelo DarkPlanner App</h2></div>
   <p class="dica" style="margin:0 0 10px">Mais rápido que o Flow: o app do DarkPlanner gera o lote inteiro de uma vez. Ligado, sempre que um vídeo precisar de imagens de IA o estúdio junta os prompts numerados, <b>copia para a área de transferência</b>, abre o DarkPlanner e avisa o nome do projeto. Você faz só: <b>Novo projeto → nome → colar (Cmd+V)</b>. O estúdio vigia a pasta, pega as imagens sozinho e segue o vídeo. O que não chegar no prazo vai para o Flow.</p>
   ${c.mac&&c.app?"":`<div class="rt-err" style="display:block">${c.mac?"O app DarkPlanner não está em /Applications.":"Este modo é só para o Mac."}</div>`}
   <label class="chk" style="display:flex;gap:10px;align-items:center;margin:8px 0"><input type="checkbox" id="dp-ativo" ${c.ativo?"checked":""}><span>Usar o app DarkPlanner para gerar as imagens de IA</span></label>
   <label class="eyebrow">Pasta onde o DarkPlanner salva os projetos</label><input type="text" id="dp-pasta" value="${esc(c.pasta)}">
   <label class="eyebrow" style="margin-top:8px">Esperar as imagens por até (minutos)</label><input type="number" id="dp-min" min="5" max="120" value="${+c.espera_min||40}" style="max-width:120px">
   <div style="margin-top:12px"><button class="bt pq" id="dp-salvar">Salvar</button></div>`;
  pag.insertBefore(d,pag.firstChild);
  $("#dp-salvar").onclick=async()=>{const r=await API("/api/dp-imagens",{ativo:$("#dp-ativo").checked,pasta:$("#dp-pasta").value,espera_min:+$("#dp-min").value||40});toast(r.erro||(r.ativo?"Ligado: as imagens vão pelo DarkPlanner.":"Desligado: as imagens vão pelo Flow."))};
}

let ultimo="";
async function aviso(){
  if(document.visibilityState==="hidden")return;
  const c=await API("/api/dp-imagens");const lista=(c&&c.esperas)||(c&&c.esperando?[c.esperando]:[]);let b=$("#dp-aviso");
  if(!lista.length||c.erro){if(b)b.parentNode.removeChild(b);ultimo="";return}
  if(!b){b=document.createElement("div");b.id="dp-aviso";b.style.cssText="position:fixed;right:18px;bottom:18px;z-index:950;width:min(400px,92vw);display:flex;flex-direction:column;gap:10px;max-height:80vh;overflow:auto";document.body.appendChild(b)}
  const h=lista.map((e,i)=>`<div style="background:var(--el);border:1px solid var(--gold);border-radius:14px;padding:14px 16px;box-shadow:0 14px 40px rgba(0,0,0,.45)">
   <div style="font-weight:700;margin-bottom:6px">🅳 DarkPlanner está esperando você${lista.length>1?` <span class="rt-sub">(${i+1} de ${lista.length})</span>`:""}</div>
   <div class="rt-sub" style="margin-bottom:8px">No app: <b>Novo projeto</b> → nome <b>${esc(e.projeto)}</b> → colar os prompts (Cmd+V). ${e.n} prompts.<br>Recebidas: <b>${e.feitas||0}</b> de ${e.n}</div>
   <div style="display:flex;gap:6px;flex-wrap:wrap"><button class="bt pq" data-dp="nome" data-i="${i}">Copiar nome</button><button class="bt pq" data-dp="prompts" data-i="${i}">Copiar prompts</button><button class="bt pq" data-dp="abrir" data-i="${i}">Abrir DarkPlanner</button></div></div>`).join("");
  if(h!==ultimo){b.innerHTML=h;ultimo=h}
  b._l=lista;
}
document.addEventListener("click",async ev=>{
  const x=ev.target.closest("[data-dp]");if(!x)return;const b=$("#dp-aviso"),e=b&&b._l&&b._l[+x.dataset.i];if(!e)return;
  if(x.dataset.dp==="nome")return copia(e.projeto,"Nome copiado.");
  if(x.dataset.dp==="prompts")return copia(e.texto||"","Prompts copiados.");
  if(x.dataset.dp==="abrir"){await API("/api/dp-imagens",{acao:"abrir"});toast("Abrindo o DarkPlanner…")}
});
/* 2/dez: narração do DarkPlanner travada na API -> gerar no site; o estúdio acha o áudio no histórico da conta pelo texto */
let ultimoV="";
async function avisoVoz(){
  if(document.visibilityState==="hidden")return;
  const c=await API("/api/dp-voz");const lista=(c&&c.esperas)||[];let b=$("#dp-voz");
  if(!lista.length||c.erro){if(b)b.parentNode.removeChild(b);ultimoV="";return}
  if(!b){b=document.createElement("div");b.id="dp-voz";b.style.cssText="position:fixed;right:18px;top:18px;z-index:951;width:min(420px,92vw);display:flex;flex-direction:column;gap:10px;max-height:80vh;overflow:auto";document.body.appendChild(b)}
  const h=lista.map((e,i)=>`<div style="background:var(--el);border:1px solid var(--gold);border-radius:14px;padding:14px 16px;box-shadow:0 14px 40px rgba(0,0,0,.45)">
   <div style="font-weight:700;margin-bottom:6px">🎙 Voz do DarkPlanner travada na API${lista.length>1?` <span class="rt-sub">(${i+1} de ${lista.length})</span>`:""}</div>
   <div class="rt-sub" style="margin-bottom:8px">Gere no <b>site</b>: voz <b>${esc(e.voz_nome||e.voz||"")}</b>, nome <b>${esc(e.nome)}</b>, colar o texto (${(+e.chars||0).toLocaleString("pt-BR")} caracteres). Deixe a <b>legenda palavra por palavra</b> ligada.<br>O estúdio acha o áudio pronto sozinho e segue. Esperando há ${e.min||0} min.</div>
   <div style="display:flex;gap:6px;flex-wrap:wrap"><button class="bt pq" data-dpv="nome" data-i="${i}">Copiar nome</button><button class="bt pq" data-dpv="texto" data-i="${i}">Copiar texto</button><button class="bt pq" data-dpv="site" data-i="${i}">Abrir site</button></div></div>`).join("");
  if(h!==ultimoV){b.innerHTML=h;ultimoV=h}
  b._l=lista;
}
document.addEventListener("click",ev=>{
  const x=ev.target.closest("[data-dpv]");if(!x)return;const b=$("#dp-voz"),e=b&&b._l&&b._l[+x.dataset.i];if(!e)return;
  if(x.dataset.dpv==="nome")return copia(e.nome,"Nome copiado.");
  if(x.dataset.dpv==="texto")return copia(e.texto||"","Texto da narração copiado.");
  if(x.dataset.dpv==="site")window.open(e.site||"https://app.darkplanner.com.br","_blank");
});
setInterval(()=>{cartao();aviso();avisoVoz()},4000);cartao();avisoVoz();
})();
