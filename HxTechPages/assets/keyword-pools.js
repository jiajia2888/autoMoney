'use strict';
(() => {
 const $=s=>document.querySelector(s);
 const rows=$('#keywordPoolRows');
 const msg=$('#keywordPoolMessage');
 const form=$('#keywordPoolForm');
 if(!form||!rows)return;
 let list=[];

 async function api(path,method,body){
  const res=await fetch('/api/v1'+path,{method:method||'GET',headers:body?{'Content-Type':'application/json'}:{},body:body?JSON.stringify(body):undefined,signal:AbortSignal.timeout(30000)});
  const j=await res.json();
  if(j.code!==0)throw Error(j.message||'请求失败');
  return j.data;
 }
 function esc(s){return String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}

 async function loadIPs(){
  try{
   const ips=await api('/production/ips');
   const sel=$('#keywordPoolIP');
   const cur=sel.value;
   sel.innerHTML='<option value="0">自动创建「关键词-xxx」</option>'+(ips||[]).map(ip=>`<option value="${esc(ip.id)}">${esc(ip.name)}</option>`).join('');
   sel.value=cur||'0';
  }catch(e){msg.textContent=e.message;}
 }

 function render(){
  if(!list.length){rows.innerHTML='<tr><td colspan="6">暂无订阅。添加关键词后，后台会慢慢筛 like_count、下载并提取金句段。</td></tr>';return;}
  rows.innerHTML=list.map(r=>`<tr>
   <td><strong>${esc(r.keyword)}</strong><small>${r.enabled?'已启用':'已暂停'}</small></td>
   <td>≥ ${esc(r.min_likes)}</td>
   <td>${esc(r.ip_name||('IP #'+r.ip_id))}</td>
   <td>${esc(r.state)}<small>${esc(r.message||'')}</small></td>
   <td>处理 ${esc(r.processed||0)} · 导入 ${esc(r.imported||0)} · 金句段 ${esc(r.segments||0)}</td>
   <td><button type="button" class="btn small" data-kp-toggle="${esc(r.id)}" data-on="${r.enabled?0:1}">${r.enabled?'暂停':'启用'}</button>
       <button type="button" class="btn small" data-kp-del="${esc(r.id)}">删除</button></td>
  </tr>`).join('');
 }

 async function refresh(){
  try{list=await api('/keyword-pools')||[];msg.textContent='';render();}
  catch(e){msg.textContent=e.message;rows.innerHTML=`<tr><td colspan="6">${esc(e.message)}</td></tr>`;}
 }

 form.addEventListener('submit',async e=>{
  e.preventDefault();
  msg.textContent='';
  try{
   await api('/keyword-pools','POST',{
    keyword:$('#keywordPoolKeyword').value.trim(),
    min_likes:Number($('#keywordPoolMinLikes').value)||10000,
    ip_id:Number($('#keywordPoolIP').value)||0,
    interval_minutes:Number($('#keywordPoolInterval').value)||10,
    pages_per_run:1,
    enabled:true
   });
   $('#keywordPoolKeyword').value='';
   await refresh();
   msg.textContent='已添加订阅；后台约每45秒巡检，按点赞阈值慢慢导入并提金句段';
  }catch(err){msg.textContent=err.message;}
 });

 rows.addEventListener('click',async e=>{
  const del=e.target.closest('[data-kp-del]');
  const tog=e.target.closest('[data-kp-toggle]');
  try{
   if(del){await api('/keyword-pools/'+del.dataset.kpDel,'DELETE');await refresh();return;}
   if(tog){await api('/keyword-pools/'+tog.dataset.kpToggle,'PATCH',{enabled:tog.dataset.on==='1'});await refresh();}
  }catch(err){msg.textContent=err.message;}
 });

 window.KeywordPools={open:async()=>{await loadIPs();await refresh();}};
 document.querySelector('#keywordPoolsNav')?.addEventListener('click',()=>window.KeywordPools.open());
 // when view shown via app.js data-view, also refresh
 const view=$('#view-keywordpools');
 if(view){
  const mo=new MutationObserver(()=>{if(!view.hidden)window.KeywordPools.open();});
  mo.observe(view,{attributes:true,attributeFilter:['hidden']});
 }
})();
