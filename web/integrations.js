'use strict';

function showIntegrations(generationId){
 const root='/api/integrations',dialog=$('connectionDialog');
 const kinds={simulator:'Local simulator',webhook:'HTTPS webhook',api:'Read-only API'};
 const scopes={invoice:'Invoices',receipt:'Receipts',contract:'Contracts',all:'All document types'};
 const active=()=>generation===generationId;
 const date=s=>new Date(s).toLocaleString();
 const options=(map,value)=>Object.entries(map).map(([k,v])=>
  `<option value="${esc(k)}" ${value===k?'selected':''}>${esc(v)}</option>`).join('');
 const action=(op,id,label,style='')=>`<button type="button" data-op="${op}" data-id="${esc(id)}" class="${style}">${label}</button>`;
 let model,offset=0,request=0;
 $('app').innerHTML=`<section class="inbox syncPage">
  <div class="row"><h1>Integrations</h1><span class="space"></span>
  <button id="newConnection" class="primary" disabled>${icon('plus')}New connection</button></div>
  <p>Share selected fields from approved documents. Originals and OCR text stay on this PC.</p>
  <div id="syncError" class="danger" role="alert"></div>
  <div id="connections">Loading connections…</div>
  <div class="row"><h2>Delivery queue</h2><span class="space"></span>
  <button class="plain" id="syncRefresh">${icon('retry')}Refresh</button></div>
  <div id="queue"></div>
  <details><summary>External records</summary><div id="linked"></div></details>
  <details><summary>Recent activity</summary><div id="events"></div></details>
 </section>`;
 $('syncRefresh').onclick=refresh;
 $('newConnection').onclick=()=>editor();
 dialog.onclose=()=>{
  if(dialog.open)return;
  dialog.replaceChildren();
  if(active())refresh();
 };
 function modal(title,body){
  dialog.innerHTML=`<div class="row"><h2 id="connectionTitle">${esc(title)}</h2>
   <span class="space"></span><button class="plain icon" id="closeConnection" aria-label="Close">${icon('x')}</button></div>
   ${body}<p id="connectionError" class="danger" role="alert"></p>`;
  $('closeConnection').onclick=()=>dialog.close();
  if(!dialog.open)dialog.showModal();
 }
 function report(error){
  if(!active())return;
  (dialog.open?$('connectionError'):$('syncError')).textContent=error.message;
 }
 async function refresh(){
  if(!active())return;
  clearTimeout(timer);
  const serial=++request;
  try{
   const next=await api(root+'?offset='+offset);
   if(!active()||serial!==request||dialog.open)return;
   if(offset&&!next.jobs.length){offset=0;return refresh()}
   if(JSON.stringify(model)!==JSON.stringify(next)){
    model=next;
    draw();
   }
   $('syncError').textContent='';
  }catch(e){report(e)}
  finally{
   if(active()&&serial===request)timer=setTimeout(refresh,5000);
  }
 }
 function card(c){
  const button=(op,label,style)=>action(op,c.id,label,style);
  const read=c.kind==='api';
  return `<article class="connection">
   <div class="row"><span class="syncIcon">${icon(read?'fields':c.kind==='simulator'?'check':'plug',22)}</span>
    <div class="syncName"><h3>${esc(c.name)}</h3><p>${kinds[c.kind]}${c.host?' · '+esc(c.host):''}</p></div>
    <span class="badge ${c.enabled?'Approved':''}">${c.enabled?'Enabled':'Paused'}</span></div>
   <p>${scopes[c.scope]} · ${Object.keys(c.mapping).length} mapped · ${read?(c.has_key?'Key created':'No key'):c.automatic?'On approval':'Manual'}</p>
   <div class="actions">
   ${read&&!c.has_key?'':button('toggle',c.enabled?'Pause':'Enable',c.enabled?'':'primary')}
   ${!c.enabled?button('edit','Edit'):''}
   ${button('view',c.enabled&&!read?'Preview & send':'Preview',c.enabled&&!read?'primary':'')}
   ${read?button('key',c.has_key?'Rotate key':'Generate key',c.has_key?'':'primary')+(c.has_key?button('revoke','Revoke'):'')
    :c.enabled?button('test','Run test'):''}
   ${!c.enabled?button('delete','Delete','plain danger'):''}
   </div>
   ${read?'<code>GET /api/v1/documents</code>':''}</article>`;
 }
 function draw(){
  $('newConnection').disabled=false;
  const {connections,jobs,records,logs,more,counts}=model;
  const name=id=>esc(connections.find(c=>c.id===id)?.name||'Removed');
  $('connections').innerHTML=connections.map(card).join('')||`<div class="syncIntro">
   <span class="syncIcon">${icon('plug',28)}</span><div><h2>Try a local connection</h2>
   <p>Simulate a delivery on this PC, send approved fields to an HTTPS webhook or let a local app read them with an API key. Each connection starts paused.</p>
   ${action('new','','Set up simulator')}</div></div>`;
  const link=r=>`<a href="#${encodeURIComponent(r.document_id)}">${esc(r.name)}</a> · v${r.version}`;
  const row=j=>{
   const canRetry=['Retry scheduled','Failed','Requires review'].includes(j.status);
   return `<div class="syncRow"><div><strong>${link(j)}</strong><p>${name(j.integration_id)} · ${date(j.updated)}</p></div>
   <div><span class="badge ${j.status==='Successful'?'Approved':canRetry?'Review':''}">${esc(j.status)}</span>
   <p>${esc(j.message)} · Attempts ${j.attempts}${j.status==='Retry scheduled'?' · Next '+date(j.next_attempt):''}</p></div>
   ${canRetry?action('retry',j.id,'Review retry'):''}</div>`;
  };
  $('queue').innerHTML=jobs.length?`<div class="actions">${Object.entries(counts).map(([s,n])=>
    `<span class="badge">${esc(s)} · ${n}</span>`).join('')}</div>
    ${jobs.map(row).join('')}
    <div class="actions">${offset?action('prev','','Previous'):''}
    <span class="space"></span>${offset+1}–${offset+jobs.length}${more?action('next','','Next'):''}</div>`:
   '<p>Your queued deliveries and retry options will appear here.</p>';
  $('linked').innerHTML=records.map(r=>`<div class="syncRow"><div>${link(r)}<p>${name(r.integration_id)} · ${date(r.delivered_at)}</p></div>
   <div>${r.needs_review?'Requires review · Document changed':r.linked?'Linked by external ID':'Linked by document ID'}</div></div>`).join('')||
   '<p>No deliveries yet.</p>';
  $('events').innerHTML=logs.map(l=>`<p>${date(l.occurred_at)} · <b>${name(l.integration_id)}</b> · ${esc(l.message)}</p>`).join('')||
   '<p>No activity yet.</p>';
 }
 function editor(c){
  modal(c?'Edit connection':'New connection',`<form id="syncSettings" autocomplete="off">
   <div class="syncPair"><label>Connection name<input id="syncName" required maxlength="80" placeholder="e.g. Sales records" value="${esc(c?.name||'')}"></label>
   <label>Connection type<select id="syncKind" ${c?'disabled':''}>${options(kinds,c?.kind)}</select></label></div>
   <div id="webhookConfig">
   ${c?`<p>Destination · ${esc(c.host||'')}</p>`:'<label>Public HTTPS URL<input id="syncUrl" type="url" maxlength="2048" placeholder="https://crm.example/folio"></label>'}
   <label>Bearer token (optional)<input id="syncToken" type="password" autocomplete="new-password" maxlength="2048"
     placeholder="${c?.has_token?'Leave empty to keep the current token':'Token only'}"></label>
   ${c?.has_token?'<label class="inline"><input id="forgetToken" type="checkbox">Remove saved token</label>':''}</div>
   <div class="syncPair"><label>Document scope<select id="syncScope">${options(scopes,c?.scope)}</select></label>
   <label id="whenLabel">Delivery<select id="syncWhen"><option value="manual">Manual only</option>
    <option value="auto" ${c?.automatic?'selected':''}>On future approvals</option></select></label></div>
   <p id="syncHint"></p>
   <div class="row"><h3>Field mapping</h3><span class="space"></span><button type="button" class="plain" id="addMap">${icon('plus')}Add field</button></div>
   <p>Choose a reviewed value on the left and its JSON name on the right. Missing values become null.</p>
   <div id="fieldMaps"></div>
   <div class="actions"><span class="space"></span><button class="primary" id="saveConnection">Save paused</button></div>
  </form>`);
  const kind=$('syncKind'),scope=$('syncScope'),maps=$('fieldMaps');
  function hint(){
   const webhook=kind.value==='webhook',read=kind.value==='api';
   $('webhookConfig').hidden=!webhook;
   if($('syncUrl'))$('syncUrl').disabled=!webhook;
   $('whenLabel').hidden=read;
   $('syncHint').textContent=read?'An enabled key can read all current approvals in this scope on this PC.':
    webhook?'Enabling automatic delivery sends mapped data outside this PC on future approvals.':'The simulator processes deliveries locally and makes no network requests.';
  }
  function add(source='',target=''){
   const row=document.createElement('div'),custom=source.startsWith('field:');
   row.className='mapRow';
   row.innerHTML=`<div><select aria-label="Source field" required>${options({'':'Select field',...model.sources,custom:'Custom label…'},custom?'custom':source)}</select>
    <input aria-label="Reviewed label" placeholder="Exact field label" maxlength="120" value="${esc(custom?source.slice(6):'')}"></div>
    <span>→</span><input aria-label="Destination name" placeholder="destination" required maxlength="64" value="${esc(target)}">
    <button class="plain icon" type="button" aria-label="Remove mapping">${icon('x')}</button>`;
   const select=row.querySelector('select'),[label,targetInput]=row.querySelectorAll('input');
   const update=()=>{label.hidden=label.disabled=select.value!=='custom';label.required=!label.hidden};
   select.onchange=()=>{update();if(!targetInput.value&&label.hidden)targetInput.value=select.value};
   row.querySelector('button').onclick=()=>row.remove();
   update();
   maps.append(row);
  }
  function defaults(){
   maps.replaceChildren();
   const fields=scope.value==='invoice'?['vendor','invoice_number','issue_date','due_date','currency','subtotal','tax_total','total','items']:['category'];
   fields.forEach(f=>add(f,f));
  }
  if(c)Object.entries(c.mapping).forEach(([k,v])=>add(k,v));
  else defaults();
  scope.onchange=()=>{if(confirm('Reset the field mapping to defaults for this scope?'))defaults()};
  kind.onchange=hint;
  hint();
  $('addMap').onclick=()=>{add();maps.lastChild.querySelector('select').focus()};
  $('syncSettings').onsubmit=async e=>{
   e.preventDefault();
   const mapping=Object.create(null),webhook=kind.value==='webhook';
   for(const row of maps.children){
    let source=row.querySelector('select').value;
    const [label,target]=row.querySelectorAll('input');
    if(source==='custom')source='field:'+label.value.trim();
    if(source in mapping)return report(Error('Each source can only be mapped once.'));
    mapping[source]=target.value.trim();
   }
   if(!Object.keys(mapping).length)return report(Error('Add at least one field.'));
   const body={name:$('syncName').value,kind:kind.value,scope:scope.value,mapping,
    automatic:kind.value!=='api'&&$('syncWhen').value==='auto',revision:c?.revision||0,
    endpoint:webhook&&!c?$('syncUrl').value.trim():'',token:webhook?$('syncToken').value:'',
    clear_token:!!$('forgetToken')?.checked};
   const submit=$('saveConnection');
   submit.disabled=true;
   try{
    await api(root+(c?'/'+c.id:''),c?'PUT':'POST',body);
    if(active()&&submit.isConnected){dialog.close();notify('Saved. Enable the connection when ready.')}
   }catch(error){report(error)}
   finally{submit.disabled=false}
  };
 }
 async function preview(c,job){
  const url=root+'/'+c.id;
  const choices=job?[{id:job.document_id,name:job.name,version:job.version}]:await api(url+'/choices?revision='+c.revision);
  if(!active()||dialog.open)return;
  const canSend=c.enabled&&c.kind!=='api';
  modal(job?'Review retry':'Preview mapped data',`<p>${esc(c.name)} · ${esc(c.host||kinds[c.kind])}</p>
   ${choices.length?`<select id="syncDoc" aria-label="Approved document">${choices.map((d,i)=>
    `<option value="${i}">${esc(d.name)} · v${d.version}</option>`).join('')}</select>
   <pre id="syncPreview"></pre>
   <p>${canSend?'Delivery also includes event metadata and any previously linked external ID.':'Preview only. No data will be sent.'}</p>
   ${canSend?`<button class="primary" id="queueDoc" disabled>${job?'Retry delivery':c.kind==='simulator'?'Simulate delivery':'Queue delivery'}</button>`:''}`:
   '<p>No approved documents match this scope. Sample documents are excluded.</p>'}`);
  if(!choices.length)return;
  const select=$('syncDoc'),send=$('queueDoc'),pre=$('syncPreview');
  let count=0;
  select.onchange=async()=>{
   const version=++count,d=choices[select.value];
   const data={document_id:d.id,version:d.version,revision:c.revision};
   pre.textContent='Loading…';
   if(send)send.disabled=true;
   try{
    const mapped=await api(url+'/preview','POST',data);
    if(!select.isConnected||version!==count)return;
    pre.textContent=JSON.stringify(mapped,null,2);
    if(!send)return;
    send.disabled=false;
    send.onclick=async()=>{
     send.disabled=select.disabled=true;
     try{
      await api(url+(job?'/jobs/'+job.id+'/retry':'/sync'),'POST',data);
      if(select.isConnected){dialog.close();notify('Delivery queued')}
     }catch(e){report(e);send.disabled=select.disabled=false}
    };
   }catch(e){if(select.isConnected&&version===count){pre.textContent=e.message}}
  };
  select.onchange();
 }
 $('connections').onclick=$('queue').onclick=async e=>{
  const b=e.target.closest('[data-op]');
  if(!b)return;
  const {id,op}=b.dataset;
  if(op==='new')return editor();
  if(op==='prev'||op==='next'){offset+=op==='next'?25:-25;return refresh()}
  const job=op==='retry'?model.jobs.find(j=>j.id===id):null;
  const c=model.connections.find(c=>c.id===(job?job.integration_id:id));
  if(!c)return refresh();
  const path=root+'/'+c.id,version={revision:c.revision};
  b.disabled=true;
  try{
   if(op==='edit')return editor(c);
   if(op==='view'||job)return await preview(c,job);
   if(op==='toggle'){
    const mode=c.kind==='api'?'Allow this key to read existing and future approvals in scope.':
     (c.automatic?'Send future approvals automatically. ':'Manual delivery only. ')+'Resume queued deliveries.';
    if(!c.enabled&&!confirm(`Enable ${c.name} (${c.host||kinds[c.kind]}) for ${scopes[c.scope]}?\n${mode}\nMapped fields: ${Object.keys(c.mapping).join(', ')}`))return;
    await api(path+'/state','POST',{...version,enabled:!c.enabled});
   }
   if(op==='delete'&&confirm('Delete this connection, credentials, history and record links? External data will remain.'))
    await api(path+'?revision='+c.revision,'DELETE');
   if(op==='test'&&confirm('Send a fictional test event to '+(c.host||'the local simulator')+'?')){
    const result=await api(path+'/test','POST',version);
    notify((result.success?'Test succeeded · ':'Test failed · ')+result.message);
   }
   if(op==='key'&&(!c.has_key||confirm('Replace the current API key immediately?'))){
    const result=await api(path+'/key','POST',version);
    if(active())modal('API key created',`<p>Save this key now. It is shown only once. Use it in the Authorization header as a bearer token.</p>
     <input readonly aria-label="API key" id="displayKey" value="${esc(result.token)}">
     <p>${c.enabled?'The previous key has been revoked.':'Enable the connection to allow access.'}</p>`);
    if(active())$('displayKey').select();
   }
   if(op==='revoke'&&confirm('Revoke this key and pause API access?'))await api(path+'/key?revision='+c.revision,'DELETE');
   await refresh();
  }catch(error){report(error)}
  finally{b.disabled=false}
 };
 return refresh();
}
