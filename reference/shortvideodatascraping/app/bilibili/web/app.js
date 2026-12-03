'use strict';
const $ = s => document.querySelector(s);
const escapeHtml = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const labels = {disabled:'已停用',queued:'等待调度',running:'采集中',waiting:'等待账号 / 重试',paused:'已暂停',succeeded:'已完成',partial:'部分完成',failed:'需处理',needs_login:'需登录',unchecked:'待检测',ready:'可用',blocked:'访问受限',error:'检测失败',duplicate:'重复账号'};
const queries = {videos:'',comments:''};
const descriptions = {overview:'从账号接入到内容归档，查看采集进度与结果。',tasks:'按关键词、UP 主主页或视频链接创建任务，随时暂停与继续。',accounts:'扫码登录后加密保存会话，管理账号身份、状态与请求间隔。',videos:'检索标题、简介和互动数据，查看评论并导出结果。',comments:'查看一级评论与楼中楼回复，按任务或视频筛选并导出。'};
const titles = {overview:'工作概览',tasks:'采集任务',videos:'视频与文案',comments:'评论库',accounts:'账号池'};
let current = 'overview', offset = 0, query = '', statusFilter = 'all', taskFilter = '', videoFilter = '', loginId = '', loginTimer, renderId = 0;
const time = v => v ? new Date(typeof v === 'number' ? v*1000 : v).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'}) : '—';
const badge = status => `<span class="badge ${escapeHtml(status)}">${escapeHtml(labels[status] || status)}</span>`;
const num = n => n == null ? '—' : Number(n).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'});
function toast(value) { $('#toast').textContent = value; $('#toast').hidden = false; clearTimeout(toast.timer); toast.timer = setTimeout(() => $('#toast').hidden = true, 4500); }
async function api(path, body, method) {
  const token = sessionStorage.getItem('channels_admin_token') || '';
  const response = await Workbench.request('/api/bilibili' + path, {method: method || (body === undefined ? 'GET' : 'POST'), headers:{'Content-Type':'application/json','X-Requested-With':'channels-console', ...(token ? {'Authorization':'Bearer ' + token} : {})}, ...(body === undefined ? {} : {body:JSON.stringify(body)})});
  if (!response.ok) { const result = await response.json().catch(() => ({})); throw new Error(Array.isArray(result.detail)?result.detail.map(item=>item.msg).join('；'):typeof result.detail==='string'?result.detail:'请求失败，请检查输入或稍后重试'); }
  return response.json();
}
function empty(title, help) { const action=['accounts','tasks'].includes(current)?`<button class="button" type="button" data-workbench-create>${current==='accounts'?'＋ 添加账号':'＋ 新建采集任务'}</button>`:'';return Workbench.empty(title,help,action); }
function pager(total, limit) { return `<div class="pagination"><span>共 ${num(total)} 条 · ${total ? offset+1 : 0}–${Math.min(offset+limit,total)}</span><button class="button" data-page="${Math.max(0,offset-limit)}" ${!offset?'disabled':''}>上一页</button><button class="button" data-page="${offset+limit}" ${offset+limit>=total?'disabled':''}>下一页</button></div>`; }
function taskTable(items) { return `<div class="table-wrap"><table><thead><tr><th>采集目标</th><th>状态</th><th>视频 / 评论</th><th>创建时间</th><th>操作</th></tr></thead><tbody>${items.map(t => `<tr><td class="target"><b>${escapeHtml(t.target)}</b><div class="sub">${({keyword:'关键词',creator:'UP 主',url:'指定视频'})[t.kind]}</div></td><td>${badge(t.status)}<div class="sub">${escapeHtml(t.reason)}</div></td><td>${num(t.videos)} / ${num(t.comments)}</td><td>${time(t.created_at)}</td><td><div class="row-actions"><button class="button" data-detail="${t.id}">记录</button><button class="button" data-results="${t.id}">结果</button>${['queued','running','waiting'].includes(t.status)?`<button class="button" data-task="${t.id}" data-action="pause">暂停</button>`:''}${t.status==='paused'?`<button class="button" data-task="${t.id}" data-action="resume">恢复</button>`:''}${t.status==='failed'?`<button class="button" data-task="${t.id}" data-action="retry">重试</button>`:''}</div></td></tr>`).join('')}</tbody></table></div>`; }
async function render() {
  const id = ++renderId;
  const summary = await api('/overview');
  if (id !== renderId) return;
  $('#stats').innerHTML = [['已归档视频',summary.videos,'标题 · 简介 · 互动计数','▷'],['已采集评论',summary.comments,'包含一级评论与回复','▤'],['采集任务',summary.tasks,`${summary.active_tasks} 个任务等待或执行中`,'☷'],['可用账号',summary.ready_accounts,`共 ${summary.accounts} 个账号`,'▦']].map(v=>`<div class="stat"><div class="stat-top">${v[0]}<span class="stat-icon" aria-hidden="true">${v[3]}</span></div><div class="stat-value">${num(v[1])}</div><div class="stat-meta">${v[2]}</div></div>`).join('');
  $('#page-title').textContent = $('#breadcrumb').textContent = titles[current];
  $('#page-description').textContent = descriptions[current];
  $('#new-task').textContent = current==='accounts'?'＋ 添加 B 站账号':'＋ 新建采集任务';
  document.querySelectorAll('nav a').forEach(a=>a.classList.toggle('active',a.hash==='#'+current));
  let html = '';
  if(current === 'overview') {
    const tasks = await api('/tasks?limit=5');
    html = `<div class="connection-banner"><span class="connection-icon" aria-hidden="true">${summary.ready_accounts ? '◉' : '◇'}</span><div><strong>${summary.ready_accounts ? '账号已就绪，可以开始采集' : '连接哔哩哔哩，开始内容采集'}</strong><p>添加账号并使用哔哩哔哩 App 扫码，按关键词、UP 主主页或视频链接创建任务。</p></div><button class="button" data-goto="accounts">管理账号池 →</button></div><div class="section-heading"><div><h2>最近的采集任务</h2><p>任务进度、账号分配与采集结果，一处查看。</p></div><button class="button" data-goto="tasks">查看全部 →</button></div>${tasks.items.length?taskTable(tasks.items):empty('还没有采集任务','点击右上角“新建采集任务”，开始整理 B 站内容。')}`;
  } else if(current === 'accounts') {
    const accounts = await api('/accounts');
    html = `<div class="info-box">使用本机登录插件获取 B 站 Cookie，登录会话会加密保存到工作台。也可使用 App 扫码或手动导入。</div>${accounts.length?`<div class="node-grid">${accounts.map(a=>`<div class="panel node-card account-card"><div class="node-card-heading"><span class="node-icon">哔</span><div><h3>${escapeHtml(a.name)}</h3><span class="cell-sub">${escapeHtml(a.nickname || '尚未验证身份')}</span></div>${badge(a.enabled?a.state:'disabled')}</div><dl class="node-details"><dt>会话</dt><dd>${a.has_session?'已加密保存':'等待登录'}</dd><dt>账号 UID</dt><dd>${escapeHtml(a.user_id || '待验证')}</dd><dt>账号状态</dt><dd>${a.enabled?'已启用':'已停用'} · ${a.busy?'正在使用':'空闲'}</dd><dt>请求间隔</dt><dd>${a.interval} 秒</dd><dt>最近检测</dt><dd>${time(a.checked_at)}</dd></dl><p class="node-message">${escapeHtml(a.error || '使用哔哩哔哩 App 扫码后，点击检测确认账号状态。')}</p><div class="node-actions"><button class="button small-button" data-cookie-login="${a.id}" ${a.busy?'disabled':''}>获取 Cookie</button><button class="button small-button" data-login="${a.id}" ${a.busy?'disabled':''}>扫码登录</button><button class="button small-button" data-check="${a.id}" ${a.busy?'disabled':''}>检测账号</button><button class="button small-button" data-edit-account="${a.id}" ${a.busy?'disabled':''}>编辑</button><button class="button small-button" data-enable="${a.id}" data-value="${!a.enabled}" ${a.busy?'disabled':''}>${a.enabled?'停用':'启用'}</button></div></div>`).join('')}</div>`:empty('还没有 B 站账号','添加账号后点击获取 Cookie，在你自己的浏览器完成登录。')}`;
  } else if(current === 'tasks') {
    const result = await api(`/tasks?status=${statusFilter}&offset=${offset}&limit=30`);
    html = `<div class="toolbar"><div class="tabs" id="task-tabs">${Object.entries({all:'全部任务',active:'进行中',succeeded:'已完成',partial:'部分完成',failed:'需处理',paused:'已暂停'}).map(([key,label])=>`<button type="button" data-status="${key}" class="${key===statusFilter?'selected':''}">${label}</button>`).join('')}</div></div>${result.items.length?taskTable(result.items):empty('暂无任务','当前筛选条件下没有任务。')}${pager(result.total,30)}`;
  } else {
    const params = new URLSearchParams({q:query,task_id:taskFilter,video_id:current==='comments'?videoFilter:'',offset,limit:30});
    const result = await api(`/content/${current}?${params}`);
    html = `<form class="toolbar search-toolbar" id="search"><input aria-label="搜索内容" name="q" placeholder="搜索${current==='videos'?'标题或简介':'评论内容'}" value="${escapeHtml(query)}"><button class="button">搜索</button><button class="button" type="button" data-export>导出 CSV</button>${taskFilter||videoFilter?'<button class="button" type="button" data-clear-filter>清除结果筛选</button>':''}</form>`;
    if(!result.items.length) html += empty('还没有符合条件的数据','任务完成采集步骤后，结果会显示在这里。');
    else if(current==='videos') html += `<div class="video-grid">${result.items.map(v=>`<article class="panel video-card">${v.cover?`<img class="cover" loading="lazy" referrerpolicy="no-referrer" src="${escapeHtml(v.cover)}" alt="">`:''}<div class="video-body"><h3><a href="${escapeHtml(v.source_url)}" target="_blank" rel="noreferrer">${escapeHtml(v.title)}</a></h3><p>${escapeHtml(v.author)} · ${escapeHtml(v.id)}</p><div class="description">${escapeHtml(v.description || '平台未返回简介')}</div><div class="meta"><span>播放 ${num(v.views)}</span><span>点赞 ${num(v.likes)}</span><span>评论 ${num(v.comment_count)}</span><span>收藏 ${num(v.favorites)}</span></div><div class="row-actions"><button class="button" data-comments="${v.id}">查看评论</button>${v.download_state==='saved'?`<button class="button" data-file="${v.id}">下载 MP4</button>`:''}</div>${v.download_error?`<p>${escapeHtml(v.download_error)}</p>`:''}</div></article>`).join('')}</div>`;
    else html += result.items.map(c=>`<article class="panel comment ${c.root_id?'reply':''}"><b>${escapeHtml(c.nickname || '未知用户')}</b> <span class="sub">${c.root_id?'楼中楼回复':'一级评论'} · ${escapeHtml(c.video_id)}</span><div class="body">${escapeHtml(c.content)}</div>${c.images.map(u=>`<img src="${escapeHtml(u)}" referrerpolicy="no-referrer" loading="lazy" alt="评论图片">`).join('')}<div class="sub">${time(c.published_at)} · 点赞 ${num(c.likes)} · ID ${escapeHtml(c.id)}${c.parent_id?' · 回复 '+escapeHtml(c.parent_id):''}</div></article>`).join('');
    html += pager(result.total,30);
  }
  if(id===renderId){Workbench.render($('#view'),html,current);$('#updated-at').textContent='最近更新 '+new Date().toLocaleTimeString('zh-CN',{timeZone:'Asia/Shanghai'});}
}
function refresh() { return render().catch(e=>toast(e.message)); }
function route() { current = location.hash.slice(1); if(!titles[current]) current='overview'; query=queries[current]||'';offset=0; refresh(); }
async function startLogin(accountId) {
  const result = await api(`/accounts/${accountId}/login`,{}); loginId=result.id;
  $('#qr-image').src=result.qr; $('#qr-status').textContent=result.message; $('#qr-dialog').showModal();
  clearTimeout(loginTimer);
  const poll = async()=>{ if(!loginId)return; try { const state=await api(`/logins/${loginId}`); $('#qr-status').textContent=state.message; if(state.status!=='pending'){loginId='';if(state.status==='succeeded'){toast(state.message);$('#qr-dialog').close();refresh();}return;} loginTimer=setTimeout(poll,2000); }catch(e){toast(e.message);loginTimer=setTimeout(poll,4000);} }; poll();
}
async function cancelLogin(){clearTimeout(loginTimer);const id=loginId;loginId='';if(id)await api(`/logins/${id}/cancel`,{});$('#qr-dialog').close();refresh();}
async function download(path, filename){const response=await Workbench.request('/api/bilibili'+path,{headers:{Authorization:'Bearer '+(sessionStorage.getItem('channels_admin_token')||'')}});if(!response.ok)throw new Error('导出或下载失败，请检查访问令牌和文件状态');const url=URL.createObjectURL(await response.blob());const link=document.createElement('a');link.href=url;link.download=filename;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
document.addEventListener('click',async e=>{
  const b=e.target.closest('button');if(!b)return;
  try{
    if(b.hasAttribute('data-close'))b.closest('dialog').close();
    if(b.dataset.goto)location.hash=b.dataset.goto;
    if(b.id==='new-task'){if(current==='accounts')openAccount();else await openTask();}
    if(b.hasAttribute('data-add-account'))openAccount();
    if(b.dataset.editAccount){const a=(await api('/accounts')).find(x=>x.id===b.dataset.editAccount);$('#account-form').reset();$('#account-error').textContent='';$('#account-dialog h2').textContent='编辑 B 站账号';for(const key of ['id','name','interval'])$(`#account-form [name=${key}]`).value=a[key];$('#account-dialog').showModal();}
    if(b.dataset.cookieLogin)await WorkbenchLogin.start('bilibili',b.dataset.cookieLogin);
    if(b.dataset.login)await startLogin(b.dataset.login);
    if(b.dataset.check){b.disabled=true;const r=await api(`/accounts/${b.dataset.check}/check`,{});toast(r.error||'账号检测通过');refresh();}
    if(b.dataset.enable){await api('/accounts/'+b.dataset.enable,{enabled:b.dataset.value==='true'},'PATCH');refresh();}
    if(b.dataset.task){await api(`/tasks/${b.dataset.task}/${b.dataset.action}`,{});refresh();}
    if(b.dataset.detail){const r=await api('/tasks/'+b.dataset.detail);$('#task-detail').innerHTML=`<p>${escapeHtml(r.target)} · ${escapeHtml(r.reason)}</p>`+r.logs.map(l=>`<div class="log"><small>${time(l.created_at)}</small>${escapeHtml(l.message)}</div>`).join('');$('#detail-dialog').showModal();}
    if(b.dataset.results){taskFilter=b.dataset.results;videoFilter='';queries.videos='';query='';location.hash='videos';if(current==='videos')refresh();}
    if(b.dataset.comments){videoFilter=b.dataset.comments;queries.comments='';query='';location.hash='comments';if(current==='comments')refresh();}
    if(b.dataset.page!==undefined){offset=Number(b.dataset.page);refresh();}
    if(b.hasAttribute('data-clear-filter')){taskFilter='';videoFilter='';offset=0;refresh();}
    if(b.hasAttribute('data-refresh'))refresh();
    if(b.dataset.status){statusFilter=b.dataset.status;offset=0;refresh();}
    if(b.hasAttribute('data-export'))await download(`/export/${current}?`+new URLSearchParams({q:query,task_id:taskFilter,video_id:videoFilter}),`bilibili-${current}.csv`);
    if(b.dataset.file)await download(`/videos/${b.dataset.file}/file`,b.dataset.file+'.mp4');
    if(b.id==='cancel-login')await cancelLogin();
  }catch(error){toast(error.message);}finally{b.disabled=false;}
});
function changeKind(){const kind=$('#task-kind').value;$('#target-label').textContent={keyword:'搜索关键词',creator:'UP 主主页 / UID',url:'视频链接 / BV 号 / AV 号'}[kind];$('#task-target').placeholder={keyword:'例如：城市漫游',creator:'粘贴 UP 主主页链接或数字 UID',url:'粘贴视频分享链接、BV 号或 AV 号'}[kind];$('#max-videos').disabled=kind==='url';}
function openAccount(){const form=$('#account-form');form.reset();form.elements.id.value='';$('#account-error').textContent='';$('#account-dialog h2').textContent='添加 B 站账号';$('#account-dialog').showModal();}
async function openTask(){const accounts=await api('/accounts');$('#task-form').reset();$('#task-error').textContent='';$('#task-form select[name=account_id]').innerHTML='<option value="">自动选择可用账号</option>'+accounts.filter(a=>a.enabled).map(a=>`<option value="${a.id}">${escapeHtml(a.name)} · ${escapeHtml(labels[a.state]||a.state)}</option>`).join('');changeKind();$('#task-dialog').showModal();}
$('#task-kind').addEventListener('change',changeKind);
$('#task-form').addEventListener('submit',async e=>{e.preventDefault();const f=e.target;const body=Object.fromEntries(new FormData(f));for(const key of ['max_videos','max_comments'])body[key]=Number(body[key]);if(body.kind==='url')body.max_videos=1;body.replies=f.replies.checked;body.download=f.download.checked;body.account_id=body.account_id||null;const b=f.querySelector('.primary');b.disabled=true;$('#task-error').textContent='';try{await api('/tasks',body);$('#task-dialog').close();toast('采集任务已创建');location.hash='tasks';refresh();}catch(error){$('#task-error').textContent=error.message;}finally{b.disabled=false;}});
$('#account-form').addEventListener('submit',async e=>{e.preventDefault();const form=e.target,data=Object.fromEntries(new FormData(form));const id=data.id;delete data.id;data.interval=Number(data.interval);const buttons=form.querySelectorAll('button:not([type="button"])');buttons.forEach(b=>b.disabled=true);$('#account-error').textContent='';let saved;try{saved=await api('/accounts'+(id?'/'+id:''),data,id?'PATCH':'POST');form.elements.cookies.value='';$('#account-dialog').close();toast('账号已保存');if(e.submitter?.value==='login'&&!data.cookies.trim())await WorkbenchLogin.start('bilibili',saved.id);refresh();}catch(error){if(saved)toast(error.message);else $('#account-error').textContent=error.message;}finally{buttons.forEach(b=>b.disabled=false);}});
$('#auth-form').addEventListener('submit',e=>{e.preventDefault();$('#auth-error').textContent='';sessionStorage.setItem('channels_admin_token',$('#admin-token').value);$('#admin-token').value='';$('#auth-dialog').close();refresh();});
$('#view').addEventListener('submit',e=>{if(e.target.id==='search'){e.preventDefault();query=new FormData(e.target).get('q');queries[current]=query;offset=0;refresh();}});
$('#view').addEventListener('change',e=>{if(e.target.id==='task-status'){statusFilter=e.target.value;offset=0;refresh();}});
$('#qr-dialog').addEventListener('cancel',e=>{e.preventDefault();cancelLogin().catch(e=>toast(e.message));});
document.addEventListener('workbench:refresh',refresh);
window.addEventListener('hashchange',route);route();setInterval(()=>{if(Workbench.autoRefresh()&&['overview','tasks'].includes(current))refresh();},7000);
