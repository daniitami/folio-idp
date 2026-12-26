'use strict';
let searchResults=null, searchSerial=0;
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
