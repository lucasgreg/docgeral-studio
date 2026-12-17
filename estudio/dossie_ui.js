/* 16/dez: "Editor" — editor em tela cheia com a linha do tempo real de cada vídeo (só leitura) */
(function(){
"use strict";
if(typeof API!=="function")return;
const q=s=>document.querySelector(s),qa=s=>[...document.querySelectorAll(s)];
const svg=(d,n=18)=>`<svg viewBox="0 0 24 24" width="${n}" height="${n}" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
const IC={film:'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 4v16M17 4v16M3 9h4M3 15h4M17 9h4M17 15h4"/>',play:'<path d="M8 5l11 7-11 7z"/>',pause:'<path d="M8 5v14M16 5v14"/>',
 ini:'<path d="M6 5v14M19 5l-9 7 9 7z"/>',fim:'<path d="M18 5v14M5 5l9 7-9 7z"/>',ant:'<path d="M15 6l-6 6 6 6"/>',prox:'<path d="M9 6l6 6-6 6"/>',volta:'<path d="M19 12H5M11 6l-6 6 6 6"/>',
 pasta:'<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',som:'<path d="M4 9v6h4l5 4V5L8 9zM17 9a4 4 0 0 1 0 6"/>',olho:'<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="2.5"/>',cheia:'<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>'};
const ico=(k,n)=>svg(IC[k],n);

/* botão do menu */
const irmao=$(".item[data-secao='shorts']")||$(".item[data-secao='estudio']");
const nav=document.createElement("button");nav.className="item";nav.innerHTML=irmao.innerHTML;
const s0=nav.querySelector("svg");if(s0)s0.outerHTML=ico("film");
const tx=[...nav.querySelectorAll("*")].filter(x=>!x.children.length&&x.textContent.trim().length>2&&!x.closest("svg"));
if(tx[0])tx[0].textContent="Editor";if(tx[1])tx[1].textContent="timeline dos vídeos";
irmao.after(nav);nav.onclick=()=>abreEditor();

const css=document.createElement("style");css.textContent=`
#ed{position:fixed;inset:0;z-index:900;background:var(--bg);color:var(--tx);display:flex;flex-direction:column;gap:6px;padding:0 6px 6px;font-size:13px}
#ed[hidden]{display:none}#ed button{font:inherit;color:inherit;background:none;border:0;cursor:pointer}#ed button:hover{background:var(--hover)}
.ed-top{display:flex;align-items:center;gap:10px;height:48px;flex:none;border-bottom:1px solid var(--line);margin:0 -6px;padding:0 12px}
#ed .ed-bt{border:1px solid var(--line2);border-radius:9px;padding:6px 11px;display:flex;gap:7px;align-items:center}
#ed .ed-azul{background:var(--gold);border-color:var(--gold);color:var(--on-gold);font-weight:700}#ed .ed-azul:hover{background:var(--gold2)}
.ed-aba{border:1px solid var(--line2);border-radius:9px;padding:6px 12px;background:var(--el);font-weight:700;max-width:38vw;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ed-meio{flex:1;min-height:0;display:grid;grid-template-columns:290px minmax(0,1fr) 300px;gap:6px}
.ed-cx{background:var(--el);border:1px solid var(--line);border-radius:12px;min-height:0;display:flex;flex-direction:column;overflow:hidden}
.ed-abas{display:flex;border-bottom:1px solid var(--line);padding:4px}#ed .ed-abas button{flex:1;padding:7px 4px;border-radius:8px;color:var(--tx3);font-weight:600}#ed .ed-abas button.on{color:var(--gold);background:var(--hover)}
.ed-tit{padding:10px 12px 8px;font-size:11px;letter-spacing:.05em;text-transform:uppercase;font-weight:700;color:var(--tx2)}
.ed-rol{overflow:auto;min-height:0;flex:1;padding:0 10px 10px}
.ed-bin{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}.ed-m{cursor:pointer;min-width:0}.ed-m div{aspect-ratio:4/3;border-radius:7px;overflow:hidden;background:#111;border:2px solid transparent}.ed-m:hover div{border-color:var(--gold)}
.ed-m img{width:100%;height:100%;object-fit:cover}.ed-m span{display:block;font-size:11px;color:var(--tx3);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-top:2px}
.ed-tela{flex:1;min-height:0;display:flex;align-items:center;justify-content:center;background:#000;margin:8px 8px 0;border-radius:8px;overflow:hidden}.ed-tela video{width:100%;height:100%;object-fit:contain}
.ed-ctl{display:flex;align-items:center;gap:6px;padding:7px 10px;flex-wrap:wrap}#ed .ed-ctl button,#ed .ed-bar button,#ed .ed-nomes button{border-radius:7px;padding:5px;display:flex;align-items:center}
.ed-tc{font:600 13px var(--mono);color:var(--gold);margin:0 8px}.ed-tc i{font-style:normal;color:var(--tx3)}
#ed select.ed-sel{width:auto;padding:4px 8px;margin:0}#ed input[type=range]{width:110px}
.ed-k{margin:12px 0 4px;font-size:11px;font-weight:700;letter-spacing:.05em;text-transform:uppercase;color:var(--tx3)}
.ed-take{display:flex;gap:8px;margin-bottom:9px}.ed-take i{width:4px;flex:none;border-radius:3px}.ed-take a{color:var(--tx2)}
.ed-baixo{height:38vh;min-height:250px;flex:none}
.ed-bar{display:flex;align-items:center;gap:8px;padding:5px 10px;border-bottom:1px solid var(--line)}.ed-bar .esp{flex:1}
.ed-tl{display:flex;flex:1;min-height:0;overflow-y:auto}.ed-nomes{width:104px;flex:none;border-right:1px solid var(--line)}
.ed-nomes>div{display:flex;align-items:center;gap:4px;padding:0 8px;border-bottom:1px solid var(--line);font-weight:700;font-size:12px;box-sizing:border-box}.ed-nomes small{color:var(--tx3);font-weight:500;flex:1}
.ed-rola{overflow-x:auto;flex:1;min-width:0}.ed-faixas{position:relative;min-height:100%}
.ed-f{position:relative;border-bottom:1px solid var(--line);box-sizing:border-box}
.ed-c{position:absolute;top:3px;bottom:3px;overflow:hidden;border-radius:5px;font-size:10px;line-height:1.3;padding:2px 5px;white-space:nowrap;cursor:pointer;box-sizing:border-box;color:#fff;border:1px solid rgba(0,0,0,.35)}
.ed-c img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}.ed-c b{position:absolute;left:0;right:0;top:0;padding:1px 4px;background:rgba(0,0,0,.55);font-weight:600;overflow:hidden}
.ed-c.on{outline:2px solid var(--gold);outline-offset:-1px;z-index:2}
.c-youtube{background:#9b3440}.c-foto{background:#2f7a62}.c-ia{background:#6a49ad}.c-banco{background:#3170a8}.c-quadro{background:#7d6a2f}.c-g{background:#b07d17}.c-n{background:#2d5362;white-space:normal}.c-s{background:#2f8a52;padding:0}
.ed-onda{position:absolute;left:0;top:3px;height:calc(100% - 6px);background:rgba(79,209,197,.12)}
.ed-reg{height:24px;position:relative;cursor:ew-resize;font:10px var(--mono);color:var(--tx3);border-bottom:1px solid var(--line);box-sizing:border-box}.ed-reg span{position:absolute;top:5px;border-left:1px solid var(--line2);padding-left:4px;height:14px}
.ed-play{position:absolute;top:0;bottom:0;width:2px;margin-left:-1px;background:#2f80ff;pointer-events:none;z-index:4}.ed-play:before{content:"";position:absolute;top:0;left:-5px;border:6px solid transparent;border-top-color:#2f80ff}
.ed-pop{position:absolute;inset:0;background:rgba(0,0,0,.5);z-index:10;display:flex;align-items:center;justify-content:center}
.ed-jan{width:min(980px,94vw);height:min(640px,86vh);background:var(--el);border:1px solid var(--line2);border-radius:16px;display:flex;flex-direction:column;overflow:hidden;box-shadow:0 30px 80px rgba(0,0,0,.45)}
.ed-jt{display:flex;gap:10px;align-items:center;padding:12px 14px;border-bottom:1px solid var(--line)}.ed-jt h3{margin:0;flex:1;font-size:16px}#ed .ed-jt input{width:260px;margin:0}
.ed-jc{flex:1;min-height:0;display:grid;grid-template-columns:250px minmax(0,1fr)}
.ed-pastas{border-right:1px solid var(--line);overflow:auto;padding:8px}#ed .ed-pastas button{display:flex;gap:9px;align-items:center;width:100%;text-align:left;padding:9px 10px;border-radius:9px}#ed .ed-pastas button.on{background:var(--hover);color:var(--gold);font-weight:700}.ed-pastas span{flex:1;line-height:1.3}
.ed-grade{overflow:auto;padding:14px;display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:14px;align-content:start;grid-auto-rows:max-content}
.ed-p{cursor:pointer;border:1px solid var(--line);border-radius:12px;overflow:hidden}.ed-p:hover{border-color:var(--gold);box-shadow:0 0 0 1px var(--gold)}.ed-p div{aspect-ratio:16/9;background:#111}.ed-p img{width:100%;height:100%;object-fit:cover}
.ed-p p{margin:0;padding:8px 9px;line-height:1.35;font-weight:600}.ed-p small{display:block;color:var(--tx3);font-weight:500;margin-top:3px}
.ed-vazio{margin:auto;text-align:center;color:var(--tx3)}
#ed .ed-abas{flex-wrap:nowrap;overflow-x:auto;scrollbar-width:none}#ed .ed-abas button{flex:1 0 auto;display:flex;flex-direction:column;align-items:center;gap:3px;font-size:10.5px;padding:6px 5px;min-width:0}
.ed-meio{grid-template-columns:340px minmax(0,1fr) 300px}
.ed-sec{border:1px solid var(--line);border-radius:10px;padding:10px;margin-bottom:8px;background:var(--el2)}.ed-sec h4{margin:0 0 8px;font-size:11px;letter-spacing:.05em;text-transform:uppercase;color:var(--tx2)}
.ed-lin{display:grid;grid-template-columns:76px minmax(0,1fr) 44px;gap:8px;align-items:center;margin-bottom:6px;font-size:12px}#ed .ed-lin input[type=range]{width:100%}.ed-lin b{font:600 11px var(--mono);text-align:right}
#ed .ed-sec textarea,#ed .ed-sec input[type=text],#ed .ed-sec select{width:100%;margin:0 0 6px;padding:7px 9px;font-size:12px;min-height:0}
.ed-item{display:flex;gap:9px;align-items:center;padding:7px 8px;border:1px solid var(--line);border-radius:8px;margin-bottom:5px;cursor:pointer;font-size:12px;line-height:1.35}.ed-item:hover{border-color:var(--gold)}.ed-item code{font:600 10.5px var(--mono);color:var(--gold);flex:none}.ed-item span{min-width:0;overflow:hidden;text-overflow:ellipsis}
.ed-par{display:flex;justify-content:space-between;gap:10px;padding:6px 0;border-bottom:1px solid var(--line);font-size:12px}.ed-par b{text-align:right}
.ed-tela{position:relative}.ed-leg,.ed-sobre{position:absolute;left:8%;right:8%;text-align:center;pointer-events:none;font-weight:700;color:#fff;text-shadow:0 2px 6px #000,0 0 3px #000}
.ed-leg{bottom:7%}.ed-sobre{top:12%;font-size:22px}.ed-sobre span{background:rgba(0,0,0,.72);border-left:4px solid var(--gold);padding:6px 14px;display:inline-block}
.ed-selo{font-size:11px;color:var(--tx3);border:1px solid var(--line2);border-radius:20px;padding:3px 10px}
#ed .ed-bar button:disabled{opacity:.3;cursor:default}.ed-sep{width:1px;height:18px;background:var(--line2)}
.ed-c.sel{outline:2px solid #2f80ff;outline-offset:-2px;z-index:3}.ed-c.mov{cursor:grab}
.ed-c u{position:absolute;top:0;bottom:0;width:6px;cursor:ew-resize;z-index:2;text-decoration:none}.ed-c.sel u{background:#2f80ff}.ed-c u.e{left:0}.ed-c u.d{right:0}
.c-a{background:transparent;border:0}
@media(max-width:1100px){.ed-meio{grid-template-columns:240px minmax(0,1fr) 230px}.ed-bin{grid-template-columns:repeat(2,1fr)}}
@media(max-width:780px){.ed-meio{grid-template-columns:minmax(0,1fr)}.ed-meio>.ed-lado{display:none}}`;
document.head.appendChild(css);

const ed=document.createElement("div");ed.id="ed";ed.hidden=true;document.body.appendChild(ed);
let lista=[],V=null,px=10,atual=-1,filtro="todos",escondidas={},pasta="",busca="";
const tc=s=>{const h=Math.floor(s/3600),m=Math.floor(s%3600/60),x=Math.floor(s%60);return (h?h+":":"")+String(m).padStart(2,"0")+":"+String(x).padStart(2,"0")};
const thumb=(slug,s)=>`/dossie/arq/${slug}/${Math.round(s*10)}.jpg`;
const video=()=>q("#ed-video");

function casca(){
  ed.innerHTML=`<div class="ed-top"><b style="display:flex;gap:7px;align-items:center;color:var(--gold)">${ico("film",20)}EDITOR</b>
   <button class="ed-bt" data-a="sair">${ico("volta",15)}Voltar ao app</button>${V?`<span class="ed-aba">${esc(V.nome)}</span>`:""}<span style="flex:1"></span>
   <button class="ed-bt ed-azul" data-a="abrir">${ico("pasta",15)}Abrir projeto</button></div><div id="ed-corpo" style="flex:1;min-height:0;display:flex;flex-direction:column;gap:6px"></div>`;
}
async function abreEditor(){
  ed.hidden=false;if(!V){casca();q("#ed-corpo").innerHTML='<div class="ed-vazio">Carregando projetos…</div>'}
  const r=await API("/api/dossie/lista");if(r.erro){toast(r.erro);return}lista=r.videos;
  if(!V){casca();q("#ed-corpo").innerHTML=`<div class="ed-vazio"><p style="font-size:16px">Escolha um vídeo para ver a linha do tempo.</p><button class="ed-bt ed-azul" data-a="abrir" style="margin:auto">${ico("pasta",15)}Abrir projeto</button></div>`;popup()}
}
function popup(){
  let p=q("#ed-pop");if(!p){p=document.createElement("div");p.id="ed-pop";p.className="ed-pop";ed.appendChild(p)}
  p.innerHTML=`<div class="ed-jan"><div class="ed-jt"><h3>Abrir projeto</h3><input type="search" id="ed-busca" placeholder="Procurar pelo nome…" value="${esc(busca)}"><button class="ed-bt" data-a="fecha">Fechar</button></div>
   <div class="ed-jc"><div class="ed-pastas" id="ed-pastas"></div><div class="ed-grade" id="ed-grade"></div></div></div>`;
  q("#ed-busca").oninput=e=>{busca=e.target.value;grade()};grade();
}
function grade(){
  const C={};lista.forEach(v=>(C[v.canal]=C[v.canal]||[]).push(v));
  const nomes=Object.keys(C).sort((a,b)=>a.startsWith("Sem canal")-b.startsWith("Sem canal")||a.localeCompare(b));
  q("#ed-pastas").innerHTML=[["",lista.length,"Todos os vídeos"],...nomes.map(n=>[n,C[n].length,n])].map(([v,n,t])=>`<button data-a="pasta" data-v="${esc(v)}" class="${pasta===v?"on":""}">${ico("pasta",16)}<span>${esc(t)}</span><small>${n}</small></button>`).join("");
  const b=busca.trim().toLowerCase(),l=lista.filter(v=>(!pasta||v.canal===pasta)&&(!b||v.nome.toLowerCase().includes(b)));
  q("#ed-grade").innerHTML=l.map(v=>`<div class="ed-p" data-a="projeto" data-v="${esc(v.slug)}"><div>${v.video?`<img loading="lazy" src="${thumb(v.slug,12)}" alt="">`:""}</div><p>${esc(v.nome)}<small>${v.quando?new Date(v.quando*1000).toLocaleDateString("pt-BR"):""}${v.dur?" · "+tc(v.dur):""}${pasta?"":" · "+esc(v.canal)}</small></p></div>`).join("")||'<div class="ed-vazio">Nada com esse nome.</div>';
}
/* ---------- projeto aberto: os ajustes valem só para a prévia (o MP4 nunca muda) e ficam guardados neste navegador ---------- */
let H=[],R=[],sel=null,aba="midia",leg={ver:false,tam:24,cor:"#ffffff"},vol=1,mudo={},trava={};
const NEUTRO={escala:100,x:0,y:0,giro:0,opac:100,brilho:100,contraste:100,satur:100};
const AJ=[["Transformar",[["escala","Escala",50,200,"%"],["x","Posição X",-50,50,"%"],["y","Posição Y",-50,50,"%"],["giro","Rotação",-45,45,"°"],["opac","Opacidade",0,100,"%"]]],["Cor",[["brilho","Brilho",40,180,"%"],["contraste","Contraste",40,180,"%"],["satur","Saturação",0,200,"%"]]]];
const ABAS=[["midia","Mídia",'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M4 17l5-5 4 4 3-3 4 4"/>'],["audio","Áudio",'<path d="M9 18V6l10-2v12"/><circle cx="6" cy="18" r="3"/><circle cx="16" cy="16" r="3"/>'],["direcao","Direção",'<path d="M4 20L18 6M15 3l1 3M20 8l-3-1M19 3l-2 2"/>'],["graficos","Gráficos",'<rect x="3" y="4" width="8" height="7"/><rect x="13" y="4" width="8" height="7"/><rect x="3" y="14" width="18" height="6"/>'],["texto","Texto",'<path d="M5 6V4h14v2M12 4v16M9 20h6"/>'],["legendas","Legendas",'<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M7 14h4M13 14h4M7 10h10"/>'],["destaques","Destaques",'<path d="M12 3l2 6 6 3-6 2-2 7-2-7-6-2 6-3z"/>']];
const ROT={hook:"Abertura",ritmo:"Ritmo",tema:"Visual dos gráficos",transicao:"Transição",movimentos:"Movimentos de câmera",video_pct:"Vídeo × imagem",efeitos:"Efeitos de filme",legenda:"Legenda",vhs:"VHS",resolucao:"Resolução",filmagem:"Filmagem",diretor:"Diretor de edição"};
const FX={dolly:"Aproximação lenta",punch:"Soco de zoom",shake:"Tremida",whip:"Chicote",glitch:"Glitch",foco:"Foco nas bordas"};
const chave=()=>"dg-studio:"+V.slug;
const estado=()=>JSON.stringify({cortes:V.cortes,graf:V.graf});
function salva(){try{localStorage.setItem(chave(),estado())}catch(e){}}
function marco(){H.push(estado());if(H.length>80)H.shift();R=[];botoes()}
function poe(t){const o=JSON.parse(t);V.cortes=o.cortes;V.graf=o.graf}
function volta(de,para){if(!de.length)return;para.push(estado());poe(de.pop());sel=null;salva();desenha();inspetor();botoes()}
function botoes(){const u=q("#ed-undo");if(!u)return;u.disabled=!H.length;q("#ed-redo").disabled=!R.length;q("#ed-cortar").disabled=false;q("#ed-apagar").disabled=!(sel&&(sel.t==="corte"||sel.t==="graf"))}

async function abre(slug){
  const p=q("#ed-pop");if(p)p.remove();
  casca();q("#ed-corpo").innerHTML='<div class="ed-vazio">Abrindo o projeto…</div>';
  const r=await API("/api/dossie/item?slug="+encodeURIComponent(slug));if(r.erro){V=null;casca();q("#ed-corpo").innerHTML=`<div class="ed-vazio">${esc(r.erro)}</div>`;return}
  V=r;atual=-1;H=[];R=[];sel=null;mudo={};trava={};casca();
  V.cortes=[];V.graf=[];V.cenas.forEach((c,i)=>{const tot=c.cortes.reduce((n,x)=>n+x.dur,0)||1;let a=c.s;
    (c.cortes.length?c.cortes:[{tipo:"quadro",nome:"Cena",det:"",dur:1}]).forEach(x=>{const f=a+(c.e-c.s)*x.dur/tot;V.cortes.push({...x,s:a,e:f,o:(a+f)/2,cena:i,aj:{}});a=f});
    if(c.grafico)V.graf.push({nome:c.grafico,s:c.s,e:c.e,cena:i,textos:c.textos.map(t=>[...t]),novo:false})});
  try{const g=localStorage.getItem(chave());if(g)poe(g)}catch(e){}
  q("#ed-corpo").innerHTML=`<div class="ed-meio">
   <div class="ed-cx ed-lado"><div class="ed-abas">${ABAS.map(([v,t,d])=>`<button data-a="aba" data-v="${v}" class="${aba===v?"on":""}">${svg(d,17)}${t}</button>`).join("")}</div><div id="ed-painel" style="display:flex;flex-direction:column;flex:1;min-height:0"></div></div>
   <div class="ed-cx"><div class="ed-tela">${V.video?`<video id="ed-video" preload="metadata" src="/dossie/arq/${slug}/video"></video>`:'<div class="ed-vazio">O MP4 deste vídeo não está mais no Mac.</div>'}<div class="ed-sobre" id="ed-sobre"></div><div class="ed-leg" id="ed-leg"></div></div>
     <div class="ed-ctl"><button data-a="ini" title="Começo">${ico("ini")}</button><button data-a="ant" title="Cena anterior (←)">${ico("ant")}</button><button data-a="play" id="ed-pl" title="Tocar (espaço)">${ico("play")}</button><button data-a="prox" title="Próxima cena (→)">${ico("prox")}</button><button data-a="fim" title="Fim">${ico("fim")}</button>
     <span class="ed-tc" id="ed-tc"></span><span style="flex:1"></span><span class="ed-selo" title="Os ajustes mudam só o que você vê aqui. O vídeo pronto continua igual.">Prévia · não altera o MP4</span><select class="ed-sel" id="ed-vel" title="Velocidade">${[0.5,1,1.5,2].map(v=>`<option value="${v}" ${v===1?"selected":""}>${v}×</option>`).join("")}</select>${ico("som",16)}<input type="range" id="ed-vol" min="0" max="1" step="0.05" value="${vol}" title="Volume"><button data-a="cheia" title="Tela cheia">${ico("cheia")}</button></div></div>
   <div class="ed-cx ed-lado"><div class="ed-tit">Propriedades</div><div class="ed-rol" id="ed-prop"></div></div></div>
  <div class="ed-cx ed-baixo"><div class="ed-bar">
     <button id="ed-undo" data-a="undo" title="Desfazer (⌘Z)">${svg('<path d="M9 14L4 9l5-5M4 9h10a6 6 0 0 1 0 12h-3"/>',16)}</button><button id="ed-redo" data-a="redo" title="Refazer (⇧⌘Z)">${svg('<path d="M15 14l5-5-5-5M20 9H10a6 6 0 0 0 0 12h3"/>',16)}</button><span class="ed-sep"></span>
     <button data-a="play" title="Tocar">${ico("play",16)}</button><span class="ed-tc" id="ed-tc2"></span><span class="ed-sep"></span>
     <button id="ed-cortar" data-a="cortar" title="Dividir o take na agulha (S)">${svg('<circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><path d="M20 4L8 16M8 8l12 12"/>',16)}</button><button id="ed-apagar" data-a="apagar" title="Apagar o item selecionado (Delete)">${svg('<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>',16)}</button><button data-a="original" class="ed-bt" title="Voltar tudo como o vídeo saiu">Original</button>
     <span style="color:var(--tx3)">${V.resumo.cenas} cenas · ${V.resumo.cortes} cortes · ${V.resumo.graficos} gráficos</span><span class="esp"></span><span>−</span><input type="range" id="ed-zoom" min="1" max="60" step="0.5" value="${px}" title="Zoom"><span>+</span><button data-a="tudo" title="Ver o vídeo inteiro" class="ed-bt">Ver tudo</button></div>
   <div class="ed-tl"><div class="ed-nomes" id="ed-nomes"></div><div class="ed-rola" id="ed-rola"><div class="ed-faixas" id="ed-faixas"></div></div></div></div>`;
  const v=video();if(v){v.volume=vol;v.onplay=v.onpause=()=>{q("#ed-pl").innerHTML=ico(v.paused?"play":"pause");const loop=()=>{if(!v.paused&&v===video()){marca(v.currentTime,true);requestAnimationFrame(loop)}};loop()};v.onseeked=v.ontimeupdate=()=>marca(v.currentTime,true);v.onclick=()=>toca();
    q("#ed-vol").oninput=e=>{vol=v.volume=+e.target.value};q("#ed-vel").onchange=e=>v.playbackRate=+e.target.value}
  q("#ed-zoom").oninput=e=>{px=+e.target.value;desenha()};
  painel();desenha();inspetor();botoes();
}
const item_=(s,cod,txt,extra="")=>`<div class="ed-item" data-a="ir" data-v="${s}" ${extra}><code>${cod}</code><span>${txt}</span></div>`;
function painel(){
  const P=q("#ed-painel");if(!P)return;let h="",tit="";
  if(aba==="midia"){
    const vistos=new Set(),l=[];V.cortes.forEach((x,k)=>{const id=x.tipo+"|"+x.det+"|"+(x.id?Math.round(x.de):"");const mov=x.tipo==="youtube"||x.tipo==="banco"||x.tipo==="quadro";if(vistos.has(id)||(filtro==="video"&&!mov)||(filtro==="imagem"&&mov))return;vistos.add(id);l.push([x,k])});
    P.innerHTML=`<div class="ed-abas">${[["todos","Todos"],["video","Vídeo"],["imagem","Imagem"]].map(([v,t])=>`<button data-a="filtro" data-v="${v}" class="${filtro===v?"on":""}">${t}</button>`).join("")}</div><div class="ed-tit">Mídias do projeto · ${l.length}</div><div class="ed-rol"><div class="ed-bin">${l.map(([x,k],n)=>`<div class="ed-m" data-a="corte" data-v="${k}" title="${esc(x.nome+" — "+x.det)}"><div>${V.video?`<img loading="lazy" src="${thumb(V.slug,x.o)}" alt="">`:""}</div><span>${n+1}. ${esc(x.det||x.nome)}</span></div>`).join("")}</div></div>`;return;
  }
  if(aba==="audio"){const todos=V.cenas.flatMap(c=>c.sfx.map(([n,t])=>[c.s+Math.max(0,t),n]));tit="Áudio";
    h=`<div class="ed-sec"><h4>Narração</h4><div class="ed-par"><span>Voz</span><b>${esc(V.voz||"—")}</b></div><div class="ed-par"><span>Duração</span><b>${tc(V.dur)}</b></div><div class="ed-par"><span>Música</span><b>${esc(V.musica||"Sem música")}</b></div></div><div class="ed-tit" style="padding-left:0">Efeitos sonoros · ${todos.length}</div>`+todos.map(([s,n])=>item_(s,tc(s),esc(n))).join("")}
  if(aba==="direcao"){tit="Direção do vídeo";const m=V.cenas.map((c,i)=>[c,i]).filter(([c])=>c.fx);
    h=`<div class="ed-sec"><h4>Estilo · ${esc(V.estilo||"—")}</h4>${Object.entries(V.direcao).map(([k,v])=>`<div class="ed-par"><span>${ROT[k]||k}</span><b>${esc(k==="video_pct"?v+"% vídeo":v===true?"sim":v===false?"não":String(v))}</b></div>`).join("")}</div><div class="ed-tit" style="padding-left:0">Movimentos de câmera · ${m.length}</div>`+m.map(([c])=>item_(c.s,tc(c.s),esc(FX[c.fx]||c.fx))).join("")}
  if(aba==="graficos"){tit="Gráficos na tela · "+V.graf.length;h=V.graf.map((g,k)=>item_(g.s,tc(g.s),`<b>${esc(g.nome)}</b><br>${esc((g.textos[0]||["",""])[1])}`,`data-g="${k}"`)).join("")}
  if(aba==="texto"){tit="Textos na tela";h=V.graf.flatMap((g,k)=>g.textos.map(([,t])=>item_(g.s,tc(g.s),esc(t),`data-g="${k}"`))).join("")}
  if(aba==="legendas"){tit="Legendas";const L=linhas();
    h=`<div class="ed-sec"><h4>Estilo da legenda</h4><label class="ed-par"><span>Mostrar no player</span><input type="checkbox" id="ed-lver" ${leg.ver?"checked":""}></label><div class="ed-lin"><span>Tamanho</span><input type="range" id="ed-ltam" min="12" max="44" value="${leg.tam}"><b>${leg.tam}</b></div><div class="ed-lin"><span>Cor</span><input type="color" id="ed-lcor" value="${leg.cor}"></div></div>`+L.map(([s,,t])=>item_(s,tc(s),esc(t))).join("")}
  if(aba==="destaques"){const d=V.cenas.flatMap(c=>[...(c.titulo.length?[[c.s,"título",c.titulo.join(" · ")]]:[]),...c.destaques.map(m=>[c.s,m.tipo,m.texto||m.diz])]);tit="Destaques · "+d.length;
    h=d.map(([s,t,x])=>item_(s,tc(s),`<b>${esc(t)}</b><br>${esc(x)}`)).join("")}
  P.innerHTML=`<div class="ed-tit">${tit}</div><div class="ed-rol">${h||'<div class="ed-vazio">Este vídeo não tem.</div>'}</div>`;
  if(aba==="legendas"){const up=()=>{leg.ver=q("#ed-lver").checked;leg.tam=+q("#ed-ltam").value;leg.cor=q("#ed-lcor").value;q("#ed-ltam").nextElementSibling.textContent=leg.tam;aplica(agora())};["#ed-lver","#ed-ltam","#ed-lcor"].forEach(i=>q(i).oninput=up)}
}
function linhas(){if(V.linhas)return V.linhas;const L=[];let a=[];V.palavras.forEach(p=>{a.push(p);if(a.length>=7||/[.!?…]$/.test(p[0])){L.push([a[0][1],a[a.length-1][2],a.map(x=>x[0]).join(" ")]);a=[]}});if(a.length)L.push([a[0][1],a[a.length-1][2],a.map(x=>x[0]).join(" ")]);return V.linhas=L}

/* ---------- propriedades do que está selecionado ---------- */
function inspetor(){
  const P=q("#ed-prop");if(!P)return;const i=Math.max(0,atual),c=V.cenas[i];
  const cor={youtube:"#9b3440",foto:"#2f7a62",ia:"#6a49ad",banco:"#3170a8",quadro:"#7d6a2f"};
  if(sel&&sel.t==="corte"&&V.cortes[sel.k]){const x=V.cortes[sel.k];
    P.innerHTML=`<div class="ed-take"><i style="background:${cor[x.tipo]}"></i><div><b>${esc(x.nome)}</b><br>${x.id?`<a target="_blank" rel="noopener" href="https://youtu.be/${esc(x.id)}">${esc(x.det)}</a>`:esc(x.det)}</div></div><div class="ed-tc" style="margin:0 0 8px">${tc(x.s)} – ${tc(x.e)} <i>· ${(x.e-x.s).toFixed(1)} s</i></div>`+
    AJ.map(([t,l])=>`<div class="ed-sec"><h4>${t}</h4>${l.map(([k,n,a,b,u])=>{const v=x.aj[k]??NEUTRO[k];return `<div class="ed-lin"><span>${n}</span><input type="range" data-aj="${k}" data-u="${u}" min="${a}" max="${b}" value="${v}"><b>${v}${u}</b></div>`}).join("")}</div>`).join("")+`<button class="ed-bt" data-a="neutro">Restaurar este take</button>`;
    P.querySelectorAll("[data-aj]").forEach(r=>{r.onpointerdown=()=>marco();r.oninput=()=>{x.aj[r.dataset.aj]=+r.value;r.nextElementSibling.textContent=r.value+r.dataset.u;aplica(agora())};r.onchange=()=>salva()});return}
  if(sel&&sel.t==="graf"&&V.graf[sel.k]){const g=V.graf[sel.k];
    P.innerHTML=`<b style="font-size:14px">${esc(g.nome)}</b><div class="ed-tc" style="margin:2px 0 8px">${tc(g.s)} – ${tc(g.e)}</div><div class="ed-sec"><h4>Texto</h4>${g.textos.map(([k,t],n)=>`<div class="ed-k" style="margin-top:0">${esc(k)}</div><input type="text" data-tx="${n}" value="${esc(t)}">`).join("")||"Sem texto."}</div><div class="ed-sec"><h4>Tempo</h4><div class="ed-par"><span>Duração</span><b>${(g.e-g.s).toFixed(1)} s</b></div></div>`;
    P.querySelectorAll("[data-tx]").forEach(r=>{r.onfocus=()=>marco();r.oninput=()=>{g.textos[+r.dataset.tx][1]=r.value;g.novo=true;aplica(agora())};r.onchange=()=>{salva();desenha();painel()}});return}
  P.innerHTML=`<b style="font-size:14px">Cena ${i+1} de ${V.cenas.length}</b><div class="ed-tc" style="margin:2px 0">${tc(c.s)} – ${tc(c.e)}</div>
   <div class="ed-k">Narração</div><div style="line-height:1.5">${esc(c.fala)}</div>${c.grafico?`<div class="ed-k">Gráfico</div>${esc(c.grafico)}`:""}${c.fx?`<div class="ed-k">Movimento de câmera</div>${esc(FX[c.fx]||c.fx)}`:""}
   <div class="ed-k">Takes e imagens (${c.cortes.length})</div>${c.cortes.map(x=>`<div class="ed-take"><i style="background:${cor[x.tipo]}"></i><div><b>${esc(x.nome)}</b>${x.id?` · de ${tc(x.de)}`:""}<br>${x.id?`<a target="_blank" rel="noopener" href="https://youtu.be/${esc(x.id)}">${esc(x.det)}</a>`:esc(x.det)}</div></div>`).join("")||"—"}<p style="color:var(--tx3)">Clique num take ou gráfico da linha do tempo para ajustar.</p>`;
}

/* ---------- linha do tempo ---------- */
const FAIXAS=[["T2","Gráficos",34],["T1","Narração",48],["V1","Vídeo",78],["S1","Sons",24],["A1","Áudio",56]];
function desenha(){
  const W=V.dur*px,bl=(s,e,cls,html,extra="")=>`<div class="ed-c ${cls}" style="left:${s*px}px;width:${Math.max(2,(e-s)*px-1)}px" ${extra}>${html}</div>`;
  const passo=[1,2,5,10,30,60,120,300].find(p=>p*px>=70)||600;let reg="";for(let s=0;s<V.dur;s+=passo)reg+=`<span style="left:${s*px}px">${tc(s)}</span>`;
  const F={T2:"",T1:"",V1:"",S1:"",A1:""},alca='<u class="e"></u><u class="d"></u>',marc=(t,k)=>sel&&sel.t===t&&sel.k===k?" sel":"";
  V.cortes.forEach((x,k)=>{const w=(x.e-x.s)*px;F.V1+=bl(x.s,x.e,"mov c-"+x.tipo+marc("corte",k),(V.video&&w>14?`<img loading="lazy" draggable="false" src="${thumb(V.slug,x.o)}" alt="">`:"")+(w>60?`<b>${esc(x.nome)}</b>`:"")+alca,`data-t="corte" data-k="${k}" data-i="${x.cena}" title="${esc(x.nome+" — "+x.det)}"`)});
  V.graf.forEach((g,k)=>F.T2+=bl(g.s,g.e,"mov c-g"+marc("graf",k),esc((g.textos[0]||["",g.nome])[1])+alca,`data-t="graf" data-k="${k}" data-i="${g.cena}" title="${esc(g.nome)}"`));
  V.cenas.forEach((c,i)=>{F.T1+=bl(c.s,c.e,"c-n",(c.e-c.s)*px>24?esc(c.fala):"",`data-t="cena" data-i="${i}" title="${esc(c.fala)}"`);c.sfx.forEach(([n,t])=>{const s=c.s+Math.max(0,t);F.S1+=bl(s,s+Math.max(.5,3/px),"c-s","",`data-t="som" data-i="${i}" title="${esc(n)}"`)})});
  if(V.video)F.A1=`<img class="ed-onda" alt="" draggable="false" src="/dossie/arq/${V.slug}/onda.png" style="width:${W}px">`;
  const olho=(k,a,on,d,t)=>`<button data-a="${a}" data-v="${k}" title="${t}" style="opacity:${on?1:.35}">${svg(d,13)}</button>`;
  q("#ed-nomes").innerHTML='<div style="height:24px"></div>'+FAIXAS.map(([k,n,h])=>`<div style="height:${h}px">${k}<small>${n}</small>${olho(k,"trava",trava[k],'<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',"Travar a faixa")}${k==="A1"?olho(k,"mudo",!mudo[k],IC.som,"Silenciar"):olho(k,"olho",!escondidas[k],IC.olho,"Mostrar / esconder")}</div>`).join("");
  q("#ed-faixas").style.width=W+"px";
  q("#ed-faixas").innerHTML=`<div class="ed-reg" id="ed-reg">${reg}</div>`+FAIXAS.map(([k,,h])=>`<div class="ed-f" data-f="${k}" style="height:${h}px">${escondidas[k]?"":F[k]}</div>`).join("")+'<div class="ed-play" id="ed-play"></div>';
  q("#ed-faixas").onpointerdown=aperta;
  const i=atual;atual=-1;marca(video()?video().currentTime:i>=0?V.cenas[i].s:0);botoes();
}
function aperta(e){
  const fx=q("#ed-faixas"),em=ev=>Math.max(0,Math.min(V.dur-.1,(ev.clientX-fx.getBoundingClientRect().left)/px));
  const el=e.target.closest(".ed-c"),solta=()=>{fx.onpointermove=fx.onpointerup=null};
  if(!el){sel=null;ir(em(e));desenha();inspetor();fx.setPointerCapture(e.pointerId);fx.onpointermove=m=>ir(em(m));fx.onpointerup=solta;return}
  const t=el.dataset.t,k=+el.dataset.k,faixa=el.parentElement.dataset.f;
  if(t!=="corte"&&t!=="graf"){sel=null;ir(em(e));desenha();inspetor();return}
  const o=(t==="corte"?V.cortes:V.graf)[k],lado=e.target.tagName==="U"?e.target.className:"",x0=e.clientX,s0=o.s,e0=o.e,antes=estado();let mexeu=false;
  sel={t,k};qa("#ed .ed-c.sel").forEach(x=>x.classList.remove("sel"));el.classList.add("sel");
  const clicado=em(e);inspetor();botoes();
  fx.setPointerCapture(e.pointerId);
  fx.onpointermove=m=>{const d=(m.clientX-x0)/px;if(trava[faixa]||(!mexeu&&Math.abs(m.clientX-x0)<4))return;mexeu=true;
    if(lado==="e")o.s=Math.max(0,Math.min(e0-.3,s0+d));else if(lado==="d")o.e=Math.max(s0+.3,Math.min(V.dur,e0+d));else{o.s=Math.max(0,Math.min(V.dur-(e0-s0),s0+d));o.e=o.s+(e0-s0)}
    el.style.left=o.s*px+"px";el.style.width=Math.max(2,(o.e-o.s)*px-1)+"px"};
  fx.onpointerup=()=>{solta();if(mexeu){H.push(antes);R=[];salva();desenha();inspetor()}else{ir(clicado);desenha();inspetor()}};
}
function cortar(){
  const s=agora(),k=V.cortes.findIndex(x=>s>x.s+.2&&s<x.e-.2);if(k<0||trava.V1){toast(trava.V1?"A faixa V1 está travada":"Ponha a agulha no meio de um take");return}
  marco();const x=V.cortes[k];V.cortes.splice(k,1,{...x,e:s,aj:{...x.aj}},{...x,s,aj:{...x.aj}});sel={t:"corte",k:k+1};salva();desenha();inspetor();
}
function apagar(){
  if(!sel)return;const l=sel.t==="corte"?V.cortes:V.graf;if(trava[sel.t==="corte"?"V1":"T2"]){toast("A faixa está travada");return}
  marco();l.splice(sel.k,1);sel=null;salva();desenha();inspetor();painel();
}
/* o que a prévia mostra neste segundo */
function aplica(s){
  const v=video();if(!v)return;
  const x=V.cortes.find(c=>s>=c.s&&s<c.e),a={...NEUTRO,...(x?x.aj:{})};
  v.style.transform=`translate(${a.x}%,${a.y}%) scale(${a.escala/100}) rotate(${a.giro}deg)`;
  v.style.filter=`brightness(${a.brilho}%) contrast(${a.contraste}%) saturate(${a.satur}%)`;
  v.style.opacity=escondidas.V1?0:x?a.opac/100:0;v.muted=!!mudo.A1;
  const g=!escondidas.T2&&V.graf.find(c=>c.novo&&s>=c.s&&s<c.e);
  q("#ed-sobre").innerHTML=g?`<span>${g.textos.map(t=>esc(t[1])).filter(Boolean).join("<br>")}</span>`:"";
  const l=leg.ver&&linhas().find(c=>s>=c[0]&&s<c[1]+.15),L=q("#ed-leg");L.textContent=l?l[2]:"";L.style.fontSize=leg.tam+"px";L.style.color=leg.cor;
}
const agora=()=>video()?video().currentTime:atual>=0?V.cenas[atual].s:0;
function ir(s){const v=video();s=Math.max(0,Math.min(V.dur-.1,s));if(v)v.currentTime=s;marca(s,true)}
function toca(){const v=video();if(v)v.paused?v.play():v.pause()}
function cena(d){const s=agora();let i=V.cenas.findIndex(c=>s>=c.s-.05&&s<c.e-.05);if(i<0)i=0;sel=null;ir(V.cenas[Math.max(0,Math.min(V.cenas.length-1,i+d))].s+.02);inspetor()}
function marca(s,segue){
  const p=q("#ed-play");if(!p)return;p.style.left=s*px+"px";const h=`${tc(s)} <i>/ ${tc(V.dur)}</i>`;q("#ed-tc").innerHTML=h;q("#ed-tc2").innerHTML=h;aplica(s);
  const r=q("#ed-rola");if(segue&&(s*px<r.scrollLeft||s*px>r.scrollLeft+r.clientWidth-30))r.scrollLeft=s*px-60;
  let i=V.cenas.findIndex(c=>s>=c.s&&s<c.e);if(i<0)i=0;if(i===atual)return;atual=i;
  qa("#ed .ed-c.on").forEach(x=>x.classList.remove("on"));qa(`#ed .ed-c[data-i="${i}"]`).forEach(x=>x.classList.add("on"));
  if(!sel)inspetor();
}
ed.addEventListener("click",e=>{
  const x=e.target.closest("[data-a]");if(!x){if(e.target.id==="ed-pop")e.target.remove();return}
  const a=x.dataset.a,v=x.dataset.v;
  if(a==="sair"){if(video())video().pause();ed.hidden=true}
  else if(a==="abrir"){if(video())video().pause();popup()}
  else if(a==="fecha")q("#ed-pop").remove();
  else if(a==="pasta"){pasta=v;grade()}
  else if(a==="projeto")abre(v);
  else if(a==="aba"){aba=v;qa("#ed .ed-abas [data-a=aba]").forEach(b=>b.classList.toggle("on",b.dataset.v===v));painel()}
  else if(a==="filtro"){filtro=v;painel()}
  else if(a==="corte"){sel={t:"corte",k:+v};ir(V.cortes[+v].s+.02);desenha();inspetor()}
  else if(a==="ir"){sel=x.dataset.g!=null?{t:"graf",k:+x.dataset.g}:null;ir(+v+.02);desenha();inspetor()}
  else if(a==="neutro"){marco();V.cortes[sel.k].aj={};salva();aplica(agora());inspetor()}
  else if(a==="undo")volta(H,R);else if(a==="redo")volta(R,H);else if(a==="cortar")cortar();else if(a==="apagar")apagar();
  else if(a==="original"){try{localStorage.removeItem(chave())}catch(err){}abre(V.slug)}
  else if(a==="play")toca();
  else if(a==="ini")ir(0);else if(a==="fim")ir(V.dur-1);else if(a==="ant")cena(-1);else if(a==="prox")cena(1);
  else if(a==="cheia"){const t=video();if(t&&t.requestFullscreen)t.requestFullscreen()}
  else if(a==="tudo"){px=Math.max(.3,(q("#ed-rola").clientWidth-4)/V.dur);q("#ed-zoom").value=px;desenha()}
  else if(a==="olho"){escondidas[v]=!escondidas[v];desenha()}
  else if(a==="trava"){trava[v]=!trava[v];desenha()}
  else if(a==="mudo"){mudo[v]=!mudo[v];desenha()}
  x.blur&&x.blur();
});
document.addEventListener("keydown",e=>{
  if(ed.hidden)return;
  if(e.key==="Escape"){const p=q("#ed-pop");if(p)p.remove();return}
  if(!V||q("#ed-pop")||/INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName))return;
  const k=e.key.toLowerCase();
  if((e.metaKey||e.ctrlKey)&&k==="z"){e.preventDefault();e.shiftKey?volta(R,H):volta(H,R)}
  else if(e.code==="Space"){e.preventDefault();toca()}else if(k==="arrowleft"){e.preventDefault();cena(-1)}else if(k==="arrowright"){e.preventDefault();cena(1)}
  else if(k==="s"&&!e.metaKey)cortar();else if(k==="delete"||k==="backspace"){e.preventDefault();apagar()}
});
})();
