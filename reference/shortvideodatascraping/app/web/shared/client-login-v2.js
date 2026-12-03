/* Phone scans the server-created platform QR; desktop login is an optional fallback. */
(() => {
  const names={xhs:'小红书',douyin:'抖音',kuaishou:'快手',bilibili:'哔哩哔哩'};
  const platform=location.pathname.split('/')[1];
  if(!names[platform])return;
  const $=selector=>document.querySelector(selector);
  const storageKey='jiliu_scan_login';
  let attempt=null, polling=false, creating=false, generation=0;
  const panel=document.createElement('section');panel.className='panel helper-panel';panel.id='client-login-panel';
  panel.innerHTML='<div><span class="eyebrow">SCAN TO CONNECT</span><h3>手机扫码，直接连接账号</h3><p>点击账号的“扫码登录”，用对应平台 App 扫码确认。服务器自动加密保存当前租户的登录会话。</p></div><div class="helper-actions"><button class="button small-button" id="scan-progress" hidden>查看扫码进度</button><a class="button small-button" href="/account-login/" target="_blank" rel="noopener">扫码说明 ↗</a></div>';
  $('main').prepend(panel);
  const dialog=document.createElement('dialog');dialog.id='client-login-dialog';dialog.className='scan-login-dialog';dialog.setAttribute('aria-labelledby','scan-title');
  dialog.innerHTML='<div class="dialog-heading"><div><span class="eyebrow">SCAN TO CONNECT</span><h2 id="scan-title">扫码登录</h2></div><button type="button" class="close-button" id="scan-close" aria-label="关闭">×</button></div><p class="field-help" id="scan-target"></p><div class="scan-code-frame"><div id="scan-loading" class="scan-loading">正在获取平台二维码…</div><img id="scan-code" alt="平台登录二维码" hidden><div id="scan-overlay" hidden><strong id="scan-overlay-title"></strong></div></div><p id="scan-message" role="status"></p><p id="scan-countdown" class="field-help"></p><div class="dialog-footer"><button class="button" type="button" id="scan-cancel">取消扫码</button><button class="button primary" type="button" id="scan-refresh">刷新二维码</button><button class="button primary" type="button" id="scan-done" hidden>完成</button></div><p class="field-help">请使用手机上的对应平台 App 扫码，并在手机上确认登录。</p>';
  document.body.append(dialog);
  async function api(path,options={}){
    const response=await Workbench.request('/api/'+platform+path,{...options,headers:{'Content-Type':'application/json','X-Requested-With':'channels-console'}});
    const result=await response.json();if(!response.ok)throw new Error(typeof result.detail==='string'?result.detail:'操作未完成，请稍后重试');return result;
  }
  function persist(){
    $('#scan-progress').hidden=!attempt;
    if(attempt)sessionStorage.setItem(storageKey,JSON.stringify({id:attempt.id,account_id:attempt.account_id,platform,tenant_id:WorkbenchIdentity.tenant_id,expires_at:attempt.expires_at}));
    else sessionStorage.removeItem(storageKey);
  }
  function image(value){
    if(typeof value==='string'&&/^data:image\/(?:png|svg\+xml);base64,/.test(value)){$('#scan-code').src=value;$('#scan-code').hidden=false;$('#scan-loading').hidden=true;}
  }
  function render(result){
    if(!attempt)return;
    Object.assign(attempt,result);
    image(result.qr);
    $('#scan-message').textContent=result.message||'请用 '+names[platform]+' App 扫码并确认登录';
    const terminal=result.status!=='pending';
    $('#scan-overlay').hidden=!terminal;$('#scan-overlay-title').textContent=result.status==='succeeded'?'登录成功':result.status==='cancelled'?'扫码已取消':result.status==='expired'?'二维码已过期':'本次登录未完成';
    $('#scan-loading').hidden=true;
    $('#scan-cancel').hidden=terminal;$('#scan-refresh').hidden=result.status==='succeeded';$('#scan-done').hidden=result.status!=='succeeded';
    if(terminal){$('#scan-countdown').textContent='';sessionStorage.removeItem(storageKey);$('#scan-progress').hidden=true;}
    if(result.status==='succeeded')document.dispatchEvent(new Event('workbench:refresh'));
  }
  async function poll(){
    if(!attempt||attempt.status!=='pending'||polling)return;polling=true;const id=attempt.id;
    try{const result=await api('/logins/'+id);if(attempt&&attempt.id===id)render(result);}
    catch(error){if(attempt&&attempt.id===id){$('#scan-message').textContent=error.message;if(error.message.includes('不存在')||error.message.includes('过期'))render({status:'expired',message:'登录会话已结束，请刷新二维码。'});}}
    finally{polling=false;}
  }
  function show(){
    $('#scan-title').textContent=names[platform]+' · 扫码登录';
    if(window.WorkbenchIdentity)$('#scan-target').textContent=WorkbenchIdentity.tenant_name+' · 使用 '+names[platform]+' App 扫码';
    if(!dialog.open)dialog.showModal();
  }
  async function cancel(){
    generation++;
    const previous=attempt;attempt=null;persist();
    if(previous?.id&&previous.status==='pending'){
      try{await api('/logins/'+previous.id+'/cancel',{method:'POST',body:'{}'});}
      catch(error){attempt=previous;persist();$('#scan-message').textContent=error.message;throw error;}
    }
  }
  async function start(selected,accountId){
    if(selected!==platform)return;
    await Workbench.ready;show();
    if(creating)return;
    if(attempt?.status==='pending'&&attempt.account_id===accountId){await poll();return;}
    creating=true;
    try{
      await cancel();const serial=++generation;
      $('#scan-title').textContent=names[platform]+' · 扫码登录';
      $('#scan-target').textContent=WorkbenchIdentity.tenant_name+' · 使用 '+names[platform]+' App 扫码';
      $('#scan-code').hidden=true;$('#scan-code').removeAttribute('src');$('#scan-overlay').hidden=true;$('#scan-loading').hidden=false;
      $('#scan-message').textContent='正在获取平台二维码，请稍候…';$('#scan-countdown').textContent='';
      $('#scan-cancel').hidden=false;$('#scan-refresh').hidden=false;$('#scan-refresh').disabled=true;$('#scan-done').hidden=true;
      const result=await api('/accounts/'+encodeURIComponent(accountId)+'/login',{method:'POST',body:'{}'});
      if(serial!==generation){await api('/logins/'+result.id+'/cancel',{method:'POST',body:'{}'});return;}
      attempt={...result,account_id:accountId};persist();render(result);
    }catch(error){$('#scan-loading').hidden=true;$('#scan-message').textContent=error.message+(platform!=='bilibili'?'。可使用下方“本机辅助登录”，在你自己的电脑完成登录和验证。':'');$('#scan-refresh').hidden=false;$('#scan-overlay').hidden=false;$('#scan-overlay-title').textContent='暂时无法获取二维码';$('#scan-cancel').hidden=true;}
    finally{creating=false;$('#scan-refresh').disabled=false;}
  }
  window.WorkbenchLogin={start};
  let lastAccountId='';
  const begin=start;
  WorkbenchLogin.start=(selected,id)=>{lastAccountId=id;return begin(selected,id);};
  WorkbenchLogin.cancelForAccount=async id=>{if(attempt?.account_id===id)await cancel();};
  WorkbenchLogin.selectedAccount=()=>attempt?.account_id||lastAccountId;
  // Refresh must terminate the old attempt before asking the platform for a fresh QR.
  $('#scan-refresh').onclick=async()=>{const id=attempt?.account_id||lastAccountId;if(!id||creating)return;try{await cancel();await start(platform,id);}catch{}};
  $('#scan-cancel').onclick=async()=>{try{await cancel();$('#scan-code').hidden=true;$('#scan-loading').hidden=true;$('#scan-overlay').hidden=false;$('#scan-overlay-title').textContent='扫码已取消';$('#scan-message').textContent='未替换已有会话。需要登录时可刷新二维码。';$('#scan-countdown').textContent='';$('#scan-cancel').hidden=true;}catch{}};
  $('#scan-close').onclick=()=>dialog.close();$('#scan-done').onclick=()=>dialog.close();
  $('#scan-progress').onclick=()=>{show();poll();};
  function visibility(){panel.hidden=location.hash!=='#accounts';}
  addEventListener('hashchange',visibility);visibility();
  Workbench.ready.then(principal=>{try{const saved=JSON.parse(sessionStorage.getItem(storageKey)||'null');if(saved&&saved.platform===platform&&saved.tenant_id===principal.tenant_id&&saved.expires_at*1000>Date.now()){attempt={...saved,status:'pending'};lastAccountId=saved.account_id;persist();poll();}else sessionStorage.removeItem(storageKey);}catch{sessionStorage.removeItem(storageKey);}}).catch(()=>{});
  setInterval(poll,2000);
  setInterval(()=>{if(attempt?.status==='pending'){$('#scan-countdown').textContent='二维码剩余 '+Math.max(0,Math.ceil(attempt.expires_at-Date.now()/1000))+' 秒';}},1000);
})();
