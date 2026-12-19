import {localDate,loadRecords,saveRecords,requestReading,chronologicalRecords} from './core.mjs';
const $=s=>document.querySelector(s);
const TEST_SESSION=new URLSearchParams(location.search).get('test')==='1';
const KEY='before-you-smooth-it-away-v1'+(TEST_SESSION?'-testing':'');
let records=loadRecords(window.localStorage,KEY),cfg,active=null,busy=false,holdFrame=0,holdStart=0;
const el=(tag,cls,text)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=text;return n;};
const uuid=()=>crypto.randomUUID?crypto.randomUUID():Date.now()+'-'+Math.random().toString(16).slice(2);
function persist(){
  const ok=saveRecords(window.localStorage,KEY,records);
  const note=ok?'':'Your trace could not be saved in this browser. Keep a copy before leaving this page.';
  $('#reading-save-note').textContent=note;$('#journal-message').textContent=note;updateCounts();return ok;
}
function updateCounts(){
  $('#record-count').textContent=String(records.filter(record=>!record.deletedAt).length).padStart(2,'0');

}
function show(page){
  document.querySelectorAll('.page').forEach(n=>n.hidden=n.id!==page);
  document.querySelectorAll('[data-page]').forEach(n=>n.classList.toggle('active',n.dataset.page===page));
  if(page==='journal')renderJournal();window.scrollTo(0,0);
}
document.querySelectorAll('[data-page]').forEach(n=>n.onclick=()=>show(n.dataset.page));
$('.brand').onclick=e=>{e.preventDefault();show('ritual');};
function choices(host,items,name){
  host.replaceChildren();
  items.forEach((item,i)=>{
    const label=el('label','choice'),input=el('input'),body=el('span','choice-content');input.type='radio';input.name=name;input.value=item.id;input.checked=i===0;input.required=true;
    body.append(el('span','choice-name',item.label));label.append(input,body);host.append(label);
  });
}
async function jsonGet(url){
  const response=await fetch(url,{cache:'no-store'}),text=await response.text();
  let value;try{value=JSON.parse(text);}catch{throw Error('Open this page through the local Python server to connect its voice.');}
  if(!response.ok)throw Error(value.error||'Could not load the project.');return value;
}
async function boot(){
  updateCounts();
  try{
    cfg=await jsonGet('/api/config');
    if(!Array.isArray(cfg.materials)||!cfg.materials.length)throw Error('The ritual configuration has no materials.');
    document.title=cfg.title;$('#project-title').replaceChildren(...titleLines(cfg.title));$('#project-opening').textContent=cfg.opening;$('#footer-title').textContent=cfg.title.toUpperCase();
    $('#input-label').textContent=cfg.input_label;$('#image-word').placeholder=cfg.input_placeholder;
    const steps=$('#ritual-steps');steps.replaceChildren();
    cfg.instructions.forEach((step,i)=>{const item=el('div','ritual-step');item.append(el('span','step-number',String(i+1).padStart(2,'0')),el('h3',null,step.title),el('p',null,step.text));steps.append(item);});
    choices($('#materials'),cfg.materials,'material');
    $('#trace-date').value=localDate();$('#trace-date').max=localDate();
  }catch(e){$('#error').textContent=e.message;}
}
function titleLines(title){
  if(title==='Before You Smooth It Away')return [document.createTextNode('Before you'),el('br'),document.createTextNode('smooth it'),el('br'),el('em',null,'away.')];
  return [document.createTextNode(title)];
}
function setBusy(value){busy=value;document.body.classList.toggle('busy',value);for(const selector of ['#hold-button','#receive-button','#another-button'])$(selector).disabled=value;}
async function receive(){
  if(busy)return;
  if(!cfg){$('#error').textContent='The ritual has not connected yet. Refresh this page through the running local server.';return;}
  if(!$('#reading-form').reportValidity())return;
  const letter=$('#image-word').value.trim().toUpperCase();
  if(!/^[A-Z]$/.test(letter)){$('#error').textContent='Enter one English letter, A–Z.';return;}
  const material=document.querySelector('input[name=material]:checked')?.value,date=$('#trace-date').value,file=$('#trace-photo').files[0];
  setBusy(true);$('#error').textContent='Staying with your trace…';
  try{
    const photo=await photoForJournal(file);
    const data=await requestReading(fetch,{letter,material},records,()=>{$('#error').textContent='This sentence has appeared before. Listening for another…';});
    const record={...data,id:uuid(),date,createdAt:new Date().toISOString(),photo,letter,role:TEST_SESSION?'test':'self',participant:'',reflection:'',belief:'',reply:'',laterEvent:'',laterBelief:''};
    records.unshift(record);active=record;persist();displayReading(record);$('#error').textContent='';
  }catch(e){$('#error').textContent=e.message;}finally{setBusy(false);}
}
$('#reading-form').onsubmit=e=>{e.preventDefault();receive();};
function cancelHold(){cancelAnimationFrame(holdFrame);holdStart=0;$('#hold-button').style.setProperty('--progress',0);}
function holdTick(now){if(!holdStart)holdStart=now;const progress=Math.min((now-holdStart)/3000,1);$('#hold-button').style.setProperty('--progress',progress);if(progress>=1){cancelHold();receive();}else holdFrame=requestAnimationFrame(holdTick);}
$('#hold-button').onpointerdown=e=>{if(busy||e.button!==0)return;cancelHold();$('#hold-button').setPointerCapture(e.pointerId);holdFrame=requestAnimationFrame(holdTick);};
for(const event of ['pointerup','pointercancel','lostpointercapture'])$('#hold-button').addEventListener(event,cancelHold);
$('#hold-button').onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();receive();}};
document.addEventListener('visibilitychange',()=>{if(document.hidden)cancelHold();});
$('#another-button').onclick=()=>{show('ritual');$('#make-reading').scrollIntoView({behavior:'smooth'});};
function displayReading(record){
  $('#reading-context').textContent=record.material+' / '+(record.letter||record.word);
  $('#reading-date').textContent=record.date;
  $('#reading-sentence').textContent=record.sentence;$('#excerpt-note').hidden=!record.excerpt;
  $('#excerpt-note').textContent='An excerpt of the original continuation; the model did not reach a sentence ending.';
  $('.source-detail').open=false;const host=$('#source-info');host.replaceChildren();const quote=el('blockquote',null,record.source.excerpt),cite=el('cite'),link=el('a',null,record.source.title+' — '+record.source.author);
  link.href=record.source.url;link.target='_blank';link.rel='noopener';cite.append(link);host.append(quote,cite);
  show('reading');
}
function renderJournal(){
  updateCounts();const host=$('#journal-entries');host.replaceChildren();
  updateUndo();
  const visibleRecords=records.filter(record=>!record.deletedAt);
  if(!visibleRecords.length){host.append(el('p','empty-state','Our diary begins with one trace.'));return;}
  chronologicalRecords(visibleRecords).forEach(record=>{
    const entry=el('article','journal-entry');entry.id='entry-'+record.id;
    const meta=el('div','entry-meta'),body=el('div','entry-body');
    meta.append(el('p','eyebrow',record.date),el('p',null,record.material||'Trace'));
    if(record.photo){const img=el('img','entry-photo');img.src=record.photo;img.alt='A trace left in '+(record.material||'the material').toLowerCase();body.append(img);}
    if(record.letter||record.word)body.append(el('p','diary-letter',(record.letter?'The letter I found: ':'What I found: ')+(record.letter||record.word)));
    body.append(el('p','eyebrow diary-reply','A possible reply'),el('h3','entry-quote',record.sentence));
    const actions=el('div','entry-actions'),remove=el('button','delete-trace');
    remove.type='button';remove.title='Delete trace';remove.setAttribute('aria-label','Delete trace from '+record.date);
    const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('width','18');svg.setAttribute('height','18');svg.setAttribute('fill','none');svg.setAttribute('stroke','currentColor');svg.setAttribute('stroke-width','1.4');svg.setAttribute('stroke-linecap','round');svg.setAttribute('stroke-linejoin','round');svg.setAttribute('aria-hidden','true');
    const path=document.createElementNS('http://www.w3.org/2000/svg','path');path.setAttribute('d','M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 10v7M14 10v7');svg.append(path);remove.append(svg);
    remove.onclick=()=>{record.deletedAt=new Date().toISOString();if(active?.id===record.id)active=null;persist();renderJournal();};
    actions.append(remove);entry.append(meta,body,actions);host.append(entry);
  });
}
function latestDeleted(){return records.filter(record=>record.deletedAt).sort((a,b)=>b.deletedAt.localeCompare(a.deletedAt))[0];}
function updateUndo(){const record=latestDeleted();$('#trace-undo').hidden=!record;if(record)$('#trace-undo-message').textContent='Trace from '+record.date+' deleted.';}
$('#undo-delete').onclick=()=>{const record=latestDeleted();if(!record)return;delete record.deletedAt;persist();renderJournal();};
async function photoForJournal(file){
  if(!['image/jpeg','image/png','image/webp'].includes(file.type)||file.size>20*1024*1024)throw Error('Choose a JPG, PNG, or WebP smaller than 20 MB.');
  const bitmap=await createImageBitmap(file),scale=Math.min(1,900/Math.max(bitmap.width,bitmap.height)),canvas=document.createElement('canvas');
  canvas.width=Math.max(1,Math.round(bitmap.width*scale));canvas.height=Math.max(1,Math.round(bitmap.height*scale));canvas.getContext('2d').drawImage(bitmap,0,0,canvas.width,canvas.height);bitmap.close();return canvas.toDataURL('image/jpeg',.7);
}
boot().then(()=>{if(new URLSearchParams(location.search).get('view')==='traces')show('journal');});


$('#past-button').onclick=()=>{$('#past-date').value=localDate();$('#past-dialog').showModal();};
$('#close-past-dialog').onclick=()=>$('#past-dialog').close();
$('#past-form').onsubmit=e=>{
  e.preventDefault();
  records.unshift({id:uuid(),date:$('#past-date').value,createdAt:new Date().toISOString(),entryMethod:'manual',role:TEST_SESSION?'test':'self',material:$('#past-material').value,action:'Recorded',letter:$('#past-word').value.trim().toUpperCase(),word:$('#past-word').value.trim().toUpperCase(),sentence:$('#past-sentence').value.trim(),reflection:'',belief:'',reply:'',laterEvent:'',laterBelief:''});
  persist();$('#past-dialog').close();$('#past-form').reset();renderJournal();
};

let previewURL=null;
$('#image-word').oninput=()=>{$('#image-word').value=$('#image-word').value.replace(/[^a-z]/gi,'').slice(0,1).toUpperCase();};
$('#trace-photo').onchange=()=>{
  if(previewURL)URL.revokeObjectURL(previewURL);
  const file=$('#trace-photo').files[0];$('#trace-preview').hidden=!file;
  if(file){previewURL=URL.createObjectURL(file);$('#trace-preview').src=previewURL;}
};
