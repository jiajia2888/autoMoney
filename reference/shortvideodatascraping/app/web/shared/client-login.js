/* Login happens in the visitor's browser. Account APIs retain their normal auth. */
(() => {
  const names = {xhs:'小红书',douyin:'抖音',kuaishou:'快手',bilibili:'B 站'};
  const platform = location.pathname.split('/')[1];
  if (!names[platform]) return;
  const storageKey = 'jiliu_client_login', callbacks = new Map();
  const $ = selector => document.querySelector(selector);
  let pending = null, candidate = null, connected = false, importing = false, polling = false;
  try { pending = JSON.parse(sessionStorage.getItem(storageKey) || 'null'); } catch { sessionStorage.removeItem(storageKey); }
  if (pending && (pending.expires < Date.now() || !names[pending.platform])) pending = null;
  const panel = document.createElement('section');
  panel.className = 'panel helper-panel'; panel.id = 'client-login-panel';
  panel.innerHTML = '<div><span class="eyebrow">CLIENT LOGIN</span><h3>在这台电脑登录</h3><p>点击账号上的“获取 Cookie”，在你自己的浏览器完成平台登录，登录状态会自动加密保存到工作台。</p><p class="field-help">浏览器已登录时读取当前账号；需要换号，请先在对应平台退出原账号。</p></div><div class="helper-actions"><span id="helper-detection" role="status">正在检测登录插件…</span><button class="button small-button" type="button" id="helper-detect">重新检测</button><button class="button small-button" type="button" id="helper-progress" hidden>查看登录进度</button><a class="button small-button" href="/browser-extension/download">下载插件</a><a class="button small-button" href="/browser-extension/" target="_blank" rel="noopener">安装教程</a></div>';
  $('main').prepend(panel);
  const dialog = document.createElement('dialog'); dialog.id = 'client-login-dialog';
  dialog.innerHTML = '<div class="dialog-heading"><div><span class="eyebrow">LOCAL BROWSER</span><h2 id="client-login-title">本机浏览器登录</h2></div><button type="button" class="close-button" id="helper-close" aria-label="关闭">×</button></div><p id="client-login-message" role="status"></p><p class="field-help">插件只读取你选择的平台，并保存到当前账号。登录页面在这台电脑打开；已有登录会使用当前平台账号。</p><div id="helper-install"><div class="helper-steps"><b>请在当前浏览器中加载登录插件</b><p>运行助手只会准备文件，仍需打开扩展管理页 → 开启开发者模式 → 加载已解压的扩展程序 → 刷新工作台。Edge 和 Chrome 需要分别安装。</p></div><div class="helper-actions"><a class="button primary" href="/browser-extension/install.cmd">Windows 安装引导</a><a class="button" href="/browser-extension/download">下载 ZIP</a><a class="button" href="/browser-extension/" target="_blank" rel="noopener">查看图文教程</a></div></div><div class="dialog-footer"><button type="button" class="button" id="helper-cancel">取消登录</button><button type="button" class="button" id="helper-focus">切到平台登录页</button><button type="button" class="button primary" id="helper-retry">检测并继续</button></div>';
  document.body.append(dialog);
  function save() {
    if (pending) sessionStorage.setItem(storageKey, JSON.stringify(pending));
    else sessionStorage.removeItem(storageKey);
    $('#helper-progress').hidden = !pending;
  }
  function message(text) { $('#client-login-message').textContent = text; }
  function show() { if (!dialog.open) dialog.showModal(); }
  function send(type, id = Workbench.requestKey(), data = {}, timeout = 8000) {
    return new Promise((resolve, reject) => {
      const key = id + ':' + type;
      const timer = setTimeout(() => { callbacks.delete(key); reject(new Error('未检测到当前工作台的登录插件，请安装后刷新页面。')); }, timeout);
      callbacks.set(key, value => { clearTimeout(timer); callbacks.delete(key); resolve(value); });
      window.postMessage({source:'jiliu-workbench', protocol:1, id, type, ...data}, location.origin);
    });
  }
  async function detect() {
    try {
      const result = await send('PING', undefined, {}, 1600);
      connected = !!result.ok && result.protocol === 1;
      $('#helper-detection').textContent = connected ? '登录插件已连接 · v' + result.version : '插件未连接，请从此工作台下载安装';
    } catch { connected = false; $('#helper-detection').textContent = '尚未连接插件'; }
    return connected;
  }
  async function accept(result) {
    if (!pending || importing || pending.paused) return;
    if (['expired','cancelled'].includes(result.status)) {
      message(result.message || '登录等待已结束，请重新获取 Cookie。');
      pending = null; save(); $('#helper-focus').hidden = $('#helper-cancel').hidden = true;
      return;
    }
    if (!result.ok) { message(result.error || '登录插件连接失败，请刷新后重试。'); return; }
    if (result.status !== 'ready' || result.platform !== pending.platform || result.accountId !== pending.accountId || !Array.isArray(result.cookies)) return;
    importing = true;
    const current = pending;
    $('#helper-cancel').disabled = $('#helper-retry').disabled = true;
    try {
      if (!current.saved) {
        message('已读取本机登录状态，正在加密保存…');
        const response = await Workbench.request(`/api/${current.platform}/accounts/${encodeURIComponent(current.accountId)}`, {
          method:'PATCH', headers:{'Content-Type':'application/json','X-Requested-With':'channels-console',Authorization:'Bearer '+(sessionStorage.getItem('channels_admin_token') || '')},
          body:JSON.stringify({cookies:JSON.stringify(result.cookies)})
        });
        if (!response.ok) { const body = await response.json().catch(() => ({})); throw new Error(typeof body.detail === 'string' ? body.detail : '保存失败，请检查访问令牌或账号状态后重试。'); }
        current.saved = true; save();
      }
      const ack = await send('ACK', current.id);
      if (!ack.ok) throw new Error(ack.error || 'Cookie 已保存，请取消登录等待后刷新账号池。');
      message(`${names[current.platform]} Cookie 已加密保存。可点击账号卡片上的“检测”确认当前会话是否可用。`);
      pending = candidate = null; save();
      $('#helper-focus').hidden = $('#helper-cancel').hidden = true;
      $('#helper-retry').hidden = true; $('#helper-close').textContent = '×';
      document.dispatchEvent(new Event('workbench:refresh'));
    } catch (error) {
      if (pending) { pending.paused = true; save(); }
      message('Cookie 已从本机读取，' + error.message + ' 点击“重试保存”继续。');
      $('#helper-retry').textContent = '重试保存'; $('#helper-retry').hidden = false;
    } finally { importing = false; $('#helper-cancel').disabled = $('#helper-retry').disabled = false; }
  }
  window.addEventListener('message', event => {
    const result = event.data;
    if (event.source !== window || event.origin !== location.origin || !result || result.source !== 'jiliu-cookie-helper' || result.protocol !== 1) return;
    callbacks.get(result.id + ':' + result.requestType)?.(result);
    if (pending?.id === result.id && ['EVENT','POLL'].includes(result.requestType)) accept(result);
  });
  async function poll() {
    if (!pending || pending.paused || polling || importing) return;
    if (Date.now() > pending.expires) { await cancel(); message('登录等待已超过 10 分钟，请重新获取 Cookie。'); return; }
    polling = true;
    try { await send('POLL', pending.id); } catch { /* Detection and retry remain available. */ }
    finally { polling = false; }
  }
  async function start(value, accountId) {
    if (pending) { show(); return; }
    candidate = {platform:value, accountId};
    $('#client-login-title').textContent = '获取' + names[value] + ' Cookie';
    $('#helper-retry').hidden = false; $('#helper-retry').textContent = '检测并继续';
    $('#helper-focus').hidden = $('#helper-cancel').hidden = true;
    message('正在连接本机浏览器登录插件…'); show();
    $('#helper-install').hidden = await detect();
    if (!connected) { message('账号已保留。请安装登录插件并刷新本页，然后在账号卡片上重新点击“获取 Cookie”。'); return; }
    const attempt = {...candidate, id:Workbench.requestKey(), expires:Date.now()+10*60*1000};
    let result;
    try { result = await send('START', attempt.id, {platform:value, accountId}); }
    catch (error) { message(error.message); return; }
    if (!result.ok) { message(result.error); return; }
    pending = attempt; save();
    $('#helper-focus').hidden = $('#helper-cancel').hidden = false;
    $('#helper-retry').textContent = '检测并保存';
    message('已在这台电脑打开' + names[value] + '。请完成登录，Cookie 会自动保存；原工作台页面请保持打开。');
    poll();
  }
  async function cancel() {
    if (importing) return;
    const current = pending;
    pending = candidate = null; save();
    if (current) { try { await send('CANCEL', current.id); } catch { /* The extension also expires attempts automatically. */ } }
    dialog.close();
  }
  $('#helper-detect').onclick = detect;
  $('#helper-progress').onclick = show;
  $('#helper-close').onclick = () => dialog.close();
  $('#helper-cancel').onclick = cancel;
  $('#helper-focus').onclick = async () => { if (pending) { try { const result = await send('FOCUS', pending.id); if (!result.ok) message(result.error); } catch(error) { message(error.message); } } };
  $('#helper-retry').onclick = async () => {
    if (pending) { pending.paused = false; save(); await poll(); }
    else if (candidate) await start(candidate.platform, candidate.accountId);
    else { dialog.close(); await detect(); }
  };
  function route() { panel.hidden = location.hash !== '#accounts'; }
  window.WorkbenchLogin = {start};
  window.addEventListener('hashchange', route);
  route(); save(); detect();
  if (pending) {
    $('#helper-install').hidden = true;
    $('#helper-retry').textContent = pending.paused ? '重试保存' : '检测并保存';
    message(pending.paused ? '上次的 Cookie 保存尚未完成，请检查账号或访问令牌后重试保存。' : '正在继续等待本机浏览器登录…');
  }
  setInterval(poll, 2500);
})();
