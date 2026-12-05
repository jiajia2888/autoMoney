'use strict';
(() => {
 const root=document.querySelector('#view-production'),$p=s=>root.querySelector(s);
 const request=(path,method='GET',body)=>api('/production'+path,method,body);
 const session=new ProductionSession(request);
 const batchCopies=new Map(),batchKeys=new Map(),copyMemory=new ProductionCopyMemory();
 let copyMemoryIP=0,draftSaveTimer=null,memoryWarning=false;
 function rememberCopies(){try{copyMemory.save(session.id,batchCopies);}catch{if(!memoryWarning){memoryWarning=true;toast("浏览器无法保存选择，请勿关闭页面",true);}}}
 function restoreCopies(){if(copyMemoryIP===session.id)return;batchCopies.clear();for(const [id,c] of copyMemory.load(session.id))batchCopies.set(id,c);copyMemoryIP=session.id;}
 function autosaveDraft(){clearTimeout(draftSaveTimer);draftSaveTimer=setTimeout(()=>session.save().then(saved).catch(showGenerationError),700);}
 let photo=null,vids=null,clips=null; // 图片 / 视频数字人 / 视频二创 AI 视频共用同一张卡片与配对表
 const imageChecked=new Map(); // 图片库批量选择：id -> ip_id（跨页保留）
 let imageTotal=0,imageSearchTimer=null,imageScope='current'; // 多图×多文案配对状态（photo-batch.js）
 const PRODUCTION_MATERIAL_PAGE_SIZE=100;
 let copyOrigin='all',copyQuery='',detailCopyId=0,copyDetailTab='body',copySearchTimer=null;
 let initialized=false,busy=false,ips=[],tab='make',pool='copies',page=1,pageLimit=PRODUCTION_MATERIAL_PAGE_SIZE,materialScope='all';
 let generationJobs=[],resultFilter='all';
 let superdirState=null,poolRequest=0,poolTimer=null,poolSignature='',voiceCloneTimer=null;
 let workflow='make',workflowStep=1,framePage=1;
 const workflowSteps=['视频来源与切片','优选帧','换装换背景与视频生成','文案裂变','数字人合成'];
 function renderSuperdirStatus(){
  const badge=$p('#prodSuperdirBadge'),btn=$p('#prodKeepaliveToggle');
  if(!badge||!btn)return;
  if(!superdirState){badge.textContent='';badge.title='';return;}
  const icon=superdirState.status==='online'?'🟢':superdirState.status==='kicked_4017'?'🔴':superdirState.status==='offline'?'🟡':'⚪';
  const msg=superdirState.message||'';
  const compact=document.body.classList.contains('prod-material');
  badge.textContent=compact?icon:`${icon} ${msg}`;
  badge.title=msg;
  badge.style.color=superdirState.status==='online'?'#15803d':superdirState.status==='kicked_4017'?'#b91c1c':superdirState.status==='offline'?'#b45309':'';
  btn.textContent=compact?(superdirState.enabled?'🛡️ 守护开':'🛡️ 守护关'):(superdirState.enabled?`🛡️ 会话守护：开启（${superdirState.interval_minutes||20}分）`:'🛡️ 会话守护：已关闭');
  btn.classList.toggle('primary',!!superdirState.enabled);
 }
 async function loadSuperdirStatus(){
  try{superdirState=await request('/superdir/status');renderSuperdirStatus();}catch{}
 }
 let sliceData={groups:[],total_videos:0,sliced_videos:0,picked_videos:0},selectedSliceVideoId=0,sliceScope='current',slicePollTimer=null;
 const sliceMemoryKey=ip=>`production:last-slice-video:${ip}`;
 const directVideoMemoryKey=ip=>`production:last-direct-upload:${ip}`;
 function rememberedSliceVideo(ip){if(!ip)return 0;try{return Number(localStorage.getItem(sliceMemoryKey(ip)))||0;}catch{return 0;}}
 function rememberSliceVideo(id){if(!session.id||!id)return;try{localStorage.setItem(sliceMemoryKey(session.id),String(id));}catch{}}
 function rememberedDirectVideo(ip){if(!ip)return 0;try{return Number(localStorage.getItem(directVideoMemoryKey(ip)))||0;}catch{return 0;}}
 function rememberDirectVideo(id){if(!session.id||!id)return;try{localStorage.setItem(directVideoMemoryKey(session.id),String(id));}catch{}}
 const voiceMemoryKey=ip=>`production:last-voice:${ip}`;
 function rememberedVoice(ip){if(!ip)return 0;try{return Number(localStorage.getItem(voiceMemoryKey(ip)))||0;}catch{return 0;}}
 function rememberVoice(id){if(!session.id||!id)return;try{localStorage.setItem(voiceMemoryKey(session.id),String(id));}catch{}}
 const sceneSelections=new Map();
 function sceneSelection(v){const frames=v?.pick?.top_frames||[],sig=frames.map(f=>f.index).join(',');let entry=sceneSelections.get(v.id);if(!entry||entry.sig!==sig){entry={sig,indices:new Set(frames.slice(0,1).map(f=>f.index))};sceneSelections.set(v.id,entry);}return entry.indices;}
 const platLabel=p=>p==='wx'?'视频号':p==='xhs'?'小红书':p==='dy'?'抖音':p==='local'?'本地视频':'手动';
 const platBadge=p=>typeof globalThis.platformBadge==='function'?globalThis.platformBadge(p):`<span class="plat-tag">${platLabel(p)}</span>`;

 root.innerHTML=`<div class="prod-error" role="alert" hidden></div><fieldset class="prod-fieldset">
 <div class="prod-bar"><label>IP <select id="prodIP" aria-label="选择IP"></select></label><button class="btn small" data-do="create">＋ 新建IP</button><button class="btn small danger" data-do="deleteIP" disabled>删除当前 IP</button><button type="button" class="btn small" data-do="showResults">生成记录</button><span class="prod-status" id="prodSaved">尚未选择IP</span><span class="prod-status" id="prodSuperdirBadge"></span><button type="button" class="btn small" id="prodKeepaliveToggle" data-do="toggleKeepalive" title="默认开启：每20分钟温和核验一次超级编导会话，若被别处登录(4017)挤掉会立即红灯提醒">🛡️ 会话守护：开启</button><button type="button" class="btn small" data-do="checkSuperdir">↻ 测连接</button></div>

 <div class="prod-tabs prod-entry-tabs" aria-label="生产方式"><button type="button" class="prod-entry active" data-tab="make"><span class="prod-entry-icon">◉</span><span><strong>图片数字人</strong><small>上传图片＋选声音＋输入文案，一键生成</small></span><span class="prod-entry-check">✓</span></button><button type="button" class="prod-entry" data-tab="direct"><span class="prod-entry-icon">▶</span><span><strong>视频数字人</strong><small>上传视频＋选文案和声音，直接合成</small></span><span class="prod-entry-check">✓</span></button><button type="button" class="prod-entry" data-tab="slices"><span class="prod-entry-icon">▷</span><span><strong>视频二创流水线</strong><small>片源切片 → AI 换装与底片 → 文案裂变 → 数字人合成</small></span><span class="prod-entry-check">✓</span></button></div>
 <div id="prodMaterialHeading" class="prod-material-heading" hidden><strong id="prodMaterialTitle"></strong><label>归属分类 <select id="prodMaterialScope" aria-label="素材归属分类"><option value="all">全部素材</option><option value="unbound">未绑定 IP</option><option value="bound">已绑定 IP</option></select></label><button type="button" class="btn small" data-do="returnWorkflow">返回制作流程</button></div>
 <div id="prodEmpty" class="prod-hint">先创建IP，文案、图片和制作设置会分别保存。</div>
 <div id="prodWorkspace" hidden>
 <div id="prodMake" class="prod-make-layout">
 <section class="prod-compose-card"><h3 class="prod-card-heading"><span>▶</span> <b id="prodComposeTitle">图生数字人</b></h3>
 <section class="prod-compose-row"><h4><span>1</span> <b id="prodMediaTitle">图片</b></h4><div class="prod-photo-content"><div id="prodPreview"></div><div class="prod-photo-controls"><div class="prod-row" id="prodMediaButtons"><button class="btn small" data-do="pickPhoto">↥ 上传图片</button><button class="btn small" data-tab="images">▧ 从图片池选</button><button class="btn small" data-tab="slices">✂ 从视频切片选</button></div><p id="prodSelected" class="prod-hint"></p></div><input id="prodQuickVideo" type="file" accept="video/*" multiple aria-label="上传视频（可多选）" hidden><dialog id="prodVideoPicker" class="prod-video-picker"></dialog><input id="prodQuickImage" type="file" accept="image/png,image/jpeg" multiple aria-label="上传生成图片（可多选）" hidden></div></section>
 <section class="prod-compose-row"><h4><span>2</span> 声音</h4><div class="prod-step-content"><div class="prod-voice-picker"><label class="prod-resource-select"><span class="sr-only">选择声音</span><select id="prodVoice" aria-label="选择声音"></select></label><button type="button" class="btn small" data-do="openVoiceBinding">关联超级编导声音</button></div><p id="prodVoiceBindingHint" class="prod-hint"></p><div id="prodVoicePreview"></div></div></section>
 <section class="prod-compose-row"><h4><span>3</span> 文案</h4><div class="prod-step-content"><div class="prod-row"><button class="btn small" data-tab="copies">▤ 从文案池选 / 多选</button><button class="btn small" data-do="addCopy">▱ 存入文案池</button></div>
 <div id="prodBatchSelection" class="prod-hint" hidden></div><button class="btn small" data-do="clearBatch" hidden>改用当前文案</button>
 <div class="prod-text-box" id="prodSingleText"><textarea id="prodText" rows="4" maxlength="${PRODUCTION_SCRIPT_MAX_LENGTH}" aria-label="口播文案" placeholder="输入口播文案，或从文案池选择多篇"></textarea><span id="prodTextCount">0 / ${PRODUCTION_SCRIPT_MAX_LENGTH}</span></div>
 <div id="prodBatchTexts" class="prod-batch-texts" hidden></div>
 <details id="prodSceneVariant" class="pb-details" hidden><summary>从原视频口播裂变新文案（可选，结果进文案池后在上面多选）</summary><div id="prodCopyVariant"></div></details>
 <details class="prod-more"><summary>文案管理</summary><label>标题<input id="prodTitle" maxlength="255" placeholder="可选，留空自动取文案开头"></label><label>分类<input id="prodCopyCategory" maxlength="80" placeholder="可选"></label><div class="prod-row"><button class="btn small" data-do="updateCopy">更新所选文案</button><button class="btn small" data-do="save">保存本次设置</button><button class="btn small" data-do="reload">重新读取</button></div></details>
 <div hidden><input id="prodSpeed" value="1"><select id="prodRatio"><option value="9:16">竖屏</option></select><select id="prodSubtitle"><option value="clean">简洁字幕</option><option value="classic">经典白字</option><option value="focus">重点强调</option></select></div>
 </div></section>
 <section id="prodPairRow" class="prod-compose-row" hidden><h4><span>4</span> 配对</h4><div class="prod-step-content" id="prodPairs"></div></section>
 <div class="prod-footer"><button type="button" class="btn" data-do="localIPAnimation">本地 IP 文案动画（康英）</button><button class="btn primary" data-do="generate">生成数字人视频</button><small id="prodBatchHint">一张图片＋一个声音＋一篇文案，生成一条视频。</small></div>
 </section>
 <aside class="prod-make-aside">
 <section class="prod-info-card"><h3 class="prod-card-heading"><span>▱</span> 当前配置</h3><div class="prod-config-content"><div id="prodConfigPreview"></div><dl><div><dt>♩ 声音</dt><dd id="prodConfigVoice">未选择</dd></div><div><dt>▤ 文案</dt><dd id="prodConfigCopy">0 字</dd></div><div><dt>▣ 画幅</dt><dd id="prodConfigRatio">9:16 竖屏</dd></div></dl></div></section>
 <section class="prod-info-card"><h3 class="prod-card-heading"><span>ϟ</span> 快捷素材入口</h3><div class="prod-quick-assets"><button data-tab="images"><span>▧</span><strong>图片库</strong><b>›</b></button><button data-tab="copies"><span>▤</span><strong>文案库</strong><b>›</b></button><button data-tab="resources"><span>♩</span><strong>声音库</strong><b>›</b></button></div></section>
 <section class="prod-info-card"><h3 class="prod-card-heading"><span>☼</span> 生成提示</h3><ul class="prod-make-tips"><li>选择清晰、正面、光线充足的人像图片。</li><li>文案简洁、口语化，适合自然朗读。</li><li>素材库统一保留未绑定内容；用于生产前再绑定到当前 IP。</li></ul></section>
 </aside></div>
 <section id="prodResults" class="prod-results-panel"><div class="prod-results-heading"><h3 class="prod-card-heading"><span>▶</span> <b id="prodResultsTitle">生成结果</b></h3><div class="prod-result-filters" aria-label="生成结果筛选"><button type="button" data-result-filter="all" class="active">全部</button><button type="button" data-result-filter="recent">最近24小时</button><button type="button" data-result-filter="success">已完成</button></div></div><section id="prodJobs" aria-live="polite"></section><p id="prodResultsEmpty" class="prod-hint" hidden>当前筛选下暂无生成结果。</p></section>
 <div id="prodSlices" hidden>
  <div id="prodWorkflowSteps" class="prod-workflow-steps" aria-label="二创操作步骤"></div>
  <div class="slice-toolbar">
   <div class="slice-stats" id="prodSliceStats">正在加载已下载视频与切片进度…</div>
   <div class="prod-row">
    <button class="btn small" data-do="uploadSliceVideo" style="background:#fff7ed;color:#c2410c;border-color:#fdba74">＋ 上传本地视频</button>
    <input id="prodSliceUploadFile" type="file" accept="video/*,.mp4,.mov,.m4v,.webm,.mkv" aria-label="上传本地视频到当前IP" hidden>
    <button type="button" class="btn small" data-do="pickPipelineVideo">＋ 从已下载视频选</button>
    <button class="btn small primary" data-slice-scope="current">仅看当前 IP</button>
    <button class="btn small" data-slice-scope="all">全部 IP 分组</button>
    <button class="btn small" data-do="refreshSlices">🔄 刷新切片状态</button>
   </div>
  </div>
  <div class="slice-layout">
   <aside class="slice-sidebar" id="prodSliceSidebar" aria-label="按IP分组的已下载视频"></aside>
   <div class="slice-center"><div class="slice-main" id="prodSliceMain" aria-live="polite"></div><div id="prodSliceCompose" class="prod-slice-compose"></div></div>
   <aside id="prodTaskOverview" class="prod-task-overview" aria-label="任务概览"></aside>
  </div>
  <div class="prod-step-footer" hidden><button type="button" class="btn" data-do="previousStep">上一步</button><span id="prodStepHint"></span><button type="button" class="btn primary" data-do="nextStep">下一步</button></div>
 </div>
 <div id="prodPool" hidden>
  <div class="prod-copy-selection-bar" role="region" aria-label="选中文案操作"><span id="prodPoolSelection" class="prod-hint">可多选，每篇生成一条视频（最多20篇）</span><button class="btn primary" data-do="useBatch" disabled>使用选中文案</button></div>
  <div class="pool-workspace">
   <section class="pool-left">
    <div class="copy-pool-heading"><h3>文案池</h3><button type="button" class="btn small primary" data-copy-new>＋ 新建文案</button></div>
    <input type="search" id="prodCopySearch" placeholder="搜索标题或关键词" aria-label="搜索文案">
    <div class="prod-row pool-subtabs"><button class="btn small" data-pool="copies">库内文案</button><button class="btn small" data-pool="sources">从监控文案导入当前 IP</button><span class="copy-origin-tabs" id="prodCopyOrigin" role="tablist" aria-label="文案来源">${COPY_ORIGIN_TABS.map(([k,l])=>`<button type="button" role="tab" data-copy-origin="${k}">${l}</button>`).join('')}</span><span id="prodPoolTotal" class="prod-hint" style="margin-left:auto"></span></div>
    <div id="prodPoolList" class="prod-list"></div>
   </section>
   <aside class="pool-right" id="prodWorkbench">
    <div class="copy-detail-heading"><strong>文案详情</strong><span id="copyDetailCount"></span></div>
    <div id="copyDetailIntro"></div>
    <div class="copy-detail-tabs" role="tablist" aria-label="文案详情"><button type="button" role="tab" data-copy-detail-tab="body">正文</button><button type="button" role="tab" data-copy-detail-tab="related">关联稿 <span id="copyRelatedCount"></span></button><button type="button" role="tab" data-copy-detail-tab="edit">洗稿 / 裂变</button></div>
    <section id="copyDetailBody"></section>
    <section id="copyDetailRelated" hidden><div class="copy-relations"></div></section>
    <section id="copyDetailEditor" hidden>
    <div class="wb-source-box">
     <div class="wb-source-top"><span>原始文案</span><input id="wbSourceTitle" maxlength="255" placeholder="原文标题（可选）"><span class="pl-pill purple wb-engine-pill">WorkBuddy</span></div>
     <textarea id="wbSourceText" rows="14" maxlength="20000" placeholder="从左侧点「洗稿」或「裂变」带入文案，也可直接粘贴口播稿（10～20000字）"></textarea>
    </div>
    <div class="wb-controls">
     <div class="wb-mode-tabs">
      <button type="button" class="wb-mode-tab active" data-wb-mode="wash">文案洗稿</button>
      <button type="button" class="wb-mode-tab" data-wb-mode="variant">风格裂变</button>
     </div>
     <div id="wbWashOpts" class="wb-opts">
      <span class="wb-opt-label">优化方向</span>
      <div class="wb-chips">
       <label class="wb-chip"><input type="checkbox" data-wb-dir="保留原意" checked> 保留原意</label>
       <label class="wb-chip"><input type="checkbox" data-wb-dir="去口头禅"> 去口头禅</label>
       <label class="wb-chip"><input type="checkbox" data-wb-dir="更顺口播" checked> 更顺口播</label>
       <label class="wb-chip"><input type="checkbox" data-wb-dir="缩短篇幅"> 缩短篇幅</label>
       <label class="wb-chip"><input type="checkbox" data-wb-dir="提升逻辑"> 提升逻辑</label>
       <label class="wb-chip"><input type="checkbox" data-wb-dir="更像老板讲话"> 更像老板讲话</label>
      </div>
     </div>
     <div id="wbVariantOpts" class="wb-opts" hidden>
      <span class="wb-opt-label">人设风格</span>
      <div class="wb-chips">
       <label class="wb-chip"><input type="radio" name="wbPersona" value="" checked> 标准稳重</label>
       <label class="wb-chip"><input type="radio" name="wbPersona" value="feisty_boss"> 女强人</label>
       <label class="wb-chip"><input type="radio" name="wbPersona" value="sharp_mentor"> 商业导师</label>
       <label class="wb-chip"><input type="radio" name="wbPersona" value="warm_story"> 故事感</label>
      </div>
     </div>
     <div class="wb-run-row">
      <button type="button" class="btn primary" data-wb-run="1">一键生成 1 版</button>
      <button type="button" class="btn" data-wb-run="3">批量 3 版</button>
      <button type="button" class="btn small" data-copy-save-source>保存原文入库</button>
      <span id="wbStatus" class="prod-hint" role="status"></span>
     </div>
     <p id="wbError" class="prod-error" role="alert" hidden></p>
    </div>
    <div id="wbResults" class="wb-results"></div>
    </section>
   </aside>
  </div>
 </div>
 <div id="prodImages" hidden><div class="prod-upload"><input id="prodImageFile" type="file" accept="image/png,image/jpeg" aria-label="上传图片"><input id="prodImageName" maxlength="255" placeholder="图片名称，如：白衬衫"><input id="prodImageCategory" maxlength="80" placeholder="分类，如：办公室"><select id="prodImageOwner" aria-label="新图片归属"></select><button class="btn small" data-do="upload">上传到图片库</button></div><p class="prod-hint">PNG/JPEG，单张最多12MB。上传默认进入“未归属 IP”独立分类；需要归入某个 IP 时，请明确选择归属。</p><div class="prod-row"><input id="prodImageQuery" placeholder="搜索图片名称"><input id="prodImageFilter" placeholder="分类（精确匹配）"><button class="btn small" data-do="filterImages">筛选</button><button class="btn small" data-do="resetImages">重置</button><button class="btn small" data-do="clearImage">清除本次图片选择</button></div><div id="prodImageSel" class="prod-img-sel"></div><div id="prodImageList" class="prod-grid"></div></div>
 <div id="prodResources" hidden><div class="prod-row"><label>当前 IP 的超级编导团队号 <input id="prodTeam" inputmode="numeric" placeholder="输入团队号" maxlength="20"></label><button class="btn small" data-do="sync">核验并同步音色 / 形象</button><input id="prodVoiceQuery" placeholder="搜索声音名称"><button class="btn small" data-do="filterVoices">筛选</button></div><p id="prodSyncState" class="prod-hint">同步到声音库后可按未绑定、已绑定或具体 IP 分类查看；实际生产只使用已绑定当前 IP 的声音。</p><details class="prod-voice-clone prod-voice-clone-library" open><summary>超级编导声音克隆 · 上传音频 / 视频直接克隆</summary><p id="prodLibCloneScope" class="prod-hint"></p><div class="prod-voice-clone-form"><label>声音名称<input data-clone-name maxlength="80" placeholder="例如：徐晶说专属声音"></label><label>人声素材<input data-clone-file type="file" accept="audio/*,video/*,.mp3,.wav,.m4a,.aac,.ogg,.mp4,.mov,.m4v"></label><button type="button" class="btn primary" data-do="startVoiceClone">上传并开始克隆</button></div><p class="prod-hint">自动截取音轨前 10–15 秒并转为单声道，不会分离背景音乐。素材至少 10 秒、最多 500MB；请使用背景干净的清晰人声，并确认拥有声音授权。超级编导克隆预计消耗 10 点算力，以平台实际扣费为准。克隆完成后自动绑定并选用到当前 IP。</p><p class="prod-hint prod-voice-clone-state" data-clone-state role="status"></p></details><div id="prodVoiceList" class="prod-list"></div><div hidden><div id="prodAvatarList" class="prod-grid"></div></div></div>
 <div id="prodPager" class="prod-pager" hidden><button class="btn small" data-do="prev">上一页</button><span id="prodPage"></span><button class="btn small" data-do="next">下一页</button></div>

 </div></fieldset>`;
 root.insertAdjacentHTML('beforeend',`<dialog id="prodInputDialog" aria-labelledby="prodInputTitle"><form method="dialog"><h2 id="prodInputTitle"></h2><p id="prodInputHelp" class="prod-hint" hidden></p><label id="prodInputLabel">内容<input id="prodInputValue" maxlength="80" style="width:100%"></label><div class="dialog-footer"><button class="btn" value="cancel" formnovalidate>取消</button><button class="btn primary" id="prodInputConfirm" value="ok">确定</button></div></form></dialog><dialog id="prodSliceZoomDialog"><form method="dialog" style="display:grid;gap:10px"><div class="prod-row" style="justify-content:space-between"><strong id="prodSliceZoomTitle">切片预览</strong><button class="btn small" value="close">关闭</button></div><img id="prodSliceZoomImg" src="" alt="切片大图"></form></dialog><dialog id="prodVoiceBindingDialog" aria-labelledby="prodVoiceBindingTitle"><div class="prod-voice-binding-head"><div><span>SUPER DIRECTOR</span><h2 id="prodVoiceBindingTitle">关联超级编导声音</h2></div><button type="button" class="btn small" data-do="closeVoiceBinding" aria-label="关闭声音关联">关闭</button></div><p id="prodVoiceBindingScope" class="prod-hint"></p><div class="prod-voice-sync"><label>超级编导团队号<input id="prodVoiceBindingTeam" inputmode="numeric" maxlength="20" placeholder="输入当前 IP 对应的团队号"></label><button type="button" class="btn primary" data-do="syncVoiceBinding">核验并同步已有声音</button></div><p id="prodVoiceBindingState" class="prod-hint"></p><div id="prodVoiceBindingList" class="prod-voice-binding-list"></div><details class="prod-voice-clone"><summary>没有目标声音？上传音频 / 视频克隆</summary><div class="prod-voice-clone-form"><label>声音名称<input id="prodVoiceCloneName" data-clone-name maxlength="80" placeholder="例如：徐晶说专属声音"></label><label>人声素材<input id="prodVoiceCloneFile" data-clone-file type="file" accept="audio/*,video/*,.mp3,.wav,.m4a,.aac,.ogg,.mp4,.mov,.m4v"></label><button type="button" class="btn primary" data-do="startVoiceClone">上传并开始克隆</button></div><p class="prod-hint">自动截取音轨前 10–15 秒并转为单声道，不会分离背景音乐。素材至少 10 秒、最多 500MB；请使用背景干净的清晰人声，并确认拥有声音授权。超级编导克隆预计消耗 10 点算力，以平台实际扣费为准。</p><p id="prodVoiceCloneState" class="prod-hint prod-voice-clone-state" data-clone-state role="status"></p></details><div class="dialog-footer"><button type="button" class="btn" data-do="openVoiceLibrary">打开完整声音库</button><button type="button" class="btn" data-do="closeVoiceBinding">完成</button></div></dialog>`);
 function ask(title,value='',confirmation=false,help=''){const dialog=$p('#prodInputDialog');$p('#prodInputTitle').textContent=title;$p('#prodInputValue').value=value;$p('#prodInputLabel').hidden=confirmation;$p('#prodInputHelp').textContent=help;$p('#prodInputHelp').hidden=!help;$p('#prodInputConfirm').textContent=confirmation?'确认':'确定';$p('#prodInputConfirm').classList.toggle('danger',confirmation);dialog.returnValue='cancel';return new Promise(resolve=>{dialog.onclose=()=>resolve(dialog.returnValue==='ok'?(confirmation?'':$p('#prodInputValue').value):null);dialog.showModal();if(!confirmation)$p('#prodInputValue').focus();});}
 const error=message=>{const e=$p('.prod-error');e.textContent=message||'';e.hidden=!message;};
 function saved(){ $p('#prodSaved').textContent=session.dirty?'有未保存修改':session.id?'已保存 · '+(session.workspace.draft.revision>0?new Date(session.workspace.draft.updated_at).toLocaleString('zh-CN'):'新草稿'):'尚未选择IP';if(session.backupError)$p('#prodSaved').textContent+=' · 浏览器备份失败，请保存后再关闭'; }
 async function run(fn){if(busy)return;busy=true;error('');$p('.prod-fieldset').disabled=true;try{await fn();}catch(e){error(e.message);toast(e.message,true);}finally{busy=false;$p('.prod-fieldset').disabled=false;$p('#prodIP').value=String(session.id||'');saved();}}
 function ipOptions(){
  $p('#prodIP').innerHTML='<option value="">选择IP</option>'+ips.map(i=>`<option value="${i.id}">${esc(i.name)}</option>`).join('');$p('#prodIP').value=String(session.id||'');
  renderMaterialScope();
  const owner=$p('#prodImageOwner');if(owner){const previous=owner.value;owner.innerHTML='<option value="0">未归属 IP（独立分类）</option>'+ips.map(i=>`<option value="${i.id}">${esc(i.name)}</option>`).join('');owner.value=previous||'0';}
  const remove=$p('[data-do=deleteIP]');if(remove)remove.disabled=!session.id;
 }
 function renderMaterialScope(){
  const select=$p('#prodMaterialScope');if(!select)return;
  if(tab==='images'){
   select.innerHTML=`<option value="current">当前 IP · ${esc(session.workspace?.ip?.name||'尚未选择')}</option><option value="unbound">未归属 IP（独立分类）</option><option value="all">全部图片</option>`+ips.map(i=>`<option value="ip:${i.id}">${esc(i.name)}</option>`).join('');
   select.value=imageScope;
  }else{
   select.innerHTML='<option value="all">全部素材</option><option value="unbound">未绑定 IP</option><option value="bound">已绑定 IP</option>'+ips.map(i=>`<option value="ip:${i.id}">${esc(i.name)}</option>`).join('');select.value=materialScope;
  }
 }
 function scopeParams(q=new URLSearchParams()){
  const scope=tab==='images'?(imageScope==='current'?(session.id?`ip:${session.id}`:'unbound'):imageScope):materialScope;
  if(scope.startsWith('ip:')){q.set('scope','ip');q.set('ip_id',scope.slice(3));}
  else q.set('scope',scope||'all');
  return q;
 }
 function ipName(id){return id?ips.find(i=>i.id===Number(id))?.name||`IP #${id}`:'未绑定 IP';}
 function bindingOptions(selected){return '<option value="0">未绑定 IP</option>'+ips.map(i=>`<option value="${i.id}" ${Number(selected)===i.id?'selected':''}>${esc(i.name)}</option>`).join('');}
 const mediaURL=v=>{try{const u=new URL(v);return u.protocol==='https:'&&!u.username&&!u.password?esc(u.href):'';}catch{return '';}};
 function assetOptions(kind,selected){return '<option value="0">尚未选择</option>'+session.workspace.assets.filter(a=>a.kind===kind).map(a=>`<option value="${a.id}" ${!a.available?'disabled':''} ${a.id===selected?'selected':''}>${esc(a.name)}${a.available?'':'（已不可用）'}</option>`).join('');}
 function batchSummary(){rememberCopies();const count=batchCopies.size,copies=Array.from(batchCopies,([id,c])=>({...c,id})),text=$p('#prodText'),single=$p('#prodSingleText'),panels=$p('#prodBatchTexts');$p('#prodBatchSelection').hidden=!count;$p('#prodBatchSelection').textContent=count?`已选 ${count} 篇：${copies.map(c=>c.title).join('、')}`:'';$p('[data-do=clearBatch]').hidden=!count;single.hidden=!!count;panels.hidden=!count;panels.innerHTML=count?selectedProductionCopyFields(copies).map(c=>`<article class="prod-batch-text"><header><strong>文案 ${c.index} · ${esc(c.title)}</strong><span class="prod-batch-text-tools"><span data-batch-count="${copies[c.index-1].id}">${c.length} / ${PRODUCTION_SCRIPT_MAX_LENGTH}</span><button type="button" class="btn small prod-batch-remove" data-remove-batch-copy="${copies[c.index-1].id}" title="不用这篇，移出本次选择（文案库里仍保留）">✕ 移出</button></span></header><textarea rows="8" data-edit-batch-copy="${copies[c.index-1].id}" aria-label="已选文案 ${c.index}：${esc(c.title)}">${esc(c.body)}</textarea><button type="button" class="btn small" data-save-batch-copy="${copies[c.index-1].id}">${copies[c.index-1].dirty?'保存修改':'已保存'}</button></article>`).join(''):'';if(!count)text.value=session.workspace?.draft?.text||'';$p('#prodPoolSelection').textContent=count?`已选 ${count} / 20 篇${memoryWarning?'':' · 已记住选择'}`:'勾选文案后，在这里确认';$p('[data-do=useBatch]').disabled=!count;$p('[data-do=generate]').textContent=count?`批量生成 ${count} 条视频`:'生成数字人视频';$p('#prodBatchHint').textContent=count?'可直接修改每篇文案，保存后同步文案库；生成前自动保存修改。统一使用上面的图片和声音。':'一张图片＋一个声音＋一篇文案，生成一条视频。';updateMakeSummary();renderPairs();}
 function photoCopies(){if(batchCopies.size)return Array.from(batchCopies,([id,copy])=>({id,title:copy.title}));const d=session.workspace.draft;return [{id:0,title:(d.title||d.text||'').trim().slice(0,24)||'当前文案'}];}
 function videoMake(){return workflow==='direct';}
 function sceneMake(){return workflow==='slices';}
 function media(){return sceneMake()?clips:videoMake()?vids:photo;}
 function loadMedia(){const d=session.workspace.draft;if(!photo||photo.ip!==session.id){photo=PhotoBatch.load(session.id,d.image_id);photo.ip=session.id;}if(!vids||vids.ip!==session.id){vids=PhotoBatch.load(session.id,rememberedDirectVideo(session.id),'v');vids.ip=session.id;}const sv=Number(selectedSliceVideoId)||0;if(!clips||clips.ip!==session.id||clips.video!==sv){clips=PhotoBatch.load(`${session.id}:${sv}`,'','c');clips.ip=session.id;clips.video=sv;}}
 function photoSync(){if(vids&&session.id)PhotoBatch.save(session.id,vids);if(clips&&clips.video)PhotoBatch.save(`${clips.ip}:${clips.video}`,clips);if(!photo||!session.id)return;PhotoBatch.save(session.id,photo);const first=photo.images[0]||0;if(session.workspace.draft.image_id!==first)session.change({image_id:first,avatar_id:0});}
 function photoPairs(){if(sceneMake())return clips&&clips.images.length?PhotoBatch.plan(clips.images,photoCopies(),clips.mode,clips.custom):[];if(videoMake())return vids&&vids.images.length?PhotoBatch.plan(vids.images,photoCopies(),vids.mode,vids.custom):[];return photo&&photo.images.length>1?PhotoBatch.plan(photo.images,photoCopies(),photo.mode,photo.custom):null;}
 function renderPairs(){const row=$p('#prodPairRow');const st=media();if(!row||!st)return;const multi=st.images.length>1;row.hidden=!multi;if(multi)$p('#prodPairs').innerHTML=PhotoBatch.matrixHTML(st,photoCopies());const pairs=photoPairs();if(pairs){$p('[data-do=generate]').textContent=`批量生成 ${pairs.length} 条视频`;$p('[data-do=generate]').disabled=!pairs.length||pairs.length>PhotoBatch.MAX_PAIRS;$p('#prodBatchHint').textContent=(videoMake()||sceneMake())?`${st.images.length} 条${sceneMake()?' AI ':''}视频 × ${photoCopies().length} 篇文案${multi?'，按上面的配对表生成':''}；用视频里的人物形象口播，声音统一使用第2步所选。`:`${st.images.length} 张图 × ${photoCopies().length} 篇文案，按上面的配对表生成；声音统一使用第2步所选。`;}else $p('[data-do=generate]').disabled=false;}
 function updateMakeSummary(){
  if(!session.workspace)return;const d=session.workspace.draft,voice=session.workspace.assets.find(a=>a.id===d.voice_id),count=Array.from(d.text||'').length;
  const clip=sceneMake()&&clips?clips.images[0]||'':'',vid=videoMake()&&vids?vids.images[0]||0:0,preview=$p('#prodConfigPreview'),key=sceneMake()?'c'+clip:videoMake()?'v'+vid:String(d.image_id||0);if(preview.dataset.image!==key){preview.dataset.image=key;preview.innerHTML=sceneMake()?(clip?`<img src="/api/v1/production/ips/${session.id}/scene-videos/${encodeURIComponent(clip)}/poster" alt="当前配置 AI 视频">`:'<span>待选 AI 视频</span>'):videoMake()?(vid?`<img src="${PhotoBatch.isSd(vid)?`/api/v1/production/assets/${vid.slice(2)}/cover`:`/api/v1/videos/${vid}/media/poster`}" alt="当前配置视频">`:'<span>待选视频</span>'):d.image_id?`<img src="/api/v1/production/assets/${d.image_id}/file" alt="当前配置图片">`:'<span>待选图片</span>';}
  $p('#prodConfigVoice').textContent=voice?.name||'未选择声音';$p('#prodConfigCopy').textContent=batchCopies.size?`已选 ${batchCopies.size} 篇`:`${count} 字`;$p('#prodConfigRatio').textContent=(d.ratio||'9:16')+' 竖屏';$p('#prodTextCount').textContent=`${count} / ${PRODUCTION_SCRIPT_MAX_LENGTH}`;$p('#prodTextCount').hidden=false;
 }
 function preview(){const d=session.workspace.draft,voice=session.workspace.assets.find(a=>a.id===d.voice_id);
 loadMedia();const vm=videoMake(),sm=sceneMake();$p('#prodComposeTitle').textContent=sm?'STEP 04 · AI 视频生数字人':vm?'视频生数字人':'图生数字人';$p('#prodMediaTitle').textContent=sm?'AI 视频':vm?'视频':'图片';$p('#prodSceneVariant').hidden=!sm;
 const btns=$p('#prodMediaButtons'),sig=sm?'c':vm?'v':'p';if(btns.dataset.mode!==sig){btns.dataset.mode=sig;btns.innerHTML=sm?'<button class="btn small" data-do="pickClip">▶ 从本片 AI 视频选</button><button class="btn small" data-do="scrollSceneGen">↑ 去上方生成 AI 视频</button>':vm?'<button class="btn small" data-do="pickVideo">↥ 上传视频</button><button class="btn small" data-do="pickUploadedVideo">▶ 从已上传视频选</button><button class="btn small" data-do="pickSuperdirVideo">☁ 从超级编导选视频</button>':'<button class="btn small" data-do="pickPhoto">↥ 上传图片</button><button class="btn small" data-tab="images">▧ 从图片池选</button><button class="btn small" data-tab="slices">✂ 从视频切片选</button>';}
 $p('#prodPreview').innerHTML=PhotoBatch.stripHTML(media());$p('.prod-photo-content').classList.add('pp-multi');
 if(sm)$p('#prodSelected').textContent=!clips.video?'请先在上方选择片源视频。':clips.images.length>1?`已选 ${clips.images.length} 条 AI 视频，可在第4步配对文案；悬停缩略图可调整顺序或移除。`:clips.images.length?'可继续添加本片生成的 AI 视频（最多6条），多条可与多篇文案配对批量生成。':'在上方 STEP 03 生成 AI 视频后，点「从本片 AI 视频选」加入（可多选）。';
 else if(vm)$p('#prodSelected').textContent=vids.images.length>1?`已选 ${vids.images.length} 条视频，可在第4步配对文案；悬停缩略图可调整顺序或移除。`:vids.images.length?'可继续添加视频（最多6条），多条视频可与多篇文案配对批量生成。':'上传人物口播视频（可多选），或从已上传视频 / 超级编导已建好的视频形象中选择。';
 else $p('#prodSelected').textContent=photo.images.length>1?`已选 ${photo.images.length} 张图片，可在第4步配对文案；悬停缩略图可调整顺序或移除。`:photo.images.length?'可继续添加图片（最多6张），多图时可与多篇文案配对批量生成。':'选择人物图片，可一次上传多张，也可从图片池/视频切片中选取。';
 const audio=mediaURL(voice?.preview_url);$p('#prodVoicePreview').innerHTML=audio?`<audio controls preload="none" aria-label="试听声音" src="${audio}" referrerpolicy="no-referrer"></audio>`:'';batchSummary();}
 function renderVoiceBinding(){
  const w=session.workspace;if(!w)return;const voices=w.assets.filter(a=>a.kind==='voice'),selected=w.draft.voice_id;
  $p('#prodVoiceBindingTitle').textContent=`关联超级编导声音 · ${w.ip.name}`;
  $p('#prodVoiceBindingScope').textContent='这里只显示当前 IP 对应团队的声音；不同 IP 的声音不会混用。同步只读取超级编导已有音色，不会发起付费生成。';
  $p('#prodVoiceBindingTeam').value=w.ip.team_no||$p('#prodVoiceBindingTeam').value||'';
  $p('#prodVoiceBindingState').textContent=w.ip.synced_at?`上次核验成功：${new Date(w.ip.synced_at).toLocaleString('zh-CN')} · 已关联 ${voices.length} 个声音`:'尚未核验团队。填写当前 IP 对应的团队号后同步已有声音。';
  $p('#prodVoiceBindingList').innerHTML=voices.map(a=>{const audio=mediaURL(a.preview_url);return `<article class="prod-voice-binding-item ${selected===a.id?'selected':''}"><div><strong>${esc(a.name||'未命名声音')}</strong><small>超级编导声音 ID ${a.remote_id} · ${a.available?'可用':'已不可用'}</small></div>${audio?`<audio controls preload="none" src="${audio}" aria-label="试听 ${esc(a.name||'声音')}" referrerpolicy="no-referrer"></audio>`:''}<button type="button" class="btn small ${selected===a.id?'primary':''}" data-bind-superdir-voice="${a.id}" ${!a.available?'disabled':''}>${selected===a.id?'已绑定并选用':'绑定并选用'}</button></article>`;}).join('')||'<div class="prod-voice-binding-empty"><strong>还没有可选声音</strong><p>先核验并同步当前团队，超级编导账号里已有的声音会出现在这里。</p></div>';
 }
 function renderDraft(){restoreCopies();const w=session.workspace,d=w.draft,voiceID=preferredProductionVoice(w.assets,d.voice_id,rememberedVoice(w.ip.id)),restored=!!voiceID&&voiceID!==Number(d.voice_id);if(voiceID){rememberVoice(voiceID);if(restored){session.change({voice_id:voiceID});session.save().then(saved).catch(showGenerationError);}}$p('#prodEmpty').hidden=true;$p('#prodWorkspace').hidden=false;$p('#prodTitle').value=d.title;$p('#prodText').value=d.text;$p('#prodCopyCategory').value=w.copy_category||'';$p('#prodSpeed').value=d.speed;$p('#prodRatio').value='9:16';$p('#prodSubtitle').value=d.subtitle;$p('#prodVoice').innerHTML=assetOptions('voice',voiceID);$p('#prodVoiceBindingHint').textContent=w.assets.some(a=>a.kind==='voice'&&a.available)?restored?'已自动恢复当前 IP 最近使用的声音。':'下拉框显示已关联当前 IP 的超级编导声音。':'暂无声音，请先关联超级编导已有声音。';$p('#prodTeam').value=w.ip.team_no||'';preview();saved();renderResources();renderVoiceBinding();$p('#prodJobs').innerHTML='';$p('#prodJobs').dataset.signature='';generationJobs=[];resultFilter='all';filterResults();loadJobs().catch(showGenerationError);}
 function renderResources(){const w=session.workspace,d=w.draft;$p('#prodSyncState').textContent=w.ip.synced_at?`上次核验成功：${new Date(w.ip.synced_at).toLocaleString('zh-CN')}。这是上次核验状态；再次同步会重新检查登录与团队权限。`:'使用本机已登录的超级编导，只读同步，不发起生成任务。';
 $p('#prodVoiceList').innerHTML='<strong>已有音色</strong>'+w.assets.filter(a=>a.kind==='voice').map(a=>`<div class="prod-copy"><div class="prod-row"><small>${esc(a.name)} · ${a.available?'可用':'已不可用'} · ID ${a.remote_id}</small><button class="btn small" data-voice="${a.id}" ${!a.available?'disabled':''}>${d.voice_id===a.id?'已选音色':'选择'}</button></div></div>`).join('');
 $p('#prodAvatarList').innerHTML=w.assets.filter(a=>a.kind==='avatar').map(a=>`<button class="prod-card ${d.avatar_id===a.id?'selected':''}" data-avatar="${a.id}" ${!a.available?'disabled':''}>${mediaURL(a.url)?`<img src="${mediaURL(a.url)}" alt="" loading="lazy" referrerpolicy="no-referrer">`:''}<span>${esc(a.name)} · ${a.remote_id}</span><span>${!a.available?'不可用':d.avatar_id===a.id?'已选形象':'选择形象'}</span></button>`).join('')||'<p class="prod-hint">同步后显示这个IP的已有形象。</p>';}
 let total=0;
 let wbState={mode:'wash',copyId:0,job:null,checked:new Set(),timer:null};
 function setWbMode(m){
  wbState.mode=m==='variant'?'variant':'wash';
  root.querySelectorAll('[data-wb-mode]').forEach(b=>b.classList.toggle('active',b.dataset.wbMode===wbState.mode));
  $p('#wbWashOpts').hidden=wbState.mode!=='wash';
  $p('#wbVariantOpts').hidden=wbState.mode!=='variant';
 }
 function renderWorkbench(j){
  wbState.job=j||null;
  const st=$p('#wbStatus'),err=$p('#wbError'),res=$p('#wbResults');
  if(!st||!err||!res)return;
  const running=j?.status==='generating';
  root.querySelectorAll('[data-wb-run]').forEach(b=>b.disabled=running);
  const stMap={not_started:'',generating:'⏳ 正在调用 WorkBuddy CLI 生成中（约15~40秒）…',success:`✅ 已生成 ${j?.variants?.length||0} 个版本，勾选后放入文案库`,error:'生成失败',interrupted:'任务已中断，请重新生成'};
  st.textContent=stMap[j?.status]||'';
  err.hidden=!(j?.error);
  err.textContent=j?.error||'';
  const variants=j?.variants||[];
  if(!variants.length){
   res.innerHTML=running?'<div class="wb-empty">AI 正在生成，请稍候…</div>':'<div class="wb-empty">确认原文后，选择洗稿或裂变并点生成。</div>';
   return;
  }
  const unsavedCount=variants.filter((v,i)=>!v.copy_id&&wbState.checked.has(i)).length;
  res.innerHTML=`
   <div class="wb-results-head">
    <strong>生成结果（${variants.length} 版）</strong>
    <button type="button" class="btn small primary" data-wb-save-checked ${unsavedCount?'':'disabled'}>📥 选中项放入文案库${unsavedCount?`（${unsavedCount}）`:''}</button>
   </div>
   ${j.framework?`<details class="wb-framework"><summary>结构拆解 / 洗稿思路</summary><p>${esc(j.framework)}</p></details>`:''}
   ${variants.map((v,i)=>`<article class="wb-result-card ${v.copy_id?'is-saved':''}">
    <div class="wb-result-top">
     <label class="wb-result-chk"><input type="checkbox" data-wb-check="${i}" ${wbState.checked.has(i)?'checked':''} ${v.copy_id?'disabled':''}> <strong>${esc(v.title||`版本 ${i+1}`)}</strong></label>
     ${v.copy_id?'<span class="pl-pill ok">✓ 已在文案库</span>':''}
    </div>
    <p class="wb-result-body">${esc(v.body)}</p>
    <div class="wb-result-actions">
     <button type="button" class="btn small primary" data-wb-save="${i}" ${v.copy_id?'disabled':''}>${v.copy_id?'✓ 已放入文案库':'📥 放入文案库'}</button>
     <button type="button" class="btn small" data-wb-copy="${i}">📋 复制</button>
     <button type="button" class="btn small" data-wb-use="${i}">▶ 使用文案</button>
    </div>
   </article>`).join('')}`;
 }
 async function loadWorkbench(ip){
  clearTimeout(wbState.timer);
  if(!ip)return;
  const j=await request(`/ips/${ip}/copy-workbench`);
  if(ip!==session.id||tab!=='copies')return;
  if(j.source_text&&!$p('#wbSourceText').value.trim()){
   $p('#wbSourceTitle').value=j.source_title||'';
   $p('#wbSourceText').value=j.source_text;
   wbState.copyId=j.source_copy_id||0;
  }
  renderWorkbench(j);
  if(j.status==='generating'){
   wbState.timer=setTimeout(()=>loadWorkbench(ip).catch(()=>{}),1800);
  }
 }
 async function pickWorkbenchCopy(copyId,mode){
  const c=(root._copies||[]).find(x=>x.id===Number(copyId));
  if(!c)return;
  detailCopyId=c.id;copyDetailTab='edit';
  wbState.copyId=c.id;
  $p('#wbSourceTitle').value=c.title||'';
  $p('#wbSourceText').value=c.body||'';
  setWbMode(mode);
  updateCopyCardState();renderCopyDetail();
 }
 async function runWorkbench(count){
  const text=($p('#wbSourceText').value||'').trim();
  if(Array.from(text).length<10)throw Error('请先选择左侧文案或输入至少 10 个字的口播内容');
  const dirs=[...root.querySelectorAll('[data-wb-dir]:checked')].map(el=>el.dataset.wbDir);
  const persona=root.querySelector('input[name="wbPersona"]:checked')?.value||'';
  wbState.checked.clear();
  const j=await request(`/ips/${session.id}/copy-workbench`,'POST',{
   copy_id:wbState.copyId||0,
   title:($p('#wbSourceTitle').value||'').trim(),
   text,
   mode:wbState.mode,
   directions:dirs,
   persona,
   count:Number(count)||3
  });
  if(j.status==='generating')wbState.checked=new Set(Array.from({length:Number(count)||3},(_,i)=>i));
  renderWorkbench(j);
  clearTimeout(wbState.timer);
  wbState.timer=setTimeout(()=>loadWorkbench(session.id).catch(()=>{}),1800);
 }
 async function saveWorkbenchVariant(idx){
  const cat=wbState.mode==='wash'?'AI洗稿':'文案裂变';
  const j=await request(`/ips/${session.id}/copy-workbench/copies/${idx}`,'POST',{category:cat});
  wbState.checked.delete(idx);
  renderWorkbench(j);
  poolSignature='';
  await loadPool();
  toast(`已放入文案库，归属「${session.workspace?.ip?.name||'当前 IP'}」`);
 }
 async function saveCheckedWorkbenchVariants(){
  const indices=[...wbState.checked].filter(i=>!(wbState.job?.variants?.[i]?.copy_id));
  if(!indices.length)throw Error('请先勾选尚未入库的生成版本');
  const cat=wbState.mode==='wash'?'AI洗稿':'文案裂变';
  let j=wbState.job;
  for(const idx of indices){
   j=await request(`/ips/${session.id}/copy-workbench/copies/${idx}`,'POST',{category:cat});
   wbState.checked.delete(idx);
  }
  renderWorkbench(j);
  poolSignature='';
  await loadPool();
  toast(`已批量放入文案库 ${indices.length} 篇，归属「${session.workspace?.ip?.name||'当前 IP'}」`);
 }
 async function useWorkbenchVariant(idx){
  let j=wbState.job;
  let v=j?.variants?.[idx];
  if(!v)return;
  if(!v.copy_id){
   const cat=j.mode==='wash'?'AI洗稿':'文案裂变';
   j=await request(`/ips/${session.id}/copy-workbench/copies/${idx}`,'POST',{category:cat});
   renderWorkbench(j);
   v=j.variants[idx];
  }
  await chooseCopy({id:v.copy_id,ip_id:session.id,title:v.title,body:v.body,category:j.mode==='wash'?'AI洗稿':'文案裂变'});
 }
 function pager(n,pageSize=PRODUCTION_MATERIAL_PAGE_SIZE){total=n;pageSize=Number(pageSize)||PRODUCTION_MATERIAL_PAGE_SIZE;pageLimit=pageSize;$p('#prodPager').hidden=!['copies','images','resources'].includes(tab);$p('#prodPage').textContent=`第 ${page} / ${Math.max(1,Math.ceil(n/pageSize))} 页 · ${n} 项`;$p('[data-do=prev]').disabled=page<=1;$p('[data-do=next]').disabled=page*pageSize>=n;}
 function copyDetailActions(c){
  const current=!!session.id&&c.ip_id===session.id,unbound=c.ip_id===0,bindOnUse=unbound&&isVariantCopy(c);
  return `<button class="btn small" data-copy="${c.id}" ${!session.id||(!unbound&&!current)?'disabled':''}>▶ ${!session.id?'先创建 IP':!unbound&&!current?'切换 IP':bindOnUse||current?'使用文案':'绑定并使用'}</button><button class="btn small" data-wb-pick="${c.id}:wash" ${!session.id?'disabled':''}>✎ 洗稿</button><button class="btn small primary" data-wb-pick="${c.id}:variant" ${!session.id?'disabled':''}>▱ 裂变</button>${c.derived_count?`<button class="btn small" data-copy-rel="${c.id}">关联文案（${c.derived_count}）</button>`:''}`;
 }
 function copyListExcerpt(body,limit=42){
  const text=String(body||'').trim().replace(/\s+/g,' ');
  return text.length>limit?`${text.slice(0,limit)}…`:text;
 }
 function copyListTime(value){
  if(!value)return '';
  const d=new Date(value);if(Number.isNaN(d.getTime()))return '';
  return d.toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false});
 }
 function libraryCopyCard(c){
  const current=!!session.id&&c.ip_id===session.id,active=detailCopyId===c.id,when=copyListTime(c.created_at||c.updated_at);
  return `<article class="copy-library-card ${active?'is-selected':''}">
   <header><input aria-label="选择文案 ${esc(c.title||'未命名文案')}" type="checkbox" data-batch-copy="${c.id}" ${batchCopies.has(c.id)?'checked':''} ${!current?'disabled title="绑定到当前 IP 后才可批量生成"':''}><button type="button" class="copy-card-title" data-copy-open="${c.id}">${esc(c.title||'未命名文案')}</button></header>
   <p class="copy-library-excerpt">${esc(copyListExcerpt(c.body))}</p>
   <div class="copy-card-bottom"><div class="copy-library-tags"><span class="copy-origin-tag">${isVariantCopy(c)?'裂变稿':'原稿'}</span><span>${esc(c.category||platLabel(c.platform))}</span>${c.derived_count?`<span>${c.derived_count} 篇关联稿</span>`:''}${when?`<time datetime="${esc(c.created_at||c.updated_at)}">${esc(when)}</time>`:''}</div><div class="copy-card-actions"><button type="button" class="copy-delete-link" data-copy-delete="${c.id}">删除</button><button type="button" data-copy-open="${c.id}" class="copy-read-link">阅读全文 ›</button></div></div>
  </article>`;
 }
 async function deleteLibraryCopy(id){
  const c=(root._copies||[]).find(item=>item.id===Number(id));
  if(!c)throw Error('文案不存在或已刷新，请重试');
  if(!confirm(`删除文案「${c.title||'未命名文案'}」？删除后不可恢复。`))return;
  await request(`/library/copies/${c.id}`,'DELETE');
  batchCopies.delete(c.id);rememberCopies();
  if(detailCopyId===c.id)detailCopyId=0;
  if(session.workspace?.draft?.copy_id===c.id)session.change({copy_id:0});
  poolSignature='';await loadPool();toast('已删除文案');
 }
 function renderCopyDetail(){
  const c=(root._copies||[]).find(c=>c.id===detailCopyId);
  $p('#copyDetailCount').textContent=c?`${Array.from(c.body||'').length.toLocaleString()} 字`:'';
  const intro=$p('#copyDetailIntro'),introKey=JSON.stringify([c?.id,c?.title,c?.category,c?.platform,c?.source_copy_id]);
  if(intro.dataset.key!==introKey){intro.dataset.key=introKey;intro.innerHTML=c?`<h2>${esc(c.title||'未命名文案')}</h2><div class="copy-library-tags"><span class="copy-origin-tag">${isVariantCopy(c)?'裂变稿':'原稿'}</span>${platBadge(c.platform)}<span>文案 #${c.id}</span>${c.source_copy_id?`<span>源文案 #${c.source_copy_id}</span>`:''}<span>${esc(c.category||'未分类')}</span></div>`:'<h2>开始一篇新文案</h2>';}
  $p('#copyRelatedCount').textContent=c?.derived_count?`（${c.derived_count}）`:'';
  const bodyBox=$p('#copyDetailBody'),detailKey=JSON.stringify(c?[c.id,c.title,c.body,c.ip_id,c.derived_count,session.id]:null);
  if(bodyBox.dataset.key!==detailKey){const scroll=bodyBox.dataset.copyId===String(c?.id)?bodyBox.querySelector('.copy-detail-text')?.scrollTop||0:0;bodyBox.dataset.key=detailKey;bodyBox.dataset.copyId=String(c?.id);
  $p('#copyDetailBody').innerHTML=c?`<div class="copy-detail-text">${esc(c.body||'')}</div><footer class="copy-detail-actions">${copyDetailActions(c)}</footer>`:'<p class="prod-hint">从左侧选择文案，或新建一篇文案。</p>';
  const text=bodyBox.querySelector('.copy-detail-text');if(text)text.scrollTop=scroll;
  }
  showCopyDetailTab(copyDetailTab);
 }
 function showCopyDetailTab(value){
  copyDetailTab=value;
  for(const [key,id] of [['body','copyDetailBody'],['related','copyDetailRelated'],['edit','copyDetailEditor']])$p('#'+id).hidden=key!==value;
  const bench=$p('#prodWorkbench');if(bench)bench.dataset.detailTab=value;
  root.querySelectorAll('[data-copy-detail-tab]').forEach(b=>{const on=b.dataset.copyDetailTab===value;b.classList.toggle('active',on);b.setAttribute('aria-selected',String(on));});
 }
 function updateCopyCardState(){
  $p('#prodPoolList').querySelectorAll('.copy-library-card').forEach(card=>{
   const id=Number(card.querySelector('[data-copy-open]')?.dataset.copyOpen);
   card.classList.toggle('is-selected',id===detailCopyId);
   const checkbox=card.querySelector('[data-batch-copy]');if(checkbox)checkbox.checked=batchCopies.has(id);
  });
 }
 function openCopyDetail(id){
  if(!(root._copies||[]).some(c=>c.id===Number(id)))return;
  detailCopyId=Number(id);copyDetailTab='body';updateCopyCardState();renderCopyDetail();
 }
 function sizeCopyWorkspace(){
  if(tab!=='copies'||root.hidden)return;
  const workspace=$p('.pool-workspace');
  const bar=$p('.prod-copy-selection-bar');
  const top=workspace.getBoundingClientRect().top;
  const barH=Math.ceil(bar?.getBoundingClientRect().height||58);
  const available=Math.floor(window.innerHeight-top-barH-12);
  workspace.style.setProperty('--copy-workspace-height',Math.max(480,available)+'px');
 }
 window.addEventListener('resize',sizeCopyWorkspace);
 new ResizeObserver(()=>sizeCopyWorkspace()).observe($p('.prod-bar'));
 $p('.pool-workspace').after($p('.prod-copy-selection-bar'));
 async function toggleCopyRelations(copyId,button){
  const box=$p('#copyDetailRelated .copy-relations');
  if(!box)return;
  if(box.dataset.copyId!==String(copyId)){box.dataset.loaded='';box.dataset.copyId=String(copyId);}
  showCopyDetailTab('related');
  if(box.dataset.loaded==='1'){box.hidden=false;return;}
  button.disabled=true;button.setAttribute('aria-busy','true');box.innerHTML='<p>正在读取关联稿…</p>';box.hidden=false;
  try{
   const data=await request(`/library/copies/${copyId}/relations`);
   if(detailCopyId!==copyId)return;
   const rows=data?.derived||[];
   root._relatedCopies=root._relatedCopies||new Map();
   for(const c of rows)root._relatedCopies.set(c.id,c);
   box.innerHTML=rows.map(c=>{
    const current=!!session.id&&c.ip_id===session.id;
    return `<article><div><strong>${esc(c.title||'未命名文案')}</strong><span>文案 #${c.id} · ${esc(c.category||'未分类')} · ${esc(ipName(c.ip_id))}</span></div>${current?`<button class="btn small" data-related-copy="${c.id}">用于当前 IP</button>`:''}</article>`;
   }).join('')||'<p>还没有关联的 IP 文案。</p>';
   box.dataset.loaded='1';box.dataset.count=String(rows.length);box.hidden=false;
  }catch(e){box.innerHTML='<p>关联稿读取失败，请再次点击重试。</p>';throw e;}finally{button.disabled=false;button.removeAttribute('aria-busy');}
 }
 async function loadPool(){
  if(!session.id&&pool==='sources')pool='copies';
  clearTimeout(poolTimer);const ip=session.id,kind=pool,serial=++poolRequest;
  const q=new URLSearchParams({page});if(copyQuery&&kind==='copies')q.set('q',copyQuery);if(kind==='copies'&&copyOrigin!=='all')q.set('origin',copyOrigin);
  const data=kind==='sources'?await request(`/ips/${ip}/sources?${q}`):await request(`/library/copies?${scopeParams(q)}`);
  if(ip!==session.id||kind!==pool||serial!==poolRequest||tab!=='copies')return;
  const items=data?.items||[];pager(data?.total||0,data?.page_size);
  if(kind==='copies'&&detailCopyId!==-1&&!items.some(c=>c.id===detailCopyId))detailCopyId=items[0]?.id||0;
  const totalEl=$p('#prodPoolTotal');if(totalEl)totalEl.textContent=`共 ${data?.total||0} 条 · 已选 ${batchCopies.size} 条`;
  $p('#prodMaterialScope').disabled=pool==='sources';
  const signature=JSON.stringify([ip,kind,materialScope,copyOrigin,items]);if(signature!==poolSignature){poolSignature=signature;const list=$p('#prodPoolList'),scroll=list.scrollTop;list.innerHTML=items.map(c=>pool==='sources'?`<article class="prod-copy"><strong>${esc(c.title||'未命名视频')}</strong><div class="prod-row"><small>${platBadge(c.platform)} ${esc(c.account_name)}</small><button class="btn small" data-import="${c.video_id}">${c.added?'已入库 / 使用':'导入并使用'}</button></div></article>`:libraryCopyCard(c)).join('')||(pool==='sources'?'<p class="prod-hint">当前 IP 暂无可导入的已提取口播。</p>':(copyOrigin==='variant'?'<p class="prod-hint">当前分类下还没有裂变文案。可在原文案卡片上点「裂变」或「洗稿」生成。</p>':'<p class="prod-hint">当前归属分类下暂无文案。下载且提取成功的口播，即使未绑定 IP，也会保留在这里。</p>'));
 list.scrollTop=scroll;
 }
 root._copies=items;updateCopyCardState();renderCopyDetail();batchSummary();sizeCopyWorkspace();
 root.querySelector('[data-pool="sources"]').disabled=!session.id;
 root.querySelectorAll('[data-wb-run]').forEach(b=>b.disabled=!session.id);
 root.querySelectorAll('[data-pool]').forEach(b=>b.classList.toggle('primary',b.dataset.pool===pool));
 const originTabs=$p('#prodCopyOrigin');if(originTabs){originTabs.hidden=pool!=='copies';originTabs.querySelectorAll('[data-copy-origin]').forEach(b=>{const on=b.dataset.copyOrigin===copyOrigin;b.classList.toggle('active',on);b.setAttribute('aria-selected',String(on));});}
 if(!wbState.job||wbState.job.ip_id!==ip)loadWorkbench(ip).catch(()=>{});
  poolTimer=setTimeout(()=>{if(tab==='copies'&&!root.hidden)loadPool().catch(()=>{});},5000);
 }
 async function loadImages(){const q=scopeParams(new URLSearchParams({page,q:$p('#prodImageQuery').value,category:$p('#prodImageFilter').value,kind:'image'}));const data=await request(`/library/assets?${q}`);const items=data?.items||[],picked=new Set(photo?.images||[]);pager(data?.total||0,data?.page_size);imageTotal=data?.total||0;root._images=items;$p('#prodImageList').innerHTML=items.map(a=>`<div class="prod-img-item ${imageChecked.has(a.id)?'checked':''}"><label class="prod-img-check" title="勾选后可批量删除"><input type="checkbox" data-image-check="${a.id}" ${imageChecked.has(a.id)?'checked':''}></label><button class="prod-card ${picked.has(a.id)?'selected':''}" data-image="${a.id}" ${!session.id?'disabled':''}><img src="/api/v1/production/assets/${a.id}/file" alt="" loading="lazy"><span>${esc(a.name||'未命名图片')} · 用途：${esc(a.category||'未设用途分类')} · 归属：${esc(a.ip_id?ipName(a.ip_id):'未归属 IP')}</span><span>${!session.id?'先创建 IP 再选择':picked.has(a.id)?`已选 · 图${photo.images.indexOf(a.id)+1}`:a.ip_id===session.id?'加入本次图片':a.ip_id===0?'绑定当前 IP 并选择':'切到归属 IP 后选择'}</span></button><div class="prod-row"><label>归属 <select data-bind-asset="${a.id}">${bindingOptions(a.ip_id)}</select></label><button class="btn small" data-image-category="${a.id}">改分类</button><button class="btn small danger" data-image-delete="${a.id}">删除</button></div></div>`).join('')||'<p class="prod-hint">当前分类下还没有图片。未归属图片请切换到“未归属 IP（独立分类）”查看。</p>';renderImageSel();}
 function renderImageSel(){const el=$p('#prodImageSel');if(!el)return;const items=root._images||[],n=imageChecked.size,pageAll=items.length>0&&items.every(a=>imageChecked.has(a.id));
  el.innerHTML=`<label class="prod-img-all"><input type="checkbox" data-image-page-all ${pageAll?'checked':''} ${items.length?'':'disabled'}> 全选本页</label><button type="button" class="btn small" data-image-sel="all" ${imageTotal&&n<imageTotal?'':'disabled'}>全选全部 ${imageTotal} 张搜索结果</button><span class="prod-img-count">${n?`已选 <b>${n}</b> 张`:'勾选图片后可批量删除'}</span>${n?`<button type="button" class="btn small" data-image-sel="none">取消选择</button><button type="button" class="btn small danger" data-image-sel="delete">删除所选 ${n} 张</button>`:''}`;}
 async function selectAllImages(){const q=$p('#prodImageQuery').value,cat=$p('#prodImageFilter').value;let p=1,got=0;for(;;){const data=await request(`/library/assets?${scopeParams(new URLSearchParams({page:p,q,category:cat,kind:'image'}))}`);const items=data?.items||[];for(const a of items)imageChecked.set(a.id,a.ip_id);got+=items.length;if(!items.length||got>=(data?.total||0)||p>=50)break;p++;}await loadImages();toast(`已选中 ${imageChecked.size} 张`);}
 async function deleteCheckedImages(){const n=imageChecked.size;if(!n)return;if(await ask(`删除所选 ${n} 张图片？`,'',true,'从图片库移除，不能撤销。正在使用这些图片的草稿会清空图片选择；已生成的视频不受影响。')===null)return;
  const byIP=new Map();for(const [id,ip] of imageChecked){if(!byIP.has(ip))byIP.set(ip,[]);byIP.get(ip).push(id);}let done=0;
  try{for(const [ip,ids] of byIP)for(let i=0;i<ids.length;i+=100){const part=ids.slice(i,i+100);await request('/library/images/delete','POST',{ip_id:ip,ids:part});done+=part.length;for(const id of part)imageChecked.delete(id);if(photo?.images)photo.images=photo.images.filter(x=>!part.includes(x));}}
  finally{if(photo)photoSync();page=1;await loadImages();}toast(`已删除 ${done} 张图片`);}
 async function loadVoices(){const q=scopeParams(new URLSearchParams({page,q:$p('#prodVoiceQuery').value,kind:'voice'}));const data=await request(`/library/assets?${q}`);const items=data?.items||[],selected=session.workspace?.draft?.voice_id||0;pager(data?.total||0,data?.page_size);root._voices=items;$p('#prodVoiceList').innerHTML=items.map(a=>`<article class="prod-copy"><div class="prod-row"><strong>${esc(a.name||'未命名声音')}</strong><span>${a.available?'可用':'已不可用'} · ${esc(ipName(a.ip_id))}</span></div><div class="prod-row"><label>归属 <select data-bind-asset="${a.id}">${bindingOptions(a.ip_id)}</select></label><button class="btn small" data-voice="${a.id}" ${!a.available||!session.id||a.ip_id!==session.id?'disabled':''}>${selected===a.id?'已选声音':'用于当前 IP'}</button></div></article>`).join('')||'<p class="prod-hint">当前归属分类下暂无声音。先为当前 IP 同步超级编导音色，也可将声音改为未绑定后统一整理。</p>';}

 function findSliceVideo(id){
  for(const g of sliceData.groups||[]){
   for(const v of g.videos||[])if(v.id===id)return v;
  }
  return null;
 }
 function visibleSliceGroups(){
  const groups=sliceData.groups||[];
  if(sliceScope==='current'&&session.id){
   return groups.filter(g=>g.ip_id===session.id);
  }
  return groups;
 }
 function renderSlices(){
  const direct=isDirect();
  root.querySelectorAll('[data-slice-scope]').forEach(b=>b.classList.toggle('primary',b.dataset.sliceScope===sliceScope));
  const uploadBtn=$p('[data-do=uploadSliceVideo]');
  if(uploadBtn){
   const curName=session.workspace?.ip?.name;
   uploadBtn.textContent=curName?`＋ 上传本地视频到「${curName}」`:'＋ 上传本地视频';
  }
  const groups=visibleSliceGroups();
  const selectableGroups=direct?groups.map(g=>({...g,videos:(g.videos||[]).filter(v=>v.platform==='local')})).filter(g=>g.videos.length):groups;
  const totalV=groups.reduce((n,g)=>n+(g.total_count||0),0),slicedV=groups.reduce((n,g)=>n+(g.sliced_count||0),0);
  $p('#prodSliceStats').textContent=`${sliceScope==='current'?'当前 IP':'全部 IP'} · ${totalV} 条${direct?'已下载':'已加入二创'} · ${slicedV} 条已切片`;
  if(!selectedSliceVideoId||!selectableGroups.some(g=>(g.videos||[]).some(v=>v.id===selectedSliceVideoId))){
   const firstGroup=selectableGroups[0];
   selectedSliceVideoId=firstGroup?.videos?.[0]?.id||0;
  }
  const sidebar=$p('#prodSliceSidebar');
  sidebar.hidden=direct;
  if(direct){
   sidebar.innerHTML='';
   rememberDirectVideo(selectedSliceVideoId);
  }else if(!groups.length){
   sidebar.innerHTML=`<div class="slice-empty-box"><strong>${sliceScope==='current'?'当前 IP 还没有加入二创的视频':'还没有加入二创的视频'}</strong><p class="prod-hint">点上方「＋ 上传本地视频」或「＋ 从已下载视频选」把视频加进来；下载视频不会自动加入，也不会自动切片。</p></div>`;
  }else{
   sidebar.innerHTML=groups.map(g=>{
    const isCurrent=session.id&&g.ip_id===session.id;
    return `<section class="slice-ip-group ${isCurrent?'current-ip':''}">
     <header class="slice-group-head">
      <div class="slice-group-title">
       <span>📁 ${esc(g.ip_name||'未关联IP')}</span>
       ${isCurrent?'<span class="slice-group-tag">当前IP</span>':''}
      </div>
      <div class="slice-group-meta">${g.total_count} 条 · 已切 ${g.sliced_count}/${g.total_count} · 选优 ${g.picked_count}</div>
     </header>
     <div class="slice-group-list">
      ${(g.videos||[]).map(v=>{
       const sStatus=v.slice?.status||'not_started';
       const pStatus=v.pick?.status||'not_started';
       const sBadge=sStatus==='success'?`<span class="slice-badge done">✅ 已切 ${v.slice.count||20} 张</span>`:sStatus==='running'?`<span class="slice-badge run">⏳ 正在切 20 张…</span>`:`<span class="slice-badge wait">待切 20 张</span>`;
       const pBadge=pStatus==='success'?`<span class="slice-badge pick">✨ 已选 ${v.pick.top_frames?.length||0} 张优图</span>`:pStatus==='running'?`<span class="slice-badge run">🤖 WorkBuddy 选优中…</span>`:'';
       return `<button type="button" class="slice-video-card ${v.id===selectedSliceVideoId?'active':''}" data-slice-video="${v.id}">
        <img class="slice-video-thumb" src="/api/v1/videos/${v.id}/media/poster" alt="视频第一帧" loading="lazy">
        <div class="slice-video-info">
         <div class="slice-video-title">${platBadge(v.platform)} ${esc(v.title||'未命名视频 #' + v.id)}</div>
         <div class="slice-video-sub"><span>${esc(v.account_name||'未知账号')}</span><span>· 👍 ${Number(v.like_count||0).toLocaleString()}</span></div>
         <div class="slice-badges">${sBadge}${pBadge}</div>
        </div>
       </button>`;
      }).join('')}
     </div>
    </section>`;
   }).join('');
  }
  renderSliceDetail();
  renderWorkflow();
 }

 function renderSliceDetail(){
  const main=$p('#prodSliceMain');
  const v=findSliceVideo(selectedSliceVideoId);
  if(!v){
   main.dataset.sig='';
   main.innerHTML=tab==='direct'?`<section class="pl-card" data-workflow-panel="1"><div class="prod-stage-heading"><span>STEP 01</span><h3>上传视频</h3><p>这里只展示你为当前 IP 上传的视频，不显示历史片源列表。</p></div><div class="slice-empty-box"><strong>还没有上传视频</strong><p class="prod-hint">上传一条本地视频后，会直接在这里预览并进入文案与声音配置。</p><button type="button" class="btn primary" data-do="uploadSliceVideo">＋ 上传视频</button></div></section>`:`<div class="slice-empty-box"><strong>还没有加入二创的视频</strong><p class="prod-hint">上传本地视频，或从已下载视频中选一条加入；加入后才会自动切 20 张图。</p><div class="prod-row"><button type="button" class="btn primary" data-do="uploadSliceVideo">＋ 上传视频</button><button type="button" class="btn" data-do="pickPipelineVideo">＋ 从已下载视频选</button></div></div>`;
   return;
  }
  // Polling refreshes the list often; keep the detail (and its inputs/focus) when this video is unchanged.
  const detailSig=JSON.stringify([tab,session.id,session.workspace?.ip?.name,v]);
  if(main.dataset.sig===detailSig&&main.querySelector('[data-workflow-panel]'))return;
  main.dataset.sig=detailSig;
  const sStatus=v.slice?.status||'not_started';
  const count=v.slice?.count||20;
  const pStatus=v.pick?.status||'not_started';
  const topFrames=v.pick?.top_frames||[];
  const topMap=new Map(topFrames.map(t=>[t.index,t]));
  const ipLabel=session.workspace?.ip?.name||v.ip_name||'当前IP';

  if(tab==='direct'){
   main.innerHTML=`<section class="pl-card" data-workflow-panel="1"><div class="prod-stage-heading"><span>STEP 01</span><h3>上传视频</h3><p>直接使用你上传的视频形象，搭配新文案和声音生成数字人。</p></div><div class="prod-row"><button type="button" class="btn primary" data-do="uploadSliceVideo">＋ 重新上传视频</button></div><video class="prod-source-player" controls playsinline preload="none" poster="/api/v1/videos/${v.id}/media/poster" src="/api/v1/videos/${v.id}/media/play"></video><strong>${esc(v.title||'未命名视频 #'+v.id)}</strong><p class="prod-hint">用户上传 · 归属 ${esc(v.ip_name||ipLabel)}</p></section>
    <div id="pbClips" hidden></div>
    <section class="pl-card" data-workflow-panel="4"><div class="prod-stage-heading"><span>STEP 02</span><h3>选择文案</h3><p>选择生成条数，为每条视频搭配一篇文案。</p></div><div id="pbCopies"></div><button type="button" class="btn small" data-tab="copies">打开文案库</button></section>
    <section class="pl-card" data-workflow-panel="5"><div class="prod-stage-heading"><span>STEP 03</span><h3>声音与合成</h3><p>选择声音，使用原视频形象生成新口播。提交前会确认费用。</p></div><div id="pbRun"></div></section>`;
   window.PipelineBatch?.mount({ip:session.id,video:v.id,name:ipLabel,route:'direct',clipsHost:$p('#pbClips'),copiesHost:$p('#pbCopies'),runHost:$p('#pbRun')});
   return;
  }

  let top3Html='';
  if(pStatus==='running'){
   top3Html=`<div class="slice-empty-box" style="background:#f5f3ff;border-color:#c4b5fd">
    <strong>🤖 WorkBuddy CLI 正在从 ${count} 张切片中选出 3 张最优画面…</strong>
    <p class="prod-hint">正在评估人物清晰度、正面眼神姿态与画面构图稳定度，通常需要 10～20 秒，完成后将自动展示。</p>
   </div>`;
  }else if(pStatus==='success'&&topFrames.length){
   top3Html=`<div class="pl-top3-row">
    ${topFrames.map((item,idx)=>{
     const rank=item.rank||(idx+1);
     const imgUrl=`/api/v1/videos/${v.id}/frames/images/${item.index}?mode=count&count=20`;
     const isChecked=sceneSelection(v).has(item.index);
     return `<article class="pl-top-card rank-${rank}">
      <div class="pl-top-thumb">
       <span class="pl-rank-dot rank-${rank}">${rank}</span>
       <label class="pl-scene-chk ${isChecked?'checked':''}" title="勾选用于换装换背景"><input type="checkbox" data-scene-frame="${item.index}" ${isChecked?'checked':''} style="width:auto"><span>${isChecked?'✓ 参与换装':'勾选换装'}</span></label>
       <img src="${imgUrl}" alt="第 ${item.index} 张优选切片" loading="lazy" data-zoom-src="${imgUrl}" data-zoom-title="${esc(v.title||'视频')} · WorkBuddy TOP ${rank}（第 ${item.index} 张）">
      </div>
      <div class="pl-top-meta">
       <div class="pl-top-title">第 ${String(item.index).padStart(2,'0')} 帧 · ${item.score!=null?'评分 '+item.score:'手动选择'}</div>
       <div class="pl-top-desc" title="${esc(item.reason||'')}">🤖 ${esc(item.reason||'人物清晰、正面姿态自然，适合作为数字人底图')}</div>
      </div>
      <div class="pl-top-btns">
       <button type="button" class="btn small wb-btn" style="grid-column:1/-1" data-scene-one="${item.index}" title="只用这一张图去换衣服/换背景">👔 单张去换衣服/换场景</button>
       <button type="button" class="btn small primary" data-use-frame="${item.index}" title="存入 ${esc(ipLabel)} 图片池并直接设为本次数字人生成主图">⚡ 设为主图</button>
       <button type="button" class="btn small" data-save-frame="${item.index}" title="存入 ${esc(ipLabel)} 的 IP 图片池">＋ 存图池</button>
      </div>
     </article>`;
    }).join('')}
    <div class="pl-top-reselect">
     <div class="pl-reselect-icon">↻</div>
     <div class="pl-reselect-title">重新智能选 3 张</div>
     <small>也可在切片网格中点「选入优图」手动替换</small>
     <button type="button" class="btn small wb-btn" data-do="runWorkbuddyPick">🤖 重新选 3 张</button>
     <button type="button" class="btn small" data-do="saveTop3ToIP">📥 3张全存图池</button>
    </div>
   </div>`;
  }else{
   top3Html=`<div class="slice-empty-box">
    <strong>尚未对本条视频运行 WorkBuddy CLI 选优</strong>
    <p class="prod-hint">${pStatus==='error'&&v.pick?.error?`上次选优提示：${esc(v.pick.error)}。`:''}点击下方按钮，调用本机 WorkBuddy CLI 从 20 张均匀切片中自动选出 3 张人物最清晰、姿态最自然的优图。</p>
    <button type="button" class="btn wb-btn" data-do="runWorkbuddyPick" ${sStatus!=='success'?'disabled':''}>🤖 立即用 WorkBuddy CLI 选出 3 张优图</button>
   </div>`;
  }

  let filmstripHtml='';
  if(sStatus==='running'||sStatus==='not_started'){
   filmstripHtml=`<div class="slice-empty-box">
    <strong>⏳ 正在为该视频提取 20 张均匀切片…</strong>
    <p class="prod-hint">系统已优先调度本条已下载视频提取 20 张高清帧，提取完成后将自动刷新展示全部 20 张切片。</p>
   </div>`;
  }else if(sStatus==='error'){
   filmstripHtml=`<div class="slice-empty-box">
    <strong>切片提取遇到问题：${esc(v.slice?.error||'未知错误')}</strong>
    <button type="button" class="btn small primary" data-do="retrySlice20">重试提取 20 张切片</button>
   </div>`;
  }else{
   const gridCards=[];
   for(let i=1;i<=count;i++){
    const picked=topMap.get(i);
    const imgUrl=`/api/v1/videos/${v.id}/frames/images/${i}?mode=count&count=20`;
    gridCards.push(`<div class="slice-frame-item ${picked?'picked':''}" data-frame-position="${i}">
     <div class="slice-frame-meta">
      <span>第 ${i} 张</span>
      ${picked?`<span class="slice-badge pick">👑 TOP ${picked.rank}</span>`:''}
     </div>
     <img src="${imgUrl}" alt="第 ${i} 张切片" loading="lazy" data-zoom-src="${imgUrl}" data-zoom-title="${esc(v.title||'视频')} · 第 ${i} / ${count} 张切片">
     <div class="slice-frame-btns">
      <button type="button" class="btn small ${picked?'active':''}" data-toggle-top3="${i}" title="${picked?'从精选3张中移出':'手动加入/替换到精选3张'}">${picked?'★ 已入选':'☆ 选入优图'}</button>
      <button type="button" class="btn small" data-save-frame="${i}" title="存入当前 IP 图片池">入池</button>
      <button type="button" class="btn small primary" data-use-frame="${i}" title="直接作为数字人生成主图">用图</button>
     </div>
    </div>`);
   }
   filmstripHtml=`<div class="prod-frame-grid">${gridCards.join('')}</div><div class="prod-frame-pager"><button type="button" class="btn small" data-frame-page="prev">上一页</button><span id="prodFramePage"></span><button type="button" class="btn small" data-frame-page="next">下一页</button></div>`;
  }

  main.innerHTML=`
   <section class="pl-card" data-workflow-panel="1">
    <div class="prod-stage-heading"><span>STEP 01</span><h3>视频来源与切片</h3><p>这里只列出你加入视频二创的视频：上传本地视频，或「从已下载视频选」。下载视频不会自动加进来；下载后的口播文案会自动进入该 IP 的文案库。</p></div>
    <div class="prod-row"><button type="button" class="btn primary" data-do="uploadSliceVideo">＋ 上传视频</button><button type="button" class="btn" data-do="pickPipelineVideo">＋ 从已下载视频选</button><button type="button" class="btn small" data-do="removePipelineVideo" title="只从视频二创列表移出，视频文件、切片和文案都保留">移出二创</button>${sStatus==='success'?`<a class="btn small" href="/api/v1/videos/${v.id}/frames/archive?mode=count&count=20">下载切片 ZIP</a>`:''}</div>
    <video class="prod-source-player" controls playsinline preload="none" poster="/api/v1/videos/${v.id}/media/poster" src="/api/v1/videos/${v.id}/media/play"></video>
    <strong>${esc(v.title||'未命名视频 #'+v.id)}</strong>
    <p class="prod-hint">来源：${esc(v.account_name||'未知')} · 片源归属：${esc(v.ip_name||'未关联IP')} · ${sStatus==='success'?`已提取 ${count} 张切片`:sStatus==='running'?'正在提取切片':sStatus==='error'?esc(v.slice.error||'切片失败'):'等待切片'}</p>
    ${sStatus==='error'?'<button type="button" class="btn" data-do="retrySlice20">重试切片</button>':''}
   </section>
   <section class="pl-card" data-workflow-panel="2">
    <div class="prod-stage-heading"><span>STEP 02</span><h3>优选帧</h3><p>两种方式都行：点「智能优选帧」自动挑，或在下面每张图上点「☆ 选入优图」自己挑，也可以智选后再手动增减。</p></div>
    <div class="prod-row"><button type="button" class="btn wb-btn" data-do="runWorkbuddyPick" ${sStatus!=='success'?'disabled':''}>${pStatus==='running'?'正在智能选帧…':'智能优选帧'}</button><span class="pl-pill purple">${sStatus==='success'?`共 ${count} 张切片`:'切片尚未完成'} · 已选 ${topFrames.length} 张</span></div>
    ${filmstripHtml}
    <details class="prod-selected-details"><summary>查看优选图与存图操作（${topFrames.length} 张）</summary>${top3Html}</details>
   </section>
   <section class="pl-card" data-workflow-panel="3">
    <div class="prod-stage-heading"><span>STEP 03</span><h3>AI 换装换背景及视频生成</h3><p>改图并生成 AI 视频；生成好的视频在下方 STEP 04「从本片 AI 视频选」加入，配文案合成数字人。</p></div>
    ${topFrames.length?`<div class="prod-chosen-strip">${topFrames.map(f=>`<label><img src="/api/v1/videos/${v.id}/frames/images/${f.index}?mode=count&count=20" alt="候选图 ${f.index}"><span>候选图 ${f.index}</span></label>`).join('')}</div><div id="prodSceneBar"></div>`:'<p class="prod-hint">尚未选择候选图，请先到第2步选帧。</p><button type="button" class="btn" data-workflow-step="2">去优选帧</button>'}
   </section>`;
  const cv=$p('#prodCopyVariant');if(cv&&cv.dataset.video!==String(v.id)){cv.dataset.video=String(v.id);window.CopyVariant?.mount(cv,session.id,v.id,ipLabel);}
  if(session.workspace){preview();autoFillClips();}
  const sceneBar=$p('#prodSceneBar');
  const setSceneIndices=arr=>{
   const curV=findSliceVideo(v.id)||v;
   const sel=sceneSelection(curV);
   sel.clear();
   for(const x of arr)sel.add(Number(x));
   root.querySelectorAll('[data-scene-frame]').forEach(cb=>{
    const on=sel.has(Number(cb.dataset.sceneFrame));
    cb.checked=on;
    const lbl=cb.closest('.pl-scene-chk');
    if(lbl){lbl.classList.toggle('checked',on);const sp=lbl.querySelector('span');if(sp)sp.textContent=on?'✓ 参与换装':'勾选换装';}
   });
   window.SceneWorkflow?.refreshBar();
  };
  if(sceneBar)window.SceneWorkflow?.mountBar(sceneBar,{ip:session.id,video:v.id,name:ipLabel,topFrames,getIndices:()=>[...sceneSelection(findSliceVideo(v.id)||v)],setIndices:setSceneIndices}).catch(()=>{});
 }

 function renderWorkflow(){
  const v=findSliceVideo(selectedSliceVideoId),groups=visibleSliceGroups(),direct=isDirect();
  if(direct){
   const steps=[{id:1,label:'上传视频'},{id:4,label:'选择文案'},{id:5,label:'声音与合成'}];
   if(!steps.some(s=>s.id===workflowStep))workflowStep=1;
   $p('#prodWorkflowSteps').innerHTML=steps.map((s,i)=>`<button type="button" class="prod-workflow-step ${workflowStep===s.id?'active':''}" data-workflow-step="${s.id}" ${workflowStep===s.id?'aria-current="step"':''}><span>${i+1}</span><strong>${s.label}</strong></button>`).join('');
   root.querySelectorAll('[data-workflow-panel]').forEach(el=>el.hidden=Number(el.dataset.workflowPanel)!==workflowStep);
   const index=steps.findIndex(s=>s.id===workflowStep),prev=$p('[data-do=previousStep]'),next=$p('[data-do=nextStep]');
   prev.disabled=index===0;prev.textContent=index?`← ${steps[index-1].label}`:'上一步';
   next.hidden=index===2;next.disabled=!v;next.textContent=`下一步：${steps[index+1]?.label||''} →`;
   $p('#prodStepHint').textContent=`第 ${index+1} / 3 步`;
   $p('#prodTaskOverview').innerHTML=`<h3>视频数字人</h3><div class="prod-overview-ip"><span>当前 IP</span><strong>${esc(session.workspace?.ip?.name||'未选择')}</strong></div><p class="prod-hint">上传视频 → 配文案 → 选择声音合成</p><p>${esc(v?.title||'请先上传视频')}</p>`;
   $p('#prodSliceStats').textContent=v?'已显示当前用户上传的视频':'请先上传视频';
   $p('[data-do=refreshSlices]').textContent='↻ 刷新视频';
   return;
  }
  $p('[data-do=refreshSlices]').textContent='🔄 刷新切片状态';
  $p('#prodWorkflowSteps').hidden=true;
  $p('#prodWorkflowSteps').innerHTML=workflowSteps.map((label,i)=>{const skip=direct&&(i===1||i===2);return `<button type="button" class="prod-workflow-step ${workflowStep===i+1?'active':''} ${skip?'skipped':''}" data-workflow-step="${i+1}" ${workflowStep===i+1?'aria-current="step"':''}><span>${i+1}</span><strong>${label}</strong><small>${skip?'原片直接合成 · 已跳过':['上传或选择已下载片源','从切片中挑选候选图','WorkBuddy / Seedance 底片','生成多条口播文案','超级编导生成成片'][i]}</small></button>`;}).join('');
  root.querySelectorAll('[data-workflow-panel]').forEach(el=>el.hidden=false);
  const sum=k=>groups.reduce((n,g)=>n+Number(g[k]||0),0),selected=v?.pick?.top_frames?.length||0;
  $p('#prodTaskOverview').innerHTML=`<h3>▤ 任务概览</h3><div class="prod-overview-ip"><span>当前 IP</span><strong>${esc(session.workspace?.ip?.name||'未选择')}</strong></div><p class="prod-hint">统计范围：${sliceScope==='current'?'当前 IP':'全部 IP'}</p><dl><div><dt>已下载视频</dt><dd>${sum('total_count')}</dd></div><div><dt>已完成切片</dt><dd>${sum('sliced_count')} / ${sum('total_count')}</dd></div><div><dt>已优选视频</dt><dd>${sum('picked_count')}</dd></div><div><dt>当前片源优选帧</dt><dd>${selected} 张</dd></div></dl><div class="prod-overview-note"><strong>批量流程</strong><p>${direct?'⚡ 原片直接合成：第1步上传 → 第4步配 N 篇文案 → 第5步用原片批量生成数字人并自动加字幕。':'第3步勾选 N 条底片 → 第4步配 N 篇文案 → 第5步批量生成数字人并自动加字幕。'}</p></div>`;
  const prev=$p('[data-do=previousStep]'),next=$p('[data-do=nextStep]');
  const prevStep=direct&&workflowStep===4?1:workflowStep-1,nextStepN=direct&&workflowStep===1?4:workflowStep+1;
  prev.disabled=workflowStep===1;prev.textContent=workflowStep===1?'上一步':`← ${workflowSteps[prevStep-1]}`;
  next.hidden=workflowStep===5;next.textContent=`下一步：${workflowSteps[nextStepN-1]||''} →`;
  $p('#prodStepHint').textContent='';
  renderFramePage();
 }
 function renderFramePage(){
  const cards=[...root.querySelectorAll('[data-frame-position]')],pages=Math.max(1,Math.ceil(cards.length/6));
  framePage=Math.min(Math.max(1,framePage),pages);
  cards.forEach((el,i)=>el.hidden=Math.floor(i/6)!==framePage-1);
  const label=$p('#prodFramePage');if(label)label.textContent=`${framePage} / ${pages} 页`;
  const prev=$p('[data-frame-page=prev]'),next=$p('[data-frame-page=next]');if(prev)prev.disabled=framePage===1;if(next)next.disabled=framePage===pages;
 }
 function isVideoWorkflow(){return tab==='slices';} // 视频数字人已改为与图片数字人同一张卡片
 function isDirect(){return tab==='direct';}
 window.addEventListener('pb:mode',()=>{if(isVideoWorkflow())renderWorkflow();});
 function goStep(step){
  if(!isVideoWorkflow())return;
  workflowStep=Math.max(1,Math.min(5,Number(step)||1));
  if(isDirect()&&[2,3].includes(workflowStep))workflowStep=4;
  const target=workflowStep>=4?$p('#prodMake'):$p(`[data-workflow-panel="${workflowStep}"]`);
  target?.scrollIntoView({behavior:'smooth',block:'start'});
 }

 async function loadSlices(autoSlice=true){
  if(tab==='direct')autoSlice=false;
  clearTimeout(slicePollTimer);clearTimeout(poolTimer);poolRequest++;
  const q=new URLSearchParams({ip_id:String(session.id||0),auto_slice:autoSlice?'1':'0'});
  if(tab!=='direct')q.set('scope','pipeline');
  const ip=session.id;
  const data=await request(`/slices?${q}`);
  if(session.id!==ip||!isVideoWorkflow())return;
  sliceData=data;
  if(tab==='direct')selectedSliceVideoId=rememberedDirectVideo(ip);
  else if(!selectedSliceVideoId)selectedSliceVideoId=rememberedSliceVideo(ip);
  renderSlices();
  if(tab==='direct')rememberDirectVideo(selectedSliceVideoId);else rememberSliceVideo(selectedSliceVideoId);
  const anyRunning=(sliceData.groups||[]).some(g=>(g.videos||[]).some(v=>v.slice?.status==='running'||v.pick?.status==='running'));
  if(tab==='slices'&&anyRunning){
   slicePollTimer=setTimeout(()=>{if(tab==='slices')loadSlices(false).catch(()=>{});},2200);
  }
 }

 async function saveFramesToCurrentIP(videoId,indices,useFirstNow=false){
  if(!session.id)throw Error('请先在顶部选择或新建一个 IP');
  const v=findSliceVideo(videoId);
  const out=await request(`/ips/${session.id}/images/from-frame`,'POST',{
   video_id:videoId,
   indices,
   category:'WorkBuddy切片选优',
   name_prefix:v?.title||`视频#${videoId}`
  });
  const created=out.assets||[];
  if(!created.length)throw Error('未生成有效图片记录');
  for(const a of created){
   if(!session.workspace.assets.some(x=>x.id===a.id))session.workspace.assets.unshift(a);
  }
  if(useFirstNow){
   if(!photo||photo.ip!==session.id){photo=PhotoBatch.load(session.id,session.workspace.draft.image_id);photo.ip=session.id;}
   let added=0;for(const a of created){if(photo.images.length>=PhotoBatch.MAX_IMAGES)break;if(PhotoBatch.add(photo,a.id))added++;}
   photoSync();await session.save();
   preview();
   toast(`已把 ${added} 张切片加入「${session.workspace.ip.name}」的生成图片（共 ${photo.images.length} 张）`);
   await showTab('make');
  }else{
   toast(`已存入「${session.workspace.ip.name}」图片池（共 ${created.length} 张）`);
  }
 }

 // 视频二创：前 3 步是一页长流程，第 4 步复用与视频数字人相同的合成卡片（移到流程下方）。
 function placeCompose(inSlices){const make=$p('#prodMake'),results=$p('#prodResults'),slices=$p('#prodSlices'),host=$p('#prodSliceCompose');if(!make||!host)return;
  if(inSlices){if(make.parentNode!==host){host.append(make,results);}}else if(make.parentNode===host){slices.before(make,results);}}
 async function showTab(next){
  root.querySelectorAll('video').forEach(v=>v.pause());
  tab=next;
  if(['make','slices','direct'].includes(tab)){workflow=tab;workflowStep=1;}
  const isMat=['copies','images','resources'].includes(tab);
  renderMaterialScope();
  const pm=$p('#prodMaterials');if(pm)pm.open=false;
  const entryTabs=$p('.prod-entry-tabs');if(entryTabs)entryTabs.hidden=isMat;
  $p('#prodMaterialHeading').hidden=!isMat;
  $p('#prodMaterialScope').disabled=false;
  $p('#prodMaterialTitle').textContent=({copies:'文案库',images:'图片库',resources:'声音库'})[tab]||'';
  document.body.classList.toggle('prod-material',!root.hidden&&isMat);
  document.body.classList.toggle('prod-view',!root.hidden);
  const titles={copies:'文案库',images:'图片库',resources:'声音库'};
  if(!root.hidden){
   const pageTitle=document.querySelector('#pageTitle'),pageDesc=document.querySelector('#pageDesc');
   if(pageTitle)pageTitle.textContent=isMat?(titles[tab]||'素材库'):'IP生产流水线';
   if(pageDesc)pageDesc.textContent=isMat?'':'数字人视频与视频二创双入口，底片、文案独立准备，按需组合生成口播。';
  }
  renderSuperdirStatus();
  document.querySelectorAll('nav button[data-view="production"]').forEach(b=>b.classList.toggle('active',!root.hidden&&(isMat?b.dataset.prodTab===tab:!b.dataset.prodTab)));
  clearTimeout(slicePollTimer);
  root.querySelectorAll('.prod-tabs [data-tab]').forEach(b=>b.classList.toggle('active',b.dataset.tab===workflow));
  placeCompose(tab==='slices');
  $p('#prodMake').hidden=!['make','direct','slices'].includes(tab);
  $p('#prodSlices').hidden=tab!=='slices';
  $p('#prodSlices').classList.remove('direct-mode');
  $p('#prodPool').hidden=tab!=='copies';
  $p('#prodImages').hidden=tab!=='images';
  $p('#prodResources').hidden=tab!=='resources';
  $p('#prodPager').hidden=true;
  $p('#prodResults').hidden=!['make','direct','results','slices'].includes(tab);
  if(isVideoWorkflow()){
   $p('#prodEmpty').hidden=true;
   $p('#prodWorkspace').hidden=false;
   await loadSlices(tab!=='direct');
   if(session.workspace)preview();
   return;
  }
  if(tab==='copies')await loadPool();
  if(tab==='images')await loadImages();
  if(tab==='resources'){await loadVoices();renderLibraryClone();}
  if(!session.id)return;
  if(['make','direct'].includes(tab)&&session.workspace)preview();
 }
 async function chooseCopy(c){if(!c)return;if(!session.id)throw Error('请先创建一个生产 IP，再使用文案');if(c.ip_id!==session.id){if(c.ip_id!==0)throw Error(`这篇文案已归属「${ipName(c.ip_id)}」，请切换 IP 或先修改归属`);const bindOnUse=isVariantCopy(c);await request(`/library/copies/${c.id}/binding`,'PATCH',{ip_id:session.id});c.ip_id=session.id;if(!bindOnUse)toast(`已绑定到「${session.workspace.ip.name}」`);}batchCopies.clear();rememberCopies();session.workspace.copy_category=c.category;session.change({copy_id:c.id,title:c.title,text:c.body});await session.save();renderDraft();$p('#prodCopyCategory').value=c.category;saved();return showTab(videoMake()?'direct':'make');}
 async function saveBatchCopy(id){
  const c=batchCopies.get(id);if(!c||!c.dirty)return;
  if(!c.body.trim()||Array.from(c.body).length>PRODUCTION_SCRIPT_MAX_LENGTH)throw Error(`「${c.title}」文案须为1–5000字`);
  await request(`/ips/${session.id}/copies/${id}`,'PATCH',{title:c.title,body:c.body,category:c.category||''});
  c.dirty=false;rememberCopies();batchKeys.clear();const source=root._copies?.find(x=>x.id===id);if(source)source.body=c.body;
  const button=$p(`[data-save-batch-copy="${id}"]`);if(button)button.textContent='已保存';
 }
 async function saveBatchCopies(){for(const id of batchCopies.keys())await saveBatchCopy(id);}
 root.addEventListener('input',e=>{const id=Number(e.target.dataset.editBatchCopy);if(!id)return;const c=batchCopies.get(id);if(!c)return;c.body=e.target.value;c.dirty=true;rememberCopies();$p(`[data-batch-count="${id}"]`).textContent=`${Array.from(c.body).length} / ${PRODUCTION_SCRIPT_MAX_LENGTH}`;$p(`[data-save-batch-copy="${id}"]`).textContent='保存修改';});
 // 移出所选文案：只取消本次选择，文案库不删；有未保存修改先保存。
 root.addEventListener('click',e=>{const b=e.target.closest('[data-remove-batch-copy]');if(b)run(async()=>{const id=Number(b.dataset.removeBatchCopy);if(!batchCopies.has(id))return;if(batchCopies.get(id).dirty)await saveBatchCopy(id);const title=batchCopies.get(id)?.title||'';batchCopies.delete(id);batchSummary();toast(`已移出「${title}」，还剩 ${batchCopies.size} 篇`);});});
 root.addEventListener('click',e=>{const b=e.target.closest('[data-save-batch-copy]');if(b)run(async()=>{await saveBatchCopy(Number(b.dataset.saveBatchCopy));toast('文案修改已保存');});});
 window.addEventListener('beforeunload',e=>{if(session.dirty||[...batchCopies.values()].some(c=>c.dirty)){e.preventDefault();e.returnValue='';}});
 async function openPipelinePicker(){if(!session.id)throw Error('请先在顶部选择或新建一个 IP');const dlg=$p('#prodVideoPicker');dlg.innerHTML='<p class="prod-hint">读取中…</p>';dlg.showModal();
  const ip=session.id;const [all,mine]=await Promise.all([request(`/slices?${new URLSearchParams({ip_id:String(ip),auto_slice:'0'})}`),request(`/slices?${new URLSearchParams({ip_id:String(ip),auto_slice:'0',scope:'pipeline'})}`)]);
  const added=new Set((mine.groups||[]).filter(g=>g.ip_id===ip).flatMap(g=>(g.videos||[]).map(v=>v.id)));
  const groups=(all.groups||[]).filter(g=>(g.videos||[]).length).sort((a,b)=>(b.ip_id===ip)-(a.ip_id===ip));
  const draw=()=>{dlg.innerHTML=`<h3>从已下载视频选，加入「${esc(session.workspace?.ip?.name||'当前IP')}」的视频二创</h3><p class="prod-hint">点一下加入，加入后自动切 20 张图；已加入的再点一下可移出。</p>${groups.length?groups.map(g=>`<h4 style="margin:12px 0 6px">${esc(g.ip_id===ip?g.ip_name+'（当前 IP）':g.ip_name)} · ${g.videos.length} 条</h4><div class="prod-vp-grid">${g.videos.map(v=>`<button type="button" class="prod-vp-item ${added.has(v.id)?'on':''}" data-pv="${v.id}"><img src="/api/v1/videos/${v.id}/media/poster" alt="" loading="lazy">${added.has(v.id)?'<b>已加入</b>':''}<span>${esc(v.title||('视频 #'+v.id))}</span></button>`).join('')}</div>`).join(''):'<p class="prod-hint">本机还没有下载好的视频。请先在监控页或购物车下载，或直接上传本地视频。</p>'}<div class="prod-row" style="justify-content:flex-end;margin-top:12px"><button type="button" class="btn small primary" data-pv-done>完成（已加入 ${added.size} 条）</button></div>`;};
  draw();let changed=false;dlg.onclick=async e=>{const b=e.target.closest('button');if(!b)return;if(b.dataset.pvDone!==undefined){dlg.close();return;}const id=Number(b.dataset.pv);if(!id||b.disabled)return;b.disabled=true;try{if(added.has(id)){await request(`/ips/${ip}/pipeline-videos/${id}`,'DELETE');added.delete(id);}else{await request(`/ips/${ip}/pipeline-videos`,'POST',{video_id:id});added.add(id);selectedSliceVideoId=id;rememberSliceVideo(id);}changed=true;}catch(err){toast(err.message,true);}draw();};
  dlg.onclose=()=>{if(changed&&session.id===ip)loadSlices().catch(e=>toast(e.message,true));};}
 async function uploadMakeVideo(f){const data=new FormData();data.set('file',f);const res=await fetch(`/api/v1/production/ips/${session.id}/slices/upload?auto_slice=0`,{method:'POST',body:data});const body=await res.json().catch(()=>({}));if(!res.ok||body.code!==0)throw Error(body.message||'上传视频失败');return body.data.video_id;}
 async function openVideoPicker(){if(!session.id)throw Error('请先选择或新建一个 IP');const dlg=$p('#prodVideoPicker');dlg.innerHTML='<p class="prod-hint">读取中…</p>';dlg.showModal();
  const data=await request(`/slices?${new URLSearchParams({ip_id:String(session.id),auto_slice:'0'})}`);const list=(data.groups||[]).filter(g=>g.ip_id===session.id).flatMap(g=>(g.videos||[]).filter(v=>v.platform==='local'));
  const draw=()=>{dlg.innerHTML=`<h3>从已上传视频选（${esc(session.workspace?.ip?.name||'当前IP')}）</h3>${list.length?`<div class="prod-vp-grid">${list.map(v=>{const i=vids.images.indexOf(v.id);return `<button type="button" class="prod-vp-item ${i>=0?'on':''}" data-vp="${v.id}"><img src="/api/v1/videos/${v.id}/media/poster" alt="" loading="lazy">${i>=0?`<b>视频${i+1}</b>`:''}<span>${esc(v.title||('视频 #'+v.id))}</span></button>`;}).join('')}</div>`:'<p class="prod-hint">当前 IP 还没有上传过视频，请用「上传视频」。</p>'}<div class="prod-row" style="justify-content:flex-end;margin-top:12px"><button type="button" class="btn small primary" data-vp-done>完成（已选 ${vids.images.length} 条）</button></div>`;};
  draw();dlg.onclick=e=>{const b=e.target.closest('button');if(!b)return;if(b.dataset.vpDone!==undefined){dlg.close();return;}const id=Number(b.dataset.vp);if(!id)return;try{if(vids.images.includes(id))PhotoBatch.remove(vids,id);else PhotoBatch.add(vids,id);}catch(err){toast(err.message,true);}photoSync();draw();};dlg.onclose=()=>preview();}
 // 超级编导视频形象：数据来自上次同步的形象目录（只读）；选用后生成直接复用远端形象，不上传、不重新建模。
 const sdDurations=new Map();
 function probeSdDuration(dlg,id){if(sdDurations.has(id))return;sdDurations.set(id,'');const v=document.createElement('video');v.preload='metadata';v.muted=true;
  const done=t=>{sdDurations.set(id,t);v.removeAttribute('src');v.load();const el=dlg.querySelector(`[data-sd-dur="${id}"]`);if(el)el.textContent=t;};
  v.onloadedmetadata=()=>done(Number.isFinite(v.duration)&&v.duration>0?`${Math.round(v.duration)}秒`:'时长未知');v.onerror=()=>done('时长未知');v.src=`/api/v1/production/assets/${id.slice(2)}/preview`;}
 async function openSuperdirPicker(){if(!session.id)throw Error('请先选择或新建一个 IP');loadMedia();const dlg=$p('#prodVideoPicker');dlg.innerHTML='<p class="prod-hint">读取中…</p>';dlg.showModal();
  const ip=session.id,data=await api(`/production/ips/${ip}/superdir-videos`),list=(data.items||[]).map(v=>({...v,key:'sd'+v.asset_id}));
  const synced=data.synced_at?new Date(data.synced_at).toLocaleString('zh-CN',{hour12:false}):'';
  const skipped=[data.photos?`${data.photos} 个照片形象（不能用于视频数字人）`:'',data.unknown?`${data.unknown} 个无法确认是视频的形象`:''].filter(Boolean).join('、');
  const draw=()=>{dlg.innerHTML=`<h3>从超级编导选视频（${esc(session.workspace?.ip?.name||'当前IP')}）</h3><p class="prod-hint">${data.team_no?`列出本 IP 在超级编导团队 ${esc(data.team_no)} 已建好的视频形象${synced?`，数据来自 ${esc(synced)} 的同步`:''}。`:'当前 IP 还没有绑定超级编导团队，请先在「声音管理」核验并同步。'}选用后生成时直接复用该形象：不上传视频、不重新建模，只扣配音和合成的算力。</p>${list.length?`<div class="prod-vp-grid">${list.map(v=>{const i=vids.images.indexOf(v.key);return `<button type="button" class="prod-vp-item ${i>=0?'on':''}" data-sd="${v.key}">${v.cover_url?`<img src="/api/v1/production/assets/${v.asset_id}/cover" alt="" loading="lazy" onerror="this.outerHTML='<i class=&quot;prod-vp-nocover&quot;>超级编导无封面</i>'">`:'<i class="prod-vp-nocover">无封面</i>'}${i>=0?`<b>视频${i+1}</b>`:''}<span>${esc(v.name||('形象 #'+v.remote_id))} · <em data-sd-dur="${v.key}">${esc(sdDurations.get(v.key)||'时长读取中')}</em></span></button>`;}).join('')}</div>`:`<p class="prod-hint">${data.team_no?'本 IP 的超级编导分组里还没有已就绪的视频形象。':''}</p>`}<p class="prod-hint">${skipped?`另有 ${skipped}，未列出。`:''}在超级编导新建的形象需重新同步后才会出现；时长读取自形象预览视频。</p><div class="prod-row" style="justify-content:flex-end;margin-top:12px"><button type="button" class="btn small primary" data-vp-done>完成（已选 ${vids.images.length} 条）</button></div>`;list.forEach(v=>v.preview_url&&probeSdDuration(dlg,v.key));};
  draw();dlg.onclick=e=>{const b=e.target.closest('button');if(!b)return;if(b.dataset.vpDone!==undefined){dlg.close();return;}const id=b.dataset.sd;if(!id)return;try{if(vids.images.includes(id))PhotoBatch.remove(vids,id);else PhotoBatch.add(vids,id);}catch(err){toast(err.message.replace('张图片','条视频'),true);}photoSync();draw();};dlg.onclose=()=>preview();}
 async function sceneClipList(){const lib=await api(`/production/ips/${session.id}/scene-videos/import`,'POST').catch(()=>api(`/production/ips/${session.id}/scene-videos`));return (lib||[]).filter(c=>Number(c.source_video_id)===Number(clips.video)).sort((a,b)=>new Date(b.created_at)-new Date(a.created_at));}
 const engineName=e=>({seedance:'Seedance 2.0',workbuddy:'WorkBuddy',motion:'动作迁移',combo:'WorkBuddy 合成'})[e]||e||'AI';
 // STEP 03 出片后自动填入 STEP 04：每条 AI 视频只自动加入一次，用户移除后不再加回。
 const clipSeenKey=()=>`prodClipSeen:${clips.ip}:${clips.video}`;
 let clipFillBusy=false;
 async function autoFillClips(){if(!sceneMake()||!session.id||clipFillBusy)return;loadMedia();if(!clips.video)return;clipFillBusy=true;
  try{const video=clips.video,list=await sceneClipList();if(!sceneMake()||clips.video!==video)return;
   let seen=null;try{seen=JSON.parse(localStorage.getItem(clipSeenKey())||'null');}catch{}
   const known=new Set(Array.isArray(seen)?seen:[]),fresh=list.filter(c=>!known.has(c.id)).reverse();let added=0;
   for(const c of fresh){known.add(c.id);if(clips.images.length<PhotoBatch.MAX_IMAGES&&PhotoBatch.add(clips,c.id))added++;}
   try{localStorage.setItem(clipSeenKey(),JSON.stringify([...known].slice(-200)));}catch{}
   if(added){photoSync();preview();toast(`已把 ${added} 条新生成的 AI 视频加入 STEP 04`);const strip=$p('#prodPreview');strip?.classList.add('pp-flash');setTimeout(()=>strip?.classList.remove('pp-flash'),1600);}
  }catch{}finally{clipFillBusy=false;}}
 window.addEventListener('scene:videos-ready',()=>{if(sceneMake())autoFillClips();});
 function playClip(src,title){let dlg=$p('#prodPlayDialog');if(!dlg){dlg=document.createElement('dialog');dlg.id='prodPlayDialog';dlg.className='prod-play-dialog';root.append(dlg);dlg.addEventListener('close',()=>{dlg.querySelector('video')?.pause();dlg.innerHTML='';});dlg.addEventListener('click',e=>{if(e.target===dlg||e.target.closest('[data-play-close]'))dlg.close();});}
  dlg.innerHTML=`<div class="prod-play-head"><strong>${esc(title)}</strong><button type="button" class="btn small" data-play-close>关闭</button></div><video controls autoplay playsinline src="${esc(src)}"></video>`;dlg.showModal();}
 async function openClipPicker(){if(!session.id)throw Error('请先选择或新建一个 IP');loadMedia();if(!clips.video)throw Error('请先在上方选择片源视频');const dlg=$p('#prodVideoPicker');dlg.innerHTML='<p class="prod-hint">读取中…</p>';dlg.showModal();
  const list=await sceneClipList();
  const draw=()=>{dlg.innerHTML=`<h3>从本片 AI 视频选（${esc(findSliceVideo(clips.video)?.title||('视频 #'+clips.video))}）</h3>${list.length?`<div class="prod-vp-grid">${list.map(c=>{const i=clips.images.indexOf(c.id);return `<button type="button" class="prod-vp-item ${i>=0?'on':''}" data-vp="${esc(c.id)}"><img src="/api/v1/production/ips/${session.id}/scene-videos/${encodeURIComponent(c.id)}/poster" alt="" loading="lazy">${i>=0?`<b>视频${i+1}</b>`:''}<span>${esc(engineName(c.engine))}${c.source_image_index?` · 图#${c.source_image_index}`:''} · ${Number(c.seconds)||'?'}秒</span></button>`;}).join('')}</div>`:'<p class="prod-hint">本片还没有生成好的 AI 视频，请先在上方 STEP 03 生成。</p>'}<div class="prod-row" style="justify-content:flex-end;margin-top:12px"><button type="button" class="btn small primary" data-vp-done>完成（已选 ${clips.images.length} 条）</button></div>`;};
  draw();dlg.onclick=e=>{const b=e.target.closest('button');if(!b)return;if(b.dataset.vpDone!==undefined){dlg.close();return;}const id=b.dataset.vp;if(!id)return;try{if(clips.images.includes(id))PhotoBatch.remove(clips,id);else PhotoBatch.add(clips,id);}catch(err){toast(err.message,true);}photoSync();draw();};dlg.onclose=()=>preview();}
 async function generateClipPairs(){const d=session.workspace.draft,pairs=photoPairs();if(!clips.video)throw Error('请先在上方选择片源视频');if(!clips.images.length)throw Error('请先选择本片生成的 AI 视频');if(!d.voice_id)throw Error('请选择声音');if(!batchCopies.size&&!d.text.trim())throw Error('请填写文案或从文案池选择');if(!pairs.length)throw Error('配对表里还没有勾选任何组合');if(pairs.length>PhotoBatch.MAX_PAIRS)throw Error(`每批最多 ${PhotoBatch.MAX_PAIRS} 条，请减少组合`);
  if(await ask(`确认生成 ${pairs.length} 条数字人？`,'',true,`${clips.images.length} 条 AI 视频 × ${photoCopies().length} 篇文案。每条都会消耗超级编导算力；AI 视频首次使用会先建模，之后复用。`)===null)return;
  await saveBatchCopies();let current=null;
  if(pairs.some(p=>p.copy_id===0)){const text=d.text.trim(),title=(d.title||text.slice(0,30)).trim();let id=d.copy_id;if(!id){const c=await request(`/ips/${session.id}/copies`,'POST',{title,body:text,category:$p('#prodCopyCategory').value});id=c.id;session.change({copy_id:id});}await session.save();current={id,title,text};}
  const items=pairs.map(p=>{if(p.copy_id===0)return {clip_id:p.image_id,copy_id:current.id,title:current.title,text:current.text};const c=batchCopies.get(p.copy_id);if(!c||!String(c.body||'').trim())throw Error(`「${c?.title||p.copy_id}」文案为空`);return {clip_id:p.image_id,copy_id:p.copy_id,title:c.title||'',text:c.body};});
  let ok=0,failed=0,errors=[];
  for(let i=0;i<items.length;i+=10){const part=items.slice(i,i+10),key=JSON.stringify(['scene',session.id,clips.video,part,d.voice_id,d.speed]);if(!batchKeys.has(key))batchKeys.set(key,crypto.randomUUID().replaceAll('-',''));
   try{const b=await api(`/production/ips/${session.id}/pipeline-batches`,'POST',{id:batchKeys.get(key),video_id:clips.video,voice_id:d.voice_id,speed:Number(d.speed)||1,direct:false,subtitle:{},items:part});const bad=(b.items||[]).filter(x=>x.submit_error);ok+=(b.items||[]).length-bad.length;failed+=bad.length;bad.forEach(x=>errors.push(x.submit_error));}
   catch(e){failed+=part.length;errors.push(e.message);}}
  await loadJobs();if(failed)toast(`已提交 ${ok} 条，${failed} 条失败：${errors[0]||''}`,true);else toast(`已提交 ${ok} 条数字人，可在下方查看进度`);}
 async function generateVideoPairs(){const d=session.workspace.draft,pairs=photoPairs();if(!vids.images.length)throw Error('请先上传或选择视频');if(!d.voice_id)throw Error('请选择声音');if(!batchCopies.size&&!d.text.trim())throw Error('请填写文案或从文案池选择');if(!pairs.length)throw Error('配对表里还没有勾选任何组合');if(pairs.length>PhotoBatch.MAX_PAIRS)throw Error(`每批最多 ${PhotoBatch.MAX_PAIRS} 条，请减少组合`);
  const sdCount=vids.images.filter(PhotoBatch.isSd).length,localCount=vids.images.length-sdCount;
  if(await ask(`确认生成 ${pairs.length} 条视频数字人？`,'',true,`${vids.images.length} 条视频 × ${photoCopies().length} 篇文案。每条都会消耗超级编导配音与合成算力。${sdCount?`其中 ${sdCount} 条是超级编导已建好的形象，直接复用，不上传、不建模。`:''}${localCount?`${localCount} 条本地上传视频首次使用会先上传并建模，同一条视频之后复用。`:''}`)===null)return;
  await saveBatchCopies();let current=null;
  if(pairs.some(p=>p.copy_id===0)){const text=d.text.trim(),title=(d.title||text.slice(0,30)).trim();let id=d.copy_id;if(!id){const c=await request(`/ips/${session.id}/copies`,'POST',{title,body:text,category:$p('#prodCopyCategory').value});id=c.id;session.change({copy_id:id});}await session.save();current={id,title,text};}
  const item=p=>{if(p.copy_id===0)return {copy_id:current.id,title:current.title,text:current.text};const c=batchCopies.get(p.copy_id);if(!c||!String(c.body||'').trim())throw Error(`「${c?.title||p.copy_id}」文案为空`);return {copy_id:p.copy_id,title:c.title||'',text:c.body};};
  const groups=new Map();for(const p of pairs){if(!groups.has(p.image_id))groups.set(p.image_id,[]);groups.get(p.image_id).push(item(p));}
  let ok=0,failed=0,errors=[];
  const sdItems=[];for(const [video,items] of groups)if(PhotoBatch.isSd(video)){groups.delete(video);items.forEach(x=>sdItems.push({avatar_id:Number(video.slice(2)),copy_id:x.copy_id,text:x.text}));}
  for(let i=0;i<sdItems.length;i+=10){const part=sdItems.slice(i,i+10),key=JSON.stringify(['superdir',session.id,part,d.voice_id,d.speed]);if(!batchKeys.has(key))batchKeys.set(key,crypto.randomUUID().replaceAll('-',''));
   try{const jobs=await api(`/production/ips/${session.id}/superdir-batches`,'POST',{batch_id:batchKeys.get(key),voice_id:d.voice_id,speed:Number(d.speed)||1,items:part});ok+=(jobs||[]).length;}
   catch(e){failed+=part.length;errors.push(e.message);}}
  for(const [video,items] of groups)for(let i=0;i<items.length;i+=10){const part=items.slice(i,i+10),key=JSON.stringify(['direct',session.id,video,part,d.voice_id,d.speed]);if(!batchKeys.has(key))batchKeys.set(key,crypto.randomUUID().replaceAll('-',''));
   try{const b=await api(`/production/ips/${session.id}/pipeline-batches`,'POST',{id:batchKeys.get(key),video_id:video,voice_id:d.voice_id,speed:Number(d.speed)||1,direct:true,subtitle:{},items:part});const bad=(b.items||[]).filter(x=>x.submit_error);ok+=(b.items||[]).length-bad.length;failed+=bad.length;bad.forEach(x=>errors.push(x.submit_error));}
   catch(e){failed+=part.length;errors.push(e.message);}}
  await loadJobs();if(failed)toast(`已提交 ${ok} 条，${failed} 条失败：${errors[0]||''}`,true);else toast(`已提交 ${ok} 条视频数字人，可在下方查看进度`);}
 async function generatePairs(){const d=session.workspace.draft,pairs=photoPairs();if(!d.voice_id)throw Error('请选择声音');if(!pairs.length)throw Error('配对表里还没有勾选任何组合');if(pairs.length>PhotoBatch.MAX_PAIRS)throw Error(`每批最多 ${PhotoBatch.MAX_PAIRS} 条，请减少组合`);if(!batchCopies.size&&!d.text.trim())throw Error('请填写文案或从文案池选择');
  if(await ask(`确认生成 ${pairs.length} 条数字人视频？`,'',true,`${photo.images.length} 张图 × ${photoCopies().length} 篇文案，每条都会消耗超级编导算力。`)===null)return;
  await saveBatchCopies();if(!d.title.trim())session.change({title:d.text.trim().slice(0,30)});if(d.ratio!=='9:16'||d.avatar_id)session.change({ratio:'9:16',avatar_id:0});await session.save();
  const revision=session.workspace.draft.revision,key=JSON.stringify([session.id,revision,pairs]);if(!batchKeys.has(key))batchKeys.set(key,crypto.randomUUID().replaceAll('-',''));
  const jobs=await request(`/ips/${session.id}/batches`,'POST',{batch_id:batchKeys.get(key),revision,copy_ids:[],pairs});await loadJobs();toast(`已加入 ${jobs.length} 条生成任务，可在下方查看进度`);}
 async function chooseImage(a){if(!a)return;if(!session.id)throw Error('请先创建一个生产 IP，再使用图片');if(a.ip_id!==session.id){if(a.ip_id!==0)throw Error(`这张图片已归属「${ipName(a.ip_id)}」，请切换 IP 或先修改归属`);await request(`/library/assets/${a.id}/binding`,'PATCH',{ip_id:session.id});a.ip_id=session.id;toast(`已绑定到「${session.workspace.ip.name}」`);}PhotoBatch.add(photo,a.id);photoSync();preview();toast(`已加入第 ${photo.images.indexOf(a.id)+1} 张图片`);await showTab('make');}
 async function refreshWorkspace(){await session.switchIP(session.id);renderDraft();await showTab(tab);}
 async function syncSuperdirVoices(team,expectedIP=session.id){
  if(session.id!==expectedIP)return null;
  await session.save();
  if(session.id!==expectedIP)return null;
  const out=await request(`/ips/${expectedIP}/sync`,'POST',{team_no:team});
  if(session.id!==expectedIP)return out;
  await refreshWorkspace();
  await loadSuperdirStatus();
  renderVoiceBinding();
  return out;
 }
 async function selectCurrentVoice(id){
  const voice=session.workspace.assets.find(a=>a.id===Number(id)&&a.kind==='voice'&&a.available);
  if(!voice)throw Error('这个声音已不可用，请重新同步超级编导声音');
  session.change({voice_id:voice.id});rememberVoice(voice.id);$p('#prodVoice').value=String(voice.id);preview();await session.save();saved();renderVoiceBinding();
  return voice;
 }
 function renderLibraryClone(){
  const el=$p('#prodLibCloneScope');if(!el)return;const ip=session.workspace?.ip;
  el.textContent=!ip?'请先在顶部选择或新建一个 IP。':ip.team_no?`克隆到「${ip.name}」· 超级编导团队 ${ip.team_no}`:`「${ip.name}」还没有核验团队号：请先在上方填写团队号并点「核验并同步音色 / 形象」，再克隆。`;
  const id=session.id&&localStorage.getItem(voiceCloneStorageKey(session.id));renderVoiceCloneState(null);if(id)pollVoiceClone(session.id,id).catch(e=>renderVoiceCloneState({state:'failed',error:e.message}));
 }
 function voiceCloneStorageKey(ip){return `production:voice-clone:${ip}`;}
 function renderVoiceCloneState(job){
  const els=[...root.ownerDocument.querySelectorAll('[data-clone-state]')];if(!els.length)return;
  if(!job){els.forEach(el=>{el.textContent='';el.classList.remove('prod-error');});return;}
  const labels={queued:'已接收素材，等待处理',preparing:'正在截取并转换 10–15 秒音轨',uploading:'正在上传训练声音',submitting:'正在提交克隆，请勿重复点击',training:'超级编导正在训练声音',success:'声音克隆完成，正在关联当前 IP',failed:'声音克隆失败',unknown:'提交结果待核对，未自动重试',interrupted:'任务已中断，请到超级编导核对'};
  els.forEach(el=>{el.textContent=`${labels[job.state]||job.state}${job.error?'：'+job.error:''}`;el.classList.toggle('prod-error',['failed','unknown','interrupted'].includes(job.state));});
 }
 async function pollVoiceClone(ip,id){
  clearTimeout(voiceCloneTimer);
  let job;
  try{job=await request(`/ips/${ip}/voice-clones/${id}`);}catch(e){if(session.id===ip)renderVoiceCloneState({state:'failed',error:e.message});return;}
  if(session.id!==ip)return;
  renderVoiceCloneState(job);
  if(job.state==='success'){
   let voice;
   for(let attempt=0;attempt<8&&!voice;attempt++){
    if(session.id!==ip)return;
    await syncSuperdirVoices(session.workspace.ip.team_no,ip);
    if(session.id!==ip)return;
    voice=session.workspace.assets.find(a=>a.kind==='voice'&&a.remote_id===job.remote_id&&a.available);
    if(!voice&&attempt<7)await new Promise(resolve=>setTimeout(resolve,3000));
   }
   if(!voice){renderVoiceCloneState({...job,state:'unknown',error:'克隆已完成，但声音目录尚未出现；任务已保留，重新打开关联窗口会继续同步'});return;}
   localStorage.removeItem(voiceCloneStorageKey(ip));
   await selectCurrentVoice(voice.id);renderVoiceCloneState({...job,error:`已绑定并选用「${voice.name}」`});if(tab==='resources')await loadVoices();toast(`声音「${voice.name}」克隆完成并已绑定`);return;
  }
  if(job.state==='failed'){localStorage.removeItem(voiceCloneStorageKey(ip));return;}
  if(['unknown','interrupted'].includes(job.state))return;
  voiceCloneTimer=setTimeout(()=>pollVoiceClone(ip,id).catch(e=>renderVoiceCloneState({state:'failed',error:e.message})),3000);
 }
 async function startVoiceClone(button){
  const box=button?.closest('.prod-voice-clone')||$p('#prodVoiceBindingDialog .prod-voice-clone');
  if(!session.id)throw Error('请先在顶部选择或新建一个 IP');
  if(!session.workspace?.ip?.team_no)throw Error('当前 IP 还没有核验超级编导团队号，请先填写团队号并核验同步');
  const name=box.querySelector('[data-clone-name]').value.trim(),file=box.querySelector('[data-clone-file]').files[0];
  if(!name)throw Error('请填写克隆后的声音名称');
  if(!file)throw Error('请选择包含清晰人声的音频或视频');
  if(file.size>500*1024*1024)throw Error('声音素材最多500MB');
  if(!confirm(`将上传「${file.name}」并在超级编导创建克隆声音「${name}」。\n预计消耗 10 点算力，以平台实际扣费为准；请确认你拥有该声音的使用授权。\n\n确认开始克隆？`))return;
  const storageKey=voiceCloneStorageKey(session.id),requestID=localStorage.getItem(storageKey)||crypto.randomUUID().replaceAll('-','');
  localStorage.setItem(storageKey,requestID);
  const data=new FormData();data.set('file',file);data.set('name',name);data.set('request_id',requestID);renderVoiceCloneState({state:'queued'});
  const ip=session.id,res=await fetch(`/api/v1/production/ips/${ip}/voice-clones`,{method:'POST',body:data});let body;try{body=await res.json();}catch{throw Error('声音克隆服务返回无效响应');}
  if(!res.ok||body.code!==0)throw Error(body.message||'声音克隆任务创建失败');
  localStorage.setItem(storageKey,body.data.id);renderVoiceCloneState(body.data);await pollVoiceClone(ip,body.data.id);
 }
 async function createIP(){const name=await ask('新IP的名字，例如：达总');if(!name?.trim())return;await session.save();const ip=await request('/ips','POST',{name});ips=await request('/ips');await session.switchIP(ip.id);batchCopies.clear();localStorage.setItem('productionIP',String(ip.id));ipOptions();renderDraft();await showTab('make');}
 async function deleteIP(){
  if(!session.id)return;
  const id=session.id,name=session.workspace?.ip?.name||ipName(id);
  const confirmed=await ask(`删除「${name}」？`,'',true,'文案、图片、声音、对标账号和购物车片源都会保留，并改为“未绑定 IP”；当前草稿与 IP 分组会删除。正在生成或等待核对的任务不会允许删除。');
  if(confirmed===null)return;
  const result=await request(`/ips/${id}`,'DELETE');
  clearTimeout(jobsTimer);clearTimeout(slicePollTimer);clearTimeout(wbState.timer);
  try{localStorage.removeItem('productionIP');localStorage.removeItem(sliceMemoryKey(id));localStorage.removeItem(session.draftKey());copyMemory.remove(id);}catch{}
  session.id=0;session.workspace=null;session.dirty=false;session.edit++;
  batchCopies.clear();batchKeys.clear();wbState.copyId=0;wbState.job=null;wbState.checked.clear();selectedSliceVideoId=0;generationJobs=[];
  ips=await request('/ips');
  if(ips.length){await session.switchIP(ips[0].id);localStorage.setItem('productionIP',String(ips[0].id));ipOptions();renderDraft();await showTab(tab);}
  else{ipOptions();$p('#prodEmpty').hidden=false;$p('#prodWorkspace').hidden=true;$p('#prodJobs').innerHTML='';}
  toast(`已删除「${result.name}」；${result.copies+result.assets} 条素材已保留为未绑定`);
 }

 let jobsTimer=null,jobsRequest=0,jobsFailures=0;
 function showGenerationError(e){const el=$p('.prod-error');el.hidden=false;el.textContent=e.message||String(e);}
 const jobStates={new:'准备生成',video_model_submitting:'视频形象提交待核对',video_model_waiting:'视频形象训练/审核中',video_model_ready:'视频形象就绪，等待配音',photo_submitting:'正在创建图片数字人，勿重复提交',photo_waiting:'图片数字人处理中',photo_ready:'图片数字人已就绪，等待配音',tts_submitting:'正在提交配音，勿重复提交',tts_waiting:'正在生成本篇配音',audio_ready:'配音完成，等待合成',compose_submitting:'正在提交合成，勿重复提交',composing:'数字人合成中',video_ready:'正在下载并检查成片',success:'成片已完成',failed:'生成失败'};
 const jobLabel=j=>j.state==='new'&&j.error?'提交失败，未扣费':j.state==='video_ready'&&j.error?(j.download_paused?'平台已合成，下载待重试':'平台已合成，正在重试下载'):(jobStates[j.state]||j.state);
 root.addEventListener('click',async e=>{
  const b=e.target.closest('[data-retry-download]');if(!b||b.disabled)return;
  const ip=session.id;b.disabled=true;
  try{await request(`/ips/${ip}/jobs/${b.dataset.retryDownload}/retry-download`,'POST',{});if(session.id===ip){toast('已安排重新下载现有成片，不会重新合成');await loadJobs();}}
  catch(err){if(session.id===ip)showGenerationError(err);}finally{b.disabled=false;}
 });
 function filterResults(){
  const cutoff=Date.now()-24*60*60*1000,match=(j,f)=>f==='all'||(f==='success'?j.state==='success':Date.parse(j.created_at)>=cutoff);
  for(const button of root.querySelectorAll('[data-result-filter]')){const f=button.dataset.resultFilter;button.textContent=({all:'全部',recent:'最近24小时',success:'已完成'})[f]+`（${generationJobs.filter(j=>match(j,f)).length}）`;button.classList.toggle('active',f===resultFilter);button.setAttribute('aria-pressed',String(f===resultFilter));}
  const visible=new Set(generationJobs.filter(j=>match(j,resultFilter)).map(j=>j.id));
  for(const card of root.querySelectorAll('[data-result-job]')){card.hidden=!visible.has(card.dataset.resultJob);if(card.hidden)card.querySelectorAll('video').forEach(v=>v.pause());}
  $p('#prodResultsEmpty').hidden=visible.size>0;
 }
 root.addEventListener('click',e=>{const b=e.target.closest('[data-result-filter]');if(!b)return;resultFilter=b.dataset.resultFilter;filterResults();});
 async function loadJobs(){
  const ip=session.id;if(!ip)return;
  const requestID=++jobsRequest;clearTimeout(jobsTimer);let retryDelay=5000;
  try{
  const jobs=await request(`/ips/${ip}/jobs`);if(session.id!==ip||requestID!==jobsRequest)return;
  jobsFailures=0;
  const errEl=$p('.prod-error');
  if(!busy&&errEl&&!errEl.hidden&&errEl.textContent.includes('本地服务未连接或响应超时')){
   errEl.hidden=true;
   errEl.textContent='';
  }
  const el=$p('#prodJobs');
  generationJobs=jobs;
  $p('[data-do="showResults"]').textContent=`生成记录（${jobs.length}）`;
  $p('#prodResultsTitle').textContent=`${session.workspace?.ip?.name||'当前 IP'} · 生成结果`;
  const signature=JSON.stringify(jobs);
  if(el.dataset.signature!==signature){
   el.dataset.signature=signature;
   el.innerHTML=jobs.map(j=>`<article class="prod-result-card" data-result-job="${esc(j.id)}"><div class="prod-result-media">${j.state==='success'?`<button type="button" class="video-poster-btn" data-play-video="/api/v1/production/ips/${ip}/jobs/${j.id}/file" style="position:relative;width:100%;aspect-ratio:9/16;border:0;border-radius:8px;overflow:hidden;background:#0f172a;cursor:pointer;padding:0;display:flex;align-items:center;justify-content:center;color:#fff">${j.image_id?`<img src="/api/v1/production/assets/${j.image_id}/file" alt="" loading="lazy" style="position:absolute;inset:0;width:100%;height:100%;object-fit:cover;opacity:.88">`:`<video src="/api/v1/production/ips/${ip}/jobs/${j.id}/file#t=0.1" preload="metadata" muted playsinline tabindex="-1" aria-hidden="true" style="position:absolute;inset:0;width:100%;height:100%;max-height:none;aspect-ratio:auto;object-fit:cover;opacity:.92;pointer-events:none"></video>`}<span style="position:relative;z-index:1;background:rgba(15,23,42,.72);padding:8px 14px;border-radius:999px;font-size:13px;font-weight:600">▶ 点击播放</span></button>`:`<div class="prod-result-placeholder">${esc(jobLabel(j))}</div>`}</div><div class="prod-result-info"><div class="prod-result-title"><strong title="${esc(j.title||'数字人口播')}">${esc(j.title||'数字人口播')}</strong><span class="prod-result-status ${j.state==='success'?'success':j.state==='failed'?'failed':'pending'}">${esc(jobLabel(j))}</span></div><p>${j.source_scene_id?'场景视频口播 · '+(j.source_engine==='seedance'?'Seedance 2.0':j.source_engine==='motion'?'原片动作迁移':j.source_engine==='direct'?'视频数字人':'WorkBuddy CLI')+' · 文案 #'+j.copy_id:j.image_id?'图片生成 · '+esc(j.image_name||('图片 #'+j.image_id)):j.avatar_name?'超级编导形象口播 · '+esc(j.avatar_name):'已有形象口播'}</p>${j.state==='video_ready'&&j.error?`<button type="button" class="btn small" data-retry-download="${esc(j.id)}">重试下载（不重新合成）</button><p class="prod-hint">${j.download_paused?'自动重试已暂停':j.download_retry_at?'等待下次自动重试':'将自动重试下载'}</p>`:''}${j.error?`<p class="prod-error">${esc(j.error)}</p>`:''}</div><div class="prod-result-actions">${j.state==='success'?`<a class="btn small" href="/api/v1/production/ips/${ip}/jobs/${j.id}/file?download=1">↓ 下载 MP4</a>`:''}${['success','failed'].includes(j.state)?`<button type="button" class="btn small danger prod-delete-result" data-delete-result="${esc(j.id)}">删除记录</button>`:''}</div></article>`).join('');
  }
  filterResults();
  }catch(e){
   if(session.id!==ip||requestID!==jobsRequest)return;
   jobsFailures++;retryDelay=Math.min(60000,5000*2**Math.min(jobsFailures,4));throw e;
  }finally{
   if(session.id===ip&&requestID===jobsRequest)jobsTimer=setTimeout(()=>loadJobs().catch(showGenerationError),retryDelay);
  }
 }
 async function uploadImage(f,name='',category=''){if(f.size>12*1024*1024)throw Error('图片最多12MB');const data=new FormData();data.set('file',f);data.set('name',name||f.name);data.set('category',category);const ip=session.id;const res=await fetch(`/api/v1/production/ips/${ip}/images`,{method:'POST',body:data,signal:AbortSignal.timeout(30000)});const body=await res.json();if(!res.ok||body.code!==0)throw Error(body.message||'上传失败');PhotoBatch.add(photo,body.data.id);photoSync();preview();}
 async function uploadLocalSliceVideo(f){
  if(!session.id)throw Error('请先在顶部选择或新建一个 IP');
  if(!f.size)throw Error('视频文件为空');
  const data=new FormData();
  data.set('file',f);
  toast(`正在上传「${f.name}」到「${session.workspace?.ip?.name||'当前IP'}」…`);
  const res=await fetch(`/api/v1/production/ips/${session.id}/slices/upload?auto_slice=${tab==='direct'?'0':'1'}${tab==='direct'?'':'&pipeline=1'}`,{method:'POST',body:data});
  const body=await res.json();
  if(!res.ok||body.code!==0)throw Error(body.message||'上传本地视频失败');
  selectedSliceVideoId=body.data.video_id;
  if(tab==='direct')rememberDirectVideo(selectedSliceVideoId);else rememberSliceVideo(selectedSliceVideoId);
  sliceScope='current';
  await loadSlices(false);
  toast(tab==='direct'?'上传成功，下一步选择文案':`已上传到「${session.workspace?.ip?.name||'当前IP'}」，正在后台自动切片 20 张…`);
 }
 const actions={
 returnWorkflow:async()=>showTab(workflow),
 previousStep:async()=>goStep(isDirect()&&workflowStep===4?1:workflowStep-1),nextStep:async()=>goStep(isDirect()&&workflowStep===1?4:workflowStep+1),
 importFromCart:async()=>actions.pickPipelineVideo(),
 pickPipelineVideo:async()=>openPipelinePicker(),
 removePipelineVideo:async()=>{if(!session.id||!selectedSliceVideoId)return;const v=findSliceVideo(selectedSliceVideoId);const ip=v?.ip_id||session.id;if(await ask(`从视频二创移出「${v?.title||'这条视频'}」？`,'',true,'只是不再在二创列表显示；视频文件、切片、选优和文案都保留，之后可以再选回来。')===null)return;await request(`/ips/${ip}/pipeline-videos/${selectedSliceVideoId}`,'DELETE');selectedSliceVideoId=0;rememberSliceVideo(0);await loadSlices(false);toast('已移出视频二创');},
 pickPhoto:async()=>{$p('#prodQuickImage').click();},
 openVoiceBinding:async()=>{if(!session.id)throw Error('请先选择或新建一个 IP');renderVoiceBinding();$p('#prodVoiceBindingDialog').showModal();const id=localStorage.getItem(voiceCloneStorageKey(session.id));if(id)pollVoiceClone(session.id,id).catch(e=>renderVoiceCloneState({state:'failed',error:e.message}));},
 closeVoiceBinding:async()=>{$p('#prodVoiceBindingDialog').close();},
 openVoiceLibrary:async()=>{$p('#prodVoiceBindingDialog').close();materialScope='all';page=1;await showTab('resources');},
 syncVoiceBinding:async()=>{const out=await syncSuperdirVoices($p('#prodVoiceBindingTeam').value);toast(`已关联超级编导已有声音：${out.voices} 个`);},
 startVoiceClone,
 clearBatch:async()=>{await saveBatchCopies();batchCopies.clear();batchSummary();},
 showResults:async()=>{if(!session.id)throw Error('请先选择 IP');resultFilter='all';await showTab('results');await loadJobs();$p('#prodResults').scrollIntoView({behavior:'smooth',block:'start'});},
 useBatch:async()=>{if(!batchCopies.size)throw Error('请先勾选文案');batchSummary();await showTab(workflow);},pickUploadedVideo:async()=>openVideoPicker(),pickSuperdirVideo:async()=>openSuperdirPicker(),pickClip:async()=>openClipPicker(),scrollSceneGen:async()=>$p('[data-workflow-panel="3"]')?.scrollIntoView({behavior:'smooth',block:'start'}),
 generate:async()=>{photoSync();if(sceneMake())return generateClipPairs();if(videoMake())return generateVideoPairs();const d=session.workspace.draft;if(photoPairs())return generatePairs();if(!d.image_id)throw Error('请先上传或选择一张图片');if(!d.voice_id)throw Error('请选择声音');if(!batchCopies.size&&!d.text.trim())throw Error('请填写文案或从文案池选择');await saveBatchCopies();if(!d.title.trim())session.change({title:d.text.trim().slice(0,30)});if(d.ratio!=='9:16'||d.avatar_id)session.change({ratio:'9:16',avatar_id:0});await session.save();const copy_ids=Array.from(batchCopies.keys());const revision=session.workspace.draft.revision;const key=JSON.stringify([session.id,revision,copy_ids]);if(!batchKeys.has(key))batchKeys.set(key,crypto.randomUUID().replaceAll('-',''));const jobs=await request(`/ips/${session.id}/batches`,'POST',{batch_id:batchKeys.get(key),revision,copy_ids});await loadJobs();toast(`已加入 ${jobs.length} 条生成任务，可在下方查看进度`);},
 create:createIP,deleteIP,save:async()=>{await session.save();toast('已保存当前IP的草稿与选择');},reload:async()=>{if(session.dirty&&(await ask('重新读取会放弃当前未保存修改，继续吗？','',true))===null)return;clearTimeout(draftSaveTimer);const dirty=session.dirty;session.dirty=false;try{session.storage?.removeItem(session.draftKey());await refreshWorkspace();}catch(e){session.dirty=dirty;session.backup();throw e;}},
 localIPAnimation:async()=>{
  if(!window.IPVideoBatch)throw Error('请刷新页面后重试');
  const rows=batchCopies.size?[...batchCopies.values()].map(c=>({title:c.title||'',text:c.body||''})):[{title:session.workspace.draft.title||'',text:session.workspace.draft.text||''}];
  await window.IPVideoBatch.importCopies(rows);
 },
 addCopy:async()=>{if(batchCopies.size)throw Error('多选文案已在文案库中，可直接批量生成');const d=session.workspace.draft;if(!d.title.trim())session.change({title:d.text.trim().slice(0,30)});const c=await request(`/ips/${session.id}/copies`,'POST',{title:d.title,body:d.text,category:$p('#prodCopyCategory').value});session.workspace.copy_category=c.category;session.change({copy_id:c.id});await session.save();toast('已存入文案库并归属当前 IP');},
 updateCopy:async()=>{const d=session.workspace.draft;if(!d.copy_id)throw Error('请先从文案库选择，或存入一篇文案');await request(`/ips/${session.id}/copies/${d.copy_id}`,'PATCH',{title:d.title,body:d.text,category:$p('#prodCopyCategory').value});await session.save();toast('已更新文案库，原始口播仍保留');},
 sync:async()=>{const out=await syncSuperdirVoices($p('#prodTeam').value);toast(`已核验并同步：${out.voices} 个音色、${out.avatars} 个形象`);},
 toggleKeepalive:async()=>{const next=!(superdirState?.enabled??true);superdirState=await request('/superdir/keepalive','PUT',{enabled:next});renderSuperdirStatus();toast(next?'已开启超级编导会话守护（20分/次）':'已关闭超级编导会话守护');},
 checkSuperdir:async()=>{superdirState=await request('/superdir/check','POST');renderSuperdirStatus();toast(superdirState.message,superdirState.status==='kicked_4017'||superdirState.status==='offline');},
 filterImages:async()=>{page=1;await loadImages();},resetImages:async()=>{page=1;$p('#prodImageQuery').value=$p('#prodImageFilter').value='';await loadImages();},filterVoices:async()=>{page=1;await loadVoices();},
 prev:async()=>{if(page>1){page--;await showTab(tab);}},next:async()=>{if(page*pageLimit<total){page++;await showTab(tab);}},
 clearImage:async()=>{photo.images=[];photoSync();preview();await loadImages();},
 upload:async()=>{const f=$p('#prodImageFile').files[0];if(!f)throw Error('请先选择图片');if(f.size>12*1024*1024)throw Error('图片最多12MB');const data=new FormData();data.set('file',f);data.set('name',$p('#prodImageName').value||f.name);data.set('category',$p('#prodImageCategory').value);data.set('ip_id',$p('#prodImageOwner').value||'0');const res=await fetch('/api/v1/production/library/images',{method:'POST',body:data,signal:AbortSignal.timeout(30000)});const body=await res.json();if(!res.ok||body.code!==0)throw Error(body.message||'上传失败');$p('#prodImageFile').value='';imageScope=body.data.ip_id?`ip:${body.data.ip_id}`:'unbound';renderMaterialScope();imageChecked.clear();page=1;await loadImages();toast(`已上传到图片库 · ${body.data.ip_id?ipName(body.data.ip_id):'未归属 IP'}`);},
 refreshSlices:async()=>{await loadSlices(tab!=='direct');toast('已刷新切片与 WorkBuddy 选优状态');},
 retrySlice20:async()=>{if(!selectedSliceVideoId)return;await api(`/videos/${selectedSliceVideoId}/frames/ensure20?mode=count&count=20`,'POST');await loadSlices(false);toast('已重新启动 20 张切片提取');},
 runWorkbuddyPick:async()=>{
  if(!selectedSliceVideoId)throw Error('请先选择一条已下载视频');
  const v=findSliceVideo(selectedSliceVideoId);
  const force=v?.pick?.status==='success';
  await api(`/videos/${selectedSliceVideoId}/frames/workbuddy?mode=count&count=20`,'POST',{force});
  toast('已启动 WorkBuddy CLI 选优，正在从 20 张切片中挑选 3 张最佳画面…');
  await loadSlices(false);
 },
 changeScene:async()=>{const v=findSliceVideo(selectedSliceVideoId);const indices=[...sceneSelection(v)];if(!indices.length)throw Error('请至少勾选一张优图');await window.SceneWorkflow.open(session.id,selectedSliceVideoId,session.workspace?.ip?.name||'当前IP',indices);},
 saveTop3ToIP:async()=>{
  const v=findSliceVideo(selectedSliceVideoId);
  const indices=(v?.pick?.top_frames||[]).map(t=>t.index);
  if(!indices.length)throw Error('请先用 WorkBuddy CLI 选出 3 张优图');
  await saveFramesToCurrentIP(selectedSliceVideoId,indices,false);
 },
 scrollToSceneTalk:async()=>{
  if(!selectedSliceVideoId)throw Error('请先选择一条视频');
  await window.SceneProduction?.open(session.id,selectedSliceVideoId,session.workspace?.ip?.name||'当前IP');
  const el=$p('#prodSceneTalkCard')||$p('#prodSceneTalk');
  if(el)el.scrollIntoView({behavior:'smooth',block:'start'});
 },
 openKaipaiView:async()=>{
  const navBtn=document.querySelector('[data-view="kaipai"]');
  if(navBtn)navBtn.click();
 }
 };
 $p('#prodQuickVideo').addEventListener('change',()=>run(async()=>{const files=Array.from($p('#prodQuickVideo').files);if(!files.length)return;try{loadMedia();const room=PhotoBatch.MAX_IMAGES-vids.images.length;if(files.length>room)toast(`最多 ${PhotoBatch.MAX_IMAGES} 条，本次只添加前 ${Math.max(room,0)} 条`,true);let n=0;for(const f of files.slice(0,Math.max(room,0))){toast(`正在上传「${f.name}」(${n+1}/${Math.min(files.length,room)})…`);const id=await uploadMakeVideo(f);PhotoBatch.add(vids,id);rememberDirectVideo(id);n++;photoSync();preview();}toast(`已添加 ${n} 条视频，当前共 ${vids.images.length} 条`);}finally{$p('#prodQuickVideo').value='';}}));
 $p('#prodQuickImage').addEventListener('change',()=>run(async()=>{const files=Array.from($p('#prodQuickImage').files);if(!files.length)return;try{const room=PhotoBatch.MAX_IMAGES-photo.images.length;if(files.length>room)toast(`最多 ${PhotoBatch.MAX_IMAGES} 张，本次只添加前 ${Math.max(room,0)} 张`,true);for(const f of files.slice(0,Math.max(room,0)))await uploadImage(f);await session.save();toast(`已添加，当前共 ${photo.images.length} 张图片`);}finally{$p('#prodQuickImage').value='';}}));
 $p('#prodSliceUploadFile').addEventListener('change',()=>run(async()=>{const file=$p('#prodSliceUploadFile').files[0];if(!file)return;try{await uploadLocalSliceVideo(file);}finally{$p('#prodSliceUploadFile').value='';}}));
 root.addEventListener('change',e=>{const t=e.target;
  if(t.dataset.imageCheck){const id=Number(t.dataset.imageCheck),a=(root._images||[]).find(x=>x.id===id);if(t.checked&&a)imageChecked.set(id,a.ip_id);else imageChecked.delete(id);t.closest('.prod-img-item')?.classList.toggle('checked',t.checked);renderImageSel();return;}
  if(t.dataset.imagePageAll!==undefined){for(const a of root._images||[]){if(t.checked)imageChecked.set(a.id,a.ip_id);else imageChecked.delete(a.id);}root.querySelectorAll('[data-image-check]').forEach(c=>{c.checked=t.checked;c.closest('.prod-img-item')?.classList.toggle('checked',t.checked);});renderImageSel();}});
 // 图片库搜索：输入即筛选（停顿 300ms），回车立即筛选。
 root.addEventListener('input',e=>{if(e.target.id!=='prodImageQuery'&&e.target.id!=='prodImageFilter')return;clearTimeout(imageSearchTimer);imageSearchTimer=setTimeout(()=>run(async()=>{page=1;await loadImages();}),300);});
 root.addEventListener('keydown',e=>{if(e.key==='Enter'&&(e.target.id==='prodImageQuery'||e.target.id==='prodImageFilter')){e.preventDefault();clearTimeout(imageSearchTimer);run(async()=>{page=1;await loadImages();});}});
 root.addEventListener('change',e=>{
  if(e.target.id==='prodMaterialScope'){if(tab==='images'){imageScope=e.target.value;imageChecked.clear();}else materialScope=e.target.value;page=1;poolSignature='';run(async()=>{if(tab==='copies')await loadPool();else if(tab==='images')await loadImages();else if(tab==='resources')await loadVoices();});return;}
  if(e.target.dataset.bindAsset){const id=Number(e.target.dataset.bindAsset),ipID=Number(e.target.value);run(async()=>{await request(`/library/assets/${id}/binding`,'PATCH',{ip_id:ipID});if(tab==='images')await loadImages();else await loadVoices();toast(`素材归属已改为「${ipName(ipID)}」`);});return;}
  if(e.target.dataset.wbCheck!==undefined){const idx=Number(e.target.dataset.wbCheck);if(e.target.checked)wbState.checked.add(idx);else wbState.checked.delete(idx);renderWorkbench(wbState.job);return;}if(!e.target.dataset.batchCopy)return;const id=Number(e.target.dataset.batchCopy);if(e.target.checked){if(batchCopies.size>=20){e.target.checked=false;toast('每批最多20篇文案',true);return;}const cp=root._copies.find(c=>c.id===id);batchCopies.set(id,{title:cp.title||'未命名文案',body:cp.body||'',category:cp.category||''});}else {if(batchCopies.get(id)?.dirty){e.target.checked=true;run(async()=>{await saveBatchCopy(id);batchCopies.delete(id);batchSummary();});return;}batchCopies.delete(id);}batchSummary();});
 root.addEventListener('input',e=>{if(!session.id)return;const fields={prodTitle:'title',prodText:'text',prodSpeed:'speed',prodRatio:'ratio',prodSubtitle:'subtitle',prodVoice:'voice_id'};const key=fields[e.target.id];if(!key)return;session.change({[key]:['speed','voice_id'].includes(key)?Number(e.target.value):e.target.value});autosaveDraft();saved();updateMakeSummary();if(key==='voice_id'){rememberVoice(Number(e.target.value));preview();session.save().then(saved).catch(showGenerationError);}});
 $p('#prodCopySearch').oninput=e=>{copyQuery=e.target.value.trim();clearTimeout(copySearchTimer);copySearchTimer=setTimeout(()=>run(async()=>{page=1;await loadPool();}),250);};
 $p('#prodIP').onchange=()=>run(async()=>{const n=Number($p('#prodIP').value);if(!n){$p('#prodIP').value=String(session.id);return;}await saveBatchCopies();await session.switchIP(n);batchCopies.clear();wbState.copyId=0;wbState.job=null;wbState.checked.clear();clearTimeout(wbState.timer);if($p('#wbSourceTitle'))$p('#wbSourceTitle').value='';if($p('#wbSourceText'))$p('#wbSourceText').value='';selectedSliceVideoId=0;localStorage.setItem('productionIP',String(n));page=1;for(const id of ['prodImageQuery','prodImageFilter','prodImageName','prodImageCategory','prodImageFile'])$p('#'+id).value='';$p('#prodImageOwner').value='0';imageScope='current';imageChecked.clear();renderDraft();await showTab(tab);});
 root.addEventListener('change',e=>{if(!e.target.matches('[data-scene-frame]'))return;const selected=sceneSelection(findSliceVideo(selectedSliceVideoId)),index=Number(e.target.dataset.sceneFrame);if(e.target.checked)selected.add(index);else selected.delete(index);const lbl=e.target.closest('.pl-scene-chk');if(lbl){lbl.classList.toggle('checked',e.target.checked);const sp=lbl.querySelector('span');if(sp)sp.textContent=e.target.checked?'✓ 参与换装':'勾选换装';}window.SceneWorkflow?.refreshBar();});
 root.addEventListener('click',e=>{
  const zoomImg=e.target.closest('[data-zoom-src]');
  if(zoomImg){
   const dlg=$p('#prodSliceZoomDialog');
   $p('#prodSliceZoomImg').src=zoomImg.dataset.zoomSrc;
   $p('#prodSliceZoomTitle').textContent=zoomImg.dataset.zoomTitle||'切片预览';
   dlg.showModal();
   return;
  }
  const b=e.target.closest('button');if(!b||b.disabled)return;
  if(b.dataset.copyOpen){openCopyDetail(b.dataset.copyOpen);return;}
  if(b.dataset.copyDelete){run(async()=>{await deleteLibraryCopy(b.dataset.copyDelete);});return;}
  if(b.dataset.copyDetailTab==='body'){showCopyDetailTab('body');return;}
  if(b.dataset.do==='pickPhoto'){$p('#prodQuickImage').click();return;}
  if(b.dataset.do==='pickVideo'){$p('#prodQuickVideo').click();return;}
  if(b.dataset.ppPlay){playClip(b.dataset.ppPlay,b.dataset.ppTitle||'视频');return;}
  if(media()&&(b.dataset.ppRemove||b.dataset.ppMove||b.dataset.ppMode||b.dataset.ppCell||b.dataset.ppCol||b.dataset.ppRow!==undefined)){const copies=photoCopies(),st=media();
   if(b.dataset.ppRemove)PhotoBatch.remove(st,b.dataset.ppRemove);else if(b.dataset.ppMove)PhotoBatch.move(st,b.dataset.ppMove,Number(b.dataset.dir));else if(b.dataset.ppMode)PhotoBatch.setMode(st,copies,b.dataset.ppMode);
   else if(b.dataset.ppCell){const [i,c]=b.dataset.ppCell.split(':');PhotoBatch.toggle(st,copies,PhotoBatch.id(st,i),Number(c));}else if(b.dataset.ppCol)PhotoBatch.toggleLine(st,copies,{image:PhotoBatch.id(st,b.dataset.ppCol)});else PhotoBatch.toggleLine(st,copies,{copy:Number(b.dataset.ppRow)});
   photoSync();saved();preview();return;}
  if(b.dataset.do==='uploadSliceVideo'){if(!session.id){toast('请先在顶部选择或新建一个 IP',true);return;}$p('#prodSliceUploadFile').click();return;}
  run(async()=>{
   if(b.dataset.deleteResult){
    const ip=session.id,id=b.dataset.deleteResult;
    if(await ask('删除这条生成记录？','',true,'从生成结果中移除，并关闭此记录的播放和下载入口；保留源素材、文案和超级编导形象。')===null)return;
    await request(`/ips/${ip}/jobs/${id}`,'DELETE');
    if(session.id===ip)await loadJobs();
    toast('生成记录已删除');return;
   }
   if(b.dataset.workflowStep){goStep(b.dataset.workflowStep);return;}
   if(b.dataset.framePage){framePage+=b.dataset.framePage==='next'?1:-1;renderFramePage();return;}
   if(b.dataset.sceneOne){
    const idx=Number(b.dataset.sceneOne);
    const v=findSliceVideo(selectedSliceVideoId);
    const sel=sceneSelection(v);
    sel.clear();sel.add(idx);
    root.querySelectorAll('[data-scene-frame]').forEach(cb=>{
     const on=Number(cb.dataset.sceneFrame)===idx;
     cb.checked=on;
     const lbl=cb.closest('.pl-scene-chk');
     if(lbl){lbl.classList.toggle('checked',on);const sp=lbl.querySelector('span');if(sp)sp.textContent=on?'✓ 参与换装':'勾选换装';}
    });
    window.SceneWorkflow?.refreshBar();
    await window.SceneWorkflow.open(session.id,selectedSliceVideoId,session.workspace?.ip?.name||'当前IP',[idx],{autoStart:false});
    return;
   }
   if(b.dataset.sliceVideo){
    selectedSliceVideoId=Number(b.dataset.sliceVideo);framePage=1;
    rememberSliceVideo(selectedSliceVideoId);
    const v=findSliceVideo(selectedSliceVideoId);
    if(tab!=='direct'&&v&&v.slice?.status==='not_started'){
     await api(`/videos/${selectedSliceVideoId}/frames/ensure20?mode=count&count=20`,'POST');
     await loadSlices(false);
    }else{
     renderSlices();
    }
    return;
   }
   if(b.dataset.sliceScope){
    sliceScope=b.dataset.sliceScope;
    renderSlices();
    return;
   }
   if(b.dataset.useFrame){
    await saveFramesToCurrentIP(selectedSliceVideoId,[Number(b.dataset.useFrame)],true);
    return;
   }
   if(b.dataset.saveFrame){
    await saveFramesToCurrentIP(selectedSliceVideoId,[Number(b.dataset.saveFrame)],false);
    return;
   }
   if(b.dataset.toggleTop3){
    const idx=Number(b.dataset.toggleTop3);
    const v=findSliceVideo(selectedSliceVideoId);
    const cur=(v?.pick?.top_frames||[]).map(t=>t.index);
    let next;
    if(cur.includes(idx)){
     next=cur.filter(x=>x!==idx);
     if(!next.length)throw Error('精选至少保留 1 张切片');
    }else{
     next=cur.length>=3?[...cur.slice(0,2),idx]:[...cur,idx];
    }
    await api(`/videos/${selectedSliceVideoId}/frames/workbuddy?mode=count&count=20`,'PUT',{indices:next});
    await loadSlices(false);
    toast(`已更新精选优图（第 ${next.join('、')} 张）`);
    return;
   }
   if(b.dataset.copyDetailTab){
    if(b.dataset.copyDetailTab==='related'&&detailCopyId)await toggleCopyRelations(detailCopyId,b);
    else if(b.dataset.copyDetailTab==='edit'&&detailCopyId>0&&wbState.copyId!==detailCopyId)await pickWorkbenchCopy(detailCopyId,wbState.mode);
    else showCopyDetailTab(b.dataset.copyDetailTab);
    return;
   }
   if(b.hasAttribute('data-copy-new')){detailCopyId=-1;wbState.copyId=0;copyDetailTab='edit';$p('#wbSourceTitle').value='';$p('#wbSourceText').value='';renderCopyDetail();$p('#wbSourceTitle').focus({preventScroll:true});return;}
   if(b.hasAttribute('data-copy-save-source')){
    const body=$p('#wbSourceText').value.trim();if(!body)throw Error('请先填写文案正文');
    const c=await request('/library/copies','POST',{ip_id:session.id||0,title:$p('#wbSourceTitle').value.trim(),body,category:''});
    detailCopyId=c.id;copyDetailTab='body';copyQuery='';$p('#prodCopySearch').value='';page=1;await loadPool();toast('文案已保存');return;
   }
   if(b.dataset.wbMode){setWbMode(b.dataset.wbMode);return;}
   if(b.dataset.wbPick){const [cid,m]=b.dataset.wbPick.split(':');await pickWorkbenchCopy(cid,m);return;}
   if(b.dataset.wbRun){await runWorkbench(b.dataset.wbRun);return;}
   if(b.dataset.wbSave){await saveWorkbenchVariant(Number(b.dataset.wbSave));return;}
   if(b.hasAttribute('data-wb-save-checked')){await saveCheckedWorkbenchVariants();return;}
   if(b.dataset.wbCopy){const v=wbState.job?.variants?.[Number(b.dataset.wbCopy)];if(v){await navigator.clipboard.writeText(v.body||'');toast('文案已复制');}return;}
   if(b.dataset.wbUse){await useWorkbenchVariant(Number(b.dataset.wbUse));return;}
   if(b.dataset.bindSuperdirVoice){const voice=await selectCurrentVoice(Number(b.dataset.bindSuperdirVoice));toast(`已绑定并选用「${voice.name}」`);return;}
   if(b.dataset.copyRel){await toggleCopyRelations(Number(b.dataset.copyRel),b);return;}
   if(b.dataset.relatedCopy){const c=root._relatedCopies?.get(Number(b.dataset.relatedCopy));if(c)await chooseCopy(c);return;}
   if(b.dataset.do==='startVoiceClone'){await startVoiceClone(b);return;}
   if(b.dataset.do){await actions[b.dataset.do]?.();return;}
   if(b.dataset.tab){page=1;await showTab(b.dataset.tab);return;}
   if(b.dataset.pool){pool=b.dataset.pool;page=1;await loadPool();return;}
   if(b.dataset.copyOrigin){copyOrigin=b.dataset.copyOrigin;page=1;poolSignature='';await loadPool();return;}
   if(b.dataset.copy){await chooseCopy(root._copies.find(c=>c.id===Number(b.dataset.copy)));return;}
   if(b.dataset.import){const c=await request(`/ips/${session.id}/copies`,'POST',{source_video_id:Number(b.dataset.import),category:''});await chooseCopy(c);return;}
   if(b.dataset.imageCategory){const a=root._images.find(c=>c.id===Number(b.dataset.imageCategory));const v=await ask('图片分类（留空为未分类）',a.category);if(v===null)return;await request(`/library/assets/${a.id}`,'PATCH',{name:a.name,category:v});await loadImages();return;}
   if(b.dataset.imageSel){if(b.dataset.imageSel==='all')await selectAllImages();else if(b.dataset.imageSel==='none'){imageChecked.clear();await loadImages();}else await deleteCheckedImages();return;}
   if(b.dataset.imageDelete){const a=root._images.find(c=>c.id===Number(b.dataset.imageDelete));if(!a||!confirm(`确定删除图片「${a.name||'未命名图片'}」吗？`))return;await request('/library/images/delete','POST',{ip_id:a.ip_id,ids:[a.id]});imageChecked.delete(a.id);if(photo?.images)photo.images=photo.images.filter(id=>id!==a.id);await loadImages();toast('已删除图片');return;}
   if(b.dataset.playVideo){const v=document.createElement('video');v.controls=true;v.autoplay=true;v.playsInline=true;v.src=b.dataset.playVideo;b.replaceWith(v);return;}
   if(b.dataset.voice){await selectCurrentVoice(Number(b.dataset.voice));await loadVoices();return;}
   if(b.dataset.avatar){session.change({avatar_id:Number(b.dataset.avatar),image_id:0});preview();renderResources();return;}
   if(b.dataset.image){await chooseImage(root._images.find(a=>a.id===Number(b.dataset.image)));return;}
  });
 });
 window.addEventListener('beforeunload',e=>{if(session.dirty){e.preventDefault();e.returnValue='';}});
 window.Production={goStep,showTab,open:(targetTab='')=>run(async()=>{loadSuperdirStatus();const nextTab=targetTab||(['copies','images','resources'].includes(tab)?workflow:tab);if(initialized){await showTab(nextTab);return;}ips=await request('/ips');ipOptions();if(ips.length){let remembered;try{remembered=Number(localStorage.getItem('productionIP'));}catch{}const chosen=ips.find(i=>i.id===remembered)||ips[0];await session.switchIP(chosen.id);ipOptions();renderDraft();await showTab(nextTab);}else if(['copies','images','resources'].includes(nextTab)){$p('#prodEmpty').hidden=true;$p('#prodWorkspace').hidden=false;await showTab(nextTab);}initialized=true;})};
 if(!root.hidden)window.Production.open();
})();
