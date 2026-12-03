// Offline behavioral checks of the exact embedded diagnostic JavaScript asset.
const fs=require('node:fs');
const vm=require('node:vm');
const assert=require('node:assert/strict');
const path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'../.cache/client-protocol/observer-api-client.js'),'utf8');

async function check(enabled,fail=false){
 const logs=[],responses=[],nativeCalls=[],payloads=[];
 const bridge={invoke(name,params,callback){
   assert.equal(this,bridge);
   nativeCalls.push({name,params});
   callback({jsapi_resp:{ret:0,resp_json:'{"comment_info":[]}'}});
   return 'native-return';
 }};
 const original=bridge.invoke;
 const api={needLogin:{value:false},supportSeparateApi:{value:true},finderBasereq:{},h5AuthToken:'fixture-only-token',
   async finderGetCommentList(payload){
     payloads.push(payload);
     if(fail)throw new Error('fixture failure');
     bridge.invoke('unrelated',{private:'do-not-capture'},()=>{});
     const value=bridge.invoke('finderH5ExtTransfer',{cgi_cmdid:10753,h5AuthToken:this.h5AuthToken,req_json:JSON.stringify(payload)},response=>{assert.equal(response.jsapi_resp.ret,0)});
     assert.equal(value,'native-return');
     return {errCode:0,data:{commentInfo:[]}};
   }
 };
 const quiet=(...args)=>logs.push(args);
 const context=vm.createContext({window:{WeixinJSBridge:bridge,WXU:{API:api,API2:{}} ,location:{href:'https://channels.weixin.qq.com/web/pages/home?pass_ticket=fixture-ticket'}},document:{readyState:'loading',cookie:'session=fixture-cookie',addEventListener(){}},navigator:{userAgent:'fixture-UA'},console:{log:quiet,warn:quiet,error:quiet,debug:quiet},URL,setTimeout,clearTimeout});
 new vm.Script(source).runInContext(context,{timeout:2000});
 const client=context.window.__wx_api_client;
 client.sendResponse=(id,response)=>responses.push(response);
 await client.handleAPICall({id:'fixture',key:'key:channels:fetch_feed_comment_list',body:{object_id:'fixture-video',nonce_id:'fixture-nonce',next_marker:enabled?'__protocol_probe__':'cursor%2B'}});
 assert.equal(bridge.invoke,original,'Restore native bridge on success and failure');
 const response=responses[0];
 if(fail){assert.equal(response.errCode,1011);return}
 assert.equal(payloads[0].lastBuffer,enabled?undefined:'cursor+');
 assert.equal(response.errCode,0);
 if(enabled){
   const probe=response.__protocol_probe__;
   assert.equal(probe.hook_installed,true);
   assert.equal(probe.need_login,false);
   assert.equal(probe.user_agent,'fixture-UA');
   assert.equal(probe.h5_auth_token_after,'fixture-only-token');
   assert.equal(probe.calls.length,1,'Exclude unrelated native traffic');
   assert.equal(probe.calls[0].params.h5AuthToken,'fixture-only-token');
   assert.equal(probe.calls[0].response.jsapi_resp.ret,0);
   assert.equal(JSON.stringify(logs).includes('fixture-only-token'),false,'Keep captured credentials out of console');
 } else assert.equal(response.__protocol_probe__,undefined,'Ordinary calls contain no diagnostic data');
}
(async()=>{
 await check(false);await check(true);await check(true,true);
 console.log(JSON.stringify({mock_only:true,checks:['normal request unchanged','explicit marker consumed','native arguments and return preserved','only target native call captured','hook restored on success and error','captured credentials absent from console'],passed:true},null,2));
})().catch(error=>{console.error(error.name+': '+error.message);process.exitCode=1});
