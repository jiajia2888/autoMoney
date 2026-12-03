// Execute the exact cached official service class with a MOCK native bridge.
// This verifies JavaScript behavior only; it cannot validate server authentication.
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const crypto = require('node:crypto');

const sourcePath = process.argv[2] || path.join(__dirname, '../.cache/client-protocol/virtual_svg-icons-register.publishCjCx5HhZH5.js');
const bytes = fs.readFileSync(sourcePath);
const source = bytes.toString('utf8');
function between(start, end) {
  const from = source.indexOf(start);
  const to = source.indexOf(end, from);
  if (from < 0 || to < 0) throw new Error('Official source markers changed');
  return source.slice(from, to);
}
const service = between('class ExtTransferService{', '__decorateClass([retry()],ExtTransferService.prototype');
const commentMethod = between('async finderGetCommentList(t){', 'async finderAsyncGetCommentInfo(t){');
const declaration = source.match(/\{name:"FinderGetCommentList",scope:"([^"]+)",pc:\{url:"([^"]+)",cmdid:(\d+)/);
assert.ok(declaration, 'Comment mapping exists in the actual source');
const configuration = [{name:'FinderGetCommentList', scope:declaration[1], pc:{url:declaration[2], cmdid:Number(declaration[3])}}];
const setup = `
const calls=[];
const computed=fn=>({get value(){return fn()}});
const userAgent={currentEnv:'fixture',deviceId:'fixture-device'};
const logger$j={error(){},debug(){}};
const merlin={catch(){},reportPerf(){},createPerfTransaction(){return {report(){}}}};
const LogicError=Error,RequestError=Error,FinderExtRequestError=Error;
const LiveStoreLogTag={FRIEND_LIKE:0},PERF_REPORT_SAMPLE_RATE=0;
const SecurityCheckType={ALWAYS:1,ONCE:2};
const JstransferErr={JSAPI_UNKNOWN:1,JSAPI_LOGIN_FAILED:2,JSAPI_TRANSFER_FAILED:3,JSAPI_JSONPARSE_FAILED:4};
const H5AuthError={ERR_SYS:-1},H5ExtTransferError={MM_ERR_SYS:-1,MM_ERR_SESSIONTIMEOUT:-2,MM_ERR_WRONG_SESSION_KEY:-3};
const isTransferResp=()=>true,stringifyError=()=> 'mock error';
const storage={getSession(){return false},setSession(){}};
const dayjs=()=>({format(){return ''}});
const BASE_URL='https://channels.weixin.qq.com',ROUTES=[];
const getCurrentHref=()=> BASE_URL+'/web/pages/home';
const getUrlParam=name=>({context_id:'fixture-context',entrance_id:'1002'}[name]);
const hump2Underline=e=>/^[A-Z]/.test(e)?e:e.replace(/([A-Z])/g,'_$1').toLowerCase();
const jsonToUnderline=e=>e instanceof Array?e.map(jsonToUnderline):e instanceof Object?Object.fromEntries(Object.entries(e).map(([k,v])=>[hump2Underline(k),jsonToUnderline(v)])):e;
const jsonToHump=e=>e;
const bindReadyEvent$1=fn=>fn();
const navigator={userAgent:'fixture'};
const window={WeixinJSBridge:{invoke(name,params,callback){
 calls.push({name,params:JSON.parse(JSON.stringify(params))});
 if(name==='finderH5Auth') callback({h5AuthToken:'fixture-token'});
 else callback({jsapi_resp:{ret:expire?-2:0,resp_json:expire?undefined:'{"comment_info":[]}'}});
}}};
${service}
class CommentFixture extends ExtTransferService {
 finderBasereq={userverForH5:'fixture-version'};
 ${commentMethod}
}
globalThis.run=async()=>{
 const client=new CommentFixture(configuration);
 if(persisted)client.h5AuthToken='fixture-persisted';
 const response=await client.finderGetCommentList({objectId:'fixture-object',objectNonceId:'fixture-nonce',direction:2,identityScene:2,enterSessionId:'fixture-time',finderBasereq:{scene:140,ctxInfo:{discardedFixture:'x'},objectBaseInfos:[]}});
 return {calls,response};
};
`;

async function check(clientAuth, persisted=false, expire=false) {
  const context = vm.createContext({envSupport:{value:{CLIENT_AUTH:clientAuth,SEPARATE_API:true}},configuration,persisted,expire});
  new vm.Script(setup).runInContext(context,{timeout:2000});
  const result = JSON.parse(JSON.stringify(await context.run()));
  const transfer = result.calls.find(call=>call.name==='finderH5ExtTransfer');
  assert.ok(transfer);
  assert.equal(transfer.params.cgi_cmdid,10753);
  assert.equal(transfer.params.url,'/cgi-bin/micromsg-bin/pc_findergetcommentlist');
  assert.equal(transfer.params.is_security_check,false);
  const body=JSON.parse(transfer.params.req_json);
  assert.equal(body.object_id,'fixture-object');
  assert.equal(body.pc_device_type,'fixture-device');
  assert.equal(body.finder_basereq.ctx_info.context_id,'fixture-context');
  assert.equal(body.finder_basereq.ctx_info.client_report_buff,'{"entranceId":"1002"}');
  // Caller spread overwrites the previously merged finderBasereq in this method.
  assert.equal(body.finder_basereq.userver_for_h5,undefined);
  if(clientAuth){
    assert.equal(transfer.params.scope,'finderInteraction');
    assert.equal(transfer.params.h5AuthToken,'');
    assert.equal(result.calls.length,1);
  } else {
    assert.equal(transfer.params.scope,undefined);
    assert.equal(transfer.params.h5AuthToken,persisted?'fixture-persisted':'fixture-token');
    assert.equal(result.calls.filter(c=>c.name==='finderH5Auth').length,(persisted?0:1)+(expire?1:0));
  }
  return {client_auth:clientAuth,persisted_fixture_token:persisted,session_timeout_fixture:expire,native_calls:result.calls.map(c=>c.name),assertions_passed:true};
}
(async()=>{
 const cases=[];
 for(const [clientAuth,persisted,expire] of [[true,false,false],[false,false,false],[false,true,false],[false,true,true]])cases.push(await check(clientAuth,persisted,expire));
 console.log(JSON.stringify({evidence:'Official JavaScript executed with MOCK native callbacks; no server request or real token validation',sha256:crypto.createHash('sha256').update(bytes).digest('hex'),cases},null,2));
})().catch(error=>{console.error(error.name+': '+error.message);process.exitCode=1});
