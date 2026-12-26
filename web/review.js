import {languages, retry} from './scan.js';

let page,zoom,locate;
export function review(sourcePage){
 page=sourcePage-1;
 zoom=100;
 locate=buildEvidence(doc.pages);
 $('crumb').innerHTML=icon('right',15)+'<span class="ellipsis">'+esc(doc.name)+'</span>'+(doc.sample?'<span class="badge">Sample</span>':'');
 const pending=busy(doc), failed=doc.status==='Failed';
 $('app').innerHTML=`<div class="review">
 <section class="viewer"><div class="toolbar">
 <span class="inline title">${icon('file')}Document preview</span>
 <div class="actions">${btn('prev','left','Previous page')}<span id="counter"></span>${btn('next','right','Next page')}</div>
 <div class="actions">${btn('minus','minus','Zoom out')}<span id="zoom"></span>${btn('plus','plus','Zoom in')}<span class="separator"></span>${btn('fit','fit','Fit width')}</div></div>
 <div id="stage"><div id="paper"></div></div></section>
 <aside><div class="paneltop"><div class="row"><div class="inline"><span class="badgeIcon">${icon('sparkle',21)}</span><h2>Extraction</h2></div>${badge(doc)}</div>
 ${pending||failed?'':`<div class="tabs"><button class="plain active" id="fields">${icon('fields',16)}Fields <span class="count" id="count">${doc.fields.length}</span></button>
 <button class="plain" id="products">Products <span id="itemCount" class="count">${doc.items.length}</span></button>
 <button class="plain" id="raw">OCR text</button>
 <button class="plain" id="summary">Summary</button>
 <button class="plain" id="export" title="Export JSON">${icon('download',17)}<span class="exportText">Export</span></button></div>`}</div>
 <div id="editor"></div>
 ${pending||failed?'':`<footer>${doc.status==='Approved'?'<button id="reopen">Reopen for review</button>':`<button id="save">Save changes</button><button class="primary" id="approve">${icon('check')}Approve</button>`}</footer>`}</aside></div>`;
 $('prev').onclick=()=>showPage(page-1);
 $('next').onclick=()=>showPage(page+1);
 $('minus').onclick=()=>scale(zoom-15);
 $('plus').onclick=()=>scale(zoom+15);
 $('fit').onclick=()=>scale(100);
 showPage(Math.min(page,Math.max(0,doc.pages.length-1)));
 if(pending||failed){
  $('editor').innerHTML=failed?`<div class="center">${esc(doc.warning)}<button id="retry">Retry</button></div>`:
  `<div class="center"><div class="spin"></div>${{Reading:'Reading pages with Tesseract',Queued:'Waiting to process',Extracting:'Extracting fields with Qwen 3.5'}[doc.status]}…</div>`;
  if(failed)$('retry').onclick=retry;
  return;
 }
 $('fields').onclick=()=>edit(false);
 $('raw').onclick=()=>edit(true);
 $('products').onclick=products;
 $('summary').onclick=summaryTab;
 $('export').onclick=()=>{
  const a=document.createElement('a');
  const content={filename:doc.name,category:doc.category,status:dirty?'Draft':doc.status,fields:doc.fields,items:doc.items,language:doc.language,pages:doc.pages.map(p=>p.content)};
  if(doc.contract_summary.result)content.contract_summary=doc.contract_summary.result;
  content.ocr_confidence={document:doc.ocr_confidence,fields:doc.fields.map(f=>confidence(f.value,locate)),
   items:doc.items.map(item=>Object.fromEntries(itemColumns.map(([k])=>[k,confidence(item[k],locate)])))};
  a.href=URL.createObjectURL(new Blob([JSON.stringify(content,null,2)],{type:'application/json'}));
  a.download=doc.name+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000);
 };
 if($('save')){$('save').onclick=()=>save(false);$('approve').onclick=()=>save(true)}
 else if($('reopen'))$('reopen').onclick=()=>save(false);
 edit(false);
}
function scale(n){
 zoom=Math.max(40,Math.min(250,n));
 $('paper').style.width=zoom+'%';$('zoom').textContent=zoom+'%';
 $('minus').disabled=zoom===40;$('plus').disabled=zoom===250;
}
async function showPage(n){
 page=n;
 $('counter').textContent=(doc.pages.length?page+1:0)+' / '+doc.pages.length;
 $('prev').disabled=!page;$('next').disabled=page+1>=doc.pages.length;
 $('paper').innerHTML=doc.pages.length?`<img alt="Document page ${n+1}">`:'';
 $('stage').scrollTop=0;scale(zoom);
 const img=$('paper').querySelector('img');
 if(!img)return;
 const res=await localFetch(`${base}/${doc.id}/pages/${n+1}`);
 if(!res.ok||!img.isConnected)return;
 const blob=await res.blob();
 if(!img.isConnected)return;
 if(pageUrl)URL.revokeObjectURL(pageUrl);
 img.src=pageUrl=URL.createObjectURL(blob);
}
function markValue(value,scroll){
 document.querySelectorAll('.mark').forEach(el=>el.remove());
 const found=locate(value);
 if(!found){if(scroll)notify('No continuous OCR match. Check the source manually.');return}
 if(page!==found.n)showPage(found.n);
 for(const [,x,y,w,h] of found.words){
  const box=document.createElement('span');
  box.className='mark';
  Object.assign(box.style,{left:x*100+'%',top:y*100+'%',width:w*100+'%',height:h*100+'%'});
  $('paper').append(box);
 }
 const first=document.querySelector('.mark');
 const reveal=()=>first?.scrollIntoView({block:'nearest',inline:'nearest'});
 const img=$('paper').querySelector('img');
 if(img.complete&&img.src)reveal();else img.onload=reveal;
}
function invoiceSummary(){
 const invoice=doc.invoice;
 if(!invoice)return '';
 const total=[invoice.currency,invoice.total].filter(Boolean).join(' ');
 const info=[invoice.number,invoice.total!==null?total:null,
  invoice.items+' line item'+(invoice.items===1?'':'s'),
  invoice.taxes+' tax '+(invoice.taxes===1?'entry':'entries')];
 return `<div class="invoiceSummary"><b>${doc.sample?'Sample invoice saved':'Invoice saved'} · v${invoice.version}</b>
 <div>${info.filter(Boolean).map(esc).join(' · ')}</div>
 ${invoice.warnings.length?`<details><summary>Review ${invoice.warnings.length} data ${invoice.warnings.length===1?'issue':'issues'}</summary>
 ${invoice.warnings.map(w=>'<p>'+esc(w)+'</p>').join('')}<p>Reopen and approve again to update these values.</p></details>`:''}</div>`;
}
function duplicateLinks(matches){
 return matches.map(m=>`<li><a target="_blank" rel="noopener" href="#${encodeURIComponent(m.id)}">${esc(m.name)} ↗</a>
 <span>${esc(m.status)}</span><div>${esc(m.reason)}</div></li>`).join('');
}
function reviewChecks(){
 const matches=doc.duplicates;
 return `${matches.length?`<details open class="duplicateBox"><summary>Possible duplicate · ${matches.length}</summary>
 <p>Compared with saved values. Open a match in a new tab to compare.</p><ul>${duplicateLinks(matches)}</ul></details>`:''}
 <details class="ocrInfo"><summary>OCR confidence <strong>${doc.ocr_confidence==null?'Unavailable':doc.ocr_confidence+'%'}</strong></summary>
 <p>${doc.ocr_confidence==null?'A new scan is needed for word scores. Rescanning replaces edits.':'The document score averages all scored words. Each value shows the average for its first OCR match. Check scores below 80% and repeated values.'} A high score cannot verify the field label or amount.</p></details>`;
}
function selectTab(name){
 clearTimeout(summaryTimer);
 for(const id of ['fields','products','raw','summary'])$(id).classList.toggle('active',id===name);
 $('editor').scrollTop=0;
}
function edit(raw){
 selectTab(raw?'raw':'fields');
 const locked=doc.status==='Approved';
 const editor=$('editor');
 if(raw){
  editor.innerHTML='<p class="small">Tesseract · '+languages[doc.language]+'</p>'+doc.pages.map(p=>`<h3 style="margin-top:22px">Page ${p.num}</h3><pre>${esc(p.content)||'No text found'}</pre>`).join('');
  return;
 }
 editor.innerHTML=`${reviewChecks()}${invoiceSummary()}${doc.warning?'<div class="notice">'+esc(doc.warning)+'</div>':''}
 <div class="row scanSummary"><span class="small">OCR · ${languages[doc.language]}${doc.cleanup?" · Cleaned":""}</span>${locked?"":`<button id="retry" class="plain">${icon("retry",16)}Rescan</button>`}</div>
 <label>Document type<input id="category" maxlength="80" value="${esc(doc.category)}" ${locked?'readonly':''}></label>
 <div class="fieldhead"><h3>Extracted fields</h3>${locked?'':`<button id="add" class="plain">${icon('plus',16)}Add field</button>`}</div>
 <div id="pairs"></div><p class="small" style="margin:20px 0">Check each value against the source before approval.</p>
 `;
 $('category').oninput=e=>{doc.category=e.target.value;dirty=true};
 if(!locked){
  $('retry').onclick=retry;
  $('add').onclick=()=>{
   if(doc.fields.length>=32)return notify('Up to 32 fields per document');
   doc.fields.push({label:'',value:''});dirty=true;renderFields();$('l'+(doc.fields.length-1)).focus();
  };
 }
 renderFields();
}
function renderFields(){
 const locked=doc.status==='Approved';
 $('count').textContent=doc.fields.length;
 $('pairs').innerHTML=doc.fields.map((f,i)=>`<div class="field">
 <div class="row"><input class="label" aria-label="Field name ${i+1}" maxlength="80" id="l${i}" value="${esc(f.label)}" placeholder="Field name" ${locked?'readonly':''}>
 <span id="score${i}"></span>${locked?'':`<div class="remove">${btn('r'+i,'x','Remove field')}</div>`}</div>
 <div class="value"><input id="v${i}" aria-label="${esc(f.label)||'Field value'}" value="${esc(f.value)}" maxlength="1000" ${locked?'readonly':''}>${btn('m'+i,'target','Find source')}</div></div>`).join('');
 doc.fields.forEach((f,i)=>{
  const b=$('m'+i),v=$('v'+i);
  function match(){
   showConfidence($('score'+i),f.value,locate);
   const ok=!!locate(f.value);
   b.classList.toggle('miss',!ok);b.innerHTML=icon(ok?'target':'warn');
   b.title=ok?'Show first OCR match':'No exact OCR match';
  }
  match();
  b.onclick=()=>markValue(f.value,true);
  v.onfocus=()=>markValue(f.value,false);
  v.oninput=()=>{f.value=v.value;dirty=true;match();markValue(f.value,false)};
  $('l'+i).oninput=e=>{f.label=e.target.value;dirty=true};
  if(!locked)$('r'+i).onclick=()=>{doc.fields.splice(i,1);dirty=true;renderFields();document.querySelectorAll('.mark').forEach(el=>el.remove())};
 });
}
$('cancelCopy').onclick=()=>$('duplicateDialog').close();
async function save(approved,confirmed_duplicates){
 if(!doc.category.trim()||doc.fields.some(f=>!f.label.trim()))return notify('Enter a document type and a name for every field.');
 if(approved&&((!doc.fields.length&&!doc.items.length)||doc.fields.some(f=>!f.value.trim())))return notify('Fill in or remove empty fields before approval.');
 if(approved&&doc.items.some(i=>!i.description.trim()&&!i.code.trim()))return notify('Enter a description or code for each product.');
 const {category,fields,items,version,id}=doc;
 $('app').inert=true;
 try{
  const saved=await api(base+'/'+id,'PUT',{category,fields,items,version,approved,confirmed_duplicates});
  if(doc?.id===id){
   resetSearch();
   dirty=false;
   const result=saved.invoice?'Invoice approved and saved':approved?'Document approved':'Saved for review';
   notify(result+(saved.queued_deliveries?' · Deliveries queued: '+saved.queued_deliveries:''));
   await load(id);
  }
 }catch(error){
  if(!error.duplicates||doc?.id!==id)throw error;
  $('approvedMatches').innerHTML=duplicateLinks(error.duplicates);
  $('approveCopy').onclick=()=>{
   $('duplicateDialog').close();
   if(doc?.id===id&&doc.version===version)save(true,Object.fromEntries(error.duplicates.map(m=>[m.id,m.version])));
  };
  $('duplicateDialog').showModal();
 }finally{$('app').inert=false}
}

const itemColumns=[['description','Product or service',1000],['code','SKU / code',120],
 ['quantity','Quantity',80],['unit_price','Unit price',80],['amount','Amount',80]];
function products(){
 selectTab('products');
 const locked=doc.status==='Approved';
 const panel=$('editor');
 panel.innerHTML=reviewChecks()+'<div class="row"><h3>Invoice products</h3>'+(locked?'':'<button class="plain" id="addRow">'+icon('plus',16)+'Add item</button>')+'</div><div id="rows"></div>';
 if(!locked)$('addRow').onclick=()=>{
  if(doc.items.length>=500)return notify('Up to 500 items per document.');
  doc.items.push(Object.fromEntries(itemColumns.map(([k])=>[k,''])));
  dirty=true;drawRows();$('rows').lastElementChild.querySelector('input').focus();
 };
 function drawRows(){
  $('itemCount').textContent=doc.items.length;
  $('rows').innerHTML=doc.items.map((item,n)=>`
   <section class="product">
    <div class="row"><b>Item ${n+1}</b>${locked?'':btn('remove'+n,'trash','Remove item '+(n+1))}</div>
    <div class="cells">${itemColumns.map(([key,label,max])=>`<label>${label} <span></span><input data-cell="${key}" maxlength="${max}" value="${esc(item[key])}" ${locked?'readonly':''}></label>`).join('')}</div>
   </section>`).join('')||'<p class="center">No products saved. '+(locked?'Reopen to add products or rescan.':'Add a row manually or choose Rescan to detect products.')+'</p>';
  [...$('rows').children].forEach((row,n)=>{
   if(!doc.items[n])return;
   if(!locked)$('remove'+n).onclick=()=>{
    doc.items.splice(n,1);dirty=true;drawRows();
    document.querySelectorAll('.mark').forEach(el=>el.remove());
   };
   row.querySelectorAll('input').forEach(input=>{
    const score=()=>showConfidence(input.previousElementSibling,input.value,locate);
    score();
    input.onfocus=()=>markValue(input.value,false);
    input.oninput=()=>{doc.items[n][input.dataset.cell]=input.value;dirty=true;score();markValue(input.value,false)};
   });
  });
 }
 drawRows();
}

function summaryTab(){
 selectTab('summary');
 renderSummary(doc);
}
function renderSummary(record,error=''){
 if(record!==doc||!$('summary')?.classList.contains('active'))return;
 clearTimeout(summaryTimer);
 const state=doc.contract_summary,running=state.status==='Running',result=state.result;
 const hasText=doc.pages.some(p=>p.content.trim());
 const terms=result?.terms||[];
 const sections=['Overview','Parties','Dates','Payment','Obligations','Renewal','Termination','Other clauses'];
 const heading=`<div class="row"><h3>Contract summary</h3><span class="localTag">Local AI</span></div>`;
 const progress=state.sections?'Section '+Math.min(state.completed+1,state.sections)+' of '+state.sections:'Reading the contract';
 const warning=error||(state.status==='Failed'?'Summary failed. Check Ollama and try again.':'');
 const intro=hasText?'Use the scanned text to identify parties, dates, payments, obligations and termination terms.':'There is no readable page text. Check the scan before summarizing.';
 $('editor').innerHTML=`<section class="contract">${heading}
   ${warning?'<p class="notice" role="alert">'+esc(warning)+'</p>':''}
   ${!result&&!running?'<p>'+intro+'</p>':''}
   ${running&&!error?'<p class="summaryBusy" role="status">'+progress+'… You can leave this tab.</p>':
      '<button class="'+(result?'plain':'primary')+'" id="generateSummary" '+(!hasText?'disabled':'')+'>'+icon('sparkle',16)+(running?'Check progress':result?'Regenerate summary':'Summarize contract')+'</button>'}
   ${result?'<p class="small">'+(running||warning?'Previous result. ':'')+'Check each statement against the original. AI can miss or misinterpret clauses.</p>':''}
   ${result&&!terms.length?'<p>No contract terms could be linked to this scan. Review the OCR text or retry.</p>':''}
   ${sections.map(topic=>{
    const entries=terms.filter(t=>t.topic===topic);
    return entries.length?`<h4>${topic}</h4>${entries.map(t=>`<article><p>${esc(t.summary)}</p>
     <details><summary>Source · page ${t.page}</summary><blockquote>${esc(t.quote)}</blockquote>
     <button class="plain sourcePage" data-page="${t.page}">Show page ${t.page}</button></details></article>`).join('')}`:'';
   }).join('')}
  </section>`;
 for(const button of document.querySelectorAll('.sourcePage')){
  button.onclick=()=>{
   const n=Number(button.dataset.page)-1;
   const quote=button.previousElementSibling.textContent;
   if(locate(quote)?.n===n)markValue(quote,true);
   else showPage(n);
  };
 }
 if($('generateSummary'))$('generateSummary').onclick=async e=>{
  e.currentTarget.disabled=true;
  try{
   if(!running)await api(base+'/'+record.id+'/summary?version='+record.version,'POST',{});
   await checkSummary(record);
  }catch(err){renderSummary(record,err.message)}
 };
 if(running&&!error)summaryTimer=setTimeout(()=>checkSummary(record),2500);
}
async function checkSummary(record){
 try{
  record.contract_summary=await api(base+'/'+record.id+'/summary');
  renderSummary(record);
 }catch(error){renderSummary(record,error.message)}
}
