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
function exportEditor(base, jobId){
 const panel=document.createElement("details");panel.className="export-editor";
 panel.append(text("summary","Exportar WebP"));
 const controls=document.createElement("div");controls.className="export-controls";
 function number(label,initial,min,max){
  const wrapper=text("label",label),input=document.createElement("input");
  Object.assign(input,{type:"number",value:initial,min,max,step:1,required:true});
  wrapper.append(input);controls.append(wrapper);return input;
 }
 const width=number("Ancho",480,32,2048),height=number("Alto",256,32,2048);
 const margin=number("Margen",8,0,128),tolerance=number("Fondo plano · tolerancia",0,0,80);
 const flipLabel=text("label","Voltear horizontalmente"),flip=document.createElement("input");flip.type="checkbox";
 flipLabel.className="export-check";flipLabel.prepend(flip);controls.append(flipLabel);
 const hint=text("small","0 conserva el fondo; valores mayores eliminan el color de la esquina conectado al borde. Revisa el resultado.");
 const button=text("button","Previsualizar");button.type="button";button.className="secondary";
 const preview=document.createElement("img");preview.hidden=true;preview.alt="Previsualización de exportación";preview.className="export-preview";
 const status=text("p","");status.setAttribute("role","status");
 const link=download("Descargar WebP","#",jobId+".webp");link.hidden=true;
 const invalidate=()=>{preview.hidden=true;link.hidden=true;preview.removeAttribute("src");status.textContent="";};
 controls.addEventListener("input",invalidate);
 button.onclick=()=>{
  if(![width,height,margin,tolerance].every(i=>i.reportValidity()))return;
  invalidate();
  const url=base+"/export?"+new URLSearchParams({width:width.value,height:height.value,margin:margin.value,tolerance:tolerance.value,flip:String(flip.checked)});
  preview.onload=()=>{if(preview.getAttribute("src")!==url)return;preview.hidden=false;link.href=url;link.hidden=false;status.textContent="Revisa los bordes antes de guardar.";};
  preview.onerror=()=>{if(preview.getAttribute("src")!==url)return;status.textContent="No se pudo exportar. Revisa los parámetros o la conexión al motor.";};
  status.textContent="Preparando…";preview.src=url;
 };
 panel.append(controls,hint,button,status,preview,link);return panel;
}
const phaseLabels={queued:"En cola",running:"Generando",done:"Lista",failed:"Error",unknown:"Sin confirmar",submitting:"Enviando"};
function activityPanel(job,wasOpen){
 const panel=document.createElement("details");panel.className="activity-panel";
 panel.open=wasOpen??["running","failed","unknown"].includes(job.state);
 panel.append(text("summary","Actividad y logs"));
 const log=text("pre","");
 const time=value=>new Date(value).toLocaleTimeString("es-ES",{hour12:false});
 const lines=[time(job.created)+"  Sprite Forge: trabajo registrado",
  "Estado observado: "+(phaseLabels[job.state]||job.state)];
 if(job.prompt_id)lines.push("Prompt ID: "+job.prompt_id);
 const names={execution_start:"Inicio de ejecución",execution_cached:"Nodos en caché",execution_success:"Ejecución completada",execution_error:"Error de ejecución",execution_interrupted:"Ejecución interrumpida"};
 for(const event of job.activity||[]){
  let line=(event.timestamp_ms?time(event.timestamp_ms)+"  ":"")+(names[event.kind]||event.kind);
  if(event.cached_nodes!==undefined)line+=": "+event.cached_nodes;
  if(event.node_type||event.node_id)line+=" · nodo "+(event.node_type||event.node_id);
  if(event.exception_type)line+=" · "+event.exception_type;
  if(event.exception_message)line+="\n"+event.exception_message;
  lines.push(line);
 }
 if(job.execution_seconds!==null&&job.execution_seconds!==undefined)lines.push("Duración del motor: "+job.execution_seconds.toFixed(2)+" s");
 if(job.error)lines.push("Sprite Forge: "+job.error);
 log.textContent=lines.join("\n");
 panel.append(log,text("small","Eventos de ComfyUI e histórico local. No es el journal completo del MSI."));
 return panel;
}
function livePanel(job){
 const panel=document.createElement("div");panel.className="live-panel";
 const event=job.live;
 const names={"4":"Cargando modelo","5":"Preparando lienzo","6":"Codificando prompt","7":"Codificando prompt negativo","3":"Sampler","8":"Decodificando imagen","9":"Guardando imagen"};
 let label=job.state==="queued"?"En espera de GPU":"Generando · esperando telemetría";
 if(event?.phase==="starting")label="Iniciando ejecución";
 if(event?.phase==="node"||event?.phase==="progress")label=names[event.node]||"Nodo "+event.node;
 if(event?.phase==="finishing")label="Esperando resultado";
 if(event?.phase==="progress"){
  label+=" · "+event.value+" / "+event.max;
  const bar=document.createElement("progress");bar.max=event.max;bar.value=event.value;bar.setAttribute("aria-label",label);
  panel.append(text("small",label),bar);
 }else panel.append(text("small",label));
 return panel;
}
function render(jobs){
 const existing=new Map([...$("gallery").children].map(el=>[el.dataset.id,el]));
 const nodes=jobs.map(job=>{
  const signature=JSON.stringify(job),old=existing.get(job.id);
  if(old&&old.dataset.signature===signature)return old;
  const card=document.createElement("article");card.className="job";card.dataset.id=job.id;card.dataset.signature=signature;
  const p=job.params,base="/api/jobs/"+encodeURIComponent(job.id);
  card.append(text("strong",phaseLabels[job.state]||job.state));
  if(["queued","running"].includes(job.state))card.append(livePanel(job));
  card.append(activityPanel(job,old?.querySelector(".activity-panel")?.open));
  if(job.has_image){const img=document.createElement("img");img.src=base+"/image";img.loading="lazy";img.alt="Imagen generada";card.append(img,download("Descargar imagen",img.src,job.id+".png"),exportEditor(base,job.id));}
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
  const active=jobs.filter(j=>["queued","running"].includes(j.state)).slice(-8);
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
engine();refresh();
setInterval(()=>{if(document.visibilityState==="visible")refresh();},2000);
setInterval(engine,30000);
document.addEventListener("visibilitychange",()=>{if(document.visibilityState==="visible")refresh();});
