(() => {
 'use strict';
 const root = document.getElementById('view-localai');
 if (!root) return;
 let checking = false;
 const status = root.querySelector('[data-ai-status]');
 const check = root.querySelector('[data-ai-check]');
 const frame = root.querySelector('iframe');
 const load = root.querySelector('[data-ai-load]');
 const direct = root.querySelector('[data-ai-direct]');
 async function probe() {
  if (checking) return;
  checking = true; check.disabled = true;
  status.textContent = '正在检测本机 ComfyUI…';
  load.disabled = true; direct.hidden = true;
  try {
   const response = await fetch('/api/v1/local-ai/status', {signal: AbortSignal.timeout(12000), cache: 'no-store'});
   if (!response.ok) throw new Error('服务检测失败，请确认 autoMoney 服务在线。');
   const result = await response.json();
   if (result.code !== 0 || !result.data) throw new Error(result.message || '无法读取服务状态');
   const data = result.data;
   status.textContent = data.message;
   status.dataset.online = String(data.online);
   load.disabled = !data.online; direct.hidden = !data.online;
   root.querySelector('[data-ai-nodes]').textContent = data.online
    ? `配音节点：${data.nodes.LocalCosyVoice ? '已加载' : '未确认'} · 口播节点：${data.nodes.LocalEchoMimic ? '已加载' : '未确认'} · Wan 2.2 节点：${data.nodes.Wan22ImageToVideoLatent ? '已加载' : '未确认'}`
    : '未提交生成任务。启动服务后可检测模型节点。';
  } catch (error) {
   status.dataset.online = 'false';
   status.textContent = error.name === 'TimeoutError' ? '服务检测超时，请稍后重试。' : error.message;
   root.querySelector('[data-ai-nodes]').textContent = '节点状态未确认。';
  } finally { checking = false; check.disabled = false; }
 }
 check.addEventListener('click', probe);
 load.addEventListener('click', () => {
  if (load.disabled) return;
  if (!frame.getAttribute('src')) frame.src = 'http://127.0.0.1:8188';
  frame.hidden = false;
  root.querySelector('[data-ai-frame-note]').hidden = false;
 });
 window.LocalAI = {open() { probe(); window.IPVideoBatch?.open(); }};
})();
