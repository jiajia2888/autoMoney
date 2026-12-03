const dmState={account:'',peer:'',name:'',conversationOffset:0,historyOffset:0,busy:false,requestKey:'',revision:0};
const dmLabels={draft:'草稿',preparing:'准备中',sending:'发送中',succeeded:'已发送',failed:'发送失败',unknown:'结果待核实',cancelled:'已取消'};
const dmBadge=s=>`<span class="badge ${esc(s)}">${esc(dmLabels[s]||s)}</span>`;
function dmAccountOptions(selected){return state.accounts.map(a=>`<option value="${esc(a.id)}" ${selected===a.id?'selected':''}>${esc(a.name)} · ${esc(labels[a.state]||a.state)}${a.enabled?'':'（已停用）'}</option>`).join('');}
async function renderMessages(){
  if(!state.accounts.some(a=>a.id===dmState.account)){dmState.account=state.accounts.find(a=>a.enabled)?.id||state.accounts[0]?.id||'';dmState.peer='';}
  $('#dm-account').innerHTML=dmAccountOptions(dmState.account);$('#dm-sync').disabled=!dmState.account||dmState.busy;
  if(!dmState.account){$('#dm-conversations').innerHTML=empty('尚未接入账号','先到账号池完成登录。');$('#dm-outbox').innerHTML='';return;}
  const revision=++dmState.revision,account=dmState.account;
  const [chats,outbox]=await Promise.all([api(`/dm/conversations?${new URLSearchParams({account_id:account,offset:dmState.conversationOffset,limit:30})}`),api(`/dm/outbox?${new URLSearchParams({account_id:account,offset:state.dmOffset||0,limit:30})}`)]);
  if(revision!==dmState.revision)return;
  $('#dm-conversations').innerHTML=chats.items.length?chats.items.map(c=>`<button class="dm-contact ${c.peer_id===dmState.peer?'selected':''}" data-dm="conversation" data-peer="${esc(c.peer_id)}" data-name="${esc(c.nickname)}"><strong>${esc(c.nickname)}</strong><span>${esc(c.last_text||'查看会话')}</span><small>${date(c.last_at||c.synced_at)}</small></button>`).join(''):empty('暂无已同步会话','点击“同步会话”读取，或指定用户写私信。');
  $('#dm-conversation-pagination').innerHTML=`<button class="button small-button" data-dm="chat-page" data-offset="${Math.max(0,dmState.conversationOffset-30)}" ${dmState.conversationOffset?'':'disabled'}>上一页</button><span>${chats.total} 个会话</span><button class="button small-button" data-dm="chat-page" data-offset="${dmState.conversationOffset+30}" ${dmState.conversationOffset+30>=chats.total?'disabled':''}>下一页</button>`;
  $('#dm-outbox').innerHTML=outbox.items.length?`<div class="table-wrap"><table><thead><tr><th>收信用户</th><th>私信内容</th><th>状态</th><th>结果</th><th>操作</th></tr></thead><tbody>${outbox.items.map(i=>`<tr><td>${esc(i.nickname||i.peer_id)}<span class="cell-sub">${date(i.created_at)}</span></td><td><div class="outbound-table-text">${esc(i.content)}</div></td><td>${dmBadge(i.status)}</td><td>${esc(i.message)}</td><td><button class="text-link" data-dm="detail" data-id="${esc(i.id)}">详情</button></td></tr>`).join('')}</tbody></table></div>`:empty('还没有发送记录','保存一条私信草稿，预览后确认发送。');
  pagination('#dm-pagination',outbox.total,state.dmOffset||0,'dmOffset');
  await renderDMHistory();
}
async function renderDMHistory(){
  const account=dmState.account,peer=dmState.peer;
  $('#dm-peer-name').textContent=dmState.name||'选择一个会话';$('#dm-peer-id').textContent=peer;
  $('#dm-history-sync').disabled=$('#dm-reply').disabled=!peer||dmState.busy;
  if(!peer){$('#dm-history').innerHTML='<p class="field-help">选择会话查看历史，或点击“写私信”指定收信用户。</p>';$('#dm-history-pagination').innerHTML='';return;}
  const history=await api(`/dm/messages?${new URLSearchParams({account_id:account,peer,offset:dmState.historyOffset,limit:50})}`);
  if(account!==dmState.account||peer!==dmState.peer)return;
  $('#dm-history').innerHTML=history.items.length?history.items.map(m=>`<article class="dm-message ${m.direction==='out'?'outgoing':''}"><div class="cell-sub">${m.direction==='out'?'我':esc(dmState.name||peer)} · ${date(m.sent_at)}</div><p>${esc(m.content)}</p></article>`).join(''):empty('暂无已同步消息','点击“同步最近消息”，读取最近 50 条；已保存的记录会保留。');
  $('#dm-history-pagination').innerHTML=`<button class="button small-button" data-dm="history-page" data-offset="${dmState.historyOffset+50}" ${dmState.historyOffset+50>=history.total?'disabled':''}>更早记录</button><span>共 ${history.total} 条已归档消息</span><button class="button small-button" data-dm="history-page" data-offset="${Math.max(0,dmState.historyOffset-50)}" ${dmState.historyOffset?'':'disabled'}>较新记录</button>`;
}
function newDM(reply=false){
  if(!state.accounts.length)return toast('请先添加并登录小红书账号');
  const form=$('#dm-compose-form');form.reset();dmState.requestKey=Workbench.requestKey();$('#dm-compose-error').textContent='';
  $('#dm-compose-account').innerHTML=dmAccountOptions(dmState.account);$('#dm-compose-peer').value=reply?dmState.peer:'';
  $('#dm-compose-hint').textContent=reply?`收信用户：${dmState.name||dmState.peer}`:'使用用户主页中的 ID，不是昵称或小红书号。';
  $('#dm-compose-dialog').showModal();
}
function renderDMDetail(i){
  $('#dm-detail').innerHTML=`${dmBadge(i.status)}<dl class="outbound-info"><dt>发送账号</dt><dd>${esc(i.account_name)}</dd><dt>收信用户</dt><dd>${esc(i.nickname||'待核对昵称')}<br><a href="${esc(i.profile_url)}" target="_blank" rel="noopener noreferrer">${esc(i.peer_id)} ↗</a></dd><dt>创建时间</dt><dd>${date(i.created_at)}</dd>${i.result_message_id?`<dt>消息 ID</dt><dd>${esc(i.result_message_id)}</dd>`:''}</dl><div class="outbound-text">${esc(i.content)}</div><p id="dm-detail-status" role="status">${esc(i.message)}</p>${i.inspection.blocked?'<p class="field-help">上次检查已核对身份和收信用户，发送请求已在本机拦截。平台是否接受消息需以发送回执为准。</p>':''}<div class="dialog-footer">${i.status==='draft'?`<button class="button" data-dm="cancel" data-id="${esc(i.id)}">取消草稿</button><button class="button" data-dm="check" data-id="${esc(i.id)}">检查发送通道</button><button class="button primary" data-dm="send" data-id="${esc(i.id)}">确认发送私信</button>`:''}<button class="button" data-close="dm-detail-dialog">关闭</button></div>`;
}
async function syncDM(peer=''){
  if(dmState.busy)return;dmState.busy=true;$('#dm-sync').disabled=$('#dm-history-sync').disabled=true;
  $('#dm-account').disabled=$('#dm-reply').disabled=true;
  $('#dm-sync-status').textContent=peer?'正在读取最近消息…':'正在读取会话列表…';
  try{const result=await api('/dm/sync',{method:'POST',body:JSON.stringify({account_id:dmState.account,peer_id:peer})});$('#dm-sync-status').textContent=`${result.reason} · ${date(result.synced_at)}`;await renderMessages();}
  catch(e){$('#dm-sync-status').textContent=e.message;toast(e.message);}
  finally{dmState.busy=false;$('#dm-account').disabled=false;$('#dm-sync').disabled=!dmState.account;$('#dm-history-sync').disabled=$('#dm-reply').disabled=!dmState.peer;}
}
$('#dm-account').onchange=async()=>{if(dmState.busy)return;dmState.account=$('#dm-account').value;dmState.peer=dmState.name='';dmState.conversationOffset=dmState.historyOffset=state.dmOffset=0;$('#dm-sync-status').textContent='已切换账号，点击同步会话读取。';try{await renderMessages();}catch(e){toast(e.message);}};
$('#dm-sync').onclick=()=>syncDM();$('#dm-history-sync').onclick=()=>syncDM(dmState.peer);$('#dm-reply').onclick=()=>newDM(true);
$('#dm-compose-form').onsubmit=async event=>{
  event.preventDefault();const form=event.target,button=form.querySelector('[type=submit]');button.disabled=true;$('#dm-compose-error').textContent='';
  try{const item=await api('/dm/outbox',{method:'POST',body:JSON.stringify({account_id:form.elements.account_id.value,peer_id:form.elements.peer_id.value,content:form.elements.content.value,request_key:dmState.requestKey})});dmState.account=item.account_id;state.dmOffset=0;$('#dm-compose-dialog').close();location.hash='messages';renderDMDetail(item);$('#dm-detail-dialog').showModal();await refresh();}
  catch(e){$('#dm-compose-error').textContent=e.message;}finally{button.disabled=false;}
};
document.addEventListener('click',async event=>{
  const el=event.target.closest('[data-dm]');if(!el)return;
  try{
    const action=el.dataset.dm;
    if(action==='conversation'){dmState.peer=el.dataset.peer;dmState.name=el.dataset.name;dmState.historyOffset=0;return await renderMessages();}
    if(action==='chat-page'){dmState.conversationOffset=Number(el.dataset.offset);return await renderMessages();}
    if(action==='history-page'){dmState.historyOffset=Number(el.dataset.offset);return await renderDMHistory();}
    if(action==='detail'){renderDMDetail(await api('/dm/outbox/'+el.dataset.id));return $('#dm-detail-dialog').showModal();}
    if(dmState.busy)return;dmState.busy=true;$('#dm-detail').querySelectorAll('[data-dm]').forEach(b=>b.disabled=true);
    $('#dm-detail-status').textContent=action==='check'?'正在核对用户，发送请求会被拦截…':action==='send'?'正在发送，等待小红书回执…':'正在取消草稿…';
    const result=await api(`/dm/outbox/${el.dataset.id}/${action}`,{method:'POST'});renderDMDetail(result);toast(result.message);await refresh();
  }catch(e){toast(e.message);if($('#dm-detail-status'))$('#dm-detail-status').textContent=e.message;}
  finally{dmState.busy=false;$('#dm-sync').disabled=!dmState.account;$('#dm-history-sync').disabled=$('#dm-reply').disabled=!dmState.peer;$('#dm-detail').querySelectorAll('[data-dm]').forEach(b=>b.disabled=false);}
});
