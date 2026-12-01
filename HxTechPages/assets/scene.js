'use strict';
(() => {
 const ENGINES={workbuddy:{name:'WorkBuddy CLI',sub:'看图理解人物 · 自动去水印'},platform:{name:'GPT Image 2.6（XMLink）',sub:'Sunburst 生图 · 后续可用 Seedance 2.0 生视频'}};
 const dialog=document.createElement('section');dialog.id='sceneDialog';dialog.hidden=true;dialog.open=false;dialog.close=()=>{dialog.hidden=true;dialog.open=false;dialog.dispatchEvent(new Event('close'));};
 dialog.innerHTML=`<header class="scene-dialog-header"><div><span class="scene-dialog-eyebrow">AI SCENE STUDIO</span><h2>图片 → 单段视频</h2><p>选一张满意的图片，生成一段视频，再从文案池选文案交给超级编导。</p></div><div style="display:flex;gap:8px;align-items:center"><button class="btn small" id="sceneRefresh" type="button">🔄 刷新结果</button><button class="scene-dialog-close" id="sceneClose" type="button" aria-label="收起场景配置与记录"><span aria-hidden="true">×</span>收起</button></div></header>
 <div class="scene-dialog-body">
  <p id="sceneScope" class="scene-scope"></p><p class="prod-error" id="sceneError" hidden role="alert"></p>
  <div id="sceneJobs" class="prod-list scene-jobs"></div>
  <details style="margin-top:10px">
   <summary style="cursor:pointer;font-size:12px;color:#475569;padding:6px 10px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px">📂 展开当前 IP 历史场景视频库</summary>
   <section id="sceneVideoLibrary" style="margin-top:10px"></section>
  </details>
  <details id="sceneAdvancedConfig" style="margin-top:10px">
   <summary style="cursor:pointer;font-weight:700;color:#4c1d95;padding:10px 14px;background:#faf5ff;border:1px solid #ddd6fe;border-radius:10px">⚙️ 展开平台 API Key 与模型高级设置</summary>
   <section class="scene-config-card" aria-label="场景生成设置" style="margin-top:10px">
    <div class="scene-config-section"><div class="scene-config-title"><span class="scene-step">1</span><div><strong>选择生成引擎</strong><small>可同时选择 WorkBuddy 和 GPT Image 2，分别生成结果</small></div></div><div class="scene-engine-grid">${Object.entries(ENGINES).map(([k,e])=>`<label class="scene-chip scene-engine-chip"><input type="checkbox" name="sceneEngine" value="${k}"><span><strong>${e.name}</strong><small>${e.sub}</small></span></label>`).join('')}</div><span id="sceneEngineStatus" class="scene-inline-status"></span></div>
    <div id="scenePlatformWrap" class="scene-platform-wrap" hidden>
     <details id="sceneSettings"><summary>自有模型接口设置</summary><p>使用平台外部 Key（需要 image:generate、media、video:generate 权限）。密钥只保存在本机服务，不回显。</p><div class="scene-key-row"><input id="sceneKey" type="password" autocomplete="new-password" placeholder="平台外部 API Key"><button class="btn small" id="sceneSaveKey">保存 Key</button><button class="btn small" id="sceneCheck">检查连接与模型</button></div><p id="sceneConnection"></p></details>
     <div class="scene-model-grid"><label>图片模型<select id="sceneImageModel"></select></label><label>视频模型<select id="sceneVideoModel"></select></label></div>
    </div>
    <div class="scene-config-section"><div class="scene-config-title"><span class="scene-step">2</span><div><strong>设置画面变化</strong><small>选择至少一项，AI 会尽量保持人物身份与脸部一致</small></div></div><div class="scene-change-grid"><div class="scene-change-options"><span class="scene-field-label">改动内容</span><label class="scene-chip"><input type="checkbox" id="sceneOutfit">换衣服</label><label class="scene-chip"><input type="checkbox" id="sceneBackground">换背景</label></div><div class="scene-style-field"><span class="scene-field-label">整体风格（可多选）</span><div id="sceneStyle" class="scene-multi-options"></div></div><button class="btn scene-default-btn" id="sceneSaveDefault" type="button">设为默认</button></div><div class="scene-style-note"><p id="sceneStyleHint"></p><span id="scenePrefsStatus"></span></div></div>
    <div class="scene-config-section"><div class="scene-config-title"><span class="scene-step">3</span><div><strong>补充你的要求</strong><small>不填写也可以，AI 会结合主讲人气质和所选穿搭风格自动搭配（背景默认匹配演讲/讲堂会场，非居家）</small></div></div><label class="scene-prompt-field"><textarea id="scenePrompt" rows="3" maxlength="1000" placeholder="例如：深蓝色单西配白T恤、新中式立领衬衫、简洁现代讲堂背景……"></textarea></label></div>
    <div class="scene-explain" id="sceneHint"></div>
    <div class="scene-primary-actions"><button class="btn primary" id="sceneStart" disabled>一键生成场景图</button></div>
   </section>
  </details>
 </div>`;
 document.body.append(dialog);
 const q=s=>dialog.querySelector(s);const call=(p,m='GET',b)=>api('/production'+p,m,b);
 let scope=null,timer=null,ready=false,operation=false,styles=[],prefs=null,platformModels={images:[],videos:[]},outfitRef=null;
 const outfitFileInput=document.createElement('input');outfitFileInput.type='file';outfitFileInput.accept='image/png,image/jpeg,image/webp';outfitFileInput.hidden=true;document.body.append(outfitFileInput);
 const modeLabels={both:'换衣服+换背景',outfit:'只换衣服',background:'只换背景'};
 const partsToMode=(o,b)=>o&&b?'both':o?'outfit':b?'background':'';
 const modeParts=m=>({outfit:m!=='background',background:m!=='outfit'});
 const styleLabel=k=>(styles.find(x=>x.key===k)||{}).label||k||'自动匹配人物风格';
 const selectedEngines=p=>p.engines||[p.engine||'workbuddy'];
 const selectedStyles=p=>p.styles||[p.style||'auto'];
 const styleOptions=(selected,bar=false)=>styles.map(x=>`<label class="scene-chip"><input type="checkbox" ${bar?'data-bar-style':'data-scene-style'} value="${esc(x.key)}" ${selected.includes(x.key)?'checked':''}>${esc(x.label)}</label>`).join('');
 const checked=(el,selector)=>Array.from(el.querySelectorAll(selector+':checked'),x=>x.value);
 const pendingBatches=new Map();
 try{for(const [key,value] of JSON.parse(sessionStorage.getItem('automoney.scene.pending.v1')||'[]'))if(Array.isArray(value))pendingBatches.set(key,value);}catch{}
 function savePending(){try{sessionStorage.setItem('automoney.scene.pending.v1',JSON.stringify([...pendingBatches]));}catch{}}
 let checkRequest=0,visibleBatchIds=new Set();

 // Shared defaults: the panel bar and the dialog read/write the same saved preferences.
 async function ensurePrefs(){if(prefs)return prefs;const r=await call('/scene/preferences');styles=r.styles||[];prefs={engine:'workbuddy',mode:'both',style:'auto',prompt:'',...(r.preferences||{})};return prefs;}
 let saveTimer=null;
 function persist(delay=0){clearTimeout(saveTimer);const snapshot={...prefs};return new Promise(res=>{saveTimer=setTimeout(()=>call('/scene/preferences','PUT',snapshot).then(()=>res(true)).catch(()=>res(false)),delay);});}

 function applyPrefsToDialog(){const p=prefs;dialog.querySelectorAll('[name=sceneEngine]').forEach(r=>{r.checked=selectedEngines(p).includes(r.value);});const parts=modeParts(p.mode);q('#sceneOutfit').checked=parts.outfit;q('#sceneBackground').checked=parts.background;q('#sceneStyle').innerHTML=styleOptions(selectedStyles(p));q('#scenePrompt').value=p.prompt||'';styleHint();}
 function readDialog(){const engines=checked(dialog,'[name=sceneEngine]'),selected=checked(dialog,'[data-scene-style]');return {engines,styles:selected,engine:engines[0]||'',style:selected[0]||'',mode:partsToMode(q('#sceneOutfit').checked,q('#sceneBackground').checked),prompt:q('#scenePrompt').value.trim()};}
 function styleHint(){const p=readDialog();q('#sceneStyleHint').textContent=!p.mode?'请至少勾选「换衣服」或「换背景」':!p.engines.length||!p.styles.length?'请至少选择一个引擎和一种风格':p.styles.map(key=>{const st=styles.find(x=>x.key===key);return st?`${st.label}：${p.mode!=='background'?st.outfit:'保持原服装'}；${p.mode!=='outfit'?st.background:'保持原背景'}`:'';}).join('\n');}
 function syncFromDialog(){Object.assign(prefs,readDialog());styleHint();renderBar();}

 const error=e=>{q('#sceneError').hidden=!e;q('#sceneError').textContent=e?.message||e||'';};
 function buttons(){const pr=readDialog();q('#sceneStart').disabled=!ready||operation||!pr.mode||!pr.engines.length||!pr.styles.length;dialog.querySelectorAll('[name=sceneEngine],[data-scene-style],#sceneOutfit,#sceneBackground,#scenePrompt,#sceneImageModel,#sceneVideoModel').forEach(el=>el.disabled=operation);q('#sceneSaveKey').disabled=operation;q('#sceneCheck').disabled=operation;if(bar?.el)bar.el.querySelectorAll('input,button').forEach(el=>el.disabled=operation);}
 async function run(fn){if(operation)return;operation=true;buttons();error('');try{await fn();}catch(e){error(e);}finally{operation=false;buttons();renderBar();}}
 const labels={queued:'等待生成',submitting:'正在生成并去水印',success:'图片已入池',partial:'部分完成',error:'失败，需核查',unknown:'提交结果待核查',interrupted:'已中断',not_submitted:'尚未提交',running:'正在生成',pending:'排队中',succeeded:'视频已完成',failed:'视频失败',done:'视频已完成'};
 function startLabel(){const p=readDialog(),n=scope?.indices.length||0,total=n*p.engines.length*p.styles.length;let text=`生成 ${total} 张图（${n} 底图 × ${p.styles.length} 风格 × ${p.engines.length} 引擎）`;if(p.engines.includes('platform')){const m=platformModels.images.find(x=>x.id===q('#sceneImageModel').value);if(m?.points_img2img)text+=` · ${esc(m.display_name||m.id)} 预估 ${m.points_img2img*n*p.styles.length} 点`;}q('#sceneStart').textContent=text;}
 async function check(){
  ready=false;buttons();
  const selected=readDialog().engines,isPlatform=selected.includes('platform'),request=++checkRequest;const stillCurrent=()=>request===checkRequest&&JSON.stringify(selected)===JSON.stringify(readDialog().engines);
  q('#scenePlatformWrap').hidden=!isPlatform;
  const con=await call('/scene/connection');if(!stillCurrent())return;
  if(!isPlatform){
   ready=selected.includes('workbuddy')&&!!con.workbuddy_available;
   q('#sceneEngineStatus').textContent=ready?'WorkBuddy CLI 已安装；登录状态将在调用时核验':'未检测到本机 WorkBuddy CLI，请检查安装或改用 XMLink';
   q('#sceneHint').textContent='每张勾选的优图作为人物参考：先由视觉模型看图理解人物，再一次调用 ImageGen 按所选范围换衣服/换背景，自动去除「AI生成 WorkBuddy」水印后存入当前 IP 图片池（每张约 8～13 积分）。核对脸部一致性后可继续生成无水印 5 秒 9:16 短视频。';
   startLabel();buttons();return;
  }
  q('#sceneEngineStatus').textContent=selected.includes('workbuddy')?(con.workbuddy_available?'WorkBuddy CLI 已安装；登录状态将在调用时核验':'WorkBuddy CLI 未安装，请检查安装或取消勾选'):'';
  q('#sceneHint').textContent='每张勾选的优图作为人物参考，经所选 XMLink 图片模型按所选范围生成新图并存入当前 IP 图片池；核对脸部一致性后可用 Seedance 2.0 生成固定机位、自然说话动作的 10 秒 9:16 720p 底片，最终配音交给超级编导。按平台实际用量计费。';
  q('#sceneConnection').textContent=con.configured?'Key 已保存，正在检查参考图能力…':'请先填写平台外部 Key';
  if(!con.configured){q('#sceneSettings').open=true;startLabel();return;}
  const [im,vm]=await Promise.all([call('/scene/models?kind=image'),call('/scene/models?kind=video')]);
  if(!stillCurrent())return;
  const images=(im.models||[]).filter(m=>m.enabled&&m.provider==='xmlink'&&(m.id.includes('seedream')||m.id==='xmlink/gpt-image-2'||m.id==='xmlink/gpt-image-2.6-sunburst')&&m.supports_ref_image);
  const videos=(vm.models||[]).filter(m=>m.enabled&&m.provider==='xmlink'&&m.id.includes('seedance-2'));
  platformModels={images,videos};
  for(const [sel,models]of [['#sceneImageModel',images],['#sceneVideoModel',videos]])q(sel).innerHTML=models.map(m=>`<option value="${esc(m.id)}">${esc(m.display_name||m.id)}</option>`).join('');
  if(images.some(m=>m.id==='xmlink/gpt-image-2'))q('#sceneImageModel').value='xmlink/gpt-image-2';
  if(images.some(m=>m.id==='xmlink/gpt-image-2.6-sunburst'))q('#sceneImageModel').value='xmlink/gpt-image-2.6-sunburst';
  if(videos.some(m=>m.id==='xmlink/doubao-seedance-2-0-260128'))q('#sceneVideoModel').value='xmlink/doubao-seedance-2-0-260128';
  q('#sceneImageModel').onchange=()=>run(checkSelectedModel);startLabel();
  await checkSelectedModel();
  async function checkSelectedModel(){
  ready=false;buttons();startLabel();
  const model=q('#sceneImageModel').value;
  const caps=await call('/scene/capabilities?model='+encodeURIComponent(model));if(!stillCurrent()||q('#sceneImageModel').value!==model)return;if(caps.ref_media_ids!==true)throw Error('平台尚未开放人物参考图，不会提交收费生图');
  ready=images.length>0&&videos.length>0&&(!selected.includes('workbuddy')||!!con.workbuddy_available);q('#sceneConnection').textContent=ready?'参考图接口及模型目录可读取；实际生成权限仍需平台核验。':'缺少已启用且支持参考图的 XMLink 图片模型 / Seedance 2.0 模型';buttons();
  }
 }
 async function startJob(){
  if(!ready||!scope)return;const captured=scope,pr=readDialog();if(!pr.mode)throw Error('请至少勾选「换衣服」或「换背景」');
  const base={video_id:captured.video,indices:[...captured.indices],mode:pr.mode,prompt:pr.prompt,outfit_ref:outfitRef?.ref_id||''};
  const inputs=SceneBatch.inputs(base,pr.engines,pr.styles,{image_model:q('#sceneImageModel').value,video_model:q('#sceneVideoModel').value});
  const signature=JSON.stringify([captured.ip,inputs]);let entries=pendingBatches.get(signature);
  const remaining=entries?entries.filter(e=>!e.accepted).length:inputs.length;
  if(inputs.length>1&&!confirm(`本次${entries?'重试未确认的':'提交'} ${remaining} 个组合，共 ${remaining*base.indices.length} 张图。风格：${pr.styles.map(styleLabel).join('、')}；引擎：${pr.engines.map(e=>ENGINES[e].name).join('、')}。各引擎按实际用量计费，确认生成？`)){if(bar){bar.status='已取消，未提交、未扣费';renderBar();}return;}
  if(!entries){entries=SceneBatch.plan(inputs,()=>crypto.randomUUID().replaceAll('-',''));pendingBatches.set(signature,entries);savePending();}
  visibleBatchIds=new Set(entries.map(e=>e.input.id));
  const report=await SceneBatch.submit(entries,input=>call(`/ips/${captured.ip}/scenes`,'POST',input),savePending);
  if(!report.failed.length){pendingBatches.delete(signature);savePending();}
  if(scope!==captured)return;
  Object.assign(prefs,pr);persist();
  const message=`已受理 ${report.accepted}/${entries.length} 个组合，${report.accepted*base.indices.length} 张图片正在生成`;
  if(bar?.ip===captured.ip&&bar?.video===captured.video){bar.status=message+(report.failed.length?'；再次点击将只重试未确认项':'；结果按风格和引擎分别展示');renderBar();}
  await load();
  if(report.failed.length)throw Error(message+'。未确认：'+report.failed.map(e=>`${ENGINES[e.input.engine].name} · ${styleLabel(e.input.style)}：${e.error}`).join('；')+'。按相同选择再次点击生成，只重试未确认项。');
 }
 const friendlyVideoError=m=>/real person|PrivacyInformation/i.test(m)?'该历史任务在未开启人像加白时被 Seedance 2.0 拒绝（PrivacyInformation）。现在已接入火山 Ark 自动人像加白，请点击上方「Seedance 2.0 · 🛡️ 先人像加白再重新生成」即可自动加白并生成视频！':/首尾帧和参考素材链接/.test(m)?'XMLink 平台需要可公网访问的首帧图链接，本次未提交、未扣费。':m;
 // One video per job: all successful images (pick order) chained A→B→C into one continuous clip.
 function comboHtml(j){
  const ok=j.items.filter(it=>it.status==='success'&&it.asset_id);if(!ok.length)return '';
  const c=j.combo,secs=ok.length>1?5*(ok.length-1):5,running=c?.status==='running';
  const sc=j.seedance_combo,mo=j.motion,busy=j.status==='running'||running||sc?.status==='running'||mo?.status==='running';
  const head=`<div class="scene-combo"><strong>🎬 ${ok.length} 张场景图合成视频</strong><p class="muted">按第 ${ok.map(it=>it.index).join(' → ')} 张顺序生成，用于超级编导「视频生数字人」训练素材。</p><p class="muted">WorkBuddy CLI：首尾帧衔接，预计 ${secs} 秒，约 ${Math.max(1,ok.length-1)*50}～${Math.max(1,ok.length-1)*100} 积分。Seedance 2.0：自动先做火山 Ark 人像加白（<code>asset://</code>），严格按数字人拍摄须知（固定机位、清晰人声、克制有节奏手势）生成带声音训练片，预计 ${ok.length===1?10:ok.length*5} 秒。</p>`;
  const result=(c,name,engine)=>{
   if(!c)return '';
   const assets=(c.asset_uris||[]).filter(Boolean);
   const assetBadge=assets.length?` <span style="font-size:12px;color:#047857;background:#ecfdf5;border:1px solid #a7f3d0;padding:1px 6px;border-radius:4px">🛡️ 已加白 ${esc(assets.map(u=>u.replace('asset://','')).join(', '))}</span>`:'';
   let body=`<p><strong>${name}</strong> · ${esc(labels[c.status]||c.status)}${assetBadge}</p>`;
   if(c.stage&&c.status==='running')body+=`<p class="muted">🛡️ ${esc(c.stage)}</p>`;
   if(c.status==='running')body+='<p>⏳ 正在生成，可关闭弹窗稍后回来查看…</p>';
   if(c.status==='succeeded')body+=`<video controls playsinline preload="metadata" src="${esc(c.url)}" style="max-width:360px;width:100%"></video><p><a class="btn small" href="${esc(c.url)}?download=1">下载 ${name} MP4</a> <button class="btn primary" data-scene-talk="${j.id}" data-talk-engine="${engine}">关联文案 · 用超级编导生成口播</button></p>`;
   if(c.status==='failed')body+=`<p class="prod-error">${esc(friendlyVideoError(c.error||''))}</p>`;
   if(c.notes?.length)body+=c.notes.map(n=>`<p class="muted">${esc(n)}</p>`).join('');
   return body;
  };
  const seedanceLabel=sc?.status==='failed'?(/PrivacyInformation|创建任务失败/.test(sc.error||'')?'🛡️ 先人像加白再重新生成':'恢复原任务'):sc?'🛡️ 重新加白并生成视频':'🛡️ 人像加白 + 生成视频';
  const btn=`<div class="scene-actions"><button class="btn primary" data-scene-combo="${j.id}" ${busy?'disabled':''}>WorkBuddy CLI · ${c?'重新':''}生成视频</button><button class="btn" data-scene-seedance="${j.id}" ${busy?'disabled':''}>Seedance 2.0 · ${seedanceLabel}</button></div>`;
  // Motion transfer: the ORIGINAL video drives the gestures, one restyled image supplies the look.
  const resume=mo?.status==='failed'&&mo.done>0;
  const lookSel=`<select data-motion-look="${j.id}" ${busy?'disabled':''}>${ok.map(it=>`<option value="${it.index}" ${mo?.look_index===it.index?'selected':''}>第 ${it.index} 张造型</option>`).join('')}</select>`;
  const motion=`<div class="scene-motion"><strong>🕺 原片动作迁移（推荐）</strong><p class="muted">保留原视频里真实的手势和节奏，只把服装/背景换成所选造型图，成片与原视频等长（最长 120 秒）。按 10 秒或 5 秒一段依次生成后拼接，每段约 6～12 分钟、约 15 积分/秒；中断后可从已完成的分段继续。成片保留「AI生成」标识。</p><div class="scene-actions">${lookSel}<button class="btn primary" data-scene-motion="${j.id}" ${busy?'disabled':''}>${resume?`继续生成（已完成 ${mo.done}/${mo.total} 段）`:mo?.status==='succeeded'?'重新生成动作迁移视频':'用原片动作生成视频'}</button></div>${mo?.status==='running'?`<p>⏳ 正在生成第 ${Math.min((mo.done||0)+1,mo.total||1)} / ${mo.total||'?'} 段，可关闭弹窗稍后回来查看…</p>`:''}${mo&&mo.status!=='running'?result(mo,'原片动作迁移','motion'):''}</div>`;
  return head+btn+result(c,'WorkBuddy CLI','workbuddy')+result(sc,'Seedance 2.0','seedance')+motion+'</div>';
 }
 const shortStyle=k=>styleLabel(k).replace(/（.*?）/g,'');
 let librarySignature='',jobsSignature='',latestVideos=[],lastJobs=[],stripSelected=new Set(),stripScopeKey='',videoEngineSelections=new Map();
 function pbKey(){return scope?`pb:${scope.ip}:${scope.video}`:'';}
 function readPbClips(){try{const raw=localStorage.getItem(pbKey());return raw?(JSON.parse(raw).clips||[]):[];}catch{return[];}}
 function syncStripToBatch(){
  if(!scope)return [];
  const matchedIds=[],missing=[];
  for(const key of stripSelected){
   const [jid,idxStr]=key.split(':'),idx=Number(idxStr);
   const job=lastJobs.find(j=>j.id===jid),item=job?.items?.find(it=>it.index===idx);
   const engine=job&&item?cardVideoEngine(job,item):'';
   // Exactly the video this card shows (same scene, image number and engine, newest version).
   const clip=SceneBatch.clipForCard(latestVideos,jid,idx,engine);
   if(clip){if(!matchedIds.includes(clip.id))matchedIds.push(clip.id);}
   else if(job&&item&&(engine==='workbuddy'?item.video_status==='succeeded':job.seedance_combo?.status==='succeeded'))missing.push(`图#${idx}`);
  }
  syncStripToBatch.missing=missing;
  try{
   const k=pbKey(),cur=JSON.parse(localStorage.getItem(k)||'{}');
   localStorage.setItem(k,JSON.stringify({clips:matchedIds,slots:cur.slots||{},fill:!!cur.fill}));
   document.querySelector('[data-pb="reloadClips"]')?.click();
  }catch{}
  return matchedIds;
 }
 function cardVideoEngine(j,it){
  const key=`${j.id}:${it.index}`;
  if(videoEngineSelections.has(key))return videoEngineSelections.get(key);
  if(it.video_status==='running'||it.video_status==='succeeded')return 'workbuddy';
  const c=j.seedance_combo;
  if(c?.indices?.length===1&&c.indices[0]===it.index&&['running','succeeded'].includes(c.status))return 'seedance';
  return j.engine==='workbuddy'?'workbuddy':'seedance';
 }
 function seedanceFor(j,it){const c=j.seedance_combo;return c?.indices?.length===1&&c.indices[0]===it.index?c:null;}
 function engineBusyOrReady(j,it,engine){const c=seedanceFor(j,it);return engine==='workbuddy'?['running','succeeded'].includes(it.video_status):!!c&&['running','succeeded'].includes(c.status);}
 function progressHtml(progress){
  if(progress.state==='not_started')return '';
  const failed=progress.state==='failed';
  const raw=failed?friendlyVideoError(progress.label):progress.label;
  const label=String(raw||'').replace(/\s+/g,' ').trim().replace(/[（(]\s*$/,'');
  return `<div class="scene-video-progress is-${esc(progress.state)}"><div><span title="${esc(progress.label||label)}">${esc(label)}</span>${failed?'':`<b>${progress.value}%</b>`}</div>${failed?'':`<progress max="100" value="${progress.value}" aria-label="${esc(label)}"></progress>`}</div>`;
 }
 function stripCard(j,it){
  const unsafe=s=>['queued','submitting','running','pending','unknown'].includes(s);
  const deleteBlocked=unsafe(j.status)||[j.combo,j.seedance_combo,j.motion].some(v=>unsafe(v?.status))||(j.items||[]).some(v=>unsafe(v.status)||unsafe(v.video_status));
  const cardKey=`${j.id}:${it.index}`,isChecked=stripSelected.has(cardKey);
  const engine=cardVideoEngine(j,it),c=seedanceFor(j,it);
  const hasVideo=engine==='workbuddy'?it.video_status==='succeeded'&&it.video_url:c?.status==='succeeded'&&c?.url;
  const isRunningVideo=engine==='workbuddy'?it.video_status==='running':c?.status==='running';
  const anyVideoRunning=it.video_status==='running'||j.seedance_combo?.status==='running';
  const busy=j.status==='running'||anyVideoRunning||j.combo?.status==='running'||j.motion?.status==='running';
  const imgUrl=it.asset_id?`/api/v1/production/assets/${it.asset_id}/file`:'';
  const engBadge=j.engine==='workbuddy'?'WB':j.image_model?.includes('gpt-image')?'GPT':'SD';
  const videoURL=engine==='workbuddy'?it.video_url:c?.url;
  const progress=SceneBatch.videoProgress(it,c,engine);
  let mediaHtml='';
  if(hasVideo){
   mediaHtml=`<video controls playsinline preload="metadata" poster="${imgUrl}" src="${esc(videoURL)}"></video><span class="scene-strip-badge ok">🎬 ${engine==='workbuddy'?'WB':'SD'} 10s视频</span>${imgUrl?`<a class="scene-strip-orig" href="${imgUrl}" target="_blank" rel="noopener" title="查看高清换装图">看图</a>`:''}`;
  }else if(it.status==='success'&&imgUrl){
   mediaHtml=`<a href="${imgUrl}" target="_blank" rel="noopener"><img src="${imgUrl}" alt="图#${it.index}" loading="lazy"></a><span class="scene-strip-badge img">🖼️ 已生图</span>`;
  }else if(j.status==='running'||it.status==='submitting'||it.status==='queued'){
   mediaHtml=`<div class="scene-strip-placeholder">⏳ 正在生成换装图…</div>`;
  }else{
   mediaHtml=`<div class="scene-strip-placeholder is-err">${esc(it.error||labels[it.status]||it.status)}</div>`;
  }
  const engineSelect=it.status==='success'&&it.asset_id?`<select class="scene-video-engine" data-video-engine="${cardKey}" ${busy?'disabled':''} aria-label="图#${it.index} 视频生成引擎"><option value="workbuddy" ${engine==='workbuddy'?'selected':''}>WorkBuddy</option><option value="seedance" ${engine==='seedance'?'selected':''}>Seedance 2.0</option></select>`:'';
  let footHtml='';
  if(isRunningVideo){
   footHtml=engineSelect+progressHtml(progress);
  }else if(hasVideo){
   footHtml=engineSelect+progressHtml(progress)+`<div class="scene-video-ready"><span>✅ 视频已就绪</span><button type="button" class="btn small" data-image-video="${j.id}" data-image-index="${it.index}" ${busy?'disabled':''} title="重新生成10秒训练底片">↻ 重生</button></div>`;
  }else if(it.status==='success'&&it.asset_id){
   footHtml=engineSelect+progressHtml(progress)+`<button type="button" class="btn small primary" data-image-video="${j.id}" data-image-index="${it.index}" ${busy?'disabled':''} style="width:100%">${progress.state==='failed'?'↻ 重试':'🎬 生成10s视频'}</button>`;
  }
  const videoError=engine==='workbuddy'?it.video_error:c?.error;
  const errHtml=videoError&&progress.state!=='failed'?`<div class="prod-error scene-strip-err" title="${esc(videoError)}">${esc(friendlyVideoError(videoError))}</div>`:'';
  return `<article class="scene-strip-card ${isChecked?'is-checked':''} ${hasVideo?'has-video':''}">
   <header class="scene-strip-head">
    <label><input type="checkbox" data-strip-check="${cardKey}" ${isChecked?'checked':''}><span>图#${it.index} · ${esc(shortStyle(j.style))}</span></label>
    <small>${engBadge}</small>
    <button type="button" class="btn small scene-strip-delete" data-strip-delete="${j.id}" data-delete-index="${it.index}" ${deleteBlocked?'disabled':''} title="${deleteBlocked?'任务仍在生成或等待确认，暂不能删除':'删除此卡片，保留原片和素材'}" aria-label="删除图#${it.index}卡片">删除</button>
   </header>
   <div class="scene-strip-media">${mediaHtml}</div>
   <footer class="scene-strip-foot">${footHtml}</footer>
   ${errHtml}
  </article>`;
 }
 function renderStrip(jobs){
  lastJobs=jobs;
  const flat=[];
  for(const j of jobs)for(const it of (j.items||[]))if(!it.selection_deleted)flat.push({j,it});
  if(!flat.length){q('#sceneJobs').innerHTML='<p class="muted">暂无换装场景图，请在上方选择风格后点「✨ 生成」。</p>';return;}
  const sk=`${scope?.ip}:${scope?.video}`;
  if(stripScopeKey!==sk){
   stripScopeKey=sk;stripSelected.clear();
   const savedClips=new Set(readPbClips());
   for(const {j,it} of flat){
    const clip=latestVideos.find(v=>v.scene_id===j.id&&(!v.source_image_index||v.source_image_index===it.index));
    if(clip&&savedClips.has(clip.id))stripSelected.add(`${j.id}:${it.index}`);
   }
   if(!stripSelected.size){
    const firstWithVid=flat.find(({j,it})=>j.seedance_combo?.indices?.length===1&&j.seedance_combo.indices[0]===it.index&&j.seedance_combo.status==='succeeded');
    if(firstWithVid)stripSelected.add(`${firstWithVid.j.id}:${firstWithVid.it.index}`);
   }
  }
  const validKeys=new Set(flat.map(({j,it})=>`${j.id}:${it.index}`));
  for(const k of [...stripSelected])if(!validKeys.has(k))stripSelected.delete(k);
  const checkedItems=flat.filter(({j,it})=>stripSelected.has(`${j.id}:${it.index}`));
  const needVideoItems=checkedItems.filter(({j,it})=>it.status==='success'&&it.asset_id&&!engineBusyOrReady(j,it,cardVideoEngine(j,it)));
  const readyVideos=flat.reduce((n,{j,it})=>n+(it.video_status==='succeeded'?1:0)+(seedanceFor(j,it)?.status==='succeeded'?1:0),0);
  // 视频二创 STEP 04 监听：有新的成片时自动加入合成卡。
  const readySig=flat.flatMap(({j,it})=>[it.video_status==='succeeded'?`${j.id}:${it.index}:wb`:'',seedanceFor(j,it)?.status==='succeeded'?`${j.id}:${it.index}:sd`:'']).filter(Boolean).join(',');
  if(readySig!==window.__sceneReadySig){window.__sceneReadySig=readySig;window.dispatchEvent(new CustomEvent('scene:videos-ready',{detail:{ip:bar?.ip,video:bar?.video,count:readyVideos}}));}
  q('#sceneJobs').innerHTML=`<div class="scene-strip-wrap">
   <div class="scene-strip-toolbar">
    <div><strong>✨ 选片区（共 ${flat.length} 张图 · 已出视频 ${readyVideos} 条 · 已勾选 ${checkedItems.length} 项）</strong><small class="muted" style="margin-left:8px">每行2张，更多向下滚动 · 每张图可生成10秒视频</small></div>
    <div class="scene-strip-actions">
     <button type="button" class="btn small" data-strip-act="all">全选</button>
     <button type="button" class="btn small" data-strip-act="none" ${checkedItems.length?'':'disabled'}>清空</button>
     ${needVideoItems.length?`<button type="button" class="btn small wb-btn" data-strip-act="genVideos" ${operation?'disabled':''}>🎬 为勾选的 ${needVideoItems.length} 张图生视频</button>`:''}
    </div>
   </div>
   <div class="scene-selection-grid" tabindex="0" aria-label="选片列表，可上下滚动">${flat.map(({j,it})=>stripCard(j,it)).join('')}</div>
  </div>`;
 }
 async function loadLibrary(captured){
  const videos=await call(`/ips/${captured.ip}/scene-videos`);if(scope!==captured)return;
  latestVideos=videos.filter(v=>Number(v.source_video_id)===Number(captured.video));
  const signature=JSON.stringify([captured.ip,videos]);if(librarySignature===signature)return;librarySignature=signature;
  q('#sceneVideoLibrary').innerHTML=`<div class="scene-history-heading"><h3>🎬 当前IP场景视频库 · 已生成 ${videos.length} 条 · 已入库 ${videos.filter(v=>v.saved).length} 条</h3><button class="btn small" data-library-save-all>全部加入库</button></div><div class="scene-strip-row">${videos.map(v=>`<article class="scene-strip-card has-video"><strong>${v.engine==='seedance'?'Seedance 2.0':v.engine==='motion'?'动作迁移':'WorkBuddy'} · ${v.seconds}s${v.source_image_index?' · 图#'+v.source_image_index:''}</strong><div class="scene-strip-media"><video controls playsinline preload="metadata" poster="/api/v1/production/ips/${captured.ip}/scene-videos/${v.id}/poster" src="${esc(v.url)}"></video></div><div class="scene-strip-foot"><button class="btn small ${v.saved?'':'primary'}" data-library-save="${v.id}" ${v.saved?'disabled':''}>${v.saved?'✓ 已入库':'＋ 入库'}</button><button class="btn small" data-library-talk="${v.id}">去口播</button><a class="btn small" href="${esc(v.url)}?download=1">下载</a></div></article>`).join('')||'<p class="muted">尚无已成功的场景视频。</p>'}</div>`;
 }
 const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms));
 async function waitForSeedance(captured,jobId,index){
  const deadline=Date.now()+30*60*1000;
  while(Date.now()<deadline){
   if(scope!==captured)throw Error('页面已切换，已停止继续提交剩余视频');
   const job=await call(`/ips/${captured.ip}/scenes/${jobId}`);
   const pos=lastJobs.findIndex(item=>item.id===jobId);if(pos>=0){lastJobs[pos]=job;renderStrip(lastJobs);}
   const combo=job.seedance_combo;
   if(combo?.indices?.length===1&&Number(combo.indices[0])===Number(index)){
    if(combo.status==='succeeded')return;
    if(combo.status==='failed')throw Error(combo.error||`图#${index} 的 Seedance 2.0 视频生成失败，已停止后续提交`);
   }
   await pause(5000);
  }
  throw Error(`图#${index} 的 Seedance 2.0 视频等待超过30分钟，已停止后续提交`);
 }
 async function generateVideoTargets(captured,targets){
  const queue=SceneBatch.videoQueue(targets,({j,it})=>cardVideoEngine(j,it));
  for(const target of queue){
   if(scope!==captured)throw Error('页面已切换，已停止继续提交剩余视频');
   const {j,it,videoEngine}=target;
   await call(videoEngine==='workbuddy'?`/ips/${captured.ip}/scenes/${j.id}/video/${it.index}?engine=workbuddy`:`/ips/${captured.ip}/scenes/${j.id}/seedance-single/${it.index}`,'POST');
   if(target.waitForSeedance)await waitForSeedance(captured,j.id,it.index);
  }
  if(scope===captured)await load();
 }
 dialog.addEventListener('click',e=>{const b=e.target.closest('[data-library-save],[data-library-save-all],[data-library-talk]');if(!b||b.disabled||!scope)return;const captured=scope;
  if(b.dataset.libraryTalk){window.SceneProduction.open(captured.ip,captured.video,captured.name,{clip:b.dataset.libraryTalk}).catch(error);return;}
  run(async()=>{if(b.hasAttribute('data-library-save-all')){const all=await call(`/ips/${captured.ip}/scene-videos`);for(const v of all.filter(v=>!v.saved))await call(`/ips/${captured.ip}/scene-videos/${v.id}/save`,'POST');}else await call(`/ips/${captured.ip}/scene-videos/${b.dataset.librarySave}/save`,'POST');await loadLibrary(captured);});
 });
 dialog.addEventListener('change',e=>{
  const engineSelect=e.target.closest('[data-video-engine]');
  if(engineSelect){videoEngineSelections.set(engineSelect.dataset.videoEngine,engineSelect.value);renderStrip(lastJobs);return;}
  const cb=e.target.closest('[data-strip-check]');if(!cb)return;
  if(cb.checked)stripSelected.add(cb.dataset.stripCheck);else stripSelected.delete(cb.dataset.stripCheck);
  syncStripToBatch();renderStrip(lastJobs);
 });
 dialog.addEventListener('click',e=>{
  const b=e.target.closest('[data-strip-delete]');if(!b||b.disabled||!scope||operation)return;
  const captured=scope,job=b.dataset.stripDelete,index=Number(b.dataset.deleteIndex),key=`${job}:${index}`;
  if(!confirm('删除这张选片卡片？原片、已有图片素材和历史视频会保留。'))return;
  run(async()=>{
   await call(`/ips/${captured.ip}/scenes/${job}/selection/${index}`,'DELETE');
   if(scope!==captured)return;
   stripSelected.delete(key);videoEngineSelections.delete(key);
   for(const j of lastJobs)if(j.id===job)for(const it of j.items||[])if(it.index===index)it.selection_deleted=true;
   syncStripToBatch();renderStrip(lastJobs);jobsSignature='';await load();
  });
 });
 dialog.addEventListener('click',e=>{
  const actBtn=e.target.closest('[data-strip-act]');if(!actBtn||actBtn.disabled||!scope)return;
  const act=actBtn.dataset.stripAct,captured=scope;
  const flat=[];for(const j of lastJobs)for(const it of (j.items||[]))if(!it.selection_deleted)flat.push({j,it});
  if(act==='all'){for(const {j,it} of flat)stripSelected.add(`${j.id}:${it.index}`);syncStripToBatch();renderStrip(lastJobs);return;}
  if(act==='none'){stripSelected.clear();syncStripToBatch();renderStrip(lastJobs);return;}
  if(act==='genVideos'){
   const targets=flat.filter(({j,it})=>stripSelected.has(`${j.id}:${it.index}`)&&it.status==='success'&&it.asset_id&&!engineBusyOrReady(j,it,cardVideoEngine(j,it)));
   if(!targets.length)return;
   const counts=targets.reduce((m,{j,it})=>{const engine=cardVideoEngine(j,it);m[engine]=(m[engine]||0)+1;return m;},{});
   if(!confirm(`将为勾选的 ${targets.length} 张图片生成10秒视频：WorkBuddy ${counts.workbuddy||0} 条，Seedance 2.0 ${counts.seedance||0} 条。各引擎按实际用量计费，确认生成？`))return;
   run(()=>generateVideoTargets(captured,targets));
   return;
  }
  if(act==='nextStep'){
   const clipIds=syncStripToBatch();
   if(syncStripToBatch.missing?.length)toast(`${syncStripToBatch.missing.join('、')} 的视频还没进视频库，暂不能用于批量合成；可用 Seedance 重生该图后再选`,true);
   if(!clipIds.length){
    const needVid=flat.filter(({j,it})=>stripSelected.has(`${j.id}:${it.index}`)&&it.status==='success'&&it.asset_id);
    if(needVid.length&&confirm(`勾选的 ${needVid.length} 张图片尚未生成 10 秒视频底片，是否现在立即生成视频？`)){
     run(()=>generateVideoTargets(captured,needVid));
    }
    return;
   }
   window.Production?.goStep(4);
  }
 });
 async function load(){if(!scope)return;const captured=scope;let jobs=await call(`/ips/${scope.ip}/scenes`);if(scope!==captured)return;jobs=jobs.filter(j=>j.video_id===scope.video).sort((a,b)=>b.created_at.localeCompare(a.created_at));
  for(let i=0;i<jobs.length;i++){if(jobs[i].engine!=='workbuddy'&&(jobs[i].status==='running'||jobs[i].items.some(it=>it.video_id&&!['succeeded','failed','done'].includes(it.video_status)))){try{jobs[i]=await call(`/ips/${scope.ip}/scenes/${jobs[i].id}`);}catch(e){error(e);}}}
  if(scope!==captured)return;
  await loadLibrary(captured);if(scope!==captured)return;
  const signature=JSON.stringify([jobs,latestVideos]);if(jobsSignature!==signature){jobsSignature=signature;renderStrip(jobs);}
  clearTimeout(timer);if(dialog.open&&dialog.isConnected)timer=setTimeout(()=>load().catch(error),5000);
 }
 q('#sceneClose').onclick=()=>dialog.close();dialog.addEventListener('close',()=>{clearTimeout(timer);q('#sceneKey').value='';});
 dialog.querySelectorAll('[name=sceneEngine]').forEach(r=>r.addEventListener('change',()=>{if(!checked(dialog,'[name=sceneEngine]').length){r.checked=true;return;}syncFromDialog();run(check);}));
 for(const id of ['#sceneOutfit','#sceneBackground','#sceneStyle'])q(id).addEventListener('change',e=>{if(id==='#sceneStyle'&&!checked(dialog,'[data-scene-style]').length){e.target.checked=true;return;}syncFromDialog();startLabel();buttons();q('#scenePrefsStatus').textContent='';});
 q('#scenePrompt').addEventListener('input',()=>{prefs.prompt=q('#scenePrompt').value.trim();renderBar();});
 q('#sceneSaveDefault').onclick=()=>run(async()=>{syncFromDialog();await persist();q('#scenePrefsStatus').textContent='已保存为默认，下次沿用';});
 q('#sceneSaveKey').onclick=()=>run(async()=>{const key=q('#sceneKey').value;try{await call('/scene/connection','PUT',{key});}finally{q('#sceneKey').value='';}await check();});
 q('#sceneCheck').onclick=()=>run(check);q('#sceneRefresh').onclick=()=>run(load);
 q('#sceneStart').onclick=()=>run(startJob);
 dialog.addEventListener('click',e=>{const b=e.target.closest('[data-scene-talk]');if(!b||!scope)return;window.SceneProduction.open(scope.ip,scope.video,scope.name,{job:b.dataset.sceneTalk,engine:b.dataset.talkEngine}).catch(error);});
 dialog.addEventListener('click',e=>{
  const b=e.target.closest('[data-image-video]');if(!b||b.disabled||!scope||operation)return;
  const captured=scope,key=`${b.dataset.imageVideo}:${b.dataset.imageIndex}`,engine=videoEngineSelections.get(key)||dialog.querySelector(`[data-video-engine="${key}"]`)?.value||'seedance';
  const message=engine==='workbuddy'?'将调用 WorkBuddy VideoGen 生成10秒视频并自动去水印，会消耗 WorkBuddy 积分。确认生成？':'将先申请火山 Ark 人像加白，再用 Seedance 2.0 生成10秒带清晰人声的训练底片。确认生成？';
  if(!confirm(message))return;
  run(async()=>{await call(engine==='workbuddy'?`/ips/${captured.ip}/scenes/${b.dataset.imageVideo}/video/${b.dataset.imageIndex}?engine=workbuddy`:`/ips/${captured.ip}/scenes/${b.dataset.imageVideo}/seedance-single/${b.dataset.imageIndex}`,'POST');if(scope===captured)await load();});
 });
 dialog.addEventListener('click',e=>{
  const b=e.target.closest('[data-scene-combo],[data-scene-seedance]');if(!b||b.disabled||!scope||operation)return;
  const seedance=!!b.dataset.sceneSeedance,job=b.dataset.sceneSeedance||b.dataset.sceneCombo,captured=scope;
  if(!confirm(seedance?'将先为人物图自动申请火山 Ark 人像加白认证（asset://），加白通过后按数字人拍摄须知（固定机位、带清晰语音、克制手势）调用 Seedance 2.0 生成训练视频。确认继续？':'将调用 WorkBuddy CLI 生成连续视频，会消耗 WorkBuddy 积分，确认生成？'))return;
  run(async()=>{await call(`/ips/${captured.ip}/scenes/${job}/${seedance?'seedance-combo':'combo'}`,'POST');if(scope===captured)await load();});
 });
 dialog.addEventListener('click',e=>{
  const b=e.target.closest('[data-scene-motion]');if(!b||b.disabled||!scope||operation)return;
  const job=b.dataset.sceneMotion,captured=scope,index=Number(dialog.querySelector(`[data-motion-look="${job}"]`)?.value||0);
  if(!confirm('将用原视频的动作 + 所选造型图，通过 WorkBuddy 分段生成并拼接成一条视频，按视频时长消耗 WorkBuddy 积分（约 15 积分/秒）。确认生成？'))return;
  run(async()=>{await call(`/ips/${captured.ip}/scenes/${job}/motion`,'POST',{index});if(scope===captured)await load();});
 });
 dialog.addEventListener('click',e=>{const b=e.target.closest('[data-scene-job]');if(!b)return;run(async()=>{await call(`/ips/${scope.ip}/scenes/${b.dataset.sceneJob}/video/${b.dataset.sceneIndex}`,'POST');await load();});});

 // The bar auto-opens the panel and runs a background check; a 生成 click during it must wait, not report "not ready".
 const settle=async()=>{for(let i=0;operation&&i<600;i++)await new Promise(r=>setTimeout(r,100));if(operation)throw Error('上一个检查或提交仍未结束，请稍后再试');};
 async function open(ip,video,name,indices,opts={}){
  if(operation&&!opts.autoStart)throw Error('正在提交或检查，请稍候');
  if(opts.autoStart&&bar){bar.status='正在检查所选引擎…';renderBar();}
  await settle();
  if(!opts.noScroll)window.Production?.goStep(3);
  if(!ip||!video)throw Error('请先选择IP和视频');
  if(scope?.ip!==ip||scope?.video!==video)jobsSignature='';
  scope={ip,video,name,indices:[...indices]};ready=false;buttons();error('');
  q('#sceneScope').textContent=`归属IP：${name} · 视频 #${video} · 已选 ${indices.length} 张（第 ${indices.join('、')} 张），生成结果实时显示在正下方`;
  if(bar?.el?.isConnected){bar.el.after(dialog);}else{document.querySelector('main').append(dialog);}dialog.hidden=false;dialog.open=true;
  if(!opts.noScroll)dialog.scrollIntoView({block:'start',behavior:'smooth'});
  try{await ensurePrefs();applyPrefsToDialog();}catch(e){error(e);}
  if(opts.autoStart){
   if(bar){bar.status='正在检查所选引擎…';renderBar();}
   await settle();
   let attempted=false;
   await run(async()=>{await check();if(ready){attempted=true;await startJob();}});
   if(attempted){
    const failed=q('#sceneError').hidden?'':q('#sceneError').textContent;
    if(failed&&bar){bar.status='生成未完成：'+failed;renderBar();}
   }else{
    const reason=q('#sceneError').textContent||(readDialog().engines.includes('platform')?'XMLink 接口未就绪，请展开下方高级设置保存 Key 并检查连接':'WorkBuddy CLI 未就绪');
    error(reason);
    if(bar){bar.status='未开始生成（未扣费）：'+reason;renderBar();}
   }
   await call(`/ips/${ip}/scene-videos/import`,'POST').catch(error);await load().catch(error);
   return;
  }
  await call(`/ips/${ip}/scene-videos/import`,'POST').catch(error);await load().catch(error);await run(check);
 }

 // Inline bar under「精选 3 张」: pick 1 or 3 person frames, optional outfit reference image, engine / what to change / style, then generate directly.
 let bar=null;
 outfitFileInput.addEventListener('change',async()=>{
  const file=outfitFileInput.files?.[0];outfitFileInput.value='';if(!file||!bar)return;
  bar.status='正在上传衣服参考图…';renderBar();
  try{
   const fd=new FormData();fd.append('file',file);
   const r=await fetch('/api/v1/production/scene/outfit-ref',{method:'POST',body:fd});
   const j=await r.json();
   if(!r.ok||j.code!==0)throw Error(j.message||'上传衣服参考图失败');
   outfitRef={ref_id:j.data.ref_id,url:j.data.url,name:file.name};
   bar.status=`已上传衣服参考图「${file.name}」，生成时将照此参考图为所选人物换同款衣服`;
  }catch(err){bar.status=err.message||String(err);}
  renderBar();
 });
 function renderBar(){
  if(!bar||!bar.el.isConnected||!prefs)return;
  const p=prefs,parts=modeParts(p.mode),selArr=bar.getIndices(),selSet=new Set(selArr),n=selArr.length;
  const topList=bar.topFrames||[];
  const allIndices=topList.map(t=>t.index);
  const firstIdx=allIndices[0];
  if(scope?.ip===bar.ip&&scope?.video===bar.video)scope.indices=[...selArr];
  const focused=document.activeElement===bar.el.querySelector('[data-bar-prompt]');
  if(focused)return; // do not rebuild while typing
  const framePills=topList.map((t,i)=>{
   const on=selSet.has(t.index);
   return `<button type="button" class="btn small ${on?'primary':''}" data-bar-toggle-idx="${t.index}">${on?'☑️':'⬜'} TOP${i+1} (第${String(t.index).padStart(2,'0')}帧)</button>`;
  }).join('');
  bar.el.innerHTML=`<div class="scene-bar">
   <div class="scene-bar-row" style="background:#f5f3ff;padding:8px 10px;border-radius:8px;border:1px solid #ddd6fe">
    <span class="scene-bar-label">选底图</span>
    <button type="button" class="btn small ${n===1&&selSet.has(firstIdx)?'wb-btn':''}" data-bar-pick="one">🎯 只选 1 张（TOP 1）</button>
    <button type="button" class="btn small ${n===allIndices.length&&n>1?'wb-btn':''}" data-bar-pick="all">🎯 全选 ${allIndices.length||3} 张</button>
    <span style="color:#cbd5e1">|</span>
    ${framePills}
    <small style="margin-left:auto;color:#6d28d9;font-weight:700">当前已选 ${n} 张人物底图</small>
   </div>
   <div class="scene-bar-row"><span class="scene-bar-label">生成引擎（可多选）</span>${Object.entries(ENGINES).map(([k,e])=>`<label class="scene-chip ${selectedEngines(p).includes(k)?'on':''}"><input type="checkbox" name="sceneBarEngine" value="${k}" ${selectedEngines(p).includes(k)?'checked':''}>${e.name}<small>${e.sub}</small></label>`).join('')}</div>
   <div class="scene-bar-row"><span class="scene-bar-label">改动</span><label class="scene-chip ${parts.outfit?'on':''}"><input type="checkbox" data-bar-part="outfit" ${parts.outfit?'checked':''}>换衣服</label><label class="scene-chip ${parts.background?'on':''}"><input type="checkbox" data-bar-part="background" ${parts.background?'checked':''}>换背景</label>
    <span class="scene-bar-label">风格（可多选）</span><div class="scene-multi-options">${styleOptions(selectedStyles(p),true)}</div>
    <button type="button" class="btn small" data-bar-upload-outfit style="border-color:#a78bfa;color:#5b21b6;background:#faf5ff">👗 ${outfitRef?'更换衣服参考图':'上传衣服参考图（可选）'}</button>
    ${outfitRef?`<span style="display:inline-flex;align-items:center;gap:6px;padding:3px 8px;background:#ede9fe;border:1px solid #c4b5fd;border-radius:8px;font-size:12px;color:#4c1d95"><img src="${esc(outfitRef.url)}" alt="衣服参考图" style="width:26px;height:34px;object-fit:cover;border-radius:4px"><span>已选参考图：${esc(outfitRef.name||'参考衣服')}</span><button type="button" class="btn small" data-bar-clear-outfit style="padding:1px 6px">×</button></span>`:''}
   </div>
   <div class="scene-bar-row"><input data-bar-prompt maxlength="1000" value="${esc(p.prompt||'')}" placeholder="补充要求（可选），如：深蓝色西装 / 新中式立领衬衫 / 简洁现代讲堂背景；也可点上方「👗上传衣服参考图」照图换装" style="flex:1;min-width:220px">
    <button type="button" class="btn primary" data-bar-go ${operation?'disabled':''}>✨ 生成 ${(n||1)*selectedStyles(p).length*selectedEngines(p).length} 张图</button>
    <button hidden type="button" class="btn wb-btn" data-bar-go-one title="只对第 1 张优图进行换衣服/换场景">⚡ 1张换衣服/场景</button>
    <button hidden type="button" class="btn wb-btn" data-bar-go-all title="对全部 3 张优图统一换同一套衣服/场景">⚡ 3张全部换装</button>
    <button type="button" class="btn small" data-bar-open>展开配置 / 生成记录</button></div>
   <small class="muted" data-bar-status>${esc(bar.status||`${n||1} 张底图 × ${selectedStyles(p).length} 种风格 × ${selectedEngines(p).length} 个引擎；每个组合单独生成，结果可对比选用。`)}</small></div>`;
  bar.el.querySelectorAll('input,button').forEach(el=>el.disabled=operation);
 }
 function barChanged(e){
  if(operation)return;
  const el=e.target;if(!bar)return;
  if(el.name==='sceneBarEngine'){const values=checked(bar.el,'[name=sceneBarEngine]');if(!values.length){el.checked=true;return;}prefs.engines=values;prefs.engine=values[0];}
  else if(el.dataset.barPart){const o=bar.el.querySelector('[data-bar-part=outfit]').checked,b=bar.el.querySelector('[data-bar-part=background]').checked;const m=partsToMode(o,b);if(!m){el.checked=true;bar.status='至少保留一项：换衣服或换背景';renderBar();return;}prefs.mode=m;}
  else if(el.matches('[data-bar-style]')){const values=checked(bar.el,'[data-bar-style]');if(!values.length){el.checked=true;return;}prefs.styles=values;prefs.style=values[0];}
  else return;
  bar.status='已保存为默认';persist();if(dialog.open){applyPrefsToDialog();if(el.name==='sceneBarEngine')run(check);}renderBar();
 }
 async function mountBar(el,ctx){
  bar={el,status:'',...ctx};if(scope?.ip===ctx.ip&&scope?.video===ctx.video){el.after(dialog);}else{dialog.close();}
  el.addEventListener('change',barChanged);
  el.addEventListener('input',e=>{if(e.target.matches('[data-bar-prompt]')){prefs.prompt=e.target.value.trim();persist(800);}});
  el.addEventListener('focusout',e=>{if(e.target.matches('[data-bar-prompt]'))setTimeout(renderBar,0);});
  el.addEventListener('click',e=>{
   if(operation)return;
   const pickBtn=e.target.closest('[data-bar-pick]');
   if(pickBtn&&bar.setIndices){
    const all=(bar.topFrames||[]).map(t=>t.index);
    if(pickBtn.dataset.barPick==='one'&&all.length)bar.setIndices([all[0]]);
    else if(pickBtn.dataset.barPick==='all'&&all.length)bar.setIndices(all);
    return;
   }
   const togBtn=e.target.closest('[data-bar-toggle-idx]');
   if(togBtn&&bar.setIndices){
    const idx=Number(togBtn.dataset.barToggleIdx);
    const cur=new Set(bar.getIndices());
    if(cur.has(idx))cur.delete(idx);else cur.add(idx);
    bar.setIndices([...cur]);
    return;
   }
   if(e.target.closest('[data-bar-upload-outfit]')){outfitFileInput.click();return;}
   if(e.target.closest('[data-bar-clear-outfit]')){outfitRef=null;bar.status='已清除衣服参考图';renderBar();return;}
   if(e.target.closest('[data-bar-go-one]')){
    const all=(bar.topFrames||[]).map(t=>t.index);
    const one=all.length?[all[0]]:bar.getIndices().slice(0,1);
    if(!one.length){bar.status='当前没有可用优图';renderBar();return;}
    if(bar.setIndices)bar.setIndices(one);
    open(bar.ip,bar.video,bar.name,one,{autoStart:true}).catch(err=>{bar.status=err.message||String(err);renderBar();});
    return;
   }
   if(e.target.closest('[data-bar-go-all]')){
    const all=(bar.topFrames||[]).map(t=>t.index);
    const targets=all.length?all:bar.getIndices();
    if(!targets.length){bar.status='当前没有可用优图';renderBar();return;}
    if(bar.setIndices)bar.setIndices(targets);
    open(bar.ip,bar.video,bar.name,targets,{autoStart:true}).catch(err=>{bar.status=err.message||String(err);renderBar();});
    return;
   }
   if(e.target.closest('[data-bar-go]')){
    let idx=bar.getIndices();
    if(!idx.length){
     const all=(bar.topFrames||[]).map(t=>t.index);
     if(all.length){idx=[all[0]];if(bar.setIndices)bar.setIndices(idx);}
    }
    if(!idx.length){bar.status='请先在上方选择至少 1 张优图';renderBar();return;}
    open(bar.ip,bar.video,bar.name,idx,{autoStart:true}).catch(err=>{bar.status=err.message||String(err);renderBar();});
   }
   else if(e.target.closest('[data-bar-open]')){
    let idx=bar.getIndices();
    if(!idx.length){const all=(bar.topFrames||[]).map(t=>t.index);if(all.length)idx=[all[0]];}
    open(bar.ip,bar.video,bar.name,idx).catch(err=>{bar.status=err.message||String(err);renderBar();});
   }
  });
  try{await ensurePrefs();}catch(e){el.textContent='读取换场景默认设置失败：'+(e.message||e);return;}
  if(bar.el===el){
   renderBar();
   let idx=bar.getIndices();
   if(!idx.length){const all=(bar.topFrames||[]).map(t=>t.index);if(all.length)idx=[all[0]];}
   open(bar.ip,bar.video,bar.name,idx,{noScroll:true}).catch(()=>{});
  }
 }
 window.SceneWorkflow={open,mountBar,refreshBar:renderBar};
})();
