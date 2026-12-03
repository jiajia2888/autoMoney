const outboxLabels={draft:'草稿',preparing:'正在检查',sending:'正在发送',succeeded:'已发送',failed:'发送失败',unknown:'结果待核实',cancelled:'已取消'};
const outboxBadge=s=>`<span class="badge ${esc(s)}">${esc(outboxLabels[s]||s)}</span>`;
let outboxDetailId='',outboxBusy=false;

async function renderOutbox(){
  const result=await api(`/outbox?offset=${state.outboxOffset}&limit=30`);
  $('#outbox-list').innerHTML=result.items.length?`<div class="table-wrap"><table><thead><tr><th>账号与目标</th><th>内容</th><th>发送状态</th><th>时间</th><th>操作</th></tr></thead><tbody>${result.items.map(item=>`<tr><td><span class="cell-title">${esc(item.account_name)} · ${item.kind==='reply'?'回复评论':'一级评论'}</span><span class="cell-sub target-text" title="${esc(item.note_title||item.note_id)}">${esc(item.note_title||item.note_id)}</span></td><td><div class="outbound-table-text">${esc(item.content)}</div></td><td>${outboxBadge(item.status)}<span class="cell-sub target-text" title="${esc(item.message)}">${esc(item.message)}</span></td><td>${date(item.created_at)}</td><td><button class="text-link" data-outbox="detail" data-id="${item.id}">${item.status==='draft'?'预览并发送':'查看记录'}</button></td></tr>`).join('')}</tbody></table></div>`:empty('还没有评论互动记录','点击“写评论 / 回复”，或从笔记和评论库选择目标。');
  pagination('#outbox-pagination',result.total,state.outboxOffset,'outboxOffset');
  if($('#outbound-detail-dialog').open&&outboxDetailId&&!outboxBusy)renderOutboxDetail(await api('/outbox/'+outboxDetailId));
}
function outboundKindChanged(){const reply=$('#outbound-kind').value==='reply';$('#outbound-reply-fields').hidden=!reply;$('#outbound-comment-id').required=reply;}
function newOutbound(context={}){
  const form=$('#outbound-form');form.reset();$('#outbound-error').textContent='';$('#outbound-counter').textContent='0 / 1000';
  const available=state.accounts.filter(a=>a.enabled&&a.state==='ready');
  $('#outbound-account').innerHTML=available.length?available.map(a=>`<option value="${a.id}">${esc(a.name)} · ${esc(a.nickname)}</option>`).join(''):'<option value="">请先在账号池登录并检测账号</option>';
  form.elements.note_id.value=context.note_id||'';form.elements.kind.value=context.comment_id?'reply':'comment';form.elements.comment_id.value=context.comment_id||'';
  $('#outbound-context').hidden=!context.note_id;
  $('#outbound-context').textContent=(context.title||context.note_id||'')+(context.reply_text?'\n回复：'+context.reply_text:'');
  $('#outbound-target').required=!context.note_id;
  $('#outbound-target-help').textContent=context.note_id?'已选择归档笔记，链接留空时使用所选账号已保存的访问链接。也可粘贴同一笔记的新链接。':'粘贴带笔记 ID 的完整链接，并保留 xsec_token。';
  outboundKindChanged();$('#outbound-dialog').showModal();
}
function renderOutboxDetail(item){
  outboxDetailId=item.id;
  const check=item.inspection;
  $('#outbound-detail').innerHTML=`<div>${outboxBadge(item.status)}</div><dl class="outbound-info"><dt>发布账号</dt><dd>${esc(item.account_name)}</dd><dt>发布方式</dt><dd>${item.kind==='reply'?'回复指定评论':'一级评论'}</dd><dt>目标笔记</dt><dd>${esc(check.note_title||item.note_title||item.note_id)}<br><a href="${esc(safeUrl(item.source_url))}" target="_blank" rel="noopener noreferrer">${esc(item.note_id)} ↗</a></dd>${item.comment_id?`<dt>回复目标</dt><dd>${esc(item.reply_to?item.reply_to.nickname+'：'+item.reply_to.content:item.comment_id)}<span class="cell-sub">评论 ID：${esc(item.comment_id)}</span></dd>`:''}<dt>创建时间</dt><dd>${date(item.created_at)}</dd>${item.result_comment_id?`<dt>评论 ID</dt><dd>${esc(item.result_comment_id)}</dd>`:''}</dl><p class="field-help">评论内容</p><div class="outbound-text">${esc(item.content)}</div><p role="status" id="outbound-status">${esc(item.message)}</p>${check.blocked?'<p class="field-help">上次检查已核对登录身份、笔记、内容及回复目标，发布请求已拦截。确认发送时会再次核对。</p>':''}<div class="dialog-footer">${item.status==='draft'?`<button class="button" data-outbox="cancel" data-id="${item.id}">取消草稿</button><button class="button" data-outbox="check" data-id="${item.id}">检查可发送</button><button class="button primary" data-outbox="send" data-id="${item.id}">确认发送${item.kind==='reply'?'回复':'评论'}</button>`:''}<button class="button" data-close="outbound-detail-dialog">关闭</button></div>`;
}
async function openOutboxDetail(id){renderOutboxDetail(await api('/outbox/'+id));if(!$('#outbound-detail-dialog').open)$('#outbound-detail-dialog').showModal();}
document.addEventListener('click',async event=>{
  const el=event.target.closest('[data-outbox]');if(!el)return;
  try{
    const action=el.dataset.outbox;
    if(action==='compose')return newOutbound({note_id:el.dataset.noteId,comment_id:el.dataset.commentId,title:el.dataset.title,reply_text:el.dataset.replyText});
    if(action==='detail')return await openOutboxDetail(el.dataset.id);
    if(outboxBusy)return;outboxBusy=true;
    $('#outbound-detail').querySelectorAll('[data-outbox]').forEach(button=>button.disabled=true);
    $('#outbound-status').textContent=action==='check'?'正在检查账号和目标，发送请求会被拦截…':action==='send'?'正在发送，请等待平台回执…':'正在取消草稿…';
    const result=await api(`/outbox/${el.dataset.id}/${action}`,{method:'POST'});
    renderOutboxDetail(result);toast(result.message);await refresh();
  }catch(e){toast(e.message);if($('#outbound-status'))$('#outbound-status').textContent=e.message;}
  finally{outboxBusy=false;$('#outbound-detail').querySelectorAll('[data-outbox]').forEach(button=>button.disabled=false);}
});
$('#outbound-kind').onchange=outboundKindChanged;
$('#outbound-content').oninput=()=>$('#outbound-counter').textContent=$('#outbound-content').value.length+' / 1000';
$('#outbound-form').onsubmit=async event=>{
  event.preventDefault();const form=event.target,button=form.querySelector('[type=submit]');button.disabled=true;$('#outbound-error').textContent='';
  try{
    const body={account_id:form.elements.account_id.value,kind:form.elements.kind.value,note_id:form.elements.note_id.value,target:form.elements.target.value,comment_id:form.elements.kind.value==='reply'?form.elements.comment_id.value.trim():'',content:form.elements.content.value,request_key:Workbench.requestKey()};
    const item=await api('/outbox',{method:'POST',body:JSON.stringify(body)});
    $('#outbound-dialog').close();state.outboxOffset=0;location.hash='outbox';renderOutboxDetail(item);$('#outbound-detail-dialog').showModal();await refresh();
  }catch(e){$('#outbound-error').textContent=e.message;}finally{button.disabled=false;}
};
