// Persistent comment transport. Uses the official SDK and native authentication.
// Only explicit publish requests write; there is intentionally no delete action.
(function () {
  if (window.__channelsCommentBridge) return;
  var state = window.__channelsCommentBridge = { version: 1 };
  var pairingToken = __COMMENT_BRIDGE_PAIRING__;
  var storeFactory, socket, timer;
  var operations = new Map();
  window.WXE.onAPILoaded(function (exports) {
    Object.keys(exports).some(function (name) {
      if (typeof exports[name] === 'function' && exports[name].$id === 'me') {
        storeFactory = exports[name];
        return true;
      }
      return false;
    });
  });
  function ready() {
    return !!(storeFactory && window.WXU && window.WXU.API &&
      typeof window.WXU.API.finderComment === 'function' && window.__wx_api_client);
  }
  function send(value) {
    if (socket && socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify(value));
  }
  function reject(message) { return { state: 'rejected', error: message }; }
  async function execute(message) {
    var body = message.body;
    if (!ready()) return reject('微信评论接口尚未就绪');
    if (!body || !/^\d+$/.test(body.object_id || '') || !body.nonce_id ||
        typeof body.content !== 'string' || !body.content.trim() || body.content.length > 1000) {
      return reject('评论参数不完整');
    }
    var api = window.WXU.API;
    var me = storeFactory();
    var alias = me.currentAlias;
    if (!alias || !alias.username) return reject('当前评论身份不可用');
    var identity = { username: alias.username, nickname: alias.nickname || '', role_type: me.currentRoleType };
    var detail = await api.finderGetCommentDetail(await window.__wx_api_client.buildFeedProfilePayload(body));
    var feed = detail && detail.data && detail.data.object;
    if (detail.errCode || !feed || String(feed.id) !== body.object_id) return reject('目标视频核对失败');
    var target = {
      object_id: String(feed.id), description: (feed.objectDesc || {}).description || '',
      author: (feed.contact || {}).nickname || '', author_id: (feed.contact || {}).username || ''
    };
    if ((message.action === 'publish' || body.expected_description) && target.description !== body.expected_description) return reject('目标视频文案不一致');
    if ((message.action === 'publish' || body.expected_author_id) && target.author_id !== body.expected_author_id) return reject('目标作者不一致');
    if (message.action === 'preview') return { state: 'preview', identity: identity, target: target, content: body.content, reply_comment_id: body.reply_comment_id || '' };
    if (message.action !== 'publish' || body.commit !== true ||
        !/^[0-9a-f-]{36}$/.test(message.id || '') ||
        body.identity_username !== identity.username || body.identity_role_type !== identity.role_type) {
      return reject('预览身份已变化或缺少显式发布参数');
    }
    // Re-read identity after the asynchronous detail request, before writing.
    if (!me.currentAlias || me.currentAlias.username !== identity.username || me.currentRoleType !== identity.role_type) {
      return reject('评论身份已变化，请重新预览');
    }
    var scene = target.author_id === me.finderUsername ? 1 : me.currentRoleType === 3 ? 3 : 2;
    var payload = {
      objectid: body.object_id, objectNonceId: feed.objectNonceId || body.nonce_id,
      username: identity.username, content: body.content, optype: 0,
      clientid: message.id, scene: scene, commentScene: 0,
      sessionBuffer: feed.sessionBuffer || detail.data.sessionBuffer
    };
    if (body.reply_comment_id) payload.replyCommentId = body.reply_comment_id;
    var result = await api.finderComment(payload);
    var data = result && result.data || {};
    var base = data.BaseResponse || data.baseResponse;
    var ret = base && Number(base.Ret !== undefined ? base.Ret : base.ret);
    if (base && Number.isFinite(ret) && ret !== 0) return { state: 'rejected', error: '平台拒绝评论', platform_ret: ret };
    if (result && result.errCode === 0 && data.commentId) {
      return { state: 'submitted', comment_id: String(data.commentId), identity: identity, target: target, content: body.content, reply_comment_id: body.reply_comment_id || '', platform_ret: ret === undefined ? null : ret };
    }
    return { state: 'unknown', error: '未取得明确评论 ID；请查询结果，禁止自动重发' };
  }
  async function receive(event) {
    var message;
    try { message = JSON.parse(event.data); } catch (_) { return; }
    if (!message || !['preview', 'publish'].includes(message.action)) return;
    var signature = JSON.stringify(message);
    var previous = operations.get(message.id);
    if (previous && previous.signature !== signature) {
      send({ type: 'result', id: message.id, result: reject('请求 ID 已绑定其他内容') });
      return;
    }
    if (!previous) {
      previous = { signature: signature, pending: execute(message).catch(function () {
        return { state: message.action === 'publish' ? 'unknown' : 'rejected', error: '微信调用异常；请先查询结果' };
      }) };
      operations.set(message.id, previous);
    }
    send({ type: 'result', id: message.id, result: await previous.pending });
  }
  function connect() {
    if (socket && (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING)) return;
    socket = new WebSocket('ws://127.0.0.1:2027/ws/comments');
    socket.onopen = function () { send({ type: 'hello', token: pairingToken, version: state.version, ready: ready() }); };
    socket.onmessage = receive;
    socket.onclose = function () { socket = null; };
    socket.onerror = function () {};
  }
  timer = setInterval(function () { connect(); send({ type: 'heartbeat', ready: ready() }); }, 3000);
  window.addEventListener('beforeunload', function () { clearInterval(timer); if (socket) socket.close(); });
  connect();
})();
