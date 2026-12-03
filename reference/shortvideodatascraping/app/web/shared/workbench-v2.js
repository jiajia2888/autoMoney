/* Common interaction behavior; platform modules retain their own business actions. */
(() => {
  let pending = 0, loadingTimer;
  const failures = new Map();
  const signInUrl = () => '/login?next=' + encodeURIComponent(location.pathname + location.search + location.hash);
  const authReady = (async () => {
    const legacy = sessionStorage.getItem('channels_admin_token');
    sessionStorage.removeItem('channels_admin_token');
    if (legacy) await fetch('/auth/login', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:legacy})});
    const response = await fetch('/auth/me');
    if (!response.ok) { location.replace(signInUrl()); throw new Error('请先用成员 Key 登录'); }
    const identity = await response.json();
    window.WorkbenchIdentity = identity;
    const label = document.createElement('span'); label.id='tenant-label'; label.textContent=identity.tenant_name+' · '+identity.member_name; label.className='platform-badge';
    document.querySelector('.topbar-right').prepend(label);
    if (identity.role === 'admin') { const link=document.createElement('a');link.href='/admin';link.textContent='租户管理';link.className='button small-button';document.querySelector('.topbar-right').prepend(link); }
    return identity;
  })();
  authReady.catch(() => {});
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
      await authReady;
      const headers = new Headers(options.headers || {});
      headers.delete('Authorization');
      const response = await fetch(url, {...options,headers,credentials:'same-origin'});
      if (response.status === 401) location.replace(signInUrl());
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
  window.Workbench = {request, autoRefresh, empty, render, requestKey, ready:authReady};

  const platform = location.pathname.split('/')[1] || 'channels';
  document.body.dataset.platform = platform;
  const sidebarNote = q('.sidebar-note');
  sidebarNote.classList.add('sidebar-extension');
  const accountPage = platform === 'channels' ? '/xhs#accounts' : '#accounts';
  sidebarNote.innerHTML = `<a class="extension-entry" id="account-connect-entry" href="${accountPage}"><span aria-hidden="true">▧</span><span><strong>扫码连接账号</strong><small>手机 App 扫码，网页自动保存</small></span></a><a class="sidebar-extension-guide" href="/account-login/" target="_blank" rel="noopener">扫码与本机登录说明 ↗</a>`;
  if(platform!=='bilibili')sidebarNote.insertAdjacentHTML('beforeend','<a class="sidebar-extension-guide" id="desktop-download-entry" href="/client-helper/download">↓ 下载 Windows 本机助手</a>');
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
  tokenButton.textContent = '退出登录';
  tokenButton.title = '退出当前租户成员会话';
  const tools = q('.topbar-right');
  if (!tools.querySelector('.platform-badge')) {
    const badge = document.createElement('span');
    badge.className = 'platform-badge';
    badge.append(document.createElement('i'), {channels:'微信视频号',xhs:'小红书',douyin:'抖音',kuaishou:'快手',bilibili:'哔哩哔哩'}[platform] || '工作台');
    tools.prepend(badge);
  }
  tools.insertBefore(tokenButton, tools.querySelector('.icon-button'));

  document.addEventListener('click', event => {
    if (event.target.closest('#token-button')) {
      fetch('/auth/logout', {method:'POST'}).finally(() => {sessionStorage.clear(); location.assign('/login');});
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
