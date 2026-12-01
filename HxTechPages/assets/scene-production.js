'use strict';
(() => {
 const dialog=document.createElement('section');dialog.id='sceneProductionDialog';dialog.hidden=true;dialog.open=false;dialog.close=()=>{dialog.hidden=true;dialog.open=false;dialog.dispatchEvent(new Event('close'));};
 dialog.innerHTML=`<div class="dialog-heading"><h2>场景视频＋文案 → 超级编导</h2><button type="button" class="btn" data-talk-close>收起</button></div><p data-talk-scope></p><p class="prod-error" data-talk-error role="alert" hidden></p><div class="form-columns"><label>选择已生成的场景视频<select data-talk-video></select></label><label>从文案池选择<select data-talk-copy></select></label></div><video data-talk-preview controls playsinline preload="metadata" style="width:180px;max-height:260px"></video><p data-talk-body style="white-space:pre-wrap;max-height:220px;overflow:auto"></p><div class="form-columns"><label>当前IP的超级编导声音<select data-talk-voice></select></label><label>语速<input data-talk-speed type="number" min="0.5" max="2" step="0.1" value="1"></label></div><p class="muted">首次使用此视频会创建超级编导极速视频形象（1:1复刻视频动作与表情，保留原片清晰语音训练口型，不做本地硬循环拼接，由超级编导云端按正放＋倒放连贯衔接）。同一视频通过建模后可复用于其他文案；建模、配音及合成按超级编导实际用量计费。</p><button class="btn primary" data-talk-submit>关联并用超级编导生成</button><p data-talk-status role="status"></p><div data-talk-jobs></div>`;
 document.body.append(dialog);
 const q=s=>dialog.querySelector(s),call=(p,m='GET',b)=>api('/production'+p,m,b);
 let scope=null,epoch=0,timer=null,busy=false,clips=[],copies=[],requestKeys=new Map(),lastJobSignature='',anchor=null,trackedJob='',jobsRequest=0;
 const states={new:'准备视频形象',video_model_submitting:'视频建模提交待核对',video_model_waiting:'视频形象训练/审核中',video_model_ready:'视频形象就绪',tts_submitting:'配音提交待核对',tts_waiting:'正在生成配音',audio_ready:'配音完成',compose_submitting:'成片提交待核对',composing:'正在合成口播',video_ready:'正在验收成片',success:'成片已完成',failed:'失败'};
 const error=e=>{q('[data-talk-error]').hidden=!e;q('[data-talk-error]').textContent=e?.message||e||'';};
 function progress(job){
  const stages={new:0,video_model_submitting:1,video_model_waiting:1,video_model_ready:2,tts_submitting:2,tts_waiting:2,audio_ready:3,compose_submitting:3,composing:3,video_ready:4,success:5};
  const step=stages[job.state],failed=job.state==='failed',known=step!==undefined;
  const label=states[job.state]||'正在读取任务状态';
  return `<span class="talk-progress${failed?' is-failed':''}"><span class="talk-progress-heading"><strong>${esc(label)}</strong><span>${failed?'任务已停止':known?`${step}/5 阶段已完成`:'等待状态更新'}</span></span>${failed?'':`<progress max="5"${known?` value="${step}"`:''} aria-label="${esc(label)}"></progress>`}<span class="talk-progress-note">${failed?'请查看下方失败原因。':'准备视频 → 形象训练 → 配音 → 合成 → 验收'}${job.state==='success'?' · 成片可在下方播放、下载。':failed?'':' · 可收起窗口，稍后回来查看。'}</span></span>`;
 }
 function preview(){const clip=clips.find(c=>c.key===q('[data-talk-video]').value),copy=copies.find(c=>c.key===q('[data-talk-copy]').value);const v=q('[data-talk-preview]');if(clip&&v.getAttribute('src')!==clip.url){v.src=clip.url;v.poster=clip.poster;}v.hidden=!clip;q('[data-talk-body]').textContent=copy?.body||'请选择要让人物说出的文案';}
 function scheduleJobs(s,token){clearTimeout(timer);if(dialog.open&&scope===s&&token===epoch)timer=setTimeout(()=>jobs(s,token).catch(e=>{if(scope!==s||token!==epoch)return;error('进度暂时未更新：'+(e.message||e));scheduleJobs(s,token);}),5000);}
 function groupResults(list){
  const sorted=[...list].sort((a,b)=>new Date(b.created_at)-new Date(a.created_at)||String(b.id).localeCompare(String(a.id)));
  const active=sorted.filter(j=>!['success','failed'].includes(j.state));
  const finished=sorted.filter(j=>['success','failed'].includes(j.state));
  const latest=finished.find(j=>j.state==='success')||finished[0];
  return {active,latest,history:finished.filter(j=>j!==latest)};
 }
 function resultCard(j,s,eager=false){
  const terminal=['success','failed'].includes(j.state);
  return `<article class="prod-card" data-talk-result="${esc(j.id)}"><strong>${esc(j.title)} · ${esc(states[j.state]||j.state)}</strong><p>${j.source_engine==='seedance'?'Seedance 2.0':j.source_engine==='motion'?'原片动作迁移':'WorkBuddy CLI'} · 文案 #${j.copy_id} · ${esc(new Date(j.created_at).toLocaleString('zh-CN'))}</p><details><summary>已关联的文案快照</summary><p style="white-space:pre-wrap">${esc(j.text)}</p></details>${j.error?`<p class="prod-error">${esc(j.error)}</p>`:''}${j.state==='success'?`<video controls playsinline preload="${eager?'metadata':'none'}" style="max-width:240px" src="/api/v1/production/ips/${s.ip}/jobs/${j.id}/file"></video>`:''}<p>${j.state==='success'?`<a class="btn small" href="/api/v1/production/ips/${s.ip}/jobs/${j.id}/file?download=1">下载口播成片</a> `:''}${terminal?`<button type="button" class="btn small" data-talk-delete="${esc(j.id)}">删除${j.state==='success'?'成片':'记录'}</button>`:''}</p></article>`;
 }
 async function jobs(s,token){
  const request=++jobsRequest,list=await call(`/ips/${s.ip}/jobs`);if(scope!==s||token!==epoch||request!==jobsRequest)return;
  const linked=list.filter(j=>j.source_scene_id);
  const current=linked.find(j=>j.id===trackedJob)||linked.filter(j=>Number(j.source_video_id)===Number(s.video)).sort((a,b)=>new Date(b.created_at)-new Date(a.created_at))[0];
  if(current){trackedJob=current.id;q('[data-talk-status]').innerHTML=progress(current);}
  else{trackedJob='';q('[data-talk-status]').textContent='选择视频、文案和声音后生成，关联会保存在任务中。';}
  const signature=JSON.stringify(linked);
  if(signature!==lastJobSignature){
   const historyOpen=!!q('[data-talk-history]')?.open;
   lastJobSignature=signature;const {active,latest,history}=groupResults(linked);
   q('[data-talk-jobs]').innerHTML=(active.length?`<h3>正在生成（${active.length}）</h3>${active.map(j=>resultCard(j,s)).join('')}`:'')+(latest?`<h3>${latest.state==='success'?'最新成片':'最新记录'}</h3>${resultCard(latest,s,true)}`:'')+(history.length?`<details data-talk-history${historyOpen?' open':''}><summary>历史成片（${history.length}）</summary>${history.map(j=>resultCard(j,s)).join('')}</details>`:'')||'<p class="muted">还没有关联生成记录。</p>';
   const historyEl=q('[data-talk-history]');if(historyEl)historyEl.addEventListener('toggle',()=>{if(!historyEl.open)historyEl.querySelectorAll('video').forEach(v=>v.pause());});
  }
  scheduleJobs(s,token);
 }
 q('[data-talk-jobs]').onclick=async e=>{
  const button=e.target.closest('[data-talk-delete]');if(!button||!scope||button.disabled)return;
  if(!confirm('删除这条成片记录？删除后将从成片列表移除，原视频、文案和声音保留。本机任务文件保留用于追溯。'))return;
  const s=scope,token=epoch,id=button.dataset.talkDelete;button.disabled=true;clearTimeout(timer);jobsRequest++;error('');
  try{
   await call(`/ips/${s.ip}/jobs/${id}`,'DELETE');
   for(const [key,value] of requestKeys)if(value===id)requestKeys.delete(key);
   if(scope!==s||token!==epoch)return;
   if(trackedJob===id)trackedJob='';
   await jobs(s,token);toast('成片记录已删除');
  }catch(e){if(scope===s&&token===epoch){error(e);scheduleJobs(s,token);}}
  finally{button.disabled=false;}
 };
 async function open(ip,video,name,preferred={}){
  window.Production?.goStep(5);
  if(busy)throw Error('正在提交，请稍候');clearTimeout(timer);const token=++epoch,s={ip,video,name};scope=s;clips=[];copies=[];lastJobSignature='';trackedJob='';error('');q('[data-talk-status]').textContent='正在读取场景视频、文案和声音…';q('[data-talk-submit]').disabled=true;
  q('[data-talk-video]').innerHTML='';q('[data-talk-copy]').innerHTML='';q('[data-talk-voice]').innerHTML='';q('[data-talk-jobs]').innerHTML='';q('[data-talk-body]').textContent='';q('[data-talk-preview]').hidden=true;
  q('[data-talk-scope]').textContent=`归属IP：${name} · 原片 #${video}`;(anchor?.host?.isConnected&&anchor.ip===ip?anchor.host:document.querySelector('main')).append(dialog);dialog.hidden=false;dialog.open=true;dialog.scrollIntoView({block:'start',behavior:'smooth'});
  try{
   const [library,w,pool]=await Promise.all([call(`/ips/${ip}/scene-videos/import`,'POST'),call(`/ips/${ip}/workspace`),call(`/ips/${ip}/copies?page=1`)]);
   if(scope!==s||token!==epoch)return;
   clips=library.map(v=>({key:v.id,id:v.scene_id,clip:v.id,engine:v.engine,url:v.url,poster:`/api/v1/production/ips/${ip}/scene-videos/${v.id}/poster`,label:`${v.saved?'已入库':'待入库'} · ${v.engine==='seedance'?'Seedance 2.0':v.engine==='motion'?'原片动作迁移':'WorkBuddy CLI'} · ${new Date(v.created_at).toLocaleString('zh-CN')} · ${v.seconds}秒${v.source_image_index?" · 图片 #"+v.source_image_index:""} · 原片#${v.source_video_id}`}));
   const seen=new Set(copies.map(c=>c.copy_id).filter(Boolean));let poolPage=pool;
   // Include every pool page so older associated copy remains selectable.
   for(let page=1;;page++){
    if(page>1)poolPage=await call(`/ips/${ip}/copies?page=${page}`);
    if(scope!==s||token!==epoch)return;
    for(const c of poolPage.items||[])if(!seen.has(c.id)){seen.add(c.id);copies.push({...c,copy_id:c.id,key:'pool:'+c.id,label:'文案池 · '+c.title});}
    if(page*24>=poolPage.total||!poolPage.items?.length)break;
   }
   q('[data-talk-video]').innerHTML=clips.length?clips.map(c=>`<option value="${c.key}">${esc(c.label)}</option>`).join(''):'<option value="">当前原片尚无场景视频，请先在换场景中生成视频</option>';
   q('[data-talk-copy]').innerHTML=copies.length?copies.map(c=>`<option value="${c.key}">${esc(c.label)}</option>`).join(''):'<option value="">请先把文案存入文案库并绑定当前 IP</option>';
   const preferredClip=clips.find(c=>preferred.clip?c.clip===preferred.clip:c.id===preferred.job&&c.engine===preferred.engine);if(preferredClip)q('[data-talk-video]').value=preferredClip.key;
   if(preferred.index!==undefined&&copies.some(c=>c.key==='variant:'+preferred.index))q('[data-talk-copy]').value='variant:'+preferred.index;
   const voices=w.assets.filter(a=>a.kind==='voice'&&a.available);q('[data-talk-voice]').innerHTML=voices.length?voices.map(v=>`<option value="${v.id}">${esc(v.name)}</option>`).join(''):'<option value="">请先在生产流水线同步当前IP的音色</option>';
   if(voices.some(v=>v.id===w.draft.voice_id))q('[data-talk-voice]').value=w.draft.voice_id;q('[data-talk-speed]').value=w.draft.speed||1;
   q('[data-talk-submit]').disabled=!(clips.length&&copies.length&&voices.length);q('[data-talk-status]').textContent='选择视频、文案和声音后生成，关联会保存在任务中。';preview();await jobs(s,token);
  }catch(e){if(scope===s)error(e);}
 }
 q('[data-talk-close]').onclick=()=>dialog.close();dialog.addEventListener('close',()=>{clearTimeout(timer);if(!busy){epoch++;scope=null;}});
 q('[data-talk-video]').onchange=preview;q('[data-talk-copy]').onchange=preview;
 q('[data-talk-submit]').onclick=async()=>{
  if(busy||!scope)return;const s=scope,token=epoch,clip=clips.find(c=>c.key===q('[data-talk-video]').value),copy=copies.find(c=>c.key===q('[data-talk-copy]').value),voice=Number(q('[data-talk-voice]').value),speed=Number(q('[data-talk-speed]').value);
  if(!clip||!copy||!voice||speed<0.5||speed>2){error('请选择完整的视频、文案和声音，语速范围0.5至2倍');return;}
  if(!confirm(`将使用「${copy.title}」和当前选定声音生成口播。首次使用此视频将按原视频时长与清晰人声提交超级编导建模（不做本地硬循环补足），云端自动正放＋倒放连贯合成口型。确认生成？`))return;
  busy=true;q('[data-talk-submit]').disabled=true;error('');q('[data-talk-status]').innerHTML='<span class="talk-progress"><strong>正在关联文案、提交生成任务…</strong><progress max="5" aria-label="正在提交生成任务"></progress></span>';
  try{
   if(!copy.copy_id){const v=await call(`/ips/${s.ip}/copy-variants/${s.video}/copies/${copy.index}`,'POST');const saved=v.variants[copy.index];if(saved.body!==copy.body)throw Error('裂变文案已更新，请关闭后重新选择');copy.copy_id=saved.copy_id;}
   const signature=JSON.stringify([s.ip,clip.key,copy.copy_id,copy.body,voice,speed]);if(!requestKeys.has(signature))requestKeys.set(signature,crypto.randomUUID().replaceAll('-',''));
   await call(`/ips/${s.ip}/scene-videos/${clip.clip}/save`,'POST');
   const job=await call(`/ips/${s.ip}/scene-videos/${clip.clip}/production-jobs`,'POST',{id:requestKeys.get(signature),engine:clip.engine,copy_id:copy.copy_id,voice_id:voice,speed,text:copy.body});
   if(scope===s){trackedJob=job.id;q('[data-talk-status]').innerHTML=progress(job);await jobs(s,token);}toast('已关联文案，超级编导任务已排队');
  }catch(e){if(scope===s){q('[data-talk-status]').textContent='暂未确认生成进度，请查看提示后重新读取。';error(e);}}finally{busy=false;if(scope===s)q('[data-talk-submit]').disabled=false;}
 };
 window.SceneProduction={open,mount(host,ctx){anchor={host,...ctx};if(scope?.ip===ctx.ip&&scope?.video===ctx.video){host.append(dialog);}else{dialog.close();}}};
})();
