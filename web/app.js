"use strict";
const $=id=>document.getElementById(id);
const form=$("generation"), generate=$("generate");
let online=false,busy=false,refreshing=false;
async function api(path,options){
 const r=await fetch(path,options);
 if(!r.ok){const body=await r.json().catch(()=>({}));throw Error(typeof body.detail==="string"?body.detail:"HTTP "+r.status);}
 return r.json();
}
function text(tag,value){const e=document.createElement(tag);e.textContent=value;return e;}
function syncButton(){generate.disabled=!online||busy;}
async function engine(){
 try{
  const result=await api("/api/engine"),select=$("model"),previous=select.value;
  select.replaceChildren(...result.models.map(name=>{const e=text("option",name);e.value=name;return e;}));
  if(result.models.includes(previous))select.value=previous;
  online=result.online&&result.models.length>0;
  $("engine").textContent=online?"● Motor conectado":"Motor no disponible o sin checkpoints";
 }catch{$("engine").textContent="Motor no disponible";online=false;}
 syncButton();
}
function download(label,url,name){const a=text("a",label);a.href=url;a.download=name;return a;}
function render(jobs){
 const existing=new Map([...$("gallery").children].map(el=>[el.dataset.id,el]));
 const nodes=jobs.map(job=>{
  const signature=JSON.stringify(job),old=existing.get(job.id);
  if(old&&old.dataset.signature===signature)return old;
  const card=document.createElement("article");card.className="job";card.dataset.id=job.id;card.dataset.signature=signature;
  const p=job.params,base="/api/jobs/"+encodeURIComponent(job.id);
  card.append(text("strong",({queued:"En cola / generando",done:"Lista",failed:"Error",unknown:"Sin confirmar",submitting:"Enviando"})[job.state]||job.state));
  if(job.has_image){const img=document.createElement("img");img.src=base+"/image";img.loading="lazy";img.alt="Imagen generada";card.append(img,download("Descargar imagen",img.src,job.id+".png"));}
  card.append(text("p",p.prompt),text("small",p.width+" × "+p.height+" · seed "+p.seed),text("small",p.model));
  if(job.error)card.append(text("p",job.error));
  const reuse=text("button","Reutilizar ajustes");reuse.type="button";reuse.className="secondary";
  reuse.onclick=()=>{for(const [key,value] of Object.entries(p)){const field=form.elements.namedItem(key);if(field&&(key!=="model"||[...field.options].some(o=>o.value===value)))field.value=value??"";}form.scrollIntoView({block:"start"});};
  card.append(reuse,download("Workflow API JSON",base+"/workflow",job.id+".json"));
  return card;
 });
 $("gallery").replaceChildren(...nodes);
 $("gallery-status").textContent=jobs.length?jobs.length+" trabajos recientes":"Todavía no hay generaciones.";
}
async function refresh(){
 if(refreshing)return;refreshing=true;
 try{
  const jobs=await api("/api/jobs");
  // Poll a bounded number; upstream outages must not generate duplicate jobs.
  const active=jobs.filter(j=>j.state==="queued").slice(0,8);
  const updated=await Promise.allSettled(active.map(j=>api("/api/jobs/"+j.id)));
  const byId=new Map(updated.filter(x=>x.status==="fulfilled").map(x=>[x.value.id,x.value]));
  render(jobs.map(j=>byId.get(j.id)||j));
 }catch(e){$("gallery-status").textContent="Error al actualizar: "+e.message;}
 finally{refreshing=false;}
}
form.addEventListener("submit",async e=>{
 e.preventDefault();if(busy||!online)return;busy=true;syncButton();$("message").textContent="Enviando a ComfyUI…";
 const data=Object.fromEntries(new FormData(form));
 for(const k of ["width","height","count","steps","cfg"])data[k]=Number(data[k]);
 data.seed=data.seed===""?null:Number(data.seed);
 try{
  const result=await api("/api/jobs",{method:"POST",headers:{"Content-Type":"application/json","X-Forge-Request":"1"},body:JSON.stringify(data)});
  $("message").textContent=result.jobs.filter(j=>j.state==="queued").length+" / "+result.requested+" trabajos encolados.";
 }catch(e){$("message").textContent="Error: "+e.message;}
 finally{busy=false;syncButton();await refresh();}
});
$("refresh").onclick=()=>{engine();refresh();};
engine();refresh();setInterval(refresh,4000);setInterval(engine,30000);
