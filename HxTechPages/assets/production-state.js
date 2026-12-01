'use strict';
const PRODUCTION_MATERIAL_PAGE_SIZE=100;
const PRODUCTION_SCRIPT_MAX_LENGTH=5000;
function selectedProductionCopyFields(copies){
 return (copies||[]).filter(Boolean).map((copy,index)=>({index:index+1,title:copy.title||'未命名文案',body:copy.body||'',length:Array.from(copy.body||'').length}));
}
function preferredProductionVoice(assets,savedID,recentID){
 const voices=(assets||[]).filter(a=>a.kind==='voice'&&a.available);
 const saved=voices.find(a=>a.id===Number(savedID));
 if(saved)return saved.id;
 const recent=voices.find(a=>a.id===Number(recentID));
 return recent?.id||0;
}
// The draft belongs to the selected IP; a failed save must never switch it away.
class ProductionSession {
 constructor(request,storage=globalThis.localStorage){this.request=request;this.storage=storage;this.id=0;this.workspace=null;this.dirty=false;this.edit=0;this.switching=false;this.saving=null;}
 draftKey(){return `production:pending-draft:${this.id}`;}
 backup(){try{if(this.id&&this.dirty)this.storage?.setItem(this.draftKey(),JSON.stringify(this.workspace.draft));this.backupError=false;}catch{this.backupError=true;}}
 change(fields){Object.assign(this.workspace.draft,fields);this.dirty=true;this.edit++;this.backup();}
 async save(){
  if(this.saving){await this.saving;if(this.dirty)return this.save();return;}
  if(!this.id||!this.dirty)return;
  const id=this.id,version=this.edit,snapshot={...this.workspace.draft};
  this.saving=this.request(`/ips/${id}/draft`,'PUT',snapshot);
  try{const saved=await this.saving;this.workspace.draft.revision=saved.revision;this.workspace.draft.updated_at=saved.updated_at;if(this.edit===version){this.dirty=false;try{this.storage?.removeItem(this.draftKey());this.backupError=false;}catch{this.backupError=true;}}else this.backup();}finally{this.saving=null;}
 }
 async switchIP(id){
  if(this.switching)throw Error('正在切换IP，请稍候');
  this.switching=true;
  try{await this.save();if(this.dirty)throw Error('草稿仍有修改，请保存后切换');const workspace=await this.request(`/ips/${id}/workspace`);this.id=Number(id);this.workspace=workspace;this.dirty=false;this.edit++;
   let pending;try{pending=JSON.parse(this.storage?.getItem(this.draftKey())||'null');}catch{}
   if(pending&&typeof pending.text==='string'&&Number.isInteger(pending.revision)){
    // Retain the original revision so server conflicts still reject stale writes.
    Object.assign(workspace.draft,pending);this.dirty=true;
   }
   return workspace;
  }finally{this.switching=false;}
 }
}
class ProductionCopyMemory {
 constructor(storage=globalThis.localStorage){this.storage=storage;}
 key(ip){return `production:selected-copies:${ip}`;}
 save(ip,copies){if(ip)this.storage?.setItem(this.key(ip),JSON.stringify([...copies]));}
 load(ip){
  try{
   const entries=JSON.parse(this.storage?.getItem(this.key(ip))||'[]');
   if(!Array.isArray(entries))return new Map();
   return new Map(entries.filter(e=>Array.isArray(e)&&Number.isSafeInteger(e[0])&&e[0]>0&&e[1]&&typeof e[1].body==='string').slice(0,20));
  }catch{return new Map();}
 }
 remove(ip){this.storage?.removeItem(this.key(ip));}
}
const PRODUCTION_VARIANT_COPY_CATEGORIES=['文案裂变','AI洗稿'];
// 与后端 origin 筛选一致：有源文案或分类为文案裂变/AI洗稿的是裂变稿，其余为原文案。
function isVariantCopy(c){return Number(c?.source_copy_id)>0||PRODUCTION_VARIANT_COPY_CATEGORIES.includes(String(c?.category||'').trim());}
function filterCopiesByOrigin(list,origin){return origin==='variant'?list.filter(isVariantCopy):origin==='original'?list.filter(c=>!isVariantCopy(c)):list;}
const COPY_ORIGIN_TABS=[['all','全部'],['original','原文案'],['variant','裂变文案']];
if(typeof window!=='undefined')Object.assign(window,{isVariantCopy,filterCopiesByOrigin,COPY_ORIGIN_TABS});
if(typeof module!=='undefined'&&module.exports)module.exports={isVariantCopy,filterCopiesByOrigin,COPY_ORIGIN_TABS,ProductionSession,ProductionCopyMemory,PRODUCTION_MATERIAL_PAGE_SIZE,PRODUCTION_SCRIPT_MAX_LENGTH,preferredProductionVoice,selectedProductionCopyFields};
