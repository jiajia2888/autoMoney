/* Comment publishing stays separate from collection and never retries a write. */
(() => {
  const dialog = $('#comment-compose-dialog');
  const form = $('#comment-compose-form');
  const video = $('#comment-compose-video'), node = $('#comment-compose-node'), content = $('#comment-compose-content');
  const previewButton = $('#comment-preview-button'), publishButton = $('#comment-publish-button');
  let record = null, replyId = '', busy = false;
  const statuses = {preview:'待确认',submitted:'平台已接收',rejected:'未发布',unknown:'结果待核对'};
  async function commentApi(path, options) {
    try { return await api(path, options); }
    catch (error) {
      if (error.message === 'Not Found') throw new Error('当前后台尚未加载评论功能，请重新启动集流工作台服务后再试。');
      throw error;
    }
  }

  function message(value) {
    return {submitted:'平台已返回评论 ID，评论会保留，可在微信中查看。',rejected:'本次发布被拒绝。请检查微信中的账号、视频及评论权限。',unknown:'结果尚不明确，评论可能已发出。请先查询回执或在微信中核对，不要重新发送。'}[value.state] || '预览仅核对内容，尚未发布。';
  }
  function lock(value) {
    busy = value;
    const finished = record && record.state !== 'preview';
    video.disabled = value || !!replyId || !!finished;
    node.disabled = content.disabled = value || !!finished;
    previewButton.disabled = value || !!finished;
    publishButton.disabled = value || !record || record.state !== 'preview' || record.expires_at <= Date.now()/1000;
    form.querySelectorAll('[data-comment-close]').forEach(button => button.disabled = value);
    $('#comment-check-result').disabled = value;
  }
  function resetPreview() {
    record = null;
    $('#comment-compose-preview').hidden = true;
    $('#comment-compose-result').hidden = true;
    $('#comment-check-result').hidden = true;
    $('#comment-compose-error').textContent = '';
    $('#comment-preview-help').hidden = false;
    previewButton.classList.add('primary');
    previewButton.textContent = replyId ? '预览回复' : '预览评论';
    publishButton.hidden = true;
    publishButton.disabled = true;
  }
  function showRecord(value) {
    record = value;
    const identity = value.identity.nickname || value.identity.username;
    $('#comment-compose-preview').innerHTML = `<div class="comment-preview-heading">${value.state==='preview'?'请核对后确认发布':'发送内容'}</div><dl><dt>微信身份</dt><dd>${esc(identity)}</dd><dt>执行账号</dt><dd>${esc(value.node_name)}</dd><dt>目标作者</dt><dd>${esc(value.target.author || '作者未提供')}</dd></dl><p class="comment-preview-text">${esc(value.content)}</p>${value.state==='preview'?'<p class="field-help">预览有效期 5 分钟。修改账号、目标或文案后需重新预览。</p>':''}`;
    $('#comment-compose-preview').hidden = false;
    $('#comment-compose-result').className = 'comment-result ' + value.state;
    $('#comment-compose-result').textContent = `${message(value)}${value.comment_id?' 评论 ID：'+value.comment_id:''}`;
    $('#comment-compose-result').hidden = value.state === 'preview';
    $('#comment-check-result').hidden = value.state !== 'unknown';
    $('#comment-preview-help').hidden = true;
    previewButton.classList.remove('primary');
    previewButton.textContent = '重新预览';
    previewButton.hidden = publishButton.hidden = value.state !== 'preview';
    lock(false);
  }
  async function loadContext(id, reply = '') {
    const result = await commentApi('/api/comment-publications/context?' + new URLSearchParams({video_id:id,reply_comment_id:reply}));
    $('#comment-compose-target').textContent = `${result.video.author || '作者未提供'} · ${result.video.description || '暂无文案'}`;
    $('#comment-compose-reply').hidden = !result.reply;
    $('#comment-compose-reply').textContent = result.reply ? `回复 ${result.reply.nickname || '未提供昵称'}：${result.reply.content || '（无文字内容）'}` : '';
    if (result.suggested_node_id && [...node.options].some(option=>option.value===result.suggested_node_id)) node.value = result.suggested_node_id;
    return result;
  }
  async function open(id = '', reply = '') {
    if (busy) return;
    replyId = reply;
    resetPreview();
    form.reset();
    $('#comment-compose-title').textContent = reply ? '回复评论' : '发评论';
    $('#comment-compose-target').textContent = '正在加载视频…';
    $('#comment-compose-reply').hidden = true;
    $('#comment-compose-count').textContent = '0 / 1000';
    previewButton.hidden = false;
    video.innerHTML = '<option value="">请选择已采集的视频</option>';
    node.innerHTML = '<option value="">请选择执行账号</option>';
    if (!dialog.open) dialog.showModal();
    lock(true);
    try {
      const [videos, nodes] = await Promise.all([api('/api/videos?limit=200'), api('/api/nodes')]);
      video.innerHTML += videos.items.map(item=>`<option value="${esc(item.id)}">${esc(item.author || '作者未提供')} · ${esc((item.description || item.id).slice(0,80))}</option>`).join('');
      node.innerHTML += nodes.filter(item=>item.enabled).map(item=>`<option value="${esc(item.id)}">${esc(item.name)}${item.account_label?' · '+esc(item.account_label):''}</option>`).join('');
      if (nodes.filter(item=>item.enabled).length === 1) node.value = nodes.find(item=>item.enabled).id;
      id = id || state.videoId;
      if (id) {
        const context = await loadContext(id, reply);
        if (![...video.options].some(option=>option.value===id)) video.add(new Option(`${context.video.author} · ${context.video.description || id}`,id));
        video.value = id;
      } else $('#comment-compose-target').textContent = '先选择目标视频，再填写评论。也可从视频卡片直接进入。';
      if (!nodes.some(item=>item.enabled)) $('#comment-compose-error').textContent = '请先在账号池添加并启用视频号账号。';
    } catch (error) { $('#comment-compose-error').textContent = error.message; }
    finally { lock(false); }
  }
  video.addEventListener('change', async () => {
    replyId = '';
    resetPreview();
    $('#comment-compose-reply').hidden = true;
    if (!video.value) { $('#comment-compose-target').textContent = '请选择目标视频'; return; }
    lock(true);
    try { await loadContext(video.value); } catch(error) { $('#comment-compose-error').textContent = error.message; }
    finally { lock(false); }
  });
  node.addEventListener('change', resetPreview);
  content.addEventListener('input', () => { resetPreview(); $('#comment-compose-count').textContent = `${content.value.length} / 1000`; });
  form.addEventListener('submit', async event => {
    event.preventDefault(); if (busy || !form.reportValidity()) return;
    if (!content.value.trim()) {
      $('#comment-compose-error').textContent = '请先填写评论内容';
      content.focus();
      return;
    }
    resetPreview(); lock(true); previewButton.textContent = '正在核对…';
    try {
      const result = await commentApi('/api/comment-publications/preview', {method:'POST',body:JSON.stringify({node_id:node.value,video_id:video.value,content:content.value,reply_comment_id:replyId})});
      showRecord(result);
    } catch(error) { $('#comment-compose-error').textContent = error.message; }
    finally {
      if (!record) previewButton.textContent = replyId ? '预览回复' : '预览评论';
      lock(false);
    }
  });
  publishButton.addEventListener('click', async () => {
    if (busy || !record || record.state !== 'preview') return;
    const id = record.id;
    lock(true); $('#comment-compose-error').textContent = ''; publishButton.textContent = '正在发布…';
    try {
      const result = await commentApi(`/api/comment-publications/${id}/publish`, {method:'POST',body:JSON.stringify({commit:true})});
      showRecord(result);
    } catch(error) {
      // A failed HTTP response cannot determine whether the server already sent.
      // Keep the same record ID and only query it; never generate a replacement.
      try { showRecord(await commentApi(`/api/comment-publications/${id}`)); }
      catch { record.state = 'unknown'; showRecord(record); }
      $('#comment-compose-error').textContent = error.message;
    } finally { publishButton.textContent = '确认发布'; lock(false); }
  });
  async function check(id) {
    const result = await commentApi(`/api/comment-publications/${id}`);
    if (dialog.open && record?.id === id) showRecord(result);
    if (state.page === 'outbox') await render();
    return result;
  }
  $('#comment-check-result').onclick = async () => {
    if (busy || !record) return;
    lock(true);
    try { await check(record.id); } catch(error) { $('#comment-compose-error').textContent = error.message; }
    finally { lock(false); }
  };
  dialog.addEventListener('cancel', event => { if (busy) event.preventDefault(); });
  dialog.addEventListener('close', () => { if (state.page === 'outbox') render().catch(error=>toast(error.message)); });
  async function render() {
    const result = await commentApi('/api/comment-publications?' + new URLSearchParams({limit:30,offset:state.publicationOffset}));
    $('#publication-list').innerHTML = result.items.length ? result.items.map(item=>`<article class="panel publication-card"><div class="publication-heading"><strong>${item.reply?'回复评论':'发布评论'}</strong><span class="badge ${item.state==='submitted'?'succeeded':item.state==='unknown'?'partial':item.state==='rejected'?'failed':'unchecked'}">${esc(item.state==='preview' && item.expires_at <= Date.now()/1000?'预览已过期':statuses[item.state] || item.state)}</span><time>${date(item.created_at)}</time></div><p class="publication-target">${esc(item.target.author || '作者未提供')} · ${esc(item.target.description || item.video_id)}</p>${item.reply?`<blockquote>回复 ${esc(item.reply.nickname || '未提供昵称')}：${esc(item.reply.content || '（无文字内容）')}</blockquote>`:''}<p class="publication-content">${esc(item.content)}</p><div class="publication-meta">${esc(item.identity.nickname || item.identity.username)} · ${esc(item.node_name)}</div><div class="publication-status">${esc(message(item))}${item.comment_id?`<span class="cell-sub">评论 ID：${esc(item.comment_id)}</span>`:''}</div><div class="row-actions">${item.state==='unknown'?`<button data-comment-check="${esc(item.id)}">查询回执</button>`:''}${item.state==='preview' && item.expires_at>Date.now()/1000?`<button data-comment-resume="${esc(item.id)}">继续确认</button>`:''}<button data-action="video-comments" data-id="${esc(item.video_id)}">查看已采集评论</button></div></article>`).join('') : empty('还没有评论互动记录','从视频卡片点击“发评论”，或在评论库选择“回复”，预览后即可确认发送。','<button class="button primary" data-comment-compose>＋ 发第一条评论</button>');
    pagination('#publication-pagination',result.total,state.publicationOffset,30,'publicationOffset');
  }
  document.addEventListener('click', async event => {
    const close = event.target.closest('[data-comment-close]');
    if (close) { if (!busy) dialog.close(); return; }
    const compose = event.target.closest('[data-comment-compose]');
    if (compose) { await open(compose.dataset.videoId || '',compose.dataset.replyId || ''); return; }
    const query = event.target.closest('[data-comment-check]');
    const resume = event.target.closest('[data-comment-resume]');
    try {
      if (query) { query.disabled = true; await check(query.dataset.commentCheck); }
      if (resume) {
        const item = await commentApi('/api/comment-publications/' + resume.dataset.commentResume);
        await open(item.video_id,item.reply?.id || '');
        if (!dialog.open) return;
        node.value = item.node_id; content.value = item.content;
        $('#comment-compose-count').textContent = `${content.value.length} / 1000`;
        showRecord(item);
      }
    } catch(error) { toast(error.message); }
    finally { if (query) query.disabled = false; }
  });
  window.ChannelsComments = {open,render};
  document.addEventListener('DOMContentLoaded', () => { if (state.page === 'outbox') render().catch(error=>toast(error.message)); });
})();
