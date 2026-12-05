'use strict';
(() => {
 const labels={unchecked:'未检测 · 去检测',not_installed:'未安装 · 去连接',checking:'检测中',connected:'上次检测可用',auth_error:'认证不可用 · 去连接',error:'检测未通过 · 查看引导',unavailable:'状态未知'};
 const SETUP_CMD_MAKE='make workbuddy-setup';
 const SETUP_CMD_WIN='cd /d D:\\autoMoney\\.local\\runtime\\workbuddy && npm install --no-audit --no-fund --ignore-scripts @tencent-ai/codebuddy-code@2.184.0';
 const SETUP_CMD=navigator.platform&&/Win/i.test(navigator.platform)?SETUP_CMD_WIN:SETUP_CMD_MAKE;
 let status=null,verifying=false,timer=null;
 const chip=document.createElement('button');chip.type='button';chip.id='workbuddyChip';chip.className='btn subtle wb-connection-chip';chip.setAttribute('aria-haspopup','dialog');chip.innerHTML='<i aria-hidden="true"></i><span>WorkBuddy CLI：读取中</span>';
 const anchor=document.querySelector('#connectBtn');(anchor?.parentElement||document.querySelector('.top-actions')).insertBefore(chip,anchor);
 const dialog=document.createElement('dialog');dialog.id='workbuddyConnectionDialog';dialog.setAttribute('aria-labelledby','workbuddyConnectionTitle');
 dialog.innerHTML=`
<div class="dialog-heading"><div><span class="eyebrow">WORKBUDDY CLI</span><h2 id="workbuddyConnectionTitle">WorkBuddy 连接引导</h2></div><button type="button" class="icon-btn" data-wb-close aria-label="关闭">×</button></div>
<p class="wb-sub">场景换装、文案裂变等本机能力依赖 WorkBuddy CLI。桌面已登录不等于 CLI 可用；请按下面步骤装好后再检测。</p>
<div id="workbuddyConnectionState" class="wb-state" role="status"></div>
<p id="workbuddyConnectionMessage"></p>
<p id="workbuddyConnectionTime" class="muted"></p>
<section id="workbuddyGuide" class="wb-guide" aria-label="连接步骤">
 <h3>连接步骤</h3>
 <ol>
  <li><strong>安装并登录桌面版</strong>：安装 WorkBuddy（Windows 常见路径 <code>%LOCALAPPDATA%\\Programs\\WorkBuddy</code>），打开应用完成登录。</li>
  <li><strong>安装本仓库完整 CLI</strong>：桌面内置 Lite 入口无法读取登录态。请先进入仓库目录 <code>D:\\autoMoney</code>（不要在用户主目录执行）。有 make 时用 <code>${SETUP_CMD_MAKE}</code>；Windows 无 make 时在 cmd 执行：
   <div class="wb-cmd"><code id="workbuddySetupCmd">${SETUP_CMD}</code><button type="button" class="btn small" id="workbuddyCopySetup">复制命令</button></div>
   会装到 <code>D:\\autoMoney\\.local\\runtime\\workbuddy</code>（完整 <code>@tencent-ai/codebuddy-code</code>）。装完回本页点「重新检查安装」。
  </li>
  <li><strong>重新检查 → 检测连接</strong>：装好后点「重新检查安装」；状态变为已安装后再点「检测连接」（会发一次短文本，可能计费；通过只证明文字通道，不保证生图/视频）。</li>
 </ol>
 <p class="muted">详情见仓库 <code>docs/WorkBuddy-CLI连接说明.md</code>。也可设环境变量 <code>WORKBUDDY_NODE</code> / <code>WORKBUDDY_CLI_ENTRY</code> 指向自定义入口。</p>
</section>
<div class="dialog-footer">
 <button type="button" class="btn" data-wb-close>关闭</button>
 <button type="button" class="btn" id="workbuddyRecheck">重新检查安装</button>
 <button type="button" class="btn primary" id="workbuddyVerify">检测连接</button>
</div>`;
 document.body.append(dialog);

 function render(){
  const state=verifying?'checking':status?.state||'unavailable';
  chip.dataset.state=state;chip.querySelector('span').textContent='WorkBuddy CLI：'+(labels[state]||'状态未知');
  const time=status?.checked_at?new Date(status.checked_at).toLocaleString('zh-CN'):'';
  chip.title=(status?.message||'尚未读取连接状态')+(time?'；检测时间：'+time:'');
  const stateEl=document.querySelector('#workbuddyConnectionState');
  stateEl.textContent=labels[state]||'状态未知';
  stateEl.dataset.state=state;
  document.querySelector('#workbuddyConnectionMessage').textContent=verifying
   ?'正在核验 CLI 认证与文本连接，请稍候…'
   :status?.message||'无法读取本机连接状态，请稍后重试。';
  document.querySelector('#workbuddyConnectionTime').textContent=time?'最近检测：'+time:'尚无检测记录';
  const needGuide=state==='not_installed'||state==='auth_error'||state==='error'||state==='unchecked'||state==='unavailable';
  document.querySelector('#workbuddyGuide').hidden=!needGuide&&state==='connected';
  document.querySelector('#workbuddyVerify').disabled=verifying||state==='checking'||state==='not_installed';
  document.querySelector('#workbuddyRecheck').disabled=verifying||state==='checking';
 }

 async function refresh(){
  clearTimeout(timer);
  try{status=await api('/workbuddy/connection');}catch{status={state:'unavailable',message:'连接状态读取失败，请确认本地服务可用后重试。'};}
  render();timer=setTimeout(refresh,status?.state==='checking'?2000:60000);
 }
 async function verify(){
  if(verifying)return;verifying=true;render();
  try{status=await api('/workbuddy/connection/verify','POST',{});}catch{status={state:'error',message:'检测请求失败，暂未确认 CLI 连接，请稍后重试。'};}
  finally{verifying=false;render();}
 }
 async function recheck(){
  await refresh();
  if(status?.state==='not_installed'){
   document.querySelector('#workbuddyConnectionMessage').textContent='仍未找到 CLI。请确认已执行 make workbuddy-setup，或已安装并登录 WorkBuddy 桌面版后重试。';
  }
 }
 async function copySetup(){
  const btn=document.querySelector('#workbuddyCopySetup');
  try{
   await navigator.clipboard.writeText(SETUP_CMD);
   btn.textContent='已复制';
   setTimeout(()=>{btn.textContent='复制命令';},1500);
  }catch{
   btn.textContent='复制失败';
   setTimeout(()=>{btn.textContent='复制命令';},1500);
  }
 }

 chip.onclick=()=>{dialog.showModal();render();refresh();};
 dialog.querySelectorAll('[data-wb-close]').forEach(b=>b.onclick=()=>dialog.close());
 document.querySelector('#workbuddyVerify').onclick=verify;
 document.querySelector('#workbuddyRecheck').onclick=recheck;
 document.querySelector('#workbuddyCopySetup').onclick=copySetup;
 window.WorkBuddyConnect={open:()=>{dialog.showModal();render();refresh();},refresh};
 refresh();
})();
