const $ = s => document.querySelector(s);
const esc = v => String(v ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const labels = {queued:'等待调度',running:'采集中',waiting:'等待账号',paused:'已暂停',succeeded:'已完成',partial:'部分完成',failed:'需处理',ready:'可用',needs_login:'需登录',unchecked:'待检测',verification:'需人工验证',error:'检测失败',unavailable:'浏览器未就绪',duplicate:'重复账号'};
const pages = {tasks:['采集任务','从关键词、博主主页或笔记链接开始，整理文案和评论。'],accounts:['小红书账号池','管理登录会话、请求间隔与账号状态。'],notes:['笔记与文案','保留标题、正文、图片地址和互动数据。'],comments:['评论库','查看一级评论和回复，按笔记或任务导出。'],outbox:['评论互动','向指定笔记发评论或回复，保留草稿和发送结果。'],messages:['私信','同步会话与消息，向指定用户发送文字私信。']};
const state = {page:'tasks',accounts:[],status:'all',taskOffset:0,notesOffset:0,commentsOffset:0,outboxOffset:0,notesTask:'',commentsTask:'',noteId:'',notesQ:'',commentsQ:'',busy:false,loginId:sessionStorage.getItem('xhs_login_id')||'',polling:false};
const badge = s => `<span class="badge ${esc(s)}">${esc(labels[s]||s)}</span>`;
const num = n => n===null || n===undefined ? '—' : Number(n).toLocaleString('zh-CN');
function date(n) { if(!n)return '—'; const value=Number(n); return Number.isFinite(value)?new Date(value*(value>1e11?1:1000)).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'}):String(n); }
function safeUrl(v) { try { const u=new URL(v); return ['https:','http:'].includes(u.protocol)?u.href:''; } catch { return ''; } }
let toastTimer;
function toast(text) { clearTimeout(toastTimer); $('#toast').textContent=text; $('#toast').hidden=false; toastTimer=setTimeout(()=>$('#toast').hidden=true,5000); }
async function api(path,options={}) {
  const response=await Workbench.request('/api/xhs'+path,{...options,headers:{'Content-Type':'application/json','X-Requested-With':'channels-console',...(sessionStorage.getItem('channels_admin_token')?{Authorization:'Bearer '+sessionStorage.getItem('channels_admin_token')}:{}),...options.headers}});
  if(response.status===401){if(!$('#auth-dialog').open)$('#auth-dialog').showModal();throw new Error('请输入工作台访问令牌');}
  if(!response.ok){const error=await response.json().catch(()=>({}));throw new Error(Array.isArray(error.detail)?error.detail.map(e=>e.msg).join('；'):error.detail||'请求失败');}
  return options.blob?response.blob():response.json();
}
function empty(title,text) { const action=['tasks','accounts'].includes(state.page)?`<button class="button" type="button" data-workbench-create>${state.page==='accounts'?'＋ 添加账号':'＋ 新建采集任务'}</button>`:'';return Workbench.empty(title,text,action); }
function pagination(selector,total,offset,key,size=30) { $(selector).innerHTML=total?`<span>共 ${num(total)} 条 · ${offset+1}–${Math.min(total,offset+size)}</span><button class="button" data-page-key="${key}" data-offset="${Math.max(0,offset-size)}" ${offset?'':'disabled'}>上一页</button><button class="button" data-page-key="${key}" data-offset="${offset+size}" ${offset+size>=total?'disabled':''}>下一页</button>`:''; }
function renderAccounts() {
  $('#account-list').innerHTML=state.accounts.length?state.accounts.map(a=>`<article class="panel node-card"><div class="node-card-heading"><span class="node-icon">红</span><div><h3>${esc(a.name)}</h3><span class="cell-sub">${esc(a.nickname||'尚未验证身份')}</span></div>${badge(a.state)}</div><dl class="node-details"><dt>会话</dt><dd>${a.has_session?'已加密保存':'等待登录'}</dd><dt>账号状态</dt><dd>${a.enabled?'已启用':'已停用'} · ${a.busy?'正在使用':'空闲'}</dd><dt>请求间隔</dt><dd>${a.interval} 秒</dd><dt>最近检测</dt><dd>${date(a.checked_at)}</dd></dl><p class="node-message">${esc(a.error||'使用本机登录插件获取 Cookie，保存后点击检测确认状态。')}</p><div class="node-actions"><button class="button small-button" data-action="browser-login" data-id="${a.id}" ${a.busy?'disabled':''}>获取 Cookie</button><button class="button small-button" data-action="check" data-id="${a.id}" ${a.busy?'disabled':''}>检测</button><button class="button small-button" data-action="edit-account" data-id="${a.id}" ${a.busy?'disabled':''}>编辑</button><button class="button small-button" data-action="toggle" data-id="${a.id}" ${a.busy?'disabled':''}>${a.enabled?'停用':'启用'}</button></div></article>`).join(''):empty('添加第一个小红书账号','填写账号名称，点击“保存并获取 Cookie”，在你自己的浏览器中完成登录即可。');
}
async function renderTasks() {
  const result=await api(`/tasks?status=${state.status}&offset=${state.taskOffset}&limit=30`);
  $('#task-list').innerHTML=result.items.length?`<div class="table-wrap"><table><thead><tr><th>采集范围</th><th>状态</th><th>结果</th><th>运行情况</th><th>操作</th></tr></thead><tbody>${result.items.map(t=>`<tr><td><span class="cell-title">${esc({keyword:'关键词',creator:'博主作品',url:'笔记链接'}[t.kind])}</span><span class="cell-sub target-text" title="${esc(t.target)}">${esc(t.target)}</span></td><td>${badge(t.status)}</td><td>${t.notes} 条笔记<br><span class="cell-sub">${t.comments} 条评论</span></td><td><span class="target-text" title="${esc(t.reason)}">${esc(t.reason)}</span><span class="cell-sub">${date(t.created_at)}</span></td><td><div class="row-actions">${['queued','running','waiting'].includes(t.status)?`<button data-action="pause" data-id="${t.id}">暂停</button>`:''}${t.status==='paused'?`<button data-action="resume" data-id="${t.id}">继续</button>`:''}${t.status==='failed'?`<button data-action="retry" data-id="${t.id}">重试</button>`:''}<button data-action="task-notes" data-id="${t.id}">结果</button><button data-action="task-logs" data-id="${t.id}">记录</button></div></td></tr>`).join('')}</tbody></table></div>`:empty('还没有这类采集任务','接入小红书账号后，创建关键词、博主或笔记链接任务。');
  pagination('#task-pagination',result.total,state.taskOffset,'taskOffset');
}
function contentParams(kind) { return new URLSearchParams({q:state[kind+'Q'],task_id:state[kind+'Task'],...(kind==='comments'?{note_id:state.noteId}:{}),offset:state[kind+'Offset'],limit:30}); }
async function renderContent(kind) {
  const result=await api(`/content/${kind}?${contentParams(kind)}`);
  $(`#${kind}-clear`).hidden=!(state[kind+'Task'] || kind==='comments' && state.noteId);
  if(kind==='notes') $('#note-list').innerHTML=result.items.length?result.items.map(n=>`<article class="panel video-card"><div class="cover">${safeUrl(n.cover)?`<img src="${esc(n.cover)}" alt="笔记封面" loading="lazy" referrerpolicy="no-referrer">`:'▷'}</div><div class="video-body"><span class="cell-sub">${n.type==='video'?'视频笔记':'图文笔记'} · ${esc(n.author)}</span><h3>${esc(n.title||'未提供标题')}</h3><p class="note-description">${esc(n.description)}</p><div class="video-meta"><span>点赞 ${num(n.likes)}</span><span>评论 ${num(n.comment_count)}</span><span>收藏 ${num(n.collected_count)}</span></div><p class="note-images">${n.images.length} 张图片 · ${date(n.published_at)}</p><div class="video-actions"><button class="button small-button" data-action="note-comments" data-id="${n.id}">查看评论</button><button class="button small-button" data-outbox="compose" data-note-id="${n.id}" data-title="${esc(n.title)}">发评论</button><a class="text-link" href="${esc(safeUrl(n.source_url))}" target="_blank" rel="noopener noreferrer">原笔记 ↗</a>${n.download_state==='saved'?`<button class="text-link" data-action="file" data-id="${n.id}">保存视频</button>`:n.download_state==='failed'?`<span class="cell-sub" title="${esc(n.download_error)}">下载失败</span>`:''}</div></div></article>`).join(''):empty('笔记资料库还是空的','采集到的笔记、文案与图片地址会出现在这里。');
  else $('#comment-list').innerHTML=result.items.length?`<div class="table-wrap"><table><thead><tr><th>评论者</th><th>评论内容</th><th>点赞</th><th>笔记 ID</th><th>时间</th><th>操作</th></tr></thead><tbody>${result.items.map(c=>`<tr><td>${esc(c.nickname)}</td><td class="comment-content">${c.root_id?'<span class="reply-label">回复</span>':''}${esc(c.content)}${c.images.length?`<div class="comment-images">${c.images.filter(safeUrl).map(url=>`<a href="${esc(url)}" target="_blank" rel="noopener noreferrer"><img src="${esc(url)}" loading="lazy" referrerpolicy="no-referrer" alt="评论图片"></a>`).join('')}</div>`:''}</td><td>${num(c.likes)}</td><td>${esc(c.note_id)}</td><td>${date(c.published_at)}</td><td><button class="text-link" data-outbox="compose" data-note-id="${esc(c.note_id)}" data-comment-id="${esc(c.id)}" data-reply-text="${esc(c.nickname+': '+c.content)}">回复</button></td></tr>`).join('')}</tbody></table></div>`:empty('暂无评论','创建任务时设置评论数量，即可同时采集评论和回复。');
  pagination(kind==='notes'?'#note-pagination':'#comment-pagination',result.total,state[kind+'Offset'],kind+'Offset');
}
let refreshPending=false;
async function refresh() {
  if(state.busy){refreshPending=true;return;}state.busy=true;
  try {
    const [summary,accounts]=await Promise.all([api('/overview'),api('/accounts')]);state.accounts=accounts;
    $('#stats').innerHTML=[['归档笔记',summary.notes,'图文与视频'],['采集评论',summary.comments,'包含一级评论与回复'],['采集任务',summary.tasks,'进度持久保存'],['可用账号',summary.ready_accounts,`共 ${summary.accounts} 个账号`]].map(([label,value,meta],index)=>`<div class="stat"><div class="stat-top"><span>${label}</span><span class="stat-icon" aria-hidden="true">${['▷','▤','☷','▦'][index]}</span></div><div class="stat-value">${num(value)}</div><div class="stat-meta">${esc(meta)}</div></div>`).join('');
    if(state.page==='accounts')renderAccounts();else if(state.page==='tasks')await renderTasks();else if(state.page==='outbox')await renderOutbox();else if(state.page==='messages')await renderMessages();else await renderContent(state.page);
    $('#updated-at').textContent='最近更新 '+new Date().toLocaleTimeString('zh-CN',{timeZone:'Asia/Shanghai'});
  }catch(e){if(!$('#auth-dialog').open)toast(e.message);}finally{state.busy=false;if(refreshPending){refreshPending=false;queueMicrotask(refresh);}}
}
function route() {const key=location.hash.slice(1)||'tasks';state.page=pages[key]?key:'tasks';document.querySelectorAll('.page').forEach(p=>p.hidden=p.id!==state.page+'-page');document.querySelectorAll('[data-page]').forEach(a=>a.classList.toggle('active',a.dataset.page===state.page));$('#page-title').textContent=$('#breadcrumb').textContent=pages[state.page][0];$('#page-description').textContent=pages[state.page][1];$('#main-create').textContent=state.page==='accounts'?'＋ 添加小红书账号':state.page==='outbox'?'＋ 写评论 / 回复':state.page==='messages'?'＋ 写私信':'＋ 新建采集任务';refresh();}
function editAccount(id='') {const form=$('#account-form');form.reset();form.elements.id.value=id;$('#cookie-import').open=false;$('#account-error').textContent='';$('#account-title').textContent=id?'编辑小红书账号':'添加小红书账号';$('#account-submit').textContent=id?'保存修改':'保存并获取 Cookie';$('#account-submit').value=id?'save':'login';$('#account-save-only').hidden=!!id;const a=state.accounts.find(a=>a.id===id);if(a){form.elements.name.value=a.name;form.elements.interval.value=a.interval;}$('#account-dialog').showModal();}
function changeKind() {const kind=$('#task-kind').value;$('#target-label').textContent={keyword:'搜索关键词',creator:'博主主页链接',url:'笔记分享链接'}[kind];$('#task-target').placeholder={keyword:'例如：城市漫游',creator:'https://www.xiaohongshu.com/user/profile/...',url:'粘贴小红书分享文案或完整笔记链接（保留 xsec_token）'}[kind];$('#max-notes').disabled=kind==='url';}
function newTask() {$('#task-form').reset();$('#task-error').textContent='';$('#task-account').innerHTML='<option value="">自动选择可用账号</option>'+state.accounts.filter(a=>a.enabled).map(a=>`<option value="${a.id}">${esc(a.name)} · ${esc(labels[a.state]||a.state)}</option>`).join('');changeKind();$('#task-dialog').showModal();}
async function download(path,name) {const blob=await api(path,{blob:true});const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
function renderLogin(result) {
  const pending=result.status==='pending', assisted=result.mode==='browser';
  $('#login-title').textContent=assisted?'浏览器辅助登录':'扫码登录小红书';
  $('#qr-image').hidden=assisted||!$('#qr-image').getAttribute('src');
  $('#qr-message').textContent=$('#login-banner-message').textContent=result.message;
  $('#login-help').textContent=assisted?'浏览器窗口在工作台所在电脑打开。请在 10 分钟内手动登录并完成验证；成功后自动加密保存 Cookie 和浏览器存储，随后关闭登录窗口。也可点击“检测并保存”。':'用小红书 App 扫码并确认。关闭弹窗后，本次登录仍会在有效期内等待确认。';
  $('#login-controls').hidden=!pending;
  $('#login-banner').hidden=!pending;
  state.loginId=pending?result.id:'';
  if(pending)sessionStorage.setItem('xhs_login_id',result.id);else sessionStorage.removeItem('xhs_login_id');
}
async function beginLogin(id,mode='browser') {
  if(mode==='browser')return WorkbenchLogin.start('xhs',id);
  toast(mode==='browser'?'正在打开登录浏览器…':'正在加载登录二维码…');
  const result=await api(`/accounts/${id}/${mode==='browser'?'browser-login':'login'}`,{method:'POST'});
  if(result.qr)$('#qr-image').src=result.qr;else $('#qr-image').removeAttribute('src');
  renderLogin(result);if(!$('#qr-dialog').open)$('#qr-dialog').showModal();
}
async function pollLogin() {if(!state.loginId||state.polling)return;state.polling=true;try{const result=await api('/logins/'+state.loginId);renderLogin(result);if(result.status!=='pending'){toast(result.message);await refresh();}}catch(e){state.loginId='';sessionStorage.removeItem('xhs_login_id');$('#qr-message').textContent=e.message;$('#login-controls').hidden=true;$('#login-banner').hidden=true;}finally{state.polling=false;}}
document.addEventListener('click',async event=>{
  const close=event.target.closest('[data-close]');if(close){$('#'+close.dataset.close).close();return;}
  const pager=event.target.closest('[data-page-key]');if(pager){state[pager.dataset.pageKey]=Number(pager.dataset.offset);refresh();return;}
  const exporter=event.target.closest('[data-export]');if(exporter){const kind=exporter.dataset.export;try{await download(`/export/${kind}?${contentParams(kind)}`,`xhs-${kind}.csv`);}catch(e){toast(e.message);}return;}
  const el=event.target.closest('[data-action]');if(!el)return;const {action,id}=el.dataset;
  try {
    if(action==='edit-account')return editAccount(id);
    if(action==='task-notes'){state.notesQ='';$('#note-search input[name=q]').value='';state.notesTask=id;state.commentsTask=id;state.notesOffset=0;location.hash='notes';await renderContent('notes');return;}
    if(action==='note-comments'){state.commentsQ='';$('#comment-search input[name=q]').value='';state.noteId=id;state.commentsTask='';state.commentsOffset=0;location.hash='comments';await renderContent('comments');return;}
    if(action==='task-logs'){const t=await api('/tasks/'+id);$('#task-detail').innerHTML=`<div class="detail-summary">${badge(t.status)}<p>${esc(t.reason)}</p><p>${t.notes} 条笔记 · ${t.comments} 条评论</p><button class="button" data-action="task-comments" data-id="${t.id}">查看任务评论</button></div>`+t.logs.map(l=>`<div class="log-row"><span class="log-time">${date(l.created_at)}</span><span>${esc(l.message)}</span></div>`).join('');$('#detail-dialog').showModal();return;}
    if(action==='task-comments'){state.commentsQ='';$('#comment-search input[name=q]').value='';state.commentsTask=id;state.noteId='';state.commentsOffset=0;$('#detail-dialog').close();location.hash='comments';await renderContent('comments');return;}
    if(action==='file')return await download(`/notes/${id}/file`,id+'.mp4');
    el.disabled=true;
    if(action==='login'||action==='browser-login')await beginLogin(id,action==='login'?'qrcode':'browser');
    if(action==='confirm-login'||action==='cancel-login'){if(!state.loginId)return;const result=await api(`/logins/${state.loginId}/${action==='confirm-login'?'confirm':'cancel'}`,{method:'POST'});renderLogin(result);}
    if(action==='check'){const result=await api(`/accounts/${id}/check`,{method:'POST'});toast(result.state==='ready'?'账号已就绪':result.error);}
    if(action==='toggle'){const account=state.accounts.find(a=>a.id===id);await api(`/accounts/${id}`,{method:'PATCH',body:JSON.stringify({enabled:!account.enabled})});}
    if(['pause','resume','retry'].includes(action))await api(`/tasks/${id}/${action}`,{method:'POST'});
    await refresh();
  }catch(e){toast(e.message);}finally{el.disabled=false;}
});
$('#account-form').onsubmit=async event=>{event.preventDefault();const f=event.target,buttons=f.querySelectorAll('[type=submit]'),login=event.submitter?.value==='login'&&!f.elements.cookies.value.trim();buttons.forEach(b=>b.disabled=true);$('#account-error').textContent='';let saved;try{const id=f.elements.id.value;saved=await api('/accounts'+(id?'/'+id:''),{method:id?'PATCH':'POST',body:JSON.stringify({name:f.elements.name.value,cookies:f.elements.cookies.value,interval:Number(f.elements.interval.value)})});f.elements.cookies.value='';$('#account-dialog').close();location.hash='accounts';await refresh();if(login){await beginLogin(saved.id);await refresh();}}catch(e){if(saved)toast(e.message);else $('#account-error').textContent=e.message;}finally{buttons.forEach(b=>b.disabled=false);}};
$('#task-form').onsubmit=async event=>{event.preventDefault();const f=event.target,b=f.querySelector('[type=submit]');b.disabled=true;$('#task-error').textContent='';try{await api('/tasks',{method:'POST',body:JSON.stringify({kind:f.elements.kind.value,target:f.elements.target.value,account_id:f.elements.account_id.value||null,max_notes:f.elements.kind.value==='url'?1:Number(f.elements.max_notes.value),max_comments:Number(f.elements.max_comments.value),replies:f.elements.replies.checked,download:f.elements.download.checked})});$('#task-dialog').close();toast('采集任务已创建');state.taskOffset=0;location.hash='tasks';await refresh();}catch(e){$('#task-error').textContent=e.message;}finally{b.disabled=false;}};
$('#task-kind').onchange=changeKind;
$('#main-create').onclick=()=>state.page==='accounts'?editAccount():state.page==='outbox'?newOutbound():state.page==='messages'?newDM():newTask();
$('#refresh').onclick=refresh;
$('#open-login-progress').onclick=()=>{if(!$('#qr-dialog').open)$('#qr-dialog').showModal();};
$('#task-tabs').onclick=event=>{const b=event.target.closest('[data-status]');if(!b)return;state.status=b.dataset.status;state.taskOffset=0;$('#task-tabs').querySelectorAll('button').forEach(e=>e.classList.toggle('selected',e===b));refresh();};
for(const kind of ['notes','comments']){$(kind==='notes'?'#note-search':'#comment-search').onsubmit=event=>{event.preventDefault();state[kind+'Q']=event.target.elements.q.value;state[kind+'Offset']=0;refresh();};$(`#${kind}-clear`).onclick=()=>{state[kind+'Task']='';state[kind+'Offset']=0;if(kind==='comments')state.noteId='';refresh();};}
$('#auth-form').onsubmit=event=>{event.preventDefault();$('#auth-error').textContent='';sessionStorage.setItem('channels_admin_token',$('#admin-token').value);$('#admin-token').value='';$('#auth-dialog').close();refresh();};
document.addEventListener('workbench:refresh',refresh);
window.addEventListener('hashchange',route);route();pollLogin();setInterval(()=>{if(Workbench.autoRefresh())refresh();},7000);setInterval(pollLogin,2500);
