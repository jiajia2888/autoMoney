// Temporary, target-bound test runner. Loaded only in the diagnostic bridge copy.
(function () {
  var config = __COMMENT_TEST_CONFIG__;
  var storeFactory;
  var requests = new Map();
  var owned = new Set();
  var used = new Set();
  var postId = '';
  window.WXE.onAPILoaded(function (exports) {
    Object.keys(exports).some(function (name) {
      if (typeof exports[name] === 'function' && exports[name].$id === 'me') {
        storeFactory = exports[name];
        return true;
      }
      return false;
    });
  });
  function failure(message) { return { errCode: 1029, errMsg: message }; }
  window.__svdpCommentAction = async function (api, body, action) {
    if (!Number.isFinite(config.expires_at) || Date.now() > config.expires_at) return failure('Comment test plan expired');
    if (!action || action.token !== config.token || String(body.object_id) !== config.video_id) return failure('Comment test scope mismatch');
    if (action.kind === 'preview') {
      if (typeof api.finderComment !== 'function' || typeof api.computeParams !== 'function' || !storeFactory) return failure('Official comment API or current identity unavailable');
    } else if (action.commit !== true || !/^[0-9a-f-]{36}$/.test(action.operation_id || '')) return failure('Explicit commit and operation UUID required');
    if (!['preview', 'post', 'reply', 'delete_reply', 'delete_post'].includes(action.kind)) return failure('Unsupported test operation');
    if (action.kind === 'preview') return perform(api, body, action);
    var key = action.kind + ':' + (action.operation_id || 'preview');
    if (requests.has(key)) return requests.get(key);
    var pending = perform(api, body, action);
    requests.set(key, pending);
    return pending;
  };
  async function perform(api, body, action) {
    try {
      var me = storeFactory();
      var alias = me.currentAlias;
      if (!alias || !alias.username) return failure('Current comment identity unavailable');
      var detailPayload = await window.__wx_api_client.buildFeedProfilePayload(body);
      var detail = await api.finderGetCommentDetail(detailPayload);
      var feed = detail && detail.data && detail.data.object;
      if (detail.errCode || !feed || String(feed.id) !== config.video_id) return failure('Cannot verify target video');
      var identity = { username: alias.username, nickname: alias.nickname, role_type: me.currentRoleType };
      var scene = feed.contact && feed.contact.username === me.finderUsername ? 1 : me.currentRoleType === 3 ? 3 : 2;
      var base = { objectid: config.video_id, clientid: action.operation_id, scene: scene, objectNonceId: feed.objectNonceId || body.nonce_id, commentScene: 0, sessionBuffer: feed.sessionBuffer || detail.data.sessionBuffer };
      var payload;
      if (action.kind === 'preview') {
        var samples = {};
        ['post', 'reply'].forEach(function (kind) {
          var data = Object.assign({}, base, { username: alias.username, content: kind === 'post' ? config.comment_text : config.reply_text, optype: 0, clientid: '00000000-0000-4000-8000-000000000000' });
          if (kind === 'reply') data.replyCommentId = '<returned-comment-id>';
          // computeParams constructs the envelope; it does not invoke the native bridge.
          samples[kind] = api.computeParams({ name: 'FinderComment', data: Object.assign({ finderBasereq: Object.assign({}, api.finderBasereq, { exptFlag: 1 }) }, data) });
        });
        return { errCode: 0, data: { dry_run: true, identity: identity, samples: samples, finder_comment_available: true } };
      }
      if (used.has(action.kind)) return failure('Test operation already attempted; read back before any retry');
      if (action.kind === 'post' || action.kind === 'reply') {
        if (action.kind === 'reply' && !postId) return failure('Verified test parent comment missing');
        payload = Object.assign({}, base, { username: alias.username, content: action.kind === 'post' ? config.comment_text : config.reply_text, optype: 0 });
        if (action.kind === 'reply') payload.replyCommentId = postId;
      } else {
        if (!owned.has(String(action.comment_id))) return failure('Deletion restricted to comments created by this test');
        payload = Object.assign({}, base, { commentId: String(action.comment_id), optype: 1, scene: 2 });
      }
      used.add(action.kind);
      var nativeCalls = [];
      var bridge = window.WeixinJSBridge;
      var original = bridge.invoke;
      function observed(name, params, callback) {
        if (name === 'finderH5ExtTransfer' && params && Number(params.cgi_cmdid) === 4062) nativeCalls.push(JSON.parse(JSON.stringify(params)));
        return original.apply(this, arguments);
      }
      bridge.invoke = observed;
      var result;
      try { result = await api.finderComment(payload); }
      finally { if (bridge.invoke === observed) bridge.invoke = original; }
      var data = result && result.data || {};
      var platform = data.BaseResponse || data.baseResponse || {};
      var accepted = result && result.errCode === 0 && Number(platform.Ret || platform.ret || 0) === 0;
      if (accepted && (action.kind === 'post' || action.kind === 'reply') && data.commentId) {
        owned.add(String(data.commentId));
        if (action.kind === 'post') postId = String(data.commentId);
      }
      if (accepted && action.kind.indexOf('delete_') === 0) owned.delete(String(action.comment_id));
      result.__comment_test__ = { operation: action.kind, identity: identity, accepted: accepted, native_calls: nativeCalls };
      return result;
    } catch (_) { return failure('Comment test failed; inspect encrypted evidence and read back before retry'); }
  }
})();
