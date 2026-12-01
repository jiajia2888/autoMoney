'use strict';
// 安装版：版本号、在线升级、环境自检、退出。开发版（仓库内运行）不显示。
(() => {
 const call=async(path,method='GET')=>{const r=await fetch('/api/v1/app'+path,{method});const b=await r.json().catch(()=>({}));if(!r.ok||b.code!==0)throw Error(b.message||('请求失败 '+r.status));return b.data;};
 const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 let info=null,polling=null;
 const css=`.au-pill{position:fixed;right:14px;bottom:12px;z-index:900;display:flex;gap:2px;align-items:center;background:#fff;border:1px solid #e3e1fb;border-radius:999px;box-shadow:0 4px 14px rgba(60,50,150,.12);padding:3px 4px 3px 12px;font-size:12px;color:#555}
.au-pill b{color:#5b4be0;margin-right:6px}.au-pill button{border:0;background:none;color:#555;font:inherit;padding:5px 9px;border-radius:999px;cursor:pointer}.au-pill button:hover{background:#f1f0fb;color:#5b4be0}
.au-pill .au-new{background:#6d5df5;color:#fff}.au-pill .au-new:hover{background:#5b4be0;color:#fff}
.au-bar{position:fixed;left:50%;top:12px;transform:translateX(-50%);z-index:950;background:#fff;border:1px solid #d9d4ff;border-radius:12px;box-shadow:0 10px 30px rgba(60,50,150,.18);padding:12px 16px;max-width:min(560px,calc(100vw - 32px));font-size:13px;color:#333}
.au-bar h4{margin:0 0 4px;font-size:14px;color:#3d2fc0}.au-bar p{margin:4px 0;white-space:pre-wrap;color:#555}.au-bar .au-actions{display:flex;gap:8px;justify-content:flex-end;margin-top:8px}
.au-bar progress{width:100%;height:8px}.au-err{color:#d93b3b}
.au-dlg{border:0;border-radius:12px;padding:18px;max-width:min(640px,calc(100vw - 32px));box-shadow:0 20px 50px rgba(0,0,0,.25)}.au-dlg h3{margin:0 0 10px}
.au-dlg ul{list-style:none;padding:0;margin:0;display:grid;gap:6px}.au-dlg li{display:grid;grid-template-columns:22px 1fr;gap:6px;font-size:13px}.au-dlg li small{display:block;color:#888;word-break:break-all}.au-dlg li em{display:block;color:#d93b3b;font-style:normal}`;
 function mount(){
  const st=document.createElement('style');st.textContent=css;document.head.appendChild(st);
  const pill=document.createElement('div');pill.className='au-pill';pill.id='auPill';document.body.appendChild(pill);
  const bar=document.createElement('div');bar.className='au-bar';bar.id='auBar';bar.hidden=true;document.body.appendChild(bar);
  const dlg=document.createElement('dialog');dlg.className='au-dlg';dlg.id='auDoctor';document.body.appendChild(dlg);
  pill.addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;({check:()=>check(true),doctor,quit,show:()=>showBar()})[b.dataset.au]?.();});
  bar.addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;if(b.dataset.au==='later')bar.hidden=true;if(b.dataset.au==='install')install();});
 }
 function renderPill(){$('#auPill').innerHTML=`<b>autoMoney v${esc(info.version)}</b>${info.available?`<button class="au-new" data-au="show">新版本 ${esc(info.latest)}</button>`:''}<button data-au="check">检查更新</button><button data-au="doctor">环境自检</button><button data-au="quit">退出</button>`;}
 const $=s=>document.querySelector(s);
 function showBar(){const bar=$('#auBar');bar.hidden=false;
  if(info.state==='downloading'||info.state==='installing'){bar.innerHTML=`<h4>${info.state==='downloading'?'正在下载新版本 '+esc(info.latest):'正在安装，完成后会自动重新打开…'}</h4><progress max="100" value="${info.progress||0}"></progress><p>请不要关闭电脑。安装期间页面会暂时连不上，属正常现象。</p>`;return;}
  bar.innerHTML=`<h4>发现新版本 ${esc(info.latest)}（当前 ${esc(info.version)}）</h4>${info.notes?`<p>${esc(info.notes)}</p>`:''}${info.error?`<p class="au-err">${esc(info.error)}</p>`:''}<p>升级前会自动备份数据库；有生成任务运行时会提示稍后再升级。</p><div class="au-actions"><button class="btn small" data-au="later">稍后</button><button class="btn small primary" data-au="install">立即升级</button></div>`;}
 async function check(manual){try{info=await call('/update/check','POST');renderPill();if(info.available)showBar();else if(manual)alert(`已是最新版本 ${info.version}`);}catch(e){if(manual)alert('检查更新失败：'+e.message);}}
 async function install(){if(!confirm(`升级到 ${info.latest}？\n升级过程中 autoMoney 会关闭并自动重新打开。`))return;
  try{info=await call('/update','POST');showBar();watch();}catch(e){info.error=e.message;showBar();}}
 function watch(){clearInterval(polling);const from=info.version;polling=setInterval(async()=>{try{const s=await call('/info');if(s.version!==from){clearInterval(polling);location.reload();return;}info=s;if(s.state==='error'){clearInterval(polling);}showBar();}catch{/* 安装中服务暂停，继续等 */}},2000);}
 async function doctor(){const dlg=$('#auDoctor');dlg.innerHTML='<h3>环境自检</h3><p>检查中…（约 10–30 秒）</p>';dlg.showModal();
  try{const list=await call('/doctor');dlg.innerHTML=`<h3>环境自检</h3><ul>${list.map(c=>`<li><span>${c.ok?'✅':'❌'}</span><div><strong>${esc(c.name)}</strong><small>${esc(c.detail)}</small>${c.ok?'':`<em>${esc(c.fix)}</em>`}</div></li>`).join('')}</ul><div class="au-actions" style="display:flex;justify-content:flex-end;margin-top:12px"><button class="btn small" onclick="this.closest('dialog').close()">关闭</button></div>`;}
  catch(e){dlg.innerHTML=`<h3>环境自检</h3><p class="au-err">${esc(e.message)}</p><button class="btn small" onclick="this.closest('dialog').close()">关闭</button>`;}}
 async function quit(){if(!confirm('退出 autoMoney？正在运行的任务会中断。下次从开始菜单或桌面图标打开。'))return;try{await call('/quit','POST');document.body.innerHTML='<p style="padding:40px;font-size:16px">autoMoney 已退出，可以关闭此页面。</p>';}catch(e){alert(e.message);}}
 async function start(){try{info=await call('/info');}catch{return;}if(!info.packaged)return;mount();renderPill();if(info.state==='downloading'||info.state==='installing'){showBar();watch();return;}if(info.update_url)check(false);setInterval(()=>check(false),6*3600*1000);}
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',start);else start();
})();
