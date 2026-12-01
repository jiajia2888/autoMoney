const test=require('node:test');
const assert=require('node:assert/strict');
const {ProductionSession,ProductionCopyMemory,PRODUCTION_MATERIAL_PAGE_SIZE,PRODUCTION_SCRIPT_MAX_LENGTH,preferredProductionVoice,selectedProductionCopyFields}=require('../HxTechPages/assets/production-state.js');
const workspace=id=>({ip:{id},draft:{text:'IP'+id,revision:0}});
function memoryStorage(){const data=new Map();return {getItem:k=>data.get(k)||null,setItem:(k,v)=>data.set(k,v),removeItem:k=>data.delete(k)};}
test('selected copies and edits survive reopening, stay per IP, and clearing is remembered',()=>{
 const storage=memoryStorage(),first=new ProductionCopyMemory(storage);
 const copies=new Map([[52,{title:'第一篇',body:'改过的内容',dirty:true}],[53,{title:'第二篇',body:'正文',dirty:false}]]);
 first.save(3,copies);
 const reopened=new ProductionCopyMemory(storage);
 assert.deepEqual(reopened.load(3),copies);assert.equal(reopened.load(4).size,0);
 reopened.save(3,new Map());assert.equal(new ProductionCopyMemory(storage).load(3).size,0);
 storage.setItem(reopened.key(4),'bad json');assert.equal(reopened.load(4).size,0);
});
test('failed draft save survives reload with its original conflict revision',async()=>{
 const storage=memoryStorage(),request=async(path,method)=>{if(method==='PUT')throw Error('保存失败');return workspace(3);};
 const first=new ProductionSession(request,storage);await first.switchIP(3);first.change({text:'未生成也不能丢的文案'});
 await assert.rejects(first.save(),/保存失败/);
 const reopened=new ProductionSession(request,storage);await reopened.switchIP(3);
 assert.equal(reopened.workspace.draft.text,'未生成也不能丢的文案');assert.equal(reopened.dirty,true);
 const other=new ProductionSession(request,storage);await other.switchIP(4);assert.equal(other.dirty,false);
 const conflict=new ProductionSession(async()=>({draft:{text:'另一个窗口的稿',revision:2}}),storage);
 await conflict.switchIP(3);assert.equal(conflict.workspace.draft.revision,0);
});
test('successful draft save clears recovery; edits while saving are backed up with new revision',async()=>{
 const storage=memoryStorage();let finish;
 const s=new ProductionSession(async(path,method,data)=>method==='PUT'?new Promise(r=>finish=()=>r({...data,revision:1})):workspace(3),storage);
 await s.switchIP(3);s.change({text:'第一版'});const pending=s.save();s.change({text:'第二版'});finish();await pending;
 const recovered=new ProductionSession(async()=>workspace(3),storage);await recovered.switchIP(3);
 assert.equal(recovered.workspace.draft.text,'第二版');assert.equal(recovered.workspace.draft.revision,1);
 const saved=s.save();finish();await saved;assert.equal(storage.getItem(s.draftKey()),null);
});
test('IP switch saves previous draft before loading and restores each IP independently',async()=>{
 const calls=[],db={1:workspace(1),2:workspace(2)};
 const s=new ProductionSession(async(path,method,data)=>{calls.push([path,method]);const id=Number(path.split('/')[2]);if(method==='PUT'){db[id].draft={...data,revision:data.revision+1};return db[id].draft;}return structuredClone(db[id]);});
 await s.switchIP(1);s.change({text:'达总新稿',voice_id:8});await s.switchIP(2);
 assert.deepEqual(calls.slice(1).map(c=>c[0]),['/ips/1/draft','/ips/2/workspace']);assert.equal(s.workspace.draft.text,'IP2');await s.switchIP(1);assert.equal(s.workspace.draft.text,'达总新稿');assert.equal(s.workspace.draft.voice_id,8);
});
test('failed or conflicting save keeps original IP and dirty draft',async()=>{
 const s=new ProductionSession(async(path,method)=>{if(method==='PUT')throw Error('草稿已在其他页面更新');return workspace(1);});await s.switchIP(1);s.change({text:'不能丢失'});await assert.rejects(s.switchIP(2),/其他页面/);assert.equal(s.id,1);assert.equal(s.workspace.draft.text,'不能丢失');assert.equal(s.dirty,true);
});
test('late workspace response cannot overlap another IP switch',async()=>{
 let resolve;const s=new ProductionSession(()=>new Promise(r=>resolve=r));const first=s.switchIP(1);await assert.rejects(s.switchIP(2),/正在切换/);await new Promise(r=>setImmediate(r));resolve(workspace(1));await first;assert.equal(s.id,1);
});
test('edits during a pending save retain dirty state and new content',async()=>{
 let finish;const s=new ProductionSession(async(path,method,data)=>method==='PUT'?new Promise(r=>finish=()=>r({...data,revision:1})):workspace(1));await s.switchIP(1);s.change({text:'第一版'});const saving=s.save();s.change({text:'第二版'});finish();await saving;assert.equal(s.workspace.draft.text,'第二版');assert.equal(s.workspace.draft.revision,1);assert.equal(s.dirty,true);
});
test('recent available voice is restored only when the saved voice cannot be used',()=>{
 const voices=[{id:7,kind:'voice',available:false},{id:8,kind:'voice',available:true},{id:9,kind:'image',available:true},{id:10,kind:'voice',available:true}];
 assert.equal(preferredProductionVoice(voices,10,8),10);
 assert.equal(preferredProductionVoice(voices,7,8),8);
 assert.equal(preferredProductionVoice(voices,0,7),0);
 assert.equal(PRODUCTION_MATERIAL_PAGE_SIZE,100);
});
test('selected production copies become separate script fields',()=>{
 const copies=[{title:'第一篇',body:'第一篇正文'},{title:'第二篇',body:'第二篇正文'}];
 assert.deepEqual(selectedProductionCopyFields(copies),[
  {index:1,title:'第一篇',body:'第一篇正文',length:5},
  {index:2,title:'第二篇',body:'第二篇正文',length:5},
 ]);
 assert.deepEqual(selectedProductionCopyFields([]),[]);
 assert.equal(PRODUCTION_SCRIPT_MAX_LENGTH,5000);
});
test('copy origin tabs split original copies from variant and wash drafts',()=>{
 const {isVariantCopy,filterCopiesByOrigin}=require('../HxTechPages/assets/production-state.js');
 const list=[{id:1,category:'认知'},{id:2,category:'文案裂变',source_copy_id:1},{id:3,category:'AI洗稿'},{id:4,category:'',source_copy_id:9}];
 assert.equal(isVariantCopy(list[0]),false);assert.equal(isVariantCopy(list[2]),true);
 assert.deepEqual(filterCopiesByOrigin(list,'original').map(c=>c.id),[1]);
 assert.deepEqual(filterCopiesByOrigin(list,'variant').map(c=>c.id),[2,3,4]);
 assert.equal(filterCopiesByOrigin(list,'all').length,4);
});
