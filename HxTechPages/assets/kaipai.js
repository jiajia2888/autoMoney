'use strict';
(() => {
 const root = document.querySelector('#view-kaipai');
 if (!root) return;

 const TIER_KEY = 'kaipaiTemplateTier';
 let status = null;
 let catalog = null;
 let localTemplates = [];
 let sources = [];
 let jobs = [];
 let tier = 'free'; // 'free' | 'paid'
 let paidTaskName = '';
 let paramValues = {};
 let pollTimer = null;
 let busy = false;
 let fetching = false;
 let catalogError = '';
 let lastSeenCount = 0;
 let ipStyles = {};
 let pendingKey = '';
 // 多选模版：一个视频一次选多个模版，一键各生成一条。key: 'l:<模版ID>' 或 'p:<收费卡序号>'。
 const picked = new Map();
 const QC_KEY = 'kaipaiQuickCut';
 let quickCut = false;
 const PAID_SUB_KEY = 'kaipaiPaidSub';
 let paidSub = 'wg'; // wg 网感剪辑 | dyn 动态字幕 | qc 文字快剪
 const LAST_TPL_KEY = 'kaipaiLastTemplate';
 const LAST_SRC_KEY = 'kaipaiLastSourceKey';
 let lastTpl = null;
 let lastSourceKey = '';
 try { lastTpl = JSON.parse(localStorage.getItem(LAST_TPL_KEY) || 'null'); } catch {}
 try { lastSourceKey = localStorage.getItem(LAST_SRC_KEY) || ''; } catch {}
 let freeExpanded = false;
 let paidExpanded = false;
 function saveLastTpl(obj) {
  lastTpl = obj;
  try { localStorage.setItem(LAST_TPL_KEY, JSON.stringify(obj)); } catch {}
 }
 function saveLastSource(key) {
  lastSourceKey = String(key || '');
  try { if (lastSourceKey) localStorage.setItem(LAST_SRC_KEY, lastSourceKey); } catch {}
 }
 // 自定义背景音乐：开拍接口没有音乐参数，字幕做完后由本机 ffmpeg 混进去，免费/开拍模版通用。
 const BGM_KEY = 'kaipaiBgm';
 const IP_BGM_KEY = 'kaipaiIpBgm';
 let bgmTracks = [];
 let bgm = { id: '', volume: 25 };
 let ipBgm = {};
 try { bgm = { ...bgm, ...JSON.parse(localStorage.getItem(BGM_KEY) || '{}') }; } catch {}
 try { ipBgm = JSON.parse(localStorage.getItem(IP_BGM_KEY) || '{}') || {}; } catch {}
 try { paidSub = localStorage.getItem(PAID_SUB_KEY) || 'wg'; } catch {}
 try { quickCut = localStorage.getItem(QC_KEY) === '1'; } catch {}

 try { tier = localStorage.getItem(TIER_KEY) === 'paid' ? 'paid' : 'free'; } catch {}
 const $k = s => root.querySelector(s);
 const card = 'padding:16px;background:#fff;border:1px solid var(--line);border-radius:12px';

 root.innerHTML = `
  <div class="kp-wrap kp-layout">
   <aside class="kp-side" style="${card}">
    <div class="kp-side-head">
     <strong style="font-size:15px">1 · 选择流水线成片</strong>
     <div class="kp-side-btns">
      <button type="button" class="btn small" id="kpRefreshSourcesBtn" title="刷新视频列表">↻</button>
     </div>
    </div>
    <select id="kpSourceSelect" aria-label="选择视频" hidden></select>
    <div id="kpSourcePicker" class="kp-side-body"></div>
   </aside>

   <div class="kp-main">
   <section style="${card}">
    <div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:10px;margin-bottom:12px">
     <strong style="font-size:15px">2 · 选模板，点一下就生成</strong>
     <div class="kp-tabs" role="tablist">
      <button type="button" role="tab" class="kp-tab" data-kp-tier="free">🆓 免费模版</button>
      <button type="button" role="tab" class="kp-tab" data-kp-tier="paid">💎 收费模版（开拍）</button>
     </div>
    </div>

    <div id="kpIPStyle"></div>
    <div id="kpBgm"></div>

    <div id="kpFreePanel">
     <label style="display:block;margin-bottom:12px"><strong>顶部大标题（可选，回车或用 / 分两行，留空则不加）</strong>
      <textarea id="kpLocalTopTitle" rows="2" placeholder="例如：&#10;先解决问题&#10;再谈你的产品" style="width:100%;margin-top:4px;padding:8px;border:1px solid var(--line);border-radius:8px"></textarea>
     </label>
     <div id="kpLocalTplList" class="kp-tpl-grid"></div>
     <small class="muted">本机 Whisper 识别时间轴 + 本地渲染：不限次数、不扣费、不加水印。</small>
    </div>

    <div id="kpPaidPanel" hidden>
     <div id="kpPaidSetup"></div>
     <div id="kpWanggan"></div>
     <div id="kpPaidList" class="kp-tpl-grid"></div>
     <details id="kpAdvanced" style="margin-top:12px"><summary style="cursor:pointer;color:#64748b">高级：按开拍任务参数逐项填写</summary>
      <div id="kpCatalogBody" style="margin-top:10px"></div>
      <button type="button" class="btn primary" id="kpSubmitBtn" style="margin-top:10px">✨ 按以上参数提交开拍（收费）</button>
     </details>
    </div>

    <div id="kpPickBar" class="kp-pickbar" hidden></div>
    <div id="kpResultsWrap" style="margin-top:16px;padding-top:14px;border-top:1px dashed var(--line)">
     <strong id="kpResultsTitle">本视频的生成结果</strong>
     <div id="kpResults" class="kp-results"></div>
    </div>
   </section>

   <details id="kpHistory" style="${card}">
    <summary style="cursor:pointer"><strong id="kpHistoryTitle">其他视频的历史成片</strong></summary>
    <div id="kpHistoryList" class="kp-results" style="margin-top:10px"></div>
   </details>
   </div>
  </div>
 `;

 const stText = { queued: '排队中', running: '生成中…', success: '已完成', error: '失败' };
 // Show 开拍 jobs by catalog name + chosen template label instead of the raw material ID.
 function paidJobName(j) {
  const t = (catalog?.tasks || []).find(x => (x.task_name || x.name) === j.task_name);
  if (!t) return j.task_name;
  const flat = j.params?.parameter || j.params || {};
  const props = getSchemaProps(t);
  const opt = Object.keys(flat).map(k => (props[k]?.options || props[k]?.enum || []).find(o => String(typeof o === 'object' ? o.value : o) === String(flat[k]))).find(Boolean);
  const label = opt ? (typeof opt === 'object' ? (opt.label || opt.value) : opt) : '';
  return label ? `${t.name || j.task_name} · ${label}` : (t.name || j.task_name);
 }
 const isLocal = j => String(j.task_name || '').startsWith('本地免费') || String(j.id || '').startsWith('loc-');
 function jobCard(j) {
  const tplName = isLocal(j)
   ? (localTemplates.find(t => t.id === j.params?.template_id)?.name || String(j.task_name).replace('本地免费 · ', ''))
   : paidJobName(j);
  return `<article class="kp-result">
   <div style="display:flex;justify-content:space-between;gap:6px;align-items:center">
    <strong style="font-size:13px">${isLocal(j) ? '🆓' : '💎'} ${esc(tplName || '')}</strong>
    <span class="status-badge ${esc(j.status)}">${esc(stText[j.status] || j.status)}</span>
   </div>
   ${j.bgm ? `<small class="kp-bgm-tag ${j.bgm_error ? 'bad' : ''}" title="${esc(j.bgm_error || '')}">🎵 ${esc(j.bgm.name || '自定义音乐')} · ${Math.round((j.bgm.volume || 0) * 100)}%${j.bgm_error ? ' · 未混入（已保留无音乐版）' : ''}</small>` : ''}
   ${j.status === 'success'
    ? `<button type="button" class="kp-poster-btn" data-kp-play="/api/v1/kaipai/jobs/${esc(j.id)}/file" style="position:relative;width:100%;aspect-ratio:9/16;border:0;border-radius:6px;overflow:hidden;background:#0f172a;cursor:pointer;padding:0;display:flex;align-items:center;justify-content:center;color:#fff"><span style="background:rgba(255,255,255,.16);padding:8px 14px;border-radius:999px;font-size:13px;font-weight:600">▶ 点击播放</span></button>
       <div style="display:flex;gap:6px"><a class="btn small" style="flex:1;text-align:center" href="/api/v1/kaipai/jobs/${esc(j.id)}/file?download=1">下载 MP4</a><button type="button" class="btn small danger" data-kp-delete="${esc(j.id)}">删除</button></div>`
    : j.status === 'error'
     ? `<p class="form-error" style="margin:0;font-size:12px">${esc(j.error || '生成失败')}</p>
        <button type="button" class="btn small danger" data-kp-delete="${esc(j.id)}">删除</button>`
     : '<div class="kp-result-wait">⏳ 正在识别时间轴并渲染字幕…</div>'}
   <small class="muted">${new Date(j.created_at).toLocaleString('zh-CN')}</small>
  </article>`;
 }

 function renderResults() {
  const key = $k('#kpSourceSelect').value;
  const mine = jobs.filter(j => j.source_key === key).sort((a, b) => String(a.created_at).localeCompare(String(b.created_at)));
  const eligibleKeys=new Set(sources.filter(s=>pickIP==='all'||ipKey(s)===pickIP).map(s=>s.key));
  const others = jobs.filter(j => j.source_key !== key && eligibleKeys.has(j.source_key)).sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)));
  $k('#kpResultsTitle').textContent = mine.length ? `本视频的生成结果（${mine.length}）` : '本视频的生成结果';
  $k('#kpResults').innerHTML = mine.length ? mine.map(jobCard).join('') : '<p class="muted" style="margin:6px 0 0">选好模板点「用这个生成」，结果会依次接在这里。</p>';
  lastSeenCount = mine.length;
  $k('#kpHistoryTitle').textContent = `其他视频的历史成片（${others.length}）`;
  $k('#kpHistory').hidden = !others.length;
  $k('#kpHistoryList').innerHTML = others.map(j => jobCard(j).replace('<article class="kp-result">', `<article class="kp-result"><small class="muted">${esc(j.source_name || j.source_key)}</small>`)).join('');
 }

 // ---- 左侧选视频：按 IP 分组的竖向滚动列表 + 顶部当前视频预览（下拉框保留但隐藏，作为状态来源）----
 const KIND_LABEL = { production: '流水线成片' };
 const NO_IP = 'none';
 let pickIP = 'all', pickQuery = '', pickScrollTo = true;
 const srcFile = x => `/api/v1/kaipai/sources/file?key=${encodeURIComponent(x.key)}`;
 const srcTime = x => x.updated_at ? new Date(x.updated_at).toLocaleString('zh-CN', { hour12: false, month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' }) : '';
 const ipKey = x => x.ip_id && x.ip_name ? String(x.ip_id) : NO_IP;
 const thumb = x => x.kind === 'video' && x.preview_url
  ? `<img src="${esc(x.preview_url)}" alt="" loading="lazy">`
  : `<video src="${esc(srcFile(x))}#t=0.8" preload="metadata" muted playsinline></video>`;
 function ipGroups() {
  const m = new Map();
  sources.forEach(x => { const k = ipKey(x); if (!m.has(k)) m.set(k, { key: k, name: k === NO_IP ? '未归属 IP' : x.ip_name, items: [] }); m.get(k).items.push(x); });
  return [...m.values()].sort((a, b) => (a.key === NO_IP) - (b.key === NO_IP) || b.items.length - a.items.length);
 }
 function renderPicker() {
  const box = $k('#kpSourcePicker'); if (!box) return;
  if (!sources.length) { box.innerHTML = '<p class="muted">暂无流水线成片。请先在「生产流水线」生成并完成下载，成片会按 IP 出现在这里。</p>'; return; }
  const cur = currentSource();
  const groups = ipGroups();
  const q = pickQuery.trim().toLowerCase();
  const match = x => (!q || (x.title + ' ' + (x.sub_label || '') + ' ' + (x.ip_name || '')).toLowerCase().includes(q));
  const shown = groups.filter(g => pickIP === 'all' || g.key === pickIP).map(g => ({ ...g, items: g.items.filter(match) })).filter(g => g.items.length);
  const ipChips = [['all', `全部 ${sources.length}`], ...groups.map(g => [g.key, `${g.name} ${g.items.length}`])];
  if(pickIP!=='all'&&!groups.some(g=>g.key===pickIP))ipChips.push([pickIP,`IP #${pickIP} 0`]);

  const row = x => `<button type="button" class="kp-src-row ${cur?.key === x.key ? 'on' : ''}" data-src-key="${esc(x.key)}" title="${esc(x.title)}">
     ${thumb(x)}<span class="kp-src-info"><b>${esc(x.title)}</b>
     <small><em class="k-${esc(x.kind)}">${esc(KIND_LABEL[x.kind] || x.kind)}</em>${x.kind === 'video' && x.sub_label ? ' · ' + esc(x.sub_label) : ''}</small>
     <small>${esc(srcTime(x))}</small></span></button>`;
  const list = $k('.kp-src-list'); const keep = list ? list.scrollTop : 0;
  box.innerHTML = `<div class="kp-src-current">${cur ? `<video controls playsinline preload="metadata" src="${esc(srcFile(cur))}"${cur.kind === 'video' && cur.preview_url ? ` poster="${esc(cur.preview_url)}"` : ''}></video>
     <div><strong>${esc(cur.title)}</strong><small class="muted">${esc(cur.ip_name || '未归属 IP')} · ${esc(KIND_LABEL[cur.kind] || '')}${srcTime(cur) ? ' · ' + esc(srcTime(cur)) : ''}</small></div>` : '<p class="muted">在下方列表点一条视频</p>'}</div>
   <div class="kp-src-filter">
    <div class="kp-src-bar" aria-label="按 IP 筛选">${ipChips.map(([k, l]) => `<button type="button" class="kp-chip ${pickIP === k ? 'on' : ''}" data-src-ip="${esc(k)}">${esc(l)}</button>`).join('')}</div>

    <input type="search" id="kpSrcSearch" placeholder="搜索成片标题 / IP" value="${esc(pickQuery)}">
   </div>
   <div class="kp-src-list">${shown.length ? shown.map(g => `<div class="kp-src-group"><div class="kp-src-gh">${esc(g.name)} <span>${g.items.length}</span></div>${g.items.map(row).join('')}</div>`).join('') : '<p class="muted">没有匹配的视频</p>'}</div>`;
  const nl = $k('.kp-src-list');
  if (pickScrollTo) { pickScrollTo = false; const on = nl.querySelector('.kp-src-row.on'); if (on) nl.scrollTop = on.offsetTop - nl.offsetTop - 40; }
  else nl.scrollTop = keep;
 }
 function pickSource(key) {
  const sel = $k('#kpSourceSelect'); if (!key || sel.value === key) return;
  sel.value = key; sel.dispatchEvent(new Event('change', { bubbles: true }));
 }

 function renderSources(selectKey = '') {
  sources = sources.filter(s => s.kind === 'production' && Number(s.ip_id) > 0);
  const sel = $k('#kpSourceSelect'), prev = selectKey || sel.value || lastSourceKey;
  const explicit = sources.find(s => s.key === (selectKey || (!sel.value ? lastSourceKey : '')));
  if (explicit) { pickIP = ipKey(explicit); pickQuery = ''; pickScrollTo = !!selectKey; }
  const eligible = sources.filter(s => pickIP === 'all' || ipKey(s) === pickIP);
  sel.innerHTML = eligible.map(s => `<option value="${esc(s.key)}">${esc(s.ip_name)} · ${esc(s.title)}</option>`).join('') || '<option value="">暂无流水线成片</option>';
  if (prev && eligible.some(s => s.key === prev)) sel.value = prev;
  if (sel.value) saveLastSource(sel.value);
  renderPicker();
 }

 function renderTier() {
  root.querySelectorAll('[data-kp-tier]').forEach(b => b.classList.toggle('active', b.dataset.kpTier === tier));
  $k('#kpFreePanel').hidden = tier !== 'free';
  $k('#kpPaidPanel').hidden = tier !== 'paid';
  root.querySelector('[data-kp-tier="free"]').textContent = `🆓 免费模版（${localTemplates.length}）`;
  root.querySelector('[data-kp-tier="paid"]').textContent = `💎 收费模版（开拍${paidCards().length ? ' · ' + paidCards().length : ''}）`;
 }

 function renderLocalTemplates() {
  const list = $k('#kpLocalTplList');
  if (!localTemplates.length) { list.innerHTML = '<p class="muted">正在加载免费模板…</p>'; return; }
  const src = currentSource(), fav = src?.ip_id ? ipStyles[src.ip_id] : null;
  const preferred = (lastTpl?.kind === 'local' && localTemplates.find(t => t.id === lastTpl.id))
   || (fav?.kind === 'local' && localTemplates.find(t => t.id === fav.template_id))
   || localTemplates[0];
  const shown = freeExpanded ? localTemplates : [preferred];
  const toggleBtn = localTemplates.length > 1
   ? `<div class="kp-tpl-bar" style="grid-column:1/-1;display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;margin-bottom:2px">
      <span class="muted" style="font-size:12px">${freeExpanded ? `已展开全部 ${localTemplates.length} 个免费模版` : `默认仅显示上次/当前模版（共 ${localTemplates.length} 个）`}</span>
      <button type="button" class="btn small ${freeExpanded ? '' : 'primary'}" data-toggle-free-tpls>${freeExpanded ? '收起模版列表 ▲' : `🎨 选模版（展开全部 ${localTemplates.length} 个）`}</button>
     </div>`
   : '';
  list.innerHTML = toggleBtn + shown.map(t => `<article class="kp-tpl ${picked.has('l:' + t.id) ? 'picked' : ''}">${pickBox('l:' + t.id)}
    <img src="${esc(t.preview_url)}" alt="${esc(t.name)} 预览" loading="lazy">
    <div class="kp-tpl-body">
     <div style="display:flex;justify-content:space-between;gap:6px;align-items:center"><strong>${esc(t.name)}</strong><span class="kp-tag free">${!freeExpanded && t.id === preferred.id ? '上次模版' : '免费'}</span></div>
     <p class="muted">${esc(t.desc)}</p>
     <div class="kp-tpl-actions"><button type="button" class="btn primary small" data-local-go="${esc(t.id)}">用这个生成</button>${favButton(styleFromLocal(t), `data-fav-local="${esc(t.id)}"`)}</div>
    </div>
   </article>`).join('');
 }

 // Paid templates come only from the account's real 开拍 catalog; nothing is guessed.
 // v2 schemas nest user fields under params.parameter; flatten for the form and wrap on submit.
 function isNested(task) { return !!task?.params_schema?.properties?.parameter?.properties; }
 function getSchemaProps(task) {
  const schema = task?.params_schema || task?.parameter_schema || {};
  const props = isNested(task) ? schema.properties.parameter.properties : (schema.properties || schema);
  return (props && typeof props === 'object' && !Array.isArray(props)) ? props : {};
 }
 function wrapParams(taskName, flat) {
  const t = (catalog?.tasks || []).find(x => (x.task_name || x.name) === taskName);
  return isNested(t) && Object.keys(flat).length ? { parameter: flat } : flat;
 }
 const isVideoTask = t => !t.media_type || t.media_type === 'video';
 const isSubtitleTask = t => /字幕|subtitle|caption|网感|快剪/i.test((t.task_name || '') + (t.name || '') + (t.description || ''));
 function paidCards() {
  const tasks = (catalog?.tasks || []).filter(t => isVideoTask(t) && isSubtitleTask(t));
  const out = [];
  for (const t of tasks) {
   const tn = t.task_name || t.name;
   const props = getSchemaProps(t);
   const key = Object.keys(props).find(k => /template|style|模板|风格/i.test(k + (props[k]?.title || '')) && Array.isArray(props[k]?.enum || props[k]?.options));
   if (key) {
    for (const o of (props[key].enum || props[key].options)) {
     const v = typeof o === 'object' ? (o.value ?? o.id ?? o.name) : o;
     const label = typeof o === 'object' ? (o.label ?? o.name ?? v) : o;
     const pv = typeof o === 'object' ? (o.preview || o.cover || o.thumbnail || '') : '';
     out.push({ task: tn, title: String(label), desc: t.name || tn, params: { [key]: v }, preview: typeof pv === 'object' ? (pv.url || '') : pv });
    }
   } else {
    out.push({ task: tn, title: t.name || tn, desc: t.description || '', params: {}, preview: '' });
   }
  }
  // Plain tasks (e.g. 动态字幕) first, then each real template option.
  return out.sort((a, b) => (Object.keys(a.params).length > 0) - (Object.keys(b.params).length > 0));
 }

 // ---- 网感剪辑：开拍开放接口里的「网感模板」任务支持先做文字快剪（enable_quick_cut）----
 function quickCutTask() { return (catalog?.tasks || []).find(t => 'enable_quick_cut' in getSchemaProps(t)); }
 function cardFlat(c) {
  const f = { ...c.params };
  if (quickCut && 'enable_quick_cut' in getSchemaProps((catalog?.tasks || []).find(t => (t.task_name || t.name) === c.task))) f.enable_quick_cut = true;
  return f;
 }
 // Same split as 开拍's own editor: 网感模板 (templates + 文字快剪 switch), 动态字幕, 文字快剪.
 const cardGroup = c => Object.keys(c.params).length ? 'wg' : /快剪/.test(c.title) ? 'qc' : 'dyn';
 const PAID_SUBS = [['wg', '🎬 网感剪辑'], ['dyn', '🔤 动态字幕'], ['qc', '✂️ 文字快剪']];
 function renderWanggan() {
  const box = $k('#kpWanggan'), cards = paidCards();
  if (!cards.length) { box.innerHTML = ''; return; }
  const counts = {}; cards.forEach(c => { const g = cardGroup(c); counts[g] = (counts[g] || 0) + 1; });
  if (!counts[paidSub]) paidSub = PAID_SUBS.find(([k]) => counts[k])?.[0] || 'wg';
  const t = quickCutTask();
  box.innerHTML = `<div class="kp-subtabs">${PAID_SUBS.filter(([k]) => counts[k]).map(([k, l]) => `<button type="button" class="kp-chip ${paidSub === k ? 'on' : ''}" data-paid-sub="${k}">${l}${k === 'wg' ? ` · ${counts[k]} 个模版` : ''}</button>`).join('')}</div>
   ${paidSub === 'wg' ? `<div class="kp-wanggan">
    ${t ? `<label><input type="checkbox" id="kpQuickCut" ${quickCut ? 'checked' : ''}> 先做「文字快剪」再套网感模版（自动剪掉口误、重复和长停顿）</label>` : ''}
    <small class="muted">这里是开拍开放接口给你账号的全部网感模版（接口返回的完整列表）。网页版「网感剪辑」里的 简洁黄白、轻透雅粉、双语系列 等目前接口没有提供，两边只有「基础白金」重合；接口不能选音乐，要加背景音乐用上面的「🎵 背景音乐」（本机混入）；想要简洁黄白效果可用「免费模版」里的同名自制版。</small>
   </div>` : paidSub === 'qc' ? '<p class="muted" style="margin:8px 0">只做文字快剪：自动剪掉口误、重复和长停顿，不加网感包装。</p>' : '<p class="muted" style="margin:8px 0">开拍动态字幕：自动识别并加逐句动态字幕。</p>'}`;
 }

 // ---- IP 常用风格：按视频所属 IP 记住一个模版，放在最前面 ----
 const currentSource = () => sources.find(x => x.key === $k('#kpSourceSelect').value);
 function styleFromLocal(t) { return { kind: 'local', template_id: t.id, label: t.name, preview: t.preview_url || '' }; }
 function styleFromPaid(c) {
  const f = cardFlat(c);
  const label = (Object.keys(c.params).length ? `${c.desc} · ${c.title}` : c.title) + (f.enable_quick_cut ? ' · 文字快剪' : '');
  return { kind: 'kaipai', task_name: c.task, params: wrapParams(c.task, f), label, preview: c.preview || '' };
 }
 // Key order differs between the browser and the server's saved copy, so compare canonically.
 const canon = v => Array.isArray(v) ? `[${v.map(canon).join(',')}]` : v && typeof v === 'object' ? `{${Object.keys(v).sort().map(k => JSON.stringify(k) + ':' + canon(v[k])).join(',')}}` : JSON.stringify(v ?? null);
 const sameStyle = (a, b) => !!a && !!b && a.kind === b.kind && (a.template_id || '') === (b.template_id || '') && (a.task_name || '') === (b.task_name || '') && canon(a.params || {}) === canon(b.params || {});
 function favButton(st, attr) {
  const src = currentSource();
  if (!src?.ip_id) return '';
  const on = sameStyle(ipStyles[src.ip_id], st);
  return on ? `<span class="kp-tag fav">⭐ ${esc(src.ip_name)}常用</span>` : `<button type="button" class="btn small" ${attr} title="设为「${esc(src.ip_name)}」的常用风格">☆ 设为常用</button>`;
 }
 function renderIPStyle() {
  const box = $k('#kpIPStyle'), src = currentSource();
  if (!src) { box.innerHTML = ''; return; }
  if (!src.ip_id) { box.innerHTML = `<div class="kp-ipstyle empty"><span>这条视频还没关联 IP。到「生产流水线」关联 IP 后，可以给 IP 设一个常用字幕风格。</span></div>`; return; }
  const st = ipStyles[src.ip_id];
  if (!st) { box.innerHTML = `<div class="kp-ipstyle empty"><strong>⭐ 「${esc(src.ip_name)}」常用风格</strong><span>还没设置：在下面任意模版上点「☆ 设为常用」，以后这个 IP 的视频都会把它放在第一个。</span></div>`; return; }
  const paid = st.kind === 'kaipai';
  box.innerHTML = `<div class="kp-ipstyle">
    ${st.preview ? `<img src="${esc(st.preview)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : '<div class="kp-tpl-noimg">常用</div>'}
    <div class="kp-ipstyle-body">
     <small class="muted">⭐ 「${esc(src.ip_name)}」常用风格</small>
     <strong>${esc(st.label)}</strong>
     <span class="kp-tag ${paid ? 'paid' : 'free'}">${paid ? '收费 · 开拍' : '免费'}</span>
     <div class="kp-tpl-actions"><button type="button" class="btn primary small" data-ipstyle-go>用常用风格生成</button><button type="button" class="btn small" data-ipstyle-clear>取消常用</button></div>
    </div>
   </div>`;
 }
 async function saveIPStyle(st) {
  const src = currentSource(); if (!src?.ip_id) return;
  try {
   ipStyles = await api(`/kaipai/ip-styles/${src.ip_id}`, 'PUT', st) || {};
   toast(`已设为「${src.ip_name}」的常用风格：${st.label}`);
  } catch (e) { toast(e.message, true); }
  renderIPStyle(); renderLocalTemplates(); renderPaid();
 }

 function catalogInfo() {
  if (!catalog) return '';
  const when = catalog.fetched_at ? new Date(catalog.fetched_at).toLocaleString('zh-CN', { hour12: false }) : '';
  const n = paidCards().length, total = (catalog.tasks || []).length;
  return `${when ? when + ' 拉取' : '已拉取'}：账号开通 ${total} 项能力，其中字幕模版 ${n} 个`;
 }
 function renderPaid() {
  const setup = $k('#kpPaidSetup');
  const ready = status?.sdk_installed && status?.ak_configured;
  const sdk = status?.sdk_installed ? '✅ 开拍 SDK 已安装' : '⚠️ 未安装开拍官方 SDK（action_api_sdk）';
  const ak = status?.ak_configured ? `✅ 凭据已配置（${esc(status.ak_masked || '已设置')}）` : '⚠️ 未配置开拍 MT_AK / MT_SK';
  setup.innerHTML = `<div class="kp-paid-setup ${ready ? 'ok' : ''}">
    <div><strong>${sdk}</strong> · <strong>${ak}</strong></div>
    <p class="muted" style="margin:6px 0">收费模版直接调用开拍官方接口生成，按开拍账号规则扣费；模版列表来自你账号实际开通的目录，不预设、不猜测。</p>
    <div style="display:flex;gap:8px;flex-wrap:wrap">
     <button type="button" class="btn small" id="kpToggleCredsBtn">配置 MT_AK / MT_SK</button>
     <button type="button" class="btn small primary" id="kpFetchCatalogBtn" ${ready && !fetching ? '' : 'disabled'}>${fetching ? '⏳ 正在拉取开拍模版…' : '🔄 拉取开拍模版（只读不扣费）'}</button>
     <span class="muted" id="kpCatalogInfo" style="align-self:center">${fetching ? '正在连接开拍，约 5–20 秒' : catalogInfo()}</span>
    </div>
    <div id="kpCredsBox" hidden style="margin-top:10px;display:flex;gap:8px;flex-wrap:wrap;align-items:end">
     <label style="flex:1;min-width:180px">MT_AK<input id="kpAKInput" placeholder="开拍 Access Key" style="width:100%"></label>
     <label style="flex:1;min-width:180px">MT_SK<input id="kpSKInput" type="password" placeholder="开拍 Secret Key" style="width:100%"></label>
     <button type="button" class="btn small primary" id="kpSaveCredsBtn">保存到本机</button>
    </div>
    ${status?.sdk_error && !status.sdk_installed ? `<small style="color:#b91c1c">${esc(status.sdk_error)}</small>` : ''}
    <p id="kpCatalogError" class="form-error" role="alert" ${catalogError ? '' : 'hidden'} style="margin-top:8px">${esc(catalogError)}</p>
   </div>`;
  const allCards = paidCards().map((c, i) => ({ ...c, i }));
  const cards = allCards.filter(c => cardGroup(c) === paidSub || !allCards.some(x => cardGroup(x) === paidSub));
  const src = currentSource(), fav = src?.ip_id ? ipStyles[src.ip_id] : null;
  const preferred = (lastTpl?.kind === 'kaipai' && cards.find(c => c.task === lastTpl.task && canon(c.params) === canon(lastTpl.params)))
   || (fav?.kind === 'kaipai' && cards.find(c => c.task === fav.task_name && canon(wrapParams(c.task, cardFlat(c))) === canon(fav.params)))
   || cards[0];
  const shown = paidExpanded ? cards : (preferred ? [preferred] : []);
  const toggleBar = cards.length > 1
   ? `<div class="kp-tpl-bar" style="grid-column:1/-1;display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;margin-bottom:2px">
      <span class="muted" style="font-size:12px">${paidExpanded ? `已展开全部 ${cards.length} 个模版` : `默认仅显示上次/当前模版（共 ${cards.length} 个，点「选模版」才加载全部预览）`}</span>
      <button type="button" class="btn small ${paidExpanded ? '' : 'primary'}" data-toggle-paid-tpls>${paidExpanded ? '收起模版列表 ▲' : `🎨 选模版（展开全部 ${cards.length} 个）`}</button>
     </div>`
   : '';
  $k('#kpPaidList').innerHTML = cards.length ? toggleBar + shown.map(c => `<article class="kp-tpl ${picked.has('p:' + c.i) ? 'picked' : ''}">${pickBox('p:' + c.i)}
    ${c.preview ? `<img src="${esc(c.preview)}" alt="${esc(c.title)} 预览" loading="lazy" referrerpolicy="no-referrer">` : '<div class="kp-tpl-noimg">开拍官方模版</div>'}
    <div class="kp-tpl-body">
     <div style="display:flex;justify-content:space-between;gap:6px;align-items:center"><strong>${esc(c.title)}</strong><span class="kp-tag paid">${!paidExpanded && c.i === preferred?.i ? '上次模版' : '收费'}</span></div>
     <p class="muted">${esc(c.desc)}</p>
     <div class="kp-tpl-actions"><button type="button" class="btn primary small" data-paid-go="${c.i}">用这个生成</button>${favButton(styleFromPaid(c), `data-fav-paid="${c.i}"`)}</div>
    </div>
   </article>`).join('') : (!ready ? '' : catalog ? '<p class="muted">已拉取，但你的开拍账号目录里没有字幕类能力（动态字幕 / 网感模板），请在开拍开发者后台确认开通。</p>' : '<p class="muted">点「拉取开拍模版」加载你账号开通的字幕模版。</p>');
  renderWanggan();
  $k('#kpAdvanced').hidden = !(catalog?.tasks || []).some(isVideoTask);
  renderCatalogForm();
  renderTier();
 }

 function renderCatalogForm() {
  const body = $k('#kpCatalogBody');
  const tasks = (catalog?.tasks || []).filter(isVideoTask);
  if (!tasks.length) { body.innerHTML = ''; return; }
  if (!paidTaskName || !tasks.some(t => (t.task_name || t.name) === paidTaskName)) {
   const sub = tasks.find(isSubtitleTask);
   paidTaskName = (sub || tasks[0]).task_name || (sub || tasks[0]).name;
   paramValues = {};
  }
  const current = tasks.find(t => (t.task_name || t.name) === paidTaskName) || tasks[0];
  const props = getSchemaProps(current);
  const fields = Object.keys(props).map(k => {
   const spec = props[k] || {};
   const val = paramValues[k] !== undefined ? paramValues[k] : (spec.default ?? '');
   const label = esc(spec.title || spec.label || k);
   const opts = spec.enum || spec.options;
   if (Array.isArray(opts) && opts.length) {
    return `<label><strong>${label}</strong><select data-kp-param="${esc(k)}" style="width:100%">${opts.map(o => {
     const ov = typeof o === 'object' ? (o.value ?? o.id ?? o.name) : o;
     const ol = typeof o === 'object' ? (o.label ?? o.name ?? ov) : o;
     return `<option value="${esc(String(ov))}" ${String(val) === String(ov) ? 'selected' : ''}>${esc(String(ol))}</option>`;
    }).join('')}</select></label>`;
   }
   if (spec.type === 'boolean') return `<label style="display:flex;gap:8px;align-items:center"><input type="checkbox" data-kp-param="${esc(k)}" ${val ? 'checked' : ''} style="width:auto"><strong>${label}</strong></label>`;
   const type = (spec.type === 'integer' || spec.type === 'number') ? 'number' : 'text';
   return `<label><strong>${label}</strong><input type="${type}" data-kp-param="${esc(k)}" value="${esc(String(val ?? ''))}" style="width:100%"></label>`;
  }).join('') || '<p class="muted">该任务无额外参数。</p>';
  body.innerHTML = `<label style="display:block;margin-bottom:10px"><strong>开拍任务</strong>
    <select id="kpTaskSelect" style="width:100%">${tasks.map(t => { const tn = t.task_name || t.name || ''; return `<option value="${esc(tn)}" ${tn === paidTaskName ? 'selected' : ''}>${esc(t.name && t.name !== tn ? `${t.name} (${tn})` : tn)}</option>`; }).join('')}</select></label>
   <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px">${fields}</div>
   <textarea id="kpExtraJson" rows="2" placeholder='附加 JSON 参数（可选），如 {"style_id": "..."}' style="width:100%;margin-top:8px;font-family:monospace;font-size:12px"></textarea>`;
 }

 function schedulePoll() {
  clearTimeout(pollTimer);
  if (!jobs.some(j => j.status === 'running' || j.status === 'queued')) return;
  pollTimer = setTimeout(async () => {
   try { jobs = await api('/kaipai/jobs'); renderResults(); } catch {}
   schedulePoll();
  }, 3000);
 }

 async function loadAll(refreshCatalog = false) {
  window.GlobalLoading?.start();
  if (!sources.length && $k('#kpSourcePicker')) {
   $k('#kpSourcePicker').innerHTML = '<p class="muted" style="padding:12px 0">⏳ 正在加载流水线成片…</p>';
  }
  if (!catalog && $k('#kpPaidList') && !$k('#kpPaidList').innerHTML.trim()) {
   $k('#kpPaidList').innerHTML = '<p class="muted">⏳ 正在读取开拍模版…</p>';
  }
  const tasks = [
   api('/kaipai/sources').then(srcs => {
    sources = srcs || [];
    renderSources(pendingKey);
    if (pendingKey) { lastSeenCount = 0; pendingKey = ''; }
    renderIPStyle(); renderResults();
   }),
   api('/kaipai/jobs').then(js => {
    jobs = js || [];
    renderResults();
    schedulePoll();
   }),
   api('/kaipai/ip-styles').then(styles => {
    ipStyles = styles || {};
    renderIPStyle(); renderLocalTemplates(); renderPaid();
   }).catch(() => {}),
   api('/kaipai/local/templates').then(tpls => {
    localTemplates = tpls || [];
    renderLocalTemplates(); renderTier();
   }).catch(() => {}),
   api('/kaipai/status').then(st => {
    status = st;
    renderPaid();
   }),
   api('/kaipai/catalog' + (refreshCatalog ? '?refresh=1' : '')).then(cat => {
    catalog = cat;
    catalogError = '';
    renderPaid(); renderResults();
   }).catch(e => {
    catalog = null;
    if (refreshCatalog) catalogError = e.message;
    renderPaid();
   }),
   loadBgm(),
  ];
  try {
   await Promise.allSettled(tasks);
  } finally {
   window.GlobalLoading?.done();
  }
 }

 // ---------- 自定义背景音乐（按 IP 记忆 + 用过曲目快捷切换） ----------
 const currentIPId = () => Number(currentSource()?.ip_id || 0);
 function ipUsedBgmIds(ipId) {
  if (!ipId) return [];
  const set = new Set(Array.isArray(ipBgm[ipId]?.used) ? ipBgm[ipId].used : []);
  const ipKeys = new Set(sources.filter(s => Number(s.ip_id) === ipId).map(s => s.key));
  for (const j of jobs) { if (ipKeys.has(j.source_key) && j.bgm?.id) set.add(j.bgm.id); }
  return [...set].filter(id => bgmTracks.some(t => t.id === id));
 }
 function syncBgmForIP() {
  const ipId = currentIPId();
  if (ipId && ipBgm[ipId]) {
   const saved = ipBgm[ipId];
   const validId = saved.id && bgmTracks.some(t => t.id === saved.id) ? saved.id : '';
   bgm = { id: validId, volume: Number(saved.volume) || 25 };
   try { localStorage.setItem(BGM_KEY, JSON.stringify(bgm)); } catch {}
  }
  renderBgm();
 }
 async function loadBgm() {
  bgmTracks = await api('/kaipai/bgm').catch(() => []);
  if (bgm.id && !bgmTracks.some(t => t.id === bgm.id)) saveBgm({ id: '' });
  syncBgmForIP();
 }
 function saveBgm(patch) {
  bgm = { ...bgm, ...patch };
  try { localStorage.setItem(BGM_KEY, JSON.stringify(bgm)); } catch {}
  const ipId = currentIPId();
  if (ipId) {
   const prev = ipBgm[ipId] || { used: [] };
   const used = Array.isArray(prev.used) ? prev.used.slice() : [];
   if (bgm.id && !used.includes(bgm.id)) used.unshift(bgm.id);
   ipBgm[ipId] = { id: bgm.id, volume: Number(bgm.volume) || 25, used };
   try { localStorage.setItem(IP_BGM_KEY, JSON.stringify(ipBgm)); } catch {}
  }
 }
 const bgmTrack = () => bgmTracks.find(t => t.id === bgm.id);
 const bgmBody = () => bgmTrack() ? { bgm: { id: bgm.id, volume: Math.max(2, Math.min(100, Number(bgm.volume) || 25)) / 100 } } : {};
 const fmtSec = s => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, '0')}`;
 function renderBgm() {
  const box = $k('#kpBgm'); if (!box) return;
  const t = bgmTrack();
  const src = currentSource(), ipId = Number(src?.ip_id || 0);
  const usedIds = new Set(ipUsedBgmIds(ipId));
  const sortedTracks = [...bgmTracks].sort((a, b) => (usedIds.has(b.id) ? 1 : 0) - (usedIds.has(a.id) ? 1 : 0));
  const chipsHtml = sortedTracks.length ? `<div class="kp-bgm-chips">
   <span class="muted" style="font-size:11px">${src?.ip_name ? `「${esc(src.ip_name)}」` : ''}快捷切换：</span>
   <button type="button" class="kp-chip ${!bgm.id ? 'on' : ''}" data-bgm-chip="">不加音乐</button>
   ${sortedTracks.map(x => `<button type="button" class="kp-chip ${bgm.id === x.id ? 'on' : ''}" data-bgm-chip="${esc(x.id)}" title="${usedIds.has(x.id) ? '本IP用过' : '音乐库已保存'}">${usedIds.has(x.id) ? '⭐ ' : '🎵 '}${esc(x.name)}</button>`).join('')}
  </div>` : '';
  box.innerHTML = `<div class="kp-bgm ${t ? 'on' : ''}">
   <strong>🎵 背景音乐</strong>
   <select data-bgm-pick aria-label="背景音乐"><option value="">不加（用模版原声）</option>${sortedTracks.map(x => `<option value="${esc(x.id)}" ${x.id === bgm.id ? 'selected' : ''}>${usedIds.has(x.id) ? '⭐ ' : ''}${esc(x.name)} · ${fmtSec(x.seconds)}</option>`).join('')}</select>
   ${t ? `<label class="kp-bgm-vol">音量 <input type="range" min="5" max="100" step="5" value="${Number(bgm.volume) || 25}" data-bgm-vol><b>${Number(bgm.volume) || 25}%</b></label>
    <audio controls preload="none" src="/api/v1/kaipai/bgm/${esc(t.id)}/file"></audio>
    <button type="button" class="btn small" data-bgm-del title="从音乐库删除">🗑</button>` : ''}
   <button type="button" class="btn small" data-bgm-upload>＋ 上传音乐</button>
   <input type="file" data-bgm-file accept="audio/*,.mp3,.m4a,.aac,.wav,.flac,.ogg" hidden>
   ${chipsHtml}
   <small class="muted">选好后自动按当前 IP 记住并保留在音乐库；下面任意模版（免费或开拍）生成时都会把这首音乐垫在人声下面，循环到视频结束并自动淡出。</small>
  </div>`;
 }
 async function uploadBgm(f) {
  if (!f) return;
  try {
   if (!f.size || f.size > 50 * 1024 * 1024) throw Error('音乐文件须在50MB以内且不为空');
   const fd = new FormData(); fd.set('file', f);
   toast(`正在上传「${f.name}」…`);
   const res = await fetch('/api/v1/kaipai/bgm', { method: 'POST', body: fd });
   const body = await res.json();
   if (!res.ok || body.code !== 0) throw Error(body.message || '上传失败');
   saveBgm({ id: body.data.id });
   await loadBgm();
   toast(`已上传并选中「${body.data.name}」，接下来生成的视频都会带这首背景音乐`);
  } catch (e) { toast(e.message, true); }
 }
 root.addEventListener('input', e => {
  if (e.target.matches('[data-bgm-vol]')) { saveBgm({ volume: Number(e.target.value) }); e.target.nextElementSibling.textContent = e.target.value + '%'; }
 });

 const pickBox = key => `<label class="kp-pick" title="多选：勾几个模版，一键各生成一条"><input type="checkbox" data-pick="${esc(key)}" ${picked.has(key) ? 'checked' : ''}><span>多选</span></label>`;
 function pickInfo(key) {
  if (key.startsWith('l:')) { const t = localTemplates.find(x => x.id === key.slice(2)); return t && { paid: false, label: t.name, path: '/kaipai/local/jobs', tpl: { kind: 'local', id: t.id }, body: () => ({ template_id: t.id, top_title: $k('#kpLocalTopTitle').value }) }; }
  const c = paidCards()[Number(key.slice(2))]; if (!c) return null;
  return { paid: true, label: c.title, path: '/kaipai/jobs', tpl: { kind: 'kaipai', task: c.task, params: c.params, title: c.title }, body: () => ({ task_name: c.task, params: wrapParams(c.task, cardFlat(c)) }) };
 }
 function renderPickBar() {
  const bar = $k('#kpPickBar');
  for (const k of [...picked.keys()]) if (!pickInfo(k)) picked.delete(k);
  root.querySelectorAll('[data-pick]').forEach(cb => { cb.checked = picked.has(cb.dataset.pick); cb.closest('.kp-tpl')?.classList.toggle('picked', cb.checked); });
  if (!picked.size) { bar.hidden = true; bar.innerHTML = ''; return; }
  const items = [...picked.keys()].map(k => ({ k, ...pickInfo(k) }));
  bar.hidden = false;
  bar.innerHTML = `<div class="kp-pick-list"><strong>已选 ${items.length} 个模版</strong>${items.map(x => `<span class="kp-tag ${x.paid ? 'paid' : 'free'}">${x.paid ? '💎' : '🆓'} ${esc(x.label)} <button type="button" data-unpick="${esc(x.k)}" aria-label="移除">×</button></span>`).join('')}</div>
   <div class="kp-pick-actions"><button type="button" class="btn small" data-pick-clear>清空</button><button type="button" class="btn primary" data-pick-go>✨ 一键生成 ${items.length} 条</button></div>`;
 }
 async function submitPicked() {
  if (busy) return;
  const src = currentSource(); if (!src) { toast('请先按 IP 选择生产流水线的已完成成片', true); return; }
  const items = [...picked.keys()].map(k => pickInfo(k)).filter(Boolean);
  if (!items.length) return;
  const paidN = items.filter(x => x.paid).length;
  if (!confirm(`确认为「${src.title}」用 ${items.length} 个模版各生成一条？${paidN ? `\n其中开拍 ${paidN} 条。` : ''}${bgmTrack() ? `\n背景音乐：${bgmTrack().name}（${bgm.volume}%）` : ''}`)) return;
  busy = true; let ok = 0; const fails = [];
  try {
   for (const x of items) {
    try { await api(x.path, 'POST', { source_key: src.key, ...x.body(), ...bgmBody() }); ok++; if (x.tpl) saveLastTpl(x.tpl); } catch (e) { fails.push(`${x.label}：${e.message}`); }
   }
   picked.clear(); renderPickBar();
   freeExpanded = false; paidExpanded = false;
   jobs = await api('/kaipai/jobs'); renderResults(); renderLocalTemplates(); renderPaid();
   $k('#kpResultsWrap').scrollIntoView({ block: 'nearest', behavior: 'smooth' });
   schedulePoll();
   toast(fails.length ? `已提交 ${ok} 条，${fails.length} 条失败：${fails.join('；')}` : `已提交 ${ok} 条，排队生成中，结果依次接在下方`, !!fails.length);
  } finally { busy = false; }
 }

 async function submit(path, body, msg) {
  if (busy) return;
  const sourceKey = $k('#kpSourceSelect').value;
  if (!sourceKey) { toast('请先按 IP 选择生产流水线的已完成成片', true); return; }
  busy = true;
  try {
   await api(path, 'POST', { source_key: sourceKey, ...body, ...bgmBody() });
   toast(msg);
   jobs = await api('/kaipai/jobs');
   renderResults();
   $k('#kpResultsWrap').scrollIntoView({ block: 'nearest', behavior: 'smooth' });
   schedulePoll();
  } catch (e) {
   toast(e.message, true);
  } finally {
   busy = false;
  }
 }

 root.addEventListener('change', e => {
  if (e.target.id === 'kpSourceSelect') { saveLastSource(e.target.value); lastSeenCount = 0; renderPicker(); renderResults(); renderIPStyle(); syncBgmForIP(); renderLocalTemplates(); renderPaid(); return; }
  if (e.target.matches('[data-bgm-pick]')) { saveBgm({ id: e.target.value }); renderBgm(); return; }
  if (e.target.matches('[data-bgm-file]')) { uploadBgm(e.target.files[0]); e.target.value = ''; return; }
  if (e.target.dataset.pick) { e.target.checked ? picked.set(e.target.dataset.pick, 1) : picked.delete(e.target.dataset.pick); renderPickBar(); return; }
  if (e.target.id === 'kpQuickCut') { quickCut = e.target.checked; try { localStorage.setItem(QC_KEY, quickCut ? '1' : '0'); } catch {} renderPaid(); return; }
  if (e.target.id === 'kpTaskSelect') { paidTaskName = e.target.value; paramValues = {}; renderCatalogForm(); return; }
  const key = e.target.dataset.kpParam;
  if (key) paramValues[key] = e.target.type === 'checkbox' ? e.target.checked : e.target.type === 'number' ? (e.target.value === '' ? '' : Number(e.target.value)) : e.target.value;
 });

 root.addEventListener('input', e => {
  if (e.target.id !== 'kpSrcSearch') return;
  pickQuery = e.target.value; const pos = e.target.selectionStart;
  renderPicker(); const inp = $k('#kpSrcSearch'); inp.focus(); try { inp.setSelectionRange(pos, pos); } catch {}
 });

 root.addEventListener('click', async e => {
  const kp = e.target.closest('[data-kp-play]');
  if (kp) { const v = document.createElement('video'); v.controls = true; v.autoplay = true; v.playsInline = true; v.src = kp.dataset.kpPlay; kp.replaceWith(v); return; }
  const kd = e.target.closest('[data-kp-delete]');
  if (kd) {
   const id = kd.dataset.kpDelete;
   if (!confirm('确定删除这条成片记录吗？')) return;
   try {
    await api(`/kaipai/jobs/${encodeURIComponent(id)}`, 'DELETE');
    jobs = jobs.filter(j => j.id !== id);
    renderResults();
    toast('已删除');
   } catch (err) { toast(err.message, true); }
   return;
  }
  const up = e.target.closest('[data-unpick]');
  if (up) { picked.delete(up.dataset.unpick); renderPickBar(); return; }
  if (e.target.closest('[data-pick-clear]')) { picked.clear(); renderPickBar(); return; }
  if (e.target.closest('[data-pick-go]')) { submitPicked(); return; }
  const bc = e.target.closest('[data-bgm-chip]');
  if (bc) { saveBgm({ id: bc.dataset.bgmChip }); renderBgm(); return; }
  if (e.target.closest('[data-bgm-upload]')) { $k('[data-bgm-file]').click(); return; }
  if (e.target.closest('[data-bgm-del]')) {
   const t = bgmTrack(); if (!t || !confirm(`从音乐库删除「${t.name}」？已生成的视频不受影响。`)) return;
   try { await api(`/kaipai/bgm/${t.id}`, 'DELETE'); saveBgm({ id: '' }); await loadBgm(); toast('已删除'); } catch (err) { toast(err.message, true); }
   return;
  }
  const ps = e.target.closest('[data-paid-sub]');
  if (ps) { paidSub = ps.dataset.paidSub; try { localStorage.setItem(PAID_SUB_KEY, paidSub); } catch {} renderPaid(); return; }
  const sk = e.target.closest('[data-src-key]');
  if (sk) { pickSource(sk.dataset.srcKey); return; }
  const ic = e.target.closest('[data-src-ip]');
  if (ic) { pickIP = ic.dataset.srcIp;pickScrollTo=false; renderSources();lastSeenCount=0;renderResults();renderIPStyle();syncBgmForIP();renderLocalTemplates();renderPaid();const list=$k('.kp-src-list');if(list)list.scrollTop=0;return; }
  const t = e.target.closest('[data-kp-tier]');
  if (t) { tier = t.dataset.kpTier; freeExpanded = false; paidExpanded = false; try { localStorage.setItem(TIER_KEY, tier); } catch {} renderLocalTemplates(); renderPaid(); return; }
  if (e.target.closest('[data-toggle-free-tpls]')) { freeExpanded = !freeExpanded; renderLocalTemplates(); return; }
  if (e.target.closest('[data-toggle-paid-tpls]')) { paidExpanded = !paidExpanded; renderPaid(); return; }
  const lg = e.target.closest('[data-local-go]');
  if (lg) {
   const tpl = localTemplates.find(x => x.id === lg.dataset.localGo);
   saveLastTpl({ kind: 'local', id: lg.dataset.localGo });
   freeExpanded = false; renderLocalTemplates();
   submit('/kaipai/local/jobs', { template_id: lg.dataset.localGo, top_title: $k('#kpLocalTopTitle').value }, `已开始用「${tpl?.name || '免费模板'}」生成，结果会接在下方`);
   return;
  }
  const pg = e.target.closest('[data-paid-go]');
  if (pg) {
   const c = paidCards()[Number(pg.dataset.paidGo)];
   if (!c) return;
   if (!confirm(`确认用开拍「${c.title}」生成？`)) return;
   saveLastTpl({ kind: 'kaipai', task: c.task, params: c.params, title: c.title });
   paidExpanded = false; renderPaid();
   const flat = cardFlat(c);
   submit('/kaipai/jobs', { task_name: c.task, params: wrapParams(c.task, flat) }, `已提交开拍「${c.title}」${flat.enable_quick_cut ? '（含文字快剪）' : ''}，结果会接在下方`);
   return;
  }
  const fl = e.target.closest('[data-fav-local]');
  if (fl) { const tpl = localTemplates.find(x => x.id === fl.dataset.favLocal); if (tpl) saveIPStyle(styleFromLocal(tpl)); return; }
  const fp = e.target.closest('[data-fav-paid]');
  if (fp) { const c = paidCards()[Number(fp.dataset.favPaid)]; if (c) saveIPStyle(styleFromPaid(c)); return; }
  if (e.target.closest('[data-ipstyle-clear]')) {
   const src = currentSource(); if (!src?.ip_id) return;
   try { ipStyles = await api(`/kaipai/ip-styles/${src.ip_id}`, 'DELETE') || {}; toast('已取消常用风格'); } catch (err) { toast(err.message, true); }
   renderIPStyle(); renderLocalTemplates(); renderPaid(); return;
  }
  if (e.target.closest('[data-ipstyle-go]')) {
   const src = currentSource(), st = src && ipStyles[src.ip_id]; if (!st) return;
   if (st.kind === 'local') submit('/kaipai/local/jobs', { template_id: st.template_id, top_title: $k('#kpLocalTopTitle').value }, `已开始用常用风格「${st.label}」生成，结果会接在下方`);
   else { if (!confirm(`确认用开拍「${st.label}」生成？`)) return; submit('/kaipai/jobs', { task_name: st.task_name, params: st.params || {} }, `已提交开拍「${st.label}」，结果会接在下方`); }
   return;
  }
  if (e.target.id === 'kpToggleCredsBtn') { const box = $k('#kpCredsBox'); box.hidden = !box.hidden; return; }
  if (e.target.id === 'kpSaveCredsBtn') {
   if (busy) return; busy = true;
   try {
    status = await api('/kaipai/credentials', 'PUT', { ak: $k('#kpAKInput').value, sk: $k('#kpSKInput').value });
    toast('开拍 AK / SK 已保存到本机');
    renderPaid();
   } catch (err) { toast(err.message, true); } finally { busy = false; }
   return;
  }
  if (e.target.id === 'kpFetchCatalogBtn') {
   if (busy || fetching) return; busy = true; fetching = true; renderPaid();
   try {
    await loadAll(true);
    const n = paidCards().length;
    if (catalog) toast(n ? `已加载 ${n} 个开拍字幕模版` : '已拉取，但账号目录里没有字幕类模版', !n);
    else if (catalogError) toast(catalogError, true);
   } catch (err) { toast(err.message, true); } finally { busy = false; fetching = false; renderPaid(); }
  }
 });

 $k('#kpSubmitBtn').onclick = () => {
  if (!paidTaskName) { toast('请先拉取开拍模版', true); return; }
  const merged = { ...paramValues };
  const extra = $k('#kpExtraJson')?.value?.trim();
  if (extra) { try { Object.assign(merged, JSON.parse(extra)); } catch { toast('附加 JSON 参数格式无效', true); return; } }
  if (!confirm('将按以上参数调用开拍并扣费，确认提交？')) return;
  submit('/kaipai/jobs', { task_name: paidTaskName, params: wrapParams(paidTaskName, merged) }, '已提交开拍加字幕任务，结果会接在下方');
 };

 $k('#kpRefreshSourcesBtn').onclick = async () => {
  try { sources = await api('/kaipai/sources'); renderSources(); renderResults();renderIPStyle();renderLocalTemplates();renderPaid(); toast('视频列表已刷新'); } catch (e) { toast(e.message, true); }
 };

 renderTier();
 window.Kaipai = {
  // Called before switching to this view so it opens with that video already selected.
  preselect: key => { pendingKey = String(key || ''); },
  open: async () => {
   try { await loadAll(false); } catch (e) { toast(e.message, true); }
  }
 };
})();
