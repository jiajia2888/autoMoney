'use strict';
(() => {
 const labels={unchecked:'未检测',not_installed:'未安装',checking:'检测中',connected:'上次检测可用',auth_error:'认证不可用',error:'检测未通过',unavailable:'状态未知'};
 let status=null,verifying=false,timer=null;
 const chip=document.createElement('button');chip.type='button';chip.id='workbuddyChip';chip.className='btn subtle wb-connection-chip';chip.setAttribute('aria-haspopup','dialog');chip.innerHTML='<i aria-hidden="true"></i><span>WorkBuddy CLI：读取中</span>';
 const anchor=document.querySelector('#connectBtn');(anchor?.parentElement||document.querySelector('.top-actions')).insertBefore(chip,anchor);
 const dialog=document.createElement('dialog');dialog.id='workbuddyConnectionDialog';dialog.setAttribute('aria-labelledby','workbuddyConnectionTitle');
 dialog.innerHTML='<div class="dialog-heading"><h2 id="workbuddyConnectionTitle">WorkBuddy CLI 连接</h2><button type="button" class="icon-btn" data-wb-close aria-label="关闭">×</button></div><p id="workbuddyConnectionState" role="status"></p><p id="workbuddyConnectionMessage"></p><p id="workbuddyConnectionTime" class="muted"></p><p class="muted">已安装或桌面已登录，不代表 CLI 认证有效。检测会发送一次简短文本，按账户规则计入用量；不会生成图片或视频。文字检测通过也不代表生图、视频能力已通过验收。</p><div class="dialog-footer"><button type="button" class="btn" data-wb-close>关闭</button><button type="button" class="btn primary" id="workbuddyVerify">检测连接</button></div>';
 document.body.append(dialog);
 function render(){
  const state=verifying?'checking':status?.state||'unavailable';
  chip.dataset.state=state;chip.querySelector('span').textContent='WorkBuddy CLI：'+(labels[state]||'状态未知');
  const time=status?.checked_at?new Date(status.checked_at).toLocaleString('zh-CN'):'';
  chip.title=(status?.message||'尚未读取连接状态')+(time?'；检测时间：'+time:'');
  document.querySelector('#workbuddyConnectionState').textContent=labels[state]||'状态未知';
  document.querySelector('#workbuddyConnectionMessage').textContent=verifying?'正在核验 CLI 认证与文本连接，请稍候…':status?.message||'无法读取本机连接状态，请稍后重试。';
  document.querySelector('#workbuddyConnectionTime').textContent=time?'最近检测：'+time:'尚无检测记录';
  document.querySelector('#workbuddyVerify').disabled=verifying||state==='checking'||state==='not_installed';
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
 chip.onclick=()=>{dialog.showModal();render();refresh();};
 dialog.querySelectorAll('[data-wb-close]').forEach(b=>b.onclick=()=>dialog.close());
 document.querySelector('#workbuddyVerify').onclick=verify;
 refresh();
})();
