/* Common interaction behavior; platform modules retain their own business actions. */
(() => {
  let pending = 0, loadingTimer;
  const failures = new Map();
  const q = selector => document.querySelector(selector);
  const autoRefresh = () => !document.hidden && !q('dialog[open]') && !document.activeElement?.matches('input,textarea,select,[contenteditable="true"]');
  const notifyRefresh = () => document.dispatchEvent(new Event('workbench:refresh'));
  function feedback(message) {
    const banner = q('#workspace-feedback');
    banner.hidden = !message;
    q('#workspace-feedback-text').textContent = message;
  }
  async function request(url, options = {}) {
    const resource = new URL(url, location.href).pathname;
    pending++;
    if (pending === 1) loadingTimer = setTimeout(() => document.body.dataset.loading = 'true', 180);
    try {
      const response = await fetch(url, options);
      if (response.status === 401) {
        q('#auth-error').textContent = sessionStorage.getItem('channels_admin_token') ? '访问令牌未通过验证，请核对后重新连接。' : '请输入工作台访问令牌后连接。';
        if (!q('#auth-dialog').open) q('#auth-dialog').showModal();
      }
      if (response.status >= 500) failures.set(resource, '服务暂时未能完成请求，已保留当前页面。请稍后刷新重试。');
      else failures.delete(resource);
      feedback(failures.values().next().value || '');
      return response;
    } catch (error) {
      failures.set(resource, '暂时无法连接工作台，已保留当前内容和输入。请检查服务后重试。');
      feedback(failures.values().next().value);
      throw new Error('连接工作台失败，请稍后重试', {cause: error});
    } finally {
      if (--pending === 0) {
        clearTimeout(loadingTimer);
        document.body.dataset.loading = 'false';
      }
    }
  }
  function empty(title, description, actions = '') {
    const escape = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
    return `<div class="empty"><div class="empty-symbol" aria-hidden="true">◫</div><h3>${escape(title)}</h3><p>${escape(description)}</p>${actions ? `<div class="empty-actions">${actions}</div>` : ''}</div>`;
  }
  function render(container, html, view) {
    const active = document.activeElement;
    const preserve = container.dataset.view === view && container.contains(active) && active.matches('input[name],textarea[name],select[name]');
    const draft = preserve ? {name: active.name, value: active.value, start: active.selectionStart, end: active.selectionEnd} : null;
    container.innerHTML = html;
    container.dataset.view = view;
    if (draft) {
      const field = container.querySelector(`[name="${CSS.escape(draft.name)}"]`);
      if (field) {
        field.value = draft.value;
        field.focus({preventScroll: true});
        if (typeof draft.start === 'number') field.setSelectionRange(draft.start, draft.end);
      }
    }
  }
  function requestKey() {
    // getRandomValues also works on HTTP origins reached through a TCP tunnel.
    return Array.from(crypto.getRandomValues(new Uint8Array(16)), byte => byte.toString(16).padStart(2, '0')).join('');
  }
  window.Workbench = {request, autoRefresh, empty, render, requestKey};

  const platform = location.pathname.split('/')[1] || 'channels';
  document.body.dataset.platform = platform;
  // Keep installation available from every page, including task and content views.
  const extensionIcon = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><path d="M9 3H5a2 2 0 0 0-2 2v4h2a3 3 0 0 1 0 6H3v4a2 2 0 0 0 2 2h4v-2a3 3 0 0 1 6 0v2h4a2 2 0 0 0 2-2v-4h-2a3 3 0 0 1 0-6h2V5a2 2 0 0 0-2-2h-4V2a3 3 0 0 0-6 0z"/></svg>';
  const sidebarNote = q('.sidebar-note');
  sidebarNote.classList.add('sidebar-extension');
  sidebarNote.innerHTML = `<button type="button" class="extension-entry" id="extension-entry" data-extension-open aria-haspopup="dialog" aria-controls="extension-install-dialog" aria-label="登录插件：下载与安装" title="登录插件：下载与安装">${extensionIcon}<span><strong>登录插件</strong><small>在自己的浏览器获取 Cookie</small></span><span class="extension-entry-arrow" aria-hidden="true">↗</span></button><div class="sidebar-extension-actions"><a href="/browser-extension/install.cmd" class="extension-quick-install" id="sidebar-extension-install">安装引导<span aria-hidden="true"> ↓</span></a><a href="/browser-extension/download" id="sidebar-extension-download">下载 ZIP</a></div><a class="sidebar-extension-guide" id="sidebar-extension-guide" href="/browser-extension/" target="_blank" rel="noopener">安装教程<span aria-hidden="true"> ↗</span></a>`;
  const extensionDialog = document.createElement('dialog');
  extensionDialog.id = 'extension-install-dialog';
  extensionDialog.setAttribute('aria-labelledby', 'extension-install-title');
  extensionDialog.innerHTML = '<div class="dialog-heading"><div><span class="eyebrow">BROWSER LOGIN HELPER</span><h2 id="extension-install-title">安装登录插件</h2></div><button class="close-button" type="button" data-workbench-close aria-label="关闭">×</button></div><p class="extension-intro">支持小红书、抖音、快手和 B 站。登录页在你正在使用的浏览器中打开，Cookie 自动加密保存到工作台。</p><div class="extension-detection"><span id="extension-install-status" role="status">正在检测登录插件…</span><button class="button small-button" id="extension-install-detect" type="button">重新检测</button></div><a class="button primary extension-install-primary" id="extension-dialog-install" href="/browser-extension/install.cmd">下载 Windows 安装引导 <span aria-hidden="true">↓</span></a><p class="field-help">运行助手会下载、解压并显示中文步骤。请在窗口中选择 Edge 或 Chrome，再到该浏览器开启“开发者模式”并点击“加载已解压的扩展程序”。只有文件夹表示尚未安装。</p><ol class="extension-install-steps"><li><span>1</span>运行并选择浏览器</li><li><span>2</span>在扩展页加载文件夹</li><li><span>3</span>刷新工作台并检测</li></ol><div class="extension-alternative-actions"><a class="button" href="/browser-extension/download">手动下载 ZIP</a><a class="button" href="/browser-extension/" target="_blank" rel="noopener">查看安装教程 ↗</a></div><p class="field-help">Edge 和 Chrome 需分别安装。请在安装插件的同一个浏览器配置文件中打开工作台；原标签页需刷新。</p>';
  document.body.append(extensionDialog);
  async function detectExtension() {
    const label = q('#extension-install-status');
    const button = q('#extension-install-detect');
    label.textContent = '正在检测登录插件…';
    button.disabled = true;
    const id = requestKey();
    await new Promise(resolve => {
      const finish = message => {
        clearTimeout(timer);
        window.removeEventListener('message', receive);
        label.textContent = message;
        button.disabled = false;
        resolve();
      };
      const receive = event => {
        const result = event.data;
        if (event.source !== window || event.origin !== location.origin || !result || result.source !== 'jiliu-cookie-helper' || result.protocol !== 1 || result.id !== id || result.requestType !== 'PING') return;
        finish(result.ok ? '登录插件已连接 · v' + result.version : '插件未连接，请从当前工作台重新安装后刷新。');
      };
      const timer = setTimeout(() => finish('此浏览器尚未检测到插件。请在扩展页加载文件夹，再刷新工作台。'), 1600);
      window.addEventListener('message', receive);
      window.postMessage({source:'jiliu-workbench',protocol:1,id,type:'PING'}, location.origin);
    });
  }
  q('#extension-install-detect').onclick = detectExtension;
  const shell = q('.main-shell');
  const banner = document.createElement('div');
  banner.id = 'workspace-feedback';
  banner.className = 'workspace-feedback';
  banner.hidden = true;
  banner.setAttribute('role', 'alert');
  banner.innerHTML = '<span id="workspace-feedback-text"></span><button class="button small-button" type="button">重新加载数据</button>';
  banner.querySelector('button').addEventListener('click', () => {
    failures.clear();
    feedback('');
    notifyRefresh();
  });
  shell.insertBefore(banner, q('main'));

  const tokenButton = q('#token-button') || document.createElement('button');
  tokenButton.id = 'token-button';
  tokenButton.type = 'button';
  tokenButton.className = 'button small-button';
  tokenButton.textContent = '访问令牌';
  tokenButton.title = '管理五个平台共用的工作台访问令牌';
  const tools = q('.topbar-right');
  if (!tools.querySelector('.platform-badge')) {
    const badge = document.createElement('span');
    badge.className = 'platform-badge';
    badge.append(document.createElement('i'), {channels:'微信视频号',xhs:'小红书',douyin:'抖音',kuaishou:'快手',bilibili:'哔哩哔哩'}[platform] || '工作台');
    tools.prepend(badge);
  }
  tools.insertBefore(tokenButton, tools.querySelector('.icon-button'));

  document.addEventListener('click', event => {
    if (event.target.closest('[data-extension-open]')) {
      if (!extensionDialog.open) extensionDialog.showModal();
      detectExtension();
    }
    if (event.target.closest('#token-button')) {
      q('#admin-token').value = '';
      q('#auth-error').textContent = '';
      if (!q('#auth-dialog').open) q('#auth-dialog').showModal();
    }
    if (event.target.closest('[data-workbench-create]')) q('#main-create, #new-task')?.click();
    const close = event.target.closest('[data-workbench-close]');
    if (close) close.closest('dialog').close();
  });

  function enhance() {
    document.querySelectorAll('.sidebar nav a').forEach(link => {
      const icon = link.querySelector('span:first-child');
      if (icon) icon.setAttribute('aria-hidden', 'true');
      const label = [...link.childNodes].filter(node => node.nodeType === Node.TEXT_NODE).map(node => node.textContent).join('').trim();
      if (label) { link.title = label; link.setAttribute('aria-label', label); }
      if (link.classList.contains('active')) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    });
    document.querySelectorAll('.table-wrap:not([tabindex])').forEach(table => {
      table.tabIndex = 0;
      table.setAttribute('aria-label', '数据表，可横向滚动查看更多列');
    });
  }
  // Rendering replaces content lists; accessibility is reapplied after each render.
  new MutationObserver(enhance).observe(q('main'), {childList: true, subtree: true});
  window.addEventListener('hashchange', () => { enhance(); window.scrollTo({top: 0}); });
  const dialogObserver = new MutationObserver(records => {
    for (const {target} of records) if (target.open) {
      const field = target.querySelector('input:not([type="hidden"]):not([type="radio"]):not([type="checkbox"]):not([disabled]),textarea:not([disabled]),select:not([disabled])');
      if (field) field.focus({preventScroll: true});
    }
  });
  document.querySelectorAll('dialog').forEach(dialog => dialogObserver.observe(dialog, {attributes: true, attributeFilter: ['open']}));
  enhance();
})();
