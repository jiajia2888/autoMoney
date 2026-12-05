'use strict';
const $=s=>document.querySelector(s);
const state={platform:'wx',media:{},accounts:[],videos:[],runs:[],notifications:[],ips:[],selectedIP:'',selectedVideos:new Set(),batchDownloading:false,page:1,total:0,showAll:false,downloadStatus:'not_downloaded',notificationFrom:'',notificationTo:'',videoFrom:'',videoTo:'',view:'videos',editing:null,deleting:null,busy:false,refreshing:false};
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const date=v=>v?new Date(v).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}):'尚未检查';
const num=v=>Number(v).toLocaleString('zh-CN');
const account=id=>state.accounts.find(a=>a.id===id);
const accountStatus=a=>!a.enabled?'已暂停':a.last_status==='error'?'最近检查失败':a.last_status==='running'?'检查中':!a.baseline_at?'待首次成功':'定时检查已启用';
const safeLink=v=>{try{const u=new URL(v);return u.protocol==='https:'&&(u.hostname==='www.douyin.com'||u.hostname==='www.xiaohongshu.com'||(u.hostname==='weixin.qq.com'&&u.pathname.startsWith('/sph/'))||(u.hostname==='channels.weixin.qq.com'&&u.pathname==='/finder-preview/pages/sph'))?esc(u.href):'#'}catch{return '#'}};
const safeCover=v=>{try{const u=new URL(v);if(u.protocol==='http:'&&/(^|\.)(xhscdn\.com|xiaohongshu\.com)$/.test(u.hostname))u.protocol='https:';return u.protocol==='https:'&&(/(^|\.)(douyinpic\.com|byteimg\.com|douyincdn\.com|qpic\.cn|qlogo\.cn|xhscdn\.com|xiaohongshu\.com)$/.test(u.hostname))?esc(u.href):''}catch{return ''}};
let toastTimer;
function toast(msg,error=false){$('#toast').textContent=msg;$('#toast').className='toast'+(error?' error':'');$('#toast').hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('#toast').hidden=true,6500)}
async function api(path,method='GET',data){let res;try{res=await fetch('/api/v1'+path,{method,headers:data?{'Content-Type':'application/json'}:{},body:data?JSON.stringify(data):undefined,signal:AbortSignal.timeout(method==='GET'?15000:35000)})}catch{const e=Error('本地服务未连接或响应超时。请检查服务状态；这不代表登录失效，无需重新配置 Cookie 或反复扫码。');e.retryable=true;throw e}let body;try{body=await res.json()}catch{throw Error('服务返回了无效响应')}if(!res.ok||body.code!==0){const e=Error(body.message||'请求失败');e.retryable=body.data?.retryable===true;throw e;}return body.data}
const empty=(title,desc,action='')=>`<div class="empty"><strong>${esc(title)}</strong>${esc(desc)}${action}</div>`;
const globalProgress=(()=>{
 let active=0,pct=0,timer=null,hideTimer=null;
 const bar=()=>typeof document!=='undefined'?document.getElementById('topProgressBar'):null;
 const inner=()=>bar()?.querySelector('.top-progress-inner');
 function paint(v,show){
  const b=bar(),inEl=inner();
  if(!b||!inEl)return;
  b.classList.toggle('active',show);
  inEl.style.width=v+'%';
 }
 function start(){
  clearTimeout(hideTimer);
  active++;
  if(active===1){
   pct=18;
   paint(pct,true);
   clearInterval(timer);
   timer=setInterval(()=>{if(pct<86){pct+=Math.max(2,(90-pct)*0.12);paint(Math.round(pct),true);}},180);
  }
 }
 function done(){
  active=Math.max(0,active-1);
  if(active>0)return;
  clearInterval(timer);
  paint(100,true);
  hideTimer=setTimeout(()=>{if(active===0)paint(0,false);},260);
 }
 return {start,done,wrap:async fn=>{start();try{return await fn();}finally{done();}}};
})();
if(typeof window!=='undefined')window.GlobalLoading=globalProgress;
function switchView(view,prodTab=''){state.view=view;if(typeof savePrefs==='function')savePrefs();const titles={localai:['本地 AI 工作台','声音克隆、数字人口播与短视频，本机模型独立测试。','本地 AI 工作台'],wxsearch:['视频号关键词搜索','搜索平台作品，核验作品与作者，再将选中作者加入监控。','关键词搜索'],keywordpools:['关键词金句池','多关键词订阅；按点赞阈值筛片、下载提文案，金句段写入绑定 IP 文案库。','关键词金句池'],cart:['购物车 · 片源管理','待下载片源集中选品，已下载视频在这里播放和提取文案。','购物车'],production:['IP生产流水线','数字人视频与视频二创双入口，底片、文案独立准备，按需组合生成口播。','生产流水线'],kaipai:['台词工作台 · 开拍加字幕','接入开拍官方 SDK，拉取账号真实风格与字段，为数字人成片或本地视频自动加网感字幕。','台词工作台'],videos:['视频监控','筛选监控结果，获取文案和视频。','视频发现'],accounts:['关注你的下一个灵感来源','管理多个对标账号，让每一次上新和起量，都有迹可循。','对标账号'],notifications:['不错过内容起量的时刻','上新先知道，爆款早发现。每条提醒，都能回到原视频。','监控提醒'],runs:['看见监控背后的每一步','检查频率、覆盖范围与异常原因，清楚记录。','检查记录']};document.querySelectorAll('.view').forEach(el=>el.hidden=el.id!=='view-'+view);document.querySelectorAll('nav button').forEach(el=>el.classList.toggle('active',el.dataset.view===view&&(view!=='production'||(el.dataset.prodTab||'')===prodTab)));const t=titles[view];$('#pageTitle').textContent=t[0];$('#pageDesc').textContent=t[1];const pName=state.platform==='wx'?'视频号 · ':state.platform==='xhs'?'小红书 · ':'抖音 · ';$('#breadcrumb').textContent=pName+t[2];document.body.classList.toggle('production-view',view==='production'||view==='kaipai'||view==='localai');if(view!=='production')document.body.classList.remove('prod-material','prod-view');renderSelectionBar();if(view==='localai'){$('#breadcrumb').textContent='本地 AI 工作台';window.LocalAI?.open();return}if(view==='wxsearch'){window.WechatSearch?.open();return}if(view==='cart'){globalThis.Cart?.open();return}if(view==='production'){$('#breadcrumb').textContent='生产工作区';window.Production?.open(prodTab);return}if(view==='kaipai'){$('#breadcrumb').textContent='台词工作台';window.Kaipai?.open();return}if(state.platform==='wx'){$('#pageDesc').textContent='按大拇指严格大于 10,000 筛选；历史建档与后续新视频分别查看。'}else if(state.platform==='xhs'){$('#pageDesc').textContent='监控小红书对标博主最新笔记与视频，实时捕捉起量爆款。';}}
const ipName=id=>{const i=state.ips?.find(x=>x.id===Number(id));return i?i.name:''};
function platformBadge(p,nonce='',showMetric=false){
 const plat=p||state.platform||'dy';
 const pTag=plat==='wx'?'<span class="platform-badge wx">视频号</span>':plat==='xhs'?'<span class="platform-badge xhs">小红书</span>':plat==='local'?'<span class="platform-badge local">本地视频</span>':'<span class="platform-badge dy">抖音</span>';
 const nTag=plat==='xhs'&&nonce?` <span class="row-source ${nonce==='video'?'xhs-video':'xhs-note'}">${nonce==='video'?'视频笔记':'图文笔记'}</span>`:'';
 const mTag=showMetric?(plat==='wx'?' <span class="metric-badge">指标：👍 大拇指</span>':' <span class="metric-badge">指标：♡ 点赞</span>'):'';
 return pTag+nTag+mTag;
}
globalThis.platformBadge=platformBadge;
function renderAccounts(){
 $('#accountList').innerHTML=state.accounts.length?state.accounts.map(a=>{
  const ip=a.ip_id?ipName(a.ip_id):'';
  const metricLabel=a.platform==='wx'?'👍 大拇指':'♡ 点赞';
  const contentLabel=a.platform==='wx'?'视频号作品':a.platform==='xhs'?'图文笔记 + 视频笔记':'抖音短视频';
  const notifyRule=(a.notify_threshold?`✓ 达标提醒（${metricLabel} &gt; ${num(a.threshold)}）`:'✕ 不提醒达标')+' · '+(a.notify_new?'✓ 新发布提醒':'✕ 不提醒新发（仅盯达标）');
  const autoDlBadge=a.auto_download?`<button type="button" class="account-ip-badge" data-action="toggle-autodownload" data-id="${a.id}" style="background:#fef3c7;color:#b45309;border:1px solid #fcd34d;cursor:pointer" title="已开启达标自动下载，点击可关闭">⬇ 自动下载 · 已开启</button>`:`<button type="button" class="account-ip-badge unbound" data-action="toggle-autodownload" data-id="${a.id}" style="cursor:pointer" title="当前未开启自动下载，点击可开启">⬇ 自动下载 · 未开启</button>`;
  return `<article class="account-row"><div class="account-avatar">${esc(a.display_name.slice(0,1))}</div><div class="account-info"><div class="account-name">${platformBadge(a.platform)}${a.platform==='wx'?`<span>${esc(a.display_name)}</span>`:`<a href="${safeLink(a.homepage_url)}" target="_blank" rel="noopener noreferrer">${esc(a.display_name)} ↗</a>`}<span class="status-badge ${esc(a.last_status)}">${accountStatus(a)}</span>${ip?`<span class="account-ip-badge" title="关联生产IP：${esc(ip)}">IP: ${esc(ip)}</span>`:'<span class="account-ip-badge unbound">未关联IP</span>'}${autoDlBadge}</div><p>监控内容：<strong>${contentLabel}</strong> · 选品条件：<strong>${metricLabel} &gt; ${num(a.threshold)}</strong> · 每 ${a.interval_minutes} 分钟检查（每轮至多 ${a.max_items} 条）</p><p>提醒触发：${notifyRule}</p><p>上次：${date(a.last_checked_at)}　${a.enabled?'下次：'+date(a.next_check_at):'自动监控已暂停'}</p>${a.platform==='wx'?`<p>${a.history_complete?'历史作品扫描已到结尾；后续检查近期作品':'历史作品分批扫描中，每批最多 '+a.max_items+' 条；未完时自动续扫'}</p>`:''}${a.last_error?`<p class="account-error">${esc(a.last_error)}</p>`:''}${!a.baseline_at?'<p>首次实时检查会建立历史基线，不发送旧作品提醒。</p>':''}</div><div class="account-actions"><button class="btn small" data-action="link-ip" data-id="${a.id}">${a.ip_id?'修改IP':'关联IP'}</button><button class="btn small" data-action="view-account" data-id="${a.id}">查看作品</button>${a.ip_id?`<button class="btn small" data-action="view-ip" data-ip="${a.ip_id}">查看该IP作品</button>`:''}<button class="btn small" data-action="check" data-id="${a.id}" ${state.busy?'disabled':''}>↻ 立即检查</button><button class="btn small" data-action="toggle-autodownload" data-id="${a.id}" style="${a.auto_download?'background:#fef3c7;color:#b45309;border-color:#fcd34d':''}">${a.auto_download?'关闭自动下载':'开启自动下载'}</button><button class="btn small" data-action="edit" data-id="${a.id}">监控规则</button><button class="btn small" data-action="toggle" data-id="${a.id}">${a.enabled?'暂停':'启用'}</button><button class="btn small" data-action="delete" data-id="${a.id}">删除</button></div></article>`;
 }).join(''):empty('从一个对标账号开始',state.platform==='wx'?'点击添加，搜索视频号昵称，选择作者后开始历史过万筛选。':state.platform==='xhs'?'粘贴小红书博主主页链接，设置规则，监控最新笔记与视频。':'粘贴主页链接，设置规则，让新内容主动出现在你面前。','<br><button class="btn primary" id="emptyAdd">＋ 添加对标账号</button>');
 const selected=$('#accountFilter')?.value;if($('#accountFilter'))$('#accountFilter').innerHTML='<option value="">全部对标账号</option>'+state.accounts.map(a=>`<option value="${a.id}">${esc(a.display_name)}</option>`).join('');if($('#accountFilter'))$('#accountFilter').value=selected;
 const ipSel=$('#ipFilter');if(ipSel){const cur=state.selectedIP||'';ipSel.innerHTML='<option value="">全部生产 IP</option>'+(state.ips||[]).map(i=>`<option value="${i.id}">${esc(i.name)}</option>`).join('');ipSel.value=cur;}
}
const dayKey=v=>v?new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date(v)):'';
function wechatMetric(value){return value===100002?'10万+':num(value)}
if(typeof platformBadge==='undefined')globalThis.platformBadge=(p,nonce='',showMetric=false)=>{const plat=p||state?.platform||'dy';const pTag=plat==='wx'?'<span class="platform-badge wx">视频号</span>':plat==='xhs'?'<span class="platform-badge xhs">小红书</span>':'<span class="platform-badge dy">抖音</span>';const nTag=plat==='xhs'&&nonce?` <span class="row-source ${nonce==='video'?'xhs-video':'xhs-note'}">${nonce==='video'?'视频笔记':'图文笔记'}</span>`:'';const mTag=showMetric?(plat==='wx'?' <span class="metric-badge">指标：👍 大拇指</span>':' <span class="metric-badge">指标：♡ 点赞</span>'):'';return pTag+nTag+mTag};
function renderVideos(){
 $('#sampleNote').hidden=!state.videos.some(v=>!v.likes_exact);
 const allLocal=state.showAll;const grouped=$('#sortFilter').value==='over_date';$('#dateNote').hidden=!grouped;
 const downloadedView=state.downloadStatus==='downloaded';
 const scopedAccount=$('#accountFilter').value?account(Number($('#accountFilter').value)):null;
 if($('#cohortFilter').options?.[0])$('#cohortFilter').options[0].textContent=scopedAccount||downloadedView?'全部作品':'全部过万作品';
 if(state.view==='videos'){
  $('#pageTitle').textContent=scopedAccount?scopedAccount.display_name+(downloadedView?' · 已下载作品':' · 未下载作品'):(downloadedView?'已下载视频':'视频监控');
  $('#pageDesc').textContent=downloadedView?'当前筛选范围内已下载的视频，可播放、保存、切片和提取文案；购物车中也可查看。':scopedAccount?scopedAccount.display_name+'的作品；可按点赞和日期筛选；下载后请切换旁边的“已下载”查看。':state.platform==='wx'?'按大拇指严格大于 10,000 筛选；下载后可在“已下载”中查看。':'筛选监控结果，获取文案和视频；下载后可在“已下载”中查看。';
 }
 $('#resultCount').textContent=(scopedAccount?scopedAccount.display_name+' · ':'')+num(state.total)+' 条内容';$('#pageNumber').textContent=allLocal?`已显示全部 ${num(state.total)} 条`:`第 ${state.page} / ${Math.max(1,Math.ceil(state.total/24))} 页`;
 $('#showAllVideos').hidden=false;$('#showAllVideos').textContent=state.showAll?'分页显示':'显示全部';$('#showAllVideos').setAttribute('aria-pressed',String(!!state.showAll));
 $('#prevPage').disabled=allLocal||state.page<=1;$('#nextPage').disabled=allLocal||state.page*24>=state.total;
 $('#pageNumberTop').textContent=$('#pageNumber').textContent;$('#prevPageTop').disabled=$('#prevPage').disabled;$('#nextPageTop').disabled=$('#nextPage').disabled;
 let previousGroup=null;
 const wx=state.platform==='wx',xhs=state.platform==='xhs';
 $('#videoGrid').innerHTML=state.videos.length?state.videos.map(v=>{
  const media=state.media?.[v.id],downloaded=media?.status==='success';const a=account(v.account_id),img=downloaded?'/api/v1/videos/'+v.id+'/media/poster':safeCover(v.cover_url),day=dayKey(v.first_over_10k_at);
  const isXhsNote=xhs&&v.nonce==='normal';
  const selected=!downloaded&&!isXhsNote&&!!state.selectedVideos?.has(v.id);
  let header='';if(grouped&&day!==previousGroup){header=`<div class="day-heading"><strong>${day?esc(day)+' · 发现过万':'发现日期未知'}</strong><span>${day?'以下为该日期在本页的记录':'历史样本或尚未建立精确发现记录'}</span></div>`;previousGroup=day}
  const discoveryNote=v.already_over_10k?'首次收录已过万，实际过万时间未知':'此前未过万，本次监测到过万';
  const metric=wx?wechatMetric(v.likes):(v.likes_exact?num(v.likes):'约 '+esc(v.likes_display));
  const metricNote=wx&&(v.likes===100002||v.hearts===100002)?'10万+为接口高位值，非精确数量':v.likes_exact?'接口数据':'历史样本，浏览器展示约数';
  const source=v.likes_exact?'接口数据':'历史样本';
  const badges=platformBadge(state.platform,v.nonce,true);
  const sourceLink=`href="${safeLink(v.url)}" target="_blank" rel="noopener noreferrer" ${wx?`data-wx-share="${v.id}"`:''}`;
  const actions=isXhsNote?`<button class="btn small" data-comments="${v.id}">评论</button><button class="btn small primary" data-extract="${v.id}">提取图文文案</button><a class="btn small" ${sourceLink}>原笔记 ↗</a>`:`${!downloaded&&state.downloadStatus==='not_downloaded'?`<button class="btn small btn-select ${selected?'selected':''}" data-cart-video="${v.id}">${selected?'✓ 已选品':'＋ 选品'}</button>`:''}<button class="btn small" data-frames="${v.id}">切片</button>${xhs?`<button class="btn small" data-comments="${v.id}">评论</button>`:''}<button class="btn small" data-extract="${v.id}">提取文案</button><button class="btn small primary" data-video-download="${v.id}" data-media-platform="${state.platform}">${downloaded?'已下载 / 保存':'下载视频'}</button>${downloaded?`<button class="btn small" data-local-play="${v.id}">播放</button>`:''}${wx?`<button class="btn small" data-wx-share="${v.id}">原视频 / 扫码</button>`:`<a class="btn small" ${sourceLink}>${xhs?'原笔记 ↗':'原视频 ↗'}</a>`}`;
  return header+`<article class="video-card video-row ${selected?'selected':''}"><a ${downloaded?`data-local-play="${v.id}"`:""} class="poster ${img?'':'placeholder'}" ${sourceLink} aria-label="${downloaded?'播放已下载视频':'打开原作品'}：${esc(v.title)}">${img?`<img src="${img}" loading="lazy" referrerpolicy="no-referrer" alt="">`:'<span aria-hidden="true">▶</span>'}</a><div class="row-content"><h3 class="card-title" title="${esc(v.title)}"><a ${sourceLink}>${esc(v.title)}</a></h3><div class="row-subline">${badges}<span class="row-author">${esc(a?.display_name||'未知账号')}</span><span class="row-source ${v.likes_exact?'':'sample'}" title="${esc(metricNote)}">${source}</span>${downloaded?'<span class="downloaded-badge">已下载</span>':media?.status==='running'?'<span class="downloaded-badge pending">下载中</span>':''}<span class="row-updated">更新 ${date(v.last_seen_at)}</span></div></div><div class="row-metrics" title="${esc(metricNote)}"><strong class="like-count">${wx?'👍 大拇指':'♡ 点赞'} ${metric}</strong><small>${wx?`爱心 ${v.hearts==null?'未知':wechatMetric(v.hearts)} · `:xhs?`藏 ${num(v.favorites||0)} · `:''}${xhs?`<a href="#" data-comments="${v.id}" style="color:inherit;text-decoration:underline;cursor:pointer" title="点击拉取并查看小红书评论">评 ${num(v.comments)}</a>`:`评 ${num(v.comments)}`} · 转 ${num(v.shares)}</small></div><div class="row-dates"><span>发布 ${v.published_at?date(v.published_at):'未知'}</span><small title="${esc(discoveryNote)}">${v.first_over_10k_at?'发现过万 '+date(v.first_over_10k_at):'发现过万日期未知'}${v.already_over_10k?' · 首录已过万':''}</small></div><div class="row-actions">${actions}</div></article>`
 }).join(''):downloadedView?empty('当前筛选下暂无已下载视频','可调整IP、账号、关键词或日期筛选；下载成功的视频会出现在这里。'):empty('这里会收集值得研究的内容',state.accounts.length?(wx?'点击账号的立即检查；视频号默认只显示大拇指过万作品，也可调整日期和作品范围。':'点击账号的立即检查；也可调整日期和作品范围。'):'先添加对标账号，开始你的第一次内容追踪。');
 document.querySelectorAll('.poster img').forEach(img=>img.addEventListener('error',()=>{const el=img.closest('.poster');el.classList.add('placeholder');img.remove();const text=document.createElement('span');text.className='poster-word';text.textContent='封面暂不可用';el.prepend(text)},{once:true}));
 if(typeof renderSelectionBar==='function')renderSelectionBar();
}
function renderNotifications(){
 $('#notificationList').innerHTML=state.notifications.length?state.notifications.map(n=>{
  const selected=!!state.selectedVideos?.has(n.video_id);
  const media=state.media?.[n.video_id],downloaded=media?.status==='success';
  const np=n.platform||account(n.account_id)?.platform||state.platform;
  const xhs=np==='xhs',wx=np==='wx';
  const isXhsNote=xhs&&n.video_nonce==='normal';
  const condBadge=n.kind==='threshold'?`<span class="metric-badge threshold">${wx?'👍 大拇指过万达标':xhs?'♡ 笔记点赞达标':'♡ 点赞过万达标'}</span>`:`<span class="metric-badge new">${xhs?(n.video_nonce==='video'?'新发视频笔记':'新发图文笔记'):'新发视频'}</span>`;
  const curMetric=n.video_likes>0?` · 当前${wx?'👍 大拇指':'♡ 点赞'} ${wx?wechatMetric(n.video_likes):num(n.video_likes)}`:'';
  const pubInfo=n.video_published_at?` · 📅 作品发布：${date(n.video_published_at)}`:'';
  const intMin=n.account_interval||account(n.account_id)?.interval_minutes||state.schedule?.interval_minutes||60;
  const nextAt=n.account_next_check_at||account(n.account_id)?.next_check_at;
  const schedInfo=` · 🔄 监控周期：每 ${intMin} 分钟${nextAt?'（下次 '+date(nextAt)+'）':''}`;
  return `<article class="notification ${n.read?'read':''}"><span class="event-icon">${n.kind==='new'?'＋':'↗'}</span><div><h3>${platformBadge(np,n.video_nonce)} ${condBadge} <span style="vertical-align:middle;margin-left:4px">${esc(n.title)}</span></h3><small>${n.account_name?`账号：${esc(n.account_name)} · `:''}${n.kind==='new'?'触发条件：有新作品发布':'触发条件：首次超过设定门槛'}${curMetric} · ⏱ 监控发现：${date(n.created_at)}${pubInfo}${schedInfo}${n.read?' · 已读':' · 未读'}</small></div><div class="row-actions"><button class="btn small" data-sched-account="${n.account_id}" title="调整该账号或全局监控时间">⏱ ${intMin}分/次 ✎</button>${!downloaded&&!isXhsNote?`<button class="btn small btn-select ${selected?'selected':''}" data-cart-video="${n.video_id}">${selected?'✓ 已选品':'＋ 选品'}</button>`:''}${xhs?`<button class="btn small" data-comments="${n.video_id}">评论</button>`:''}<button class="btn small" data-extract="${n.video_id}">${isXhsNote?'提取图文文案':'提取文案'}</button>${!isXhsNote?`<button class="btn small primary" data-video-download="${n.video_id}" data-media-platform="${np}">${downloaded?'已下载 / 保存':'下载视频'}</button>`:''}${downloaded?`<button class="btn small" data-local-play="${n.video_id}">播放</button>`:''}${wx?`<button class="btn small" data-wx-share="${n.video_id}">原视频 ↗</button>`:`<a class="event-link btn small" href="${safeLink(n.url)}" target="_blank" rel="noopener noreferrer">${xhs?'原笔记 ↗':'原视频 ↗'}</a>`}</div></article>`;
 }).join(''):empty(state.notificationFrom||state.notificationTo||$('#notificationKindFilter')?.value?'所选筛选条件没有提醒':'暂时没有新提醒',state.notificationFrom||state.notificationTo||$('#notificationKindFilter')?.value?'可切换提醒类型、调整日期范围或重置筛选。':'首次检查会建立历史基线；后续发现上新和首次过门槛的作品时，在这里提示。');
 if(typeof renderSelectionBar==='function')renderSelectionBar();
}
function renderRuns(){const names={queued:'排队中',running:'检查中',success:'已完成',error:'检查失败',interrupted:'已中断'};$('#runList').innerHTML=state.runs.length?state.runs.map(r=>{const rp=r.platform||(r.kind==='login'?'dy':r.kind==='login:xhs'?'xhs':account(r.account_id)?.platform||state.platform);const rName=r.account_name||(r.kind==='login'?'连接抖音':r.kind==='login:xhs'?'连接小红书':account(r.account_id)?.display_name||'未知账号');return `<tr><td>${platformBadge(rp)} <strong style="vertical-align:middle;margin-left:4px">${esc(rName)}</strong></td><td><span class="status-badge ${esc(r.status)}">${names[r.status]||esc(r.status)}</span></td><td>${r.scanned} / ${r.new_count} / ${r.alert_count}</td><td>${date(r.created_at)}</td><td>${esc(r.message)}${['running','queued'].includes(r.status)?`<br><button class="btn small cancel-run" data-id="${r.id}">停止本次任务</button>`:''}${r.status==='success'&&r.kind==='collect'?`<br>${r.complete?'已到作品列表结尾':'本轮为部分范围扫描'}`:''}</td></tr>`;}).join(''):'<tr><td colspan="5">暂无检查记录。添加账号后可发起第一次检查。</td></tr>'}
const DATE_VALUE=/^\d{4}-\d{2}-\d{2}$/;
function cleanDate(value){return typeof value==='string'&&DATE_VALUE.test(value)?value:''}
function dateRangeError(fromEl,toEl){
 if(fromEl?.validity?.badInput||toEl?.validity?.badInput)return '日期未填完整：请选完年/月/日，或点“清空”';
 const from=fromEl?.value||'',to=toEl?.value||'';
 return from&&to&&from>to?'起始日期不能晚于结束日期':'';
}
function syncDateRange(fromEl,toEl,hintEl,clearEl){
 const from=fromEl.value,to=toEl.value,error=dateRangeError(fromEl,toEl);
 toEl.min=from;fromEl.max=to;
 if(clearEl)clearEl.hidden=!(from||to||fromEl.validity?.badInput||toEl.validity?.badInput);
 if(hintEl){
  const days=from&&to&&!error?Math.round((Date.parse(to)-Date.parse(from))/864e5)+1:0;
  hintEl.textContent=error||(!from&&!to?'不限':days?`共 ${days} 天（含结束日）`:from?'起始日至今':'截至结束日（含当天）');
  hintEl.classList.toggle('error',!!error);
 }
 fromEl.closest?.('.date-range')?.classList.toggle('invalid',!!error);
 return error;
}
function bindDateRange(fromId,toId,hintId,clearId,apply){
 const from=$(fromId),to=$(toId),hint=$(hintId),clear=$(clearId),sync=()=>syncDateRange(from,to,hint,clear);
 for(const input of [from,to]){
  input.addEventListener('click',()=>{try{input.showPicker()}catch{}});
  input.addEventListener('change',()=>{const error=sync();if(error)toast(error,true);else apply()});
 }
 clear.addEventListener('click',()=>{from.value=to.value='';sync();apply()});
 return sync;
}
let videoRequest=0;
async function loadVideos(){const request=++videoRequest,platform=state.platform;const q=new URLSearchParams({platform,page:state.page,sort:$('#sortFilter').value});if(state.showAll)q.set('all','true');q.set('download_status',state.downloadStatus);if(state.downloadStatus!=='downloaded'&&platform==='wx'&&!$('#accountFilter').value)q.set('min_likes','10000');if($('#cohortFilter').value)q.set('cohort',$('#cohortFilter').value);if(state.videoFrom)q.set('published_from',state.videoFrom);if(state.videoTo)q.set('published_to',state.videoTo);if(document.querySelector('[data-mode="hits"]').classList.contains('active'))q.set('over_10k','true');if($('#accountFilter').value)q.set('account_id',$('#accountFilter').value);const ipVal=state.selectedIP||(typeof $==='function'?$('#ipFilter')?.value:'');if(ipVal)q.set('ip_id',ipVal);if($('#likeFilter').value!=='')q.set('min_likes',$('#likeFilter').value);if($('#searchInput').value.trim())q.set('q',$('#searchInput').value.trim());if(document.querySelector('[data-mode="exact"]').classList.contains('active'))q.set('exact_only','true');const data=await api('/videos?'+q);if(state.platform!==platform||request!==videoRequest)return;if(q.get('account_id')&&(data.items||[]).some(v=>String(v.account_id)!==q.get('account_id'))){state.videos=[];state.total=0;$('#videoGrid').textContent='返回作品与所选账号不一致，已停止展示，请刷新重试。';throw Error('返回作品与所选账号不一致')}state.videos=data.items||[];state.total=data.total;if(state.videos.length){try{const videos=state.videos;for(let i=0;i<videos.length;i+=500){const media=await api('/media?ids='+videos.slice(i,i+500).map(v=>v.id).join(','));if(state.platform!==platform||request!==videoRequest)return;state.media={...state.media,...media}}}catch(e){toast('本地下载状态读取失败：'+e.message,true)}}if(!state.showAll&&state.page>Math.max(1,Math.ceil(state.total/24))){state.page=Math.max(1,Math.ceil(state.total/24));return loadVideos()}renderVideos()}
let notificationRequest=0;
function notificationPlatformScope(){
 const selected=typeof $==='function'?$('#notificationPlatformFilter')?.value:'';
 if(['all','wx','dy','xhs'].includes(selected))return selected;
 return selected==='current'?state.platform:'all';
}
async function loadNotifications(){
 const request=++notificationRequest,platform=state.platform;
 const pScope=notificationPlatformScope();
 const q=new URLSearchParams({platform:pScope});
 const kind=(typeof $==='function'?$('#notificationKindFilter')?.value:'')||'';
 if(kind)q.set('kind',kind);
 if(state.notificationFrom)q.set('date_from',state.notificationFrom);
 if(state.notificationTo)q.set('date_to',state.notificationTo);
 const ipVal=state.selectedIP||(typeof $==='function'?$('#ipFilter')?.value:'');
 if(ipVal)q.set('ip_id',ipVal);
 const rows=await api('/notifications?'+q);
 if(platform!==state.platform||request!==notificationRequest)return;
 state.notifications=rows||[];
 if(state.notifications.length&&state.media){
  const ids=state.notifications.map(n=>n.video_id).filter(Boolean);
  if(ids.length){
   try{
    const media=await api('/media?ids='+ids.slice(0,500).join(','));
    if(platform===state.platform&&request===notificationRequest)state.media={...state.media,...media};
   }catch{}
  }
 }
 renderNotifications();
}
async function filterNotifications(reset=false){
 if(reset){$('#notificationFrom').value=$('#notificationTo').value='';if($('#notificationKindFilter'))$('#notificationKindFilter').value='';if($('#notificationPlatformFilter'))$('#notificationPlatformFilter').value='all';}
 if(typeof syncNotificationDates==='function')syncNotificationDates();
 const error=dateRangeError($('#notificationFrom'),$('#notificationTo'));
 if(error){toast(error,true);return}
 state.notificationFrom=$('#notificationFrom').value;state.notificationTo=$('#notificationTo').value;
 if(typeof savePrefs==='function')savePrefs();
 try{await loadNotifications()}catch(e){toast(e.message,true)}
}
async function refresh(){
 if(state.refreshing)return;state.refreshing=true;const platform=state.platform,p='?platform='+platform;
 const runPlatform=$('#runPlatformFilter')?.value==='all'?'?platform=all':p;
 try{
 const [status,overview,accounts,notifications,runs,connection,ips,sched]=await Promise.all([api('/status'),api('/overview'+p),api('/accounts'+p),loadNotifications(),api('/runs'+runPlatform),api(platform==='wx'?'/wechat/connection':'/collector/connection'+p),api('/production/ips').catch(()=>[]),api('/monitor/schedule').catch(()=>null)]);if(state.platform!==platform)return;
 if(platform==='wx')showWechatConnection(connection);else if(platform==='xhs'){state.xhsConnection=connection;$('#connectBtn').classList.toggle('connected',!!connection.configured);$('#connectBtn').textContent=connection.configured?'小红书已连接':'连接小红书 / Cookie';$('#connectBtn').title='已保存本机 Cookie；有效性以最近检查结果为准'}else{state.dyConnection=connection;$('#connectBtn').classList.toggle('connected',!!connection.configured);$('#connectBtn').textContent=connection.configured?'抖音已连接':'连接抖音 / Cookie';$('#connectBtn').title='已保存本机 Cookie；有效性以最近检查结果为准'}
 state.busy=status.busy;state.accounts=accounts||[];state.runs=runs||[];state.ips=ips||[];if(sched){state.schedule=sched;if(typeof renderScheduleSummary==='function')renderScheduleSummary(sched);}if(globalThis.Cart)await globalThis.Cart.sync();if(state.platform!==platform)return;
 $('#liveState').dataset.status=status.busy?'busy':'online';$('#liveState').textContent=status.busy?'● 任务执行中':'● 本地服务已连接';
 $('#statAccounts').textContent=overview.accounts;$('#statEnabled').textContent=overview.enabled+' 个已启用定时检查';$('#statVideos').textContent=overview.videos;$('#statHits').textContent=overview.hits;$('#statAlerts').textContent=overview.alerts;$('#videoCount').textContent=overview.videos;$('#alertDot').hidden=!overview.alerts;$('#busyNotice').hidden=!status.busy;$('#browserLoginBtn').disabled=status.busy;
 renderAccounts();renderNotifications();renderRuns();renderMonitorError();await loadVideos();if(state.copyVideo&&$('#copyDialog').open)try{await loadCopy()}catch(e){copyLoadError(e)}
 }catch(e){if(state.platform===platform){$('#liveState').dataset.status='error';$('#liveState').textContent='● 服务连接异常';toast(e.message,true)}}finally{state.loaded=true;state.refreshing=false;if(state.platform!==platform)refresh()}
}
async function loadRuns(){
 const pScope=$('#runPlatformFilter')?.value==='all'?'all':state.platform;
 if(typeof savePrefs==='function')savePrefs();
 const rows=await api('/runs?platform='+pScope);
 state.runs=rows||[];
 renderRuns();
}
function openAccount(a,author){
 if(state.platform==='wx'&&!a&&!author){openWxAuthor();return}
 state.wxSelected=author||null;state.editing=a?.id||null;
 const f=$('#accountForm');f.reset();$('#formError').textContent='';
 const wx=state.platform==='wx',xhs=state.platform==='xhs';
 $('#dialogTitle').textContent=a?'调整账号监控规则':(wx?'添加视频号对标作者':xhs?'添加小红书对标博主':'添加抖音对标账号');
 f.elements.input.disabled=!!a;
 f.elements.input.placeholder=wx?'请先搜索视频号作者':xhs?'粘贴手机小红书分享链接（xhslink.com）或输入博主昵称':'https://www.douyin.com/user/…';
 f.elements.input.value=wx?(a?.platform_account_id||author?.username||''):(a?.homepage_url||'');
 f.elements.input.disabled=!!a||wx;
 $('#accountInputLabel').textContent=wx?'已选择的视频号作者身份':xhs?'小红书博主分享链接、主页链接或昵称':'账号主页链接';
 $('#accountInputHelp').textContent=wx?'已按唯一身份绑定；需要更换作者请重新搜索。':xhs?'推荐：手机小红书打开博主主页 → 点右上角「···」→「分享」→「复制链接」直接粘贴；或先连接小红书后输入博主昵称。':'请粘贴抖音完整主页链接。';
 $('#accountHelp').textContent=wx?'首次筛出历史大拇指过万作品，后续持续记录新视频与首次过万日期。':xhs?'粘贴手机分享链接或输入博主昵称，设定监控规则，实时追踪图文笔记与视频。':'粘贴抖音主页链接，设定规则。';
 $('#thresholdLabel').textContent=wx?'大拇指门槛（严格大于）':xhs?'点赞门槛（严格大于；收藏不参与）':'点赞门槛（严格大于）';
 f.elements.threshold.disabled=wx;
 if(!a)f.elements.interval_minutes.value=state.schedule?.interval_minutes||60;
 if(wx){f.elements.threshold.value=10000;f.elements.max_items.value=500;}else if(!a&&xhs){f.elements.threshold.value=100;f.elements.max_items.value=100;}
 f.elements.display_name.value=a?.display_name||author?.nickname||'';
 for(const k of ['interval_minutes','threshold','max_items'])if(a)f.elements[k].value=a[k];
 for(const k of ['enabled','notify_new','notify_threshold'])f.elements[k].checked=a?a[k]:true;
 const ipSel=$('#accountIpSelect');if(ipSel){ipSel.innerHTML='<option value="0">未关联生产 IP</option>'+(state.ips||[]).map(i=>`<option value="${i.id}">${esc(i.name)}</option>`).join('');ipSel.value=a?.ip_id?String(a.ip_id):'0';}
 if(f.elements.auto_download)f.elements.auto_download.checked=!!a?.auto_download;
 $('#accountDialog').showModal();
}
function accountData(a){return {display_name:a.display_name,ip_id:a.ip_id||0,auto_download:!!a.auto_download,interval_minutes:a.interval_minutes,threshold:a.threshold,max_items:a.max_items,enabled:a.enabled,notify_new:a.notify_new,notify_threshold:a.notify_threshold}}
$('#accountForm').addEventListener('submit',async e=>{e.preventDefault();const f=e.currentTarget;const button=f.querySelector('[type=submit]');button.disabled=true;const data={input:f.elements.input.value.trim(),display_name:f.elements.display_name.value.trim(),ip_id:Number($('#accountIpSelect')?.value||0),auto_download:!!f.elements.auto_download?.checked};for(const k of ['interval_minutes','threshold','max_items'])data[k]=Number(f.elements[k].value);for(const k of ['enabled','notify_new','notify_threshold'])data[k]=f.elements[k].checked;try{const saved=await api((state.editing?'/accounts/'+state.editing:'/accounts')+'?platform='+state.platform,state.editing?'PATCH':'POST',data);if(!state.editing&&state.platform==='wx'){try{await api('/accounts/'+saved.id+'/check','POST')}catch(e){toast('账号已保存；'+e.message,true)}};$('#accountDialog').close();toast(state.editing?'监控规则已更新':'账号已添加；首次检查将建立历史基线');await refresh()}catch(e){$('#formError').textContent=e.message}finally{button.disabled=false}});
$('#accountForm').elements.input.addEventListener('input',e=>{const val=e.target.value.trim();if(val.includes('80185543890')&&!$('#accountForm').elements.display_name.value){$('#accountForm').elements.display_name.value='徐晶说';return}if(state.platform==='xhs'){const m=val.match(/^(.+?)\s*在小红书收获了/);if(m&&!$('#accountForm').elements.display_name.value){$('#accountForm').elements.display_name.value=m[1].trim();}else if(val&&!val.includes('http')&&!/^[0-9a-fA-F]{24}$/.test(val)&&val.length<=30){$('#accountForm').elements.display_name.value=val;}}});
$('#addBtn').onclick=()=>openAccount();document.querySelectorAll('.close-dialog').forEach(b=>b.onclick=()=>$('#accountDialog').close());
async function openAccountWorks(a){
 state.selectedIP='';$('#ipFilter').value='';$('#accountFilter').value=String(a.id);
 for(const id of ['cohortFilter','publishedFrom','publishedTo','likeFilter','searchInput'])$('#'+id).value='';state.videoFrom=state.videoTo='';if(typeof syncVideoDates==='function')syncVideoDates();
 state.page=1;state.showAll=false;state.downloadStatus='not_downloaded';state.videos=[];state.total=0;
 document.querySelectorAll('[data-mode]').forEach(b=>b.classList.toggle('active',b.dataset.mode==='all'));
 document.querySelectorAll('[data-download-status]').forEach(b=>{const active=b.dataset.downloadStatus==='not_downloaded';b.classList.toggle('active',active);b.setAttribute('aria-selected',String(active))});
 $('#sortFilter').value='newest';switchView('videos');
 $('#videoGrid').textContent=`正在读取「${a.display_name}」的作品…`;$('#resultCount').textContent=a.display_name+' · 正在读取';
 for(const id of ['prevPage','nextPage','prevPageTop','nextPageTop'])$('#'+id).disabled=true;
 renderSelectionBar();
 try{await loadVideos()}catch(e){if(state.view==='videos'&&$('#accountFilter').value===String(a.id))$('#videoGrid').textContent='读取作品失败：'+e.message;throw e}
}
$('#accountList').addEventListener('click',async e=>{if(e.target.id==='emptyAdd'){openAccount();return}const b=e.target.closest('button[data-action]');if(!b)return;const a=account(Number(b.dataset.id));if(!a&&b.dataset.action!=='view-ip')return;try{switch(b.dataset.action){case'view-ip':state.selectedIP=b.dataset.ip||'';if($('#ipFilter'))$('#ipFilter').value=state.selectedIP;if($('#accountFilter'))$('#accountFilter').value='';state.page=1;switchView('videos');await loadVideos();return;case'view-account':await openAccountWorks(a);return;case'link-ip':globalThis.Cart?.openAccount(a);return;case'edit':openAccount(a);return;case'check':b.disabled=true;await api('/accounts/'+a.id+'/check','POST');toast('检查已开始，可在“检查记录”查看结果');break;case'toggle':await api('/accounts/'+a.id,'PATCH',{...accountData(a),enabled:!a.enabled});toast(a.enabled?'自动监控已暂停':'自动监控已启用');break;case'toggle-autodownload':await api('/accounts/'+a.id,'PATCH',{...accountData(a),auto_download:!a.auto_download});toast(a.auto_download?`已关闭「${a.display_name}」达标自动下载`:`已开启「${a.display_name}」达标自动下载`);break;case'delete':state.deleting=a.id;$('#deleteDialog').showModal();return}await refresh()}catch(e){toast(e.message,true);b.disabled=false}});
$('#cancelDelete').onclick=()=>$('#deleteDialog').close();$('#confirmDelete').onclick=async()=>{try{await api('/accounts/'+state.deleting,'DELETE');$('#deleteDialog').close();state.page=1;toast('账号和本地记录已删除');await refresh()}catch(e){toast(e.message,true)}};
function setConnectionMode(mode){document.querySelectorAll('[data-connection-mode]').forEach(b=>b.classList.toggle('active',b.dataset.connectionMode===mode));$('#browserConnection').hidden=mode!=='browser';$('#connectionForm').hidden=mode!=='cookie'}
function showConnectionStatus(data){const xhs=state.platform==='xhs';const pName=xhs?'小红书':'抖音';if(xhs){state.xhsConnection=data;$('#connectBtn').classList.toggle('connected',!!data.configured);$('#connectBtn').textContent=data.configured?'小红书已连接':'连接小红书 / Cookie'}else if(state.platform==='dy'){state.dyConnection=data;$('#connectBtn').classList.toggle('connected',!!data.configured);$('#connectBtn').textContent=data.configured?'抖音已连接':'连接抖音 / Cookie'}$('#connectionStatus').textContent=data.configured?'已保存手动 Cookie · 更新于 '+date(data.updated_at)+' · 有效性以检查结果为准':`当前使用专用窗口扫码登录${pName}；以登录任务和采集结果确认是否成功`;setConnectionMode(data.mode)}
async function openConnection(mode){const button=$('#connectBtn');button.disabled=true;const xhs=state.platform==='xhs';const pName=xhs?'小红书':'抖音';const pQuery=xhs?'?platform=xhs':'?platform=dy';try{const data=await api('/collector/connection'+pQuery);$('#connectionForm').reset();$('#connectionError').textContent='';$('#connectionTitle').textContent=pName+'登录配置';const browserDesc=$('#browserConnection p');if(browserDesc)browserDesc.textContent=`在项目专用 Chrome 窗口登录${pName}，程序会保存这个窗口的登录态。`;$('#browserLoginBtn').textContent=`打开专用${pName}登录窗口 →`;const help=$('#connectionForm .connection-help');if(help)help.innerHTML=xhs?'<strong>从已登录的小红书浏览器取得凭据</strong><ol><li>打开小红书网页版（www.xiaohongshu.com）并完成登录，按 ⌥⌘I（Windows：F12）打开开发者工具。</li><li>进入 Network / 网络，刷新博主主页或发现页，点击任意 www.xiaohongshu.com 或 edith.xiaohongshu.com 请求。</li><li>在 Headers / 标头面板展开 Request Headers / 请求标头，复制包含 web_session 或 a1 的完整 Cookie 和 User-Agent，分别粘贴到下方。</li></ol><span>保存后图文笔记与视频笔记监控将自动复用此凭据。</span>':'<strong>从已登录的抖音浏览器取得凭据</strong><ol><li>打开抖音网页版并登录，按 ⌥⌘I（Windows：F12）打开开发者工具。</li><li>进入 Network / 网络，在筛选框输入 aweme/post，再刷新对标账号主页，选择 www.douyin.com 的作品请求。不要选择 mcs.zijieapi.com 统计请求。</li><li>在 Headers / 标头面板向下滚动，展开 Request Headers / 请求标头（不是 Response headers），复制 Cookie 和 User-Agent 的完整值，分别粘贴到下方。</li></ol><span>这里填写完整 Cookie，单个 msToken 或第三方 API Token 不适用。</span>';showConnectionStatus(data);if(mode)setConnectionMode(mode);$('#connectionDialog').showModal()}catch(e){toast(e.message,true)}finally{button.disabled=false}}
$('#connectBtn').onclick=()=>{
 if(state.platform!=='wx')return openConnection();
 if(!state.wxConnection?.configured)return openWechatLogin();
 $('#wxIdentity').scrollIntoView({behavior:'smooth',block:'center'});$('#wxVerifyBtn').focus({preventScroll:true});
};
$('#copyConnection').onclick=async()=>{const id=state.copyVideo,wx=state.copyPlatform==='wx';$('#copyDialog').close();if(wx){document.querySelector('[data-video-download="'+id+'"]')?.click()}else await openConnection()};
document.querySelectorAll('[data-connection-mode]').forEach(b=>b.onclick=()=>setConnectionMode(b.dataset.connectionMode));
$('#closeConnection').onclick=$('#cancelConnection').onclick=()=>$('#connectionDialog').close();
$('#connectionDialog').addEventListener('close',()=>{$('#connectionForm').reset();$('#connectionError').textContent=''});
$('#connectionForm').addEventListener('submit',async e=>{e.preventDefault();const f=e.currentTarget,button=f.querySelector('[type=submit]');button.disabled=true;$('#connectionError').textContent='';const xhs=state.platform==='xhs';const pQuery=xhs?'?platform=xhs':'?platform=dy';try{await api('/collector/connection'+pQuery,'PUT',{mode:'cookie',cookie:f.elements.cookie.value.trim(),user_agent:f.elements.user_agent.value.trim()});f.reset();$('#connectionDialog').close();toast('Cookie 已保存在本机；后续检查自动复用，请点击“立即检查”验证');await refresh()}catch(e){$('#connectionError').textContent=e.message}finally{button.disabled=false}});
$('#browserLoginBtn').onclick=async()=>{const b=$('#browserLoginBtn');b.disabled=true;const xhs=state.platform==='xhs';const pQuery=xhs?'?platform=xhs':'?platform=dy';const pName=xhs?'小红书':'抖音';try{await api('/collector/connection'+pQuery,'PUT',{mode:'browser'});await api('/collector/login'+pQuery,'POST');$('#connectionDialog').close();toast(`已打开专用 Chrome 窗口，请在该窗口登录${pName}`);await refresh();switchView('runs')}catch(e){toast(e.message,true)}finally{b.disabled=state.busy}};
$('#notificationReset').onclick=()=>filterNotifications(true);
const syncNotificationDates=bindDateRange('#notificationFrom','#notificationTo','#notificationDateHint','#notificationDateClear',()=>filterNotifications());
if($('#notificationKindFilter'))$('#notificationKindFilter').onchange=()=>filterNotifications();
if($('#notificationPlatformFilter'))$('#notificationPlatformFilter').onchange=()=>filterNotifications();
if($('#runPlatformFilter'))$('#runPlatformFilter').onchange=()=>loadRuns().catch(e=>toast(e.message,true));
$('#markRead').onclick=async()=>{const pScope=notificationPlatformScope();try{await api('/notifications/read?platform='+pScope,'POST');await refresh()}catch(e){toast(e.message,true)}};
document.querySelectorAll('nav button').forEach(b=>b.onclick=()=>switchView(b.dataset.view,b.dataset.prodTab||''));
function selectVideoMode(mode){
 document.querySelectorAll('[data-mode]').forEach(b=>b.classList.toggle('active',b.dataset.mode===mode));
 state.downloadStatus=mode==='downloaded'?'downloaded':'not_downloaded';
 state.showAll=false;
 if(mode==='hits')$('#sortFilter').value='over_date';
 return applyFilters();
}
document.querySelectorAll('[data-mode]').forEach(b=>b.onclick=()=>selectVideoMode(b.dataset.mode));
async function applyFilters(announce=false){
 state.page=1;
 const doc=typeof document!=='undefined'?document:null;
 const btn=doc?.getElementById?.('filterBtn'),grid=doc?.getElementById?.('videoGrid'),cnt=doc?.getElementById?.('resultCount');
 if(btn){btn.disabled=true;btn.textContent='筛选中…';}
 if(grid?.classList)grid.classList.add('is-loading');
 if(cnt)cnt.textContent='正在筛选加载…';
 if(typeof globalProgress!=='undefined')globalProgress.start();
 try{
  await loadVideos();
  if(announce&&typeof toast==='function')toast(`已筛选更新：共 ${num(state.total)} 条内容`);
 }catch(e){
  toast(e.message,true);
 }finally{
  if(typeof globalProgress!=='undefined')globalProgress.done();
  if(btn){btn.disabled=false;btn.textContent='筛选';}
  if(grid?.classList)grid.classList.remove('is-loading');
 }
}
function commitVideoDates(){
 const from=$('#publishedFrom'),to=$('#publishedTo'),error=dateRangeError(from,to);
 if(error){toast(error,true);return false}
 state.videoFrom=from.value;state.videoTo=to.value;return true;
}
function presetFromDate(preset){
 if(preset==='all')return '';
 const d=new Date(new Date().toLocaleString('en-US',{timeZone:'Asia/Shanghai'}));
 if(preset==='3m')d.setMonth(d.getMonth()-3);
 else if(preset==='6m')d.setMonth(d.getMonth()-6);
 else if(preset==='1y')d.setFullYear(d.getFullYear()-1);
 else return '';
 return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;
}
function syncDatePresetButtons(){
 const from=$('#publishedFrom')?.value||'',to=$('#publishedTo')?.value||'';
 document.querySelectorAll('[data-date-preset]').forEach(b=>{
  const p=b.dataset.datePreset;
  const active=!to&&(p==='all'?!from:from===presetFromDate(p));
  b.classList.toggle('active',active);
  b.setAttribute('aria-pressed',String(active));
 });
}
const _rawSyncVideoDates=bindDateRange('#publishedFrom','#publishedTo','#videoDateHint','#videoDateClear',()=>{syncDatePresetButtons();if(commitVideoDates())applyFilters()});
function syncVideoDates(){_rawSyncVideoDates();syncDatePresetButtons();}
document.querySelectorAll('[data-date-preset]').forEach(b=>b.onclick=()=>{
 const from=$('#publishedFrom'),to=$('#publishedTo');
 if(!from||!to)return;
 from.value=presetFromDate(b.dataset.datePreset);
 to.value='';
 syncVideoDates();
 if(commitVideoDates())applyFilters(true);
});
$('#filterBtn').onclick=()=>{syncVideoDates();if(commitVideoDates())applyFilters(true)};$('#searchInput').onkeydown=e=>{if(e.key==='Enter')applyFilters(true)};$('#accountFilter').onchange=()=>applyFilters();$('#sortFilter').onchange=()=>applyFilters();$('#cohortFilter').onchange=()=>applyFilters();
$('#showAllVideos').onclick=async()=>{const previous=state.showAll;state.showAll=!previous;state.page=1;try{await globalProgress.wrap(()=>loadVideos())}catch(e){state.showAll=previous;toast(e.message,true)}};
$('#prevPage').onclick=async()=>{state.page--;await globalProgress.wrap(()=>loadVideos());window.scrollTo({top:220,behavior:'smooth'})};$('#nextPage').onclick=async()=>{state.page++;await globalProgress.wrap(()=>loadVideos());window.scrollTo({top:220,behavior:'smooth'})};
$('#prevPageTop').onclick=$('#prevPage').onclick;$('#nextPageTop').onclick=$('#nextPage').onclick;
$('#dateLabel').textContent=new Date().toLocaleDateString('zh-CN',{timeZone:'Asia/Shanghai',year:'numeric',month:'long',day:'numeric',weekday:'long'});
const PREFS_KEY='automoney.ui_prefs.v1';
function savePrefs(){
 try{
  const prefs={
   platform:state.platform,
   view:state.view,
   notificationPlatform:$('#notificationPlatformFilter')?.value??'all',
   notificationKind:$('#notificationKindFilter')?.value??'threshold',
   notificationFrom:state.notificationFrom||'',
   notificationTo:state.notificationTo||'',
   runPlatform:$('#runPlatformFilter')?.value??'all',
   defaultInterval:state.schedule?.interval_minutes||Number($('#quickIntervalSelect')?.value)||60
  };
  localStorage.setItem(PREFS_KEY,JSON.stringify(prefs));
 }catch{}
}
function restorePrefs(){
 try{
  const raw=localStorage.getItem(PREFS_KEY);
  const prefs=raw?JSON.parse(raw):{};
  if(['wx','dy','xhs'].includes(prefs.platform))state.platform=prefs.platform;
  if(['videos','cart','accounts','notifications','runs','production','wxsearch','keywordpools','localai'].includes(prefs.view))state.view=prefs.view;
  if($('#notificationPlatformFilter')){
   const saved=prefs.notificationPlatform==='current'?state.platform:prefs.notificationPlatform;
   $('#notificationPlatformFilter').value=['all','wx','dy','xhs'].includes(saved)?saved:'all';
  }
  if($('#notificationKindFilter'))$('#notificationKindFilter').value=prefs.notificationKind!==undefined?prefs.notificationKind:'threshold';
  let savedFrom=cleanDate(prefs.notificationFrom),savedTo=cleanDate(prefs.notificationTo);
  if(savedFrom&&savedTo&&savedFrom>savedTo)savedFrom=savedTo='';
  state.notificationFrom=savedFrom;state.notificationTo=savedTo;
  if($('#notificationFrom'))$('#notificationFrom').value=savedFrom;
  if($('#notificationTo'))$('#notificationTo').value=savedTo;
  if($('#runPlatformFilter'))$('#runPlatformFilter').value=prefs.runPlatform||'all';
 }catch{}
}
restorePrefs();syncNotificationDates();setPlatform(state.platform);setInterval(refresh,5000);

$('#runList').addEventListener('click',async e=>{const b=e.target.closest('.cancel-run');if(!b)return;try{await api('/runs/'+b.dataset.id+'/cancel','POST');toast('已请求停止任务');await refresh()}catch(e){toast(e.message,true)}});

function copyLoadError(e){$('#copyState').textContent='暂时无法读取提取状态';$('#copyError').textContent=e.message;$('#copyStart').disabled=false;$('#copyStart').textContent='重新连接并读取';$('#copyCancel').hidden=true;$('#copyStart').hidden=false}
async function loadCopy(){
 const id=state.copyVideo;if(!id)return;
 const data=await api('/videos/'+id+'/transcript');if(state.copyVideo!==id||!$('#copyDialog').open)return;
 state.copyData=data;const job=data.job,active=['queued','running'].includes(job.status),done=job.status==='success';
 const isXhsNote=state.copyPlatform==='xhs'&&data.video?.nonce==='normal';
 $('#copyTitle').textContent=isXhsNote?'笔记图文文案':'视频文案';
 $('#copyConnection').textContent=state.copyPlatform==='wx'?'视频号下载 / 登录':state.copyPlatform==='xhs'?'小红书连接设置':'抖音连接设置';
 $('#copyState').textContent=job.status==='not_started'?(isXhsNote?'尚未提取笔记正文':'尚未提取视频口播'):job.stage||job.status;
 $('#copyError').textContent=job.error||data.tools_error||'';if(job.error)showActionError(job.error);
 $('#copyStart').disabled=active||!data.tools_ready;$('#copyStart').textContent=done?'已提取，结果已保存在本机':job.status==='error'||job.status==='interrupted'?(isXhsNote?'重新提取正文':'重新提取口播'):(isXhsNote?'提取笔记正文':'提取视频口播');if(done)$('#copyStart').disabled=true;
 $('#copyCancel').hidden=!active;$('#copyStart').hidden=done||active;$('#copyConnection').hidden=!(job.error||data.tools_error);
 if($('#transcriptText').value!==job.text)$('#transcriptText').value=job.text||'';
 $('#copyTranscript').disabled=!done;
 for(const [selector,format]of [['#downloadTranscript','txt'],['#downloadSubtitle','srt']]){const link=$(selector);link.hidden=!done||(format==='srt'&&!job.srt);link.href='/api/v1/videos/'+id+'/transcript/download?format='+format;link.setAttribute('download','transcript-'+id+'.'+format)}
 return data;
}
async function startCopy(){if(!state.copyVideo)return;$('#copyStart').disabled=true;$('#copyError').textContent='';try{await api('/videos/'+state.copyVideo+'/transcript','POST');await loadCopy()}catch(e){$('#copyError').textContent=e.message;showActionError(e.message);$('#copyStart').disabled=false}}
document.addEventListener('click',async e=>{const b=e.target.closest('[data-extract]');if(!b)return;state.copyVideo=Number(b.dataset.extract);state.copyPlatform=state.platform;state.copyData=null;$('#copyTitle').textContent=state.platform==='xhs'?'提取文案':'视频文案';$('#transcriptText').value='';$('#copyState').textContent='正在读取…';$('#copyError').textContent='';$('#copyStart').disabled=true;$('#copyStart').hidden=false;$('#copyConnection').hidden=true;$('#copyCancel').hidden=true;$('#downloadTranscript').hidden=true;$('#downloadSubtitle').hidden=true;$('#copyDialog').showModal();try{const data=await loadCopy();if((data?.job.status==='not_started'||(state.platform==='xhs'&&data?.job.status==='error'&&/小红书笔记下载暂未接入/.test(data?.job.error||'')))&&data.tools_ready)await startCopy()}catch(e){copyLoadError(e)}});
$('#closeCopy').onclick=()=>$('#copyDialog').close();$('#copyDialog').addEventListener('close',()=>{state.copyVideo=null;state.copyData=null});
$('#copyStart').onclick=async()=>{if($('#copyStart').textContent==='重新连接并读取'){try{await loadCopy()}catch(e){copyLoadError(e)}}else await startCopy()};
$('#copyCancel').onclick=async()=>{try{await api('/videos/'+state.copyVideo+'/transcript/cancel','POST');toast('已请求停止文案提取');await loadCopy()}catch(e){$('#copyError').textContent=e.message}};
async function copyText(selector){const field=$(selector);if(!field.value)return;try{await navigator.clipboard.writeText(field.value);toast('已复制')}catch{field.select();toast('请按 ⌘C 或 Ctrl+C 复制选中的文案')}}
$('#copyTranscript').onclick=()=>copyText('#transcriptText');

function setPlatform(platform){
 if(platform!=='wx'&&(state.view==='wxsearch'||state.view==='keywordpools'))state.view='videos';
 if($('#wxSearchNav'))$('#wxSearchNav').hidden=platform!=='wx';
 if($('#keywordPoolsNav'))$('#keywordPoolsNav').hidden=platform!=='wx';
 state.platform=platform;state.page=1;state.showAll=false;state.accounts=[];state.videos=[];state.notifications=[];state.runs=[];$('#accountFilter').innerHTML='<option value="">全部对标账号</option>';$('#cohortFilter').value='';$('#publishedFrom').value=$('#publishedTo').value=$('#likeFilter').value='';state.videoFrom=state.videoTo='';if(typeof syncVideoDates==='function')syncVideoDates();$('#videoGrid').innerHTML='正在读取当前平台…';$('#accountList').innerHTML='正在读取当前平台…';$('#notificationList').innerHTML='';$('#runList').innerHTML='';
 document.querySelectorAll('[data-platform]').forEach(b=>{const selected=b.dataset.platform===platform;b.classList.toggle('active',selected);b.setAttribute('aria-selected',String(selected))});
 const wx=platform==='wx',xhs=platform==='xhs';
 $('#metricFilterLabel').textContent=wx?'大拇指 >':'点赞 >';
 $('#metricSortOption').textContent=wx?'大拇指最多':'点赞最多';
 if($('#statVideosLabel'))$('#statVideosLabel').textContent=xhs?'已收录图文/视频':'已收录视频';
 if($('#statHitsLabel'))$('#statHitsLabel').textContent=wx?'大拇指过万':xhs?'过万爆款候选':'点赞过万';
 if($('#modeAllBtn'))$('#modeAllBtn').textContent=xhs?'全部笔记（图文+视频）':'全部视频';
 if($('#modeHitsBtn'))$('#modeHitsBtn').textContent=wx?'大拇指过万':xhs?'过万记录':'点赞过万';
 const conn=wx?state.wxConnection:xhs?state.xhsConnection:state.dyConnection;
 $('#connectBtn').classList.toggle('connected',!!conn?.configured);
 $('#wechatWorkspace').hidden=!wx;$('#douyinWorkspace').hidden=false;$('#addBtn').hidden=false;$('#videoCount').hidden=false;$('#alertDot').hidden=true;
 $('#connectBtn').textContent=wx?(conn?.configured?'视频号已连接 · '+(conn.identity?.nickname||'投手账号'):'连接视频号'):(xhs?(conn?.configured?'小红书已连接':'连接小红书 / Cookie'):(conn?.configured?'抖音已连接':'连接抖音 / Cookie'));
 $('#pageTitle').textContent=wx?'从视频号，发现下一个好内容':xhs?'从小红书，发现爆款图文与视频':'发现值得研究的好内容';
 $('#pageDesc').textContent=wx?'先连接微信投手账号，为视频号对标监控做好准备。':xhs?'监控优质对标博主，第一时间捕捉起量图文与爆款视频。':'把关注变成洞察，让每一条有价值的内容，都被看见。';
 if(typeof savePrefs==='function')savePrefs();
 switchView(state.view);refresh();
}
document.querySelectorAll('[data-platform]').forEach(b=>b.onclick=()=>setPlatform(b.dataset.platform));
function showWechatConnection(data){
 state.wxConnection=data;
 if(state.platform==='wx'){
  $('#connectBtn').classList.toggle('connected',!!data.configured);
  $('#connectBtn').textContent=data.configured?'视频号已连接 · '+(data.identity?.nickname||'投手账号'):'连接视频号';
  $('#connectBtn').title=data.configured?'已保存本机会话，点击查看连接信息；可用“核验会话”确认当前有效性':'扫码连接微信投手账号';
 }
 $('#wxIdentity').textContent=data.configured?(data.identity.nickname||'视频号投手账号'):'尚未连接视频号';
 $('#wxConnectionState').textContent=data.configured?'本机已保存会话 · 可点击“核验会话”确认当前有效性':'请先扫码连接微信投手账号。';
 $('#wxVerifiedAt').textContent=data.configured?'上次身份核验：'+date(data.verified_at)+' · '+data.identity.username:'';
 $('#wxLoginBtn').textContent=data.configured?'重新扫码':'微信扫码登录 →';$('#wxVerifyBtn').hidden=$('#wxDisconnectBtn').hidden=!data.configured;
}
async function refreshWechat(){
 if(state.wxRefreshing)return;state.wxRefreshing=true;
 try{const data=await api('/wechat/connection');if(state.platform!=='wx')return;showWechatConnection(data);$('#liveState').dataset.status='online';$('#liveState').textContent='● 本地服务已连接';$('#wxPageError').textContent=''}catch(e){if(state.platform==='wx'){$('#wxPageError').textContent=e.message;$('#liveState').dataset.status='error';$('#liveState').textContent='● 服务连接异常'}}finally{state.wxRefreshing=false}
}
let wxLoginEpoch=0,wxLoginID=null,wxPollTimer,wxPollFailures=0,wxLoginDeadline=0;
const wxLoginMessages={waiting:'等待微信扫码',scanned:'已扫码，请在手机上确认登录',success:'连接成功，投手身份已核验并保存在本机',expired:'二维码已过期，请刷新二维码',unknown:'微信返回了未确认的状态，请稍候或刷新二维码'};
async function generateWechatQR(){
 const epoch=++wxLoginEpoch;clearTimeout(wxPollTimer);const previous=wxLoginID;wxLoginID=null;
 $('#wxQRImage').hidden=true;$('#wxQRImage').removeAttribute('src');$('#wxLoginError').textContent='';$('#wxQRExpiry').textContent='';$('#wxRetryPoll').hidden=true;$('#wxLoginState').textContent='正在获取二维码…';$('#wxRefreshQR').disabled=true;
 try{if(previous)await api('/wechat/login/cancel','POST',{id:previous});const data=await api('/wechat/login','POST');if(epoch!==wxLoginEpoch||!$('#wxLoginDialog').open){await api('/wechat/login/cancel','POST',{id:data.id});return}
 wxLoginID=data.id;wxPollFailures=0;wxLoginDeadline=Date.parse(data.expires_at)||Date.now()+300000;$('#wxQRImage').src=data.qr_image;$('#wxQRImage').hidden=false;$('#wxLoginState').textContent=wxLoginMessages.waiting;$('#wxQRExpiry').textContent='本次二维码有效至 '+date(data.expires_at)+'，以微信返回状态为准。';wxPollTimer=setTimeout(pollWechatLogin,2000);
 }catch(e){if(epoch===wxLoginEpoch){$('#wxLoginState').textContent='二维码获取失败，请重试';$('#wxLoginError').textContent=e.message}}finally{if(epoch===wxLoginEpoch)$('#wxRefreshQR').disabled=false}
}
function openWechatLogin(){if($('#wxLoginDialog').open)return;$('#wxLoginDialog').showModal();generateWechatQR()}
async function pollWechatLogin(){
 clearTimeout(wxPollTimer);if(!wxLoginID||!$('#wxLoginDialog').open)return;const epoch=wxLoginEpoch,id=wxLoginID;$('#wxRetryPoll').hidden=true;
 try{const data=await api('/wechat/login/poll','POST',{id});if(epoch!==wxLoginEpoch||!$('#wxLoginDialog').open)return;
 wxPollFailures=0;$('#wxLoginError').textContent='';$('#wxLoginState').textContent=wxLoginMessages[data.state]||wxLoginMessages.unknown;
 if(data.state==='success'||data.state==='expired'){$('#wxQRImage').hidden=true;$('#wxQRImage').removeAttribute('src');$('#wxQRExpiry').textContent='';if(data.state==='success'){wxLoginID=null;if(state.actionError?.platform==='wx')state.actionError=null;$('#wxLoginDialog').close();toast('视频号连接成功');await refreshWechat();renderMonitorError()}return}
 wxPollTimer=setTimeout(pollWechatLogin,2000);
 }catch(e){if(epoch===wxLoginEpoch&&$('#wxLoginDialog').open){$('#wxLoginError').textContent=e.message;const recover=e.retryable===true&&Date.now()<wxLoginDeadline;$('#wxRetryPoll').hidden=recover;if(recover){wxPollFailures++;$('#wxLoginState').textContent='网络暂时波动，正在自动恢复扫码状态…';wxPollTimer=setTimeout(pollWechatLogin,Math.min(10000,2000*wxPollFailures));}}}
}
$('#wxLoginBtn').onclick=openWechatLogin;$('#wxRefreshQR').onclick=generateWechatQR;$('#wxRetryPoll').onclick=pollWechatLogin;$('#wxCloseLogin').onclick=()=>$('#wxLoginDialog').close();
$('#wxLoginDialog').addEventListener('close',()=>{++wxLoginEpoch;clearTimeout(wxPollTimer);const id=wxLoginID;wxLoginID=null;$('#wxQRImage').removeAttribute('src');$('#wxQRImage').hidden=true;$('#wxRefreshQR').disabled=false;if(id)api('/wechat/login/cancel','POST',{id}).catch(()=>{})});
$('#wxVerifyBtn').onclick=async()=>{const b=$('#wxVerifyBtn');b.disabled=true;$('#wxPageError').textContent='';try{const data=await api('/wechat/connection/verify','POST');showWechatConnection(data);$('#wxConnectionState').textContent='会话有效，微信投手身份核验通过'}catch(e){await refreshWechat();$('#wxPageError').textContent=e.message}finally{b.disabled=false}};
$('#wxDisconnectBtn').onclick=async()=>{const b=$('#wxDisconnectBtn');b.disabled=true;try{await api('/wechat/connection','DELETE');showWechatConnection({configured:false});$('#wxPageError').textContent='';toast('视频号会话已从本机移除')}catch(e){$('#wxPageError').textContent=e.message}finally{b.disabled=false}};

let wxAuthors=[],wxAuthorGroups=[],wxAuthorSelected=new Map(),wxAuthorEpoch=0,wxAuthorBusy=false;
function parseWxAuthorQueries(value){
 const queries=[...new Set(value.split(/[\n\r,，;；]+/).map(s=>s.trim()).filter(Boolean))];
 if(!queries.length)throw Error('请输入作者昵称');
 if(queries.length>20)throw Error('每批最多20个昵称');
 if(queries.some(s=>[...s].length>80))throw Error('每个昵称最多80个字');
 return queries;
}
function wxAuthorExists(id){return state.accounts.some(a=>a.platform==='wx'&&a.platform_account_id===id)}
function updateWxAuthorSelection(){
 const choices=wxAuthors.filter(a=>!wxAuthorExists(a.username));
 const selected=choices.filter(a=>wxAuthorSelected.has(a.username)).length;
 $('#wxAuthorAdd').textContent='添加选中作者（'+wxAuthorSelected.size+'）';
 $('#wxAuthorAdd').disabled=wxAuthorBusy||!wxAuthorSelected.size;
 $('#wxAuthorSelectAll').checked=!!choices.length&&selected===choices.length;
 $('#wxAuthorSelectAll').indeterminate=selected>0&&selected<choices.length;
 $('#wxAuthorSelectAll').disabled=wxAuthorBusy||!choices.length;
}
function renderWxAuthors(){
 wxAuthors=[...new Map(wxAuthorGroups.flatMap(g=>g.items).map(a=>[a.username,a])).values()];
 $('#wxAuthorResults').innerHTML=wxAuthorGroups.map((g,i)=>`<section class="wx-author-group"><h3>${esc(g.query)}</h3>${g.error?`<p class="form-error">${esc(g.error)}</p>`:''}${g.items.map(a=>{const exists=wxAuthorExists(a.username);return `<label class="account-row wx-author-choice"><input type="checkbox" data-wx-author-id="${esc(a.username)}" ${wxAuthorSelected.has(a.username)?'checked':''} ${exists||wxAuthorBusy?'disabled':''}>${safeCover(a.avatar)?`<img src="${safeCover(a.avatar)}" width="40" height="40" referrerpolicy="no-referrer" alt="作者头像">`:''}<span class="account-info"><strong>${esc(a.nickname)}${exists?' · 已添加':''}</strong><span title="${esc(a.signature||'暂无简介')}">${esc(a.signature||'暂无简介')}</span><small class="finder-id" title="${esc(a.username)}">${esc(a.username)}</small></span></label>`}).join('')}${!g.items.length&&!g.error?(g.page?'<p>未找到作者</p>':'<p>等待搜索结果…</p>'):''}${g.error||(g.page<50&&g.page*5<g.total)?`<button class="btn small" data-wx-author-more="${i}" ${wxAuthorBusy?'disabled':''}>${g.error?'重试搜索':'更多结果'}</button>`:''}</section>`).join('');
 $('#wxAuthorBatch').hidden=!wxAuthors.length;updateWxAuthorSelection();
}
function setWxAuthorBusy(value){wxAuthorBusy=value;$('#wxAuthorSearch').disabled=value;$('#wxAuthorInterval').disabled=value;renderWxAuthors()}
function openWxAuthor(){
 ++wxAuthorEpoch;wxAuthorGroups=[];wxAuthors=[];wxAuthorSelected.clear();wxAuthorBusy=false;
 $('#wxAuthorError').textContent='';$('#wxAuthorProgress').textContent='';$('#wxAuthorInterval').value=60;
 setWxAuthorBusy(false);$('#wxAuthorDialog').showModal();$('#wxAuthorQuery').focus();
}
async function fetchWxAuthorGroup(group,page){
 try{const data=await api('/wechat/authors/search','POST',{query:group.query,page});group.items=[...new Map([...group.items,...(data.items||[])].map(a=>[a.username,a])).values()];group.page=page;group.total=data.total;group.error=''}
 catch(e){group.error=e.message}
}
async function searchWxAuthors(){
 if(wxAuthorBusy)return;let queries;try{queries=parseWxAuthorQueries($('#wxAuthorQuery').value)}catch(e){$('#wxAuthorError').textContent=e.message;return}
 const epoch=++wxAuthorEpoch;wxAuthorGroups=queries.map(query=>({query,items:[],page:0,total:0,error:''}));wxAuthorSelected.clear();$('#wxAuthorError').textContent='';setWxAuthorBusy(true);
 try{for(let i=0;i<wxAuthorGroups.length;i++){const group=wxAuthorGroups[i];$('#wxAuthorProgress').textContent='正在搜索 '+(i+1)+' / '+queries.length+'：'+group.query;await fetchWxAuthorGroup(group,1);if(epoch!==wxAuthorEpoch)return;renderWxAuthors()}
 $('#wxAuthorProgress').textContent='搜索完成：'+wxAuthors.length+' 位作者，请勾选要监控的账号。'}
 finally{if(epoch===wxAuthorEpoch)setWxAuthorBusy(false)}
}
async function addWxAuthors(){
 if(wxAuthorBusy)return;const interval=Number($('#wxAuthorInterval').value);
 if(!Number.isInteger(interval)||interval<5||interval>10080){$('#wxAuthorError').textContent='检查间隔为5至10080分钟';return}
 const authors=[...wxAuthorSelected.values()];if(!authors.length)return;
 const epoch=wxAuthorEpoch;let count=0;const errors=[];$('#wxAuthorError').textContent='';setWxAuthorBusy(true);
 try{for(const a of authors){if(epoch!==wxAuthorEpoch)break;
 $('#wxAuthorProgress').textContent='正在添加：'+a.nickname;
 try{const autoDl=!!$('#wxAuthorAutoDownload')?.checked;const saved=await api('/accounts?platform=wx','POST',{input:a.username,display_name:a.nickname,interval_minutes:interval,threshold:10000,max_items:500,enabled:true,auto_download:autoDl,notify_new:true,notify_threshold:true});if(state.platform==='wx'&&!state.accounts.some(x=>x.id===saved.id))state.accounts.push(saved);wxAuthorSelected.delete(a.username);count++}
 catch(e){errors.push(a.nickname+'：'+e.message)}
 if(epoch===wxAuthorEpoch)renderWxAuthors();}
 if(epoch===wxAuthorEpoch){$('#wxAuthorError').textContent=errors.join('\n');$('#wxAuthorProgress').textContent='已添加 '+count+' 位作者'+(errors.length?'，'+errors.length+' 位失败，可重试。':'，已开启自动监控。');if(!errors.length){$('#wxAuthorDialog').close();toast('已添加 '+count+' 位作者，已开启自动监控')}}
 }finally{if(epoch===wxAuthorEpoch)setWxAuthorBusy(false);await refresh()}
}
$('#wxAuthorForm').onsubmit=e=>{e.preventDefault();searchWxAuthors()};
$('#closeWxAuthor').onclick=()=>$('#wxAuthorDialog').close();
$('#wxAuthorDialog').addEventListener('close',()=>{++wxAuthorEpoch;wxAuthorBusy=false});
$('#wxAuthorResults').addEventListener('change',e=>{
 const id=e.target.dataset.wxAuthorId;if(!id||wxAuthorBusy)return;
 const author=wxAuthors.find(a=>a.username===id);if(!author||wxAuthorExists(id))return;
 if(e.target.checked)wxAuthorSelected.set(id,author);else wxAuthorSelected.delete(id);renderWxAuthors();
});
$('#wxAuthorResults').addEventListener('click',async e=>{
 const b=e.target.closest('[data-wx-author-more]');if(!b||wxAuthorBusy)return;
 const group=wxAuthorGroups[Number(b.dataset.wxAuthorMore)],epoch=wxAuthorEpoch;setWxAuthorBusy(true);
 try{await fetchWxAuthorGroup(group,group.page+1)}finally{if(epoch===wxAuthorEpoch)setWxAuthorBusy(false)}
});
$('#wxAuthorSelectAll').onchange=e=>{if(wxAuthorBusy)return;for(const a of wxAuthors){if(wxAuthorExists(a.username))continue;if(e.target.checked)wxAuthorSelected.set(a.username,a);else wxAuthorSelected.delete(a.username)}renderWxAuthors()};
$('#wxAuthorAdd').onclick=addWxAuthors;
let wxShareEpoch=0;
async function resolveWechatShare(e){
 const b=e.target.closest('[data-wx-share]');if(!b)return;e.preventDefault();const epoch=++wxShareEpoch;
 $('#wxShareError').textContent='';$('#wxShareStatus').textContent='正在取得微信官方分享链接…';$('#wxShareQR').hidden=true;$('#wxShareQR').removeAttribute('src');$('#wxShareURL').value='';$('#wxShareOpen').hidden=true;$('#wxShareCopy').disabled=true;
 if(!$('#wxShareDialog').open)$('#wxShareDialog').showModal();
 try{const data=await api('/wechat/videos/'+b.dataset.wxShare+'/share','POST');if(epoch!==wxShareEpoch||!$('#wxShareDialog').open)return;const link=safeLink(data.url);if(link==='#')throw Error('分享链接格式无效');$('#wxShareURL').value=data.url;$('#wxShareOpen').href=data.direct_url&&safeLink(data.direct_url)!=='#'?data.direct_url:data.url;$('#wxShareOpen').hidden=false;$('#wxShareCopy').disabled=false;$('#wxShareQR').src=data.qr_image;$('#wxShareQR').hidden=!data.qr_image;$('#wxShareStatus').textContent='分享链接已取得，可在电脑打开，或用手机微信扫一扫。'}catch(e){if(epoch===wxShareEpoch){$('#wxShareStatus').textContent='分享链接获取失败';$('#wxShareError').textContent=e.message}}
}
$('#wxShareClose').onclick=()=>$('#wxShareDialog').close();$('#wxShareDialog').addEventListener('close',()=>{++wxShareEpoch;$('#wxShareQR').removeAttribute('src');$('#wxShareURL').value=''});$('#wxShareCopy').onclick=()=>copyText('#wxShareURL');
$('#videoGrid').addEventListener('click',resolveWechatShare);$('#notificationList').addEventListener('click',resolveWechatShare);

let mediaVideo=null,mediaTimer,mediaEpoch=0,mediaPlatform="dy",yuanbaoTimer,yuanbaoQRShown=false;
function renderMedia(job){
 if(mediaVideo){state.media[mediaVideo]=job;renderVideos()}
 const active=job.status==='running',done=job.status==='success';
 if(mediaPlatform==='wx'&&job.error&&/元宝.*(登录|会话|凭据)|登录元宝/.test(job.error)){$('#yuanbaoLogin').hidden=false;$('#yuanbaoState').hidden=false}
 $('#mediaStatus').textContent=done?'视频已保存到本机，可下载MP4文件'+(job.bytes?'（'+(job.bytes/1024/1024).toFixed(1)+' MB）':''):active?'正在下载视频，关闭弹窗后仍会继续…':'尚未下载';
 $('#mediaError').textContent=job.error||'';if(job.error)showActionError(job.error);$('#mediaRetry').hidden=active||done;$('#mediaRetry').textContent=job.status==='error'?'重试下载':'开始下载';$('#mediaSave').hidden=!done;
 if(done){$('#yuanbaoLogin').hidden=true;$('#yuanbaoState').hidden=true;$('#yuanbaoCancel').hidden=true;$('#yuanbaoQRPanel').hidden=true;clearTimeout(yuanbaoTimer);$('#mediaSave').href='/api/v1/videos/'+mediaVideo+'/media/file';$('#mediaSave').setAttribute('download',job.filename)}
}
async function loadMedia(start=false){
 const id=mediaVideo,epoch=mediaEpoch;if(!id||!$('#mediaDialog').open)return;
 try{let job=await api('/videos/'+id+'/media',start?'POST':'GET');if(mediaVideo!==id||epoch!==mediaEpoch||!$('#mediaDialog').open)return;renderMedia(job);if(job.status==='running'){clearTimeout(mediaTimer);mediaTimer=setTimeout(()=>loadMedia(),1500)}}catch(e){if(mediaVideo===id&&epoch===mediaEpoch&&$('#mediaDialog').open){$('#mediaStatus').textContent='下载未完成';$('#mediaError').textContent=e.message;showActionError(e.message);$('#mediaRetry').hidden=false;$('#mediaRetry').textContent='重试下载'}}
}
document.addEventListener('click',async e=>{
 const b=e.target.closest('[data-video-download]');if(!b)return;
 ++mediaEpoch;mediaPlatform=b.dataset.mediaPlatform||state.platform||'dy';
 $('#mediaTitle').textContent=mediaPlatform==='wx'?'下载视频号视频':mediaPlatform==='xhs'?'下载小红书视频':'下载抖音视频';
 $('#mediaHint').textContent=mediaPlatform==='wx'?'通过元宝网页版解析分享链接，无需安装元宝电脑 App；已保存会话会自动复用。完成后点“保存MP4”，支持150MB、30分钟以内普通视频。':mediaPlatform==='xhs'?'使用已保存的小红书登录状态下载视频笔记。下载完成后点“保存MP4”，支持150MB、30分钟以内视频。':'使用已保存的抖音登录状态。下载完成后点“保存MP4”，支持150MB、30分钟以内视频。';
 $('#yuanbaoLogin').hidden=true;$('#yuanbaoState').hidden=true;$('#yuanbaoState').textContent='';$('#yuanbaoCancel').hidden=true;$('#yuanbaoQRPanel').hidden=true;$('#yuanbaoQR').hidden=true;$('#yuanbaoQR').removeAttribute('src');yuanbaoQRShown=false;
 mediaVideo=b.dataset.videoDownload;const openEpoch=mediaEpoch;clearTimeout(mediaTimer);clearTimeout(yuanbaoTimer);$('#yuanbaoLogin').disabled=false;$('#mediaStatus').textContent='正在检查本机视频…';$('#mediaError').textContent='';$('#mediaSave').hidden=true;$('#mediaRetry').hidden=true;$('#mediaDialog').showModal();if(state.media?.[mediaVideo]?.status==='success'){await loadMedia();return}if(mediaPlatform==='wx'){
  try{const c=await api('/yuanbao/connection');if(openEpoch!==mediaEpoch||!$('#mediaDialog').open)return;await showYuanbao(c);if(!c.configured&&state.media?.[mediaVideo]?.status!=='success'){$('#mediaStatus').textContent='需要先登录元宝下载会话';await showYuanbao(c);return}}catch(e){$('#mediaError').textContent=e.message;return}
 }
 await loadMedia(true);
});
$('#mediaClose').onclick=()=>$('#mediaDialog').close();$('#mediaDialog').addEventListener('close',()=>{++mediaEpoch;clearTimeout(mediaTimer);clearTimeout(yuanbaoTimer);mediaVideo=null;$('#yuanbaoQR').removeAttribute('src');yuanbaoQRShown=false});$('#mediaRetry').onclick=()=>loadMedia(true);

async function showYuanbao(c){
 if(mediaPlatform!=='wx'||!$('#mediaDialog').open)return;
 const active=c.state==='starting'||c.state==='waiting';
 $('#yuanbaoLogin').hidden=!!c.configured&&!active;$('#yuanbaoState').hidden=false;
 $('#yuanbaoState').textContent=c.error||(c.state==='starting'?'正在从元宝官方获取登录二维码，请稍候…':c.state==='waiting'?'请直接用微信扫描下面的元宝官方二维码，并在手机确认。保存会话后自动尝试下载。':c.configured?'本机已保存元宝会话，有效性以实际下载结果为准。':'点击“获取元宝登录二维码”，直接在这里扫码，无需找其他窗口。');
 $('#yuanbaoLogin').disabled=active;$('#yuanbaoLogin').textContent=c.configured?'重新获取元宝二维码':'获取元宝登录二维码';$('#yuanbaoCancel').hidden=!active;
 $('#yuanbaoQRPanel').hidden=!c.qr_ready;$('#yuanbaoQR').hidden=!c.qr_ready;
 if(c.qr_ready&&!yuanbaoQRShown){$('#yuanbaoQR').src='/api/v1/yuanbao/login/qr?t='+Date.now();yuanbaoQRShown=true}
 if(!c.qr_ready){$('#yuanbaoQR').removeAttribute('src');yuanbaoQRShown=false}
 if(active){clearTimeout(yuanbaoTimer);yuanbaoTimer=setTimeout(pollYuanbao,1500)}
}
async function pollYuanbao(){
 const epoch=mediaEpoch;if(!$('#mediaDialog').open||mediaPlatform!=='wx')return;
 try{const c=await api('/yuanbao/connection');if(epoch!==mediaEpoch)return;await showYuanbao(c);if(c.state==='saved'&&c.configured)await loadMedia(true)}catch(e){$('#mediaError').textContent=e.message;$('#yuanbaoLogin').disabled=false}
}
$('#yuanbaoLogin').onclick=async()=>{const epoch=mediaEpoch;$('#yuanbaoLogin').disabled=true;try{yuanbaoQRShown=false;$('#yuanbaoQR').removeAttribute('src');const c=await api('/yuanbao/login','POST');if(epoch===mediaEpoch)await showYuanbao(c)}catch(e){$('#mediaError').textContent=e.message;$('#yuanbaoLogin').disabled=false}};
$('#yuanbaoCancel').onclick=async()=>{clearTimeout(yuanbaoTimer);try{await api('/yuanbao/login/cancel','POST');await pollYuanbao()}catch(e){$('#mediaError').textContent=e.message}};

// Published descriptions are available locally; they are separate from speech transcription.
$('#videoGrid').addEventListener('click',e=>{
 const button=e.target.closest('[data-caption]');if(!button)return;
 const video=state.videos.find(v=>v.id===Number(button.dataset.caption));if(!video)return;
 $('#publishedCaptionTitle').textContent='发布文案 · '+(account(video.account_id)?.display_name||'未知账号');
 $('#publishedCaptionText').value=video.title||'';
 $('#publishedCaptionDialog').showModal();
});
$('#closePublishedCaption').onclick=()=>$('#publishedCaptionDialog').close();
$('#copyPublishedCaption').onclick=()=>copyText('#publishedCaptionText');

let commentsVideoID=0,commentsEpoch=0;
async function loadComments(id){
 const epoch=++commentsEpoch;commentsVideoID=id;
 const video=state.videos.find(v=>v.id===id);
 if($('#commentsTitle'))$('#commentsTitle').textContent='笔记评论 · '+(video?.title||'小红书笔记');
 if($('#commentsState'))$('#commentsState').textContent='正在从拉取小红书评论与最新互动数…';
 if($('#commentsError'))$('#commentsError').textContent='';
 if($('#commentsText'))$('#commentsText').value='';
 if($('#refreshComments'))$('#refreshComments').disabled=true;
 if($('#copyComments'))$('#copyComments').disabled=true;
 try{
  const res=await api('/videos/'+id+'/comments','POST');
  if(epoch!==commentsEpoch||!$('#commentsDialog')?.open)return;
  if(video){
   if(res.likes>0)video.likes=res.likes;
   if(res.favorites>=0)video.favorites=res.favorites;
   if(res.total>=0)video.comments=res.total;
   if(res.shares>=0)video.shares=res.shares;
   renderVideos();
  }
  const list=res.comments||[];
  $('#commentsState').textContent=`共 ${num(res.total||list.length)} 条评论 · 已拉取 ${list.length} 条一级评论（含回复）`;
  const lines=list.map((c,idx)=>{
   const ip=c.ip_location?` · ${c.ip_location}`:'';
   const t=c.create_time?` · ${date(new Date(c.create_time).toISOString())}`:'';
   const head=`${idx+1}. ${c.nickname}（👍 ${c.likes||0}${ip}${t}）：\n${c.content}`;
   const subs=(c.sub_comments||[]).map(sc=>`   ↳ ${sc.nickname}（👍 ${sc.likes||0}${sc.ip_location?' · '+sc.ip_location:''}）：${sc.content}`).join('\n');
   return subs?head+'\n'+subs:head;
  });
  $('#commentsText').value=lines.length?lines.join('\n\n'):'该笔记暂无评论';
  $('#copyComments').disabled=!lines.length;
 }catch(e){
  if(epoch===commentsEpoch&&$('#commentsDialog')?.open){
   $('#commentsState').textContent='评论拉取未完成';
   $('#commentsError').textContent=e.message;
  }
 }finally{
  if(epoch===commentsEpoch&&$('#refreshComments'))$('#refreshComments').disabled=false;
 }
}
document.addEventListener('click',e=>{
 const b=e.target.closest('[data-comments]');if(!b)return;e.preventDefault();
 const id=Number(b.dataset.comments);if(!id||!$('#commentsDialog'))return;
 $('#commentsDialog').showModal();loadComments(id);
});
if($('#closeComments'))$('#closeComments').onclick=()=>$('#commentsDialog').close();
if($('#commentsDialog'))$('#commentsDialog').addEventListener('close',()=>{++commentsEpoch;commentsVideoID=0});
if($('#refreshComments'))$('#refreshComments').onclick=()=>{if(commentsVideoID)loadComments(commentsVideoID)};
if($('#copyComments'))$('#copyComments').onclick=()=>copyText('#commentsText');

function showActionError(message){
 state.actionError={platform:state.platform,message};renderMonitorError();
}
function renderMonitorError(){
 const isAuthError=message=>/(会话.*失效|登录.*失效|重新扫码|尚未.*登录|尚未连接|Cookie.*无效|登录凭据|验证提示|安全保护验证)/.test(message.replace(/(?:网络异常|这)不代表登录失效|Token\s*未失效/g,''));
 const connObj=state.platform==='wx'?state.wxConnection:state.platform==='xhs'?state.xhsConnection:state.dyConnection;
 const verified=connObj?.configured?Date.parse(state.platform==='wx'?connObj.verified_at:connObj.updated_at):NaN;
 const failed=state.accounts.find(a=>a.last_status==='error'&&a.last_error&&!(isAuthError(a.last_error)&&Date.parse(a.last_checked_at)<verified));
 const action=state.actionError?.platform===state.platform?state.actionError.message:'';
 const message=action||(failed?failed.display_name+'：'+failed.last_error:'');
 const panel=$('#monitorError');panel.hidden=!message;
 const pTitle=state.platform==='wx'?'视频号':state.platform==='xhs'?'小红书':'抖音';
 $('#monitorErrorText').textContent=message?(pTitle+'异常：'+message):'';
 const authError=isAuthError(message);
 $('#monitorErrorConnection').textContent=authError?'重新登录':'连接信息';
 if(message&&authError){
  $('#connectBtn').classList.remove('connected');$('#connectBtn').textContent=pTitle+'登录需检查';
 }
}
$('#monitorErrorConnection').onclick=()=>{if(state.platform==='wx'&&state.actionError?.message.includes('元宝'))document.querySelector('[data-video-download]')?.click();else if(state.platform==='wx')openWechatLogin();else openConnection()};
$('#monitorErrorRuns').onclick=()=>switchView('runs');
$('#monitorErrorDismiss').onclick=()=>{state.actionError=null;$('#monitorError').hidden=true};
document.addEventListener('click',async e=>{
 const button=e.target.closest('[data-local-play]');if(!button)return;e.preventDefault();e.stopPropagation();
 const id=Number(button.dataset.localPlay);const video=globalThis.Cart?.find(id)||state.videos.find(v=>v.id===id)||state.notifications.find(n=>n.video_id===id);
 $('#localPlayerTitle').textContent=video?.title||button.dataset.title||'本地视频';$('#localPlayerError').textContent='';
 const player=$('#localPlayer');player.src='/api/v1/videos/'+id+'/media/play';player.poster='/api/v1/videos/'+id+'/media/poster';
 $('#localPlayerSave').href='/api/v1/videos/'+id+'/media/file';$('#localPlayerDialog').showModal();
 try{await player.play()}catch{$('#localPlayerError').textContent='点击播放按钮开始播放；如加载失败，请重新检查本机文件。'}
},true);
$('#closeLocalPlayer').onclick=()=>$('#localPlayerDialog').close();
$('#localPlayerDialog').addEventListener('close',()=>{const player=$('#localPlayer');player.pause();player.removeAttribute('src');player.load()});
$('#localPlayer').addEventListener('error',()=>{$('#localPlayerError').textContent='本机视频加载失败，请检查视频文件或重新下载。'});

function renderSelectionBar(){
 if(typeof $ !== 'function')return;
 const bar=$('#selectionBar');if(!bar)return;
 for(const id of state.selectedVideos||[])if(state.media?.[id]?.status==='success')state.selectedVideos.delete(id);
 const count=globalThis.Cart?globalThis.Cart.count():(state.selectedVideos?.size||0);
 bar.hidden=count===0||!['videos','notifications'].includes(state.view)&&!state.batchDownloading||state.view==='videos'&&state.downloadStatus==='downloaded'&&!state.batchDownloading;
 const countEl=$('#selectedCount');if(countEl)countEl.textContent=count;
}
document.addEventListener('click',async e=>{
 const b=e.target.closest('[data-cart-video]');if(!b)return;
 const vid=Number(b.dataset.cartVideo);if(!vid||state.media?.[vid]?.status==='success'||state.view==='videos'&&state.downloadStatus!=='not_downloaded')return;
 if(globalThis.Cart){await globalThis.Cart.toggle(vid);return;}
 if(state.selectedVideos.has(vid))state.selectedVideos.delete(vid);
 else state.selectedVideos.add(vid);
 renderSelectionBar();
 if(state.view==='videos')renderVideos();
 else if(state.view==='notifications')renderNotifications();
});
if($('#selectAllPageBtn'))$('#selectAllPageBtn').onclick=async()=>{
 if(globalThis.Cart){const ids=state.view==='videos'&&state.downloadStatus==='not_downloaded'?state.videos.filter(v=>state.media?.[v.id]?.status!=='success'&&!(state.platform==='xhs'&&v.nonce==='normal')).map(v=>v.id):state.view==='notifications'?state.notifications.filter(n=>state.media?.[n.video_id]?.status!=='success').map(n=>n.video_id):[];try{await globalThis.Cart.add(ids);toast('本页已加入购物车')}catch(e){toast(e.message,true)}return;}
 if(state.view==='videos'){if(state.downloadStatus!=='not_downloaded')return;state.videos.forEach(v=>{if(state.media?.[v.id]?.status!=='success'&&!(state.platform==='xhs'&&v.nonce==='normal'))state.selectedVideos.add(v.id)});renderVideos();}
 else if(state.view==='notifications'){state.notifications.forEach(n=>{if(n.video_id&&state.media?.[n.video_id]?.status!=='success')state.selectedVideos.add(n.video_id)});renderNotifications();}
 renderSelectionBar();toast(`已将本页视频加入选品（共 ${state.selectedVideos.size} 条）`);
};
if($('#clearSelectionBtn'))$('#clearSelectionBtn').onclick=async()=>{
 if(globalThis.Cart){try{await globalThis.Cart.clear()}catch(e){toast(e.message,true)}return;}
 state.selectedVideos.clear();renderSelectionBar();
 if(state.view==='videos')renderVideos();else if(state.view==='notifications')renderNotifications();
};
if($('#batchDownloadBtn'))$('#batchDownloadBtn').onclick=async()=>{
 if(state.batchDownloading)return;
 const ids=globalThis.Cart?globalThis.Cart.idsForDownload():Array.from(state.selectedVideos);
 if(!ids.length){toast('请先选择要下载的视频',true);return}
 const toDownload=ids.filter(id=>state.media?.[id]?.status!=='success');
 if(!toDownload.length){toast('所选视频均已在本地，点“播放”即可观看');return}
 state.batchDownloading=true;
 const btn=$('#batchDownloadBtn'),statusEl=$('#batchDownloadStatus');
 const cartBtn=$('#cartDownload'),progWrap=$('#cartProgressWrap'),progText=$('#cartProgressText'),progPct=$('#cartProgressPct'),progFill=$('#cartProgressFill');
 const setCartProgress=(done,total,text)=>{
  const pct=total?Math.round((done/total)*100):0;
  if(progWrap)progWrap.hidden=false;
  if(progText)progText.textContent=text;
  if(progPct)progPct.textContent=pct+'%';
  if(progFill)progFill.style.width=pct+'%';
 };
 btn.disabled=true;if(cartBtn)cartBtn.disabled=true;statusEl.hidden=false;
 setCartProgress(0,toDownload.length,`准备下载 ${toDownload.length} 条视频…`);
 let successCount=0,failCount=0;
 for(let i=0;i<toDownload.length;i++){
  const id=toDownload[i];
  const v=globalThis.Cart?.find(id)||state.videos.find(item=>item.id===id)||state.notifications.find(item=>item.video_id===id);
  const title=v?.title?`《${v.title.slice(0,10)}…》`:`视频 ${id}`;
  const msg=`正在下载 (${i+1}/${toDownload.length})：${title}`;
  statusEl.textContent=msg;
  setCartProgress(i,toDownload.length,msg);
  try{
   await api('/videos/'+id+'/media','POST');
   let attempts=0,finished=false;
   while(attempts<40&&!finished){
    await new Promise(r=>setTimeout(r,1500));
    attempts++;
    const j=await api('/videos/'+id+'/media');
    state.media[id]=j;
    if(j.status==='success'){finished=true;successCount++;}
    else if(j.status==='error'){finished=true;failCount++;}
   }
   if(!finished)failCount++;
  }catch(e){failCount++;}
  setCartProgress(i+1,toDownload.length,`已完成 ${i+1}/${toDownload.length}：${title}`);
  if(state.view==='videos')renderVideos();else if(state.view==='notifications')renderNotifications();
 }
 state.batchDownloading=false;btn.disabled=false;if(cartBtn)cartBtn.disabled=false;statusEl.hidden=true;
 if(progWrap)progWrap.hidden=true;
 toast(`批量下载完成：成功 ${successCount} 个${failCount?`，失败 ${failCount} 个`:''}`);
 if(globalThis.Cart)await globalThis.Cart.sync();renderSelectionBar();if(state.view==='videos')await loadVideos();
};
if($('#ipFilter'))$('#ipFilter').onchange=async e=>{
 state.selectedIP=e.target.value;state.page=1;await loadVideos();
};

let framesID=0,framesPage=1,framesJob=null,framesTimer=null,framesEpoch=0;
function framesQuery(){return '?'+new URLSearchParams({mode:$('#framesMode').value,count:$('#framesCount').value,interval:$('#framesInterval').value})}
function frameSettingsChanged(){framesEpoch++;clearTimeout(framesTimer);framesJob=null;framesPage=1;renderFrames();loadFrames()}
function renderFrames(){
 const j=framesJob||{status:'not_started',count:0};const running=j.status==='running',success=j.status==='success';
 $('#framesStatus').textContent=running?`正在下载、切片或打包 · 已提取 ${num(j.count)} 张`:success?`已完成 ${num(j.count)} 张 · ${(j.bytes/1048576).toFixed(1)} MB 图片`:'设置数量或时间间隔后，点击开始提取。';
 $('#framesError').textContent=j.error||'';$('#startFrames').hidden=running||success;$('#startFrames').disabled=false;
 $('#startFrames').textContent=j.status==='error'?'重新切片':'开始提取';$('#cancelFrames').hidden=!running;$('#saveFrames').hidden=!success;
 $('#saveFrames').href='/api/v1/videos/'+framesID+'/frames/archive'+framesQuery();$('#framesPager').hidden=!success;
 $('#framesMode').disabled=running;$('#framesCount').disabled=running;$('#framesInterval').disabled=running;$('#framesCountLabel').hidden=$('#framesMode').value!=='count';$('#framesIntervalLabel').hidden=$('#framesMode').value!=='interval';
 const pages=Math.max(1,Math.ceil(j.count/48));framesPage=Math.min(framesPage,pages);
 $('#framesPage').textContent=`${framesPage} / ${pages} 页`;$('#framesPrev').disabled=framesPage<=1;$('#framesNext').disabled=framesPage>=pages;
 $('#framesGrid').innerHTML=success?Array.from({length:Math.min(48,j.count-(framesPage-1)*48)},(_,i)=>{
  const n=(framesPage-1)*48+i+1,url='/api/v1/videos/'+framesID+'/frames/images/'+n+framesQuery();
  return `<a href="${url}" target="_blank" rel="noopener" title="打开原尺寸图片"><img loading="lazy" src="${url}" alt="第 ${n} 张"><span>第 ${num(n)} 张</span></a>`;
 }).join(''):'';
}
async function loadFrames(method='GET',suffix=''){
 clearTimeout(framesTimer);const epoch=framesEpoch,id=framesID;
 try{
  const j=await api('/videos/'+id+'/frames'+suffix+framesQuery(),method);if(epoch!==framesEpoch)return;
  framesJob=j;renderFrames();if(j.status==='running'&&$('#framesDialog').open)framesTimer=setTimeout(()=>loadFrames(),1500);
 }catch(e){if(epoch!==framesEpoch)return;$('#framesError').textContent=e.message;$('#startFrames').disabled=false;$('#startFrames').hidden=false;$('#startFrames').textContent='重新读取 / 开始';}
}
document.addEventListener('click',e=>{
 const b=e.target.closest('[data-frames]');if(!b)return;
 $('#framesMode').value='count';$('#framesCount').value='30';$('#framesInterval').value='5';framesEpoch++;framesID=Number(b.dataset.frames);framesPage=1;framesJob=null;clearTimeout(framesTimer);
 $('#framesTitle').textContent='视频切片 · '+(state.videos.find(v=>v.id===framesID)?.title||'视频');
 renderFrames();$('#framesDialog').showModal();loadFrames();
});
$('#startFrames').onclick=()=>{$('#startFrames').disabled=true;loadFrames('POST')};
$('#cancelFrames').onclick=()=>loadFrames('POST','/cancel');
$('#closeFrames').onclick=()=>$('#framesDialog').close();
$('#framesDialog').addEventListener('close',()=>{framesEpoch++;clearTimeout(framesTimer)});
$('#framesPrev').onclick=()=>{framesPage--;renderFrames()};$('#framesNext').onclick=()=>{framesPage++;renderFrames()};

for(const selector of ["#framesMode","#framesCount","#framesInterval"])$(selector).onchange=frameSettingsChanged;

let scheduleEditingDirty=false;
function renderScheduleSummary(sched){
 if(!sched)return;
 const accs=sched.accounts||[];
 const enabledAccs=accs.filter(a=>a.enabled);
 const intervals=[...new Set(enabledAccs.map(a=>a.interval_minutes))];
 const intText=intervals.length===1?`每 ${intervals[0]} 分钟`:intervals.length>1?`每 ${Math.min(...intervals)}~${Math.max(...intervals)} 分钟`:`默认每 ${sched.interval_minutes||60} 分钟`;
 const winText=(sched.window_start==='00:00'&&sched.window_end==='23:59')?'全天 (00:00-23:59)':`${sched.window_start||'00:00'}-${sched.window_end||'23:59'}`;
 const lastStr=sched.last_checked_at?date(sched.last_checked_at):'尚未检查';
 const nextStr=sched.next_check_at?date(sched.next_check_at):'暂无待检';
 if($('#topScheduleSummary'))$('#topScheduleSummary').textContent=`⏱ ${intText} · 时段 ${winText} · 下次检查 ${nextStr}`;
 if($('#schedSummaryText'))$('#schedSummaryText').textContent=`当前周期：${intText} · 活跃时段：${winText}${sched.in_window===false?'（当前在静默时段）':''} · 最近检查：${lastStr} · 下次自动检查：${nextStr}`;
 if(!scheduleEditingDirty){
  const curInt=intervals.length===1?intervals[0]:(sched.interval_minutes||60);
  const sel=$('#quickIntervalSelect');
  if(sel){
   const presets=['15','30','60','120','180','240','360','720','1440'];
   if(presets.includes(String(curInt))){sel.value=String(curInt);if($('#quickCustomIntervalWrap'))$('#quickCustomIntervalWrap').hidden=true;}
   else{sel.value='custom';if($('#quickCustomIntervalWrap'))$('#quickCustomIntervalWrap').hidden=false;if($('#quickCustomIntervalInput'))$('#quickCustomIntervalInput').value=String(curInt);}
  }
  if($('#quickWindowStart'))$('#quickWindowStart').value=sched.window_start||'00:00';
  if($('#quickWindowEnd'))$('#quickWindowEnd').value=sched.window_end||'23:59';
 }
}
if($('#quickIntervalSelect'))$('#quickIntervalSelect').onchange=e=>{
 scheduleEditingDirty=true;
 const isCustom=e.target.value==='custom';
 if($('#quickCustomIntervalWrap'))$('#quickCustomIntervalWrap').hidden=!isCustom;
 if(!isCustom&&$('#quickCustomIntervalInput'))$('#quickCustomIntervalInput').value=e.target.value;
};
for(const s of ['#quickCustomIntervalInput','#quickWindowStart','#quickWindowEnd']){if($(s))$(s).oninput=()=>{scheduleEditingDirty=true;};}
if($('#quickSaveScheduleBtn'))$('#quickSaveScheduleBtn').onclick=async()=>{
 const btn=$('#quickSaveScheduleBtn');btn.disabled=true;
 try{
  const selVal=$('#quickIntervalSelect')?.value||'60';
  const interval=selVal==='custom'?Number($('#quickCustomIntervalInput')?.value||60):Number(selVal);
  const wStart=$('#quickWindowStart')?.value||'00:00';
  const wEnd=$('#quickWindowEnd')?.value||'23:59';
  const res=await api('/monitor/schedule','PUT',{scope:'all',interval_minutes:interval,window_start:wStart,window_end:wEnd});
  scheduleEditingDirty=false;
  if(state.schedule)state.schedule.interval_minutes=interval;
  savePrefs();
  toast(`已保存监控时间：每 ${interval} 分钟自动检查（时段 ${wStart}-${wEnd}，已同步 ${res.updated||0} 个账号）`);
  await refresh();
 }catch(e){toast(e.message,true)}finally{btn.disabled=false}
};
async function openScheduleDialog(focusAccountId=0){
 $('#scheduleFormError').textContent='';
 let sched=state.schedule;
 try{sched=await api('/monitor/schedule');state.schedule=sched;}catch(e){toast(e.message,true);return}
 $('#scheduleScopeSelect').value=focusAccountId?'custom':'all';
 $('#scheduleIntervalInput').value=sched.interval_minutes||60;
 $('#scheduleWindowStart').value=sched.window_start||'00:00';
 $('#scheduleWindowEnd').value=sched.window_end||'23:59';
 const accs=sched.accounts||[];
 $('#scheduleAccountsList').innerHTML=accs.length?accs.map(a=>`<div class="schedule-account-item" ${Number(focusAccountId)===a.id?'style="border-color:#ee6a3b;background:#fffaf6"':''}><div class="sched-acc-meta">${platformBadge(a.platform)} <strong>${esc(a.display_name)}</strong><small>上次：${date(a.last_checked_at)} · 下次：${a.enabled?date(a.next_check_at):'已暂停'}</small></div><label><input type="checkbox" data-sched-acc-enabled="${a.id}" ${a.enabled?'checked':''}>启用</label><label>每 <input type="number" min="5" max="10080" data-sched-acc-interval="${a.id}" value="${a.interval_minutes||60}"> 分钟</label></div>`).join(''):'<p class="muted">暂无监控账号</p>';
 $('#scheduleDialog').showModal();
 if(focusAccountId){const el=$(`[data-sched-acc-interval="${focusAccountId}"]`);if(el){el.focus();el.select();}}
}
if($('#openScheduleDialogBtn'))$('#openScheduleDialogBtn').onclick=()=>openScheduleDialog();
if($('#topOpenScheduleBtn'))$('#topOpenScheduleBtn').onclick=()=>openScheduleDialog();
if($('#accountsScheduleBtn'))$('#accountsScheduleBtn').onclick=()=>openScheduleDialog();
if($('#closeScheduleDialog'))$('#closeScheduleDialog').onclick=()=>$('#scheduleDialog').close();
if($('#cancelScheduleDialog'))$('#cancelScheduleDialog').onclick=()=>$('#scheduleDialog').close();
document.addEventListener('click',e=>{
 const presetBtn=e.target.closest('[data-sched-preset]');
 if(presetBtn){
  const v=presetBtn.dataset.schedPreset;
  $('#scheduleIntervalInput').value=v;
  const scope=$('#scheduleScopeSelect').value;
  document.querySelectorAll('[data-sched-acc-interval]').forEach(inp=>{inp.value=v});
  return;
 }
 const winBtn=e.target.closest('[data-sched-window]');
 if(winBtn){
  const [ws,we]=winBtn.dataset.schedWindow.split(',');
  $('#scheduleWindowStart').value=ws;$('#scheduleWindowEnd').value=we;
  return;
 }
 const rowBtn=e.target.closest('[data-sched-account]');
 if(rowBtn){
  openScheduleDialog(Number(rowBtn.dataset.schedAccount));
 }
});
if($('#scheduleScopeSelect'))$('#scheduleScopeSelect').onchange=e=>{
 if(e.target.value==='all'){
  const v=$('#scheduleIntervalInput').value;
  document.querySelectorAll('[data-sched-acc-interval]').forEach(inp=>{inp.value=v});
 }
};
if($('#scheduleIntervalInput'))$('#scheduleIntervalInput').oninput=e=>{
 const scope=$('#scheduleScopeSelect').value;
 if(scope==='all'){
  document.querySelectorAll('[data-sched-acc-interval]').forEach(inp=>{inp.value=e.target.value});
 }
};
if($('#scheduleForm'))$('#scheduleForm').onsubmit=async e=>{
 e.preventDefault();
 const btn=$('#saveScheduleDialogBtn');btn.disabled=true;$('#scheduleFormError').textContent='';
 try{
  const scope=$('#scheduleScopeSelect').value;
  const interval=Number($('#scheduleIntervalInput').value||60);
  const wStart=$('#scheduleWindowStart').value||'00:00';
  const wEnd=$('#scheduleWindowEnd').value||'23:59';
  const accountIntervals={},accountEnabled={};
  document.querySelectorAll('[data-sched-acc-interval]').forEach(inp=>{
   accountIntervals[inp.dataset.schedAccInterval]=Number(inp.value||60);
  });
  document.querySelectorAll('[data-sched-acc-enabled]').forEach(chk=>{
   accountEnabled[chk.dataset.schedAccEnabled]=!!chk.checked;
  });
  const payload={scope,interval_minutes:interval,window_start:wStart,window_end:wEnd,account_enabled:accountEnabled};
  if(scope==='custom')payload.account_intervals=accountIntervals;
  const res=await api('/monitor/schedule','PUT',payload);
  scheduleEditingDirty=false;
  $('#scheduleDialog').close();
  savePrefs();
  toast(`监控时间已更新（已同步 ${res.updated||0} 个对标账号）`);
  await refresh();
 }catch(err){$('#scheduleFormError').textContent=err.message}finally{btn.disabled=false}
};
