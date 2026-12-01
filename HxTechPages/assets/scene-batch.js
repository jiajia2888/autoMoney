'use strict';
(function(root){
 function inputs(base,engines,styles,models){
  if(!engines.length||!styles.length||!base.indices.length)throw Error('请选择底图、至少一个引擎和一种风格');
  return [...new Set(engines)].flatMap(engine=>[...new Set(styles)].map(style=>({...base,engine,style,...(engine==='platform'?models:{})})));
 }
 function plan(inputs,newID){return inputs.map(input=>({input:{...input,id:newID()},accepted:false}));}
 async function submit(entries,send,changed=()=>{}){
  await Promise.allSettled(entries.filter(e=>!e.accepted).map(async e=>{
   try{await send(e.input);e.accepted=true;delete e.error;}
   catch(err){e.error=err.message||String(err);}
   changed();
  }));
  return {accepted:entries.filter(e=>e.accepted).length,failed:entries.filter(e=>!e.accepted)};
 }
 function videoProgress(item={},combo=null,engine='seedance'){
  if(engine==='workbuddy'){
   const status=item.video_status||'not_started';
   if(status==='succeeded')return {value:100,label:item.video_stage||'WorkBuddy 10秒视频已完成',state:status};
   if(status==='failed')return {value:Math.max(0,Number(item.video_progress)||0),label:item.video_stage||item.video_error||'WorkBuddy 10秒视频生成失败',state:status};
   return {value:Math.max(0,Math.min(99,Number(item.video_progress)||0)),label:item.video_stage||'等待生成 WorkBuddy 10秒视频',state:status};
  }
  const status=combo?.status||'not_started',stage=combo?.stage||'';
  if(status==='succeeded')return {value:100,label:'Seedance 2.0 10秒视频已完成',state:status};
  if(status==='failed')return {value:0,label:combo?.error||'Seedance 2.0 视频生成失败',state:status};
  let value=5;
  if(/上传/.test(stage))value=20;
  if(/申请.*加白/.test(stage))value=35;
  if(/已加白.*提交/.test(stage))value=50;
  if(/渲染中/.test(stage))value=65;
  if(/完成/.test(stage))value=95;
  return {value,label:stage||'准备生成 Seedance 2.0 10秒视频',state:status};
 }
 // The library video a step-3 card stands for: same scene job, same image number and same
 // engine, newest version first. Combined/motion clips (no image number) never match a card.
 function clipForCard(videos,jobId,index,engine){
  return (videos||[]).filter(v=>v.scene_id===jobId&&Number(v.source_image_index)===Number(index)&&(!engine||v.engine===engine))
   .sort((a,b)=>String(b.created_at).localeCompare(String(a.created_at)))[0]||null;
 }
 function videoQueue(targets,engineOf){
  return targets.map((target,index)=>{
   const engine=engineOf(target);
   const waitForSeedance=engine==='seedance'&&targets.slice(index+1).some(next=>next.j.id===target.j.id&&engineOf(next)==='seedance');
   return {...target,videoEngine:engine,waitForSeedance};
  });
 }
 const api={inputs,plan,submit,videoProgress,clipForCard,videoQueue};if(typeof module==='object'&&module.exports)module.exports=api;else root.SceneBatch=api;
})(globalThis);
