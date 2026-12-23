'use strict';
const languages={eng:'English',spa:'Español','spa+eng':'Español + English'};
let scans=[], current=0, previewUrl, previewId=0, submitting=false;
function clearPreview(){
 ++previewId;
 $('scanImage').removeAttribute('src');
 $('scanImage').hidden=true;
 if(previewUrl)URL.revokeObjectURL(previewUrl);
 previewUrl=null;
}
$('scanner').onclose=clearPreview;
$('scanner').oncancel=e=>{if(submitting)e.preventDefault()};
$('cancelScan').onclick=()=>$('scanner').close();
$('language').onchange=()=>scans[current].language=$('language').value;
$('clean').onchange=()=>{scans[current].cleanup=$('clean').checked;displayScan()};
function rotate(step){
 const s=scans[current];
 s.rotation=(s.rotation+step+360)%360;
 displayScan();
}
$('turnLeft').onclick=()=>rotate(-90);
$('turnRight').onclick=()=>rotate(90);
$('previousScan').onclick=()=>{current--;displayScan()};
$('nextScan').onclick=()=>{
 if(current<scans.length-1){current++;displayScan()}
 else submitScans();
};
async function upload(files){
 $('files').value='';
 $('drop').classList.remove('over');
 if(!files.length)return;
 if(files.some(f=>f.size>20971520||!/[.](pdf|jpe?g|png)$/i.test(f.name))){
  $('info').textContent='Choose PDFs, PNGs or JPEGs up to 20 MB each.';return;
 }
 const lang=localStorage.getItem('folio-language')||'eng';
 scans=files.map(file=>{
  const pdf=/[.]pdf$/i.test(file.name);
  return {file,name:file.name,pdf,language:lang,cleanup:!pdf,rotation:0};
 });
 $('uploader').close();
 beginScan();
}
function retry(){
 scans=[{key:doc.id,version:doc.version,name:doc.name,pdf:doc.pdf,language:doc.language,
         rotation:doc.rotation,cleanup:doc.cleanup}];
 beginScan();
}
function beginScan(){
 current=0;
 $('scanner').showModal();
 displayScan();
}
function settings(s){
 return new URLSearchParams({rotation:s.rotation,cleanup:s.cleanup,language:s.language});
}
function bodyFor(s){
 if(s.key)return;
 const data=new FormData();data.append('file',s.file);
 return data;
}
async function displayScan(){
 clearPreview();
 const id=previewId,s=scans[current];
 $('scanError').textContent='';
 $('scanName').textContent=s.name;
 $('position').textContent=(current+1)+' / '+scans.length;
 $('language').value=s.language;
 $('clean').checked=s.cleanup;
 $('adjustments').hidden=$('hint').hidden=s.pdf;
 $('previousScan').hidden=current===0;
 $('nextScan').textContent=current<scans.length-1?'Next image':s.key?'Rescan':scans.length>1?'Scan all':'Scan document';
 $('nextScan').disabled=!s.pdf;
 $('scanBox').classList.toggle('pdf',s.pdf);
 $('scanStatus').textContent=s.pdf?'OCR will run on all PDF pages.':'Preparing preview…';
 if(s.pdf)return;
 try{
  const params=settings(s);
  if(s.key)params.set('key',s.key);
  const res=await localFetch('/api/preview?'+params,{method:'POST',body:bodyFor(s)});
  if(!res.ok)throw Error((await res.json()).detail||'Cannot preview this file.');
  const blob=await res.blob();
  if(id!==previewId)return;
  previewUrl=URL.createObjectURL(blob);
  $('scanImage').src=previewUrl;
  await $('scanImage').decode();
  if(id!==previewId)return;
  $('scanImage').hidden=false;
  $('scanStatus').textContent='';
  $('nextScan').disabled=false;
 }catch(e){
  if(id===previewId)$('scanStatus').textContent=e.message;
 }
}
async function submitScans(){
 if(submitting)return;
 if(scans[0].key&&!confirm('Run OCR on the original again? This replaces current fields and products, including unsaved changes.'))return;
 submitting=true;
 $('scanner').inert=true;
 const ids=[],skipped=[];
 try{
  for(const s of scans){
   $('nextScan').textContent='Submitting…';
   const url=s.key?base+'/'+s.key+'/retry?version='+s.version+'&':base+'?';
   const data=await api(url+settings(s),'POST',bodyFor(s));
   if(data.duplicate)skipped.push(data.name);
   ids.push(s.key||data.id);
  }
  localStorage.setItem('folio-language',scans[current].language);
  $('scanner').close();
  resetSearch();
  navigate(new Set(ids).size===1?ids[0]:'');
  if(skipped.length)notify(ids.length===1?'Identical file already saved. Opened '+skipped[0]+'. Use Rescan to change settings.':
   'Skipped '+skipped.length+' identical file(s). '+(ids.length-skipped.length)+' added.');
 }catch(e){
  scans=scans.slice(ids.length);current=0;
  await displayScan();
  $('scanError').textContent=(ids.length?(ids.length-skipped.length)+' uploaded, '+skipped.length+' duplicates skipped. ':'')+e.message;
 }finally{
  submitting=false;$('scanner').inert=false;
 }
}

const itemColumns=[['description','Product or service',1000],['code','SKU / code',120],
 ['quantity','Quantity',80],['unit_price','Unit price',80],['amount','Amount',80]];
function products(){
 $('summary').classList.remove('active');
 clearTimeout(summaryTimer);
 const locked=doc.status==='Approved';
 $('fields').classList.remove('active');$('raw').classList.remove('active');
 $('products').classList.add('active');
 const panel=$('editor');
 panel.scrollTop=0;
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
