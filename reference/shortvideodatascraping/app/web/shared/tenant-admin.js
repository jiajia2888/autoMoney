(() => {
  const $ = s => document.querySelector(s);
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  let selected = null;
  async function api(path, options={}) {
    const response = await fetch('/api/admin' + path, {...options,headers:{'Content-Type':'application/json','X-Requested-With':'channels-console'}});
    if (response.status===401) { location.replace('/login?next=/admin'); throw new Error('请先登录'); }
    const data = await response.json(); if (!response.ok) throw new Error(typeof data.detail==='string'?data.detail:'请求未完成'); return data;
  }
  function issued(value) { $('#issued-value').value=value; $('#issued-key').hidden=false; $('#issued-key').scrollIntoView({behavior:'smooth',block:'center'}); }
  function fail(error) { $('#admin-status').textContent=error.message; }
  async function members() {
    if (!selected) return;
    const keys = await api('/tenants/'+selected.id+'/keys');
    $('#members-title').textContent=selected.name+' · 成员 Key'; $('#create-member').hidden=false;
    $('#member-list').innerHTML=keys.length?keys.map(k=>`<div class="member-row"><span><strong>${esc(k.name)}</strong><small>尾号 ${esc(k.hint)} · ${k.enabled?'可用':'已停用'}</small></span>${k.enabled?`<button data-revoke="${esc(k.id)}">停用 Key</button>`:''}</div>`).join(''):'<p class="muted">还没有成员 Key。</p>';
  }
  async function refresh() {
    const tenants = await api('/tenants');
    $('#tenant-list').innerHTML=tenants.map(t=>`<div class="member-row"><button class="tenant-select" data-tenant="${esc(t.id)}">${esc(t.name)}<small>${t.members} 位成员 · ${t.enabled?'已启用':'已停用'}</small></button>${t.id!=='default'?`<button data-enable="${esc(t.id)}" data-enabled="${t.enabled?'0':'1'}">${t.enabled?'停用':'启用'}</button>`:''}</div>`).join('');
    $('#tenant-list').querySelectorAll('[data-tenant]').forEach(button=>button.onclick=()=>{selected=tenants.find(t=>t.id===button.dataset.tenant);members().catch(fail);});
    $('#tenant-list').querySelectorAll('[data-enable]').forEach(button=>button.onclick=async()=>{try{await api('/tenants/'+button.dataset.enable,{method:'PATCH',body:JSON.stringify({enabled:button.dataset.enabled==='1'})});await refresh();}catch(e){fail(e);}});
    const records=await api('/audit');
    const actions={login:'登录',create_tenant:'创建租户',issue_key:'发放成员 Key',revoke_key:'停用成员 Key',start_scan:'发起扫码登录',disable_tenant:'停用租户',enable_tenant:'启用租户'};
    $('#audit-list').innerHTML='<table><thead><tr><th>时间</th><th>租户</th><th>成员</th><th>操作</th></tr></thead><tbody>'+records.map(r=>`<tr><td>${esc(new Date(r.created*1000).toLocaleString())}</td><td>${esc(r.tenant_name)}</td><td>${esc(r.member_name)}</td><td>${esc(actions[r.action]||r.action)}</td></tr>`).join('')+'</tbody></table>';
  }
  $('#create-tenant').onsubmit=async event=>{event.preventDefault();try{const data=Object.fromEntries(new FormData(event.target));const created=await api('/tenants',{method:'POST',body:JSON.stringify(data)});selected=created;issued(created.member.key);await refresh();await members();}catch(error){fail(error);}};
  $('#create-member').onsubmit=async event=>{event.preventDefault();try{const created=await api('/tenants/'+selected.id+'/keys',{method:'POST',body:JSON.stringify(Object.fromEntries(new FormData(event.target)))});issued(created.key);await members();await refresh();}catch(error){fail(error);}};
  $('#member-list').onclick=async event=>{const button=event.target.closest('[data-revoke]');if(!button)return;try{await api('/keys/'+button.dataset.revoke,{method:'DELETE'});await members();await refresh();}catch(error){fail(error);}};
  $('#copy-key').onclick=async()=>{try{if(navigator.clipboard&&isSecureContext)await navigator.clipboard.writeText($('#issued-value').value);else{$('#issued-value').select();if(!document.execCommand('copy'))throw new Error();}$('#admin-status').textContent='Key 已复制，请交给对应成员。';}catch{$('#issued-value').select();$('#admin-status').textContent='请按 Ctrl+C 复制 Key。';}};
  $('#dismiss-key').onclick=()=>{$('#issued-value').value='';$('#issued-key').hidden=true;};
  refresh().catch(fail);
})();
