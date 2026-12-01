'use strict';
// 图生数字人：多图 × 多文案配对。纯函数 + HTML 片段，由 production.js 挂载。
// kind: '' 图片（数字 id）、'v' 已上传视频（数字 id）或超级编导视频形象（'sd'+形象资产 id）、'c' 视频二创 AI 视频（字符串 id）。
(function(root){
 const MAX_IMAGES=6,MAX_PAIRS=30;
 const MODES={zip:'一一轮流',all:'全部组合',custom:'手动勾选'};
 const key=(image,copy)=>image+':'+copy;
 const isSd=v=>typeof v==='string'&&/^sd[1-9][0-9]*$/.test(v);
 const vid=v=>isSd(String(v??''))?String(v):Number(v);
 const nid=(st,v)=>st.kind==='c'?String(v??''):st.kind==='v'?vid(v):Number(v);

 // zip: 数量取较多的一方，少的一方轮流复用（3图6文=6条，1图3文=3条，3图1文=3条）。
 // all: 每张图 × 每篇文案。custom: 只取勾选格子（随图片/文案变化自动剔除失效格）。
 function plan(images,copies,mode,custom){
  const out=[];if(!images.length||!copies.length)return out;
  if(mode==='all'){for(const c of copies)for(const i of images)out.push({image_id:i,copy_id:c.id});return out;}
  if(mode==='custom'){for(const c of copies)for(const i of images)if(custom.has(key(i,c.id)))out.push({image_id:i,copy_id:c.id});return out;}
  const n=Math.max(images.length,copies.length);
  for(let k=0;k<n;k++)out.push({image_id:images[k%images.length],copy_id:copies[k%copies.length].id});
  return out;
 }

 // kind='' 图片；kind='v' 视频（同一套配对，存不同的键）。
 function load(ip,fallbackImage,kind=''){
  let st=null;try{st=JSON.parse(localStorage.getItem('prodPhotoSet:'+kind+ip)||'null');}catch{}
  const norm=v=>kind==='c'?String(v??''):kind==='v'?vid(v):Number(v);
  const images=Array.isArray(st?.images)?st.images.map(norm).filter(Boolean).slice(0,MAX_IMAGES):[];
  if(!images.length&&fallbackImage)images.push(norm(fallbackImage));
  return {images,kind,mode:MODES[st?.mode]?st.mode:'zip',custom:new Set(Array.isArray(st?.custom)?st.custom:[])};
 }
 function save(ip,st){try{localStorage.setItem('prodPhotoSet:'+(st.kind||'')+ip,JSON.stringify({images:st.images,mode:st.mode,custom:[...st.custom]}));}catch{}}

 function add(st,id){id=nid(st,id);if(!id||st.images.includes(id))return false;if(st.images.length>=MAX_IMAGES)throw Error(`最多选 ${MAX_IMAGES} 张图片`);st.images.push(id);return true;}
 function remove(st,id){st.images=st.images.filter(i=>i!==nid(st,id));}
 function move(st,id,dir){const i=st.images.indexOf(nid(st,id)),j=i+dir;if(i<0||j<0||j>=st.images.length)return;[st.images[i],st.images[j]]=[st.images[j],st.images[i]];}

 // 点格子：先把当前方案“冻结”为手动勾选，再切换该格。
 function toggle(st,copies,image,copy){
  if(st.mode!=='custom'){st.custom=new Set(plan(st.images,copies,st.mode,st.custom).map(p=>key(p.image_id,p.copy_id)));st.mode='custom';}
  const k=key(image,copy);if(st.custom.has(k))st.custom.delete(k);else st.custom.add(k);
 }
 function setMode(st,copies,mode){if(!MODES[mode])return;if(mode==='custom'&&st.mode!=='custom')st.custom=new Set(plan(st.images,copies,st.mode,st.custom).map(p=>key(p.image_id,p.copy_id)));st.mode=mode;}

 const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const img=id=>`/api/v1/production/assets/${id}/file`;
 const poster=id=>isSd(id)?`/api/v1/production/assets/${id.slice(2)}/cover`:`/api/v1/videos/${id}/media/poster`;
 const videoPlay=id=>isSd(id)?`/api/v1/production/assets/${id.slice(2)}/preview`:`/api/v1/videos/${id}/media/play`;
 const clipPoster=st=>id=>`/api/v1/production/ips/${Number(st.ip)||0}/scene-videos/${encodeURIComponent(id)}/poster`;
 const clipFile=st=>id=>`/api/v1/production/ips/${Number(st.ip)||0}/scene-videos/${encodeURIComponent(id)}/file`;
 const look=st=>st.kind==='c'?{play:clipFile(st),src:clipPoster(st),tag:'视频',noun:'条 AI 视频',first:'选 AI 视频',pick:'pickClip'}:st.kind==='v'?{play:videoPlay,src:poster,tag:'视频',noun:'条视频',first:'上传视频',pick:'pickVideo'}:{src:img,tag:'图',noun:'张图片',first:'上传人物图片',pick:'pickPhoto'};

 function stripHTML(st){const L=look(st);
  const tiles=st.images.map((id,i)=>`<figure class="pp-thumb"><img src="${L.src(id)}" alt="${L.tag}${i+1}"><b>${L.tag}${i+1}</b>${L.play?`<button type="button" class="pp-play" data-pp-play="${esc(L.play(id))}" data-pp-title="${L.tag}${i+1}" title="播放" aria-label="播放${L.tag}${i+1}">▶</button>`:''}<span class="pp-thumb-tools">${i>0?`<button type="button" data-pp-move="${id}" data-dir="-1" title="左移">‹</button>`:''}${i<st.images.length-1?`<button type="button" data-pp-move="${id}" data-dir="1" title="右移">›</button>`:''}<button type="button" data-pp-remove="${id}" title="移除">×</button></span></figure>`).join('');
  const more=st.images.length<MAX_IMAGES?`<button type="button" class="pp-add" data-do="${L.pick}"><span>＋</span>${st.images.length?(st.kind?'再加一条':'再加一张'):L.first}<small>${st.images.length}/${MAX_IMAGES}</small></button>`:'';
  return `<div class="pp-strip">${tiles}${more}</div>`;
 }

 function matrixHTML(st,copies){const L=look(st);
  const pairs=plan(st.images,copies,st.mode,st.custom),on=new Set(pairs.map(p=>key(p.image_id,p.copy_id)));
  const order=new Map(pairs.map((p,i)=>[key(p.image_id,p.copy_id),i+1]));
  const modes=Object.entries(MODES).map(([m,label])=>`<button type="button" class="${st.mode===m?'active':''}" data-pp-mode="${m}">${label}</button>`).join('');
  const hint=st.mode==='zip'?`文案与${L.tag==='图'?'图片':'视频'}按顺序轮流配对，共 ${Math.max(st.images.length,copies.length)} 条`:st.mode==='all'?`每${L.tag==='图'?'张图':'条视频'} × 每篇文案，${st.images.length} × ${copies.length} = ${st.images.length*copies.length} 条`:'点击格子自由勾选';
  const head=`<tr><th class="pp-corner">文案 ＼ ${L.tag==='图'?'图片':'视频'}</th>${st.images.map((id,i)=>`<th><img src="${L.src(id)}" alt=""><span>${L.tag}${i+1}</span><button type="button" class="pp-col" data-pp-col="${id}" title="整列切换">全列</button></th>`).join('')}</tr>`;
  const rows=copies.map((c,r)=>`<tr><th class="pp-copy" title="${esc(c.title)}"><span>文${r+1}</span>${esc(c.title)}<button type="button" class="pp-col" data-pp-row="${c.id}" title="整行切换">全行</button></th>${st.images.map(id=>{const k=key(id,c.id);return `<td><button type="button" class="pp-cell ${on.has(k)?'on':''}" data-pp-cell="${k}" aria-pressed="${on.has(k)}" aria-label="${L.tag}${st.images.indexOf(id)+1} 配 文${r+1}">${on.has(k)?'<i>'+order.get(k)+'</i>':''}</button></td>`;}).join('')}</tr>`).join('');
  const over=pairs.length>MAX_PAIRS;
  return `<div class="pp-modes" role="group" aria-label="配对方式">${modes}</div><p class="prod-hint">${hint}</p><div class="pp-table-wrap"><table class="pp-table">${head}${rows}</table></div><p class="pp-total ${over?'over':''}">将生成 <strong>${pairs.length}</strong> 条视频${over?`（超过每批 ${MAX_PAIRS} 条上限，请减少组合）`:''}</p>`;
 }

 // 整行 / 整列：全部已勾则全部取消，否则全部勾上。
 function toggleLine(st,copies,{image,copy}){
  setMode(st,copies,'custom');
  const cells=image?copies.map(c=>key(image,c.id)):st.images.map(i=>key(i,copy));
  const all=cells.every(k=>st.custom.has(k));for(const k of cells){if(all)st.custom.delete(k);else st.custom.add(k);}
 }

 const api={MAX_IMAGES,MAX_PAIRS,MODES,id:nid,isSd,plan,load,save,add,remove,move,toggle,toggleLine,setMode,stripHTML,matrixHTML};
 if(typeof module==='object'&&module.exports)module.exports=api;else root.PhotoBatch=api;
})(globalThis);
