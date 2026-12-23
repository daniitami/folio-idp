'use strict';
const $ = id => document.getElementById(id);
const paths = {
 plug:'M9 3v5m6-5v5M5 8h14m-12 0v4a5 5 0 0 0 10 0V8m-5 9v4',
 folder:'M3 6a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z M3 10h18',
 upload:'M12 16V3m-5 5 5-5 5 5M3 15v4q0 2 2 2h14q2 0 2-2v-4',
 x:'M6 6l12 12M18 6 6 18',right:'m9 6 6 6-6 6',left:'m15 6-6 6 6 6',
 plus:'M5 12h14M12 5v14',minus:'M5 12h14',
 fit:'M4 9V4h5m6 0h5v5m0 6v5h-5m-6 0H4v-5M4 12h16',
 file:'M5 3h9l5 5v13H5zM14 3v6h5M9 13h6M9 17h5',
 sparkle:'M10 4Q11 13 19 13Q11 14 10 22Q9 14 1 13Q9 12 10 4ZM19 2v6m-3-3h6',
 fields:'M3 4h7v6H3zM14 4h7v6h-7zM3 14h7v6H3zM14 14h7v6h-7z',
 text:'M4 5h16M4 10h12M4 15h16M4 20h10',
 download:'M12 3v13m-5-5 5 5 5-5M4 17v4h16v-4',
 check:'M4 12l5 5L20 6',target:'M3 9V4h5m8 0h5v5m0 6v5h-5m-8 0H3v-5m5-3 3 3 5-6',
 warn:'M12 3 2 21h20ZM12 10v4m0 3v.3',
 trash:'M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7',
 retry:'M4 11a8 8 0 1 1 2 7M4 4v7h7'
};
const icon = (name,n=18) => '<svg width="'+n+'" height="'+n+'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="'+paths[name]+'"/></svg>';
document.querySelectorAll('[data-icon]').forEach(el=>el.insertAdjacentHTML('afterbegin',icon(el.dataset.icon)));
const esc = val=>String(val).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const btn = (id,name,title)=>`<button class="plain icon" id="${id}" title="${title}" aria-label="${title}">${icon(name)}</button>`;
const badge = d=>`<span class="badge ${d.status}"><i></i>${d.status==='Review'?'Needs review':d.status}</span>`;
const busy = d=>['Queued','Reading','Extracting'].includes(d.status);
const base='/api/docs';
let pageUrl;
async function localFetch(url,options={}){
 const headers={'X-Folio':'1',...options.headers};
 // Firefox and Zen send Origin: null for same-origin writes under no-referrer.
 // Keep the page private and send origin information only to this Folio server.
 return fetch(url,{...options,headers,redirect:'error',mode:'same-origin',referrerPolicy:'same-origin'});
}
let doc, docs=[], dirty=false, timer, toastTimer, generation=0, page=0, zoom=100, focusIndex=-1;
function notify(msg){
 $('toast').textContent=msg;
 $('toast').hidden=false;
 clearTimeout(toastTimer);
 toastTimer=setTimeout(()=>$('toast').hidden=true,4200);
}
async function api(url,method='GET',payload){
 const options={method,headers:{}};
 if(payload instanceof FormData) options.body=payload;
 else if(payload){options.body=JSON.stringify(payload);options.headers['Content-Type']='application/json'}
 const res=await localFetch(url,options);
 if(!res.ok){
  const error=await res.json().catch(()=>({}));
  if(res.status===409&&error.detail?.duplicates){
   throw Object.assign(Error(error.detail.message),{duplicates:error.detail.duplicates});
  }
  throw Error(typeof error.detail==='string'?error.detail:res.status===413?'Maximum file size is 20 MB.':'Request failed. Check the server and your fields.');
 }
 return res.json();
}
window.addEventListener('unhandledrejection',e=>notify(e.reason.message));
window.onbeforeunload=e=>{if(dirty){e.preventDefault();e.returnValue=''}};
function leave(){return !dirty||confirm('Discard unsaved changes?')}
$('back').onclick=$('home').onclick=()=>{if(leave())navigate('')};
$('integrations').onclick=()=>{if(leave())navigate('integrations')};
$('upload').onclick=()=>{
 if(!leave())return;
 $('info').textContent='Choose the OCR language after selecting files.';
 $('uploader').showModal();
};
$('close').onclick=()=>$('uploader').close();
$('drop').onclick=()=>$('files').click();
$('files').onchange=e=>upload([...e.target.files]);
$('drop').ondragover=e=>{e.preventDefault();$('drop').classList.add('over')};
$('drop').ondragleave=()=>$('drop').classList.remove('over');
$('drop').ondrop=e=>{e.preventDefault();$('drop').classList.remove('over');upload([...e.dataTransfer.files])};
function navigate(key){
 dirty=false;
 history.pushState({},'',key?'#'+key:'#documents');
 load(key);
}
window.onpopstate=()=>{
 if(!leave()){history.pushState({},'','#'+doc.id);return}
 dirty=false;load(route());
};
const route=()=>/^#([0-9a-f-]{36}|integrations)$/i.test(location.hash)?location.hash.slice(1).toLowerCase():'';
async function load(key,sourcePage=1){
 clearTimeout(timer);
 clearTimeout(summaryTimer);
 if(pageUrl){URL.revokeObjectURL(pageUrl);pageUrl=null}
 const id=++generation;
 $('connectionDialog').close();
 $('upload').hidden=key==='integrations';
 $('integrations').setAttribute('aria-current',key==='integrations'?'page':'false');
 if(key==='integrations'){
  doc=null;
  $('crumb').replaceChildren();
  return showIntegrations(id);
 }
 if(!key){
  doc=null;
  $('crumb').innerHTML='';
  $('app').innerHTML=`<section class="inbox"><div class="row"><h1>Documents</h1><span id="total" class="badge"></span></div>
  <form class="filters" id="searchForm"><input type="search" maxlength="500" aria-label="Search documents" placeholder="Filter by name or type, or ask a question" id="search" autocomplete="off">
  <button id="findMeaning" class="primary" type="submit">${icon('sparkle',17)}Semantic search</button>
  <select id="filter" aria-label="Status"><option value="">All statuses</option><option value="Review">Needs review</option><option>Approved</option><option>Processing</option><option>Failed</option></select></form>
  <div class="searchInfo"><span id="searchInfo" role="status"></span><button class="plain" id="clearSearch" hidden>Clear search</button></div>
  <div id="list" class="list"></div></section>`;
  $('filter').add(new Option('Possible duplicates','duplicates'));
  bindSearch(id);
  return refreshList(id);
 }
 page=sourcePage-1;zoom=100;focusIndex=-1;
 async function poll(){
  let data;
  try{data=await api(base+'/'+encodeURIComponent(key))}
  catch(e){if(id===generation){notify(e.message);navigate('')}return}
  if(id!==generation)return;
  doc=data;
  review();
  if(busy(doc))timer=setTimeout(poll,2200);
 }
 await poll();
}
async function refreshList(id){
 clearTimeout(timer);
 const rows=await api(base);
 if(id!==generation)return;
 docs=rows;list();
 if(rows.some(busy))timer=setTimeout(()=>refreshList(id),2500);
}
function list(){
 const status=$('filter').value, term=$('search').value.toLowerCase();
 const rows=searchRows(docs,term).filter(d=>!status||status===d.status||status==='Processing'&&busy(d)||status==='duplicates'&&d.possible_duplicate);
 $('total').textContent=rows.length+' of '+docs.length;
 $('list').innerHTML=rows.length?`<div class="doc"><span>Filename</span><span class="category">Type</span><span>Status</span><span class="date">Uploaded</span></div>`+rows.map(d=>
 `<div class="doc"><button class="plain open" data-key="${d.id}">${icon('file')}<span class="ellipsis">${esc(d.name)}</span>${d.sample?'<span class="badge">Sample</span>':''}</button>
 <span class="ellipsis category">${esc(d.category)||'—'}</span>${badge(d)}<span class="date small">${new Date(d.created).toLocaleDateString()}</span>
 ${busy(d)?'':btn('delete'+d.id,'trash','Delete document')}${searchExcerpt(d)}</div>`).join(''):`<div class="center">${docs.length?'No matching documents':'No documents yet.'}</div>`;
 document.querySelectorAll('.open').forEach((b,i)=>{
  if(rows[i].possible_duplicate)b.insertAdjacentHTML('beforeend','<span class="duplicateFlag" title="Possible duplicate">'+icon('warn',15)+'<span>Possible duplicate</span></span>');
  b.onclick=()=>openResult(rows[i]);
 });
 rows.filter(d=>!busy(d)).forEach(d=>$('delete'+d.id).onclick=async()=>{
  if(!confirm('Permanently delete '+d.name+' and its results?'))return;
  await api(base+'/'+d.id+'?version='+d.version,'DELETE');load('');
 });
}
function review(){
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
let locate;
function mark(i,scroll){
 focusIndex=i;
 document.querySelectorAll('.mark').forEach(el=>el.remove());
 markValue(doc.fields[i].value,scroll);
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
function edit(raw){
 $('summary').classList.remove('active');
 clearTimeout(summaryTimer);
 $('products').classList.remove('active');
 const locked=doc.status==='Approved';
 $('fields').classList.toggle('active',!raw);$('raw').classList.toggle('active',raw);
 const editor=$('editor');
 editor.scrollTop=0;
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
  b.onclick=()=>mark(i,true);
  v.onfocus=()=>mark(i,false);
  v.oninput=()=>{f.value=v.value;dirty=true;match();mark(i,false)};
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
async function init(){
 if(route()||location.hash==='#documents')return load(route());
 const rows=await api(base);
 const key=rows.length===1?rows[0].id:'';
 history.replaceState({},'',key?'#'+key:'#documents');
 return load(key);
}
document.addEventListener('DOMContentLoaded',init);
