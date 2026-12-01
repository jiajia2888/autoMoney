'use strict';
// 批量工作流：第3步多选底片 → 第4步按底片数量配文案（文案池选择或现场裂变）
// → 第5步按「底片×文案」批量生成数字人，完成后自动套字幕模版。
(() => {
 const STATES = { new: '准备视频形象', video_model_submitting: '建模提交中', video_model_waiting: '形象训练/审核中', video_model_ready: '形象就绪', tts_submitting: '配音提交中', tts_waiting: '生成配音中', audio_ready: '配音完成', compose_submitting: '合成提交中', composing: '合成口播中', video_ready: '验收成片中', success: '数字人完成', failed: '失败' };
 const SUB_STATES = { queued: '排队中', running: '加字幕中', success: '字幕完成', error: '字幕失败' };
 const ENGINE = { seedance: 'Seedance 2.0', motion: '原片动作迁移', workbuddy: 'WorkBuddy CLI', direct: '原片直出' };
 const PERSONA_KEY = 'copyVariantPersona', SUB_KEY = 'pbSubtitle', BGM_KEY = 'pbBgm';
 const MAX_DIRECT = 10;
 let bgmTracks = [];
 let copyOrigin = 'all';
 let ctx = null, epoch = 0, clips = [], pool = [], batches = [], voices = [], draft = {}, subtitleOpts = [];
 let talks = [], subJobs = [], talksSig = '';
 let variantJob = null, variantTimer = null, batchTimer = null, busy = false, pendingCreate = null;

 const store = (k, v) => { try { v === undefined ? localStorage.removeItem(k) : localStorage.setItem(k, JSON.stringify(v)); } catch {} };
 const recall = (k, d) => { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : d; } catch { return d; } };
 const key = () => `pb:${ctx.ip}:${ctx.video}`;
 const state = () => { const s = recall(key(), {}); return { clips: s.clips || [], slots: s.slots || {}, fill: !!s.fill, direct: !!s.direct, n: Math.max(1, Math.min(MAX_DIRECT, Number(s.n) || 1)) }; };
 const setState = s => store(key(), s);
 // 原片直合成：不换装，原片本身就是底片，按需要的条数生成虚拟“底片”位，每位配一篇文案。
 const directClips = n => Array.from({ length: n }, (_, i) => ({ id: `direct-${i + 1}`, direct: true, n: i + 1 }));
 const selectedClips = () => { const st = state(); if (st.direct) return directClips(st.n); return st.clips.map(id => clips.find(c => c.id === id)).filter(Boolean); };
 // Use the same cover the step-3 card shows (the generated scene image), not the video's own
 // first frame: Seedance moves away from the image immediately, so the two stills differ.
 let sceneImages = {}, styleNames = {};
 const sceneOf = c => sceneImages[`${c.scene_id}:${c.source_image_index || 0}`] || sceneImages[`${c.scene_id}:first`];
 const poster = c => c.direct ? `/api/v1/videos/${ctx.video}/media/poster` : sceneOf(c)?.asset_id ? `/api/v1/production/assets/${sceneOf(c).asset_id}/file` : `/api/v1/production/ips/${ctx.ip}/scene-videos/${c.id}/poster`;
 const shortStyle = k => String(styleNames[k] || k || '').replace(/（.*$/, '');
 const clipLabel = c => c.direct ? `原片直出 · 第 ${c.n} 条` : `${c.source_image_index ? '图#' + c.source_image_index + ' · ' : ''}${sceneOf(c)?.style ? shortStyle(sceneOf(c).style) + ' · ' : ''}${ENGINE[c.engine] || c.engine} · ${c.seconds}秒`;
 // A still that plays the real clip on click, so what is chosen can be checked in place.
 const clipThumb = (c, alt = '') => `<span class="pb-thumb" data-pb-play="${esc(c.direct ? `/api/v1/videos/${ctx.video}/media/play` : c.url || '')}"><img src="${poster(c)}" alt="${esc(alt)}" loading="lazy"><i>▶</i></span>`;
 const live = token => ctx && token === epoch && ctx.clipsHost?.isConnected;
 const hex = () => crypto.randomUUID().replaceAll('-', '');

 // ---------- data ----------
 async function loadClips() {
  const lib = await api(`/production/ips/${ctx.ip}/scene-videos/import`, 'POST').catch(() => api(`/production/ips/${ctx.ip}/scene-videos`));
  clips = (lib || []).filter(v => Number(v.source_video_id) === Number(ctx.video)).sort((a, b) => new Date(b.created_at) - new Date(a.created_at));
  const [scenes, prefs] = await Promise.all([api(`/production/ips/${ctx.ip}/scenes`).catch(() => []), api('/production/scene/preferences').catch(() => null)]);
  sceneImages = {};
  for (const j of scenes || []) for (const it of j.items || []) {
   if (!it.asset_id) continue;
   const v = { asset_id: it.asset_id, style: j.style };
   sceneImages[`${j.id}:${it.index}`] = v;
   if (!sceneImages[`${j.id}:first`]) sceneImages[`${j.id}:first`] = v;
  }
  styleNames = Object.fromEntries(((prefs?.styles) || []).map(x => [x.key, x.label]));
  const s = state();
  const valid = s.clips.filter(id => clips.some(c => c.id === id));
  if (valid.length !== s.clips.length) setState({ ...s, clips: valid });
 }
 async function loadPool() {
  const out = [];
  for (let page = 1; page < 50; page++) {
   const p = await api(`/production/ips/${ctx.ip}/copies?page=${page}`);
   out.push(...(p.items || []));
   if (!p.items?.length || page * 24 >= p.total) break;
  }
  pool = out;
 }
 async function loadRunOptions() {
  const [w, local, cat, styles] = await Promise.all([
   api(`/production/ips/${ctx.ip}/workspace`).catch(() => null),
   api('/kaipai/local/templates').catch(() => []),
   api('/kaipai/catalog').catch(() => null),
   api('/kaipai/ip-styles').catch(() => ({})),
  ]);
  bgmTracks = await api('/kaipai/bgm').catch(() => []);
  voices = (w?.assets || []).filter(a => a.kind === 'voice' && a.available);
  draft = w?.draft || {};
  subtitleOpts = [];
  const fav = (styles || {})[String(ctx.ip)];
  if (fav) subtitleOpts.push({ value: 'ip', label: `⭐ ${ctx.name || 'IP'}常用：${fav.label}${fav.kind === 'kaipai' ? '（开拍）' : ''}`, sub: { kind: fav.kind, template_id: fav.template_id, task_name: fav.task_name, params: fav.params || {}, label: fav.label } });
  subtitleOpts.push({ value: '', label: '不加字幕（稍后到台词工作台再加）', sub: {} });
  for (const t of local || []) subtitleOpts.push({ value: 'local:' + t.id, label: `🆓 ${t.name}`, sub: { kind: 'local', template_id: t.id, label: t.name } });
  for (const t of (cat?.tasks || []).filter(t => (!t.media_type || t.media_type === 'video') && /字幕|网感/.test(t.name || ''))) {
   const props = t.params_schema?.properties?.parameter?.properties || {};
   const k = Object.keys(props).find(k => Array.isArray(props[k]?.options) && props[k].options.length);
   if (!k) { subtitleOpts.push({ value: 'kp:' + t.task_name, label: `💎 ${t.name}（开拍）`, sub: { kind: 'kaipai', task_name: t.task_name, params: {}, label: t.name } }); continue; }
   for (const o of props[k].options) subtitleOpts.push({ value: `kp:${t.task_name}:${o.value}`, label: `💎 ${t.name} · ${o.label}（开拍）`, sub: { kind: 'kaipai', task_name: t.task_name, params: { parameter: { [k]: o.value } }, label: `${t.name} · ${o.label}` } });
  }
 }
 // Every digital human made from this source video (batch or single), plus its subtitle versions.
 async function loadTalks() {
  const [list, subs] = await Promise.all([api(`/production/ips/${ctx.ip}/jobs`), api('/kaipai/jobs').catch(() => [])]);
  talks = (list || []).filter(j => Number(j.source_video_id) === Number(ctx.video)).sort((a, b) => new Date(b.created_at) - new Date(a.created_at));
  subJobs = subs || [];
 }
 async function loadBatches() { batches = await api(`/production/ips/${ctx.ip}/pipeline-batches?video=${ctx.video}`); }
 async function loadVariant() { variantJob = await api(`/production/ips/${ctx.ip}/copy-variants/${ctx.video}`); }

 // ---------- step 1: choose the route ----------
 function renderMode() {
  const h = ctx.modeHost; if (!h?.isConnected) return;
  if(ctx.route){h.innerHTML='';return;}
  const d = state().direct;
  h.innerHTML = `<div class="pb-mode">
   <strong>这条视频接下来怎么做？</strong>
   <div class="pb-mode-opts">
    <button type="button" class="pb-mode-opt ${d ? '' : 'on'}" data-pb="modeScene"><b>🎨 换装二创</b><small>第2步选帧 → 第3步换装换背景生成底片 → 配文案 → 合成</small></button>
    <button type="button" class="pb-mode-opt ${d ? 'on' : ''}" data-pb="modeDirect" data-workflow-step="4"><b>⚡ 原片直接合成</b><small>不换装，直接拿这条视频给超级编导做数字人：配文案 → 合成（跳过第2、3步）</small></button>
   </div>
  </div>`;
 }

 // ---------- step 3: pick base clips ----------
 function renderClips() {
  const h = ctx.clipsHost; if (!h?.isConnected) return;
  if (state().direct) { h.innerHTML = `<div class="pb-box"><strong>⚡ 本片源走「原片直接合成」</strong><p class="pb-hint">已跳过换装：原视频本身就是底片，直接到第4步配文案、第5步合成。</p><div class="pb-row"><button type="button" class="btn small" data-pb="modeScene">改回换装二创</button><button type="button" class="btn primary small" data-workflow-step="4">去配文案 →</button></div></div>`; return; }
  const sel = new Set(state().clips);
  h.innerHTML = `<div class="pb-box">
   <div class="pb-head"><strong>🎬 本批要用的底片视频（已选 ${sel.size} / ${clips.length}）</strong>
    <span class="pb-actions"><button type="button" class="btn small" data-pb="allClips" ${clips.length ? '' : 'disabled'}>全选</button><button type="button" class="btn small" data-pb="noClips" ${sel.size ? '' : 'disabled'}>清空</button><button type="button" class="btn small" data-pb="reloadClips">↻ 刷新底片</button></span></div>
   <p class="pb-hint">上面生成好的底片视频都在这里。勾选几条，第4步就配几篇文案，第5步批量合成几条数字人。</p>
   ${clips.length ? `<div class="pb-clips">${clips.map(c => `<label class="pb-clip ${sel.has(c.id) ? 'on' : ''}">
     <input type="checkbox" data-pb-clip="${esc(c.id)}" ${sel.has(c.id) ? 'checked' : ''}>
     ${clipThumb(c, '底片预览')}
     <span>${esc(clipLabel(c))}</span><small>${esc(new Date(c.created_at).toLocaleString('zh-CN', { hour12: false }))}</small></label>`).join('')}</div>`
    : '<p class="pb-empty">本原片还没有生成好的底片视频。用上面的换装换背景生成视频后，点「↻ 刷新底片」。</p>'}
   ${sel.size ? `<div class="pb-foot"><button type="button" class="btn primary small" data-workflow-step="4">用这 ${sel.size} 条底片去配文案 →</button></div>` : ''}
  </div>`;
 }

 // ---------- step 4: one copy per selected clip ----------
 function emptySlots() { const s = state(); return selectedClips().filter(c => !s.slots[c.id]?.copy_id); }
 function renderCopies() {
  const h = ctx.copiesHost; if (!h?.isConnected) return;
  const sel = selectedClips(), s = state();
  if (!sel.length) { h.innerHTML = `<div class="pb-box"><strong>📝 按底片配文案</strong><p class="pb-empty">还没有选底片。先到第3步勾选要用的底片视频，这里会按数量配文案。</p><button type="button" class="btn small" data-workflow-step="3">去第3步选底片</button></div>`; return; }
  const empty = emptySlots().length, running = ['extracting', 'generating'].includes(variantJob?.status);
  const persona = recall(PERSONA_KEY, '') || (() => { try { return localStorage.getItem(PERSONA_KEY) || ''; } catch { return ''; } })();
  const vStatus = running ? (variantJob.status === 'extracting' ? '正在提取原片口播…' : `正在裂变 ${variantJob.count || ''} 篇…`) : variantJob?.status === 'error' || variantJob?.status === 'interrupted' ? (variantJob.error || '裂变失败') : '';
  h.innerHTML = `<div class="pb-box">
   <div class="pb-head"><strong>📝 为 ${sel.length} 条${s.direct ? '原片直出' : '底片'}配文案（已配 ${sel.length - empty} / ${sel.length}）</strong>
    ${s.direct ? `<label class="pb-n">⚡ 原片直出，做 <input type="number" data-pb-n min="1" max="${MAX_DIRECT}" value="${s.n}"> 条（同一条原片配不同文案）</label>` : ''}</div>
   <p class="pb-hint">${s.direct ? '每条用同一条原片做数字人形象（只建模一次），从下方直接关联文案库里的文案即可。' : '每条底片一篇文案。可以从文案池里选已有的，也可以按空位数量现场裂变，裂变好的会自动存入文案池并填进空位。'}</p>
   ${s.direct ? '' : `<div class="pb-row">
    <label>口播性格 <select data-pb-persona ${running || busy ? 'disabled' : ''}><option value="" ${persona === '' ? 'selected' : ''}>标准稳重</option><option value="feisty_boss" ${persona === 'feisty_boss' ? 'selected' : ''}>女强人 · 上头带刺</option></select></label>
    <button type="button" class="btn primary small" data-pb="variants" ${running || busy || !empty ? 'disabled' : ''}>${running ? '⏳ 裂变中…' : `✨ 现场裂变 ${empty} 篇填满空位`}</button>
    <button type="button" class="btn small" data-pb="variantsAll" ${running || busy ? 'disabled' : ''}>全部重新裂变 ${sel.length} 篇</button>
    ${vStatus ? `<span class="${running ? 'pb-hint' : 'prod-error'}" role="status">${esc(vStatus)}</span>` : ''}
   </div>`}
   <div class="copy-origin-tabs pb-origin-tabs" role="tablist" aria-label="文案来源"><span>可选文案</span>${COPY_ORIGIN_TABS.map(([k, l]) => `<button type="button" role="tab" data-pb-origin="${k}" class="${copyOrigin === k ? 'active' : ''}" aria-selected="${copyOrigin === k}">${l}（${filterCopiesByOrigin(pool, k).length}）</button>`).join('')}</div>
   <div class="pb-slots">${sel.map((c, i) => { const slot = s.slots[c.id] || {}; return `<div class="pb-slot ${slot.copy_id ? '' : 'missing'}">
     ${clipThumb(c, '底片 ' + (i + 1))}
     <div class="pb-slot-body"><div class="pb-row"><b>第 ${i + 1} 条</b><small>${esc(clipLabel(c))}</small></div>
      <select data-pb-slot="${esc(c.id)}"><option value="">— 未配文案 —</option>${pool.filter(p => Number(slot.copy_id) === p.id || filterCopiesByOrigin([p], copyOrigin).length).map(p => `<option value="${p.id}" ${Number(slot.copy_id) === p.id ? 'selected' : ''}>${isVariantCopy(p) ? '【裂变】' : '【原文案】'}${esc(p.title)}${p.category ? ' · ' + esc(p.category) : ''}</option>`).join('')}</select>
      <p class="pb-copy">${slot.copy_id ? esc(slot.body || '') : '<span class="muted">未配文案</span>'}</p></div></div>`; }).join('')}</div>
   ${empty ? '' : `<div class="pb-foot"><button type="button" class="btn primary small" data-workflow-step="5">文案已配齐，去批量合成 →</button></div>`}
  </div>`;
 }

 async function startVariants(count, resetAll) {
  if (busy) return; busy = true;
  try {
   const persona = ctx.copiesHost.querySelector('[data-pb-persona]')?.value || '';
   try { localStorage.setItem(PERSONA_KEY, persona); } catch {}
   const s = state();
   if (resetAll) s.slots = {};
   setState({ ...s, fill: true });
   variantJob = await api(`/production/ips/${ctx.ip}/copy-variants/${ctx.video}`, 'POST', { persona, count });
   toast(`已开始裂变 ${count} 篇，完成后自动填入空位`);
   pollVariant(epoch);
  } catch (e) { toast(e.message, true); const s = state(); setState({ ...s, fill: false }); }
  finally { busy = false; renderCopies(); }
 }
 function pollVariant(token) {
  clearTimeout(variantTimer);
  variantTimer = setTimeout(async () => {
   if (!live(token)) return;
   try { await loadVariant(); } catch {}
   if (!live(token)) return;
   if (['extracting', 'generating'].includes(variantJob?.status)) { renderCopies(); pollVariant(token); return; }
   await fillFromVariants(token);
  }, 2500);
 }
 // Save each new variant to the pool and put it into the next empty slot, in order.
 async function fillFromVariants(token) {
  const s = state();
  if (!s.fill || variantJob?.status !== 'success') { renderCopies(); return; }
  const empty = emptySlots();
  const variants = variantJob.variants || [];
  try {
   for (let i = 0; i < variants.length && i < empty.length; i++) {
    const j = await api(`/production/ips/${ctx.ip}/copy-variants/${ctx.video}/copies/${i}`, 'POST');
    const v = j.variants[i];
    s.slots[empty[i].id] = { copy_id: v.copy_id, title: v.title, body: v.body };
   }
   s.fill = false; setState(s);
   await loadPool();
   if (live(token)) toast('裂变文案已存入文案池并填入空位');
  } catch (e) { toast(e.message, true); }
  if (live(token)) { renderCopies(); renderRun(); }
 }

 // ---------- step 5: batch digital humans + subtitles ----------
 function renderRun() {
  const h = ctx.runHost; if (!h?.isConnected) return;
  const sel = selectedClips(), s = state();
  const ready = sel.filter(c => s.slots[c.id]?.copy_id);
  const subPick = recall(SUB_KEY, subtitleOpts.some(o => o.value === 'ip') ? 'ip' : 'local:jianjie_huangbai');
  const subValue = subtitleOpts.some(o => o.value === subPick) ? subPick : '';
  const speed = draft.speed || 1;
  h.innerHTML = `<div class="pb-box">
   <div class="pb-head"><strong>🚀 批量合成数字人 → 自动加字幕</strong></div>
   ${s.direct ? '<p class="pb-hint">⚡ 原片直接合成：用这条原视频本身做数字人形象，不换装。</p>' : ''}
   ${sel.length ? `<div class="pb-pairs">${sel.map((c, i) => { const slot = s.slots[c.id]; return `<div class="pb-pair ${slot?.copy_id ? '' : 'missing'}">${clipThumb(c)}<span><b>${i + 1}.</b> ${slot?.copy_id ? esc(slot.title || '文案') : '<em>未配文案，将跳过</em>'}</span></div>`; }).join('')}</div>` : '<p class="pb-empty">还没有选底片。先到第3步勾选底片，第4步配文案。</p>'}
   <div class="pb-row">
    <label>声音 <select data-pb-voice>${voices.length ? voices.map(v => `<option value="${v.id}" ${v.id === draft.voice_id ? 'selected' : ''}>${esc(v.name)}</option>`).join('') : '<option value="">请先同步当前IP的超级编导音色</option>'}</select></label>
    <label>语速 <input type="number" data-pb-speed min="0.5" max="2" step="0.1" value="${speed}" style="width:70px"></label>
    <label>字幕 <select data-pb-sub>${subtitleOpts.map(o => `<option value="${esc(o.value)}" ${o.value === subValue ? 'selected' : ''}>${esc(o.label)}</option>`).join('')}</select></label>
    <label>🎵 背景音乐 <select data-pb-bgm>${bgmOptions()}</select></label>
   </div>
   <div class="pb-row"><button type="button" class="btn primary" data-pb="run" ${ready.length && voices.length && !busy ? '' : 'disabled'}>${busy ? '提交中…' : `批量生成 ${ready.length} 条数字人`}</button>
    <span class="pb-hint">每条：超级编导口播（首次使用该${s.direct ? '原片' : '底片'}会先建模）→ 完成后自动按所选模版加字幕${bgmTracks.length ? '、垫背景音乐' : ''}，成片也会出现在台词工作台。背景音乐在台词工作台上传。</span></div>
   <div data-pb-batches>${renderBatches()}</div>
  </div>
  <div class="pb-box pb-done" data-pb-talks>${renderTalks()}</div>`;
  talksSig = JSON.stringify([talks, subJobs]);
 }
 function bgmOptions() {
  const pick = recall(BGM_KEY, '');
  return `<option value="">不加</option>${bgmTracks.map(t => `<option value="${esc(t.id)}" ${t.id === pick ? 'selected' : ''}>${esc(t.name)}</option>`).join('')}`;
 }
 function bgmChoice() {
  const id = ctx.runHost.querySelector('[data-pb-bgm]')?.value || '', t = bgmTracks.find(x => x.id === id);
  if (!t) return null;
  const vol = Number(recall('kaipaiBgm', {})?.volume) || 25; // same volume as 台词工作台
  return { id: t.id, name: t.name, volume: Math.max(2, Math.min(100, vol)) / 100 };
 }
 // Five stages of a 超级编导 job, same split as the single-generation dialog.
 const STAGE = { new: 0, video_model_submitting: 1, video_model_waiting: 1, video_model_ready: 2, tts_submitting: 2, tts_waiting: 2, audio_ready: 3, compose_submitting: 3, composing: 3, video_ready: 4, success: 5 };
 const STAGE_NAMES = ['准备', '形象训练', '配音', '合成', '验收'];
 const shortTime = t => new Date(t).toLocaleString('zh-CN', { hour12: false, month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' });
 function renderTalks() {
  const done = talks.filter(j => j.state === 'success'), active = talks.filter(j => !['success', 'failed'].includes(j.state));
  const subsFor = j => subJobs.filter(x => x.source_key === `prod:${ctx.ip}/${j.id}`).sort((a, b) => String(a.created_at).localeCompare(String(b.created_at)));
  const subName = x => String(x.id).startsWith('loc-') ? '🆓 ' + String(x.task_name || '免费字幕').replace('本地免费 · ', '') : '💎 开拍字幕';
  const clipOf = j => j.source_engine === 'direct' ? { direct: true } : clips.find(c => c.id === j.source_clip_id);
  const activeCard = j => {
   const step = STAGE[j.state] ?? 0, pct = Math.max(6, Math.round(step / 5 * 100)), c = clipOf(j);
   return `<article class="pb-video is-running">
     <div class="pb-video-media">${c ? `<img src="${poster(c)}" alt="" loading="lazy">` : ''}<div class="pb-video-run"><b>${esc(STATES[j.state] || '处理中')}</b><span>第 ${Math.min(step + 1, 5)} / 5 步 · ${STAGE_NAMES[Math.min(step, 4)]}</span><progress max="100" value="${pct}"></progress></div></div>
     <strong title="${esc(j.title)}">${esc(j.title)}</strong>
     <small class="muted">${esc(ENGINE[j.source_engine] || '数字人')} · ${esc(shortTime(j.created_at))}</small>
     <p class="pb-video-note">合成中，完成后自动出现在这里</p>
    </article>`;
  };
  const doneCard = j => {
   const subs = subsFor(j);
   return `<article class="pb-video">
     <div class="pb-video-media"><video controls playsinline preload="metadata" src="/api/v1/production/ips/${ctx.ip}/jobs/${esc(j.id)}/file"></video></div>
     <strong title="${esc(j.title)}">${esc(j.title)}</strong>
     <small class="muted">${esc(ENGINE[j.source_engine] || '数字人')} · ${esc(shortTime(j.created_at))}</small>
     <div class="pb-subs">${subs.length ? subs.map(x => x.status === 'success' ? `<a class="pb-tag ok" href="/api/v1/kaipai/jobs/${esc(x.id)}/file" target="_blank" rel="noopener">▶ ${esc(subName(x))}</a>` : `<span class="pb-tag ${x.status === 'error' ? 'bad' : ''}">${esc(subName(x))} · ${esc(SUB_STATES[x.status] || x.status)}</span>`).join('') : '<span class="pb-tag muted">未加字幕</span>'}</div>
     <div class="pb-video-actions"><button type="button" class="btn primary small" data-pb-kaipai="prod:${ctx.ip}/${esc(j.id)}">✨ 加字幕</button><a class="btn small" href="/api/v1/production/ips/${ctx.ip}/jobs/${esc(j.id)}/file" download="${esc(j.title)}.mp4" title="下载 MP4">⬇ 下载</a></div>
    </article>`;
  };
  return `<div class="pb-head"><strong>🎞 已合成的数字人视频（${done.length}）</strong>${active.length ? `<span class="pb-tag">正在合成 ${active.length} 条</span>` : ''}</div>
   ${active.length || done.length ? `<div class="pb-videos">${active.map(activeCard).join('')}${done.map(doneCard).join('')}</div>` : '<p class="pb-empty">这条原片还没有合成好的数字人视频。批量或单条生成完成后会显示在这里。</p>'}`;
 }
 function renderBatches() {
  if (!batches.length) return '';
  return `<h4 class="pb-sub">本原片的批次</h4>` + batches.map((b, n) => {
   const done = b.items.filter(i => i.final_url || (i.video_url && !b.subtitle.kind)).length;
   const rows = b.items.map((it, i) => {
    const dh = it.submit_error ? '提交失败' : STATES[it.job_state] || (it.job_id ? '读取中' : '未提交');
    const sub = !b.subtitle.kind ? '' : it.subtitle_error ? '字幕失败' : it.subtitle_job_id ? (SUB_STATES[it.subtitle_status] || '加字幕中') : it.job_state === 'success' ? '等待加字幕' : '待数字人完成';
    const err = it.submit_error || it.job_error || it.subtitle_error;
    const url = it.final_url || it.video_url;
    return `<div class="pb-item"><span class="pb-item-title"><b>${i + 1}.</b> ${esc(it.title || '文案 #' + it.copy_id)}</span>
     <span class="pb-tag ${it.job_state === 'success' ? 'ok' : it.job_state === 'failed' || it.submit_error ? 'bad' : ''}">${esc(dh)}</span>
     ${sub ? `<span class="pb-tag ${it.subtitle_status === 'success' ? 'ok' : it.subtitle_error || it.subtitle_status === 'error' ? 'bad' : ''}">${esc(sub)}</span>` : ''}
     ${url ? `<a class="btn small" href="${url}" target="_blank" rel="noopener">${it.final_url ? '▶ 看带字幕成片' : '▶ 看数字人'}</a>` : ''}
     ${err ? `<small class="prod-error">${esc(err)}</small>` : ''}</div>`;
   }).join('');
   return `<details class="pb-batch" ${n === 0 ? 'open' : ''}><summary>${esc(new Date(b.created_at).toLocaleString('zh-CN', { hour12: false }))} · ${b.items.length} 条 · ${esc(b.subtitle.kind ? '字幕：' + (b.subtitle.label || b.subtitle.template_id || b.subtitle.task_name) : '不加字幕')} · 完成 ${done}/${b.items.length}</summary>${rows}</details>`;
  }).join('');
 }
 const talksActive = () => talks.some(j => !['success', 'failed'].includes(j.state)) || subJobs.some(x => ['queued', 'running'].includes(x.status) && String(x.source_key).startsWith(`prod:${ctx.ip}/`));
 function batchActive() { return talksActive() || batches.some(b => !b.done || b.items.some(i => i.subtitle_job_id && ['queued', 'running'].includes(i.subtitle_status))); }
 function pollBatches(token) {
  clearTimeout(batchTimer);
  if (!batchActive()) return;
  batchTimer = setTimeout(async () => {
   if (!live(token)) return;
   try { await Promise.all([loadBatches(), loadTalks()]); } catch {}
   if (!live(token)) return;
   const tbox = ctx.runHost.querySelector('[data-pb-talks]'), sig = JSON.stringify([talks, subJobs]);
   if (tbox && sig !== talksSig) { talksSig = sig; tbox.innerHTML = renderTalks(); }
   const box = ctx.runHost.querySelector('[data-pb-batches]');
   if (box) { const open = [...box.querySelectorAll('details')].map(d => d.open); box.innerHTML = renderBatches(); box.querySelectorAll('details').forEach((d, i) => { if (open[i] !== undefined) d.open = open[i]; }); }
   pollBatches(token);
  }, 8000);
 }
 async function runBatch() {
  if (busy) return;
  const s = state(), h = ctx.runHost;
  const items = selectedClips().filter(c => s.slots[c.id]?.copy_id).map(c => ({ clip_id: c.direct ? '' : c.id, copy_id: Number(s.slots[c.id].copy_id), title: s.slots[c.id].title || '', text: s.slots[c.id].body || '' }));
  const voice = Number(h.querySelector('[data-pb-voice]').value), speed = Number(h.querySelector('[data-pb-speed]').value);
  const opt = subtitleOpts.find(o => o.value === h.querySelector('[data-pb-sub]').value) || subtitleOpts[0];
  if (!items.length || !voice || !(speed >= 0.5 && speed <= 2)) { toast('请配齐文案、选择声音，语速0.5至2倍', true); return; }
  const paid = opt.sub.kind === 'kaipai', bgm = bgmChoice();
  if (bgm && !opt.sub.kind) { toast('加背景音乐需同时选一个字幕模版（音乐在加字幕时混入）', true); return; }
  if (!confirm(`将批量生成 ${items.length} 条超级编导数字人口播（${s.direct ? '原片直接合成，原片首次使用会先建模' : '首次使用的底片会先建模'}，按超级编导规则计费）。\n字幕：${opt.label}${bgm ? `\n背景音乐：${bgm.name}（${Math.round(bgm.volume * 100)}%）` : ''}${paid ? `\n每条成片会再调用开拍加字幕，共扣开拍额度 ${items.length} 次。` : ''}\n确认生成？`)) return;
  const sig = JSON.stringify([ctx.ip, ctx.video, items, voice, speed, opt.value, s.direct, bgm]);
  if (!pendingCreate || pendingCreate.sig !== sig) pendingCreate = { sig, id: hex() };
  busy = true; renderRun();
  try {
   const b = await api(`/production/ips/${ctx.ip}/pipeline-batches`, 'POST', { id: pendingCreate.id, video_id: Number(ctx.video), voice_id: voice, speed, direct: s.direct, subtitle: bgm ? { ...opt.sub, bgm } : opt.sub, items });
   pendingCreate = null;
   const failed = b.items.filter(i => i.submit_error).length;
   toast(failed ? `已提交 ${b.items.length - failed} 条，${failed} 条提交失败（见下方原因）` : `已提交 ${b.items.length} 条数字人，完成后自动加字幕`, !!failed);
   await Promise.all([loadBatches(), loadTalks()]);
  } catch (e) { toast(e.message + '（可直接再点一次，不会重复提交）', true); }
  finally { busy = false; renderRun(); pollBatches(epoch); }
 }

 // ---------- events ----------
 function onClick(e) {
  const pl = e.target.closest('[data-pb-play]');
  if (pl && pl.dataset.pbPlay) {
   e.preventDefault();
   const v = pl.querySelector('video');
   if (v) { v.paused ? v.play().catch(() => {}) : v.pause(); return; }
   pl.insertAdjacentHTML('beforeend', `<video src="${esc(pl.dataset.pbPlay)}" playsinline autoplay></video>`);
   pl.classList.add('playing');
   pl.querySelector('video').onended = () => { pl.classList.remove('playing'); pl.querySelector('video')?.remove(); };
   return;
  }
  const o = e.target.closest('[data-pb-origin]');
  if (o) { copyOrigin = o.dataset.pbOrigin; renderCopies(); return; }
  const k = e.target.closest('[data-pb-kaipai]');
  if (k) { window.Kaipai?.preselect?.(k.dataset.pbKaipai); document.querySelector('[data-view="kaipai"]')?.click(); return; }
  const b = e.target.closest('[data-pb]'); if (!b || b.disabled || !ctx) return;
  const s = state(), act = b.dataset.pb;
  if (act === 'modeDirect') { setState({ ...s, direct: true }); renderAll(); window.dispatchEvent(new Event('pb:mode')); return; }
  if (act === 'modeScene') { setState({ ...s, direct: false }); renderAll(); window.dispatchEvent(new Event('pb:mode')); return; }
  if (act === 'allClips') { setState({ ...s, clips: clips.map(c => c.id) }); renderAll(); }
  else if (act === 'noClips') { setState({ ...s, clips: [] }); renderAll(); }
  else if (act === 'reloadClips') { const t = epoch; loadClips().then(() => { if (live(t)) { renderAll(); toast('底片列表已刷新'); } }).catch(err => toast(err.message, true)); }
  else if (act === 'variants') startVariants(emptySlots().length, false);
  else if (act === 'variantsAll') { if (confirm(`将清空已配文案，按 ${selectedClips().length} 条底片重新裂变？已存入文案池的文案不会删除。`)) startVariants(selectedClips().length, true); }
  else if (act === 'pickPool') {
   const sel = selectedClips();
   const availableCopies = filterCopiesByOrigin(pool, copyOrigin);
   if (!availableCopies.length) { toast('当前文案池暂无可用文案，可先在文案库导入或切换「全部」', true); return; }
   const dlg = document.createElement('dialog');
   dlg.style.cssText = 'max-width:640px;width:92vw;border:1px solid #e2e8f0;border-radius:14px;padding:16px;box-shadow:0 20px 50px rgba(15,23,42,.2)';
   dlg.innerHTML = `<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px"><strong>从文案池选择（需配 ${sel.length} 条）</strong><button type="button" class="btn small" data-dlg-close>关闭</button></div>
    <input type="search" data-dlg-q placeholder="搜索标题或正文…" style="width:100%;box-sizing:border-box;padding:8px 10px;border:1px solid #cbd5e1;border-radius:8px;margin-bottom:10px">
    <div data-dlg-list style="max-height:52vh;overflow:auto;display:grid;gap:8px"></div>
    <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:12px"><button type="button" class="btn primary small" data-dlg-ok>确认填入</button></div>`;
   document.body.appendChild(dlg);
   const pickedIds = new Set();
   const renderDlg = () => {
    const kw = dlg.querySelector('[data-dlg-q]').value.trim().toLowerCase();
    const list = kw ? availableCopies.filter(c => `${c.title || ''}\n${c.body || ''}`.toLowerCase().includes(kw)) : availableCopies;
    dlg.querySelector('[data-dlg-list]').innerHTML = list.map(c => `<label style="display:flex;gap:8px;align-items:flex-start;padding:8px 10px;border:1px solid ${pickedIds.has(c.id)?'#8b5cf6':'#e2e8f0'};border-radius:8px;cursor:pointer;background:${pickedIds.has(c.id)?'#faf5ff':'#fff'}"><input type="checkbox" value="${c.id}" ${pickedIds.has(c.id)?'checked':''} style="margin-top:3px"><div style="min-width:0"><strong style="font-size:13px;display:block">${esc(c.title || '未命名文案')}</strong><small style="color:#64748b;display:block;white-space:pre-line;max-height:3.2em;overflow:hidden">${esc((c.body || '').trim())}</small></div></label>`).join('') || '<p class="muted">没有匹配的文案</p>';
   };
   dlg.addEventListener('change', e => { if (e.target.type === 'checkbox') { const id = Number(e.target.value); e.target.checked ? pickedIds.add(id) : pickedIds.delete(id); renderDlg(); } });
   dlg.querySelector('[data-dlg-q]').oninput = renderDlg;
   dlg.querySelector('[data-dlg-close]').onclick = () => { dlg.close(); dlg.remove(); };
   dlg.querySelector('[data-dlg-ok]').onclick = () => {
    const chosen = [...pickedIds].map(id => availableCopies.find(c => c.id === id)).filter(Boolean);
    if (!chosen.length) { toast('请至少勾选一篇文案', true); return; }
    const s = state();
    sel.forEach((clip, idx) => { const c = chosen[idx % chosen.length]; s.slots[clip.id] = { copy_id: c.id, title: c.title, body: c.body }; });
    setState(s); renderCopies(); dlg.close(); dlg.remove(); toast(`已填入 ${Math.min(sel.length, chosen.length)} 条文案`);
   };
   renderDlg(); dlg.showModal();
  }
  else if (act === 'run') runBatch();
 }
 function onChange(e) {
  if (!ctx) return;
  const t = e.target, s = state();
  if (t.dataset.pbClip) {
   const ids = new Set(s.clips); t.checked ? ids.add(t.dataset.pbClip) : ids.delete(t.dataset.pbClip);
   setState({ ...s, clips: clips.map(c => c.id).filter(id => ids.has(id)) }); renderAll();
  } else if (t.dataset.pbSlot) {
   const p = pool.find(x => x.id === Number(t.value));
   if (p) s.slots[t.dataset.pbSlot] = { copy_id: p.id, title: p.title, body: p.body }; else delete s.slots[t.dataset.pbSlot];
   setState(s); renderCopies(); renderRun();
  } else if (t.matches('[data-pb-n]')) {
   const n = Math.max(1, Math.min(MAX_DIRECT, Math.round(Number(t.value)) || 1));
   setState({ ...s, n }); renderCopies(); renderRun();
  } else if (t.matches('[data-pb-sub]')) store(SUB_KEY, t.value);
  else if (t.matches('[data-pb-bgm]')) store(BGM_KEY, t.value || undefined);
 }
 function renderAll() { renderMode(); renderClips(); renderCopies(); renderRun(); }

 window.PipelineBatch = {
  async mount(c) {
   clearTimeout(variantTimer); clearTimeout(batchTimer);
   const token = ++epoch; ctx = c;
   if (!c.ip || !c.video) return;
   if(c.route)setState({...state(),direct:c.route==='direct'});
   if (c.modeHost) { c.modeHost.onclick = onClick; c.modeHost.onchange = onChange; }
   for (const h of [c.clipsHost, c.copiesHost, c.runHost]) if (h) { h.onclick = onClick; h.onchange = onChange; h.innerHTML = '<p class="pb-hint">正在读取底片、文案与批次…</p>'; }
   try {
    await Promise.all([c.route==='direct'?Promise.resolve(clips=[]):loadClips(), loadPool(), loadRunOptions(), loadBatches(), loadTalks().catch(() => { talks = []; }), loadVariant().catch(() => { variantJob = null; })]);
   } catch (e) { if (live(token)) c.clipsHost.innerHTML = `<p class="prod-error">${esc(e.message)}</p>`; return; }
   if (!live(token)) return;
   renderAll();
   if (['extracting', 'generating'].includes(variantJob?.status)) pollVariant(token);
   else if (state().fill) fillFromVariants(token);
   pollBatches(token);
  },
  // production.js asks this to label/skip steps 2–3 for the direct route.
  isDirect(ip, video) { try { return !!JSON.parse(localStorage.getItem(`pb:${ip}:${video}`) || '{}').direct; } catch { return false; } },
 };
})();
