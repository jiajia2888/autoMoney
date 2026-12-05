from pathlib import Path
root=Path('D:/autoMoney')
p=root/'HxTechPages/assets/ip-video-batch.js';s=p.read_text(encoding='utf-8')
s=s.replace('<option value="cross_lingual">视频人声参考版</option>','<option value="instruct2">自然利落 · 语气增强（已试听）</option><option value="cross_lingual">视频人声参考版</option>')
s=s.replace('step="0.05" value="1"','step="0.01" value="1.12"')
s=s.replace('<label>人物动作描述<textarea','<div class="ip-video-fields"><label>声音语气（留空按文意调整）<input id="ipVoiceInstruction" maxlength="300" placeholder="例如：自信亲切，重点清晰，语气自然"></label><label>人物稳定模式<select id="ipPresenterStability"><option value="reanchor8">每8秒回原图＋校色＋短过渡</option><option value="">原尾帧连续模式</option></select></label></div><label>人物动作描述<textarea')
s=s.replace('康英视频12秒参考人声；B/C已排除。D/E仍为待确认测试音色。生成测试不会代表音色已定稿。','当前采用已试听认可的自然利落版，语速1.12；以下为历史试听。')
s=s.replace("el('ipProfileName').value=p.name;","el('ipVoiceInstruction').value=p.voice.instruction||'';el('ipPresenterStability').value=p.presenter.stability||'';el('ipProfileName').value=p.name;")
s=s.replace("voice:{mode:el('ipVideoVoice').value,","voice:{instruction:el('ipVoiceInstruction').value,mode:el('ipVideoVoice').value,")
s=s.replace("presenter:{seed:Number(el('ipPresenterSeed').value),","presenter:{stability:el('ipPresenterStability').value,seed:Number(el('ipPresenterSeed').value),")
s=s.replace('window.IPVideoBatch={open:load};',"""window.IPVideoBatch={open:load,importCopies:async rows=>{
 if(!Array.isArray(rows)||rows.length<1||rows.length>10)throw Error('本地动画每批支持1～10篇文案');
 if(rows.some(c=>!String(c.text||'').trim()||String(c.text).length>3000))throw Error('每篇正文需为1～3000字');
 if(copies.some(c=>c.text.trim())&&!window.confirm('将用生产线选中的文案替换本地动画输入框，是否继续？'))return false;
 copies=rows.map(c=>({title:String(c.title||'').slice(0,60),text:String(c.text||'')}));save();renderCopies();
 document.querySelector('nav [data-view="localai"]').click();await load();
 el('ipVideoStyle').value='animation';el('ipVideoStyle').onchange();
 el('ipVideoNotice').textContent='已带入生产线文案；请核对上方固定IP，再加入生成队列';panel.scrollIntoView({behavior:'smooth'});return true;
 }};""")
p.write_text(s,encoding='utf-8')
p=root/'HxTechPages/assets/production.js';s=p.read_text(encoding='utf-8')
s=s.replace('<div class="prod-footer"><button class="btn primary" data-do="generate">','<div class="prod-footer"><button type="button" class="btn" data-do="localIPAnimation">本地 IP 文案动画（康英）</button><button class="btn primary" data-do="generate">',1)
marker=' addCopy:async()=>'
assert marker in s
s=s.replace(marker,""" localIPAnimation:async()=>{
  if(!window.IPVideoBatch)throw Error('请刷新页面后重试');
  const rows=batchCopies.size?[...batchCopies.values()].map(c=>({title:c.title||'',text:c.body||''})):[{title:session.workspace.draft.title||'',text:session.workspace.draft.text||''}];
  await window.IPVideoBatch.importCopies(rows);
 },
 addCopy:async()=>""",1)
p.write_text(s,encoding='utf-8')
p=root/'HxTechPages/index.html';s=p.read_text(encoding='utf-8').replace('ip-video-batch.js?v=20261204-animation2','ip-video-batch.js?v=20261204-stablevoice3').replace('production.js?v=20261124-superdirpick2','production.js?v=20261204-localip1');p.write_text(s,encoding='utf-8')
