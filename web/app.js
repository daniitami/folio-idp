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
let doc, docs=[], dirty=false, timer, toastTimer, generation=0, summaryTimer;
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
async function upload(files){
 const scan=await import('./scan.js');
 if($('uploader').open)scan.upload(files);
}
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
async function load(key,sourcePage=1,initialRows){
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
  const {showIntegrations}=await import('./integrations.js');
  if(id===generation)return showIntegrations(id);
  return;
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
  return refreshList(id,initialRows);
 }
 async function poll(){
  let data,view;
  try{[data,view]=await Promise.all([api(base+'/'+encodeURIComponent(key)),import('./review.js')])}
  catch(e){if(id===generation){notify(e.message);navigate('')}return}
  if(id!==generation)return;
  doc=data;
  view.review(sourcePage);
  if(busy(doc))timer=setTimeout(poll,2200);
 }
 await poll();
}
async function refreshList(id,rows){
 clearTimeout(timer);
 rows??=await api(base);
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
async function init(){
 if(route()||location.hash==='#documents')return load(route());
 const id=generation;
 const rows=await api(base);
 if(id!==generation)return;
 const key=rows.length===1?rows[0].id:'';
 history.replaceState({},'',key?'#'+key:'#documents');
 return load(key,1,rows);
}
document.addEventListener('DOMContentLoaded',init);
