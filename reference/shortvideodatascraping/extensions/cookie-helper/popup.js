document.querySelector('#version').textContent = 'v' + chrome.runtime.getManifest().version;
const origin = self.JILIU_CONFIG.origins[0];
document.querySelector('#origin').textContent = origin;
document.querySelector('#open').onclick = async () => {
  const tabs = await chrome.tabs.query({});
  const tab = tabs.find(tab => { try { return new URL(tab.url).origin === origin; } catch { return false; } });
  if (tab) { await chrome.tabs.update(tab.id, {active:true}); await chrome.tabs.reload(tab.id); }
  else await chrome.tabs.create({url:origin+'/xhs#accounts'});
  window.close();
};
document.querySelector('#guide').onclick = () => chrome.tabs.create({url:origin+'/browser-extension/'});
