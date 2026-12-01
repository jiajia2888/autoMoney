'use strict';
// 顶栏「元宝下载」连接状态 + 独立连接弹窗。视频号下载依赖元宝网页会话。
(() => {
 const $=s=>document.querySelector(s);
 const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 let conn=null,timer=null,qrShown=false;
 const css=`.yb-chip{display:inline-flex;align-items:center;gap:6px}.yb-chip i{width:8px;height:8px;border-radius:50%;background:#bbb;display:inline-block}
.yb-chip.ok i{background:#22a06b}.yb-chip.bad i{background:#e5484d}.yb-chip.busy i{background:#f5a524}
#ybDialog{border:0;border-radius:14px;padding:22px;width:min(460px,calc(100vw - 32px));box-shadow:0 20px 50px rgba(0,0,0,.25)}
#ybDialog h3{margin:0 0 6px;font-size:17px}#ybDialog .yb-sub{margin:0 0 14px;color:#777;font-size:12px;line-height:1.6}
#ybDialog .yb-state{padding:10px 12px;border-radius:10px;background:#f6f7f9;font-size:13px;line-height:1.6}
#ybDialog .yb-state.ok{background:#ecfbf3;color:#126b43}#ybDialog .yb-state.bad{background:#fff1f1;color:#b42318}
#ybDialog .yb-qr{display:flex;justify-content:center;margin:14px 0}#ybDialog .yb-qr img{width:220px;height:220px;border-radius:8px;border:1px solid #eee}
#ybDialog .yb-actions{display:flex;gap:8px;justify-content:flex-end;margin-top:16px}`;
 function mount(){
  const st=document.createElement('style');st.textContent=css;document.head.appendChild(st);
  const chip=document.createElement('button');chip.type='button';chip.className='btn subtle yb-chip';chip.id='ybChip';chip.title='视频号下载使用元宝网页会话';chip.innerHTML='<i></i><span>元宝：检查中</span>';
  const anchor=$('#connectBtn');(anchor?.parentElement||$('.top-actions')||document.body).insertBefore(chip,anchor||null);
  const dlg=document.createElement('dialog');dlg.id='ybDialog';document.body.appendChild(dlg);
  chip.onclick=open;
  dlg.addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;({login,cancel,close:()=>dlg.close()})[b.dataset.yb]?.();});
  dlg.addEventListener('close',()=>{clearTimeout(timer);timer=setTimeout(refresh,60000);});
 }
 const active=c=>c&&(c.state==='starting'||c.state==='waiting');
 function chipView(c){const el=$('#ybChip');if(!el)return;el.classList.remove('ok','bad','busy');
  if(!c){el.classList.add('bad');el.querySelector('span').textContent='元宝：状态未知';return;}
  if(active(c)){el.classList.add('busy');el.querySelector('span').textContent='元宝：等待扫码';return;}
  if(c.configured){el.classList.add('ok');el.querySelector('span').textContent='元宝：已连接';return;}
  el.classList.add('bad');el.querySelector('span').textContent='元宝：未连接 · 去连接';}
 function dialogView(c){const dlg=$('#ybDialog');if(!dlg.open)return;
  const saved=c?.saved_at?new Date(c.saved_at*(c.saved_at<1e12?1000:1)).toLocaleString('zh-CN'):'';
  const cls=c?.error?'bad':c?.configured&&!active(c)?'ok':'';
  const text=c?.error?esc(c.error):active(c)?(c.state==='starting'?'正在从元宝官方获取登录二维码，请稍候…':'请用<b>微信</b>扫描下面的二维码，并在手机上确认登录。'):c?.configured?`已连接，会话会自动复用${saved?`（保存于 ${esc(saved)}）`:''}。视频号视频可直接下载。`:'还没有连接。点「获取元宝登录二维码」，用微信扫码即可。';
  dlg.innerHTML=`<h3>元宝下载连接</h3><p class="yb-sub">视频号视频通过元宝网页版解析下载，不需要安装元宝 App。每台电脑扫码一次，之后自动复用。</p><div class="yb-state ${cls}">${text}</div>${c?.qr_ready?`<div class="yb-qr"><img id="ybQR" alt="元宝登录二维码"></div>`:''}<div class="yb-actions">${active(c)?'<button type="button" class="btn small" data-yb="cancel">取消</button>':`<button type="button" class="btn small ${c?.configured?'':'primary'}" data-yb="login">${c?.configured?'重新扫码登录':'获取元宝登录二维码'}</button>`}<button type="button" class="btn small" data-yb="close">关闭</button></div>`;
  if(c?.qr_ready){const img=$('#ybQR');if(!qrShown||!img.src){img.src='/api/v1/yuanbao/login/qr?t='+Date.now();qrShown=true;}}else qrShown=false;}
 async function refresh(){clearTimeout(timer);try{conn=await api('/yuanbao/connection');}catch{conn=null;}chipView(conn);dialogView(conn);
  const open=$('#ybDialog')?.open;timer=setTimeout(refresh,active(conn)&&open?1500:active(conn)?5000:60000);}
 function open(){$('#ybDialog').showModal();qrShown=false;dialogView(conn);refresh();}
 async function login(){try{qrShown=false;conn=await api('/yuanbao/login','POST');}catch(e){conn={...(conn||{}),error:e.message};}chipView(conn);dialogView(conn);refresh();}
 async function cancel(){try{conn=await api('/yuanbao/login/cancel','POST');}catch{}refresh();}
 window.YuanbaoConnect={open,refresh};
 function start(){mount();refresh();}
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',start);else start();
})();
