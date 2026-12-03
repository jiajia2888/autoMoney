// Used only by the temporary observer build, for an explicitly marked comment call.
window.__svdpCaptureComment = async function (api, payload) {
  var bridge = window.WeixinJSBridge;
  var original = bridge.invoke;
  function copy(value) {
    try { return JSON.parse(JSON.stringify(value)); }
    catch (_) { return { capture_error: true }; }
  }
  var evidence = {
    version: 1,
    user_agent: navigator.userAgent,
    href: window.location.href,
    js_cookie: document.cookie,
    need_login: api.needLogin && api.needLogin.value,
    separate_api: api.supportSeparateApi && api.supportSeparateApi.value,
    base_request: copy(api.finderBasereq),
    calls: []
  };
  function observed(name, params, callback) {
    if (evidence.calls.length >= 10 || !(name === 'finderH5Auth' ||
        (name === 'finderH5ExtTransfer' && params && Number(params.cgi_cmdid) === 10753))) {
      return original.apply(this, arguments);
    }
    var entry = { name: name, params: copy(params), started_at: Date.now() };
    evidence.calls.push(entry);
    var args = Array.prototype.slice.call(arguments);
    if (typeof callback === 'function') {
      args[2] = function (response) {
        entry.finished_at = Date.now();
        entry.response = copy(response);
        return callback.apply(this, arguments);
      };
    }
    return original.apply(this, args);
  }
  bridge.invoke = observed;
  evidence.hook_installed = bridge.invoke === observed;
  try {
    var result = await api.finderGetCommentList(payload);
    result.__protocol_probe__ = evidence;
    evidence.h5_auth_token_after = api.h5AuthToken;
    return result;
  } finally {
    if (bridge.invoke === observed) bridge.invoke = original;
  }
};
