'use strict';
(() => {
 const root = document.getElementById('view-wxsearch');
 if (!root) return;
 const el = id => document.getElementById(id);
 const html = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const labels = {queued:'等待执行',running:'搜索中',paused:'本轮完成',done:'已结束',error:'失败',cancelled:'已取消',interrupted:'已中断'};
 let tasks = [], current = null, selected = new Set(), known = new Set(), timer, refreshing = false, actionBusy = false, detailBusy = false, generation = 0, lastRows = '', lastTasks = '';
 let cartStates = {}, cartReady = false;
 async function loadCart() {
  cartReady = false;
  if (!current) { cartStates = {}; return; }
  const id = current.id, epoch = generation;
  const data = await request(`/wechat/search/tasks/${id}/cart`);
  if (current?.id === id && epoch === generation) { cartStates = data || {}; cartReady = true; }
 }
 async function request(path, method = 'GET', data, timeoutMs) {
  let res;
  try { res = await fetch('/api/v1' + path, {method, headers:data ? {'Content-Type':'application/json'} : {}, body:data ? JSON.stringify(data) : undefined, signal:AbortSignal.timeout(timeoutMs || (path.endsWith('/detail') || path.endsWith('/import-cart') ? 180000 : 15000))}); }
  catch { throw Error('本地服务未连接或请求超时，请检查服务状态'); }
  let body; try { body = await res.json(); } catch { throw Error('本地服务响应无效'); }
  if (res.status === 404 && /\/wechat\/search\/tasks\/[^/]+\/cart$/.test(path)) throw Error('本机服务版本待更新，购物车选品暂不可用；更新服务后请刷新页面');
  if (!res.ok || body.code !== 0) throw Error(body.message || '请求失败');
  return body.data;
 }
 function error(e) { el('wxSearchError').textContent = e?.message || ''; }
 const active = () => current && ['queued','running'].includes(current.state);
 function selectedAuthors() {
  const authors = new Set();
  for (const oid of selected) {
   const r = (current?.results || []).find(v => v.object_id === oid);
   if (r?.author_id && !known.has(r.author_id)) authors.add(r.author_id);
  }
  return authors;
 }
 function render() {
  const choices = tasks.map(t => `<option value="${html(t.id)}">${html(t.keyword)} · ${html(labels[t.state] || t.state)} · ${t.pages}页</option>`).join('');
  if (choices !== lastTasks) { el('wxSearchTasks').innerHTML = choices || '<option value="">暂无搜索任务</option>'; lastTasks = choices; }
  el('wxSearchTasks').value = current?.id || '';
  el('wxSearchStart').disabled = actionBusy || detailBusy || tasks.some(t => ['queued','running'].includes(t.state));
  el('wxSearchNext').disabled = actionBusy || detailBusy || !current || current.state !== 'paused' || !current.has_more;
  el('wxSearchCancel').disabled = actionBusy || !active();
  el('wxSearchDelete').disabled = actionBusy || detailBusy || !current || active();
  el('wxSearchSummary').textContent = current ? `${labels[current.state] || current.state} · 已取 ${current.pages} / 本轮 ${current.target_pages} 页 · 扫描 ${current.scanned} 条 · 去重 ${current.duplicates} 条 · 保留 ${current.results.length} 条` : '输入关键词，创建独立搜索任务';
  el('wxSearchProgress').max = Math.max(1, current?.target_pages || 1);
  el('wxSearchProgress').value = current?.pages || 0;
  el('wxSearchMessage').textContent = current?.message || '搜索记录保存在本机，关闭页面不影响正在执行的任务。';
  el('wxSearchMessage').classList.toggle('form-error', current?.state === 'error');
  const rows = current?.results || [];
  const signature = JSON.stringify([current?.id, rows, [...selected], [...known], detailBusy, active(), actionBusy, cartReady, cartStates]);
  if (signature !== lastRows) {
   lastRows = signature;
   el('wxSearchResults').innerHTML = rows.length ? rows.map(r => {
    const already = known.has(r.author_id);
    const count = v => v == null ? '未知' : html(String(v));
    const cart = cartStates[r.object_id] || {};
    const selectButton = `<button class="btn small btn-select ${cart.selected ? 'selected' : ''}" data-wxs-cart="${html(r.object_id)}" aria-pressed="${!!cart.selected}" ${actionBusy || detailBusy || !cartReady || cart.downloaded ? 'disabled' : ''}>${cart.downloaded ? '已下载' : cart.selected ? '✓ 已选品' : '＋ 选品'}</button>`;
    return `<tr><td><input type="checkbox" data-wxs-object="${html(r.object_id)}" aria-label="选择作品 ${html(r.title || r.object_id)}" ${selected.has(r.object_id) ? 'checked' : ''}></td><td><strong>${html(r.title || '无标题')}</strong><small>作品 ID：${html(r.object_id)}</small></td><td><strong>${html(r.author_name || '未提供昵称')}</strong><small>${html(r.author_id)}</small><small>${already ? '已在监控列表' : ''}</small></td><td>${count(r.fav_count)}</td><td>${count(r.like_count)}</td><td>${count(r.comment_count)}</td><td>${count(r.forward_count)}</td><td>${selectButton}<button class="btn small" data-wxs-detail="${html(r.object_id)}" ${actionBusy || detailBusy || active() ? 'disabled' : ''}>${r.detail_verified ? '重新核验详情' : '核验详情'}</button><small>${r.detail_verified ? '作品与作者 ID 一致' : '尚未核验详情'}</small></td></tr>`;
   }).join('') : '<tr><td colspan="8">暂无结果。只有微信实际返回的作品会显示在这里。</td></tr>';
  }
  for (const id of [...selected]) if (!(current?.results || []).some(r => r.object_id === id)) selected.delete(id);
  const authors = selectedAuthors();
  el('wxSearchSelectAll').checked = rows.length > 0 && rows.every(r => selected.has(r.object_id));
  el('wxSearchSelectAll').indeterminate = selected.size > 0 && !el('wxSearchSelectAll').checked;
  el('wxSearchAdd').disabled = actionBusy || !authors.size;
  el('wxSearchAdd').textContent = `将选中作者加入监控（${authors.size}）`;
  const pending = [...selected].filter(id => !cartStates[id]?.selected && !cartStates[id]?.downloaded);
  el('wxSearchCart').disabled = actionBusy || detailBusy || !cartReady || !pending.length;
  el('wxSearchCart').textContent = `加入购物车（${pending.length}）`;
 }
 async function connection() {
  const st = await request('/wechat/search/status');
  el('wxSearchConnection').dataset.state = st.state;
  el('wxSearchConnectionText').textContent = `${st.message} · 页面连接 ${st.clients} · 详情${st.detail_ready ? '就绪' : '未就绪'}`;
 }
 async function refresh() {
  if (refreshing || root.hidden) return;
  if (actionBusy || detailBusy) { schedule(); return; }
  refreshing = true;
  const epoch = generation;
  try {
   const [list] = await Promise.all([request('/wechat/search/tasks'), connection()]);
   if (epoch !== generation) return;
   tasks = list;
   const id = current?.id || tasks[0]?.id;
   const loaded = id ? await request('/wechat/search/tasks/' + encodeURIComponent(id)) : null;
   if (epoch !== generation) return;
   current = loaded;
   await loadCart();
   if (epoch !== generation) return;
   render();
  } catch (e) { error(e); }
  finally { refreshing = false; schedule(); }
 }
 function schedule() { clearTimeout(timer); if (!root.hidden) timer = setTimeout(refresh, active() ? 1500 : 6000); }
 async function act(fn) {
  if (actionBusy) return;
  actionBusy = true; generation++; error(null); render();
  try { await fn(); } catch (e) { error(e); }
  finally {
   try { await loadCart(); } catch (e) { error(e); }
   actionBusy = false; render(); schedule();
  }
 }
 function adopt(t) { current = t; selected.clear(); cartReady = false; cartStates = {}; const i = tasks.findIndex(x => x.id === t.id); if (i < 0) tasks.unshift(t); else tasks[i] = t; }
 el('wxSearchForm').addEventListener('submit', e => {
  e.preventDefault();
  act(async () => adopt(await request('/wechat/search/tasks', 'POST', {keyword:el('wxSearchKeyword').value.trim(),pages:Number(el('wxSearchPages').value)})));
 });
 el('wxSearchTasks').addEventListener('change', () => act(async () => {
  current = await request('/wechat/search/tasks/' + encodeURIComponent(el('wxSearchTasks').value)); selected.clear();
 }));
 el('wxSearchNext').addEventListener('click', () => act(async () => adopt(await request(`/wechat/search/tasks/${current.id}/next`, 'POST', {}))));
 el('wxSearchCancel').addEventListener('click', () => act(async () => adopt(await request(`/wechat/search/tasks/${current.id}/cancel`, 'POST', {}))));
 el('wxSearchDelete').addEventListener('click', () => act(async () => {
  const id = current.id; await request(`/wechat/search/tasks/${id}`, 'DELETE'); tasks = tasks.filter(t => t.id !== id); current = null; selected.clear(); await refresh();
 }));
 el('wxSearchCheck').addEventListener('click', () => act(connection));
 el('wxSearchSelectAll').addEventListener('change', e => {
  selected = e.target.checked ? new Set((current?.results || []).map(r => r.object_id)) : new Set(); render();
 });
 root.addEventListener('change', e => {
  const id = e.target.dataset.wxsObject; if (!id) return;
  if (e.target.checked) selected.add(id); else selected.delete(id); render();
 });
 root.addEventListener('click', async e => {
  const cartButton = e.target.closest('[data-wxs-cart]');
  if (cartButton) {
   if (actionBusy || detailBusy || !cartReady || cartButton.disabled) return;
   return act(async () => {
    const id = cartButton.dataset.wxsCart, item = cartStates[id];
    if (item?.selected) await request('/cart', 'DELETE', {video_ids:[item.video_id]});
    else await request(`/wechat/search/tasks/${current.id}/cart`, 'POST', {object_ids:[id],ip_id:Number(el('wxSearchIP').value)||0});
    await window.Cart.sync();
    el('wxSearchAddMessage').textContent = item?.selected ? '已移出购物车' : '已加入购物车，可前往购物车统一下载';
   });
  }
  const btn = e.target.closest('[data-wxs-detail]'); if (!btn || detailBusy || actionBusy || active()) return;
  const taskID = current.id, epoch = generation;
  detailBusy = true; render(); error(null);
  try {
   const r = await request(`/wechat/search/tasks/${taskID}/detail`, 'POST', {object_id:btn.dataset.wxsDetail});
   if (current?.id === taskID && epoch === generation) current.results = current.results.map(old => old.object_id === r.object_id ? r : old);
  } catch (err) { error(err); }
  finally { detailBusy = false; render(); schedule(); }
 });
 el('wxSearchAdd').addEventListener('click', () => act(async () => {
  const authors = [...selectedAuthors()];
  if (authors.length > 20) throw Error('每次最多添加20位作者，请减少勾选');
  const interval = Number(el('wxSearchInterval').value);
  if (!Number.isInteger(interval) || interval < 5 || interval > 10080) throw Error('监控间隔需为5至10080分钟');
  const existing = await request('/accounts?platform=wx'); known = new Set(existing.map(a => a.platform_account_id));
  let added = 0, skipped = 0; const failed = [];
  for (const id of authors) {
   if (known.has(id)) { skipped++; continue; }
   const r = current.results.find(v => v.author_id === id);
   if (!r?.author_name) { failed.push('作者缺少昵称：' + id); continue; }
   try {
    await request('/accounts?platform=wx', 'POST', {input:id,display_name:r.author_name,ip_id:Number(el('wxSearchIP').value),interval_minutes:interval,threshold:10000,max_items:50,enabled:el('wxSearchEnabled').checked,notify_new:false,notify_threshold:true,auto_download:false});
    known.add(id); added++;
   } catch (e) { failed.push(`${r.author_name}：${e.message}`); }
  }
  el('wxSearchAddMessage').textContent = `监控新增 ${added} 位，已存在 ${skipped} 位`;
  if (failed.length) throw Error(failed.join('；'));
 }));
 el('wxSearchCart').addEventListener('click', () => act(async () => {
  const ids = [...selected].filter(id => !cartStates[id]?.selected && !cartStates[id]?.downloaded);
  let added = 0;
  try {
   for (let n = 0; n < ids.length; n += 200) {
    const batch = ids.slice(n, n + 200);
    cartStates = await request(`/wechat/search/tasks/${current.id}/cart`, 'POST', {object_ids:batch,ip_id:Number(el('wxSearchIP').value)||0});
    batch.forEach(id => selected.delete(id)); added += batch.length;
    el('wxSearchAddMessage').textContent = `已加入购物车 ${added} 条，可前往购物车统一下载`;
   }
  } finally { await window.Cart.sync(); }
 }));
 el('wxSearchViewCart').addEventListener('click', () => switchView('cart'));
 window.WechatSearch = {open:async () => {
  error(null); clearTimeout(timer); generation++; render();
  try {
   const [accounts, ips] = await Promise.all([request('/accounts?platform=wx'), request('/production/ips')]);
   known = new Set(accounts.map(a => a.platform_account_id));
   const old = el('wxSearchIP').value;
   el('wxSearchIP').innerHTML = '<option value="0">未关联 IP</option>' + ips.map(ip => `<option value="${html(ip.id)}">${html(ip.name)}</option>`).join('');
   el('wxSearchIP').value = old || '0';
  } catch (e) { error(e); }
  await refresh();
 }};
 if (!root.hidden) window.WechatSearch.open();
})();
