'use strict';
let searchResults=null, searchSerial=0, summaryTimer;
const searchHint='Type to filter filenames and types. Press Enter to search saved fields and page text by meaning.';
function resetSearch(){
 searchResults=null;
 searchSerial++;
}
function bindSearch(id){
 const input=$('search'), info=$('searchInfo'), clear=$('clearSearch'), button=$('findMeaning');
 const explain=()=>{info.textContent='Ranked by relevance. Exact text appears first. Open a document to check the source.'};
 if(searchResults){
  input.value=searchResults.query;
  $('filter').value=searchResults.filter;
  clear.hidden=false;
  explain();
 }else info.textContent=searchHint;
 $('filter').onchange=()=>{
  if(searchResults)searchResults.filter=$('filter').value;
  list();
 };
 input.oninput=()=>{
  resetSearch();
  info.textContent=searchHint;
  button.disabled=false;
  clear.hidden=!input.value;
  list();
 };
 clear.onclick=()=>{input.value='';input.oninput();input.focus()};
 $('searchForm').onsubmit=async e=>{
  e.preventDefault();
  const query=input.value.trim();
  if(!query){input.focus();return}
  const serial=++searchSerial;
  button.disabled=true;
  info.textContent='Searching locally… The first search indexes your documents and may take a moment.';
  try{
   const hits=await api('/api/search','POST',{query});
   if(generation!==id||serial!==searchSerial)return;
   searchResults={query,hits,filter:$('filter').value};
   explain();
   await refreshList(id);
  }catch(error){
   if(generation===id&&serial===searchSerial)info.textContent=error.message;
  }finally{
   if(serial===searchSerial)button.disabled=false;
  }
 };
}
function searchRows(rows,term){
 if(!searchResults)return rows.filter(d=>(d.name+' '+d.category).toLowerCase().includes(term));
 const byId=new Map(rows.map(d=>[d.id,d]));
 const ranked=[];
 for(const hit of searchResults.hits){
  const d=byId.get(hit.id);
  if(d&&d.version===hit.version)ranked.push({...d,hit});
 }
 return ranked;
}
function searchExcerpt({hit}){
 if(!hit)return '';
 return `<div class="passage"><b>${hit.page?'Page '+hit.page:'Saved details'}${hit.exact?' · Exact text':''}</b> ${esc(hit.excerpt)}</div>`;
}
function openResult(row){
 dirty=false;
 history.pushState({},'','#'+row.id);
 load(row.id,row.hit?.page||1);
}
function summaryTab(){
 clearTimeout(summaryTimer);
 for(const id of ['fields','products','raw','summary'])$(id).classList.toggle('active',id==='summary');
 $('editor').scrollTop=0;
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
