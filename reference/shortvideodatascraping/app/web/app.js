const $ = (selector) => document.querySelector(selector);
const esc = (value) => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const labels = {queued:'等待调度',running:'采集中',waiting:'等待连接',paused:'已暂停',succeeded:'已完成',failed:'需处理',partial:'部分完成',ready:'可用',offline:'离线',unchecked:'待检测',waiting_client:'等待微信',multiple_sessions:'多个页面',disabled:'已停用'};
const kinds = {keyword:'关键词',creator:'博主作品',url:'视频链接'};
const titles = {overview:['让每一次采集都有迹可循','从一个关键词或链接开始，把视频、文案和评论留在自己的资料库。'],tasks:['采集任务','管理采集范围，追踪执行进度，随时暂停或从断点继续。'],nodes:['账号池','把每一个微信会话接入工作台，统一调度各个采集节点。'],videos:['视频与文案','从内容中发现线索，保留视频信息、原始文案与视频文件。'],comments:['评论库','把一级评论与回复汇集到一起，检索、筛选并导出。']};
titles.outbox=['评论互动','向已采集的视频发评论，或回复已有评论，查看每次发送结果。'];
const pageNames = {overview:'工作概览',tasks:'采集任务',nodes:'账号池',videos:'视频与文案',comments:'评论库',outbox:'评论互动'};
const state = {page:'overview',nodes:[],tasks:[],status:'all',taskOffset:0,videoOffset:0,commentOffset:0,videoQ:'',commentQ:'',videoTask:'',commentTask:'',videoId:'',detailId:'',publicationOffset:0,busy:false};
let toastTimer;
function toast(message) { clearTimeout(toastTimer); $('#toast').textContent = message; $('#toast').hidden = false; toastTimer = setTimeout(() => $('#toast').hidden = true, 4500); }
function badge(status) { return `<span class="badge ${esc(status)}">${esc(labels[status] || status)}</span>`; }
function date(value) { if (!value) return '—'; const d = new Date(Number(value) * 1000); return Number.isNaN(d.valueOf()) ? String(value) : d.toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'}); }
function number(value) { return value === null || value === undefined ? '—' : Number(value).toLocaleString('zh-CN'); }
function safeUrl(value) { try { const u = new URL(value); return ['http:','https:'].includes(u.protocol) ? u.href : ''; } catch { return ''; } }
function commentBody(comment) {
  const images = (comment.images || []).filter(i=>safeUrl(i.url));
  const text = comment.content || (images.length ? '图片评论' : '（无文字内容）');
  return `${comment.root_id?'<span class="reply-label">回复</span>':''}${esc(text)}${images.length?`<div class="comment-images">${images.map(i=>`<a href="${esc(safeUrl(i.url))}" target="_blank" rel="noopener noreferrer"><img src="${esc(safeUrl(i.thumbnail)||safeUrl(i.url))}" alt="评论图片" loading="lazy" referrerpolicy="no-referrer"></a>`).join('')}</div>`:''}`;
}
async function api(path, options={}) {
  const response = await Workbench.request(path,{...options,headers:{'Content-Type':'application/json','X-Requested-With':'channels-console',...(sessionStorage.getItem('channels_admin_token') ? {Authorization:`Bearer ${sessionStorage.getItem('channels_admin_token')}`} : {}),...options.headers}});
  if (response.status === 401) { if (!$('#auth-dialog').open) $('#auth-dialog').showModal(); throw new Error('需要工作台访问令牌'); }
  if (!response.ok) { const error = await response.json().catch(() => ({})); throw new Error(Array.isArray(error.detail) ? error.detail.map(x => x.msg).join('；') : error.detail || `请求失败：${response.status}`); }
  return options.asBlob ? response.blob() : response.json();
}
function empty(title, description, button='') { return Workbench.empty(title,description,button); }
function taskTable(tasks) {
  if (!tasks.length) return empty('还没有采集任务','先连接一个视频号账号，再选择关键词、博主或视频链接开始采集。','<button class="button" data-action="new-task">＋ 创建第一个任务</button>');
  return `<div class="table-wrap"><table><thead><tr><th>采集目标</th><th>状态</th><th>执行账号</th><th>采集结果</th><th>创建时间</th><th>操作</th></tr></thead><tbody>${tasks.map(t => `<tr><td><span class="cell-title" title="${esc(t.target)}">${esc(t.target)}</span><span class="cell-sub">${esc(kinds[t.kind])} · ${t.steps_done}/${t.steps_total} 步骤</span></td><td title="${esc(t.reason)}">${badge(t.status)}</td><td>${esc(state.nodes.find(n=>n.id===t.node_id)?.name || '自动分配')}</td><td>${number(t.videos)} 视频 <span class="muted">/ ${number(t.comments)} 评论</span></td><td class="muted">${date(t.created_at)}</td><td><div class="row-actions"><button data-action="task-detail" data-id="${t.id}">详情</button>${['queued','running','waiting'].includes(t.status) ? `<button data-action="pause" data-id="${t.id}">暂停</button>` : t.status==='paused' ? `<button data-action="resume" data-id="${t.id}">继续</button>` : t.status==='failed' ? `<button data-action="retry" data-id="${t.id}">重试</button>` : ''}<button data-action="task-videos" data-id="${t.id}">结果</button></div></td></tr>`).join('')}</tbody></table></div>`;
}
function pagination(element, total, offset, size, key) {
  $(element).innerHTML = total ? `<span>共 ${number(total)} 条 · ${offset+1}–${Math.min(total,offset+size)}</span><button class="button" data-action="paginate" data-key="${key}" data-offset="${Math.max(0,offset-size)}" ${offset===0?'disabled':''}>上一页</button><button class="button" data-action="paginate" data-key="${key}" data-offset="${offset+size}" ${offset+size>=total?'disabled':''}>下一页</button>` : '';
}
function renderNodes() {
  $('#node-list').innerHTML = state.nodes.length ? state.nodes.map(n => `<article class="panel node-card"><div class="node-card-heading"><span class="node-icon">▦</span><div><h3>${esc(n.name)}</h3><span class="cell-sub">${esc(n.account_label || '未设置账号备注')}</span></div>${badge(n.enabled?n.state:'disabled')}</div><dl class="node-details"><dt>接口地址</dt><dd>${esc(n.base_url)}</dd><dt>可用能力</dt><dd>${['search','feed','profile','comment'].filter(x=>n.capabilities[x]).map(x=>({search:'搜索',feed:'作品列表',profile:'详情',comment:'评论'}[x])).join(' · ') || '等待检测'}</dd><dt>访问令牌</dt><dd>${n.has_token?'已加密保存':'未设置'}</dd><dt>执行状态</dt><dd>${n.busy?'正在执行请求':'空闲'} · 间隔 ${n.interval} 秒</dd><dt>最近检测</dt><dd>${date(n.checked_at)}</dd></dl><p class="node-message">${esc(n.last_error || (n.state==='ready'?'节点已就绪，可以分配采集任务。':'保存节点后，点击检测连接查看状态。'))}</p><div class="node-actions"><button class="button small-button" data-action="node-edit" data-id="${n.id}">编辑</button><button class="button small-button" data-action="node-toggle" data-id="${n.id}" data-enabled="${!n.enabled}">${n.enabled?'停用':'启用'}</button><button class="button small-button" data-action="node-check" data-id="${n.id}">检测连接 ↗</button></div></article>`).join('') : empty('连接你的第一个视频号账号','添加运行 wx_channel 的节点地址，打开微信视频号页面后检测连接。','<button class="button primary" data-action="new-node">＋ 添加采集账号</button>');
}
async function renderVideos() {
  const params = new URLSearchParams({q:state.videoQ,task_id:state.videoTask,offset:state.videoOffset,limit:30});
  const result = await api(`/api/videos?${params}`);
  $('#video-clear').hidden = !state.videoTask;
  $('#video-list').innerHTML = result.items.length ? result.items.map(v=> `<article class="panel video-card"><div class="cover">${safeUrl(v.cover)?`<img src="${esc(safeUrl(v.cover))}" alt="视频封面" loading="lazy" referrerpolicy="no-referrer">`:'▷'}</div><div class="video-body"><h3 title="${esc(v.description)}">${esc(v.description || '暂无文案')}</h3><div class="video-meta"><span>${esc(v.author || '作者未提供')}</span><span>${date(v.published_at)}</span></div><div class="video-meta"><span>点赞 ${number(v.likes)}</span><span>评论 ${number(v.comment_count)}</span></div><div class="video-actions"><button class="button small-button" data-comment-compose data-video-id="${esc(v.id)}">发评论</button><button class="button small-button" data-action="video-comments" data-id="${esc(v.id)}">查看评论</button>${v.download_state==='saved'?`<button class="text-link" data-action="download-file" data-id="${esc(v.id)}">↓ 保存视频</button>`:`<span class="cell-sub" title="${esc(v.download_error)}">${esc({none:'未下载',queued:'等待下载',retrying:'下载重试中',failed:'下载失败'}[v.download_state]||v.download_state)}</span>`}</div></div></article>`).join('') : empty('视频资料库还是空的','任务采集到的视频和文案会出现在这里。也可以调整搜索条件查看已有结果。');
  pagination('#video-pagination',result.total,state.videoOffset,30,'videoOffset');
}
async function renderComments() {
  const params = new URLSearchParams({q:state.commentQ,task_id:state.commentTask,video_id:state.videoId,offset:state.commentOffset,limit:50});
  const result = await api(`/api/comments?${params}`);
  $('#comment-clear').hidden = !(state.videoId || state.commentTask);
  $('#comment-list').innerHTML = result.items.length ? `<div class="table-wrap"><table><thead><tr><th>评论者</th><th>评论内容</th><th>点赞</th><th>作品ID</th><th>发布时间</th><th>操作</th></tr></thead><tbody>${result.items.map(c=>`<tr><td>${esc(c.nickname || '未提供昵称')}</td><td class="comment-content">${commentBody(c)}</td><td>${number(c.likes)}</td><td><span class="cell-title" title="${esc(c.video_id)}">${esc(c.video_id)}</span></td><td class="muted">${date(c.published_at)}</td><td><button class="button small-button" data-comment-compose data-video-id="${esc(c.video_id)}" data-reply-id="${esc(c.root_id || c.id)}">${c.root_id?'回复主评论':'回复'}</button></td></tr>`).join('')}</tbody></table></div>` : empty('暂无评论结果','创建任务时设置评论数量，即可同时采集一级评论与回复。');
  pagination('#comment-pagination',result.total,state.commentOffset,50,'commentOffset');
}
async function showDetail(id, open=true) {
  state.detailId = id;
  const t = await api(`/api/tasks/${id}`);
  $('#task-detail').innerHTML = `<div class="detail-summary">${badge(t.status)}<p>${esc(t.target)}</p><div>${number(t.videos)} 条视频 · ${number(t.comments)} 条评论 · ${t.steps_done}/${t.steps_total} 步骤</div><p class="muted">${esc(t.reason)}</p><div class="row-actions"><button data-action="task-videos" data-id="${t.id}">查看视频</button><button data-action="task-comments" data-id="${t.id}">查看评论</button></div></div><h2>最近运行记录</h2>${t.logs.map(l=>`<div class="log-row ${esc(l.level)}"><span class="log-time">${date(l.created_at)}</span><span>${esc(l.message)}</span></div>`).join('')}`;
  if (open && !$('#detail-dialog').open) $('#detail-dialog').showModal();
}
let refreshPending = false;
async function refresh() {
  if (state.busy) { refreshPending = true; return; }
  state.busy = true;
  try {
    const [summary,nodes,tasks] = await Promise.all([api('/api/overview'),api('/api/nodes'),api(`/api/tasks?limit=50&offset=${state.page==='tasks'?state.taskOffset:0}&status=${state.page==='tasks'?state.status:'all'}`)]);
    state.nodes=nodes; state.tasks=tasks.items;
    $('#nav-task-count').textContent=summary.active_tasks;
    const stats=[['已归档视频',summary.videos,'▷',`${number(summary.downloads)} 个视频文件已下载`],['已采集评论',summary.comments,'▤','包含一级评论与回复'],['采集任务',summary.tasks,'☷',`${summary.active_tasks} 个任务等待或执行中`],['可用采集账号',summary.ready_nodes,'▦',`已接入 ${summary.nodes} 个客户端节点`]];
    $('#stats').innerHTML=stats.map(([label,value,icon,meta])=>`<div class="stat"><div class="stat-top"><span>${label}</span><span class="stat-icon">${icon}</span></div><div class="stat-value">${number(value)}</div><div class="stat-meta">${meta}</div></div>`).join('');
    $('#connection-banner').innerHTML=`<span class="connection-icon">${summary.ready_nodes?'◉':'◇'}</span><div><strong>${summary.ready_nodes?`${summary.ready_nodes} 个采集账号已就绪`:'连接微信，开始内容采集'}</strong><p>${summary.ready_nodes?'可用账号将按任务自动分配，每个会话独立执行。':'添加本机节点，启动桥接服务并打开视频号页面，然后检测连接。'}</p></div><button class="button" data-action="${summary.nodes?'view-nodes':'new-node'}">${summary.nodes?'查看账号池':'添加采集账号'} →</button>`;
    if(state.page==='overview') $('#recent-tasks').innerHTML=taskTable(tasks.items.slice(0,5));
    if(state.page==='tasks') {
      $('#task-list').innerHTML=taskTable(tasks.items);
      $('#task-total').textContent=`共 ${tasks.total} 个任务`;
      pagination('#task-pagination',tasks.total,state.taskOffset,50,'taskOffset');
    }
    if(state.page==='nodes') renderNodes();
    if(state.page==='videos') await renderVideos();
    if(state.page==='comments') await renderComments();
    if(state.page==='outbox') await window.ChannelsComments?.render();
    if($('#detail-dialog').open) await showDetail(state.detailId,false);
    $('#updated-at').textContent=`最近更新 ${new Date().toLocaleTimeString('zh-CN',{timeZone:'Asia/Shanghai'})}`;
  } catch(error) { $('#updated-at').textContent='连接未更新'; if(!$('#auth-dialog').open) toast(error.message); }
  finally { state.busy=false; if(refreshPending){refreshPending=false;queueMicrotask(refresh);} }
}
function route() {
  const page=location.hash.slice(1).split('?')[0]||'overview';
  state.page=titles[page]?page:'overview';
  document.querySelectorAll('.page').forEach(el=>el.hidden=el.id!==`${state.page}-page`);
  document.querySelectorAll('nav a').forEach(el=>el.classList.toggle('active',el.dataset.page===state.page));
  $('#breadcrumb').textContent=pageNames[state.page]; $('#page-title').textContent=titles[state.page][0]; $('#page-description').textContent=titles[state.page][1];
  $('#main-create').textContent=state.page==='nodes'?'＋ 添加采集账号':state.page==='outbox'?'＋ 发评论':'＋ 新建采集任务';
  refresh();
}
function newTask() {
  $('#task-form').reset(); $('#task-error').textContent=''; $('#creator-results').innerHTML='';
  $('#task-node').innerHTML='<option value="">自动选择可用账号</option>'+state.nodes.filter(n=>n.enabled).map(n=>`<option value="${n.id}">${esc(n.name)} · ${esc(labels[n.state]||n.state)}</option>`).join('');
  changeKind(); $('#task-dialog').showModal();
}
function editNode(id='') {
  $('#node-form').reset(); $('#node-error').textContent=''; const n=state.nodes.find(n=>n.id===id);
  $('#node-form').elements.id.value=id;
  $('#node-dialog-title').textContent=n?'编辑采集账号':'添加采集账号';
  if(n) ['name','account_label','base_url','interval'].forEach(key=>$('#node-form').elements[key].value=n[key]);
  $('#node-url').disabled=!!n;
  $('#token-help').textContent=n?'留空保留已保存的令牌；输入新值可替换。':'令牌加密保存，不在列表中显示。';
  $('#node-dialog').showModal();
}
function changeKind() {
  const kind=$('#task-form').elements.kind.value;
  $('#target-label').textContent={keyword:'搜索关键词',creator:'博主 username',url:'视频分享链接'}[kind];
  $('#task-target').placeholder={keyword:'例如：城市漫游、露营、家常菜',creator:'v2_...@finder（可在下方按昵称查找）',url:'粘贴 https://weixin.qq.com/sph/... 链接或包含链接的分享文案'}[kind];
  $('#creator-search-box').hidden=kind!=='creator'; $('#max-videos').disabled=kind==='url';
}
async function download(path, filename) {
  const blob=await api(path,{asBlob:true}); const url=URL.createObjectURL(blob); const a=document.createElement('a'); a.href=url;a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
document.addEventListener('click',async event=>{
  const close=event.target.closest('[data-close]'); if(close){$('#'+close.dataset.close).close();return;}
  const el=event.target.closest('[data-action]'); if(!el)return;
  const {action,id}=el.dataset;
  try {
    if(action==='new-task')return newTask();
    if(action==='new-node')return editNode();
    if(action==='node-edit')return editNode(id);
    if(action==='view-nodes'){location.hash='nodes';return;}
    if(action==='task-detail'){await showDetail(id);return;}
    if(action==='task-videos'){state.videoQ='';$('#video-search input[name=q]').value='';state.videoTask=id;state.videoOffset=0;$('#detail-dialog').close();location.hash='videos';await renderVideos();return;}
    if(action==='task-comments'){state.commentQ='';$('#comment-search input[name=q]').value='';state.commentTask=id;state.commentOffset=0;state.videoId='';$('#detail-dialog').close();location.hash='comments';await renderComments();return;}
    if(action==='video-comments'){state.commentQ='';$('#comment-search input[name=q]').value='';state.videoId=id;state.commentTask='';state.commentOffset=0;location.hash='comments';await renderComments();return;}
    if(action==='paginate'){state[el.dataset.key]=Number(el.dataset.offset);await refresh();return;}
    if(action==='download-file'){await download(`/api/videos/${encodeURIComponent(id)}/file`,`${id}.mp4`);return;}
    el.disabled=true;
    if(action==='node-check'){const n=await api(`/api/nodes/${id}/check`,{method:'POST'});toast(n.state==='ready'?'节点已就绪':n.last_error||'节点等待连接');}
    else if(action==='node-toggle'){await api(`/api/nodes/${id}`,{method:'PATCH',body:JSON.stringify({enabled:el.dataset.enabled==='true'})});toast('节点状态已更新');}
    else if(['pause','resume','retry'].includes(action)){await api(`/api/tasks/${id}/${action}`,{method:'POST'});toast('任务状态已更新');}
    await refresh();
  }catch(error){toast(error.message);}finally{el.disabled=false;}
});
$('#main-create').onclick=()=>state.page==='nodes'?editNode():state.page==='outbox'?window.ChannelsComments.open():newTask();
$('#refresh').onclick=refresh;
document.querySelectorAll('[name=kind]').forEach(el=>el.addEventListener('change',changeKind));
$('#task-tabs').addEventListener('click',event=>{if(!event.target.dataset.status)return;state.status=event.target.dataset.status;state.taskOffset=0;$('#task-tabs').querySelectorAll('button').forEach(b=>b.classList.toggle('selected',b===event.target));refresh();});
$('#task-form').onsubmit=async event=>{
  event.preventDefault(); const form=event.target,button=form.querySelector('[type=submit]');button.disabled=true;$('#task-error').textContent='';
  try {await api('/api/tasks',{method:'POST',body:JSON.stringify({kind:form.elements.kind.value,target:form.elements.target.value,node_id:form.elements.node_id.value||null,max_videos:form.elements.kind.value==='url'?1:Number(form.elements.max_videos.value),max_comments:Number(form.elements.max_comments.value),replies:form.elements.replies.checked,download:form.elements.download.checked})});$('#task-dialog').close();state.taskOffset=0;location.hash='tasks';toast('采集任务已创建');await refresh();}catch(error){$('#task-error').textContent=error.message;}finally{button.disabled=false;}
};
$('#node-form').onsubmit=async event=>{
  event.preventDefault();const form=event.target,button=form.querySelector('[type=submit]');button.disabled=true;$('#node-error').textContent='';
  try {const id=form.elements.id.value; const body={name:form.elements.name.value,account_label:form.elements.account_label.value,interval:Number(form.elements.interval.value)};if(!id)body.base_url=form.elements.base_url.value;if(!id||form.elements.token.value)body.token=form.elements.token.value;const n=await api(id?`/api/nodes/${id}`:'/api/nodes',{method:id?'PATCH':'POST',body:JSON.stringify(body)});await api(`/api/nodes/${n.id}/check`,{method:'POST'});$('#node-dialog').close();location.hash='nodes';toast('节点已保存并检测');await refresh();}catch(error){$('#node-error').textContent=error.message;}finally{button.disabled=false;}
};
$('#find-creator').onclick=async()=>{
  const id=$('#task-node').value||state.nodes.find(n=>n.enabled&&n.capabilities.search)?.id;
  if(!id){toast('请先连接支持搜索的节点');return;}
  const q=$('#creator-query').value.trim();if(!q){toast('请输入博主昵称');return;}
  const button=$('#find-creator');button.disabled=true;
  try{const result=await api(`/api/nodes/${id}/creators?${new URLSearchParams({q})}`);$('#creator-results').innerHTML=result.items.filter(c=>c.username).map(c=>`<button type="button" class="creator-result" data-username="${esc(c.username)}" data-node="${id}"><span>${esc(c.nickname||c.username)}</span><span>选择 →</span></button>`).join('')||'<p class="field-help">没有找到博主，可以调整昵称再搜索。</p>';}catch(error){toast(error.message);}finally{button.disabled=false;}
};
$('#creator-results').onclick=event=>{const el=event.target.closest('[data-username]');if(el){$('#task-target').value=el.dataset.username;$('#task-node').value=el.dataset.node;$('#creator-results').innerHTML='';}};
$('#video-search').onsubmit=event=>{event.preventDefault();state.videoQ=event.target.elements.q.value;state.videoOffset=0;renderVideos().catch(e=>toast(e.message));};
$('#comment-search').onsubmit=event=>{event.preventDefault();state.commentQ=event.target.elements.q.value;state.commentOffset=0;renderComments().catch(e=>toast(e.message));};
$('#video-clear').onclick=()=>{state.videoTask='';state.videoOffset=0;renderVideos().catch(e=>toast(e.message));};
$('#comment-clear').onclick=()=>{state.commentTask='';state.videoId='';state.commentOffset=0;renderComments().catch(e=>toast(e.message));};
$('#export-videos').onclick=()=>download(`/api/export/videos?${new URLSearchParams({task_id:state.videoTask,q:state.videoQ})}`,'视频与文案.csv').catch(e=>toast(e.message));
$('#export-comments').onclick=()=>download(`/api/export/comments?${new URLSearchParams({task_id:state.commentTask,video_id:state.videoId,q:state.commentQ})}`,'视频号评论.csv').catch(e=>toast(e.message));
$('#auth-form').onsubmit=event=>{event.preventDefault();$('#auth-error').textContent='';sessionStorage.setItem('channels_admin_token',$('#admin-token').value);$('#admin-token').value='';$('#auth-dialog').close();refresh();};
document.addEventListener('workbench:refresh',refresh);
window.addEventListener('hashchange',route);route();setInterval(()=>{if(Workbench.autoRefresh())refresh();},7000);
