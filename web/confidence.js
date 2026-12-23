'use strict';
// Build once per document. Highlighting, editing and export use the same OCR evidence.
function buildEvidence(pages){
 const normalize=value=>value.toLowerCase().replace(/\s+/g,'');
 const index=pages.map(({words},n)=>{
  let text='';
  const offsets=[];
  for(const word of words){
   offsets.push(text.length);
   text+=normalize(word[0]);
  }
  function wordAt(pos){
   let lo=0,hi=offsets.length;
   while(lo<hi){
    const mid=(lo+hi)>>1;
    if(offsets[mid]<=pos)lo=mid+1;else hi=mid;
   }
   return lo-1;
  }
  return {n,text,words,offsets,wordAt};
 });
 const cache=new Map();
 return function find(value){
  const needle=normalize(value);
  if(!needle)return;
  if(cache.has(needle))return cache.get(needle);
  let hit;
  search: for(const {n,text,words,offsets,wordAt} of index){
   for(let at=text.indexOf(needle);at>=0;at=text.indexOf(needle,at+1)){
    const end=at+needle.length,first=wordAt(at),last=wordAt(end-1);
    const before=text.slice(offsets[first],at),after=text.slice(end,offsets[last+1]??text.length);
    // Do not score partial words or a single digit inside a decimal amount.
    if(/[\p{L}\p{N}]$/u.test(before)||/^[\p{L}\p{N}]/u.test(after))continue;
    if((/^\d/.test(needle)&&/\d[.,]$/.test(before))||(/\d$/.test(needle)&&/^[.,]\d/.test(after)))continue;
    if(hit){hit.repeated=true;break search}
    const matched=words.slice(first,last+1);
    const scores=matched.map(w=>w[5]);
    const score=scores.every(Number.isFinite)
      ? Math.round(scores.reduce((a,b)=>a+b,0)/scores.length) : null;
    hit={n,words:matched,score,repeated:false};
   }
  }
  if(cache.size>=4096)cache.clear();
  cache.set(needle,hit);
  return hit;
 };
}

function confidence(value,find){
 const hit=find(value);
 const score=hit?.score??null;
 const match=!value.trim()?'empty':!hit?'unmatched':hit.repeated?'repeated':'unique';
 return {score,match};
}

function showConfidence(el,value,find){
 const {score,match}=confidence(value,find);
 el.hidden=match==='empty';
 const check=match==='unmatched'||match==='repeated'||(score!==null&&score<80);
 el.className='confidence '+(check?'check':score===null?'unknown':'good');
 el.textContent=match==='unmatched'?'No match':(score===null?'No score':score+'%')+
   (match==='repeated'?' · Repeated':check?' · Check':'');
 el.title=match==='unmatched'?'Value not found in the OCR text. Verify manually.':
  (score===null?'No word scores stored.':'Mean Tesseract confidence for the first match.')+
  (match==='repeated'?' More than one match. Verify the highlighted occurrence.':'');
}
