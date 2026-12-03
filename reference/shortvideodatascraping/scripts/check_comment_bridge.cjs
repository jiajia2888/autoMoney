const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('bridge/client_comments.js', 'utf8');

function environment() {
  const sent = [], calls = [], connections = [];
  const me = {currentAlias: {username: 'me@finder', nickname: '我的身份'}, currentRoleType: 1};
  const factory = () => me; factory.$id = 'me';
  const api = {
    async finderGetCommentDetail() { return {errCode: 0, data: {object: {id: '123', objectNonceId: 'fresh', contact: {username: 'author@finder', nickname: '作者'}, objectDesc: {description: '目标文案'}}}}; },
    async finderComment(payload) { calls.push(payload); return {errCode: 0, data: {BaseResponse: {Ret: 0}, commentId: '15099999999999999999'}}; }
  };
  class Socket {
    static OPEN = 1; static CONNECTING = 0;
    constructor() { this.readyState = 1; connections.push(this); }
    send(value) { sent.push(JSON.parse(value)); }
    close() { this.readyState = 3; }
  }
  const window = {WXE: {onAPILoaded(fn) { fn({factory}); }}, WXU: {API: api},
    __wx_api_client: {async buildFeedProfilePayload(body) { return body; }},
    __WX_LOCAL_TOKEN__: 'local-only', addEventListener() {}};
  vm.runInNewContext(source, {window, __COMMENT_BRIDGE_PAIRING__: 'paired-page-token', WebSocket: Socket, setInterval() {}, clearInterval() {}});
  return {calls, sent, me, api, async invoke(action, body, id='00000000-0000-4000-8000-000000000001') {
    await connections[0].onmessage({data: JSON.stringify({action, body, id})});
    return sent.at(-1).result;
  }};
}
const body = {object_id: '123', nonce_id: 'nonce', content: '保留这一条', expected_description: '目标文案', expected_author_id: 'author@finder', identity_username: 'me@finder', identity_role_type: 1, commit: true};
(async () => {
  let env = environment();
  assert.equal((await env.invoke('preview', body)).state, 'preview');
  assert.equal(env.calls.length, 0);
  assert.equal((await env.invoke('publish', body, '00000000-0000-4000-8000-000000000002')).state, 'submitted');
  await env.invoke('publish', body, '00000000-0000-4000-8000-000000000002');
  assert.equal(env.calls.length, 1, 'same operation must invoke native SDK once');
  assert.equal(env.calls[0].optype, 0);
  assert.equal(env.calls[0].objectNonceId, 'fresh');
  assert.equal(env.calls[0].content, body.content);
  assert.equal((await env.invoke('publish', {...body, content: '更换内容'}, '00000000-0000-4000-8000-000000000002')).state, 'rejected');
  assert.equal(env.calls.length, 1);
  for (const change of [{expected_description: '其他视频'}, {expected_author_id: 'other@finder'}, {identity_username: 'other@finder'}, {identity_role_type: 3}, {commit: false}]) {
    env = environment();
    assert.equal((await env.invoke('publish', {...body, ...change})).state, 'rejected');
    assert.equal(env.calls.length, 0);
  }
  env = environment();
  await env.invoke('publish', {...body, reply_comment_id: '9988'});
  assert.equal(env.calls[0].replyCommentId, '9988');
  env = environment();
  env.api.finderGetCommentDetail = async () => { env.me.currentAlias.username = 'switched@finder'; return {data: {object: {id: '123', contact: {username: 'author@finder'}, objectDesc: {description: '目标文案'}}}}; };
  assert.equal((await env.invoke('publish', body)).state, 'rejected');
  assert.equal(env.calls.length, 0, 'identity changed during detail await must block write');
  env = environment();
  env.api.finderComment = async payload => {env.calls.push(payload); throw Error('disconnect');};
  assert.equal((await env.invoke('publish', body)).state, 'unknown');
  await env.invoke('publish', body);
  assert.equal(env.calls.length, 1, 'uncertain write must not retry');
  assert.ok(!source.includes('optype: 1'), 'production transport has no deletion');
  console.log('Native comment transport checks passed (isolated SDK mocks; no real comments posted).');
})().catch(error => { console.error(error); process.exitCode = 1; });
