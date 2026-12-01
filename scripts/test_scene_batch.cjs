const test=require('node:test'),assert=require('node:assert/strict');
const batch=require('../HxTechPages/assets/scene-batch.js');
test('all engine/style combinations carry selected frames and reference, platform models stay scoped',()=>{
 const base={video_id:3027,indices:[6,17],mode:'both',prompt:'自然光',outfit_ref:'ref'},models={image_model:'seedream',video_model:'seedance'};
 const inputs=batch.inputs(base,['workbuddy','platform'],['study','business','speech'],models);
 assert.equal(inputs.length,6);assert.equal(inputs.reduce((n,i)=>n+i.indices.length,0),12);
 assert.equal(new Set(inputs.map(i=>i.engine+':'+i.style)).size,6);
 for(const i of inputs){assert.equal(i.outfit_ref,'ref');assert.equal(i.prompt,'自然光');assert.deepEqual(i.indices,[6,17]);assert.equal(i.image_model,i.engine==='platform'?'seedream':undefined);}
 assert.throws(()=>batch.inputs(base,[],['study'],models));assert.throws(()=>batch.inputs(base,['workbuddy'],[],models));
});
test('parallel partial acceptance only retries failed combinations with original IDs',async()=>{
 let n=0;const entries=batch.plan(batch.inputs({indices:[6]},['workbuddy','platform'],['study','speech'],{}),()=>String(++n));
 const pending=[],calls=[];
 const first=batch.submit(entries,input=>{calls.push(input.id);return new Promise((resolve,reject)=>pending.push({resolve,reject}));});
 assert.equal(pending.length,4);pending[0].resolve({});pending[1].reject(Error('response lost'));pending[2].resolve({});pending[3].resolve({});
 const report=await first;assert.equal(report.accepted,3);assert.equal(report.failed.length,1);
 const restored=JSON.parse(JSON.stringify(entries));const retry=[];
 const final=await batch.submit(restored,async input=>retry.push(input.id));assert.deepEqual(retry,['2']);assert.equal(final.accepted,4);assert.equal(final.failed.length,0);
});
test('video progress exposes real workbuddy and seedance stages',()=>{
 assert.deepEqual(batch.videoProgress({video_status:'running',video_progress:25,video_stage:'WorkBuddy生成中'},null,'workbuddy'),{value:25,label:'WorkBuddy生成中',state:'running'});
 assert.deepEqual(batch.videoProgress({}, {status:'running',stage:'第1段已加白，Seedance 2.0 渲染中'},'seedance'),{value:65,label:'第1段已加白，Seedance 2.0 渲染中',state:'running'});
 assert.deepEqual(batch.videoProgress({video_status:'succeeded'},null,'workbuddy'),{value:100,label:'WorkBuddy 10秒视频已完成',state:'succeeded'});
});
test('step-3 card maps to its own newest library video, never a combined clip',()=>{
 const v=[
  {id:'old',scene_id:'J',source_image_index:5,engine:'seedance',created_at:'2026-11-15T10:00:00Z'},
  {id:'new',scene_id:'J',source_image_index:5,engine:'seedance',created_at:'2026-11-16T10:00:00Z'},
  {id:'combo',scene_id:'J',engine:'seedance',created_at:'2026-11-17T10:00:00Z'},
  {id:'other',scene_id:'K',source_image_index:5,engine:'seedance',created_at:'2026-11-18T10:00:00Z'},
  {id:'wb',scene_id:'J',source_image_index:5,engine:'workbuddy',created_at:'2026-11-19T10:00:00Z'},
 ];
 assert.equal(batch.clipForCard(v,'J',5,'seedance').id,'new');
 assert.equal(batch.clipForCard(v,'J',6,'seedance'),null);
 assert.equal(batch.clipForCard(v,'J',5,'workbuddy').id,'wb');
 assert.equal(batch.clipForCard(v,'J',5,'').id,'wb');
});
test('Seedance videos from the same scene job are queued instead of submitted together',()=>{
 const targets=[
  {j:{id:'A'},it:{index:1},engine:'seedance'},
  {j:{id:'B'},it:{index:2},engine:'seedance'},
  {j:{id:'A'},it:{index:3},engine:'workbuddy'},
  {j:{id:'A'},it:{index:4},engine:'seedance'},
 ];
 const queue=batch.videoQueue(targets,target=>target.engine);
 assert.deepEqual(queue.map(item=>[item.videoEngine,item.waitForSeedance]),[
  ['seedance',true],['seedance',false],['workbuddy',false],['seedance',false],
 ]);
});
