/* Explicit user-initiated native launch. No localhost service or browser extension. */
(() => {
  const platform=location.pathname.split('/')[1];
  if(!['xhs','douyin','kuaishou'].includes(platform))return;
  const $=s=>document.querySelector(s),active=s=>['pending','running','verifying'].includes(s);
  let attempt=null,busy=false,launchUrl='',timer;
  const key='jiliu_desktop_login';
  const dialog=document.createElement('dialog');dialog.id='desktop-login-dialog';dialog.className='scan-login-dialog desktop-login-dialog';
  dialog.innerHTML='<div class="dialog-heading"><div><span class="eyebrow" id="desktop-step-label"></span><h2 id="desktop-title">本机辅助登录</h2></div><button class="close-button" id="desktop-close" aria-label="关闭">×</button></div><p class="field-help" id="desktop-target"></p><div id="desktop-step-content"></div><p id="desktop-message" role="status"></p><div class="dialog-footer"><button class="button" id="desktop-cancel" hidden>取消本次登录</button><button class="button" id="desktop-retry" hidden>重新发起</button><button class="button primary" id="desktop-next">已准备，下一步</button></div>';
  document.body.append(dialog);
  async function api(path,options={}){
    const r=await Workbench.request('/client-helper/'+path,{...options,headers:{'Content-Type':'application/json','X-Requested-With':'channels-console'}});
    const value=await r.json();if(!r.ok)throw new Error(typeof value.detail==='string'?value.detail:'暂时无法连接本机助手');return value;
  }
  function persist(){
    if(attempt)sessionStorage.setItem(key,JSON.stringify({id:attempt.id,platform,tenant_id:WorkbenchIdentity.tenant_id,account_id:attempt.account_id,expires_at:attempt.expires_at}));
    else sessionStorage.removeItem(key);
    const progress=$('#desktop-progress');if(progress)progress.hidden=!attempt?.id;
  }
  function step(number){
    $('#desktop-step-label').textContent='本机辅助登录 · '+number+' / 3';
    $('#desktop-title').textContent=['','准备本机助手','打开本机助手','在本机完成登录'][number];
    $('#desktop-next').hidden=number!==1;
    $('#desktop-cancel').hidden=!attempt?.id||!active(attempt.status);
    $('#desktop-retry').hidden=true;
    const content=$('#desktop-step-content');content.replaceChildren();
    const text=document.createElement('p');content.append(text);
    if(number===1){
      text.textContent='首次使用，下载并运行助手，在助手中点击“启用网页唤起”。已启用可直接下一步。';
      const link=document.createElement('a');link.href='/client-helper/download';link.className='button';link.textContent='下载 Windows 本机助手 ↓';content.append(link);
    }else if(number===2){
      text.textContent='点击下方按钮，允许浏览器打开集流助手。助手会在这台电脑打开独立浏览器。';
      const link=document.createElement('a');link.id='desktop-launch';link.href=launchUrl;link.className='button primary';link.textContent='打开本机助手';
      link.addEventListener('click',()=>{step(3);poll();});content.append(link);
    }else{
      text.textContent='在助手打开的浏览器中登录，遇到安全验证时手动完成。登录信息会自动上传到当前租户的指定账号。';
      if(launchUrl&&attempt?.status==='pending'){
        const link=document.createElement('a');link.href=launchUrl;link.className='button';link.textContent='重新打开助手';content.append(link);
      }
    }
  }
  function render(result){
    const old=attempt?.status;attempt={...attempt,...result};persist();
    $('#desktop-message').textContent=result.message;
    $('#desktop-cancel').hidden=!active(result.status);
    $('#desktop-retry').hidden=active(result.status)||result.status==='succeeded';
    if(result.status==='running'||result.status==='verifying'){
      if(old!==result.status)step(3);
    }else if(!active(result.status)){
      $('#desktop-title').textContent=result.status==='succeeded'?'账号已连接':result.status==='uploaded'?'已上传，等待服务器验证':'本次登录已结束';
      $('#desktop-step-content').replaceChildren();$('#desktop-next').hidden=true;
      if(old!==result.status)document.dispatchEvent(new Event('workbench:refresh'));
      clearInterval(timer);
    }
  }
  async function poll(){
    if(!attempt?.id||!active(attempt.status)||busy)return;
    busy=true;
    try{render(await api('attempts/'+attempt.id));}catch(error){$('#desktop-message').textContent=error.message;}finally{busy=false;}
  }
  async function prepare(){
    if(busy)return;busy=true;$('#desktop-next').disabled=true;
    try{
      await WorkbenchLogin.cancelForAccount(attempt.account_id);
      attempt=await api('attempts',{method:'POST',body:JSON.stringify({platform,account_id:attempt.account_id})});
      launchUrl=attempt.launch_url;delete attempt.launch_url;persist();step(2);
      $('#desktop-message').textContent='登录请求已绑定当前租户，有效期 10 分钟。';
      clearInterval(timer);timer=setInterval(poll,2000);
      document.dispatchEvent(new Event('workbench:refresh'));
    }catch(error){$('#desktop-message').textContent=error.message;}finally{busy=false;$('#desktop-next').disabled=false;}
  }
  async function start(selected,id){
    if(selected!==platform)return;
    await Workbench.ready;
    if(attempt?.id&&active(attempt.status)&&attempt.account_id!==id){
      await api('attempts/'+attempt.id+'/cancel',{method:'POST',body:'{}'});
    }
    if(!dialog.open)dialog.showModal();
    $('#desktop-target').textContent=WorkbenchIdentity.tenant_name+' · '+({xhs:'小红书',douyin:'抖音',kuaishou:'快手'}[platform]);
    $('#client-login-dialog')?.close();
    if(attempt?.id&&active(attempt.status)&&attempt.account_id===id){await poll();return;}
    attempt={account_id:id,platform,status:'preparing'};launchUrl='';$('#desktop-message').textContent='';step(1);
  }
  window.DesktopLogin={start};
  $('#desktop-next').onclick=prepare;
  $('#desktop-close').onclick=()=>dialog.close();
  $('#desktop-cancel').onclick=async()=>{try{render(await api('attempts/'+attempt.id+'/cancel',{method:'POST',body:'{}'}));}catch(error){$('#desktop-message').textContent=error.message;}};
  $('#desktop-retry').onclick=()=>start(platform,attempt.account_id);
  document.addEventListener('click',event=>{const b=event.target.closest('[data-desktop-login]');if(b)start(platform,b.dataset.desktopLogin);});
  function enhance(){
    document.querySelectorAll('[data-cookie-login],[data-action="browser-login"]').forEach(scan=>{
      if(scan.parentElement.querySelector('[data-desktop-login]'))return;
      const button=document.createElement('button');button.type='button';button.className='button small-button';button.dataset.desktopLogin=scan.dataset.cookieLogin||scan.dataset.id;button.textContent='本机辅助登录';button.disabled=scan.disabled;scan.after(button);
    });
  }
  new MutationObserver(enhance).observe($('main'),{childList:true,subtree:true});enhance();
  const actions=$('#client-login-panel .helper-actions');
  if(actions){
    const progress=document.createElement('button');progress.id='desktop-progress';progress.className='button small-button';progress.textContent='查看本机登录进度';progress.hidden=true;
    progress.onclick=()=>{if(!dialog.open)dialog.showModal();poll();};actions.append(progress);
    const link=document.createElement('a');link.href='/client-helper/download';link.className='button small-button';link.textContent='下载本机助手 ↓';actions.append(link);
  }
  const local=document.createElement('button');local.type='button';local.id='scan-local-login';local.className='button';local.textContent='需要验证？使用本机辅助登录';
  local.onclick=()=>{const id=WorkbenchLogin.selectedAccount();if(id)start(platform,id);};$('#client-login-dialog .dialog-footer').after(local);
  Workbench.ready.then(principal=>{
    try{
      const saved=JSON.parse(sessionStorage.getItem(key)||'null');
      if(saved?.platform===platform&&saved.tenant_id===principal.tenant_id&&saved.expires_at*1000>Date.now()){
        attempt={...saved,status:'pending'};persist();step(3);poll();timer=setInterval(poll,2000);
      }else sessionStorage.removeItem(key);
    }catch{sessionStorage.removeItem(key);}
  }).catch(()=>{});
})();
