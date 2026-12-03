/* Only relay messages for the exact workbench origin accepted by the worker. */
(() => {
  const pageOrigin = location.origin;
  const reply = (id, requestType, result) => window.postMessage({source:'jiliu-cookie-helper', protocol:1, id, requestType, ...result}, pageOrigin);
  window.addEventListener('message', event => {
    const value = event.data;
    if (event.source !== window || event.origin !== pageOrigin || !value || value.source !== 'jiliu-workbench' || value.protocol !== 1) return;
    if (!/^[a-f0-9]{32}$/.test(value.id || '') || !['PING','START','POLL','ACK','CANCEL','FOCUS'].includes(value.type)) return;
    chrome.runtime.sendMessage({type:value.type, id:value.id, platform:value.platform, accountId:value.accountId}, response => {
      if (chrome.runtime.lastError) reply(value.id, value.type, {ok:false, error:'插件已更新或连接已失效，请刷新工作台后重试。'});
      else if (response) reply(value.id, value.type, response);
    });
  });
  chrome.runtime.onMessage.addListener(message => {
    if (message.type === 'LOGIN_PROGRESS' && message.origin === pageOrigin) reply(message.id, 'EVENT', message.result);
  });
})();
