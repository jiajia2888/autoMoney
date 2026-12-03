const browserSelect = document.querySelector('#install-browser');
const requestedBrowser = new URLSearchParams(location.search).get('browser');
browserSelect.value = ['edge', 'chrome'].includes(requestedBrowser) ? requestedBrowser : /Edg\//.test(navigator.userAgent) ? 'edge' : 'chrome';
function updateBrowser() {
  const edge = browserSelect.value === 'edge';
  const name = edge ? 'Edge' : 'Chrome';
  const address = edge ? 'edge://extensions/' : 'chrome://extensions/';
  document.querySelector('#guide-install').href = '/browser-extension/install.cmd?browser=' + browserSelect.value;
  document.querySelector('#guide-install').textContent = '下载 ' + name + ' 的 Windows 安装引导 ↓';
  document.querySelector('#browser-hint').textContent = '当前选择 ' + name + '。请在同一个浏览器及配置文件中安装插件、登录平台和打开工作台。';
  document.querySelectorAll('[data-browser-name]').forEach(label => label.textContent = name);
  const copyButton = document.querySelector('#copy-manager');
  copyButton.dataset.copy = address;
  copyButton.textContent = '复制 ' + name + ' 扩展页地址';
  document.querySelector('#manager-address').textContent = address;
  document.querySelector('#landing-address').textContent = address;
  document.querySelector('#landing-copy').dataset.copy = address;
}
browserSelect.onchange = updateBrowser;
updateBrowser();
if (new URLSearchParams(location.search).get('step') === 'load') {
  document.body.dataset.guideMode = 'wizard';
  document.querySelector('main').hidden = true;
  document.querySelector('footer').hidden = true;
  document.querySelector('#setup-landing').hidden = false;
  document.title = '打开扩展管理页 · 集流安装向导';
}
fetch('/browser-extension/info').then(response => response.json()).then(info => {
  document.querySelector('#origin').textContent = info.origin;
  document.querySelector('#version').textContent = 'v' + info.version;
}).catch(() => document.querySelector('#origin').textContent = location.origin);
document.querySelectorAll('[data-copy]').forEach(button => button.onclick = async () => {
  const value = button.dataset.copy;
  const status = document.querySelector(document.body.dataset.guideMode === 'wizard' ? '#landing-status' : '#status');
  try {
    if (navigator.clipboard && isSecureContext) await navigator.clipboard.writeText(value);
    else {
      const input = document.createElement('textarea'); input.value = value; document.body.append(input); input.select();
      const copied = document.execCommand('copy'); input.remove(); if (!copied) throw new Error('copy');
    }
    status.textContent = '已复制 ' + value + '，请粘贴到地址栏打开。';
    button.textContent = '已复制，请粘贴到地址栏并按 Enter';
  } catch {
    status.textContent = '请在地址栏手动输入：' + value;
    button.textContent = '请在地址栏输入 ' + value;
  }
});
