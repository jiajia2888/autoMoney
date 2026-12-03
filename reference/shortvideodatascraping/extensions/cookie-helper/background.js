importScripts('config.js', 'platforms.js');
const config = self.JILIU_CONFIG, platforms = self.JILIU_PLATFORMS;
const PREFIX = 'login:', LIMIT = 10 * 60 * 1000;
const inflight = new Set(), timers = new Map();
let starting = false;

function trusted(sender) {
  if (!sender.tab || sender.tab.incognito || sender.frameId !== 0) return false;
  try { return config.origins.includes(new URL(sender.url).origin); } catch { return false; }
}
async function pending() {
  return Object.entries(await chrome.storage.session.get(null)).filter(([key]) => key.startsWith(PREFIX)).map(([,value]) => value);
}
async function remove(attempt) {
  await chrome.storage.session.remove(PREFIX + attempt.id);
  await chrome.alarms.clear(PREFIX + attempt.id);
  clearTimeout(timers.get(attempt.id));
  timers.delete(attempt.id);
}
async function notify(attempt, result) {
  try {
    const tab = await chrome.tabs.get(attempt.tabId);
    if (new URL(tab.url).origin !== attempt.origin) { await remove(attempt); return; }
    await chrome.tabs.sendMessage(attempt.tabId, {type:'LOGIN_PROGRESS', id:attempt.id, origin:attempt.origin, result});
  } catch { /* The page may be refreshing; POLL can recover while the attempt exists. */ }
}
async function inspect(attempt) {
  if (Date.now() > attempt.expires) {
    await remove(attempt);
    return {ok:true, status:'expired', message:'等待登录已超过 10 分钟，请重新获取 Cookie。'};
  }
  let loginTab;
  try { loginTab = await chrome.tabs.get(attempt.loginTabId); }
  catch { await remove(attempt); return {ok:true, status:'cancelled', message:'平台登录页已关闭，请重新获取 Cookie。'}; }
  const platform = platforms[attempt.platform];
  // A redirected or replaced login tab must not trigger a cookie transfer.
  let host = '';
  try { host = new URL(loginTab.url).hostname; } catch { /* Wait for navigation. */ }
  if (host !== platform.domain && !host.endsWith('.' + platform.domain)) return {ok:true, status:'pending'};
  const stores = await chrome.cookies.getAllCookieStores();
  const store = stores.find(value => value.tabIds.includes(attempt.loginTabId));
  if (!store) return {ok:true, status:'pending'};
  const raw = await chrome.cookies.getAll({domain:platform.domain, storeId:store.id});
  const cookies = raw.filter(cookie => platform.hosts.includes(cookie.domain.replace(/^\./,'')) && !cookie.partitionKey && (!cookie.expirationDate || cookie.expirationDate > Date.now()/1000)).map(cookie => ({
    name:cookie.name, value:cookie.value, domain:cookie.domain, path:cookie.path,
    expires:cookie.expirationDate ?? -1, httpOnly:cookie.httpOnly, secure:cookie.secure,
    sameSite:({strict:'Strict',lax:'Lax',no_restriction:'None'})[cookie.sameSite] || 'Lax'
  }));
  if (!cookies.some(cookie => platform.sessions.includes(cookie.name) && cookie.value)) return {ok:true, status:'pending'};
  if (!(await chrome.storage.session.get(PREFIX+attempt.id))[PREFIX+attempt.id]) return {ok:true, status:'cancelled'};
  return {ok:true, status:'ready', platform:attempt.platform, accountId:attempt.accountId, cookies};
}
async function checkAndNotify(attempt) {
  if (inflight.has(attempt.id)) return;
  inflight.add(attempt.id);
  try { const result = await inspect(attempt); if (result.status !== 'pending') await notify(attempt, result); }
  catch { await notify(attempt, {ok:false, error:'无法读取平台 Cookie，请确认插件的网站访问权限后重试。'}); }
  finally { inflight.delete(attempt.id); }
}
function schedule(attempt) {
  clearTimeout(timers.get(attempt.id));
  timers.set(attempt.id, setTimeout(() => { timers.delete(attempt.id); checkAndNotify(attempt); }, 1600));
}
async function handle(message, sender) {
  if (!trusted(sender)) return {ok:false, error:'该页面没有绑定此插件，请从当前工作台重新下载安装。'};
  if (!/^[a-f0-9]{32}$/.test(message.id || '')) return {ok:false, error:'登录请求无效。'};
  if (message.type === 'PING') return {ok:true, status:'connected', version:chrome.runtime.getManifest().version, protocol:1};
  if (message.type === 'START') {
    if (!Object.hasOwn(platforms, message.platform) || typeof message.accountId !== 'string' || !/^[a-zA-Z0-9_-]{1,100}$/.test(message.accountId)) return {ok:false, error:'平台或账号参数无效。'};
    if (starting) return {ok:false, error:'正在打开登录页，请稍候。'};
    starting = true;
    try {
      for (const old of await pending()) {
        if (old.expires < Date.now()) await remove(old);
        else if (old.tabId === sender.tab.id && old.id === message.id) return {ok:true, status:'pending'};
        else return {ok:false, error:'已有登录正在进行，请先完成或取消，再获取其他账号。'};
      }
      const origin = new URL(sender.url).origin;
      const tab = await chrome.tabs.create({url:platforms[message.platform].url, active:true});
      const attempt = {id:message.id, platform:message.platform, accountId:message.accountId, tabId:sender.tab.id, origin, loginTabId:tab.id, expires:Date.now()+LIMIT};
      await chrome.storage.session.set({[PREFIX+message.id]:attempt});
      await chrome.alarms.create(PREFIX+message.id, {periodInMinutes:0.5});
      schedule(attempt);
      return {ok:true, status:'pending'};
    } finally { starting = false; }
  }
  const attempt = (await chrome.storage.session.get(PREFIX+message.id))[PREFIX+message.id];
  if (!attempt) return {ok:true, status:'cancelled', message:'登录等待已结束，请重新获取 Cookie。'};
  if (attempt.tabId !== sender.tab.id || attempt.origin !== new URL(sender.url).origin) return {ok:false, error:'此登录请求不属于当前工作台标签页。'};
  if (message.type === 'POLL') return inspect(attempt);
  if (message.type === 'CANCEL' || message.type === 'ACK') {
    await remove(attempt);
    if (message.type === 'ACK') await chrome.tabs.update(attempt.tabId, {active:true});
    return {ok:true, status:message.type === 'ACK' ? 'completed' : 'cancelled'};
  }
  if (message.type === 'FOCUS') { await chrome.tabs.update(attempt.loginTabId, {active:true}); return {ok:true, status:'pending'}; }
  return {ok:false, error:'不支持的插件请求。'};
}
chrome.runtime.onMessage.addListener((message, sender, reply) => {
  handle(message || {}, sender).then(reply).catch(() => reply({ok:false, error:'插件操作失败，请刷新工作台后重试。'}));
  return true;
});
chrome.cookies.onChanged.addListener(async change => {
  for (const attempt of await pending()) {
    const domain = change.cookie.domain.replace(/^\./,'');
    if (platforms[attempt.platform]?.hosts.includes(domain)) schedule(attempt);
  }
});
chrome.tabs.onUpdated.addListener(async (tabId, change) => {
  if (change.status === 'complete') for (const attempt of await pending()) if (attempt.loginTabId === tabId) schedule(attempt);
});
chrome.tabs.onRemoved.addListener(async tabId => {
  for (const attempt of await pending()) if (attempt.tabId === tabId || attempt.loginTabId === tabId) {
    await remove(attempt);
    if (attempt.tabId !== tabId) await notify(attempt, {ok:true, status:'cancelled', message:'平台登录页已关闭。'});
  }
});
chrome.alarms.onAlarm.addListener(async alarm => {
  if (alarm.name.startsWith(PREFIX)) {
    const attempt = (await chrome.storage.session.get(alarm.name))[alarm.name];
    if (attempt) await checkAndNotify(attempt); else await chrome.alarms.clear(alarm.name);
  }
});
